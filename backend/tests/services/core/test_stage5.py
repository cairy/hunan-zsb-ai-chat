"""Stage 5: validate_config 与 /health 扩展"""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import main as main_module
from config.typed_settings import reset_settings_cache
from config.validation import validate_config


@pytest.fixture(autouse=True)
def _reset_settings_cache_stage5():
    """validate_config 读 ``get_settings()``；与上一条用例的 lru 缓存解耦。"""
    reset_settings_cache()
    yield
    reset_settings_cache()


def test_validate_config_production_requires_llm_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ADMIN_API_TOKEN", "admin-secret")
    monkeypatch.setenv("LLM_API_KEY", "")

    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        validate_config()


def test_validate_config_prod_requires_admin_token(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("ADMIN_API_TOKEN", "")

    with pytest.raises(RuntimeError, match="ADMIN_API_TOKEN"):
        validate_config()


def test_validate_config_development_cloud_vector_warns_not_raises(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("VECTOR_PROVIDER", "cloud")
    monkeypatch.setenv("VECTOR_MILVUS_URI", "")
    monkeypatch.setenv("VECTOR_MILVUS_TOKEN", "")

    validate_config()


def test_validate_config_production_embedding_tencent_removed(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ADMIN_API_TOKEN", "admin-secret")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "tencent")

    # ``TypedSettings`` 先拒绝非法 Literal，早于 ``validate_config`` 的文案化报错。
    with pytest.raises(ValidationError, match="tencent"):
        validate_config()


def test_validate_config_production_cloud_requires_milvus(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ADMIN_API_TOKEN", "admin-secret")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("VECTOR_PROVIDER", "cloud")
    monkeypatch.setenv("VECTOR_MILVUS_URI", "https://example.zillizcloud.com")
    monkeypatch.setenv("VECTOR_MILVUS_TOKEN", "")

    with pytest.raises(RuntimeError, match="VECTOR_MILVUS_TOKEN"):
        validate_config()


def test_health_includes_vector_store(monkeypatch):
    from unittest.mock import AsyncMock
    from services.knowledge.documents_admin import DocumentManagementService

    fake_ks = AsyncMock()
    fake_ks.get_stats = AsyncMock(
        return_value={
            "vector_count": 3,
            "health_status": "healthy",
            "score_threshold": 0.5,
        }
    )
    main_module.app.state.document_management_service = DocumentManagementService(
        knowledge_service=fake_ks,
    )

    client = TestClient(main_module.app)
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["vector_store"]["status"] == "connected"
    assert body["vector_store"]["vector_count"] == 3
    assert body["vector_store"]["score_threshold"] == 0.5
    assert "X-Request-ID" in response.headers
