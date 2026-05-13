"""免试竞赛意图的缺槽检测与补槽话术。"""

from __future__ import annotations

from typing import List, Optional

from services.core.types import IntentContext, RecognizedIntent
from services.domain.intent.types import PRIMARY_COMPETITION_EXEMPTION

_SLOT_DETECTION_REGISTERED = False


def _ensure_registered() -> None:
    """Lazy registration of competition_exemption slot detectors."""
    global _SLOT_DETECTION_REGISTERED
    if _SLOT_DETECTION_REGISTERED:
        return
    from services.domain.intent.slot_detection import (
        register_slot_detector,
        register_fill_prompt_builder,
    )

    register_slot_detector(
        PRIMARY_COMPETITION_EXEMPTION, detect_missing_competition_slots
    )
    register_fill_prompt_builder(
        PRIMARY_COMPETITION_EXEMPTION, build_competition_fill_prompt
    )
    _SLOT_DETECTION_REGISTERED = True


def build_competition_fill_prompt(
    recognized: RecognizedIntent,
    missing: List[str],
    user_text: str,
    context: Optional[IntentContext],
) -> str:
    """返回免试竞赛查询的补槽引导话术。"""
    return (
        "请告诉我：您参加的是什么竞赛（赛项名称），"
        "或者您的专科专业/专业类是什么？"
    )


def detect_missing_competition_slots(recognized: RecognizedIntent) -> List[str]:
    """检测 competition_exemption 意图的缺失槽位。

    本查询只需要 competition_hint（赛项名）或 major_hint（专业/专业类名）
    至少有一个即可；两者皆无时视为缺槽。
    """
    slots = recognized.slots or {}
    has_comp = bool((slots.get("competition_hint") or "").strip())
    has_major = bool((slots.get("major_hint") or "").strip())
    if has_comp or has_major:
        return []
    return ["hint"]
