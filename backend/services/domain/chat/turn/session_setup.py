"""prelude 阶段：会话初始化、幂等检测、写 user 行。

进入时：原始 session_id（可能过期或为空）+ message。
离开时：有效 session_id 确认、幂等重复请求已识别、user 消息已写库。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy.exc import IntegrityError

from models.db_models import MessageModel, SessionModel
from repositories.message_repo import MessageRepository
from repositories.session_repo import SessionRepository
from services.errors import BadRequestError, ChatProcessingError, IdempotencyConflictError


def normalize_client_request_id(raw: Optional[str]) -> Optional[str]:
    """规范化客户端幂等键 client_request_id。

    None、空串或仅空白视为未提供，返回 None；否则 str() 后去首尾空白，
    长度不得超过 128。
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    if len(s) > 128:
        raise BadRequestError("client_request_id 长度不能超过128")
    return s


def try_idempotent_completed_turn(
    *,
    session_id: str,
    message: str,
    client_request_id: Optional[str],
    message_repo: MessageRepository,
) -> Optional[Dict[str, Any]]:
    """若同会话同 client_request_id 已完成 user→assistant，返回缓存结果；否则返回 None。"""
    if not client_request_id:
        return None
    prior_user = message_repo.find_user_message_by_client_request(session_id, client_request_id)
    if not prior_user:
        return None
    if (prior_user.content or "").strip() != (message or "").strip():
        raise IdempotencyConflictError(
            "客户端请求ID与已存在记录冲突：同一 client_request_id 不得对应不同消息内容"
        )
    assistant = message_repo.find_first_assistant_after(session_id, prior_user.created_at)
    if not assistant:
        return None
    return {
        "answer": assistant.content or "",
        "sources": assistant.sources,
        "usage": {
            "prompt_tokens": assistant.prompt_tokens or 0,
            "completion_tokens": assistant.completion_tokens or 0,
            "total_tokens": assistant.total_tokens or 0,
        },
        "latency_ms": assistant.latency_ms or 0,
        "message_id": assistant.message_id,
        "idempotent_replay": True,
    }


def resolve_write_session(
    session_id: str,
    user_id: str,
    session_repo: SessionRepository,
) -> Tuple[SessionModel, str, bool]:
    """
    解析可写会话或自动新建。返回 (session, effective_id, session_replaced)。
    session_replaced 在「曾传了 id 但无效或归属不一致」时为 True。

    所有权：若 ``session_id`` 命中存量会话但其 ``user_id`` 与本次请求不同，按
    「会话失效」处理——新建空会话承载本轮，避免他人 ID 被猜中后劫持写入。
    """
    sid = (session_id or "").strip()
    requester_id = (user_id or "").strip()
    had_client_id = bool(sid)
    if had_client_id:
        s = session_repo.get_active_for_chat(sid)
        if s is not None:
            owner_mismatch = bool(requester_id and s.user_id and s.user_id != requester_id)
            if not owner_mismatch:
                return s, sid, False
    m = SessionModel(
        session_id=f"sess_{uuid.uuid4().hex[:16]}",
        user_id=requester_id or None,
        status="active",
    )
    m = session_repo.create(m)
    return m, m.session_id, had_client_id


def _compress_history(messages: List[Any]) -> str:
    """将最近对话压缩为单行摘要，供意图识别的 IntentContext 使用。"""
    if not messages:
        return ""
    parts = []
    for m in messages[-6:]:
        role = getattr(m, "role", "")
        content = getattr(m, "content", "") or ""
        if role == "user":
            parts.append(f"用户: {content[:40]}")
        elif role == "assistant":
            parts.append(f"助手: {content[:40]}")
    return " | ".join(parts)


@dataclass
class UserTurnPreludeResult:
    """``run_user_turn_prelude`` 的返回值：会话解析、幂等与 user 行写入阶段的结果。

    若 ``idempotent_replay`` 非空，表示同键整轮已在库，调用方应直接短路返回该回放体。

    Attributes:
        session_id: 本轮实际使用的会话 ID（解析或新建后）；客户端应以此为准更新本地。
        session_replaced: 请求曾带 ``session_id`` 但该 ID 无效、已换成新会话时为 True。
        rid: 规范化后的 ``client_request_id``；未传幂等键时为 ``None``。
        idempotent_replay: 同键 user→assistant 已完整落库时的回放字典；否则为 ``None``，
            后续须走模型生成等逻辑。
        resume_skip_user_insert: 为 True 时表示同键 user 行已在库、尚无 assistant（如上次中断），
            下游禁止再 ``create`` 一条 user，应接着生成并落库 assistant。
        chat_error: 供 JSON 路径使用的异常（如幂等冲突）；与 ``stream_error`` 互斥。
        stream_error: 供 SSE 路径使用的 ``(code, message)``；与 ``chat_error`` 互斥。

    ``ok`` 属性：两者皆空时表示本阶段无错误。
    """

    session_id: str
    session_replaced: bool
    rid: Optional[str]
    idempotent_replay: Optional[dict]
    resume_skip_user_insert: bool
    chat_error: Optional[Exception] = None
    stream_error: Optional[Tuple[str, str]] = None  # (code, message)

    @property
    def ok(self) -> bool:
        return self.chat_error is None and self.stream_error is None


