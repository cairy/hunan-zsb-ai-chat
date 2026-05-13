"""SSE 单轮流程：会话初始化 → 意图路由 → 流式生成 → 落库。

db 会话在 resolve 阶段后关闭；LLM 生成期间不持有连接；
落库（persist）在生成完毕后用第二次短事务完成。
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncGenerator

import services.infra.database as _db
from config.typed_settings import get_settings
from repositories.message_repo import MessageRepository
from repositories.session_repo import SessionRepository
from services.domain.chat.turn.trace_helpers import (
    bind_chat_trace,
    log_chat_phase,
    save_assistant_message,
)
from services.domain.chat.turn.ai_completion import generate_mock_answer, merge_token_usage
from services.domain.chat.turn.intent_router import run_resolve
from services.domain.chat.turn.limits import resolve_chat_limits
from services.domain.chat.turn.rag_prompt_builder import build_rag_payload
from services.domain.chat.turn.session_setup import run_user_turn_prelude
from services.domain.chat.types import ChatRuntimeDeps, TurnExecutionResult
from services.core.postprocess.answer_postprocess import (
    StreamingAnswerSanitizer,
    sanitize_answer_text,
)
from services.errors import SessionExpiredError

logger = logging.getLogger("chat.stream")


def sse_event(event_type: str, data: dict) -> str:
    """格式化 SSE 事件帧。"""
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _usage_payload(usage: dict) -> dict:
    return {
        "prompt_tokens": int(usage.get("prompt_tokens", 0)),
        "completion_tokens": int(usage.get("completion_tokens", 0)),
        "total_tokens": int(usage.get("total_tokens", 0)),
    }


async def run_stream_turn(
    *,
    deps: ChatRuntimeDeps,
    session_id: str,
    message: str,
    user_id: str = "",
    client_request_id: str | None = None,
    request_started: float = 0.0,
) -> AsyncGenerator[str, None]:
    start_time = request_started or time.time()
    turn_result: TurnExecutionResult | None = None
    pending_stream_error: tuple[str, str] | None = None

    # 短事务：会话初始化 + 意图路由；连接在 resolve 结束后释放。
    with _db.get_db_session() as db_session:
        session_repo = SessionRepository(db_session)
        message_repo = MessageRepository(db_session)

        t_run0 = time.time()
        prelude = run_user_turn_prelude(
            session_id_in=session_id,
            user_id=user_id,
            message=message,
            client_request_id=client_request_id,
            session_repo=session_repo,
            message_repo=message_repo,
            db_session=db_session,
        )
        resolved_session_id = prelude.session_id
        prelude_ms = int((time.time() - t_run0) * 1000)

        with bind_chat_trace(
            session_id=resolved_session_id,
            client_request_id=client_request_id,
        ):
            log_chat_phase(
                "prelude",
                prelude_ms,
                detail="会话准备",
                session_replaced=prelude.session_replaced,
            )

            if prelude.stream_error:
                log_chat_phase(
                    "abort",
                    0,
                    detail="流式错误",
                    reason="stream_error",
                    code=prelude.stream_error[0],
                )
                pending_stream_error = prelude.stream_error
            elif prelude.idempotent_replay:
                cached = prelude.idempotent_replay
                log_chat_phase("short_circuit", 0, detail="幂等缓存命中", kind="idempotent_replay")
                turn_result = TurnExecutionResult(
                    session_id=resolved_session_id,
                    session_replaced=prelude.session_replaced,
                    handled=True,
                    idempotent_replay=True,
                    message_id=cached["message_id"],
                    answer=sanitize_answer_text(cached["answer"]),
                    sources=cached.get("sources") or [],
                    usage={
                        "prompt_tokens": cached["usage"].get("prompt_tokens", 0),
                        "completion_tokens": cached["usage"].get("completion_tokens", 0),
                        "total_tokens": cached["usage"].get("total_tokens", 0),
                    },
                    latency_ms=int(cached.get("latency_ms", 0) or 0),
                )
            elif prelude.chat_error:
                log_chat_phase("abort", 0, detail="聊天错误", reason="chat_error")
                raise prelude.chat_error
            else:
                session_row = session_repo.get_by_id(resolved_session_id)
                if not session_row:
                    log_chat_phase("abort", 0, detail="会话不存在", reason="session_missing")
                    raise SessionExpiredError("会话不存在")

                t_resolve0 = time.time()
                turn = await run_resolve(
                    db_session=db_session,
                    session_row=session_row,
                    user_text=message,
                    intent_backend=getattr(deps, "intent_backend", None),
                    llm_service=deps.llm_service,
                )
                log_chat_phase(
                    "resolve",
                    int((time.time() - t_resolve0) * 1000),
                    detail="意图命中" if turn.handled else "意图未命中",
                    handled=turn.handled,
                )

                log_chat_phase(
                    "turn_total",
                    int((time.time() - request_started) * 1000),
                    detail="整轮完成",
                    path="stream_resolve",
                )

                turn_result = TurnExecutionResult(
                    session_id=resolved_session_id,
                    session_replaced=prelude.session_replaced,
                    handled=turn.handled,
                    idempotent_replay=False,
                    answer=sanitize_answer_text(turn.answer or ""),
                    sources=list(turn.sources or []),
                    usage=dict(turn.intent_usage or {}),
                    intent_type=turn.intent_type,
                )

    if pending_stream_error:
        code, msg = pending_stream_error
        yield sse_event("error", {"code": code, "message": msg})
        return

    assert turn_result is not None

    # 以下不再持有上一轮 db 会话。
    async for chunk in _stream_answer_events(
        deps=deps,
        turn_result=turn_result,
        message=message,
        start_time=start_time,
        client_request_id=client_request_id,
    ):
        yield chunk


async def _stream_answer_events(
    *,
    deps: ChatRuntimeDeps,
    turn_result: TurnExecutionResult,
    message: str,
    start_time: float,
    client_request_id: str | None,
) -> AsyncGenerator[str, None]:
    retrieval_elapsed_ms = 0
    llm_started = None
    first_token_ms = None
    with bind_chat_trace(
        session_id=turn_result.session_id,
        client_request_id=client_request_id,
    ):
        try:
            start_data = {
                "session_id": turn_result.session_id,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            if turn_result.session_replaced:
                start_data["session_replaced"] = True
            yield sse_event("start", start_data)

            if turn_result.idempotent_replay:
                if turn_result.sources:
                    yield sse_event("sources", {"sources": turn_result.sources})
                if turn_result.answer:
                    yield sse_event("delta", {"content": turn_result.answer})
                usage = turn_result.usage or {}
                yield sse_event(
                    "end",
                    {
                        "usage": _usage_payload(usage),
                        "latency_ms": int(turn_result.latency_ms),
                        "idempotent_replay": True,
                    },
                )
                log_chat_phase(
                    "sse_short_circuit",
                    int(turn_result.latency_ms),
                    detail="SSE幂等缓存",
                    kind="idempotent_replay",
                )
                return

            if turn_result.handled:
                full_answer = sanitize_answer_text(turn_result.answer)
                sources = turn_result.sources or []
                if sources:
                    yield sse_event("sources", {"sources": sources})
                if full_answer:
                    yield sse_event("delta", {"content": full_answer})
                latency_ms = int((time.time() - start_time) * 1000)
                with _db.get_db_session() as db_session:
                    save_assistant_message(
                        MessageRepository(db_session),
                        session_id=turn_result.session_id,
                        answer=full_answer,
                        latency_ms=latency_ms,
                        usage=turn_result.usage or {},
                        sources=sources,
                        use_mock_fallback=deps.use_mock_fallback,
                    )
                yield sse_event(
                    "end",
                    {
                        "usage": _usage_payload(turn_result.usage or {}),
                        "latency_ms": latency_ms,
                    },
                )
                log_chat_phase(
                    "sse_intent_only",
                    latency_ms,
                    detail="SSE意图直接应答",
                    handled=True,
                )
                return

            use_rag_effective = (
                deps.use_rag
                and deps.knowledge_service is not None
                and not deps.use_mock_fallback
                and bool(deps.llm_service)
            )
            chat_limits = (
                resolve_chat_limits(turn_result.intent_type) if turn_result.intent_type else None
            )
            rag_t0 = time.time()
            try:
                sp_trimmed, ctx_trimmed, sources, _hist = await build_rag_payload(
                    knowledge_service=deps.knowledge_service,
                    use_rag=use_rag_effective,
                    message=message,
                    session_id=turn_result.session_id,
                    db_session=None,
                    history_limit=chat_limits.history_limit if chat_limits else None,
                    max_tokens=chat_limits.max_tokens if chat_limits else None,
                )
            except Exception as e:
                logger.warning(
                    "RAG 检索失败，回退到基础模式: %s",
                    e,
                    exc_info=True,
                )
                sp_trimmed, ctx_trimmed, sources, _hist = await build_rag_payload(
                    knowledge_service=deps.knowledge_service,
                    use_rag=False,
                    message=message,
                    session_id=turn_result.session_id,
                    db_session=None,
                    history_limit=chat_limits.history_limit if chat_limits else None,
                    max_tokens=chat_limits.max_tokens if chat_limits else None,
                )
            retrieval_elapsed_ms = int((time.time() - rag_t0) * 1000)
            log_chat_phase(
                "rag_build_payload",
                retrieval_elapsed_ms,
                detail="RAG检索",
                use_rag=use_rag_effective,
            )

            if sources:
                yield sse_event("sources", {"sources": sources})

            full_answer = ""
            stream_sanitizer = StreamingAnswerSanitizer()
            stream_usage: dict = {}
            intent_usage = turn_result.usage or {}

            if deps.use_mock_fallback or not deps.llm_service:
                answer = generate_mock_answer(message)
                yield sse_event("delta", {"content": answer})
                full_answer = answer
            else:
                llm_started = time.time()
                _s = get_settings()
                async for chunk in deps.llm_service.chat_completion_stream(
                    messages=ctx_trimmed,
                    model=_s.llm_model,
                    temperature=_s.llm_temperature,
                    top_p=_s.llm_top_p,
                    max_tokens=chat_limits.max_tokens if chat_limits else _s.llm_max_tokens,
                    system_prompt=sp_trimmed,
                    seed=_s.llm_seed,
                    stream_usage=stream_usage,
                ):
                    safe_chunk = stream_sanitizer.push(chunk)
                    if not safe_chunk:
                        continue
                    full_answer += safe_chunk
                    if first_token_ms is None and llm_started is not None:
                        first_token_ms = int((time.time() - llm_started) * 1000)
                    yield sse_event("delta", {"content": safe_chunk})

                tail_chunk = stream_sanitizer.flush()
                if tail_chunk:
                    full_answer += tail_chunk
                    if first_token_ms is None and llm_started is not None:
                        first_token_ms = int((time.time() - llm_started) * 1000)
                    yield sse_event("delta", {"content": tail_chunk})

            latency_ms = int((time.time() - start_time) * 1000)
            merged_usage = merge_token_usage(intent_usage, stream_usage)
            llm_wall_ms = int((time.time() - llm_started) * 1000) if llm_started else 0
            log_chat_phase(
                "llm_stream",
                llm_wall_ms,
                detail="LLM流式生成",
                first_token_ms=first_token_ms or 0,
            )

            with _db.get_db_session() as db_session:
                t_p0 = time.time()
                save_assistant_message(
                    MessageRepository(db_session),
                    session_id=turn_result.session_id,
                    answer=full_answer,
                    latency_ms=latency_ms,
                    usage=merged_usage if merged_usage else {},
                    sources=sources,
                    use_mock_fallback=deps.use_mock_fallback,
                )
                log_chat_phase(
                    "sse_persist", int((time.time() - t_p0) * 1000), detail="SSE消息落库"
                )

            yield sse_event(
                "end",
                {
                    "usage": _usage_payload(merged_usage),
                    "latency_ms": latency_ms,
                },
            )

            log_chat_phase(
                "sse_turn_total",
                latency_ms,
                detail="SSE整轮完成",
                retrieval_ms=retrieval_elapsed_ms,
                llm_ms=llm_wall_ms,
                first_token_ms=first_token_ms or 0,
            )
        except Exception as e:
            logger.exception("流式处理失败: %s", e)
            yield sse_event("error", {"code": "STREAM_ERROR", "message": str(e)})


__all__ = ["run_stream_turn", "sse_event"]
