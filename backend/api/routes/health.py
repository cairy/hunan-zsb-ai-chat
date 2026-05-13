"""健康检查与服务统计。"""

import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from api.routes.knowledge import DocumentManagementServiceDep
from api.schemas.health import HealthResponse, StatsResponse
from services.infra.auth import verify_admin_token
from services.infra.database import check_connection, get_db_stats
from services.errors import StatsError

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
async def health(
    document_management_service: DocumentManagementServiceDep,
):
    """健康检查接口：数据库 + 向量库。

    任一依赖不可用时整体置为 ``degraded`` 并以 HTTP 503 返回，便于负载均衡/监控
    把节点从轮询里摘下来。响应体只暴露状态枚举与计数，不回写具体异常文案，避免
    被探测端口拿来枚举内部错误。
    """
    health_status = {
        "status": "ok",
        "service": "chat-service",
        "database": "unknown",
        "vector_store": {"status": "unknown", "vector_count": None},
    }

    try:
        if check_connection():
            health_status["database"] = "connected"
        else:
            health_status["database"] = "disconnected"
            health_status["status"] = "degraded"
    except Exception:
        logger.exception("数据库健康检查异常")
        health_status["database"] = "error"
        health_status["status"] = "degraded"

    try:
        stats = await document_management_service.knowledge_service.get_stats()
        hs = stats.get("health_status", "")
        vc = stats.get("vector_count")
        if hs == "healthy":
            vs = "connected"
        elif isinstance(hs, str) and hs.startswith("error"):
            vs = "error"
        elif hs == "unhealthy":
            vs = "degraded"
        else:
            vs = "degraded"
        health_status["vector_store"] = {
            "status": vs,
            "vector_count": vc,
            "score_threshold": stats.get("score_threshold"),
        }
        if vs != "connected":
            health_status["status"] = "degraded"
    except Exception:
        logger.exception("向量库健康检查异常")
        health_status["vector_store"] = {
            "status": "error",
            "vector_count": None,
        }
        health_status["status"] = "degraded"

    code = 503 if health_status["status"] != "ok" else 200
    return JSONResponse(status_code=code, content=health_status)


@router.get("/stats", response_model=StatsResponse, dependencies=[Depends(verify_admin_token)])
def stats():
    """获取服务统计信息（管理接口；需 Bearer Token）"""
    try:
        db_stats = get_db_stats()
        return {
            "status": "ok",
            "database": db_stats,
        }
    except Exception as exc:
        logger.exception("获取服务统计失败")
        raise StatsError() from exc
