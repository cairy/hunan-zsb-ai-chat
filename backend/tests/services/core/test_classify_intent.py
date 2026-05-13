"""resolve_intent() 与 slot_detection 单元测试。"""

from __future__ import annotations

from config.typed_settings import reset_settings_cache
from services.core.types import RecognizedIntent
from services.domain.intent.slot_detection import (
    detect_missing_slots,
    register_required_slots,
    reset_slot_registries_for_tests,
)
from services.domain.intent.pipeline import (
    reset_intent_routing_caches_for_tests,
)


def setup_module():
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()
    reset_slot_registries_for_tests()


def teardown_module():
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()
    reset_slot_registries_for_tests()


def test_detect_missing_slots_both_missing():
    register_required_slots("zydk", {"school", "major"})
    ri = RecognizedIntent(primary="zydk", slots={})
    missing = detect_missing_slots(ri)
    assert "school" in missing
    assert "major" in missing


def test_detect_missing_slots_school_missing():
    register_required_slots("zydk", {"school", "major"})
    ri = RecognizedIntent(primary="zydk", slots={"major": "计算机"})
    missing = detect_missing_slots(ri)
    assert "school" in missing
    assert "major" not in missing


def test_detect_missing_slots_none_missing():
    register_required_slots("zydk", {"school", "major"})
    ri = RecognizedIntent(primary="zydk", slots={"school": "湖南大学", "major": "计算机"})
    missing = detect_missing_slots(ri)
    assert missing == []
