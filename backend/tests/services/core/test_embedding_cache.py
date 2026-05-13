"""EmbeddingProvider 进程内查询缓存测试。

确认相同 query 在 TTL 窗口内命中 ``_query_cache``，仅触发一次底层实现。
"""

from __future__ import annotations

from typing import List

import pytest

from services.core.embedding.provider import EmbeddingProvider


class _RecordingProvider(EmbeddingProvider):
    """记录实际下发到底层的调用次数，验证缓存是否命中。"""

    def __init__(self, dimension: int = 4):
        super().__init__(dimension=dimension)
        self.batch_calls = 0
        self.single_calls = 0

    async def embed(self, texts: List[str]) -> List[List[float]]:
        self.batch_calls += 1
        return [[0.1] * self._dimension for _ in texts]

    async def _embed_single_impl(self, text: str) -> List[float]:
        self.single_calls += 1
        return [0.42] * self._dimension


@pytest.mark.asyncio
async def test_embed_single_cached_on_repeat_query():
    provider = _RecordingProvider()
    v1 = await provider.embed_single("湖南专升本考几科")
    v2 = await provider.embed_single("湖南专升本考几科")

    assert v1 == v2
    assert provider.single_calls == 1, "相同查询应仅触发一次 _embed_single_impl"


@pytest.mark.asyncio
async def test_embed_single_distinct_queries_not_shared():
    provider = _RecordingProvider()
    await provider.embed_single("query-a")
    await provider.embed_single("query-b")

    assert provider.single_calls == 2, "不同查询不应共享缓存"


@pytest.mark.asyncio
async def test_embed_batch_does_not_pollute_single_cache():
    """批量路径不写入 single 缓存，避免 batch 与 single 互相污染。"""
    provider = _RecordingProvider()
    await provider.embed(["foo"])
    await provider.embed_single("foo")

    assert provider.single_calls == 1, "embed 批量不应填充 _query_cache"
