"""知识库文档上传、元数据与索引任务编排（Stage 2）。

与 ``services.core.document``（解析/切块管道）区分：本模块面向 DB 中的 ``DocumentModel`` 生命周期、
进度元数据与调用 ``KnowledgeService`` 触发向量入库。
"""

import logging
import os
import uuid
from typing import Any, Dict, Optional

from config.typed_settings import get_settings
from models.db_models import DocumentModel
from repositories.document_repo import DocumentRepository
from services.infra.database import get_db_session
from services.knowledge.service import KnowledgeService
from services.core.rag.indexing import IndexingProgressFn

logger = logging.getLogger(__name__)

INDEX_PROGRESS_META_KEY = "index_progress"


class DocumentManagementService:
    """封装 Stage 2 文档管理相关业务逻辑"""

    def __init__(self, knowledge_service: Optional[KnowledgeService] = None):
        self.knowledge_service = knowledge_service or KnowledgeService()

    @staticmethod
    def _clear_index_progress_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
        metadata.pop(INDEX_PROGRESS_META_KEY, None)
        return metadata

    def _persist_index_progress(
        self,
        document_id: str,
        phase: str,
        percent: int,
        message: str,
        chunks_total: Optional[int] = None,
        chunks_done: Optional[int] = None,
    ) -> None:
        """将索引进度写入文档 metadata（供管理端轮询）。"""
        payload: Dict[str, Any] = {
            "phase": phase,
            "percent": max(0, min(100, int(percent))),
            "message": message,
        }
        if chunks_total is not None:
            payload["chunks_total"] = chunks_total
        if chunks_done is not None:
            payload["chunks_done"] = chunks_done

        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            doc = repo.get_by_id(document_id)
            if not doc:
                return
            doc.meta[INDEX_PROGRESS_META_KEY] = payload
            repo.update(doc)

    def _make_index_progress_callback(self, document_id: str) -> IndexingProgressFn:
        def report(
            phase: str,
            percent: int,
            message: str,
            chunks_total: Optional[int] = None,
            chunks_done: Optional[int] = None,
        ) -> None:
            self._persist_index_progress(
                document_id, phase, percent, message, chunks_total, chunks_done
            )

        return report

    def create_document_record(
        self,
        filename: str,
        file_path: str,
        file_type: str,
        source_type: str = "official",
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """创建待索引文档记录，并返回可安全序列化的结果"""
        metadata = metadata or {}
        document_id = f"doc_{uuid.uuid4().hex[:16]}"

        os.makedirs(get_settings().knowledge_upload_dir, exist_ok=True)

        # 从 metadata 提取发布日期并解析
        publish_date = metadata.get("publish_date")
        publish_date_parsed = None
        if publish_date:
            from datetime import datetime
            try:
                publish_date_parsed = datetime.fromisoformat(str(publish_date).replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            doc = DocumentModel(
                document_id=document_id,
                title=metadata.get("title") or filename,
                source_type=source_type,
                file_type=file_type,
                file_path=file_path,
                status="pending",
                chunk_count=0,
                meta=metadata,
                publish_date=publish_date_parsed,
            )
            created = repo.create(doc)
            return {
                "document_id": created.document_id,
                "status": created.status,
            }

    async def process_document(self, document_id: str):
        """后台执行文档索引并更新状态"""
        logger.info("[process_document] 开始处理文档: %s", document_id)
        try:
            with get_db_session() as db_session:
                repo = DocumentRepository(db_session)
                doc = repo.get_by_id(document_id)
                if not doc:
                    logger.warning("[process_document] 文档不存在: %s", document_id)
                    return

                repo.update_status(document_id, "processing")
                file_path = doc.file_path or ""
                logger.info("[process_document] 文档状态已设为 processing, file_path=%s", file_path)
                # Session 关闭后访问 ORM 懒加载属性会抛 DetachedInstanceError，
                # 故在块内拷贝成普通 dict 再传出。
                meta = dict(doc.meta) if doc.meta else {}
                meta["document_id"] = document_id
                progress_cb = self._make_index_progress_callback(document_id)

            logger.info("[process_document] 调用 index_file: %s", document_id)
            indexed = await self.knowledge_service.index_file(
                file_path=file_path,
                metadata=meta,
                progress=progress_cb,
            )
            logger.info(
                "[process_document] index_file 返回: status=%s, error_message=%s",
                indexed.status,
                indexed.error_message,
            )

            with get_db_session() as db_session:
                repo = DocumentRepository(db_session)
                doc = repo.get_by_id(document_id)
                if not doc:
                    logger.warning("[process_document] 文档在索引后消失: %s", document_id)
                    return

                if indexed.status == "completed":
                    doc.chunk_count = indexed.chunk_count
                    doc.title = indexed.title or doc.title
                    doc.status = "completed"
                    doc.meta.pop("error_message", None)
                    doc.meta = self._clear_index_progress_metadata(doc.meta)
                    repo.update(doc)
                    logger.info("[process_document] 文档索引完成: %s", document_id)
                else:
                    doc.status = "failed"
                    # 保留原始异常信息；若为空则回退为占位，避免前端显示 null
                    err = indexed.error_message
                    if err is not None and str(err).strip():
                        doc.meta["error_message"] = str(err).strip()
                    else:
                        doc.meta["error_message"] = "索引失败（未返回详细错误）"
                    doc.meta = self._clear_index_progress_metadata(doc.meta)
                    repo.update(doc)
                    logger.error(
                        "[process_document] 文档索引失败: %s, error=%s",
                        document_id,
                        doc.meta.get("error_message"),
                    )
        except Exception as e:
            err_msg = str(e).strip() if str(e).strip() else f"{type(e).__name__}（无详细错误信息）"
            logger.exception(
                "[process_document] 处理文档时发生异常: %s, 类型=%s, 信息=%s",
                document_id,
                type(e).__name__,
                err_msg,
            )
            with get_db_session() as db_session:
                repo = DocumentRepository(db_session)
                doc = repo.get_by_id(document_id)
                if doc:
                    doc.status = "failed"
                    err_msg = str(e).strip() if str(e).strip() else f"{type(e).__name__}（无详细错误信息）"
                    doc.meta["error_message"] = err_msg
                    doc.meta = self._clear_index_progress_metadata(doc.meta)
                    repo.update(doc)

    def get_document_status(self, document_id: str) -> Optional[Dict[str, Any]]:
        """查询文档处理状态"""
        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            doc = repo.get_by_id(document_id)
            if not doc:
                return None

            return {
                "document_id": doc.document_id,
                "status": doc.status,
                "chunk_count": doc.chunk_count,
                "index_progress": doc.meta.get(INDEX_PROGRESS_META_KEY),
                "error_message": doc.meta.get("error_message"),
                "updated_at": doc.updated_at.isoformat() if doc.updated_at else None
            }

    def list_documents(self, page: int = 1, page_size: int = 20, status: Optional[str] = None) -> Dict[str, Any]:
        """分页查询文档列表"""
        offset = max(page - 1, 0) * page_size

        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            docs = repo.list_all(status=status, limit=page_size, offset=offset)
            total = repo.count(status=status)

            items = []
            for doc in docs:
                items.append({
                    "document_id": doc.document_id,
                    "title": doc.title,
                    "source_type": doc.source_type,
                    "file_type": doc.file_type,
                    "status": doc.status,
                    "chunk_count": doc.chunk_count,
                    "index_progress": doc.meta.get(INDEX_PROGRESS_META_KEY),
                    "error_message": doc.meta.get("error_message"),
                    "metadata": doc.meta,
                    "publish_date": doc.publish_date.isoformat() if doc.publish_date else None,
                    "created_at": doc.created_at.isoformat() if doc.created_at else None,
                    "updated_at": doc.updated_at.isoformat() if doc.updated_at else None
                })

            return {
                "items": items,
                "pagination": {
                    "page": page,
                    "page_size": page_size,
                    "total": total
                }
            }

    async def reindex_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        """重置索引状态，等待后台任务重新处理"""
        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            doc = repo.get_by_id(document_id)
            if not doc:
                return None

            doc.status = "pending"
            doc.chunk_count = 0
            doc.meta.pop("error_message", None)
            doc.meta = self._clear_index_progress_metadata(doc.meta)
            repo.update(doc)

            return {
                "document_id": doc.document_id,
                "status": doc.status
            }

    async def delete_document(self, document_id: str) -> bool:
        """删除文档记录、原始文件与向量数据"""
        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            doc = repo.get_by_id(document_id)
            if not doc:
                return False
            file_path = doc.file_path

        await self.knowledge_service.delete_document(document_id)

        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            deleted = repo.delete(document_id)

        if deleted and file_path and os.path.exists(file_path):
            os.remove(file_path)

        return deleted

    async def reset_vector_store(self) -> Dict[str, Any]:
        """
        删除并重建空向量集合，并将所有文档标为待重建索引（需随后对每条执行重建或全量重灌）。
        """
        await self.knowledge_service.reset_vector_store()
        n = 0
        with get_db_session() as db_session:
            repo = DocumentRepository(db_session)
            docs = repo.list_all(limit=200_000, offset=0)
            for doc in docs:
                doc.chunk_count = 0
                doc.status = "pending"
                doc.meta.pop("error_message", None)
                doc.meta = self._clear_index_progress_metadata(doc.meta)
                repo.update(doc)
                n += 1
        return {"documents_marked_pending": n}
