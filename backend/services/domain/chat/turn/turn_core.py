"""JSON 与 SSE 单轮流程的共享阶段：prelude + resolve。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Tuple

from repositories.message_repo import MessageRepository
from repositories.session_repo import SessionRepository
from services.domain.chat.types import ChatRuntimeDeps, TurnOutcome
from services.domain.chat.turn.trace_helpers import bind_chat_trace, log_chat_phase
from services.domain.chat.turn.intent_router import run_resolve
from services.domain.chat.turn.session_setup import (
    run_user_turn_prelude,
)
from services.errors import SessionExpiredError


@dataclass
class TurnCoreResult:
    """prelude + resolve 阶段的共享结果。

    调用方根据 shortcut 字段判断后续行为：
    - ``stream_error`` 非空 → SSE 路径 yield error / JSON 路径返回 error 体
    - ``idempotent_replay`` 非空 → 直接返回缓存结果
    - ``chat_error`` 非空 → 抛出异常
    - 以上皆空 → ``turn`` 为 ``TurnOutcome``，进入正常 execute 阶段
    """

    resolved_session_id: str
    session_replaced: bool
    turn: TurnOutcome | None = None
    stream_error: Tuple[str, str] | None = None
    idempotent_replay: dict | None = None
    chat_error: Exception | None = None


async def run_prelude_and_resolve(
    deps: ChatRuntimeDeps,
    session_id: str,
    message: str,
    user_id: str,
    client_request_id: str | None,
    db_session: Any,
) -> TurnCoreResult:
    """共享阶段：会话准备 → 意图识别。

    返回 ``TurnCoreResult``；调用方根据 shortcut 字段判断后续行为。
    """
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
            return TurnCoreResult(
                resolved_session_id=resolved_session_id,
                session_replaced=prelude.session_replaced,
                stream_error=prelude.stream_error,
            )

        if prelude.idempotent_replay:
            return TurnCoreResult(
                resolved_session_id=resolved_session_id,
                session_replaced=prelude.session_replaced,
                idempotent_replay=prelude.idempotent_replay,
            )

        if prelude.chat_error:
            return TurnCoreResult(
                resolved_session_id=resolved_session_id,
                session_replaced=prelude.session_replaced,
                chat_error=prelude.chat_error,
            )

        session_row = session_repo.get_by_id(resolved_session_id)
        if not session_row:
            log_chat_phase("abort", 0, detail="会话不存在", reason="session_missing")
            raise SessionExpiredError("会话不存在")

        t_resolve0 = time.time()
        turn = await run_resolve(
            db_session=db_session,
            session_row=session_row,
            user_text=message,
            llm_service=deps.llm_service,
        )
        log_chat_phase(
            "resolve",
            int((time.time() - t_resolve0) * 1000),
            detail="意图命中" if turn.handled else "意图未命中",
            handled=turn.handled,
        )

        return TurnCoreResult(
            resolved_session_id=resolved_session_id,
            session_replaced=prelude.session_replaced,
            turn=turn,
        )


def build_idempotent_turn_result(
    cached: dict,
    resolved_session_id: str,
    session_replaced: bool,
) -> Any:
    """从幂等缓存数据构建 ``TurnExecutionResult``。"""
    from services.domain.chat.types import TurnExecutionResult
    from services.core.postprocess.answer_postprocess import sanitize_answer_text

    return TurnExecutionResult(
        session_id=resolved_session_id,
        session_replaced=session_replaced,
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
