"""
管理接口鉴权服务
"""

import hmac

from fastapi import Header

from config.typed_settings import get_settings
from api.exceptions import AppHTTPException, ErrorCode


def verify_admin_token(authorization: str = Header(default="")):
    """
    校验管理接口 Bearer Token
    """
    # 与 ``validate_config`` 一致：读 ``get_settings()``（测试用 ``setenv`` + ``reset_settings_cache``）。
    admin_token = get_settings().admin_api_token.strip()
    if not admin_token:
        raise AppHTTPException(
            status_code=503,
            code=ErrorCode.ADMIN_NOT_CONFIGURED,
            message="管理接口未配置 ADMIN_API_TOKEN",
        )

    if not authorization.startswith("Bearer "):
        raise AppHTTPException(
            status_code=401,
            code=ErrorCode.UNAUTHORIZED,
            message="缺少 Bearer Token",
        )

    token = authorization[7:].strip()
    # 常量时间比较，避免计时旁路；长度不一致时 compare_digest 也常数时间返回 False
    if not hmac.compare_digest(token.encode("utf-8"), admin_token.encode("utf-8")):
        raise AppHTTPException(
            status_code=403,
            code=ErrorCode.FORBIDDEN,
            message="Token 无效",
        )
