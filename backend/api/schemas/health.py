"""健康检查与 /stats 的稳定 JSON 形状（对应 ``api.routes.health``）。"""

from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """GET /health 响应（vector_store 结构随底层 stats 变化，保持宽松映射）。"""

    status: str
    service: str
    database: str
    vector_store: dict[str, Any] = Field(
        description="含 status、vector_count、score_threshold、error 等"
    )


class StatsResponse(BaseModel):
    """GET /stats 响应。"""

    status: str
    database: dict[str, Any]
