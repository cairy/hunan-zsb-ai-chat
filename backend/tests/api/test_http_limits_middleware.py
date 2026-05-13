"""HttpSecurityMiddleware：限流与 JSON 请求体上限。"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.http_limits import HttpSecurityMiddleware
from config.typed_settings import reset_settings_cache


@pytest.fixture(autouse=True)
def _reset_settings():
    reset_settings_cache()
    yield
    reset_settings_cache()


def test_chat_post_rate_limit(monkeypatch):
    monkeypatch.setenv("HTTP_CHAT_POST_RPM", "2")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    reset_settings_cache()

    app = FastAPI()
    app.add_middleware(HttpSecurityMiddleware)

    @app.post("/chat")
    async def _chat():
        return {"ok": True}

    c = TestClient(app)
    assert c.post("/chat").status_code == 200
    assert c.post("/chat").status_code == 200
    r = c.post("/chat")
    assert r.status_code == 429
    body = r.json()
    assert body["code"] == "RATE_LIMITED"
    assert "频繁" in body["message"]


def test_json_body_too_large(monkeypatch):
    monkeypatch.setenv("HTTP_MAX_JSON_BODY_BYTES", "64")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    reset_settings_cache()

    app = FastAPI()
    app.add_middleware(HttpSecurityMiddleware)

    @app.post("/chat")
    async def _chat():
        return {"ok": True}

    c = TestClient(app)
    payload = b"x" * 200
    r = c.post(
        "/chat",
        content=payload,
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413
    assert r.json()["code"] == "PAYLOAD_TOO_LARGE"


def test_rate_limit_disabled(monkeypatch):
    monkeypatch.setenv("HTTP_CHAT_POST_RPM", "1")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    reset_settings_cache()

    app = FastAPI()
    app.add_middleware(HttpSecurityMiddleware)

    @app.post("/chat")
    async def _chat():
        return {"ok": True}

    c = TestClient(app)
    assert c.post("/chat").status_code == 200
    assert c.post("/chat").status_code == 200
