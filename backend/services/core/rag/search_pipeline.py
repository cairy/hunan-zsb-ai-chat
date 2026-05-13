"""检索编排流水线。

负责把"查询重写 → 向量/hybrid/MMR → 阈值 → 重排 → 合并裁剪"串成一次完整调用。
``RetrievalService`` 只做配置与依赖装配；具体策略实现集中在这里和邻居模块（threshold/diversity/result_filter）。
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Dict, List, Optional

from config.typed_settings import get_settings
from services.core.rag.diversity import apply_mmr, get_candidate_vectors
from services.core.rag.types import RetrievalResult, SearchContext
from services.infra.vector.base import SearchResult, VectorStoreError

if TYPE_CHECKING:
    from services.core.rag.retrieval import RetrievalService

logger = logging.getLogger("retrieval.pipeline")


async def run_search_pipeline(
    service: "RetrievalService",
    *,
    query: str,
    top_k: int,
    filters: Optional[Dict[str, object]],
    apply_threshold: bool,
    use_hybrid: Optional[bool],
    use_rerank: Optional[bool],
    use_diversity: Optional[bool],
    use_query_rewrite: Optional[bool],
    diversity_lambda: Optional[float],
    return_context: bool,
):
    """检索全流程：可选查询重写 → 核心检索（向量/hybrid）→ 阈值 → 重排 → chunk 级结果过滤。"""
    t0 = time.perf_counter()
    if not query or not query.strip():
        context = service.search_context_cls(original_query=query)
        return [] if not return_context else ([], context)

    context: SearchContext = service.search_context_cls(original_query=query)
    use_hybrid = use_hybrid if use_hybrid is not None else service.hybrid_enabled
    use_rerank = use_rerank if use_rerank is not None else service.rerank_enabled
    use_diversity = use_diversity if use_diversity is not None else service.diversity_enabled
    use_query_rewrite = (
        use_query_rewrite if use_query_rewrite is not None else service.query_rewrite_enabled
    )

    search_query = query
    rewrite_ms = 0
    if use_query_rewrite:
        trw0 = time.perf_counter()
        try:
            rewritten = await service.query_rewriter.rewrite(query)
            context.rewritten_query = rewritten
            context.intent = rewritten.intent.value
            context.intent_confidence = rewritten.intent_confidence
            search_query = rewritten.rewritten
        except Exception as e:
            logger.warning("查询重写失败: %s", e, exc_info=True)
        rewrite_ms = int((time.perf_counter() - trw0) * 1000)

    # multi-query 扩展
    sub_queries = [search_query]
    use_multi_query = False
    if hasattr(service, "query_expander") and service.query_expander is not None:
        expansion = await service.query_expander.expand(search_query, intent_hints=filters)
        if len(expansion.sub_queries) > 1:
            sub_queries = expansion.sub_queries
            use_multi_query = True
            context.sub_queries = sub_queries

    ts0 = time.perf_counter()
    if use_multi_query and len(sub_queries) > 1 and use_hybrid:
        search_tasks = [
            search_hybrid(service, query=q, top_k=top_k * 2, filters=filters, search_context=None)
            for q in sub_queries
        ]
        all_results = await asyncio.gather(*search_tasks)
        # RRF 合并
        search_result_lists = [
            [
                SearchResult(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    content=r.content,
                    score=r.score,
                    metadata=r.metadata,
                )
                for r in result_list
            ]
            for result_list in all_results
        ]
        fused = service.hybrid_service.rrf_fusion.fuse_multiple(
            search_result_lists, weights=[1.0] * len(search_result_lists)
        )
        results = [
            RetrievalResult(
                chunk_id=f.chunk_id,
                document_id=f.document_id,
                content=f.content,
                score=f.score,
                rank=0,
                metadata=f.metadata,
                vector_score=f.vector_score,
                bm25_score=f.bm25_score,
            )
            for f in fused[: top_k * 3]
        ]
        context.retrieval_method = "hybrid_multi"
    elif use_diversity:
        results = await search_with_diversity(
            service,
            query=search_query,
            top_k=top_k,
            filters=filters,
            diversity_lambda=diversity_lambda,
        )
        context.retrieval_method = "diversity"
    elif use_hybrid:
        results = await search_hybrid(
            service,
            query=search_query,
            top_k=top_k,
            filters=filters,
            search_context=context,
        )
        context.retrieval_method = "hybrid"
    else:
        results = await search_vector(
            service,
            query=search_query,
            top_k=top_k,
            filters=filters,
        )
        context.retrieval_method = "vector"
    core_search_ms = int((time.perf_counter() - ts0) * 1000)

    context.results_before_rerank = len(results)

    threshold_ms = 0
    if apply_threshold and results:
        tth0 = time.perf_counter()
        results, threshold_used, threshold_mode, threshold_reason = (
            service._apply_adaptive_threshold(  # noqa: SLF001
                results, retrieval_mode=context.retrieval_method
            )
        )
        context.threshold_applied = threshold_used
        context.threshold_mode = threshold_mode
        context.threshold_reason = threshold_reason
        context.adaptive_threshold_used = threshold_mode.startswith("dense")
        context.results_after_threshold = len(results)
        threshold_ms = int((time.perf_counter() - tth0) * 1000)
    else:
        context.results_after_threshold = len(results)

    rerank_ms = 0
    if use_rerank and len(results) > 1:
        trr0 = time.perf_counter()
        try:
            results = await rerank_results(service, query, results, top_k=top_k)
        except Exception as e:
            logger.warning("重排序失败: %s", e, exc_info=True)
        rerank_ms = int((time.perf_counter() - trr0) * 1000)
    context.results_after_rerank = len(results)

    results = results[:top_k]
    tpp0 = time.perf_counter()
    results = await service.result_filter_service.apply(results, query)
    result_filter_ms = int((time.perf_counter() - tpp0) * 1000)

    for rank, result in enumerate(results, start=1):
        result.rank = rank

    context.filters_applied = filters or {}
    if get_settings().debug:
        log_search_diagnostics(
            context=context,
            search_query=search_query,
            final_results=results,
            use_query_rewrite=use_query_rewrite,
            use_rerank=use_rerank,
            apply_threshold=apply_threshold,
        )
        logger.debug(
            "search_pipeline wall_ms=%s rewrite_ms=%s core_search_ms=%s threshold_ms=%s "
            "rerank_ms=%s result_filter_ms=%s method=%s before_rerank=%s after_threshold=%s "
            "after_rerank=%s final=%s hybrid_embed_ms=%s hybrid_vector_ms=%s "
            "hybrid_bm25_ms=%s hybrid_rrf_ms=%s",
            int((time.perf_counter() - t0) * 1000),
            rewrite_ms,
            core_search_ms,
            threshold_ms,
            rerank_ms,
            result_filter_ms,
            context.retrieval_method,
            context.results_before_rerank,
            context.results_after_threshold,
            context.results_after_rerank,
            len(results),
            context.hybrid_embed_ms,
            context.hybrid_vector_ms,
            context.hybrid_bm25_ms,
            context.hybrid_rrf_ms,
        )

    if return_context:
        return results, context
    return results


async def search_vector(
    service: "RetrievalService",
    *,
    query: str,
    top_k: int,
    filters: Optional[Dict[str, object]] = None,
) -> List[RetrievalResult]:
    """纯向量检索：query → 向量化 → 向量库 search → RetrievalResult。

    底层 ``VectorStoreError`` 显式降级为空结果，区别于"查无结果"。
    """
    query_vector = await service.embedding_provider.embed_single(query)
    if not query_vector:
        logger.warning("查询向量化失败")
        return []

    try:
        search_results = await service.vector_store.search(
            query_vector=query_vector,
            top_k=top_k * 2,  # 多取一些用于后续处理
            filters=filters,
        )
    except VectorStoreError as e:
        logger.warning(
            "vector_store.search 故障，本轮降级为空结果",
            extra={"degraded": True, "stage": "vector_search"},
            exc_info=e,
        )
        return []
    return [
        RetrievalResult(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            content=r.content,
            score=r.score,
            rank=0,
            metadata=r.metadata,
            vector_score=r.score,
        )
        for r in search_results
    ]


async def search_hybrid(
    service: "RetrievalService",
    *,
    query: str,
    top_k: int,
    filters: Optional[Dict[str, object]] = None,
    search_context: Optional[SearchContext] = None,
) -> List[RetrievalResult]:
    """混合检索（向量+BM25），并把子阶段耗时回填到 ``search_context``。"""
    # 融合池容量：原先用 top_k*2（例如 3→6）会在 RRF 后截断，日程/表格类 chunk 常排第 7 名之后，无法进入重排
    pool_min = service._retrieval_cfg.get("hybrid_fusion_pool_min", 48)
    pool_cap = service._retrieval_cfg.get("hybrid_fusion_pool_cap", 64)
    fusion_pool = min(max(pool_min, top_k * 10), pool_cap)

    stage_timings: Dict[str, int] = {}
    fused_results = await service.hybrid_service.search(
        query=query,
        top_k=fusion_pool,
        filters=filters,
        use_vector=True,
        use_bm25=True,
        stage_timings=stage_timings,
    )
    if search_context is not None:
        search_context.hybrid_embed_ms = stage_timings.get("hybrid_embed_ms", -1)
        search_context.hybrid_vector_ms = stage_timings.get("hybrid_vector_ms", -1)
        search_context.hybrid_bm25_ms = stage_timings.get("hybrid_bm25_ms", -1)
        search_context.hybrid_rrf_ms = stage_timings.get("hybrid_rrf_ms", -1)

    return [
        RetrievalResult(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            content=r.content,
            score=r.score,
            rank=0,
            metadata=r.metadata,
            vector_score=r.vector_score,
            bm25_score=r.bm25_score,
        )
        for r in fused_results
    ]


async def search_with_diversity(
    service: "RetrievalService",
    *,
    query: str,
    top_k: int,
    filters: Optional[Dict[str, object]] = None,
    diversity_lambda: Optional[float] = None,
) -> List[RetrievalResult]:
    """混合检索后用 MMR 选 top_k，兼顾相关性与多样性。"""
    lambda_param = diversity_lambda or service._retrieval_cfg["diversity_lambda"]

    candidates = await search_hybrid(
        service,
        query=query,
        top_k=top_k * 4,
        filters=filters,
        search_context=None,
    )
    if len(candidates) <= top_k:
        return candidates

    vector_map = await get_candidate_vectors(service.vector_store, [c.chunk_id for c in candidates])
    return apply_mmr(candidates, vector_map=vector_map, lambda_param=lambda_param, top_k=top_k)


async def rerank_results(
    service: "RetrievalService",
    query: str,
    results: List[RetrievalResult],
    *,
    top_k: int,
) -> List[RetrievalResult]:
    """对检索结果做重排序：转 SearchResult → reranker → 转回 RetrievalResult，保留 vector/bm25 分。"""
    search_results = [
        SearchResult(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            content=r.content,
            score=r.score,
            metadata=r.metadata,
        )
        for r in results
    ]
    reranked = await service.reranker.rerank(query=query, results=search_results, top_k=top_k)

    out: List[RetrievalResult] = []
    for r in reranked:
        original = next((x for x in results if x.chunk_id == r.chunk_id), None)
        out.append(
            RetrievalResult(
                chunk_id=r.chunk_id,
                document_id=r.document_id,
                content=r.content,
                score=r.rerank_score,  # 使用重排序后的分数
                rank=0,
                metadata=r.metadata,
                vector_score=original.vector_score if original else 0.0,
                bm25_score=original.bm25_score if original else 0.0,
                rerank_score=r.rerank_score,
            )
        )
    return out


def log_search_diagnostics(
    *,
    context: SearchContext,
    search_query: str,
    final_results: List[RetrievalResult],
    use_query_rewrite: bool,
    use_rerank: bool,
    apply_threshold: bool,
) -> None:
    """输出检索链路关键诊断信息（仅 DEBUG 模式）。"""
    rewritten_query = context.rewritten_query.rewritten if context.rewritten_query else search_query
    top_hits = []
    for item in final_results[:3]:
        title = item.metadata.get("document_title", "未知文档")
        top_hits.append(
            {
                "rank": item.rank,
                "score": round(item.score, 4),
                "raw_score": round(float(item.metadata.get("_raw_score", item.score)), 6),
                "norm_score": round(float(item.metadata.get("_norm_score", item.score)), 6),
                "title": title,
            }
        )

    logger.debug(
        "检索诊断 original_query=%r rewritten_query=%r intent=%s conf=%.3f "
        "rewrite=%s method=%s before_rerank=%s after_threshold=%s after_rerank=%s "
        "threshold_applied=%s threshold_mode=%s threshold_reason=%s "
        "hybrid_embed_ms=%s hybrid_vector_ms=%s hybrid_bm25_ms=%s hybrid_rrf_ms=%s "
        "filters=%s top_hits=%s",
        context.original_query,
        rewritten_query,
        context.intent,
        context.intent_confidence,
        use_query_rewrite,
        context.retrieval_method,
        context.results_before_rerank,
        context.results_after_threshold if apply_threshold else context.results_before_rerank,
        context.results_after_rerank if use_rerank else context.results_after_threshold,
        round(context.threshold_applied, 3) if context.threshold_applied else 0,
        context.threshold_mode,
        context.threshold_reason,
        context.hybrid_embed_ms,
        context.hybrid_vector_ms,
        context.hybrid_bm25_ms,
        context.hybrid_rrf_ms,
        context.filters_applied,
        top_hits,
    )
