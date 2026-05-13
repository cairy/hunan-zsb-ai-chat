"""按 IntentType 分档的对话上下文/输出 token 限额单元测试。"""

from __future__ import annotations

import pytest

from services.core.types import IntentType
from services.domain.chat.turn.limits import ChatLimits, resolve_chat_limits


def test_data_query_limits_default():
    lim = resolve_chat_limits(IntentType.DATA_QUERY)
    assert isinstance(lim, ChatLimits)
    assert lim.max_tokens == 192
    assert lim.history_limit == 2


def test_knowledge_query_limits_default():
    lim = resolve_chat_limits(IntentType.KNOWLEDGE_QUERY)
    assert lim.max_tokens == 1024
    assert lim.history_limit == 6


def test_hybrid_limits_default():
    lim = resolve_chat_limits(IntentType.HYBRID)
    assert lim.max_tokens == 320
    assert lim.history_limit == 4


def test_env_override_tokens(monkeypatch):
    monkeypatch.setenv("CHAT_LIMITS_DATA_QUERY_TOKENS", "100")
    lim = resolve_chat_limits(IntentType.DATA_QUERY)
    assert lim.max_tokens == 100
    assert lim.history_limit == 2  # 未覆盖项继续走默认


def test_env_override_history(monkeypatch):
    monkeypatch.setenv("CHAT_LIMITS_HYBRID_HISTORY", "1")
    lim = resolve_chat_limits(IntentType.HYBRID)
    assert lim.max_tokens == 320
    assert lim.history_limit == 1


def test_env_override_invalid_falls_back_to_default(monkeypatch):
    """非法整数应静默回退到默认值，避免线上 env 配错把流量打挂。"""
    monkeypatch.setenv("CHAT_LIMITS_DATA_QUERY_TOKENS", "not-a-number")
    lim = resolve_chat_limits(IntentType.DATA_QUERY)
    assert lim.max_tokens == 192


def test_chat_limits_is_frozen():
    lim = ChatLimits(max_tokens=10, history_limit=1)
    with pytest.raises((AttributeError, Exception)):
        lim.max_tokens = 99  # type: ignore[misc]
