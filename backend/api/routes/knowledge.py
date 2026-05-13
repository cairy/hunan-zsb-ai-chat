"""知识库 HTTP API（含管理端上传与索引）。"""

import logging
import os
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile

from api.deps import KnowledgeUploadDirDep
from config.typed_settings import get_settings
from services.knowledge.documents_admin import DocumentManagementService
from services.errors import (
    BadRequestError,
    KnowledgeStatsError,
    NotFoundError,
    PayloadTooLargeError,
)
from services.infra.auth import verify_admin_token

logger = logging.getLogger(__name__)


def get_document_management_service(request: Request) -> DocumentManagementService:
    """与 ``create_app`` 中挂载在 ``app.state`` 上的实例一致。"""
    return request.app.state.document_management_service


DocumentManagementServiceDep = Annotated[
    DocumentManagementService, Depends(get_document_management_service)
]


# 公开：仅统计（不经管理员 Token）
knowledge_public_router = APIRouter(prefix="/knowledge", tags=["Knowledge"])

# 管理：鉴权挂 router，与公开路由拆分以免公开端误带 Depends
knowledge_admin_router = APIRouter(
    prefix="/knowledge",
    tags=["Knowledge"],
    dependencies=[Depends(verify_admin_token)],
)


@knowledge_public_router.get("/stats")
async def knowledge_stats():
    """获取知识库统计信息"""
    try:
        from services.knowledge.service import KnowledgeService

        service = KnowledgeService()
        stats = await service.get_stats()
        return {"status": "ok", "stats": stats}
    except Exception as exc:
        logger.exception("获取知识库统计失败")
        raise KnowledgeStatsError() from exc


@knowledge_admin_router.post("/upload")
async def knowledge_upload(
    background_tasks: BackgroundTasks,
    document_management_service: DocumentManagementServiceDep,
    upload_dir: KnowledgeUploadDirDep,
    file: UploadFile = File(
        ..., description="政策文档文件，仅支持 Markdown（.md / .markdown）"
    ),
    source_url: Optional[str] = Form(
        None, description="文档来源 URL（可选），以 http:// 或 https:// 开头"
    ),
    source_type: str = Form(
        "official", description="来源类型：official(官方)/school(高校)/other(其他)"
    ),
    title: Optional[str] = Form(None, description="文档标题，为空时使用文件名"),
    publish_date: Optional[str] = Form(
        None, description="政策发布日期（ISO 格式，如 2024-03-15），用于回答时效性判断"
    ),
):
    """上传文档并异步触发索引。来源链接可选；若填写则用于溯源。

    上传以 64KB 分块流式落盘，累计字节超过 ``KNOWLEDGE_MAX_UPLOAD_SIZE_MB`` 立即中止
    并删除半成品，防止被巨大请求体打满进程内存。
    """
    settings = get_settings()
    allowed_ext = settings.knowledge_allowed_extensions
    upload_name = file.filename or "untitled.txt"
    ext = Path(upload_name).suffix.lower()
    if ext not in allowed_ext:
        raise BadRequestError(
            message=(
                f"不支持的文件类型: {ext}，仅支持: "
                f"{', '.join(allowed_ext)}"
            ),
            code="KNOWLEDGE_UPLOAD_INVALID",
        )

    source_url_clean: Optional[str] = None
    if source_url and str(source_url).strip():
        source_url_clean = str(source_url).strip()
        if not (
            source_url_clean.startswith("http://")
            or source_url_clean.startswith("https://")
        ):
            raise BadRequestError(
                message="来源链接需以 http:// 或 https:// 开头",
                code="KNOWLEDGE_UPLOAD_INVALID",
            )

    os.makedirs(upload_dir, exist_ok=True)
    local_name = (
        f"upload_{Path(upload_name).stem}_{uuid.uuid4().hex[:8]}"
        f"{Path(upload_name).suffix}"
    )
    local_path = os.path.join(upload_dir, local_name)

    max_mb = settings.knowledge_max_upload_size_mb
    size_limit = max_mb * 1024 * 1024
    chunk_size = 64 * 1024
    written = 0
    binary_check_remaining = chunk_size  # 仅嗅探首 64KB 即可断定 .md 是否被伪装为二进制
    try:
        with open(local_path, "wb") as f:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                written += len(chunk)
                if written > size_limit:
                    # 提前止损：关闭句柄、删除半成品后再抛错
                    f.close()
                    try:
                        os.remove(local_path)
                    except OSError:
                        pass
                    raise PayloadTooLargeError(
                        message=f"文件大小超过限制（{max_mb}MB）",
                    )
                if binary_check_remaining > 0:
                    head = chunk[:binary_check_remaining]
                    binary_check_remaining -= len(head)
                    # Markdown 必为文本：首 64KB 出现 NUL 字节即视为二进制（PDF/图像伪装为
                    # .md 上传），与扩展名校验互补，挡住把扩展名改成 .md 的"骗过白名单"路径。
                    if b"\x00" in head:
                        f.close()
                        try:
                            os.remove(local_path)
                        except OSError:
                            pass
                        raise BadRequestError(
                            message="Markdown 文件不应包含二进制内容",
                            code="KNOWLEDGE_UPLOAD_INVALID",
                        )
                f.write(chunk)
    except (PayloadTooLargeError, BadRequestError):
        raise
    except Exception:
        # 任意 IO 异常：回滚半成品，避免磁盘上残留无主文件
        try:
            os.remove(local_path)
        except OSError:
            pass
        raise

    metadata: Dict[str, Any] = {
        "title": title or Path(upload_name).stem,
    }
    if source_url_clean:
        metadata["source_url"] = source_url_clean
    if publish_date and str(publish_date).strip():
        metadata["publish_date"] = str(publish_date).strip()

    doc_record = document_management_service.create_document_record(
        filename=upload_name,
        file_path=local_path,
        file_type=ext.lstrip("."),
        source_type=source_type,
        metadata=metadata,
    )

    if isinstance(doc_record, dict):
        document_id = doc_record["document_id"]
        index_status = doc_record["status"]
    else:
        document_id = getattr(doc_record, "document_id")
        index_status = getattr(doc_record, "status")

    background_tasks.add_task(document_management_service.process_document, document_id)

    return {
        "status": "ok",
        "document_id": document_id,
        "index_status": index_status,
        "traceability": {
            "source_url": source_url_clean,
        },
    }


