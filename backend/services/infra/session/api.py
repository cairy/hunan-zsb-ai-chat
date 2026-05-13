"""会话创建与历史查询（与聊天路由解耦，便于单测）。"""

from __future__ import annotations

import logging
import uuid
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from config.app import QUICK_ACTIONS
from models.db_models import SessionModel
from repositories.message_repo import MessageRepository
from repositories.session_repo import SessionRepository
import services.infra.database as _db
from services.errors import MessagesFetchError, SessionCreateError

logger = logging.getLogger(__name__)


def create_chat_session(
    user_id: str = "",
    openid: str = "",
    metadata: Optional[dict] = None,
) -> Dict[str, Any]:
    try:
        with _db.get_db_session() as db_session:
            session_repo = SessionRepository(db_session)
            session = SessionModel(
                session_id=f"sess_{uuid.uuid4().hex[:16]}",
                user_id=user_id or None,
                openid=openid or None,
                meta=metadata or {},
            )
            session = session_repo.create(session)
            return {
                "session_id": session.session_id,
                "created_at": session.created_at.isoformat() if session.created_at else None,
                "expired_at": session.expired_at.isoformat() if session.expired_at else None,
            }
    except Exception as e:
        # 完整异常入日志（带堆栈），对外仅回稳定文案，避免把数据库报错原文回给客户端。
        logger.exception("创建会话失败")
        raise SessionCreateError() from e


def get_chat_messages(
    session_id: str,
    limit: int = 100,
    offset: int = 0,
    recent: bool = False,
    user_id: str = "",
) -> Dict[str, Any]:
    """获取会话历史；当 ``user_id`` 与会话归属不一致时按"会话已失效"处理。

    所有权校验：若调用方提供了 ``user_id`` 且会话已绑定不同的 ``user_id``，则视同
    会话不存在，新建空会话返回。这样既阻断"猜 ID 拉别人历史"，也避免回 403 暴露
    "该 ID 存在但不属于你"——与 not-found 路径完全同形态。
    """
    try:
        with _db.get_db_session() as db_session:
            session_repo = SessionRepository(db_session)
            message_repo = MessageRepository(db_session)

            session = session_repo.get_active_for_chat(session_id)
            requester_id = (user_id or "").strip()
            owner_mismatch = (
                session is not None
                and requester_id
                and session.user_id
                and session.user_id != requester_id
            )
            if not session or owner_mismatch:
                m = SessionModel(
                    session_id=f"sess_{uuid.uuid4().hex[:16]}",
                    user_id=requester_id or None,
                    status="active",
                )
                m = session_repo.create(m)
                return {
                    "session_id": m.session_id,
                    "messages": [],
                    "total": 0,
                    "session_replaced": True,
                }

            if recent:
                messages = message_repo.get_recent_messages(
                    session_id=session_id,
                    limit=limit,
                )
            else:
                messages = message_repo.list_all(
                    session_id=session_id,
                    limit=limit,
                    offset=offset,
                )

            messages_dict: List[dict] = []
            for msg in messages:
                messages_dict.append(
                    {
                        "message_id": msg.message_id,
                        "session_id": msg.session_id,
                        "role": msg.role,
                        "content": msg.content,
                        "content_type": msg.content_type,
                        "model": msg.model,
                        "tokens": msg.get_tokens(),
                        "latency_ms": msg.latency_ms,
                        "sources": msg.sources,
                        "status": msg.status,
                        "created_at": msg.created_at.isoformat() if msg.created_at else None,
                    }
                )

            return {
                "session_id": session_id,
                "messages": messages_dict,
                "total": len(messages_dict),
            }
    except Exception as e:
        logger.exception("获取消息失败")
        raise MessagesFetchError() from e


_QUICK_ACTION_PUBLIC_KEYS = ("id", "label", "query", "icon")


@lru_cache(maxsize=1)
def list_quick_actions() -> Tuple[Dict[str, Any], ...]:
    """快捷动作公共字段视图；常量级配置缓存为不可变 tuple，FastAPI 直接 JSON 序列化。

    注：tuple 不可变，已足以避免「外部 append/排序」串扰；内部 dict 仍可被 mutate，
    但当前调用方均为只读，未发现风险点。
    """
    return tuple(
        {k: a[k] for k in _QUICK_ACTION_PUBLIC_KEYS if k in a}
        for a in QUICK_ACTIONS
    )
