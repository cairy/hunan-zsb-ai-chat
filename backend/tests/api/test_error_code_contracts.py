"""错误码契约测试：保证统一异常响应结构稳定。"""

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.exceptions import register_exception_handlers
from services.errors import (
    BadRequestError,
    IdempotencyConflictError,
    NotFoundError,
    ServiceError,
    SessionExpiredError,
)


def _build_client() -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/bad-request")
    async def bad_request():
        raise BadRequestError("参数错误")

    @app.get("/not-found")
    async def not_found():
        raise NotFoundError("资源不存在")

    @app.get("/session-expired")
    async def session_expired():
        raise SessionExpiredError("会话已过期")

    @app.get("/idempotency-conflict")
    async def idempotency_conflict():
        raise IdempotencyConflictError("幂等冲突")

    @app.get("/service-generic")
    async def service_generic():
        raise ServiceError(message="服务失败", code="SERVICE_FAILED", status_code=503)

    @app.get("/http-string")
    async def http_string():
        raise HTTPException(status_code=418, detail="teapot")

    @app.get("/http-dict")
    async def http_dict():
        raise HTTPException(status_code=400, detail={"code": "X", "message": "Y"})

    @app.get("/unhandled")
    async def unhandled():
        raise RuntimeError("boom")

    @app.get("/needs-int")
    async def needs_int(x: int):
        return {"x": x}

    return TestClient(app, raise_server_exceptions=False)


def test_service_error_bad_request_contract():
    client = _build_client()
    res = client.get("/bad-request")
    assert res.status_code == 400
    assert res.json() == {"code": "BAD_REQUEST", "message": "参数错误"}


def test_service_error_not_found_contract():
    client = _build_client()
    res = client.get("/not-found")
    assert res.status_code == 404
    assert res.json() == {"code": "NOT_FOUND", "message": "资源不存在"}


def test_session_expired_contract():
    client = _build_client()
    res = client.get("/session-expired")
    assert res.status_code == 404
    assert res.json() == {"code": "SESSION_EXPIRED", "message": "会话已过期"}


def test_idempotency_conflict_contract():
    client = _build_client()
    res = client.get("/idempotency-conflict")
    assert res.status_code == 409
    assert res.json() == {"code": "IDEMPOTENCY_CONFLICT", "message": "幂等冲突"}


def test_generic_service_error_contract():
    client = _build_client()
    res = client.get("/service-generic")
    assert res.status_code == 503
    assert res.json() == {"code": "SERVICE_FAILED", "message": "服务失败"}


def test_http_exception_string_contract():
    client = _build_client()
    res = client.get("/http-string")
    assert res.status_code == 418
    assert res.json() == {"code": "HTTP_ERROR", "message": "teapot"}


def test_http_exception_dict_passthrough_contract():
    client = _build_client()
    res = client.get("/http-dict")
    assert res.status_code == 400
    assert res.json() == {"code": "X", "message": "Y"}


def test_request_validation_error_contract():
    client = _build_client()
    res = client.get("/needs-int", params={"x": "bad"})
    assert res.status_code == 422
    assert res.json() == {"code": "BAD_REQUEST", "message": "请求参数校验失败"}


def test_unhandled_exception_contract():
    client = _build_client()
    res = client.get("/unhandled")
    assert res.status_code == 500
    assert res.json() == {"code": "INTERNAL_ERROR", "message": "服务器内部错误"}
