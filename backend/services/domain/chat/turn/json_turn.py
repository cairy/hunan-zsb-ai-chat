"""JSON 单轮流程：幂等锁 → 会话初始化 → 意图路由 → 执行 → 落库 → 返回响应。"""

from __future__ import annotations

import asyncio
import time
import services.infra.database as _db
from repositories.message_repo import MessageRepository
from repositories.session_repo import SessionRepository
from services.domain.chat.turn.trace_helpers import (
    bind_chat_trace,
    log_chat_phase,
    save_assistant_message,
)
from services.domain.chat.turn.intent_router import execute_ai_completion, run_resolve
from services.domain.chat.turn.session_setup import (
    normalize_client_request_id,
    run_user_turn_prelude,
)
from services.domain.chat.types import ChatRuntimeDeps, TurnExecutionResult
from services.core.postprocess.answer_postprocess import sanitize_answer_text
from services.errors import SessionExpiredError

# 同一进程内：相同 (user_id, session_id, client_request_id) 的 JSON 请求串行化，
# 避免并发双写 user 行时仅命中 IntegrityError、整轮尚未落库导致无法幂等回放。
_json_turn_locks: dict[tuple[str, str, str], asyncio.Lock] = {}
_json_turn_locks_guard = asyncio.Lock()


async def _acquire_json_turn_lock(
    user_id: str,
    session_id: str,
    client_request_id: str | None,
) -> asyncio.Lock | None:
    # 仅当 client_request_id 存在时加锁。
    # 同一进程内相同 (user_id, session_id, client_request_id) 的并发 JSON 请求串行化，
    # 防止双写导致 user 行 IntegrityError 而错过幂等回放。
    rid = normalize_client_request_id(client_request_id)
    if not rid:
        return None
    key = (user_id or "", (session_id or "").strip(), rid)
    async with _json_turn_locks_guard:
        if key not in _json_turn_locks:
            _json_turn_locks[key] = asyncio.Lock()
        return _json_turn_locks[key]


def _build_turn_json_body(result: TurnExecutionResult) -> dict:
    """构建 `/chat` 响应体。"""
    body = {
        "session_id": result.session_id,
        "message_id": result.message_id,
        "answer": result.answer,
        "sources": result.sources or [],
        "usage": result.usage or {},
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if result.session_replaced:
        body["session_replaced"] = True
    if result.idempotent_replay:
        body["idempotent_replay"] = True
    return body


async def run_json_turn(
    *,
    deps: ChatRuntimeDeps,
    session_id: str,
    message: str,
    user_id: str,
    client_request_id: str | None,
    request_started: float,
) -> dict:
    """
    JSON 路径四阶段：
      1. session_setup  会话解析、幂等回放、写 user 行
      2. intent_router  意图识别 + 分派（DATA_QUERY / KNOWLEDGE_QUERY / HYBRID）
      3. execute        可选 LLM 生成（handled=False 时）
      4. persist        写 assistant 行
    """
    turn_lock = await _acquire_json_turn_lock(user_id, session_id, client_request_id)

    async def _run() -> dict:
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
                    return _build_turn_json_body(
                        TurnExecutionResult(
                            session_id=resolved_session_id,
                            session_replaced=prelude.session_replaced,
                            handled=False,
                            idempotent_replay=False,
                            stream_error=prelude.stream_error,
                        )
                    )

                if prelude.idempotent_replay:
                    cached = prelude.idempotent_replay
                    log_chat_phase(
                        "short_circuit", 0, detail="幂等缓存命中", kind="idempotent_replay"
                    )
                    return _build_turn_json_body(
                        TurnExecutionResult(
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
                    )

                if prelude.chat_error:
                    log_chat_phase("abort", 0, detail="聊天错误", reason="chat_error")
                    raise prelude.chat_error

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

                ai_started = time.time()
                if turn.handled:
                    answer = sanitize_answer_text(turn.answer or "")
                    sources = list(turn.sources or [])
                    usage = dict(turn.intent_usage or {})
                    latency_ms = int((time.time() - ai_started) * 1000)
                    used_mock = deps.use_mock_fallback
                    log_chat_phase("intent_only", latency_ms, detail="意图直接应答")
                else:
                    answer, sources, usage, latency_ms, used_mock = await execute_ai_completion(
                        deps=deps,
                        session_id=resolved_session_id,
                        message=message,
                        db_session=db_session,
                        intent_usage=turn.intent_usage,
                        intent_type=turn.intent_type,
                    )
                    log_chat_phase(
                        "execute_answer",
                        latency_ms,
                        detail="大模型生成",
                        use_mock_fallback=used_mock,
                    )

                t_persist0 = time.time()
                ai_msg = save_assistant_message(
                    message_repo,
                    session_id=resolved_session_id,
                    answer=answer,
                    latency_ms=latency_ms,
                    usage=usage,
                    sources=sources,
                    use_mock_fallback=used_mock,
                )
                log_chat_phase("persist", int((time.time() - t_persist0) * 1000), detail="消息落库")

                log_chat_phase(
                    "turn_total",
                    int((time.time() - request_started) * 1000),
                    detail="整轮完成",
                    path="json",
                    ai_wall_ms=int((time.time() - ai_started) * 1000),
                )

                result = TurnExecutionResult(
                    session_id=resolved_session_id,
                    session_replaced=prelude.session_replaced,
                    handled=turn.handled,
                    idempotent_replay=False,
                    message_id=ai_msg.message_id,
                    answer=answer,
                    sources=sources,
                    usage=usage,
                    latency_ms=latency_ms,
                    intent_type=turn.intent_type,
                )
        return _build_turn_json_body(result)

    if turn_lock is not None:
        async with turn_lock:
            return await _run()
    return await _run()


__all__ = ["run_json_turn", "_build_turn_json_body"]
