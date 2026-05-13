"""HTTP 层：按 IP 的滑动窗口限流与 JSON 请求体上限。

上传（multipart）不检查 ``Content-Length`` 与 ``HTTP_MAX_JSON_BODY_BYTES``，仍由业务侧
``KNOWLEDGE_MAX_UPLOAD_SIZE_MB`` 等约束。
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Tuple

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from api.exceptions import ErrorCode
from config.typed_settings import get_settings


def _client_ip(request: Request) -> str:
    s = get_settings()
    if s.trust_x_forwarded_for:
        xff = request.headers.get("x-forwarded-for") or request.headers.get("X-Forwarded-For")
        if xff:
            return xff.split(",")[0].strip() or "unknown"
    if request.client:
        return request.client.host
    return "unknown"


def _rate_bucket(path: str, method: str) -> Optional[Tuple[str, int]]:
    """返回 (桶名, 每分钟上限)；0 表示不限制。"""
    s = get_settings()
    if not s.rate_limit_enabled:
        return None

    if method == "POST" and path in ("/chat", "/chat/stream", "/sessions"):
        return ("chat_post", s.http_chat_post_rpm)
    if method == "GET" and "/sessions/" in path and path.endswith("/messages"):
        return ("chat_read", s.http_chat_read_rpm)
    if method == "GET" and path == "/knowledge/stats":
        return ("public_stats", s.http_public_stats_rpm)
    if path.startswith("/admin"):
        return ("admin", s.http_admin_rpm)
    if path.startswith("/knowledge"):
        return ("admin", s.http_admin_rpm)
    return None


def _json_body_limited_path(path: str) -> bool:
    if path in ("/chat", "/chat/stream", "/sessions"):
        return True
    if path.startswith("/admin"):
        return True
    if path.startswith("/knowledge") and path != "/knowledge/stats":
        return True
    return False


class HttpSecurityMiddleware(BaseHTTPMiddleware):
    """滑动窗口（约 60s）限流 + 基于 Content-Length 的 JSON 体上限。"""

    _WINDOW_SEC = 60.0
    _MAX_TRACKED_KEYS = 50_000

    def __init__(self, app):
        super().__init__(app)
        self._lock = asyncio.Lock()
        # (ip, bucket) -> 时间戳队列（单调时钟）
        self._hits: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)

    def _prune(self, now: float, dq: Deque[float]) -> None:
        while dq and now - dq[0] > self._WINDOW_SEC:
            dq.popleft()

    def _allow(self, ip: str, bucket: str, limit: int) -> bool:
        if limit <= 0:
            return True
        now = time.monotonic()
        key = (ip, bucket)
        dq = self._hits[key]
        self._prune(now, dq)
        if len(dq) >= limit:
            return False
        dq.append(now)
        if len(self._hits) > self._MAX_TRACKED_KEYS:
            # 极端滥用时丢弃一半键，避免进程 OOM；正常流量不会触发。
            keys = list(self._hits.keys())
            for k in keys[: max(1, len(keys) // 2)]:
                self._hits.pop(k, None)
        return True

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()

        # 413：仅对声明了 Content-Length 且非 multipart 的请求做上限（流式体无法预先获知长度）
        if request.method in ("POST", "PUT", "PATCH"):
            ct = request.headers.get("content-type") or ""
            if "multipart/form-data" not in ct.lower():
                cl_raw = request.headers.get("content-length")
                if cl_raw and _json_body_limited_path(request.url.path):
                    try:
                        n = int(cl_raw)
                        if n > settings.http_max_json_body_bytes:
                            return JSONResponse(
                                status_code=413,
                                content={
                                    "code": ErrorCode.PAYLOAD_TOO_LARGE.value,
                                    "message": "请求体超过允许大小",
                                },
                            )
                    except ValueError:
                        pass

        spec = _rate_bucket(request.url.path, request.method)
        if spec:
            bucket_name, limit = spec
            ip = _client_ip(request)
            async with self._lock:
                if not self._allow(ip, bucket_name, limit):
                    return JSONResponse(
                        status_code=429,
                        content={
                            "code": ErrorCode.RATE_LIMITED.value,
                            "message": "请求过于频繁，请稍后再试",
                        },
                        headers={"Retry-After": "60"},
                    )

        return await call_next(request)
