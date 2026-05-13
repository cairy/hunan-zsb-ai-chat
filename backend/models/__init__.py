"""数据模型模块

ORM（SQLite）模型：``db_models`` 中的 SQLModel 表（聊天、知识库 chunk 等）。
省考结构化表：见 ``models.zsb_data_models``。

推荐业务代码按需 ``from models.db_models import SessionModel`` 等显式导入；
本包同时 re-export 常用 ORM 符号，便于 ``from models import SessionModel``。
"""

from .db_models import DocumentModel, KnowledgeChunkModel, MessageModel, SessionModel

__all__ = [
    "DocumentModel",
    "KnowledgeChunkModel",
    "MessageModel",
    "SessionModel",
]
