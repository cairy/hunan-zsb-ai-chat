"""省考 ZSB 管理 API 与管理后台 HTML 页面。"""

import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import FileResponse

from api.deps import DbSessionDep
from api.schemas.zsb import (
    ZsbDatasetItem,
    ZsbDatasetUpdateBody,
    ZsbIngestRunItem,
    ZsbSyncAccepted,
    ZsbSyncRequest,
)
from services.infra.auth import verify_admin_token
from services.errors import BadRequestError, NotFoundError
from repositories.zsb_data_repo import ZsbDataRepository
from services.domain.zsb.ingest import run_sync_by_target

logger = logging.getLogger(__name__)


def _zsb_sync_background(target: str, verify_ssl: bool) -> None:
    try:
        run_sync_by_target(target, verify_ssl=verify_ssl)
    except Exception as e:
        logger.exception("ZSB 后台同步失败: %s", e)


zsb_admin_router = APIRouter(
    prefix="/admin/zsb",
    tags=["Admin ZSB"],
    dependencies=[Depends(verify_admin_token)],
)


@zsb_admin_router.get("/datasets")
def zsb_admin_list_datasets(session: DbSessionDep):
    rows = ZsbDataRepository(session).list_datasets()
    return {
        "status": "ok",
        "data": [ZsbDatasetItem.model_validate(x) for x in rows],
    }


@zsb_admin_router.put("/datasets/{dataset_key}")
def zsb_admin_update_dataset(
    dataset_key: str,
    body: ZsbDatasetUpdateBody,
    session: DbSessionDep,
):
    patch = body.model_dump(exclude_unset=True)
    if not patch:
        raise BadRequestError(message="请至少提供一项要更新的字段")
    d = ZsbDataRepository(session).update_dataset_by_fields(dataset_key, patch)
    if not d:
        raise NotFoundError(message="数据集不存在")
    return {"status": "ok", "data": ZsbDatasetItem.model_validate(d)}


@zsb_admin_router.get("/ingest-runs")
def zsb_admin_ingest_runs(
    session: DbSessionDep,
    limit: int = Query(50, ge=1, le=200),
    dataset_key: Optional[str] = None,
):
    pairs = ZsbDataRepository(session).list_recent_ingest_runs(
        limit=limit, dataset_key=dataset_key
    )
    items: list[ZsbIngestRunItem] = [
        ZsbIngestRunItem(
            id=run.id,  # type: ignore
            dataset_key=key,
            zsb_dataset_id=run.zsb_dataset_id,
            fetched_at=run.fetched_at,
            ingest_status=run.ingest_status,
            row_count=run.row_count,
            internal_ingest_source_note=run.internal_ingest_source_note,
        )
        for run, key in pairs
    ]
    return {"status": "ok", "data": items}


@zsb_admin_router.post(
    "/sync",
    response_model=ZsbSyncAccepted,
    status_code=202,
)
def zsb_admin_sync(
    body: ZsbSyncRequest,
    background_tasks: BackgroundTasks,
):
    background_tasks.add_task(
        _zsb_sync_background, body.target, body.verify_ssl
    )
    return ZsbSyncAccepted()


def create_admin_pages_router(admin_static_dir: Path) -> APIRouter:
    router = APIRouter(tags=["Admin"])

    @router.get("/admin/knowledge")
    async def knowledge_admin_page():
        """知识库管理后台页面"""
        if not admin_static_dir.exists():
            raise NotFoundError(message="管理页面未部署")
        return FileResponse(str(admin_static_dir / "index.html"))

    @router.get("/admin/zsb")
    async def zsb_admin_page():
        """省考结构化数据管理页"""
        if not admin_static_dir.exists():
            raise NotFoundError(message="管理页面未部署")
        return FileResponse(str(admin_static_dir / "zsb.html"))

    return router
