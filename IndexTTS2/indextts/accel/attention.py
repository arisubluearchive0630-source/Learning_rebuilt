from dataclasses import dataclass

import torch
import torch.nn.functional as F
from torch import nn


@dataclass
class ForwardContext:
    is_prefill: bool = False
    cu_seqlens_q: torch.Tensor | None = None
    cu_seqlens_k: torch.Tensor | None = None
    max_seqlen_q: int = 0
    max_seqlen_k: int = 0
    slot_mapping: torch.Tensor | None = None
    context_lens: torch.Tensor | None = None
    block_tables: torch.Tensor | None = None
    contiguous_kv: bool = False


_FORWARD_CONTEXT = ForwardContext()


def get_forward_context():
    return _FORWARD_CONTEXT


def set_forward_context(
    is_prefill,
    cu_seqlens_q=None,
    cu_seqlens_k=None,
    max_seqlen_q=0,
    max_seqlen_k=0,
    slot_mapping=None,
    context_lens=None,
    block_tables=None,
    contiguous_kv=False,
):
    global _FORWARD_CONTEXT
    _FORWARD_CONTEXT = ForwardContext(
        is_prefill,
        cu_seqlens_q,
        cu_seqlens_k,
        max_seqlen_q,
        max_seqlen_k,
        slot_mapping,
        context_lens,
        block_tables,
        contiguous_kv,
    )


def reset_forward_context():
    global _FORWARD_CONTEXT
    _FORWARD_CONTEXT = ForwardContext()


def store_kvcache(
    key: torch.Tensor,
    value: torch.Tensor,
    k_cache: torch.Tensor,
    v_cache: torch.Tensor,
    slot_mapping: torch.Tensor,
):
    """Pure PyTorch CUDA-Graph-safe paged KV cache write (replaces Triton kernel on Windows)."""
    _, num_heads, head_dim = key.shape
    flat_k = k_cache.view(-1, num_heads, head_dim)
    flat_v = v_cache.view(-1, num_heads, head_dim)
    trash_slot = flat_k.size(0) - 1
    slots = slot_mapping.to(torch.long)
    safe_slots = torch.where(slots >= 0, slots, trash_slot)
    flat_k.index_copy_(0, safe_slots, key)
    flat_v.index_copy_(0, safe_slots, value)


class Attention(nn.Module):
    def __init__(
        self,
        num_heads: int,
        head_dim: int,
        scale: float,
        num_kv_heads: int,
    ):
        super().__init__()
        self.num_heads = num_heads
        self.head_dim = head_dim
        self.scale = scale
        self.num_kv_heads = num_kv_heads
        self.k_cache = self.v_cache = torch.tensor([])
        self._pos_idx = torch.empty(0, dtype=torch.int32)

    def _ensure_pos_idx(self, max_len: int, device: torch.device):
        if self._pos_idx.numel() < max_len or self._pos_idx.device != device:
            self._pos_idx = torch.arange(max(4096, max_len), device=device, dtype=torch.int32)

    def forward(self, q: torch.Tensor, k: torch.Tensor, v: torch.Tensor):
        context = get_forward_context()
        k_cache, v_cache = self.k_cache, self.v_cache

        if k_cache.numel() and v_cache.numel() and context.slot_mapping is not None:
            store_kvcache(k, v, k_cache, v_cache, context.slot_mapping)

        if context.is_prefill:
            self._ensure_pos_idx(4096, q.device)
            if context.cu_seqlens_q is None or (context.cu_seqlens_q.numel() == 2 and context.block_tables is None):
                # Fast single-sequence prefill via PyTorch native SDPA (cuDNN / Flash / MemEff)
                qh = q.transpose(0, 1).unsqueeze(0)  # [1, H, T, D]
                kh = k.transpose(0, 1).unsqueeze(0)
                vh = v.transpose(0, 1).unsqueeze(0)
                oh = F.scaled_dot_product_attention(qh, kh, vh, is_causal=True, scale=self.scale)
                return oh.squeeze(0).transpose(0, 1).contiguous()

            cu_q = context.cu_seqlens_q.tolist()
            outs = []
            for i in range(len(cu_q) - 1):
                qs, qe = cu_q[i], cu_q[i + 1]
                qi = q[qs:qe].transpose(0, 1).unsqueeze(0)
                ki = k[qs:qe].transpose(0, 1).unsqueeze(0)
                vi = v[qs:qe].transpose(0, 1).unsqueeze(0)
                oi = F.scaled_dot_product_attention(qi, ki, vi, is_causal=True, scale=self.scale)
                outs.append(oi.squeeze(0).transpose(0, 1))
            return torch.cat(outs, dim=0).contiguous()

        # Single-token decode step (100% static shapes -> torch.cuda.CUDAGraph capturable!)
        B, H, D = q.shape
        M = context.block_tables.size(1)
        block_size = k_cache.size(1)
        max_kv_len = M * block_size
        trash_block = k_cache.size(0) - 1

        if context.contiguous_kv:
            # A single request owns blocks 0..M-1. View them in place, excluding
            # the scratch block. The mask below hides unused slots as before.
            kh = k_cache[:M].view(1, max_kv_len, H, D).transpose(1, 2)
            vh = v_cache[:M].view(1, max_kv_len, H, D).transpose(1, 2)
        else:
            blks = context.block_tables.to(torch.long)
            safe_blocks = torch.where(blks >= 0, blks, trash_block)
            kh = k_cache[safe_blocks].view(B, max_kv_len, H, D).transpose(1, 2)
            vh = v_cache[safe_blocks].view(B, max_kv_len, H, D).transpose(1, 2)
        qh = q.unsqueeze(2)  # [B, H, 1, D]

        self._ensure_pos_idx(max_kv_len, q.device)
        pos_idx = self._pos_idx[:max_kv_len].view(1, 1, 1, max_kv_len)
        valid_mask = pos_idx < context.context_lens.view(B, 1, 1, 1)  # [B, 1, 1, L]

        # CUDA autocast already dispatches matmul in its configured dtype.
        # Avoid expanding the whole key cache to FP32 just to cast it back.
        if not (qh.is_cuda and torch.is_autocast_enabled()):
            qh, kh = qh.float(), kh.float()
        scores = torch.matmul(qh, kh.transpose(-2, -1)) * self.scale
        scores = scores.masked_fill(~valid_mask, float("-inf"))
        probs = torch.softmax(scores, dim=-1).to(vh.dtype)
        oh = torch.matmul(probs, vh)  # [B, H, 1, D]
        return oh.squeeze(2)  # [B, H, D]
