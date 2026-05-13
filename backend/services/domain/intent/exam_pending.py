"""
考试科目补槽逻辑：给定当前状态，返回补槽引导话术和下一状态。

状态机已移除，补槽由 resolve.py 根据返回结果决定下一步。
本模块提供最简单的补槽话术生成。
"""

from __future__ import annotations

from typing import List, Optional

from services.core.types import IntentContext, RecognizedIntent
from services.domain.intent.types import PRIMARY_EXAM_SUBJECTS

# Deferred import to avoid circular dependency at module load time
_SLOT_DETECTION_REGISTERED = False


def _ensure_registered() -> None:
    """Lazy registration of exam_subjects slot detectors."""
    global _SLOT_DETECTION_REGISTERED
    if _SLOT_DETECTION_REGISTERED:
        return
    from services.domain.intent.slot_detection import (
        register_slot_detector,
        register_fill_prompt_builder,
    )

    register_slot_detector("exam_subjects", detect_missing_exam_slots)
    register_fill_prompt_builder("exam_subjects", build_exam_fill_prompt)
    _SLOT_DETECTION_REGISTERED = True


def build_exam_fill_prompt(
    recognized: RecognizedIntent,
    missing: List[str],
    user_text: str,
    context: Optional[IntentContext],
) -> str:
    """给定用户输入和上下文，返回补槽话术。"""
    last = context.last_intent if context else None
    has_school = False
    has_major = False
    if last:
        s = last.slots or {}
        has_school = bool(s.get("school") or s.get("university_name"))
        has_major = bool(s.get("major") or s.get("enrollment_major"))

    school_in = "school" in missing or "university_code" in missing
    major_in = "major" in missing or "enrollment_major_code" in missing

    if school_in and major_in:
        return "请问您想查哪个院校的哪个专业？"
    elif school_in:
        if has_major:
            return "请问您想查哪个院校？"
        return "请问您想查哪个院校的考试科目？"
    elif major_in:
        if has_school:
            return "请问您想查哪个专业？"
        return "请问您想查哪个专业？"
    else:
        return "请问您想查哪个专业的考试科目？"


def detect_missing_exam_slots(recognized: RecognizedIntent) -> List[str]:
    """检测 exam_subjects 意图的缺失槽位。"""
    missing: List[str] = []
    slots = recognized.slots or {}
    if recognized.primary == PRIMARY_EXAM_SUBJECTS:
        if not slots.get("university_code") and not slots.get("school"):
            missing.append("school")
        if not slots.get("enrollment_major_code") and not slots.get("major"):
            missing.append("major")
    return missing
