"""类型化配置定义与加载入口。"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any, Literal, Optional

from pydantic import Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class TypedSettings(BaseSettings):
    """结构化配置模型，用于启动预检与关键路径读取。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # 仅当值为不区分大小写的 ``"true"`` 时为真（与历史 env 语义一致）。
    debug: bool = Field(default=False, validation_alias="DEBUG")

    admin_api_token: str = Field(default="", validation_alias="ADMIN_API_TOKEN")
    cors_allowed_origins_raw: str = Field(default="*", validation_alias="CORS_ALLOWED_ORIGINS")

    knowledge_upload_dir: str = Field(
        default="./data/uploads",
        validation_alias="KNOWLEDGE_UPLOAD_DIR",
    )
    knowledge_max_upload_size_mb: int = Field(
        default=20,
        ge=1,
        validation_alias="KNOWLEDGE_MAX_UPLOAD_SIZE_MB",
    )
    # 环境变量为逗号分隔后缀；不设时默认 ``.md,.markdown``（pydantic-settings 对 list 走 JSON，故用 str）。
    knowledge_allowed_extensions_csv: str = Field(
        default=".md,.markdown",
        validation_alias="KNOWLEDGE_ALLOWED_EXTENSIONS",
    )

    llm_api_key: str = Field(default="", validation_alias="LLM_API_KEY")
    llm_base_url: str = Field(
        default="https://tokenhub.tencentmaas.com/v1",
        validation_alias="LLM_BASE_URL",
    )
    llm_model: str = Field(
        default="hunyuan-2.0-thinking-20251109",
        validation_alias="LLM_MODEL",
    )
    llm_temperature: float = Field(
        default=0.3,
        ge=0.0,
        le=2.0,
        validation_alias="LLM_TEMPERATURE",
    )
    llm_top_p: float = Field(
        default=0.9,
        gt=0.0,
        le=1.0,
        validation_alias="LLM_TOP_P",
    )
    llm_max_tokens: int = Field(
        default=1024,
        gt=0,
        validation_alias="LLM_MAX_TOKENS",
    )
    llm_seed: Optional[int] = Field(default=None, validation_alias="LLM_SEED")
    llm_timeout_seconds: int = Field(
        default=60,
        gt=0,
        validation_alias="LLM_TIMEOUT_SECONDS",
    )
    llm_retry_count: int = Field(
        default=1,
        ge=0,
        validation_alias="LLM_RETRY_COUNT",
    )

    # —— 意图小模型与结构化意图级联 ——
    intent_llm_enabled: bool = Field(default=False, validation_alias="INTENT_LLM_ENABLED")
    intent_llm_model: str = Field(default="", validation_alias="INTENT_LLM_MODEL")
    intent_llm_max_tokens: int = Field(
        default=256,
        gt=0,
        validation_alias="INTENT_LLM_MAX_TOKENS",
    )
    intent_llm_temperature: float = Field(
        default=0.1,
        ge=0.0,
        le=2.0,
        validation_alias="INTENT_LLM_TEMPERATURE",
    )
    intent_llm_top_p: float = Field(
        default=0.9,
        gt=0.0,
        le=1.0,
        validation_alias="INTENT_LLM_TOP_P",
    )
    intent_llm_seed: Optional[int] = Field(default=None, validation_alias="INTENT_LLM_SEED")
    intent_llm_timeout_seconds: int = Field(
        default=30,
        gt=0,
        validation_alias="INTENT_LLM_TIMEOUT_SECONDS",
    )
    intent_zydk_broad_weak: bool = Field(
        default=True,
        validation_alias="INTENT_ZYDK_BROAD_WEAK",
    )
    intent_routing_enabled: bool = Field(
        default=True,
        validation_alias="INTENT_ROUTING_ENABLED",
    )
    intent_pattern_yaml_path: str = Field(
        default="",
        validation_alias="INTENT_PATTERN_YAML_PATH",
    )
    intent_examples_yaml_path: str = Field(
        default="",
        validation_alias="INTENT_EXAMPLES_YAML_PATH",
    )
    intent_retrieval_top_k: int = Field(
        default=5,
        ge=1,
        validation_alias="INTENT_RETRIEVAL_TOP_K",
    )
    intent_retrieval_high_threshold: float = Field(
        default=0.82,
        ge=0.0,
        le=1.0,
        validation_alias="INTENT_RETRIEVAL_HIGH_THRESHOLD",
    )
    intent_retrieval_low_threshold: float = Field(
        default=0.55,
        ge=0.0,
        le=1.0,
        validation_alias="INTENT_RETRIEVAL_LOW_THRESHOLD",
    )
    intent_retrieval_min_margin: float = Field(
        default=0.03,
        ge=0.0,
        le=1.0,
        validation_alias="INTENT_RETRIEVAL_MIN_MARGIN",
    )
    intent_llm_after_retrieval: bool = Field(
        default=True,
        validation_alias="INTENT_LLM_AFTER_RETRIEVAL",
    )

    storage_provider: Literal["local", "minio"] = Field(
        default="local",
        validation_alias="STORAGE_PROVIDER",
    )
    vector_provider: Literal["local", "cloud"] = Field(
        default="local",
        validation_alias="VECTOR_PROVIDER",
    )
    embedding_provider: Literal["local", "openai", "ollama", "dashscope"] = Field(
        default="local",
        validation_alias="EMBEDDING_PROVIDER",
    )

    local_storage_path: str = Field(
        default="./data/documents",
        validation_alias="LOCAL_STORAGE_PATH",
    )
    vector_chroma_persist_dir: str = Field(
        default="./data/chroma",
        validation_alias="VECTOR_CHROMA_PERSIST_DIR",
    )
    vector_collection_name: str = Field(
        default="policy_kb",
        validation_alias="VECTOR_COLLECTION_NAME",
    )
    vector_database_name: str = Field(
        default="default",
        validation_alias="VECTOR_DATABASE_NAME",
    )
    vector_milvus_uri: str = Field(default="", validation_alias="VECTOR_MILVUS_URI")
    vector_milvus_token: str = Field(default="", validation_alias="VECTOR_MILVUS_TOKEN")

    embedding_model: str = Field(
        default="BAAI/bge-large-zh-v1.5",
        validation_alias="EMBEDDING_MODEL",
    )
    embedding_offline: bool = Field(default=True, validation_alias="EMBEDDING_OFFLINE")
    embedding_api_key: str = Field(default="", validation_alias="EMBEDDING_API_KEY")
    embedding_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        validation_alias="EMBEDDING_BASE_URL",
    )
    embedding_timeout: float = Field(
        default=60.0,
        gt=0.0,
        validation_alias="EMBEDDING_TIMEOUT",
    )
    embedding_dimensions: str = Field(
        default="",
        validation_alias="EMBEDDING_DIMENSIONS",
    )

    database_url: str = Field(
        default="sqlite:///./data/app.db",
        validation_alias="DATABASE_URL",
    )
    database_check_same_thread: bool = Field(default=False)
    database_echo: bool = Field(default=False, validation_alias="DATABASE_ECHO")

    # 公网暴露时的粗粒度限流与 JSON 体大小（上传仍受 KNOWLEDGE_MAX_UPLOAD_SIZE_MB 约束）
    rate_limit_enabled: bool = Field(default=True, validation_alias="RATE_LIMIT_ENABLED")
    trust_x_forwarded_for: bool = Field(
        default=False,
        validation_alias="TRUST_X_FORWARDED_FOR",
    )
    http_chat_post_rpm: int = Field(
        default=60,
        ge=0,
        validation_alias="HTTP_CHAT_POST_RPM",
    )
    http_chat_read_rpm: int = Field(
        default=120,
        ge=0,
        validation_alias="HTTP_CHAT_READ_RPM",
    )
    http_admin_rpm: int = Field(
        default=90,
        ge=0,
        validation_alias="HTTP_ADMIN_RPM",
    )
    http_public_stats_rpm: int = Field(
        default=40,
        ge=0,
        validation_alias="HTTP_PUBLIC_STATS_RPM",
    )
    http_max_json_body_bytes: int = Field(
        default=2_097_152,
        ge=64,
        validation_alias="HTTP_MAX_JSON_BODY_BYTES",
    )

    retrieval_dense_score_threshold: float = Field(
        default=0.30,
        ge=0.0,
        le=1.0,
        validation_alias="RETRIEVAL_DENSE_SCORE_THRESHOLD",
    )
    retrieval_dense_min_results: int = Field(
        default=3,
        ge=1,
        validation_alias="RETRIEVAL_DENSE_MIN_RESULTS",
    )
    retrieval_dense_adaptive_threshold: bool = Field(
        default=True,
        validation_alias="RETRIEVAL_DENSE_ADAPTIVE_THRESHOLD",
    )
    retrieval_dense_min_score_floor: float = Field(
        default=0.05,
        ge=0.0,
        le=1.0,
        validation_alias="RETRIEVAL_DENSE_MIN_SCORE_FLOOR",
    )
    retrieval_hybrid_relative_threshold: float = Field(
        default=0.35,
        ge=0.0,
        le=1.0,
        validation_alias="RETRIEVAL_HYBRID_RELATIVE_THRESHOLD",
    )
    retrieval_hybrid_min_results: int = Field(
        default=3,
        ge=1,
        validation_alias="RETRIEVAL_HYBRID_MIN_RESULTS",
    )
    retrieval_hybrid_absolute_floor: float = Field(
        default=0.10,
        ge=0.0,
        validation_alias="RETRIEVAL_HYBRID_ABSOLUTE_FLOOR",
    )

    hybrid_vector_weight: float = Field(
        default=0.7,
        ge=0.0,
        le=1.0,
        validation_alias="HYBRID_VECTOR_WEIGHT",
    )
    hybrid_bm25_weight: float = Field(
        default=0.15,
        ge=0.0,
        le=1.0,
        validation_alias="HYBRID_BM25_WEIGHT",
    )
    hybrid_enabled: bool = Field(default=False, validation_alias="HYBRID_ENABLED")
    rrf_k: int = Field(default=60, gt=0, validation_alias="RRF_K")
    hybrid_fusion_pool_min: int = Field(
        default=48,
        ge=1,
        validation_alias="HYBRID_FUSION_POOL_MIN",
    )
    hybrid_fusion_pool_cap: int = Field(
        default=64,
        ge=1,
        validation_alias="HYBRID_FUSION_POOL_CAP",
    )
    rerank_enabled: bool = Field(default=False, validation_alias="RERANK_ENABLED")
    rerank_model: str = Field(
        default="BAAI/bge-reranker-base",
        validation_alias="RERANK_MODEL",
    )
    rerank_top_k: int = Field(default=20, ge=1, validation_alias="RERANK_TOP_K")
    diversity_enabled: bool = Field(default=False, validation_alias="DIVERSITY_ENABLED")
    diversity_lambda: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        validation_alias="DIVERSITY_LAMBDA",
    )
    query_rewrite_enabled: bool = Field(
        default=False,
        validation_alias="QUERY_REWRITE_ENABLED",
    )

    # Multi-query 扩展
    multi_query_enabled: bool = Field(default=False, validation_alias="MULTI_QUERY_ENABLED")
    multi_query_model: str = Field(default="", validation_alias="MULTI_QUERY_MODEL")
    multi_query_temperature: float = Field(
        default=0.1, ge=0.0, le=2.0, validation_alias="MULTI_QUERY_TEMPERATURE"
    )
    multi_query_max_tokens: int = Field(
        default=256, gt=0, validation_alias="MULTI_QUERY_MAX_TOKENS"
    )
    multi_query_max_sub: int = Field(
        default=4, ge=1, le=8, validation_alias="MULTI_QUERY_MAX_SUB"
    )

    # 外部重排 API 预留
    rerank_api_provider: Literal["none", "dashscope"] = Field(
        default="none", validation_alias="RERANK_API_PROVIDER"
    )
    rerank_api_key: str = Field(default="", validation_alias="RERANK_API_KEY")
    rerank_api_url: str = Field(default="", validation_alias="RERANK_API_URL")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def knowledge_allowed_extensions(self) -> list[str]:
        parts = [
            p.strip().lower()
            for p in self.knowledge_allowed_extensions_csv.split(",")
            if p.strip()
        ]
        return parts if parts else [".md", ".markdown"]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cors_allowed_origins(self) -> list[str]:
        """``CORS_ALLOWED_ORIGINS``：``*`` 或逗号分隔 Origin（与历史 ``env.py`` 解析一致）。"""
        raw = self.cors_allowed_origins_raw.strip()
        if raw == "*":
            return ["*"]
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        return parts if parts else ["*"]

    @field_validator("debug", mode="before")
    @classmethod
    def _parse_debug_env(cls, value: object) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        return str(value).strip().lower() == "true"

    @field_validator(
        "retrieval_dense_adaptive_threshold",
        "hybrid_enabled",
        "rerank_enabled",
        "diversity_enabled",
        "query_rewrite_enabled",
        "multi_query_enabled",
        mode="before",
    )
    @classmethod
    def _parse_env_bool_true_only(cls, value: object) -> bool:
        """与 ``config/retrieval.py`` 历史语义一致：仅 ``true``（不区分大小写）为真。"""
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        return str(value).strip().lower() == "true"

    @field_validator(
        "intent_llm_enabled",
        "intent_zydk_broad_weak",
        "intent_routing_enabled",
        "intent_llm_after_retrieval",
        "embedding_offline",
        "rate_limit_enabled",
        "trust_x_forwarded_for",
        mode="before",
    )
    @classmethod
    def _parse_env_bool_loose(cls, value: object) -> bool:
        """与历史 env 语义一致：``true``/``1``/``yes``/``on``（不区分大小写）为真。"""
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        return str(value).strip().lower() in ("true", "1", "yes", "on")

    @field_validator("llm_seed", "intent_llm_seed", mode="before")
    @classmethod
    def _parse_optional_digit_seed(cls, value: object) -> Optional[int]:
        if value is None or value == "":
            return None
        if isinstance(value, int):
            return value
        s = str(value).strip()
        if not s:
            return None
        return int(s) if s.isdigit() else None

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> "TypedSettings":
        # ``VECTOR_PROVIDER=cloud`` 时 Milvus URI/Token 在 ``ProviderFactory.create_vector_store``
        # 与 ``validate_config`` 中校验，避免与生产启动「收集多条配置错误」的顺序冲突。

        if self.retrieval_dense_min_score_floor > self.retrieval_dense_score_threshold:
            raise ValueError(
                "RETRIEVAL_DENSE_MIN_SCORE_FLOOR 不能大于 RETRIEVAL_DENSE_SCORE_THRESHOLD"
            )

        if self.intent_retrieval_high_threshold < self.intent_retrieval_low_threshold:
            raise ValueError(
                "INTENT_RETRIEVAL_HIGH_THRESHOLD 须 >= INTENT_RETRIEVAL_LOW_THRESHOLD"
            )

        if not self.intent_llm_model.strip():
            object.__setattr__(self, "intent_llm_model", self.llm_model)

        # 本地嵌入离线时让 HF/transformers 默认走离线模式（与此前模块导入副作用一致）。
        if self.embedding_offline:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

        return self

    def embedding_output_dimension(self) -> int:
        """当前嵌入写入向量库的特征维度；显式 ``EMBEDDING_DIMENSIONS`` 优先。"""
        raw = self.embedding_dimensions.strip()
        if raw:
            return int(raw)
        if self.embedding_provider == "local":
            from services.core.embedding.local import LocalEmbedding

            return LocalEmbedding.MODEL_DIMENSIONS.get(self.embedding_model, 768)
        if self.embedding_provider == "dashscope":
            return 1024
        return 768

    def retrieval_config(self) -> dict[str, Any]:
        """返回与历史 ``RETRIEVAL_CONFIG`` 相同的键名，供检索服务读取。"""
        return {
            "dense_score_threshold": self.retrieval_dense_score_threshold,
            "dense_min_results": self.retrieval_dense_min_results,
            "dense_adaptive_threshold": self.retrieval_dense_adaptive_threshold,
            "dense_min_score_floor": self.retrieval_dense_min_score_floor,
            "hybrid_relative_threshold": self.retrieval_hybrid_relative_threshold,
            "hybrid_min_results": self.retrieval_hybrid_min_results,
            "hybrid_absolute_floor": self.retrieval_hybrid_absolute_floor,
            "hybrid_vector_weight": self.hybrid_vector_weight,
            "hybrid_bm25_weight": self.hybrid_bm25_weight,
            "hybrid_enabled": self.hybrid_enabled,
            "rrf_k": self.rrf_k,
            "hybrid_fusion_pool_min": self.hybrid_fusion_pool_min,
            "hybrid_fusion_pool_cap": self.hybrid_fusion_pool_cap,
            "rerank_enabled": self.rerank_enabled,
            "rerank_model": self.rerank_model,
            "rerank_top_k": self.rerank_top_k,
            "diversity_enabled": self.diversity_enabled,
            "diversity_lambda": self.diversity_lambda,
            "query_rewrite_enabled": self.query_rewrite_enabled,
        }


@lru_cache
def get_settings() -> TypedSettings:
    """获取缓存后的类型化配置实例。"""
    return TypedSettings()


def reset_settings_cache() -> None:
    """清理 settings 缓存，供测试覆盖环境变量后使用。"""
    get_settings.cache_clear()


def get_embedding_output_dimension() -> int:
    """嵌入输出特征维度，与向量库 collection dim 及远程 API ``dimensions`` 一致。"""
    return get_settings().embedding_output_dimension()
