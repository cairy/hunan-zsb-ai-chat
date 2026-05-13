"""Intent 层类型：扩展 core/types，包含 IntentPipelineResult 等中间类型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol

from services.core.types import RecognizedIntent


# ── 常量：primary 查询类型标识 ──────────────────────────────────────────────

PRIMARY_RAG = "rag"
PRIMARY_EXAM_SUBJECTS = "exam_subjects"
PRIMARY_ZYDK = "zydk"
PRIMARY_KEY_SCHEDULE = "key_schedule"
PRIMARY_ENROLLMENT_SCHOOLS = "enrollment_schools"
PRIMARY_COMPETITION_EXEMPTION = "competition_exemption"

CONTROL_CONTINUE = "continue"
CONTROL_CANCEL = "cancel"
CONTROL_SWITCH_TOPIC = "switch_topic"
CONTROL_RESTART = "restart"


@dataclass
class PendingExamIntent:
    """考试科目 pending 场景的受约束语义输出。"""

    control_action: str = CONTROL_CONTINUE
    school_hint: str = ""
    major_hint: str = ""
    confidence: float = 0.0
    raw_model_usage: Optional[Dict[str, int]] = None
    fill_prompt: str = ""


# ── Pipeline 中间类型 ────────────────────────────────────────────────────────

@dataclass
class IntentRoutingTrace:
    stage: str = ""
    detail: str = ""
    pattern_name: str = ""
    top_score: float = 0.0
    margin: float = 0.0


@dataclass
class IntentPipelineResult:
    outcome: str = "fallback_rag"  # structured_ready | need_llm | fallback_rag
    structured: Optional[RecognizedIntent] = None
    retrieval_hits: List[Dict[str, Any]] = field(default_factory=list)
    trace: IntentRoutingTrace = field(default_factory=IntentRoutingTrace)
    rewrite_suggested: bool = False


# IntentResult 的 IntentUnderstandingBackend 协议
class IntentUnderstandingBackend(Protocol):
    async def understand(
        self, user_text: str, hint: Dict[str, Any]
    ) -> List[RecognizedIntent]:
        ...
