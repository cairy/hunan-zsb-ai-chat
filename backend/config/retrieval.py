"""检索参数配置。

键名与历史 ``RETRIEVAL_CONFIG`` 字典一致，数据来自 ``TypedSettings``（``get_settings()``）。
"""

from __future__ import annotations

from typing import Any, Dict

from . import env as _env_bootstrap  # noqa: F401 — 触发 .env 加载与其它 config 子模块一致
from .typed_settings import get_settings


def get_retrieval_config() -> Dict[str, Any]:
    """返回检索服务消费的配置字典（与旧模块级 ``RETRIEVAL_CONFIG`` 键相同）。"""
    return get_settings().retrieval_config()


def get_default_retrieval_params() -> Dict[str, Any]:
    """默认检索调用参数（``top_k`` 等）。"""
    cfg = get_retrieval_config()
    return {
        "top_k": 5,
        "use_hybrid": cfg["hybrid_enabled"],
        "use_rerank": cfg["rerank_enabled"],
        "use_diversity": cfg["diversity_enabled"],
        "apply_threshold": True,
    }
