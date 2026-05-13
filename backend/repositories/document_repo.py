"""
文档 Repository
提供文档相关的数据库操作
"""

from sqlmodel import Session as DBSession, select, func
from typing import Optional, List
from datetime import datetime

from repositories.base import BaseRepository
from models.db_models import DocumentModel


class DocumentRepository(BaseRepository[DocumentModel]):
    """文档 Repository 实现"""

    def __init__(self, session: DBSession):
        super().__init__(session)

    def get_by_id(self, document_id: str) -> Optional[DocumentModel]:
        """根据 document_id 获取文档"""
        statement = select(DocumentModel).where(DocumentModel.document_id == document_id)
        return self.session.exec(statement).first()

    def create(self, doc: DocumentModel) -> DocumentModel:
        """创建文档"""
        self.session.add(doc)
        self.session.commit()
        self.session.refresh(doc)
        return doc

    def update(self, doc: DocumentModel) -> DocumentModel:
        """更新文档"""
        doc.updated_at = datetime.utcnow()
        self.session.add(doc)
        self.session.commit()
        self.session.refresh(doc)
        return doc

    def delete(self, document_id: str) -> bool:
        """删除文档"""
        doc = self.get_by_id(document_id)
        if doc:
            self.session.delete(doc)
            self.session.commit()
            return True
        return False

    def list_all(
        self,
        status: Optional[str] = None,
        source_type: Optional[str] = None,
        limit: int = 100,
        offset: int = 0
    ) -> List[DocumentModel]:
        """列出文档列表"""
        statement = select(DocumentModel)

        if status:
            statement = statement.where(DocumentModel.status == status)
        if source_type:
            statement = statement.where(DocumentModel.source_type == source_type)

        statement = statement.order_by(DocumentModel.created_at.desc())
        statement = statement.offset(offset).limit(limit)

        return self.session.exec(statement).all()

    def count(self, status: Optional[str] = None) -> int:
        """统计文档数量"""
        statement = select(func.count(DocumentModel.id))
        if status:
            statement = statement.where(DocumentModel.status == status)
        return self.session.exec(statement).one()

    def update_status(
        self,
        document_id: str,
        status: str
    ) -> Optional[DocumentModel]:
        """更新文档状态"""
        doc = self.get_by_id(document_id)
        if doc:
            doc.status = status
            return self.update(doc)
        return None

    def increment_chunk_count(self, document_id: str, count: int = 1) -> Optional[DocumentModel]:
        """增加文档的 chunk 计数"""
        doc = self.get_by_id(document_id)
        if doc:
            doc.chunk_count += count
            return self.update(doc)
        return None
