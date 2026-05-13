"""
固定句式正则目录：从 YAML 加载，命中即产出 RecognizedIntent（不走向量与意图 LLM）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from services.core.types import RecognizedIntent
from services.domain.intent.types import (
    PRIMARY_COMPETITION_EXEMPTION,
    PRIMARY_ENROLLMENT_SCHOOLS,
    PRIMARY_EXAM_SUBJECTS,
    PRIMARY_KEY_SCHEDULE,
    PRIMARY_RAG,
    PRIMARY_ZYDK,
)

# 当前允许的 primary（扩展表类时同步）
_ALLOWED_PRIMARY = frozenset({
    PRIMARY_COMPETITION_EXEMPTION,
    PRIMARY_ZYDK,
    PRIMARY_EXAM_SUBJECTS,
    PRIMARY_KEY_SCHEDULE,
    PRIMARY_ENROLLMENT_SCHOOLS,
    PRIMARY_RAG,
})


@dataclass(frozen=True)
class CompiledPattern:
    """单条可匹配规则：名称用于调试与 IntentRoutingTrace。"""

    name: str
    primary: str
    base_slots: Dict[str, str]
    slot_from_groups: Dict[str, str]
    regex: Any  # re.Pattern
    must_not: Tuple[str, ...] = ()


class PatternCatalog:
    """加载 intent_patterns.yaml，提供 match_first。"""

    def __init__(self, patterns: List[CompiledPattern]) -> None:
        self._patterns = patterns

    @property
    def rule_count(self) -> int:
        return len(self._patterns)

    @classmethod
    def empty(cls) -> "PatternCatalog":
        return cls([])

    @classmethod
    def from_yaml_file(cls, path: Path) -> "PatternCatalog":
        if not path.is_file():
            return cls.empty()
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        items = raw.get("patterns") or []
        if not isinstance(items, list):
            return cls.empty()
        compiled: List[CompiledPattern] = []
        import re

        for i, row in enumerate(items):
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or f"pattern_{i}").strip()
            pat = str(row.get("pattern") or "").strip()
            primary = str(row.get("primary") or "").strip().lower()
            if primary not in _ALLOWED_PRIMARY or primary == PRIMARY_RAG:
                continue
            if not pat:
                continue
            base_slots: Dict[str, str] = {}
            slots_raw = row.get("slots")
            if isinstance(slots_raw, dict):
                for k, v in slots_raw.items():
                    if v is not None and str(v).strip():
                        base_slots[str(k).strip()] = str(v).strip()
            slot_from_groups: Dict[str, str] = {}
            sfg = row.get("slot_from_groups")
            if isinstance(sfg, dict):
                for gk, sk in sfg.items():
                    slot_from_groups[str(gk).strip()] = str(sk).strip()
            must_not: Tuple[str, ...] = ()
            mn_raw = row.get("must_not")
            if isinstance(mn_raw, list):
                mn_list = [str(w).strip() for w in mn_raw if w is not None and str(w).strip()]
                if mn_list:
                    must_not = tuple(mn_list)
            try:
                cre = re.compile(pat)
            except re.error:
                continue
            compiled.append(
                CompiledPattern(
                    name=name,
                    primary=primary,
                    base_slots=base_slots,
                    slot_from_groups=slot_from_groups,
                    regex=cre,
                    must_not=must_not,
                )
            )
        return cls(compiled)

    def match_first(self, user_text: str) -> Optional[Tuple[CompiledPattern, RecognizedIntent]]:
        """
        若任一规则命中，返回 (规则, RecognizedIntent)；否则 None。
        置信度固定为 1.0（确定性匹配）。
        """
        t = (user_text or "").strip()
        if not t:
            return None
        for cp in self._patterns:
            m = cp.regex.search(t)
            if not m:
                continue
            if cp.must_not and any(neg in t for neg in cp.must_not):
                continue
            slots = dict(cp.base_slots)
            gd = m.groupdict()
            for grp_name, slot_key in cp.slot_from_groups.items():
                val = gd.get(grp_name)
                if val is not None and str(val).strip():
                    slots[slot_key] = str(val).strip()
            return (
                cp,
                RecognizedIntent(primary=cp.primary, slots=slots, confidence=1.0),
            )
        return None
