"""通用缺槽检测 + SlotSchema 注册表。

支持两种缺槽检测方式：
1. 简单 AND 条件：通过 register_required_slots 声明必需槽位
2. 复杂逻辑：通过 register_slot_detector 注册专用检测函数

同时提供 FillPromptBuilder 注册表，用于生成补槽引导话术。
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Set

from services.core.types import IntentContext, RecognizedIntent

SlotDetector = Callable[[RecognizedIntent], List[str]]
FillPromptBuilder = Callable[
    [RecognizedIntent, List[str], str, Optional[IntentContext]], str
]

# 复杂缺槽检测函数注册表
_COMPLEX_DETECTORS: Dict[str, SlotDetector] = {}

# 简单槽位配置：默认行为是「所有列出的槽位都必须存在」
_REQUIRED_SLOTS: Dict[str, Set[str]] = {}

# 补槽话术 builder 注册表
_FILL_BUILDERS: Dict[str, FillPromptBuilder] = {}


def register_slot_detector(primary: str, detector: SlotDetector) -> None:
    """注册某个 primary 的专用缺槽检测函数（覆盖默认 AND 逻辑）。"""
    _COMPLEX_DETECTORS[primary] = detector


def register_required_slots(primary: str, slots: Set[str]) -> None:
    """注册某个 primary 的必需槽位（简单 AND 逻辑）。"""
    _REQUIRED_SLOTS[primary] = set(slots)


def reset_slot_registries_for_tests() -> None:
    """测试用：清空所有槽位注册表。"""
    _COMPLEX_DETECTORS.clear()
    _REQUIRED_SLOTS.clear()
    _FILL_BUILDERS.clear()


def detect_missing_slots(recognized: RecognizedIntent) -> List[str]:
    """
    通用缺槽检测入口。

    优先级：
    1. 若 primary 注册了专用 detector → 调用 detector
    2. 否则检查 _REQUIRED_SLOTS 中的简单 AND 条件
    3. 无配置 → 无缺槽
    """
    primary = recognized.primary
    slots = recognized.slots or {}

    detector = _COMPLEX_DETECTORS.get(primary)
    if detector:
        return detector(recognized)

    required = _REQUIRED_SLOTS.get(primary)
    if required:
        return [slot for slot in required if not slots.get(slot)]

    return []


def register_fill_prompt_builder(primary: str, builder: FillPromptBuilder) -> None:
    _FILL_BUILDERS[primary] = builder


def build_slot_fill_prompt(
    recognized: RecognizedIntent,
    missing: List[str],
    user_text: str = "",
    context: Optional[IntentContext] = None,
) -> str:
    """根据 primary、缺失槽位和上下文生成引导话术。"""
    builder = _FILL_BUILDERS.get(recognized.primary)
    if builder:
        return builder(recognized, missing, user_text, context)

    slot_labels = {"school": "院校", "major": "专业", "zkzy_hint": "专科专业"}
    names = "、".join(slot_labels.get(s, s) for s in missing)
    return f"请补充以下信息：{names}。"
