"""
单轮聊天在「解析会话 + 幂等 + 写 user 行」阶段后的编排逻辑。

prelude 已在 session_setup 完成；此处构建 ``IntentContext``、调用 ``resolve_intent``，
再按意图类型分派：

- ``DATA_QUERY``：仅本地表查询，resolve 内出最终 ``answer``（含缺槽仅返回引导话术）。
- ``KNOWLEDGE_QUERY``：仅政策库问答，返回 ``handled=False``，由调用层再调 ``execute_ai_completion``。
- ``HYBRID``：查表与 RAG 并行，resolve 内 ``execute_rag_with_merge`` 出最终 ``answer``。

对外暴露 ``run_resolve`` 与 ``execute_ai_completion``。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from sqlmodel import Session

from models.db_models import SessionModel
from services.domain.chat.types import ChatRuntimeDeps, TurnOutcome
from services.domain.chat.turn.ai_completion import get_ai_response, merge_token_usage
from services.domain.chat.turn.limits import resolve_chat_limits
from services.core.types import IntentContext, IntentResult, IntentType, RecognizedIntent
from services.domain.intent import resolve_intent
from services.domain.chat.turn.session_setup import _compress_history
from services.core.postprocess.answer_postprocess import sanitize_answer_text


async def run_resolve(
    *,
    db_session: Session,
    session_row: SessionModel,
    user_text: str,
    llm_service: Any = None,
) -> TurnOutcome:
    """
    决策阶段：IntentContext 构建（含上轮 metadata 中的 last_intent）→ 意图识别 → 分支处理。
    """
    messages = getattr(session_row, "messages", []) or []
    history_summary = _compress_history(messages)

    # 构建 IntentContext（从 session metadata 读取上轮 last_intent）
    last_intent: Optional[RecognizedIntent] = None
    meta = session_row.meta
    li_dict = None
    if meta:
        li_dict = meta.get("last_recognized_intent") or meta.get("last_structured_intent")
    if li_dict:
        last_intent = RecognizedIntent.from_dict(li_dict)

    context = IntentContext(
        history_summary=history_summary,
        last_intent=last_intent,
        last_user_text=user_text,
    )

    # 意图识别（IntentContext 版本）
    intent: IntentResult = await resolve_intent(
        user_text=user_text,
        context=context,
        llm_service=llm_service,
    )

    # 分支处理
    return await _dispatch_intent(intent, db_session, user_text, context, llm_service=llm_service)


async def _dispatch_intent(
    intent: IntentResult,
    db_session: Session,
    user_text: str,
    context: IntentContext,
    llm_service: Any = None,
) -> TurnOutcome:
    """根据 IntentResult 类型分派到对应的执行器。"""
    # DATA_QUERY：命中本地表（科目/日程/院校/专本对应），直接查表，不调 LLM。
    # KNOWLEDGE_QUERY：政策类问题，返回 handled=False，由调用层在 execute 阶段调 LLM。
    # HYBRID：查表 + RAG 并行，resolve 内由 merge_output 合并为单一答案。
    if intent.type == IntentType.DATA_QUERY:
        return await _handle_data_query(intent, db_session, user_text, context)
    elif intent.type == IntentType.KNOWLEDGE_QUERY:
        return await _handle_knowledge_query(intent)
    else:
        return await _handle_hybrid(intent, db_session, user_text, context, llm_service=llm_service)


async def _handle_data_query(
    intent: IntentResult,
    db_session: Session,
    user_text: str,
    context: IntentContext,
) -> TurnOutcome:
    """处理单一结构化查询（DATA_QUERY）。"""
    from services.domain.structured.dispatcher import dispatch
    from services.domain.chat.turn.formatter import format_structured_results

    recognized_list = intent.recognized or []

    # 缺槽：返回补槽引导话术
    if intent.missing_slots and intent.fill_prompt:
        return TurnOutcome(
            handled=True,
            use_rag=False,
            answer=intent.fill_prompt,
            sources=[],
            intent_usage=dict(intent.usage),
            requires_slot_fill=True,
            intent_type=intent.type,
        )

    dispatch_results = []
    for ri in recognized_list:
        result = dispatch([ri], db_session)
        dispatch_results.append(result)

    # 检查是否有未找到（保留各结果中的用户可见正文，如专本上平台说明）
    not_found_results = [r for r in dispatch_results if not r.found]
    if not_found_results and len(not_found_results) == len(dispatch_results):
        combined = format_structured_results(dispatch_results)
        fallback = "未找到该院校/专业的信息"
        answer_out = combined if combined and combined != "未找到相关信息" else fallback
        return TurnOutcome(
            handled=True,
            use_rag=False,
            answer=answer_out,
            sources=[],
            intent_usage=dict(intent.usage),
            intent_type=intent.type,
        )
    elif not_found_results:
        formatted = format_structured_results(dispatch_results)
        return TurnOutcome(
            handled=True,
            use_rag=False,
            answer=f"部分院校/专业信息未找到\n\n{formatted}",
            sources=[],
            intent_usage=dict(intent.usage),
            intent_type=intent.type,
        )

    return TurnOutcome(
        handled=True,
        use_rag=False,
        answer=format_structured_results(dispatch_results),
        sources=[],
        intent_usage=dict(intent.usage),
        intent_type=intent.type,
    )


async def _handle_knowledge_query(
    intent: IntentResult,
) -> TurnOutcome:
    """KNOWLEDGE_QUERY：resolve 不生成正文，由编排层 execute_ai_completion / get_ai_response 完成。"""
    return TurnOutcome(
        handled=False,
        use_rag=True,
        answer="",
        sources=[],
        intent_usage=dict(intent.usage),
        intent_type=intent.type,
    )


def _infer_stage_hint_from_query(query: str) -> str | None:
    """根据用户查询推断关键日程 stage_hint，用于 HYBRID 中 key_schedule 的过滤。"""
    if not query:
        return None
    # 按优先级匹配：越具体的放前面
    if "准考证" in query:
        return "准考证"
    if "成绩" in query or "录取" in query:
        return "成绩录取查询"
    if "志愿征集" in query:
        return "志愿征集"
    if "志愿" in query:
        return "志愿"
    if "报名" in query or "注册" in query:
        return "报名注册"
    return None


async def _handle_hybrid(
    intent: IntentResult,
    db_session: Session,
    user_text: str,
    context: IntentContext,
    llm_service: Any = None,
) -> TurnOutcome:
    """处理 HYBRID：结构化查询 + RAG 检索，直接由 LLM 整合为单一答案（不再走独立的 merge_output LLM）。"""
    import asyncio

    from services.domain.structured.dispatcher import dispatch
    from services.domain.intent.slot_detection import detect_missing_slots
    from services.core.rag.retrieval import get_retrieval_service
    from config.app import RAG_TOP_K
    from config.typed_settings import get_settings
    from services.domain.chat.turn.formatter import format_structured_results

    # 1) 准备结构化查询参数（同步，快）
    recognized_list = list(intent.recognized or [])
    for ri in recognized_list:
        detect_missing_slots(ri)
        if ri.primary == "key_schedule" and not (ri.slots or {}).get("stage_hint"):
            hint = _infer_stage_hint_from_query(intent.rag_query or user_text)
            if hint:
                ri.slots = dict(ri.slots or {})
                ri.slots["stage_hint"] = hint

    # 2) 并行：RAG 检索（异步，不依赖 db） + 结构化查询（同步，依赖 db_session）
    query = intent.rag_query or user_text
    retrieval = get_retrieval_service()
    rag_task = asyncio.create_task(
        retrieval.search(query=query, top_k=RAG_TOP_K or 3, return_context=False)
    )

    dispatch_results = []
    for ri in recognized_list:
        result = dispatch([ri], db_session)
        dispatch_results.append(result)

    hits = []
    try:
        out = await rag_task
        hits = out[0] if isinstance(out, tuple) else out
    except Exception:
        pass

    # 3) 构建精简整合 prompt
    structured_summary = format_structured_results(dispatch_results)
    rag_snippets = []
    for h in hits[:3]:
        content = getattr(h, "content", "") or ""
        title = (getattr(h, "metadata", {}) or {}).get("document_title", "")
        if content:
            rag_snippets.append(f"[{title}]\n{content[:250]}")

    parts = ["你是湖南省统招专升本政策助手。请基于以下信息，用简洁准确的语言回答用户问题。", ""]
    if structured_summary and "未找到" not in structured_summary:
        parts.append("【日程信息】")
        parts.append(structured_summary)
        parts.append("")
    if rag_snippets:
        parts.append("【政策原文摘录】")
        parts.extend(rag_snippets)
        parts.append("")
    parts.append(f"用户问题：{query}")
    parts.append("要求：只回答用户关心的问题，不要罗列无关日程阶段。用简洁条目式回答。")
    prompt = "\n".join(parts)

    # 4) 直接调用 LLM（单次调用，替代原来的 intent + merge 两次调用）
    answer = ""
    usage: dict = {}
    if llm_service:
        try:
            _s = get_settings()
            resp = await llm_service.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=_s.llm_model,
                temperature=0.1,
                max_tokens=768,
            )
            answer = resp.get("answer", "").strip()
            usage = dict(resp.get("usage", {}))
        except Exception:
            pass

    # 5) fallback：LLM 失败时拼接结构化结果与 RAG 摘录
    if not answer:
        fb_parts = []
        if structured_summary and "未找到" not in structured_summary:
            fb_parts.append(structured_summary)
        fb_parts.extend(rag_snippets)
        answer = "\n\n".join(fb_parts) if fb_parts else "未找到相关信息"

    return TurnOutcome(
        handled=True,
        use_rag=False,
        answer=answer,
        sources=[{"title": s.split("]")[0][1:] if "]" in s else "", "snippet": s} for s in rag_snippets],
        intent_usage=usage,
        intent_type=intent.type,
    )


async def execute_ai_completion(
    *,
    deps: ChatRuntimeDeps,
    session_id: str,
    message: str,
    db_session: Any,
    intent_usage: Optional[Dict[str, int]] = None,
    intent_type: IntentType | None = None,
) -> tuple[str, list[dict], dict, int, bool]:
    """
    当意图识别为 KNOWLEDGE_QUERY / HYBRID 且 turn.handled=False 时，
    由编排层调用此函数完成 RAG/LLM 生成。

    返回 (answer, sources, usage, latency_ms, used_mock_fallback)。
    """
    allow_cache = True
    chat_limits = resolve_chat_limits(intent_type) if intent_type else None
    ai_result = await get_ai_response(
        llm_service=deps.llm_service,
        knowledge_service=deps.knowledge_service,
        use_mock_fallback=deps.use_mock_fallback,
        use_rag=deps.use_rag,
        session_id=session_id,
        message=message,
        db_session=db_session,
        allow_answer_cache=allow_cache,
        response_cache=deps.response_cache,
        chat_limits=chat_limits,
    )
    answer = sanitize_answer_text(ai_result.get("answer", ""))
    sources = ai_result.get("sources", [])
    merged_usage = merge_token_usage(intent_usage, ai_result.get("usage", {}))
    latency_ms = int(ai_result.get("latency_ms", 0) or 0)
    return answer, sources, merged_usage, latency_ms, deps.use_mock_fallback


__all__ = ["run_resolve", "execute_ai_completion", "_handle_hybrid"]
