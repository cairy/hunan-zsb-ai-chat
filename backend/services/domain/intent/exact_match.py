"""L0 精确匹配索引：QUICK_ACTIONS 中带 primary 的条目预编译为 dict，标准化后 O(1) 哈希查找。"""

from __future__ import annotations

import asyncio
import logging
import unicodedata
from dataclasses import dataclass
from typing import Dict, Iterable, Optional

from services.core.types import RecognizedIntent
from services.domain.intent.types import (
    PRIMARY_COMPETITION_EXEMPTION,
    PRIMARY_ENROLLMENT_SCHOOLS,
    PRIMARY_EXAM_SUBJECTS,
    PRIMARY_KEY_SCHEDULE,
    PRIMARY_ZYDK,
)

_intent_logger = logging.getLogger("intent.trace")

_ALLOWED_PRIMARY = frozenset({
    PRIMARY_ZYDK,
    PRIMARY_EXAM_SUBJECTS,
    PRIMARY_KEY_SCHEDULE,
    PRIMARY_ENROLLMENT_SCHOOLS,
    PRIMARY_COMPETITION_EXEMPTION,
})


def normalize_for_exact_match(text: str) -> str:
    """全角→半角 + 去前后空白。"""
    if text is None:
        return ""
    return unicodedata.normalize("NFKC", str(text)).strip()


@dataclass(frozen=True)
class ExactMatchIndex:
    _table: Dict[str, RecognizedIntent]

    @classmethod
    def from_rows(cls, rows: Iterable[dict]) -> "ExactMatchIndex":
        table: Dict[str, RecognizedIntent] = {}
        for row in rows:
            primary = row.get("primary")
            if not primary or primary not in _ALLOWED_PRIMARY:
                continue
            query = normalize_for_exact_match(row.get("query") or "")
            if not query:
                continue
            slots_raw = row.get("slots") or {}
            slots = {str(k): str(v) for k, v in slots_raw.items() if v is not None}
            table[query] = RecognizedIntent(primary=primary, slots=slots, confidence=1.0)
        return cls(_table=table)

    def lookup(self, user_text: str) -> Optional[RecognizedIntent]:
        key = normalize_for_exact_match(user_text)
        if not key:
            return None
        hit = self._table.get(key)
        if hit is not None:
            _intent_logger.info(
                f"intent.level=l0 hit=exact_match query={user_text!r} "
                f"primary={hit.primary} slots={dict(hit.slots)}",
                extra={"chat_ctx": f'{{"level":"l0","hit":"exact_match","primary":"{hit.primary}"}}'},
            )
        else:
            _intent_logger.info(
                f"intent.level=l0 skip=exact_match query={user_text!r}",
                extra={"chat_ctx": '{"level":"l0","skip":"exact_match"}'},
            )
        return hit


_index_singleton: Optional[ExactMatchIndex] = None
_index_lock = asyncio.Lock()


async def get_exact_match_index() -> ExactMatchIndex:
    """单例：首次构建后缓存。从 QUICK_ACTIONS 读取数据。"""
    global _index_singleton
    if _index_singleton is not None:
        return _index_singleton
    async with _index_lock:
        if _index_singleton is None:
            from config.app import QUICK_ACTIONS
            _index_singleton = ExactMatchIndex.from_rows(QUICK_ACTIONS)
    return _index_singleton


def reset_exact_match_index_for_tests() -> None:
    global _index_singleton
    _index_singleton = None
