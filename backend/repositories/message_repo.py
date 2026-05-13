"""
消息 Repository
提供消息相关的数据库操作
"""

from sqlmodel import Session as DBSession, select
from typing import Optional, List
from datetime import datetime

from repositories.base import BaseRepository
from models.db_models import MessageModel


class MessageRepository(BaseRepository[MessageModel]):
    """消息 Repository 实现"""

    def __init__(self, session: DBSession):
        super().__init__(session)

    def get_by_id(self, message_id: str) -> Optional[MessageModel]:
        """根据 message_id 获取消息"""
        statement = select(MessageModel).where(MessageModel.message_id == message_id)
        return self.session.exec(statement).first()

    def create(self, message: MessageModel) -> MessageModel:
        """创建消息"""
        self.session.add(message)
        self.session.commit()
        self.session.refresh(message)
        return message

    def update(self, message: MessageModel) -> MessageModel:
        """更新消息"""
        self.session.add(message)
        self.session.commit()
        self.session.refresh(message)
        return message

    def delete(self, message_id: str) -> bool:
        """删除消息"""
        message = self.get_by_id(message_id)
        if message:
            self.session.delete(message)
            self.session.commit()
            return True
        return False

    def list_all(
        self,
        session_id: str,
        limit: int = 100,
        offset: int = 0
    ) -> List[MessageModel]:
        """列出会话的消息列表"""
        statement = select(MessageModel).where(MessageModel.session_id == session_id)
        statement = statement.order_by(MessageModel.created_at.asc())
        statement = statement.offset(offset).limit(limit)
        return self.session.exec(statement).all()

    def find_user_message_by_client_request(
        self, session_id: str, client_request_id: str
    ) -> Optional[MessageModel]:
        """按会话 + 客户端幂等键查找已写入的用户消息（若有）。"""
        if not client_request_id or not client_request_id.strip():
            return None
        statement = (
            select(MessageModel)
            .where(MessageModel.session_id == session_id)
            .where(MessageModel.role == "user")
            .where(MessageModel.client_request_id == client_request_id.strip())
        )
        return self.session.exec(statement).first()

    def find_first_assistant_after(
        self, session_id: str, after_created_at: datetime
    ) -> Optional[MessageModel]:
        """同会话中、指定时间之后最早的一条助手消息（用于幂等重放）。"""
        statement = (
            select(MessageModel)
            .where(MessageModel.session_id == session_id)
            .where(MessageModel.role == "assistant")
            .where(MessageModel.created_at > after_created_at)
            .order_by(MessageModel.created_at.asc())
            .limit(1)
        )
        return self.session.exec(statement).first()

    def get_recent_messages(
        self,
        session_id: str,
        limit: int = 10
    ) -> List[MessageModel]:
        """获取最近的消息（用于构建对话上下文）"""
        statement = select(MessageModel).where(MessageModel.session_id == session_id)
        statement = statement.order_by(MessageModel.created_at.desc())
        statement = statement.limit(limit)
        messages = self.session.exec(statement).all()
        return list(reversed(messages))  # 按时间正序返回

    def update_status(
        self,
        message_id: str,
        status: str
    ) -> Optional[MessageModel]:
        """更新消息状态"""
        message = self.get_by_id(message_id)
        if message:
            message.status = status
            return self.update(message)
        return None

    def update_latency(
        self,
        message_id: str,
        latency_ms: int
    ) -> Optional[MessageModel]:
        """更新消息响应延迟"""
        message = self.get_by_id(message_id)
        if message:
            message.latency_ms = latency_ms
            return self.update(message)
        return None

    def update_tokens(
        self,
        message_id: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int
    ) -> Optional[MessageModel]:
        """更新消息 token 统计"""
        message = self.get_by_id(message_id)
        if message:
            message.prompt_tokens = prompt_tokens
            message.completion_tokens = completion_tokens
            message.total_tokens = total_tokens
            return self.update(message)
        return None

    def update_sources(
        self,
        message_id: str,
        sources: List[dict]
    ) -> Optional[MessageModel]:
        """更新消息的知识来源"""
        message = self.get_by_id(message_id)
        if message:
            message.sources = sources
            return self.update(message)
        return None

    def delete_by_session(self, session_id: str) -> int:
        """删除会话的所有消息"""
        statement = select(MessageModel).where(MessageModel.session_id == session_id)
        messages = self.session.exec(statement).all()

        for message in messages:
            self.session.delete(message)

        self.session.commit()
        return len(messages)
