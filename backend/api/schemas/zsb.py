"""
省考 ZSB 管理 API 的请求/响应模型（对应 ``api.routes.admin_zsb`` 中 JSON 路由）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

ZsbSyncTarget = Literal["all", "enrollment", "examination", "schedule", "zydk"]


class ZsbDatasetItem(BaseModel):
    """`zsb_datasets` 一行，仅可序列化给管理端。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset_key: str
    title: str
    user_self_service_url: str
    user_howto_steps: Optional[str] = None
    short_hint: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ZsbDatasetUpdateBody(BaseModel):
    """可运营字段；只传要改的字段。"""

    title: Optional[str] = None
    user_self_service_url: Optional[str] = None
    user_howto_steps: Optional[str] = None
    short_hint: Optional[str] = None


class ZsbIngestRunItem(BaseModel):
    id: int
    dataset_key: str
    zsb_dataset_id: int
    fetched_at: datetime
    ingest_status: str
    row_count: int
    internal_ingest_source_note: Optional[str] = None


class ZsbSyncRequest(BaseModel):
    target: ZsbSyncTarget = Field(
        "all", description="一路或全量，与 `run_sync_by_target` 一致"
    )
    verify_ssl: bool = Field(True, description="调省平台接口时是否校验证书")


class ZsbSyncAccepted(BaseModel):
    status: str = "accepted"
    message: str = "已提交后台同步任务，请稍后在同步记录中查看。"
