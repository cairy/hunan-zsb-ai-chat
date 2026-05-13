"""
SQLModel 数据模型
定义数据库表结构，使用 SQLModel 实现 ORM
"""

from sqlmodel import SQLModel, Field, Relationship
from sqlalchemy import Column, JSON, Text
from typing import Optional, Dict, Any, List
from datetime import datetime


class DocumentModel(SQLModel, table=True):
    """文档表 - 存储知识库文档信息"""
    __tablename__ = "documents"

    id: Optional[int] = Field(default=None, primary_key=True)
    document_id: str = Field(index=True, unique=True)
    title: str
    source_type: str = Field(default="official")  # official/faq/guide
    file_type: str = Field(default="md")  # 知识库上传仅为 Markdown
    file_path: Optional[str] = None
    status: str = Field(default="pending")  # pending/processing/completed/failed
    chunk_count: int = Field(default=0)
    meta: Optional[Dict[str, Any]] = Field(default_factory=dict, sa_column=Column("metadata", JSON))
    publish_date: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SessionModel(SQLModel, table=True):
    """会话表 - 存储聊天会话信息"""
    __tablename__ = "sessions"

    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: str = Field(index=True, unique=True)
    user_id: Optional[str] = Field(default=None, index=True)
    openid: Optional[str] = None
    title: Optional[str] = None
    message_count: int = Field(default=0)
    status: str = Field(default="active")  # active/archived/deleted
    expired_at: Optional[datetime] = None
    meta: Optional[Dict[str, Any]] = Field(default_factory=dict, sa_column=Column("metadata", JSON))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # 关联关系
    messages: List["MessageModel"] = Relationship(
        back_populates="session",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )


class MessageModel(SQLModel, table=True):
    """消息表 - 存储聊天消息"""
    __tablename__ = "messages"

    id: Optional[int] = Field(default=None, primary_key=True)
    message_id: str = Field(index=True, unique=True)
    session_id: str = Field(foreign_key="sessions.session_id", index=True)
    role: str = Field(default="user")  # user/assistant/system
    content: str = Field(sa_column=Column(Text))
    content_type: str = Field(default="text")  # text/markdown/json
    model: Optional[str] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    latency_ms: Optional[int] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    status: str = Field(default="completed")  # pending/completed/failed
    created_at: datetime = Field(default_factory=datetime.utcnow)
    # 客户端幂等键：同一会话 + 同一值只应产生一轮问答（可选）
    client_request_id: Optional[str] = Field(default=None, index=True, max_length=128)

    # 关联关系
    session: Optional[SessionModel] = Relationship(back_populates="messages")

    def get_tokens(self) -> Dict[str, Optional[int]]:
        """获取 token 统计"""
        return {
            "prompt": self.prompt_tokens,
            "completion": self.completion_tokens,
            "total": self.total_tokens
        }

    def set_tokens(self, value: Dict[str, int]):
        """设置 token 统计；仅接受模型用量键 ``prompt_tokens`` / ``completion_tokens`` / ``total_tokens``。"""
        if not value:
            return
        self.prompt_tokens = value.get("prompt_tokens")
        self.completion_tokens = value.get("completion_tokens")
        self.total_tokens = value.get("total_tokens")


class KnowledgeChunkModel(SQLModel, table=True):
    """知识块表 - 存储文档切分后的向量索引信息"""
    __tablename__ = "knowledge_chunks"

    id: Optional[int] = Field(default=None, primary_key=True)
    chunk_id: str = Field(index=True, unique=True)
    document_id: str = Field(index=True)  # 关联文档
    content: str = Field(sa_column=Column(Text))  # 文本内容
    chunk_index: int = Field(default=0)  # 块序号
    start_position: int = Field(default=0)  # 起始位置
    end_position: int = Field(default=0)  # 结束位置
    status: str = Field(default="active")  # active/inactive/deprecated
    meta: Optional[Dict[str, Any]] = Field(default_factory=dict, sa_column=Column("metadata", JSON))
    created_at: datetime = Field(default_factory=datetime.utcnow)
