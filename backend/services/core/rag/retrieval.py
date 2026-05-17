"""检索服务的依赖装配与对外门面。

具体策略实现散落在邻居模块：
- ``search_pipeline.run_search_pipeline`` —— 把查询串成一次完整调用
"""

import logging
from typing import List, Optional, Dict, Any, Union

from services.infra.vector.base import VectorStore
from services.core.embedding.provider import EmbeddingProvider
from services.core.rag.search_pipeline import run_search_pipeline
from services.core.rag.types import RetrievalResult, SearchContext
from config.retrieval import get_retrieval_config

__all__ = [
    "RetrievalResult",
    "SearchContext",
    "RetrievalService",
    "get_retrieval_service",
    "set_retrieval_service",
    "get_vector_store_stats",
    "reset_vector_store",
]

logger = logging.getLogger("retrieval.pipeline")

# 模块级单例：避免每次请求重新初始化 RetrievalService
_retrieval_service_singleton: "RetrievalService | None" = None


def get_retrieval_service() -> "RetrievalService":
    """返回已注入的 RetrievalService 单例；未设置时抛异常。"""
    if _retrieval_service_singleton is None:
        raise RuntimeError(
            "RetrievalService 尚未初始化。请在应用 lifespan 中调用 set_retrieval_service()。"
        )
    return _retrieval_service_singleton


def set_retrieval_service(service: "RetrievalService | None") -> None:
    """设置/重置 RetrievalService 单例；供 lifespan 启动时注入预初始化实例。"""
    global _retrieval_service_singleton
    _retrieval_service_singleton = service


class RetrievalService:
    """检索服务（Stage 3）。

    本类只装配依赖与配置，所有检索策略的具体实现都在 ``search_pipeline`` 里。
    """

    def __init__(
        self,
        vector_store: VectorStore,
        embedding_provider: EmbeddingProvider,
        score_threshold: Optional[float] = None,
    ):
        self.vector_store = vector_store
        self.embedding_provider = embedding_provider

        _rc = get_retrieval_config()
        self._retrieval_cfg = _rc
        self.score_threshold = score_threshold or _rc["dense_score_threshold"]

    @property
    def search_context_cls(self):
        return SearchContext

    async def search(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        return_context: bool = False,
    ) -> Union[List[RetrievalResult], tuple]:
        """检索入口；具体编排见 ``search_pipeline.run_search_pipeline``。"""
        return await run_search_pipeline(
            self,
            query=query,
            top_k=top_k,
            filters=filters,
            return_context=return_context,
        )

    async def get_chunk_by_id(self, chunk_id: str) -> Optional[RetrievalResult]:
        """根据ID获取知识块。"""
        chunk = await self.vector_store.get_by_chunk_id(chunk_id)
        if not chunk:
            return None
        return RetrievalResult(
            chunk_id=chunk.chunk_id,
            document_id=chunk.document_id,
            content=chunk.content,
            score=1.0,
            rank=1,
            metadata=chunk.metadata,
        )

    async def search_with_diversity(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        diversity_threshold: float = 0.5,
    ) -> List[RetrievalResult]:
        """多样性检索：统一走 `search`，多样性参数不再生效。"""
        out = await self.search(
            query=query,
            top_k=top_k,
            filters=filters,
            return_context=False,
        )
        if isinstance(out, tuple):
            return out[0]
        return out


async def get_vector_store_stats(retrieval: RetrievalService) -> Dict[str, Any]:
    vector_store = retrieval.vector_store
    try:
        vector_count = await vector_store.count()
    except Exception as e:
        logger.warning(
            "vector_store.count 故障，统计降级为 -1",
            extra={"degraded": True, "stage": "stats_count"},
            exc_info=e,
        )
        vector_count = -1
    try:
        is_healthy = await vector_store.health_check()
    except Exception as e:
        logger.warning(
            "vector_store.health_check 故障，标记为 unhealthy",
            extra={"degraded": True, "stage": "stats_health"},
            exc_info=e,
        )
        is_healthy = False
    return {
        "vector_count": vector_count,
        "health_status": "healthy" if is_healthy else "unhealthy",
        "score_threshold": retrieval.score_threshold,
    }


async def reset_vector_store(retrieval: RetrievalService) -> None:
    vector_store = retrieval.vector_store
    await vector_store.ensure_ready()
    await vector_store.reset_collection()
