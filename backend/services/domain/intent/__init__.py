"""Domain Intent 层：意图识别。"""

from services.domain.intent.resolve import resolve_intent
from services.domain.intent.types import (
    IntentPipelineResult,
    IntentRoutingTrace,
    IntentUnderstandingBackend,
    PRIMARY_RAG,
    PRIMARY_ZYDK,
    PRIMARY_EXAM_SUBJECTS,
    PRIMARY_KEY_SCHEDULE,
    PRIMARY_ENROLLMENT_SCHOOLS,
    PRIMARY_COMPETITION_EXEMPTION,
)

# Re-export core types for convenience
from services.core.types import IntentContext, IntentResult, IntentType, RecognizedIntent

__all__ = [
    "resolve_intent",
    "IntentType",
    "IntentResult",
    "IntentContext",
    "RecognizedIntent",
    "IntentPipelineResult",
    "IntentUnderstandingBackend",
    "IntentRoutingTrace",
    "PRIMARY_RAG",
    "PRIMARY_ZYDK",
    "PRIMARY_EXAM_SUBJECTS",
    "PRIMARY_KEY_SCHEDULE",
    "PRIMARY_ENROLLMENT_SCHOOLS",
    "PRIMARY_COMPETITION_EXEMPTION",
]
