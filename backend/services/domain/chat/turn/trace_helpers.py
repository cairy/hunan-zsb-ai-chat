"""domain/chat/turn 子包内部共享的 trace 和持久化辅助（供 json_turn / stream_turn 共同使用）。"""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from logging_config import chat_client_request_id_var, chat_session_id_var
from models.db_models import MessageModel
from repositories.message_repo import MessageRepository

_trace_logger = __import__("logging").getLogger("chat.trace")


@contextmanager
def bind_chat_trace(
    *,
    session_id: str,
    client_request_id: str | None = None,
) -> Iterator[None]:
    """绑定当前协程/线程内的聊天追踪维度，供日志 Filter 注入每条 record。"""
    sid = (session_id or "").strip() or "-"
    crid_raw = (client_request_id or "").strip() or "-"
    crid = crid_raw if crid_raw == "-" else crid_raw[:128]
    tok_sid = chat_session_id_var.set(sid)
    tok_crid = chat_client_request_id_var.set(crid)
    try:
        yield
    finally:
        chat_session_id_var.reset(tok_sid)
        chat_client_request_id_var.reset(tok_crid)


def log_chat_phase(phase: str, elapsed_ms: int, detail: str = "", **fields: Any) -> None:
    """记录单轮内某一阶段的耗时与可选维度（写入 JSON 的 extra 字段）。

    ``detail`` 用中文简述本阶段的任务内容或执行结果，直接拼进日志消息，
    使终端可读性更高（例：``chat.phase=resolve 意图命中``）。
    """
    extra: dict[str, Any] = {
        "chat_event": "phase",
        "chat_metric_phase": phase,
        "phase_elapsed_ms": int(elapsed_ms),
    }
    if fields:
        extra["chat_ctx"] = json.dumps(fields, ensure_ascii=False, default=str)
    else:
        extra["chat_ctx"] = "-"
    msg = f"chat.phase={phase}"
    if detail:
        msg += f" {detail}"
    _trace_logger.info(msg, extra=extra)


def save_assistant_message(
    message_repo: MessageRepository,
    *,
    session_id: str,
    answer: str,
    latency_ms: int,
    usage: dict,
    sources: list,
    use_mock_fallback: bool,
):
    """将 assistant 消息写入数据库（供 json_turn 与 stream_turn 共用）。"""
    msg = MessageModel(
        message_id=f"msg_{uuid.uuid4().hex[:16]}",
        session_id=session_id,
        role="assistant",
        content=answer,
        status="completed",
        latency_ms=latency_ms,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        total_tokens=usage.get("total_tokens"),
        sources=list(sources or []),
    )
    if use_mock_fallback:
        msg.content_type = "mock"
    return message_repo.create(msg)
