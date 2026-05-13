"""服务层统一异常定义。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class ServiceError(Exception):
    """服务层基础异常，携带稳定 code 与 HTTP 语义。"""

    message: str
    code: str = "INTERNAL_ERROR"
    status_code: int = 500

    def __str__(self) -> str:
        return self.message


class BadRequestError(ServiceError):
    def __init__(self, message: str, code: str = "BAD_REQUEST"):
        super().__init__(message=message, code=code, status_code=400)


class UnauthorizedError(ServiceError):
    def __init__(self, message: str, code: str = "UNAUTHORIZED"):
        super().__init__(message=message, code=code, status_code=401)


class ForbiddenError(ServiceError):
    def __init__(self, message: str, code: str = "FORBIDDEN"):
        super().__init__(message=message, code=code, status_code=403)


class NotFoundError(ServiceError):
    def __init__(self, message: str, code: str = "NOT_FOUND"):
        super().__init__(message=message, code=code, status_code=404)


class ConflictError(ServiceError):
    def __init__(self, message: str, code: str = "CONFLICT"):
        super().__init__(message=message, code=code, status_code=409)


class PayloadTooLargeError(ServiceError):
    def __init__(self, message: str, code: str = "PAYLOAD_TOO_LARGE"):
        super().__init__(message=message, code=code, status_code=413)


class SessionExpiredError(NotFoundError):
    def __init__(self, message: str = "会话不存在或已失效"):
        super().__init__(message=message, code="SESSION_EXPIRED")


class IdempotencyConflictError(ConflictError):
    def __init__(self, message: str = "客户端请求ID与已存在记录冲突"):
        super().__init__(message=message, code="IDEMPOTENCY_CONFLICT")


class ChatProcessingError(ServiceError):
    def __init__(self, message: str = "处理聊天请求失败"):
        super().__init__(message=message, code="CHAT_FAILED", status_code=500)


class SessionCreateError(ServiceError):
    def __init__(self, message: str = "创建会话失败"):
        super().__init__(message=message, code="SESSION_CREATE_FAILED", status_code=500)


class MessagesFetchError(ServiceError):
    def __init__(self, message: str = "获取会话消息失败"):
        super().__init__(message=message, code="MESSAGES_FAILED", status_code=500)


class StatsError(ServiceError):
    def __init__(self, message: str = "获取统计信息失败"):
        super().__init__(message=message, code="STATS_FAILED", status_code=500)


class KnowledgeStatsError(ServiceError):
    def __init__(self, message: str = "获取知识库统计失败"):
        super().__init__(message=message, code="KNOWLEDGE_STATS_FAILED", status_code=500)
