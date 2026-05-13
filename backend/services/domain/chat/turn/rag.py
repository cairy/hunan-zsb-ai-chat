"""RAG 查询执行器：检索 + LLM 生成，及 HYBRID 与 merge_output 整合。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from config.app import RAG_TOP_K
from config.typed_settings import get_settings

if TYPE_CHECKING:
    from sqlmodel import Session
    from services.domain.chat.types import LLMServicePort


@dataclass
class RAGResult:
    """RAG 查询结果。"""

    answer: str = ""
    sources: List[dict] = field(default_factory=list)
    usage: Dict[str, int] = field(default_factory=dict)


async def _do_rag_query(
    query: str,
    db_session: "Session",
    llm_service: Optional["LLMServicePort"] = None,
    max_tokens: int | None = None,
) -> RAGResult:
    """向量检索 + LLM 生成（原 turn_execution.rag_query 内联）。"""
    from services.domain.chat.turn.ai_completion import generate_mock_answer
    from services.knowledge import KnowledgeService

    try:
        hits = await KnowledgeService().retrieve(query, top_k=RAG_TOP_K or 3)
    except Exception:
        hits = []

    if llm_service is None:
        return RAGResult(
            answer=generate_mock_answer(query),
            sources=[{"content": (h.content or "")[:200]} for h in hits],
        )

    _s = get_settings()
    context = "\n\n".join(h.content or "" for h in hits)
    try:
        resp = await llm_service.chat_completion(
            messages=[{"role": "user", "content": context + "\n\n请根据以上内容回答：" + query}],
            model=_s.llm_model,
            temperature=_s.llm_temperature,
            top_p=_s.llm_top_p,
            max_tokens=max_tokens if max_tokens is not None else _s.llm_max_tokens,
        )
        answer = (resp.get("answer") or "").strip()
    except Exception:
        answer = generate_mock_answer(query)

    sources = [{"content": (h.content or "")[:200]} for h in hits]
    return RAGResult(answer=answer, sources=sources)


async def execute_rag_with_merge(
    query: str,
    db_session: "Session",
    dispatch_results: List[Any],
    history_summary: str,
    *,
    llm_service: Optional["LLMServicePort"] = None,
    intent_usage: Optional[Dict[str, int]] = None,
    rag_queries_raw: Optional[List[str]] = None,
    max_tokens: int | None = None,
) -> RAGResult:
    """
    执行 RAG 并与结构化结果合并（用于 HYBRID）。

    流程：RAG 查询 → 与结构化结果整合 → 整合输出模型 → 返回合并答案。
    """
    from services.domain.intent.merge_output import merge_output

    rag_result = await _do_rag_query(
        query, db_session, llm_service=llm_service, max_tokens=max_tokens
    )
    raw_q = rag_queries_raw if rag_queries_raw is not None else [query]

    merged = await merge_output(
        dispatch_results=dispatch_results,
        rag_result=rag_result,
        rag_queries_raw=raw_q,
        llm_service=llm_service,
        history_summary=history_summary,
    )

    sources = list(rag_result.sources or [])
    sources.extend(merged.sources)

    usage = dict(intent_usage) if intent_usage else {}
    for k, v in merged.usage.items():
        usage[k] = usage.get(k, 0) + v

    return RAGResult(
        answer=merged.answer,
        sources=sources,
        usage=usage,
    )
