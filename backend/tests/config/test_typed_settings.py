"""typed settings 的核心字段与校验规则。"""

import pytest
from pydantic import ValidationError

from config.typed_settings import get_settings, reset_settings_cache


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    reset_settings_cache()
    yield
    reset_settings_cache()


def test_get_settings_debug_matches_env_semantics(monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    assert get_settings().debug is True
    reset_settings_cache()
    monkeypatch.setenv("DEBUG", "TRUE")
    assert get_settings().debug is True
    reset_settings_cache()
    monkeypatch.setenv("DEBUG", "false")
    assert get_settings().debug is False
    reset_settings_cache()
    monkeypatch.setenv("DEBUG", "yes")
    assert get_settings().debug is False


def test_get_settings_loads_defaults(monkeypatch):
    # 与 ``.env`` 解耦：显式写入期望默认值，避免本地开发配置改变断言。
    monkeypatch.setenv("LLM_TEMPERATURE", "0.3")
    monkeypatch.setenv("LLM_TOP_P", "0.9")
    monkeypatch.setenv("LLM_MAX_TOKENS", "1024")
    monkeypatch.setenv("VECTOR_PROVIDER", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./data/app.db")
    settings = get_settings()

    assert settings.llm_temperature == 0.3
    assert settings.llm_top_p == 0.9
    assert settings.llm_max_tokens == 1024
    assert settings.vector_provider == "local"
    assert settings.database_url.startswith("sqlite")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("LLM_TEMPERATURE", "-0.01"),
        ("LLM_TOP_P", "1.2"),
        ("LLM_MAX_TOKENS", "0"),
        ("VECTOR_PROVIDER", "tcvectordb"),
    ],
)
def test_get_settings_rejects_invalid_values(monkeypatch, key, value):
    monkeypatch.setenv(key, value)

    with pytest.raises(ValidationError):
        get_settings()


def test_get_settings_rejects_invalid_retrieval_floor(monkeypatch):
    monkeypatch.setenv("RETRIEVAL_DENSE_SCORE_THRESHOLD", "0.4")
    monkeypatch.setenv("RETRIEVAL_DENSE_MIN_SCORE_FLOOR", "0.5")

    with pytest.raises(ValidationError, match="RETRIEVAL_DENSE_MIN_SCORE_FLOOR"):
        get_settings()


def test_get_settings_knowledge_upload_defaults(monkeypatch):
    monkeypatch.delenv("KNOWLEDGE_UPLOAD_DIR", raising=False)
    monkeypatch.delenv("KNOWLEDGE_MAX_UPLOAD_SIZE_MB", raising=False)
    s = get_settings()
    assert s.knowledge_upload_dir == "./data/uploads"
    assert s.knowledge_max_upload_size_mb == 20


def test_get_settings_rejects_non_positive_knowledge_max_mb(monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_MAX_UPLOAD_SIZE_MB", "0")
    with pytest.raises(ValidationError):
        get_settings()


def test_knowledge_allowed_extensions_from_csv_env(monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_ALLOWED_EXTENSIONS", ".md,.txt")
    assert get_settings().knowledge_allowed_extensions == [".md", ".txt"]


def test_llm_seed_from_env(monkeypatch):
    monkeypatch.setenv("LLM_SEED", "42")
    assert get_settings().llm_seed == 42


def test_intent_llm_model_falls_back_to_llm_model(monkeypatch):
    monkeypatch.setenv("INTENT_LLM_MODEL", "")
    monkeypatch.setenv("LLM_MODEL", "custom-main-model")
    s = get_settings()
    assert s.llm_model == "custom-main-model"
    assert s.intent_llm_model == "custom-main-model"


def test_get_settings_rejects_intent_threshold_order(monkeypatch):
    monkeypatch.setenv("INTENT_RETRIEVAL_HIGH_THRESHOLD", "0.5")
    monkeypatch.setenv("INTENT_RETRIEVAL_LOW_THRESHOLD", "0.6")
    with pytest.raises(ValidationError, match="INTENT_RETRIEVAL_HIGH_THRESHOLD"):
        get_settings()


def test_embedding_output_dimension_explicit_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "512")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    assert get_settings().embedding_output_dimension() == 512


def test_embedding_output_dimension_dashscope_default(monkeypatch):
    monkeypatch.delenv("EMBEDDING_DIMENSIONS", raising=False)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "dashscope")
    assert get_settings().embedding_output_dimension() == 1024


def test_embedding_offline_loose_bool(monkeypatch):
    monkeypatch.setenv("EMBEDDING_OFFLINE", "on")
    assert get_settings().embedding_offline is True


def test_cors_allowed_origins_star_and_csv(monkeypatch):
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*")
    assert get_settings().cors_allowed_origins == ["*"]
    reset_settings_cache()
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", " https://a.com , https://b.com ")
    assert get_settings().cors_allowed_origins == ["https://a.com", "https://b.com"]


def test_admin_api_token_from_env(monkeypatch):
    monkeypatch.setenv("ADMIN_API_TOKEN", "secret-token")
    assert get_settings().admin_api_token == "secret-token"


def test_retrieval_config_keys_match_service_contract():
    keys = set(get_settings().retrieval_config().keys())
    assert keys == {
        "dense_score_threshold",
        "dense_min_results",
        "dense_adaptive_threshold",
        "dense_min_score_floor",
        "hybrid_relative_threshold",
        "hybrid_min_results",
        "hybrid_absolute_floor",
        "hybrid_vector_weight",
        "hybrid_bm25_weight",
        "hybrid_enabled",
        "rrf_k",
        "hybrid_fusion_pool_min",
        "hybrid_fusion_pool_cap",
        "rerank_enabled",
        "rerank_model",
        "rerank_top_k",
        "diversity_enabled",
        "diversity_lambda",
        "query_rewrite_enabled",
    }