@knowledge_admin_router.get("/index/{doc_id}/status")
async def knowledge_index_status(
    doc_id: str,
    document_management_service: DocumentManagementServiceDep,
):
    """查询文档索引状态"""
    result = document_management_service.get_document_status(doc_id)
    if not result:
        raise NotFoundError(message="文档不存在")
    return {"status": "ok", "data": result}


@knowledge_admin_router.get("/documents")
async def knowledge_documents(
    document_management_service: DocumentManagementServiceDep,
    page: int = 1,
    page_size: int = 20,
    status: Optional[str] = None,
):
    """分页列出文档"""
    if page < 1 or page_size < 1:
        raise BadRequestError(message="分页参数非法")
    data = document_management_service.list_documents(
        page=page, page_size=page_size, status=status
    )
    return {"status": "ok", "data": data}


@knowledge_admin_router.post("/index/{doc_id}/reindex")
async def knowledge_reindex(
    doc_id: str,
    background_tasks: BackgroundTasks,
    document_management_service: DocumentManagementServiceDep,
):
    """重新索引文档"""
    data = await document_management_service.reindex_document(doc_id)
    if not data:
        raise NotFoundError(message="文档不存在")
    background_tasks.add_task(document_management_service.process_document, doc_id)
    return {"status": "ok", "data": data}


@knowledge_admin_router.delete("/documents/{doc_id}")
async def knowledge_delete(
    doc_id: str,
    document_management_service: DocumentManagementServiceDep,
):
    """删除文档及其向量"""
    success = await document_management_service.delete_document(doc_id)
    if not success:
        raise NotFoundError(message="文档不存在")
    return {"status": "ok", "document_id": doc_id}


@knowledge_admin_router.post("/vector-store/reset")
async def knowledge_vector_store_reset(
    document_management_service: DocumentManagementServiceDep,
    confirm: str = Form(..., description="须填 RESET"),
):
    """删除并重建空向量库集合；所有文档行标为待重建。结构变更发版后配合使用。"""
    if (confirm or "").strip() != "RESET":
        raise BadRequestError(message="confirm 必须为 RESET")
    data = await document_management_service.reset_vector_store()
    return {"status": "ok", "data": data}
