from services.core.types import RecognizedIntent
from services.domain.intent.slot_detection import (
    build_slot_fill_prompt,
    detect_missing_slots,
    register_fill_prompt_builder,
    register_required_slots,
)


def test_simple_and_missing_slots():
    register_required_slots("test_primary", {"slot_a", "slot_b"})

    ri = RecognizedIntent(primary="test_primary", slots={"slot_a": "value"})
    missing = detect_missing_slots(ri)
    assert missing == ["slot_b"]


def test_simple_and_no_missing():
    register_required_slots("test_primary2", {"slot_a"})

    ri = RecognizedIntent(primary="test_primary2", slots={"slot_a": "value"})
    missing = detect_missing_slots(ri)
    assert missing == []


def test_no_config_returns_empty():
    ri = RecognizedIntent(primary="unknown", slots={})
    missing = detect_missing_slots(ri)
    assert missing == []


def test_default_fill_prompt():
    register_required_slots("fill_test", {"school", "major"})

    ri = RecognizedIntent(primary="fill_test", slots={})
    prompt = build_slot_fill_prompt(ri, ["school", "major"])
    assert "院校" in prompt
    assert "专业" in prompt


def test_custom_fill_prompt_builder():
    def custom_builder(recognized, missing, user_text, context):
        return f"请告诉我{missing[0]}"

    register_fill_prompt_builder("custom_primary", custom_builder)

    ri = RecognizedIntent(primary="custom_primary", slots={})
    prompt = build_slot_fill_prompt(ri, ["school"], user_text="", context=None)
    assert prompt == "请告诉我school"
