from collections import deque
from copy import copy
from typing import List

import torch


class KVCacheBlock:
    def __init__(self, block_id: int):
        self.block_id = block_id
        self.ref_cnt = 0

    def reset(self):
        self.ref_cnt = 1


class Seq:
    def __init__(self, token_ids: List[int], block_size: int = 256):
        self.token_ids = copy(token_ids)
        self.last_token = token_ids[-1] if token_ids else 0
        self.num_tokens = len(self.token_ids)
        self.num_prompt_tokens = len(token_ids)
        self.num_cached_tokens = 0
        self.block_table: List[int] = []
        self.block_size = block_size

    def __len__(self):
        return self.num_tokens

    def __getitem__(self, key):
        return self.token_ids[key]

    @property
    def num_blocks(self):
        return (self.num_tokens + self.block_size - 1) // self.block_size

    @property
    def last_block_num_tokens(self):
        return self.num_tokens - (self.num_blocks - 1) * self.block_size

    def append_token(self, token_id: int):
        self.token_ids.append(token_id)
        self.last_token = token_id
        self.num_tokens += 1


class KVCacheManager:
    def __init__(
        self,
        num_layers: int,
        num_heads: int,
        head_dim: int,
        block_size: int,
        num_blocks: int,
        dtype: torch.dtype,
    ):
        self.num_layers = num_layers
        self.num_heads = num_heads
        self.head_dim = head_dim
        self.block_size = block_size
        self.num_blocks = num_blocks
        self.dtype = dtype

        self.blocks: List[KVCacheBlock] = [KVCacheBlock(i) for i in range(num_blocks)]
        self.free_block_ids: deque = deque(range(num_blocks))

        device = "cuda" if torch.cuda.is_available() else "cpu"
        cache_dtype = torch.float16 if device == "cuda" else dtype
        # Extra +1 scratch block at index `num_blocks` safely absorbs -1 padding slots in CUDA Graphs
        self.kv_cache = torch.zeros(
            2,
            num_layers,
            num_blocks + 1,
            block_size,
            num_heads,
            head_dim,
            dtype=cache_dtype,
            device=device,
        )

    def _allocate_block(self) -> int:
        if not self.free_block_ids:
            raise RuntimeError("KVCacheManager out of free KV blocks; increase num_blocks.")
        block_id = self.free_block_ids.popleft()
        self.blocks[block_id].reset()
        return block_id

    def allocate(self, sequence: Seq):
        assert not sequence.block_table, "Sequence already has allocated blocks"
        for _ in range(sequence.num_blocks):
            sequence.block_table.append(self._allocate_block())

    def deallocate(self, sequence: Seq):
        for block_id in reversed(sequence.block_table):
            block = self.blocks[block_id]
            block.ref_cnt = 0
            self.free_block_ids.append(block_id)
        sequence.num_cached_tokens = 0
        sequence.block_table.clear()

    def append_to_seq(self, sequence: Seq):
        while len(sequence.block_table) < sequence.num_blocks:
            sequence.block_table.append(self._allocate_block())

    def remove_seq(self, sequence: Seq):
        self.deallocate(sequence)

    def wire_kv_cache_to_model(self, model):
        layer_id = 0
        for module in model.modules():
            if hasattr(module, "k_cache") and hasattr(module, "v_cache"):
                module.k_cache = self.kv_cache[0, layer_id]
                module.v_cache = self.kv_cache[1, layer_id]
                layer_id += 1
