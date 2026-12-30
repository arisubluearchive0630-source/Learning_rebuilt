from typing import List, Optional

import torch
from torch import nn

from .attention import (
    ForwardContext,
    get_forward_context,
    reset_forward_context,
    set_forward_context,
)
from .kv_manager import KVCacheManager, Seq


class Sampler(nn.Module):
    """Pure PyTorch GPU sampler matching HuggingFace repetition_penalty + temperature + top_k + top_p."""

    def __init__(self):
        super().__init__()

    def forward(
        self,
        logits: torch.Tensor,
        temperature: float = 0.8,
        top_k: int = 30,
        top_p: float = 0.8,
        repetition_penalty: float = 10.0,
        seen_mask: Optional[torch.Tensor] = None,
    ) -> torch.Tensor:
        scores = logits.float()
        if seen_mask is not None and repetition_penalty != 1.0:
            penalized = torch.where(scores < 0, scores * repetition_penalty, scores / repetition_penalty)
            scores = torch.where(seen_mask, penalized, scores)

        if temperature <= 1e-5:
            return torch.argmax(scores, dim=-1)

        scores = scores / temperature
        vocab_size = scores.size(-1)
        if 0 < top_k < vocab_size:
            topk_vals, _ = torch.topk(scores, top_k, dim=-1)
            scores = scores.masked_fill(scores < topk_vals[:, -1:], float("-inf"))

        if 0.0 < top_p < 1.0:
            sorted_logits, sorted_indices = torch.sort(scores, descending=True, dim=-1)
            cum_probs = torch.cumsum(torch.softmax(sorted_logits, dim=-1), dim=-1)
            remove = cum_probs > top_p
            remove[..., 1:] = remove[..., :-1].clone()
            remove[..., 0] = False
            sorted_logits = sorted_logits.masked_fill(remove, float("-inf"))
            scores = torch.empty_like(scores).scatter_(1, sorted_indices, sorted_logits)

        probs = torch.softmax(scores, dim=-1)
        return torch.multinomial(probs, num_samples=1).squeeze(-1)


