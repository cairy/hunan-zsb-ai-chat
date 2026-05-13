"""统一 HTTP/业务异常到标准 JSON 错误响应。"""

from enum import Enum
import logging

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from services.errors import ServiceError

logger = logging.getLogger(__name__)


class ErrorCode(str, Enum):
    """稳定错误码（与 HTTP 状态码独立）"""

    HTTP_ERROR = "HTTP_ERROR"
    BAD_REQUEST = "BAD_REQUEST"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    CHAT_FAILED = "CHAT_FAILED"
    SESSION_CREATE_FAILED = "SESSION_CREATE_FAILED"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    SESSION_EXPIRED = "SESSION_EXPIRED"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    MESSAGES_FAILED = "MESSAGES_FAILED"
    STATS_FAILED = "STATS_FAILED"
    KNOWLEDGE_STATS_FAILED = "KNOWLEDGE_STATS_FAILED"

    ADMIN_NOT_CONFIGURED = "ADMIN_NOT_CONFIGURED"
    KNOWLEDGE_UPLOAD_INVALID = "KNOWLEDGE_UPLOAD_INVALID"

    RATE_LIMITED = "RATE_LIMITED"


class AppHTTPException(HTTPException):
    """强制 detail 为 {code, message}"""

    def __init__(self, status_code: int, code: str | ErrorCode, message: str):
        c = code.value if isinstance(code, ErrorCode) else code
        super().__init__(status_code=status_code, detail={"code": c, "message": message})


def register_exception_handlers(app) -> None:
    """注册统一异常处理器。"""

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ):
        logger.warning("Request validation failed: %s", exc)
        return JSONResponse(
            status_code=422,
            content={"code": ErrorCode.BAD_REQUEST.value, "message": "请求参数校验失败"},
        )

    @app.exception_handler(ServiceError)
    async def service_exception_handler(_request: Request, exc: ServiceError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message},
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        """将 FastAPI ``HTTPException`` 与 ``AppHTTPException`` 统一为 ``{code,message}`` 响应体。"""
        if isinstance(exc, AppHTTPException):
            body = exc.detail
        elif (
            isinstance(exc.detail, dict)
            and "code" in exc.detail
            and "message" in exc.detail
        ):
            body = exc.detail
        elif isinstance(exc.detail, str):
            body = {"code": ErrorCode.HTTP_ERROR.value, "message": exc.detail}
        else:
            body = {"code": ErrorCode.HTTP_ERROR.value, "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled exception: %s", exc)
        return JSONResponse(
            status_code=500,
            content={
                "code": ErrorCode.INTERNAL_ERROR.value,
                "message": "服务器内部错误",
            },
        )
