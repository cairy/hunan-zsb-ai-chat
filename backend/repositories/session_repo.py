"""
会话 Repository
提供会话相关的数据库操作
"""

from sqlmodel import Session as DBSession, select
from typing import Optional, List
from datetime import datetime, timedelta

from repositories.base import BaseRepository
from models.db_models import SessionModel


class SessionRepository(BaseRepository[SessionModel]):
    """会话 Repository 实现"""

    def __init__(self, session: DBSession):
        super().__init__(session)

    def get_by_id(self, session_id: str) -> Optional[SessionModel]:
        """根据 session_id 获取会话"""
        statement = select(SessionModel).where(SessionModel.session_id == session_id)
        return self.session.exec(statement).first()

    def get_active_for_chat(self, session_id: str) -> Optional[SessionModel]:
        """
        获取可用于聊天的会话：存在、未删除、未过期。
        列表接口 list_all 已按过期过滤；聊天入口须与此一致，避免过期会话仍写入。
        """
        session = self.get_by_id(session_id)
        if not session:
            return None
        if session.status != "active":
            return None
        if session.expired_at is not None and session.expired_at <= datetime.utcnow():
            return None
        return session

    def create(self, session: SessionModel) -> SessionModel:
        """创建会话"""
        # 设置默认过期时间（30天后）
        if not session.expired_at:
            session.expired_at = datetime.utcnow() + timedelta(days=30)

        self.session.add(session)
        self.session.commit()
        self.session.refresh(session)
        return session

    def update(self, session: SessionModel) -> SessionModel:
        """更新会话"""
        session.updated_at = datetime.utcnow()
        self.session.add(session)
        self.session.commit()
        self.session.refresh(session)
        return session

    def delete(self, session_id: str, soft_delete: bool = True) -> bool:
        """删除会话（默认软删除）"""
        session = self.get_by_id(session_id)
        if not session:
            return False

        if soft_delete:
            session.status = "deleted"
            self.update(session)
        else:
            self.session.delete(session)
            self.session.commit()
        return True

    def list_all(
        self,
        user_id: Optional[str] = None,
        status: Optional[str] = "active",
        limit: int = 20,
        offset: int = 0
    ) -> List[SessionModel]:
        """列出会话列表"""
        statement = select(SessionModel)

        if user_id:
            statement = statement.where(SessionModel.user_id == user_id)
        if status:
            statement = statement.where(SessionModel.status == status)

        # 只返回未过期的会话
        statement = statement.where(
            (SessionModel.expired_at.is_(None))
            | (SessionModel.expired_at > datetime.utcnow())
        )

        statement = statement.order_by(SessionModel.updated_at.desc())
        statement = statement.offset(offset).limit(limit)

        return self.session.exec(statement).all()

    def increment_message_count(self, session_id: str) -> Optional[SessionModel]:
        """增加会话的消息计数"""
        session = self.get_by_id(session_id)
        if session:
            session.message_count += 1
            return self.update(session)
        return None

    def update_title(self, session_id: str, title: str) -> Optional[SessionModel]:
        """更新会话标题"""
        session = self.get_by_id(session_id)
        if session and not session.title:
            session.title = title
            return self.update(session)
        return session

    def archive(self, session_id: str) -> Optional[SessionModel]:
        """归档会话"""
        session = self.get_by_id(session_id)
        if session:
            session.status = "archived"
            return self.update(session)
        return None

    def cleanup_expired(self, days: int = 30) -> int:
        """清理过期超过指定天数的会话"""
        cutoff = datetime.utcnow() - timedelta(days=days)

        statement = select(SessionModel).where(
            SessionModel.expired_at < cutoff,
            SessionModel.status == "deleted"
        )

        expired_sessions = self.session.exec(statement).all()
        count = 0

        for session in expired_sessions:
            self.session.delete(session)
            count += 1

        self.session.commit()
        return count
