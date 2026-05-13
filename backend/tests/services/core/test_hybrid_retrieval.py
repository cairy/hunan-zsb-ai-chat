"""混合检索：BM25 为空时与显式关 BM25 的分数尺度一致；supports_bm25 为 false 时不调 search_bm25。"""

import asyncio
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock

from services.core.rag.hybrid import HybridRetrievalService
from services.infra.vector.base import VectorStore, SearchResult


class _FakeVectorStoreForHybrid(VectorStore):
    """不安装 chroma/milvus 的轻量假存储。"""

    def __init__(self, *, has_bm25: bool = True, bm25_hits: bool = True, vec_scores=None):
        super().__init__(768)
        self._has_bm25 = has_bm25
        self._bm25_hits = bm25_hits
        self._vec = vec_scores or [0.88, 0.77, 0.66]

    def supports_bm25(self) -> bool:
        return self._has_bm25

    async def search_bm25(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        if not self._bm25_hits:
            return []
        return [
            SearchResult(
                chunk_id="b1",
                document_id="d1",
                content="only bm25",
                score=0.5,
                metadata={},
            )
        ]

    async def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        out = []
        for i, s in enumerate(self._vec[:top_k]):
            out.append(
                SearchResult(
                    chunk_id=f"c{i}",
                    document_id="dv",
                    content=f"x{i}",
                    score=s,
                    metadata={},
                )
            )
        return out

    async def upsert(self, chunks) -> bool:
        return True

    async def delete_by_document(self, document_id: str) -> bool:
        return True

    async def delete_by_chunk_ids(self, chunk_ids: List[str]) -> bool:
        return True

    async def get_by_chunk_id(self, chunk_id: str):
        return None

    async def get_vectors_by_chunk_ids(self, chunk_ids: List[str]) -> Dict[str, List[float]]:
        return {}

    async def count(self, filters: Optional[Dict[str, Any]] = None) -> int:
        return 0

    async def health_check(self) -> bool:
        return True

    async def close(self) -> None:
        pass

    async def reset_collection(self) -> None:
        return None


def test_bm25_empty_degrades_to_raw_vector_scores():
    """BM25 无命中时，FusedResult.score 为向量余弦分，而非单臂 RRF。"""

    async def _run():
        store = _FakeVectorStoreForHybrid(
            has_bm25=True, bm25_hits=False, vec_scores=[0.9, 0.8]
        )
        h = HybridRetrievalService(
            vector_store=store, rrf_k=60, vector_weight=0.7, bm25_weight=0.3
        )
        return await h.search(
            query="q", top_k=2, use_vector=True, use_bm25=True, query_vector=[0.0] * 768
        )

    fused = asyncio.run(_run())
    assert len(fused) == 2
    assert abs(fused[0].score - 0.9) < 1e-6
    assert abs(fused[0].vector_score - 0.9) < 1e-6
    assert fused[0].vector_rank == 1
    assert fused[0].score > 0.1  # 非 RRF 量级（例如 0.7/61 ）


def test_milvus_no_bm25_skips_search_bm25():
    """supports_bm25 为 false 时不应调用 search_bm25。"""

    async def _run():
        store = _FakeVectorStoreForHybrid(has_bm25=False, bm25_hits=True, vec_scores=[0.5])
        store.search_bm25 = AsyncMock(
            return_value=[SearchResult("b", "d", "b", 1.0, {})]
        )
        h = HybridRetrievalService(vector_store=store)
        r = await h.search(
            query="q", top_k=1, use_vector=True, use_bm25=True, query_vector=[0.0] * 768
        )
        return store, r

    store, r = asyncio.run(_run())
    assert len(r) == 1
    assert r[0].score == 0.5
    store.search_bm25.assert_not_called()
