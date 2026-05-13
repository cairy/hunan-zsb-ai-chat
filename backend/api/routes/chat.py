"""聊天、会话与流式 SSE 路由。

新手阅读顺序：
  1. 本文件路由函数 → 2. facade.py（模块级 `execute_json_turn` / `execute_stream_turn`）
  → 3. turn/json_turn.py 或 turn/stream_turn.py（完整单轮流程）
  → 4. turn/intent_router.py（意图识别与三条分支）
  → 5. turn/execute/（三条分支的具体执行逻辑）
"""

from __future__ import annotations

import logging
import time
from typing import AsyncGenerator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from api.deps import ChatRuntimeDepsDep
from api.schemas.chat import ChatRequest, CreateSessionRequest
from services.domain.chat.facade import execute_json_turn, execute_stream_turn
from services.errors import ChatProcessingError, ServiceError
from services.infra.session.api import (
    create_chat_session,
    get_chat_messages,
    list_quick_actions,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chat"])


@router.post("/chat")
async def chat(request: ChatRequest, deps: ChatRuntimeDepsDep):
    """
    发送聊天消息（推荐集成以本接口或 /chat/stream 为主，不必先调 POST /sessions）。

    约定：client 可省略 session_id 或传本地缓存；若已失效/不存在/已过期，服务端会
    自动新建会话并落库，响应中返回有效 session_id，并在替换场景包含 session_replaced。
    """
    request_started = time.time()
    try:
        return await execute_json_turn(
            deps=deps,
            session_id=request.session_id or "",
            message=request.message,
            user_id=request.user_id or "",
            client_request_id=request.client_request_id,
            request_started=request_started,
        )
    except ServiceError:
        raise
    except Exception as e:
        # 业务侧未识别异常：完整堆栈进日志（含 request_id），响应只回稳定文案，避免
        # 把内部错误信息（堆栈片段、SQL、第三方报错）暴露给客户端。
        logger.exception("处理聊天请求失败")
        raise ChatProcessingError("处理聊天请求失败") from e


@router.post("/sessions")
async def create_session(request: CreateSessionRequest):
    """
    显式创建新会话（可选）。

    主路径为直接 chat/chat.stream：由服务端在需要时建会话。本接口用于需要提前建号、
    写入元数据或与非聊天类客户端集成的场景。
    """
    return create_chat_session(
        user_id=request.user_id or "",
        metadata=request.metadata or {},
    )


@router.get("/sessions/{session_id}/messages")
async def get_messages(
    session_id: str,
    limit: int = 100,
    offset: int = 0,
    recent: bool = False,
    user_id: str = "",
):
    """
    获取会话历史消息。recent=true 时返回最近 limit 条（时间正序），忽略 offset。

    若 session_id 在服务端已无效，本接口会新建空会话并返回，响应含 session_id 与
    session_replaced，客户端应改用返回的 session_id 更新本地，与聊天入口行为一致。

    所有权：传入 ``user_id`` 时，若该会话归属不一致，按"会话失效"处理（同 not-found
    形态返回新会话），避免猜测 session_id 拉到他人历史。
    """
    return get_chat_messages(
        session_id=session_id,
        limit=limit,
        offset=offset,
        recent=recent,
        user_id=user_id,
    )


@router.get("/quick-actions")
async def get_quick_actions():
    """获取快捷语句配置"""
    return list_quick_actions()


@router.post("/chat/stream")
async def chat_stream(request: ChatRequest, deps: ChatRuntimeDepsDep):
    """
    流式聊天接口（SSE）。推荐集成以本接口与 POST /chat 为主，见 POST /chat 的会话约定。

    事件类型：
    - start: 开始（含 session_id；若替换本地失效会话则带 session_replaced: true）
    - sources: 知识来源（RAG 检索结果）
    - delta: 文本片段
    - error: 错误
    - end: 结束（包含 usage 统计）
    """

    async def gen() -> AsyncGenerator[str, None]:
        async for line in execute_stream_turn(
            deps=deps,
            session_id=request.session_id or "",
            message=request.message,
            user_id=request.user_id or "",
            client_request_id=request.client_request_id,
        ):
            yield line

    return StreamingResponse(gen(), media_type="text/event-stream")
