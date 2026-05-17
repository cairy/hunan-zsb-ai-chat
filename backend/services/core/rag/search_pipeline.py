"""检索编排：纯向量搜索，无重写/混合/重排/多样性。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, Optional

from services.core.rag.types import RetrievalResult

if TYPE_CHECKING:
    from services.core.rag.retrieval import RetrievalService


async def run_search_pipeline(
    service: "RetrievalService",
    *,
    query: str,
    top_k: int,
    filters: Optional[Dict[str, object]],
    return_context: bool,
):
    """检索全流程：向量化 → 向量库搜索 → 返回结果。"""
    if not query or not query.strip():
        context = service.search_context_cls(original_query=query)
        return [] if not return_context else ([], context)

    query_vector = await service.embedding_provider.embed_single(query)
    # 多请求一些结果以抵消空内容 chunk 的占位
    search_results = await service.vector_store.search(
        query_vector=query_vector, top_k=top_k * 2, filters=filters
    )
    # 过滤掉内容几乎为空的 chunk（标题行本身有语义，不过滤），避免浪费 top_k
    filtered = [r for r in search_results if len((r.content or "").strip()) >= 10]
    results = [
        RetrievalResult(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            content=r.content,
            score=r.score,
            rank=0,
            metadata=r.metadata,
            vector_score=r.score,
        )
        for r in filtered[:top_k]
    ]
    for rank, result in enumerate(results, start=1):
        result.rank = rank

    context = service.search_context_cls(original_query=query)
    context.retrieval_method = "vector"
    if return_context:
        return results, context
    return results
