"""将检索结果组装为 RAG 提示词可用的上下文与 sources。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from config.app import RAG_CONTEXT_MAX_LENGTH
from services.knowledge.service import KnowledgeService
from services.core.rag.retrieval import RetrievalResult


@dataclass
class RagContextSnapshot:
    """RAG 生成 prompt 前的检索快照。"""

    retrieval_results: List[RetrievalResult]
    search_context: Any
    context: str
    sources: List[Dict[str, Any]]
    usability: Dict[str, Any]


async def build_rag_snapshot(
    knowledge: KnowledgeService, query: str
) -> RagContextSnapshot:
    """经 KnowledgeService 拉检索、拼上下文并做可用性判定。"""
    retrieval_results, search_context = await knowledge.search_for_rag(query)
    if retrieval_results:
        context_data = knowledge.build_context_with_sources(
            retrieval_results,
            max_length=RAG_CONTEXT_MAX_LENGTH,
            query=query,
        )
        context = context_data["context"]
        sources = context_data["sources"]
    else:
        context = ""
        sources = []

    usability = knowledge.evaluate_retrieval_usability(
        retrieval_results,
        context,
        sources,
    )
    return RagContextSnapshot(
        retrieval_results=retrieval_results,
        search_context=search_context,
        context=context,
        sources=sources,
        usability=usability,
    )