def run_user_turn_prelude(
    *,
    session_id_in: str,
    user_id: str,
    message: str,
    client_request_id: Optional[str],
    session_repo: SessionRepository,
    message_repo: MessageRepository,
    db_session,
    resolve_write_session_fn: Callable[
        [str, str, SessionRepository], Tuple[SessionModel, str, bool]
    ] = resolve_write_session,
) -> UserTurnPreludeResult:
    """
    在调用方持有的 DB 事务内：解析可写会话、幂等短路或 resume、写入 user 消息、
    首条消息时更新会话标题。

    ``stream_error`` 与 ``chat_error`` 互斥：SSE 路径填 ``stream_error``（``(code, message)``），
    JSON 路径填 ``chat_error``。

    Args:
        session_id_in: 请求传入的会话 ID；空或无效时由 ``resolve_write_session_fn`` 新建会话。
        user_id: 业务用户标识；新建会话时写入。
        message: 本轮用户正文；与同键已存 user 行比对，不一致则幂等冲突。
        client_request_id: 幂等键原值，会先经 ``normalize_client_request_id``；空则无幂等语义。
        session_repo: 会话仓储。
        message_repo: 消息仓储。
        db_session: 当前 SQLAlchemy Session；user 行唯一性冲突时 ``rollback`` 后再尝试幂等回放。
        resolve_write_session_fn: 解析或创建可写会话，默认 ``resolve_write_session``；可注入以便单测。

    Returns:
        ``UserTurnPreludeResult``：有效 ``session_id``、是否 ``session_replaced``、规范化后的 ``rid``、
        若整轮已落库则 ``idempotent_replay``、若同键已有 user 尚无 assistant 则 ``resume_skip_user_insert``，
        以及错误槽位。
    """
    rid = normalize_client_request_id(client_request_id)
    _, session_id, session_replaced = resolve_write_session_fn(session_id_in, user_id, session_repo)
    # 若同键整轮已完成，直接回放已存结果
    cached = try_idempotent_completed_turn(
        session_id=session_id,
        message=message,
        client_request_id=rid,
        message_repo=message_repo,
    )
    if cached:
        return UserTurnPreludeResult(
            session_id=session_id,
            session_replaced=session_replaced,
            rid=rid,
            idempotent_replay=cached,
            resume_skip_user_insert=False,
        )

    # 未命中「整轮回放」：若带幂等键且库里已有同键 user，要区分——正文冲突 / 还是上一轮只写了
    # user、assistant 未落库（流中断等），后者应复用该 user 行继续生成，勿再插一条 user。
    resume_skip_user_insert = False
    if rid:
        prior_user = message_repo.find_user_message_by_client_request(session_id, rid)
        if prior_user:
            if (prior_user.content or "").strip() != message:
                return UserTurnPreludeResult(
                    session_id=session_id,
                    session_replaced=session_replaced,
                    rid=rid,
                    idempotent_replay=None,
                    resume_skip_user_insert=False,
                    chat_error=IdempotencyConflictError(
                        "客户端请求ID与已存在记录冲突：同一 client_request_id 不得对应不同消息内容"
                    ),
                    stream_error=("IDEMPOTENCY_CONFLICT", "客户端请求ID与已存在记录冲突"),
                )
            # 在这条同键 user 消息之后，是否已有 assistant：有则 user→assistant 已闭环（正常应
            # 已由上方 try_idempotent_completed_turn 返回）；无则说明上一轮只持久化了 user，
            # 本次重试应 resume（下面不再 create user，由编排接着写 assistant）。
            nxt = message_repo.find_first_assistant_after(session_id, prior_user.created_at)
            if not nxt:
                resume_skip_user_insert = True

    # False：需要新建一条 user 行；True：同键 user 已存在且尚无 assistant，跳过重复插入
    if not resume_skip_user_insert:
        user_msg = MessageModel(
            message_id=f"msg_{uuid.uuid4().hex[:16]}",
            session_id=session_id,
            role="user",
            content=message,
            status="completed",
            client_request_id=rid,
        )
        try:
            message_repo.create(user_msg)
        except IntegrityError:
            db_session.rollback()
            cached2 = try_idempotent_completed_turn(
                session_id=session_id,
                message=message,
                client_request_id=rid,
                message_repo=message_repo,
            )
            if cached2:
                return UserTurnPreludeResult(
                    session_id=session_id,
                    session_replaced=session_replaced,
                    rid=rid,
                    idempotent_replay=cached2,
                    resume_skip_user_insert=False,
                )
            return UserTurnPreludeResult(
                session_id=session_id,
                session_replaced=session_replaced,
                rid=rid,
                idempotent_replay=None,
                resume_skip_user_insert=False,
                chat_error=ChatProcessingError("消息重复提交，请稍后重试"),
                stream_error=("CHAT_FAILED", "消息重复提交，请稍后重试"),
            )
        else:
            session_repo.increment_message_count(session_id)

    sess_ref = session_repo.get_by_id(session_id)
    if sess_ref and sess_ref.message_count == 1:
        title = message[:30] + "..." if len(message) > 30 else message
        session_repo.update_title(session_id, title)

    return UserTurnPreludeResult(
        session_id=session_id,
        session_replaced=session_replaced,
        rid=rid,
        idempotent_replay=None,
        resume_skip_user_insert=resume_skip_user_insert,
    )


__all__ = [
    "UserTurnPreludeResult",
    "normalize_client_request_id",
    "resolve_write_session",
    "run_user_turn_prelude",
    "_compress_history",
]
