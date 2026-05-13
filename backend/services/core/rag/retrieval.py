"""检索服务的依赖装配与对外门面。

具体策略实现散落在邻居模块：
- ``diversity.apply_mmr`` —— MMR 多样性选择
- ``result_filter.ResultFilterService`` —— 命中后跨 chunk 合并/裁剪
- ``search_pipeline.run_search_pipeline`` —— 把上述串成一次完整调用
"""

import logging
from typing import List, Optional, Dict, Any, Union

from services.infra.vector.base import VectorStore, VectorStoreError
from services.core.embedding.provider import EmbeddingProvider
from services.core.rag.result_filter import ResultFilterService
from services.core.rag.search_pipeline import run_search_pipeline
from services.core.rag.hybrid import HybridRetrievalService
from services.core.rag.rewrite import QueryRewriter
from services.core.rag.reranker import CrossEncoderReranker, SimpleReranker
from services.core.rag.types import RetrievalResult, SearchContext
from config.retrieval import get_retrieval_config

__all__ = [
    "RetrievalResult",
    "SearchContext",
    "RetrievalService",
    "get_vector_store_stats",
    "reset_vector_store",
]

logger = logging.getLogger("retrieval.pipeline")


def _apply_adaptive_threshold(
    results: List[RetrievalResult],
    *,
    retrieval_mode: str,
    dense_score_threshold: float,
    dense_min_results: int,
    dense_min_score_floor: float,
    dense_adaptive_threshold_enabled: bool,
    hybrid_relative_threshold: float,
    hybrid_min_results: int,
    hybrid_absolute_floor: float,
) -> tuple[List[RetrievalResult], float, str, str]:
    """按检索模式应用阈值。

    dense 模式走"绝对阈值 + 自适应下探"；
    hybrid/RRF 融合分尺度不同，走"top1 比例 + 绝对下限 + 最少条数兜底"。
    """
    if not results:
        return [], 0.0, "none", "no_results"

    mode = (retrieval_mode or "").lower()
    all_results = sorted(results, key=lambda x: x.score, reverse=True)

    if mode in ("hybrid", "diversity"):
        top_score = max(all_results[0].score, 0.0)
        relative_cut = top_score * hybrid_relative_threshold
        threshold = max(hybrid_absolute_floor, relative_cut)
        filtered = [r for r in all_results if r.score >= threshold]
        reason = f"hybrid_relative(top1={top_score:.6f},ratio={hybrid_relative_threshold:.2f})"
        if len(filtered) < hybrid_min_results:
            filtered = all_results[:hybrid_min_results]
            reason += f"+fallback_top{hybrid_min_results}"
        return filtered, threshold, "hybrid_relative", reason

    current_threshold = dense_score_threshold
    filtered = [r for r in all_results if r.score >= current_threshold]
    reason = f"dense_abs(start={dense_score_threshold:.3f})"

    if len(filtered) < dense_min_results and dense_adaptive_threshold_enabled:
        while current_threshold > dense_min_score_floor and len(filtered) < dense_min_results:
            current_threshold = max(dense_min_score_floor, current_threshold - 0.05)
            filtered = [r for r in all_results if r.score >= current_threshold]
        reason += f"->adapted({current_threshold:.3f})"

    return filtered, current_threshold, "dense_absolute", reason


