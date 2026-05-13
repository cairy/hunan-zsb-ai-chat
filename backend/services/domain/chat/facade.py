"""聊天单轮入口（JSON 与 SSE 共用）。

链路总览：
    HTTP 路由 → execute_json_turn   → turn/json_turn.py
                                       prelude → resolve → execute → persist
              → execute_stream_turn → turn/stream_turn.py
                                       prelude → resolve → 流式生成 → persist

两条路径在 prelude（会话解析）和 resolve（意图路由）阶段共用同一套逻辑，
执行与响应格式化彼此独立。
"""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator

from services.domain.chat.turn.json_turn import run_json_turn
from services.domain.chat.turn.stream_turn import run_stream_turn, sse_event
from services.domain.chat.types import ChatRuntimeDeps
from services.errors import BadRequestError, ServiceError


def validate_user_message(message: str) -> str:
    """校验并返回清洗后的用户输入。"""
    msg = message.strip() if message else ""
    if not msg:
        raise BadRequestError("消息内容不能为空")
    if len(msg) > 500:
        raise BadRequestError("消息长度不能超过500字符")
    return msg


async def execute_json_turn(
    *,
    deps: ChatRuntimeDeps,
    session_id: str,
    message: str,
    user_id: str,
    client_request_id: str | None,
    request_started: float,
) -> dict:
    """执行非流式单轮并返回 JSON。"""
    cleaned = validate_user_message(message)
    return await run_json_turn(
        deps=deps,
        session_id=session_id,
        message=cleaned,
        user_id=user_id,
        client_request_id=client_request_id,
        request_started=request_started,
    )


async def execute_stream_turn(
    *,
    deps: ChatRuntimeDeps,
    session_id: str,
    message: str,
    user_id: str = "",
    client_request_id: str | None = None,
) -> AsyncGenerator[str, None]:
    """执行流式单轮并输出 SSE。"""
    start_time = time.time()
    try:
        cleaned = validate_user_message(message)
    except ServiceError as exc:
        yield sse_event("error", {"code": exc.code, "message": str(exc)})
        return

    try:
        async for line in run_stream_turn(
            deps=deps,
            session_id=session_id,
            message=cleaned,
            user_id=user_id,
            client_request_id=client_request_id,
            request_started=start_time,
        ):
            yield line
    except ServiceError as exc:
        yield sse_event("error", {"code": exc.code, "message": str(exc)})
    except Exception as exc:
        yield sse_event("error", {"code": "STREAM_ERROR", "message": str(exc)})


__all__ = ["execute_json_turn", "execute_stream_turn", "validate_user_message"]
