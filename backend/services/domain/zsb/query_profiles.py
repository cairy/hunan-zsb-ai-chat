"""
结构化查表：按 dataset_key 的展示/列表配置（YAML 单文件注册表）。

供 domain 查表与 config 启动校验共用；路径解析见 ``_backend_root``。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from config.app import STRUCTURED_QUERY_PROFILES_PATH as _CFG_PROFILES_PATH
from repositories.zsb_data_repo import (
    ZSB_DATASET_COMPETITION_EXEMPTION,
    ZSB_DATASET_ENROLLMENT,
    ZSB_DATASET_ZYDK,
)


def _backend_root() -> Path:
    # .../backend/services/domain/zsb/query_profiles.py → backend/
    return Path(__file__).resolve().parents[3]


def _default_yaml_path() -> Path:
    return _backend_root() / "settings" / "structured_query_profiles.yaml"


def _resolve_configured_path() -> Path:
    raw = (os.environ.get("STRUCTURED_QUERY_PROFILES_PATH") or "").strip()
    if not raw:
        raw = (_CFG_PROFILES_PATH or "").strip()
    if not raw:
        return _default_yaml_path()
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p.resolve()
    backend_root = _backend_root()
    return (backend_root / p).resolve()


@dataclass(frozen=True)
class StructuredQueryProfile:
    citation: Optional[str] = None
    list_max_items: int = 0


_parsed: Optional[Dict[str, Any]] = None
_file_used: Optional[Path] = None


def _parse_document(text: str) -> Dict[str, Any]:
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict):
        raise ValueError("structured_query_profiles: 根须为 mapping")
    return doc


def _load_document() -> Dict[str, Any]:
    global _parsed, _file_used
    path = _resolve_configured_path()
    if not path.is_file():
        raise FileNotFoundError(
            f"structured_query_profiles: 文件不存在: {path}（可设置环境变量 STRUCTURED_QUERY_PROFILES_PATH）"
        )
    with open(path, encoding="utf-8") as f:
        doc = _parse_document(f.read())
    _file_used = path
    _parsed = doc
    return doc


def get_structured_query_profiles_path_used() -> Optional[Path]:
    return _file_used


@lru_cache(maxsize=32)
def get_structured_query_profile(dataset_key: str) -> StructuredQueryProfile:
    if _parsed is None:
        _load_document()
    assert _parsed is not None
    root = _parsed
    defaults = root.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise ValueError("structured_query_profiles: defaults 须为 mapping")
    profiles = root.get("profiles") or {}
    if not isinstance(profiles, dict):
        raise ValueError("structured_query_profiles: profiles 须为 mapping")
    if dataset_key not in profiles:
        raise KeyError(
            f"structured_query_profiles: profiles 中无 dataset_key={dataset_key!r}"
        )
    p = profiles[dataset_key]
    if not isinstance(p, dict):
        raise ValueError(f"structured_query_profiles: profiles[{dataset_key!r}] 须为 mapping")
    merged: Dict[str, Any] = {**defaults, **p}
    c_raw = merged.get("citation")
    if c_raw is None:
        cit: Optional[str] = None
    else:
        cit = c_raw if isinstance(c_raw, str) else str(c_raw)
    return StructuredQueryProfile(
        citation=cit,
        list_max_items=_coerce_int(merged.get("list_max_items", 0), "list_max_items"),
    )


def _coerce_int(v: Any, name: str) -> int:
    if v is None:
        return 0
    if isinstance(v, bool):
        raise ValueError(f"structured_query_profiles: {name} 不可为布尔")
    if isinstance(v, int):
        return v
    try:
        return int(v)
    except (TypeError, ValueError) as e:
        raise ValueError(f"structured_query_profiles: {name} 须为整数") from e


def reset_structured_query_profiles_cache() -> None:
    global _parsed, _file_used
    _parsed = None
    _file_used = None
    # 同步清空 dataset_key→Profile 的派生缓存，避免 reload 后取到旧值
    get_structured_query_profile.cache_clear()


def validate_structured_query_profiles_file() -> List[str]:
    errors: List[str] = []
    try:
        reset_structured_query_profiles_cache()
        doc = _load_document()
    except (OSError, FileNotFoundError) as e:
        return [f"STRUCTURED_QUERY_PROFILES_PATH: {e}"]
    except yaml.YAMLError as e:
        return [f"structured_query_profiles YAML 非法: {e}"]
    except (ValueError, KeyError) as e:
        return [f"structured_query_profiles: {e}"]

    ver = doc.get("version")
    if ver is not None and not isinstance(ver, (int, float, str)):
        errors.append("structured_query_profiles: version 须为数字或字符串")

    try:
        e_key = ZSB_DATASET_ENROLLMENT
        z_key = ZSB_DATASET_ZYDK
        c_key = ZSB_DATASET_COMPETITION_EXEMPTION
        en = get_structured_query_profile(e_key)
        if not (en.citation or "").strip():
            errors.append(
                f"structured_query_profiles: {e_key!r} 的 citation 须为非空字符串"
            )
        zd = get_structured_query_profile(z_key)
        if zd.list_max_items < 1:
            errors.append(
                f"structured_query_profiles: {z_key!r} 的 list_max_items 须 >= 1，当前 {zd.list_max_items}"
            )
        get_structured_query_profile(c_key)
    except (KeyError, ValueError) as e:
        errors.append(str(e))
    return errors
