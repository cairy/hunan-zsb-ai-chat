"""Core 共用类型定义。IntentResult / IntentContext / RecognizedIntent 等由所有层共享。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class IntentType(Enum):
    DATA_QUERY = "data_query"
    KNOWLEDGE_QUERY = "knowledge_query"
    HYBRID = "hybrid"


@dataclass
class RecognizedIntent:
    """被识别出的用户意图：查询类型 + 已填充的槽位。"""

    primary: str
    slots: Dict[str, str] = field(default_factory=dict)
    confidence: float = 0.0
    raw_model_usage: Optional[Dict[str, int]] = None

    def to_dict(self) -> dict:
        return {
            "primary": self.primary,
            "slots": dict(self.slots),
            "confidence": self.confidence,
            "raw_model_usage": self.raw_model_usage,
        }

    @staticmethod
    def from_dict(d: Optional[dict]) -> Optional["RecognizedIntent"]:
        if not d or not isinstance(d, dict):
            return None
        pk = d.get("primary")
        if not pk:
            return None
        return RecognizedIntent(
            primary=str(pk),
            slots={str(k): str(v) for k, v in (d.get("slots") or {}).items()},
            confidence=float(d.get("confidence") or 0.0),
            raw_model_usage=d.get("raw_model_usage"),
        )


@dataclass
class IntentContext:
    """一轮对话的上下文信息，由编排层维护，不持久化。"""

    history_summary: str = ""
    last_intent: Optional[RecognizedIntent] = None
    last_user_text: str = ""

    def to_dict(self) -> dict:
        return {
            "history_summary": self.history_summary,
            "last_intent": self.last_intent.to_dict() if self.last_intent else None,
            "last_user_text": self.last_user_text,
        }

    @staticmethod
    def from_dict(d: dict) -> "IntentContext":
        last_intent = None
        li = d.get("last_intent") if isinstance(d, dict) else None
        if li:
            last_intent = RecognizedIntent.from_dict(li)
        return IntentContext(
            history_summary=str(d.get("history_summary", "")) if isinstance(d, dict) else "",
            last_intent=last_intent,
            last_user_text=str(d.get("last_user_text", "")) if isinstance(d, dict) else "",
        )


@dataclass
class IntentResult:
    """意图识别的输出结果。"""

    type: IntentType = IntentType.KNOWLEDGE_QUERY
    recognized: Optional[List[RecognizedIntent]] = None
    rag_query: Optional[str] = None
    fill_prompt: Optional[str] = None
    missing_slots: Optional[List[str]] = None
    confidence: float = 0.0
    usage: Dict[str, int] = field(default_factory=dict)
    rewrite_suggested: bool = False

    @property
    def needs_fill(self) -> bool:
        return self.fill_prompt is not None

    def to_dict(self) -> dict:
        return {
            "type": self.type.value,
            "recognized": [r.to_dict() for r in (self.recognized or [])],
            "rag_query": self.rag_query,
            "fill_prompt": self.fill_prompt,
            "missing_slots": self.missing_slots,
            "confidence": self.confidence,
            "usage": dict(self.usage),
            "rewrite_suggested": self.rewrite_suggested,
        }


@dataclass
class QueryResult:
    """structured 查询的执行结果。"""

    found: bool
    content: str = ""
    sources: List[Dict[str, Any]] = field(default_factory=list)
    source_meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "found": self.found,
            "content": self.content,
            "sources": list(self.sources),
            "source_meta": dict(self.source_meta),
        }