class AccelInferenceEngine:
    def __init__(
        self,
        model,
        lm_head,
        num_layers: int,
        num_heads: int,
        head_dim: int,
        block_size: int = 256,
        num_blocks: int = 16,
        use_cuda_graph: bool = True,
    ):
        self.model = model
        self.lm_head = lm_head
        self.block_size = block_size
        self.num_blocks = num_blocks
        self.use_cuda_graph = use_cuda_graph and torch.cuda.is_available()
        self.hidden_size = (
            model.config.hidden_size
            if hasattr(model, "config")
            else head_dim * num_heads
        )
        self.kv_manager = KVCacheManager(
            num_layers=num_layers,
            num_heads=num_heads,
            head_dim=head_dim,
            block_size=block_size,
            num_blocks=num_blocks,
            dtype=torch.float16,
        )
        self.kv_manager.wire_kv_cache_to_model(model)
        self.sampler = Sampler()
        self.current_sequences = []
        self.graphs = {}
        self.graph_vars = None
        self.graph_pool = None
        self.graph_captured = False

    def _prepare_prefill(self, requests: List[Seq]):
        input_ids = []
        positions = []
        cu_seqlens_q = [0]
        cu_seqlens_k = [0]
        max_seqlen_q = 0
        max_seqlen_k = 0
        slot_mapping = []

        for req in requests:
            seqlen = len(req)
            input_ids.extend(req[req.num_cached_tokens :])
            positions.extend(list(range(req.num_cached_tokens, seqlen)))
            seqlen_q = seqlen - req.num_cached_tokens
            seqlen_k = seqlen
            cu_seqlens_q.append(cu_seqlens_q[-1] + seqlen_q)
            cu_seqlens_k.append(cu_seqlens_k[-1] + seqlen_k)
            max_seqlen_q = max(max_seqlen_q, seqlen_q)
            max_seqlen_k = max(max_seqlen_k, seqlen_k)

            if req.block_table:
                for token_idx in range(req.num_cached_tokens, seqlen):
                    block_idx = token_idx // self.block_size
                    block_offset = token_idx % self.block_size
                    block_id = req.block_table[block_idx]
                    slot_mapping.append(block_id * self.block_size + block_offset)

        input_ids_t = torch.tensor(input_ids, dtype=torch.int64, device="cuda")
        positions_t = torch.tensor(positions, dtype=torch.int64, device="cuda")
        cu_q_t = torch.tensor(cu_seqlens_q, dtype=torch.int32, device="cuda")
        cu_k_t = torch.tensor(cu_seqlens_k, dtype=torch.int32, device="cuda")
        slots_t = torch.tensor(slot_mapping, dtype=torch.int32, device="cuda")

        set_forward_context(
            True,
            cu_q_t,
            cu_k_t,
            max_seqlen_q,
            max_seqlen_k,
            slots_t,
            None,
            None,
        )
        return input_ids_t, positions_t

    def _capture_cuda_graphs(self, tts_mel_embedding=None, tts_text_pos_embedding=None):
        max_bs = 2
        max_num_blocks = self.num_blocks
        model_dtype = next(self.model.parameters()).dtype
        # The graph reads four fixed views. Only one host-to-device copy is
        # needed per token, with no temporary CUDA allocations between replays.
        metadata = torch.ones((max_bs, 4), dtype=torch.int64, device="cuda")
        input_ids, positions, slot_mapping, context_lens = metadata.unbind(1)
        block_tables = torch.full(
            (max_bs, max_num_blocks), -1, dtype=torch.int32, device="cuda"
        )
        outputs = torch.zeros(
            max_bs, self.hidden_size, dtype=model_dtype, device="cuda"
        )
        inputs_embeds_buffer = torch.zeros(
            max_bs, self.hidden_size, dtype=model_dtype, device="cuda"
        )

        # Pre-allocate _pos_idx in every Attention module BEFORE graph capture
        for module in self.model.modules():
            if hasattr(module, "_ensure_pos_idx"):
                module._ensure_pos_idx(max_num_blocks * self.block_size, torch.device("cuda"))

        self.graph_bs = [1, 2]
        use_tts = tts_mel_embedding is not None and tts_text_pos_embedding is not None

        for bs in reversed(self.graph_bs):
            graph = torch.cuda.CUDAGraph()
            trash_slot = self.num_blocks * self.block_size
            slot_mapping[:bs] = trash_slot
            context_lens[:bs] = 1
            block_tables[:bs, :] = -1
            block_tables[:bs, 0] = self.num_blocks  # scratch block

            set_forward_context(
                False,
                slot_mapping=slot_mapping[:bs],
                context_lens=context_lens[:bs],
                block_tables=block_tables[:bs],
                contiguous_kv=bs == 1,
            )

            # Warmup outside capture
            for _ in range(2):
                if use_tts:
                    max_pos = tts_text_pos_embedding.emb.num_embeddings - 1
                    emb = tts_mel_embedding(input_ids[:bs])
                    pos_clamped = torch.clamp(positions[:bs], min=0, max=max_pos)
                    pos_emb = tts_text_pos_embedding.emb(pos_clamped)
                    inputs_embeds_buffer[:bs] = emb + pos_emb
                    out = self.model(
                        inputs_embeds=inputs_embeds_buffer[:bs].unsqueeze(1),
                        return_dict=True,
                    ).last_hidden_state
                else:
                    out = self.model(
                        input_ids=input_ids[:bs].unsqueeze(1), return_dict=True
                    ).last_hidden_state
                outputs[:bs] = out.squeeze(1) if out.dim() == 3 else out
            torch.cuda.synchronize()

            with torch.cuda.graph(graph, self.graph_pool):
                if use_tts:
                    max_pos = tts_text_pos_embedding.emb.num_embeddings - 1
                    emb = tts_mel_embedding(input_ids[:bs])
                    pos_clamped = torch.clamp(positions[:bs], min=0, max=max_pos)
                    pos_emb = tts_text_pos_embedding.emb(pos_clamped)
                    inputs_embeds_buffer[:bs] = emb + pos_emb
                    out = self.model(
                        inputs_embeds=inputs_embeds_buffer[:bs].unsqueeze(1),
                        return_dict=True,
                    ).last_hidden_state
                else:
                    out = self.model(
                        input_ids=input_ids[:bs].unsqueeze(1), return_dict=True
                    ).last_hidden_state
                outputs[:bs] = out.squeeze(1) if out.dim() == 3 else out

            if self.graph_pool is None:
                self.graph_pool = graph.pool()

            self.graphs[bs] = graph
            torch.cuda.synchronize()
            reset_forward_context()

        self.graph_vars = {
            "metadata": metadata,
            "block_tables": block_tables,
            "outputs": outputs,
            "inputs_embeds": inputs_embeds_buffer,
        }

    def generate(
        self,
        input_ids: torch.Tensor,
        max_new_tokens: int = 100,
        temperature: float = 0.8,
        top_k: int = 30,
        top_p: float = 0.8,
        repetition_penalty: float = 10.0,
        stop_tokens: Optional[List[int]] = None,
        attention_mask: Optional[torch.Tensor] = None,
        tts_embeddings: Optional[torch.Tensor] = None,
        tts_mel_embedding: Optional[torch.nn.Module] = None,
        tts_text_pos_embedding: Optional[torch.nn.Module] = None,
    ) -> torch.Tensor:
        batch_size = input_ids.size(0)
        device = input_ids.device

        self._tts_mode = tts_embeddings is not None
        self._tts_prompt_len = input_ids.size(1) if self._tts_mode else 0

        if self.use_cuda_graph and not self.graph_captured:
            self._capture_cuda_graphs(
                tts_mel_embedding=tts_mel_embedding,
                tts_text_pos_embedding=tts_text_pos_embedding,
            )
            self.graph_captured = True

        actual_seq_len = (tts_embeddings.size(1) + 1) if tts_embeddings is not None else input_ids.size(1)
        # The batch-one graph reads the KV pool directly. Reestablish physical
        # order only when no blocks are live, otherwise use the paged path.
        free = self.kv_manager.free_block_ids
        contiguous_kv = batch_size == 1 and len(free) == self.num_blocks
        if contiguous_kv:
            free.clear()
            free.extend(range(self.num_blocks))
        sequences: List[Seq] = []
        for i in range(batch_size):
            token_ids = [1] * actual_seq_len
            if tts_embeddings is not None and actual_seq_len > 0:
                token_ids[-1] = int(input_ids[i, -1].item()) if input_ids.size(1) > 0 else 1
            else:
                token_ids = input_ids[i].tolist()
            req = Seq(token_ids, block_size=self.block_size)
            self.kv_manager.allocate(req)
            sequences.append(req)
        self.current_sequences = sequences

        self._prepare_prefill(sequences)

        if (
            tts_embeddings is not None
            and tts_mel_embedding is not None
            and tts_text_pos_embedding is not None
        ):
            start_token_id = int(input_ids[0, -1].item()) if input_ids.size(1) > 0 else 8192
            start_emb = tts_mel_embedding(torch.tensor([[start_token_id]], device="cuda"))
            start_pos = torch.tensor([[0]], device="cuda", dtype=torch.long)
            # Note: in GPT2InferenceModel.forward (line 138): text_inputs = input_ids[:, mel_len:] (which is just [start_mel_token], length 1),
            # and self.text_pos_embedding(text_emb) gives position 0 for start_mel_token!!
            pos_emb = tts_text_pos_embedding.emb(start_pos)
            start_emb = (start_emb + pos_emb).repeat(batch_size, 1, 1)
            full_embeddings = torch.cat([tts_embeddings, start_emb], dim=1)
            model_dtype = next(self.model.parameters()).dtype
            if full_embeddings.dtype != model_dtype:
                full_embeddings = full_embeddings.to(model_dtype)
            hidden_states = self.model(inputs_embeds=full_embeddings, return_dict=True).last_hidden_state
        else:
            hidden_states = self.model(input_ids=input_ids, attention_mask=attention_mask, return_dict=True).last_hidden_state

        last_hidden = hidden_states[:, -1, :]
        reset_forward_context()

        lm_dtype = next(self.lm_head.parameters()).dtype
        if last_hidden.dtype != lm_dtype:
            last_hidden = last_hidden.to(lm_dtype)
        logits = self.lm_head(last_hidden)

        vocab_size = logits.size(-1)
        seen_mask = torch.zeros((batch_size, vocab_size), dtype=torch.bool, device=logits.device)
        # Match HuggingFace RepetitionPenaltyLogitsProcessor on `inputs` ([1, ..., 1, start_mel_token])
        valid_init = input_ids.clamp(min=0, max=vocab_size - 1).to(torch.long)
        seen_mask.scatter_(1, valid_init, True)

        stop_set = set(stop_tokens) if stop_tokens else set()
        first_token = self.sampler(
            logits,
            temperature=temperature,
            top_k=top_k,
            top_p=top_p,
            repetition_penalty=repetition_penalty,
            seen_mask=seen_mask,
        )
        seen_mask.scatter_(1, first_token.clamp(0, vocab_size - 1).unsqueeze(1), True)
        first_token_list = first_token.tolist()

        generated_tokens: List[List[int]] = [[] for _ in range(batch_size)]
        is_finished = [False] * batch_size
        for i, token_id in enumerate(first_token_list):
            if token_id in stop_set:
                generated_tokens[i].append(token_id)
                is_finished[i] = True
            else:
                generated_tokens[i].append(token_id)
                sequences[i].append_token(token_id)
                self.kv_manager.append_to_seq(sequences[i])

        if not all(is_finished):
            graph_bs = next((x for x in getattr(self, "graph_bs", []) if x >= batch_size), None)
            use_graph = (self.use_cuda_graph and graph_bs == batch_size and self.graph_vars is not None
                         and (batch_size != 1 or contiguous_kv))
            max_pos = (
                tts_text_pos_embedding.emb.num_embeddings - 1
                if tts_text_pos_embedding is not None
                else 8191
            )

            # Block IDs only append until remove_seq. Refresh all active rows
            # on the first step, including -1 padding left by longer requests.
            cpu_meta = torch.empty((batch_size, 4), dtype=torch.int64, pin_memory=use_graph)
            cpu_bt = torch.full((batch_size, self.num_blocks), -1, dtype=torch.int32)
            bt_lengths = [0] * batch_size
            bt_gpu = (self.graph_vars["block_tables"][:batch_size] if use_graph
                      else torch.empty_like(cpu_bt, device=device))

            for _ in range(max_new_tokens - 1):
                bt_changed = False
                for i, req in enumerate(sequences):
                    # Match GPT2InferenceModel.forward: attention_mask.shape[1] - mel_len
                    pos = (len(req) - (self._tts_prompt_len - 1)) if self._tts_mode else (len(req) - 1)
                    if pos > max_pos:
                        pos = max_pos
                    slot = req.block_table[-1] * self.block_size + req.last_block_num_tokens - 1
                    cpu_meta[i, 0] = req.last_token
                    cpu_meta[i, 1] = pos
                    cpu_meta[i, 2] = slot
                    cpu_meta[i, 3] = len(req)
                    bt_len = len(req.block_table)
                    if not contiguous_kv and bt_len != bt_lengths[i]:
                        cpu_bt[i, :bt_len] = torch.tensor(req.block_table, dtype=torch.int32)
                        bt_lengths[i] = bt_len
                        bt_changed = True

                if bt_changed:
                    bt_gpu.copy_(cpu_bt)

                if use_graph:
                    gv = self.graph_vars
                    # next_token.tolist() below fences reuse of the pinned buffer.
                    gv["metadata"][:batch_size].copy_(cpu_meta, non_blocking=True)
                    self.graphs[graph_bs].replay()
                    hidden_out = gv["outputs"][:batch_size]
                else:
                    gpu_meta = cpu_meta.to(device="cuda")
                    ctx_lens = gpu_meta[:, 3].to(torch.int32)
                    set_forward_context(
                        False,
                        slot_mapping=gpu_meta[:, 2].to(torch.int32),
                        context_lens=ctx_lens,
                        block_tables=bt_gpu,
                        contiguous_kv=contiguous_kv,
                    )
                    emb = tts_mel_embedding(gpu_meta[:, 0]) + tts_text_pos_embedding.emb(torch.clamp(gpu_meta[:, 1], min=0, max=max_pos))
                    out = self.model(inputs_embeds=emb.unsqueeze(1), return_dict=True).last_hidden_state
                    hidden_out = out.squeeze(1)
                    reset_forward_context()

                if hidden_out.dtype != lm_dtype:
                    hidden_out = hidden_out.to(lm_dtype)
                logits = self.lm_head(hidden_out)
                next_token = self.sampler(
                    logits,
                    temperature=temperature,
                    top_k=top_k,
                    top_p=top_p,
                    repetition_penalty=repetition_penalty,
                    seen_mask=seen_mask,
                )
                seen_mask.scatter_(1, next_token.clamp(0, vocab_size - 1).unsqueeze(1), True)
                next_token_list = next_token.tolist()

                for i, token_id in enumerate(next_token_list):
                    if is_finished[i]:
                        continue
                    if token_id in stop_set:
                        generated_tokens[i].append(token_id)
                        is_finished[i] = True
                    else:
                        sequences[i].append_token(token_id)
                        self.kv_manager.append_to_seq(sequences[i])
                        generated_tokens[i].append(token_id)

                if all(is_finished):
                    break

        for req in sequences:
            self.kv_manager.remove_seq(req)
        self.current_sequences = []

        pad_token = stop_tokens[0] if stop_tokens else 0
        output_ids = [
            input_ids[i].tolist() + generated_tokens[i]
            for i in range(batch_size)
        ]
        max_len = max(len(seq) for seq in output_ids)
        padded = [seq + [pad_token] * (max_len - len(seq)) for seq in output_ids]
        return torch.tensor(padded, dtype=torch.long, device=device)
