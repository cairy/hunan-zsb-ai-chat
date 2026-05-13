"""
整合输出模型服务。

仅在 multi_both 场景调用：查表结果 + RAG 结果同时存在，
由整合模型统一组织语言后返回。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from config.typed_settings import get_settings
from services.domain.intent.llm_response_helpers import extract_content, extract_usage

if TYPE_CHECKING:
    from services.domain.chat.types import LLMServicePort


@dataclass
class MergedOutput:
    """整合输出结果。"""

    answer: str
    sources: List[dict] = field(default_factory=list)
    usage: Dict[str, int] = field(default_factory=dict)


async def merge_output(
    dispatch_results: List[Any],
    rag_result: Any,
    rag_queries_raw: List[str],
    *,
    llm_service: Optional["LLMServicePort"],
    history_summary: str = "",
) -> MergedOutput:
    """
    整合结构化查表结果和 RAG 生成结果。

    参数：
        dispatch_results: [dispatch_structured(s) for s in structured_list] 的结果列表
        rag_result: rag_query() 的返回结果（RAGResult）
        rag_queries_raw: 原始 RAG 子问题列表（用于 prompt 参考）
        llm_service: LLM 服务实例，用于生成整合回答；为 None 时走 fallback 合并
        history_summary: 历史对话压缩摘要
    返回：
        MergedOutput：整合后的回答
    """
    settings = get_settings()
    structured_texts = _format_dispatch_results(dispatch_results)
    rag_text = getattr(rag_result, "answer", "") or ""

    if llm_service is None:
        return MergedOutput(answer=_fallback_merge(structured_texts, rag_text))

    prompt = _build_merge_prompt(structured_texts, rag_text, rag_queries_raw, history_summary)
    messages = [{"role": "user", "content": prompt}]

    try:
        resp = await llm_service.acreate(
            messages=messages,
            model=settings.intent_llm_model or "hunyuan",
            temperature=0.3,
            max_tokens=1024,
        )
        content = extract_content(resp)
        if content:
            sources = list(getattr(rag_result, "sources", []) or [])
            usage = extract_usage(resp)
            return MergedOutput(answer=content.strip(), sources=sources, usage=usage)
    except Exception as e:
        if settings.debug:
            print(f"[merge_output] error: {e!r}")

    return MergedOutput(answer=_fallback_merge(structured_texts, rag_text))


def _format_dispatch_results(results: List[Any]) -> List[str]:
    texts = []
    for r in results:
        if not getattr(r, "found", False):
            texts.append("未找到相关信息")
        else:
            texts.append(getattr(r, "content", "") or "")
    return texts


def _build_merge_prompt(
    structured_texts: List[str],
    rag_text: str,
    rag_queries_raw: List[str],
    history_summary: str,
) -> str:
    parts = ["你是一个问答整合助手。以下是用户提问的多个来源答案，请组织成连贯的回答。", ""]

    if structured_texts:
        parts.append("【结构化查询结果】")
        for i, t in enumerate(structured_texts, 1):
            parts.append(f"{i}. {t}")
        parts.append("")

    if rag_text:
        parts.append("【政策知识库检索结果】")
        parts.append(rag_text)
        parts.append("")

    if rag_queries_raw:
        parts.append(f"原始问题：{'；'.join(rag_queries_raw)}")

    if history_summary:
        parts.append(f"历史对话摘要：{history_summary}")

    parts.append("")
    parts.append(
        "要求：1）只回答用户明确关心的问题，不要罗列无关的日程阶段或其他无关信息；"
        "2）结构化查询结果与政策知识库检索结果如有冲突，以政策知识库（RAG）的详细描述为准；"
        "3）如果两类信息可以互补，请自然整合，不要分别罗列；"
        "4）只输出回答正文，不要解释来源或思路。"
    )
    return "\n".join(parts)


def _fallback_merge(structured_texts: List[str], rag_text: str) -> str:
    parts = []
    for t in structured_texts:
        if t and "未找到" not in t:
            parts.append(t)
    if rag_text:
        parts.append(rag_text)
    return "\n\n".join(parts) if parts else "未找到相关信息"
