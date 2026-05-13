"""配置校验逻辑。"""

import os

from .typed_settings import get_settings


def validate_config() -> None:
    """
    启动时校验配置。生产环境缺关键项时抛出 RuntimeError；非生产环境记录 warning。

    Provider、嵌入、管理 Token 与 CORS 等已纳入 ``TypedSettings`` 的项从 ``get_settings()`` 读取，与运行时单源一致；
    ``ENVIRONMENT`` 仍读 ``os.environ``（与 ``config.env`` 启动快照一致，便于与历史脚本对齐）。
    """
    import logging

    log = logging.getLogger("config")

    def _env(key: str, default: str = "") -> str:
        return os.environ.get(key, default)

    env = _env("ENVIRONMENT", "development")
    is_prod = env == "production"
    settings = get_settings()

    errors: list[str] = []

    if is_prod:
        if not settings.llm_api_key.strip():
            errors.append("生产环境需要 LLM_API_KEY")
        if not settings.admin_api_token.strip():
            errors.append("生产环境需要 ADMIN_API_TOKEN")

    if is_prod and settings.cors_allowed_origins == ["*"]:
        errors.append(
            "生产环境禁止 CORS_ALLOWED_ORIGINS=*；请配置具体 Origin（逗号分隔），"
            "微信小程序通常无需开启浏览器跨域，可置空或仅放行管理后台域名"
        )

    # STORAGE_PROVIDER=cos 等非法值在 ``TypedSettings`` 解析阶段即失败，此处不再重复校验。

    vector = settings.vector_provider
    if vector not in ("local", "cloud"):
        errors.append("VECTOR_PROVIDER 仅支持 local 或 cloud")
    if vector == "cloud":
        if not settings.vector_milvus_uri.strip():
            errors.append("VECTOR_PROVIDER=cloud 时需要 VECTOR_MILVUS_URI")
        if not settings.vector_milvus_token.strip():
            errors.append("VECTOR_PROVIDER=cloud 时需要 VECTOR_MILVUS_TOKEN")

    embedding = settings.embedding_provider

    edim = settings.embedding_dimensions.strip()
    if edim:
        try:
            if int(edim) < 1:
                errors.append("EMBEDDING_DIMENSIONS 须 >= 1")
        except ValueError:
            errors.append("EMBEDDING_DIMENSIONS 须为整数")

    if is_prod and embedding == "dashscope" and not settings.embedding_api_key.strip():
        errors.append("生产环境 EMBEDDING_PROVIDER=dashscope 需要 EMBEDDING_API_KEY")

    # 数值范围（主对话 LLM 以 typed settings 为准，与启动预检一致）
    temp = settings.llm_temperature
    if not 0.0 <= temp <= 2.0:
        errors.append("LLM_TEMPERATURE 需在 0~2 之间")

    top_p = settings.llm_top_p
    if not 0.0 < top_p <= 1.0:
        errors.append("LLM_TOP_P 需在 (0, 1] 之间")

    if settings.llm_max_tokens < 1:
        errors.append("LLM_MAX_TOKENS 需 >= 1")

    if settings.intent_llm_max_tokens < 1:
        errors.append("INTENT_LLM_MAX_TOKENS 需 >= 1")
    if not 0.0 <= settings.intent_llm_temperature <= 2.0:
        errors.append("INTENT_LLM_TEMPERATURE 需在 0~2 之间")
    if not 0.0 < settings.intent_llm_top_p <= 1.0:
        errors.append("INTENT_LLM_TOP_P 需在 (0, 1] 之间")

    if settings.intent_retrieval_top_k < 1:
        errors.append("INTENT_RETRIEVAL_TOP_K 需 >= 1")
    for label, v in (
        ("INTENT_RETRIEVAL_HIGH_THRESHOLD", settings.intent_retrieval_high_threshold),
        ("INTENT_RETRIEVAL_LOW_THRESHOLD", settings.intent_retrieval_low_threshold),
        ("INTENT_RETRIEVAL_MIN_MARGIN", settings.intent_retrieval_min_margin),
    ):
        if not 0.0 <= v <= 1.0:
            errors.append(f"{label} 需在 0~1 之间")

    from pathlib import Path as _P

    _pat = settings.intent_pattern_yaml_path.strip()
    _pex = settings.intent_examples_yaml_path.strip()
    if _pat and not _P(_pat).is_file():
        errors.append(f"INTENT_PATTERN_YAML_PATH 文件不存在: {_pat}")
    if _pex and not _P(_pex).is_file():
        errors.append(f"INTENT_EXAMPLES_YAML_PATH 文件不存在: {_pex}")

    r_lambda = settings.diversity_lambda
    if not 0.0 <= r_lambda <= 1.0:
        errors.append("DIVERSITY_LAMBDA 需在 0~1 之间")

    from services.domain.zsb.query_profiles import validate_structured_query_profiles_file

    errors.extend(validate_structured_query_profiles_file())

    if errors:
        msg = "; ".join(errors)
        if is_prod:
            raise RuntimeError(f"配置校验失败: {msg}")
        for e in errors:
            log.warning("配置建议: %s", e)