class RetrievalService:
    """检索服务（Stage 3）。

    本类只装配依赖与配置，所有检索策略的具体实现都在 ``search_pipeline`` 等模块里。
    需要直接做阈值/多样性等纯计算时，优先调用对应模块函数，不要再往本类堆方法。
    """

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        embedding_provider: Optional[EmbeddingProvider] = None,
        hybrid_service: Optional[HybridRetrievalService] = None,
        query_rewriter: Optional[QueryRewriter] = None,
        reranker: Optional[Union[CrossEncoderReranker, SimpleReranker]] = None,
        score_threshold: Optional[float] = None,
    ):
        """
        Args:
            vector_store: 向量存储（默认从工厂获取）
            embedding_provider: 嵌入模型（默认从工厂获取）
            hybrid_service: 混合检索服务
            query_rewriter: 查询重写器
            reranker: 重排序器
            score_threshold: 相关性分数阈值（默认从配置读取）
        """
        self._vector_store = vector_store
        self._embedding_provider = embedding_provider
        self._hybrid_service = hybrid_service
        self._query_rewriter = query_rewriter
        self._reranker = reranker
        self._query_expander = None
        self._result_filter_service: Optional[ResultFilterService] = None

        _rc = get_retrieval_config()
        self._retrieval_cfg = _rc

        # 与 ``TypedSettings.retrieval_config`` 键名一致；阈值策略放 ``threshold.py``
        self.dense_score_threshold = score_threshold or _rc["dense_score_threshold"]
        self.dense_min_results = _rc["dense_min_results"]
        self.dense_adaptive_threshold_enabled = _rc["dense_adaptive_threshold"]
        self.dense_min_score_floor = _rc.get("dense_min_score_floor", 0.05)
        self.hybrid_relative_threshold = _rc["hybrid_relative_threshold"]
        self.hybrid_min_results = _rc["hybrid_min_results"]
        self.hybrid_absolute_floor = _rc["hybrid_absolute_floor"]
        # 向后保留：健康接口显示 dense 基线阈值
        self.score_threshold = self.dense_score_threshold
        self.hybrid_enabled = _rc["hybrid_enabled"]
        self.rerank_enabled = _rc["rerank_enabled"]
        self.diversity_enabled = _rc["diversity_enabled"]
        self.query_rewrite_enabled = _rc["query_rewrite_enabled"]

    @property
    def vector_store(self) -> VectorStore:
        if self._vector_store is None:
            from services.infra.factory import get_default_factory

            self._vector_store = get_default_factory().create_vector_store()
        return self._vector_store

    @property
    def embedding_provider(self) -> EmbeddingProvider:
        if self._embedding_provider is None:
            from services.infra.factory import get_default_factory

            self._embedding_provider = get_default_factory().create_embedding_provider()
        return self._embedding_provider

    @property
    def hybrid_service(self) -> HybridRetrievalService:
        if self._hybrid_service is None:
            rc = self._retrieval_cfg
            self._hybrid_service = HybridRetrievalService(
                vector_store=self.vector_store,
                rrf_k=rc["rrf_k"],
                vector_weight=rc["hybrid_vector_weight"],
                bm25_weight=rc["hybrid_bm25_weight"],
            )
        return self._hybrid_service

    @property
    def query_rewriter(self) -> QueryRewriter:
        if self._query_rewriter is None:
            self._query_rewriter = QueryRewriter()
        return self._query_rewriter

    @property
    def reranker(self):
        if self._reranker is None:
            try:
                self._reranker = CrossEncoderReranker(
                    model_name=self._retrieval_cfg["rerank_model"],
                )
            except Exception as e:
                logger.warning("Cross-Encoder重排序器不可用，使用简单重排序器: %s", e)
                self._reranker = SimpleReranker()
        return self._reranker

    @property
    def result_filter_service(self) -> ResultFilterService:
        if self._result_filter_service is None:
            self._result_filter_service = ResultFilterService(self.vector_store)
        return self._result_filter_service

    @property
    def query_expander(self):
        if self._query_expander is None:
            from config.typed_settings import get_settings

            s = get_settings()
            if getattr(s, "multi_query_enabled", False):
                from services.core.rag.query_expansion import LlmQueryExpander
                from services.infra.factory import get_default_factory

                llm = get_default_factory().create_llm_service()
                self._query_expander = LlmQueryExpander(
                    llm=llm,
                    max_sub=getattr(s, "multi_query_max_sub", 4),
                    temperature=getattr(s, "multi_query_temperature", 0.1),
                    max_tokens=getattr(s, "multi_query_max_tokens", 256),
                )
            else:
                from services.core.rag.query_expansion import IdentityExpander

                self._query_expander = IdentityExpander()
        return self._query_expander

    @property
    def search_context_cls(self):
        return SearchContext

    async def search(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        apply_threshold: bool = True,
        use_hybrid: Optional[bool] = None,
        use_rerank: Optional[bool] = None,
        use_diversity: Optional[bool] = None,
        use_query_rewrite: Optional[bool] = None,
        diversity_lambda: Optional[float] = None,
        return_context: bool = False,
    ) -> Union[List[RetrievalResult], tuple]:
        """检索入口；具体编排见 ``search_pipeline.run_search_pipeline``。"""
        return await run_search_pipeline(
            self,
            query=query,
            top_k=top_k,
            filters=filters,
            apply_threshold=apply_threshold,
            use_hybrid=use_hybrid,
            use_rerank=use_rerank,
            use_diversity=use_diversity,
            use_query_rewrite=use_query_rewrite,
            diversity_lambda=diversity_lambda,
            return_context=return_context,
        )

    def _apply_adaptive_threshold(
        self,
        results: List[RetrievalResult],
        retrieval_mode: str,
    ) -> tuple[List[RetrievalResult], float, str, str]:
        """阈值过滤：把服务上的配置注入到模块级 ``_apply_adaptive_threshold``。"""
        return _apply_adaptive_threshold(
            results,
            retrieval_mode=retrieval_mode,
            dense_score_threshold=self.dense_score_threshold,
            dense_min_results=self.dense_min_results,
            dense_min_score_floor=self.dense_min_score_floor,
            dense_adaptive_threshold_enabled=self.dense_adaptive_threshold_enabled,
            hybrid_relative_threshold=self.hybrid_relative_threshold,
            hybrid_min_results=self.hybrid_min_results,
            hybrid_absolute_floor=self.hybrid_absolute_floor,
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
        """多样性检索：统一走 `search`，并显式打开多样性参数。"""
        return await self.search(
            query=query,
            top_k=top_k,
            filters=filters,
            use_diversity=True,
            diversity_lambda=diversity_threshold,
        )


async def get_vector_store_stats(retrieval: RetrievalService) -> Dict[str, Any]:
    vector_store = retrieval.vector_store
    try:
        vector_count = await vector_store.count()
    except VectorStoreError as e:
        logger.warning(
            "vector_store.count 故障，统计降级为 -1",
            extra={"degraded": True, "stage": "stats_count"},
            exc_info=e,
        )
        vector_count = -1
    try:
        is_healthy = await vector_store.health_check()
    except VectorStoreError as e:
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
