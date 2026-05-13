"""历史摘要压缩与 TurnOutcome 字段的轻量测试。"""

from __future__ import annotations

from config.typed_settings import reset_settings_cache
from services.domain.chat.types import TurnOutcome
from services.domain.chat.turn.session_setup import _compress_history
from services.domain.intent.pipeline import (
    reset_intent_routing_caches_for_tests,
)


def setup_module():
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()


def teardown_module():
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()


def test_compress_history_empty():
    assert _compress_history([]) == ""


def test_compress_history_truncates():
    class MockMsg:
        role = "user"
        content = "a" * 100

    result = _compress_history([MockMsg()])
    assert len(result) < 100


def test_compress_history_both_roles():
    class UserMsg:
        role = "user"
        content = "湖南大学计算机考什么"

    class AsstMsg:
        role = "assistant"
        content = "考试科目是高数和英语"

    result = _compress_history([UserMsg(), AsstMsg()])
    assert "用户" in result
    assert "助手" in result


def test_turn_outcome_fields():
    r = TurnOutcome(
        handled=True,
        use_rag=False,
        answer="考试科目是高数",
        sources=[{"content": "source"}],
        intent_usage={"total_tokens": 100},
    )
    assert r.handled is True
    assert r.use_rag is False
    assert r.answer == "考试科目是高数"
    assert "source" in str(r.sources)
