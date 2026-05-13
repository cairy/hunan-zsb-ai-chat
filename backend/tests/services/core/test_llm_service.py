"""llm_service：响应解析与 messages 组装的单测。"""
from types import SimpleNamespace

import pytest

from services.core.llm.openai_compatible import normalize_usage_from_response
from services.core.llm.service import (
    build_chat_messages,
    ensure_messages_end_with_user,
    parse_chat_completion_response,
)


def test_parse_chat_completion_response_missing_usage():
    resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content="你好"),
                finish_reason="stop",
            )
        ],
        usage=None,
        model="deepseek-v3.1-terminus",
    )
    out = parse_chat_completion_response(resp)
    assert out["answer"] == "你好"
    assert out["finish_reason"] == "stop"
    assert out["model"] == "deepseek-v3.1-terminus"
    assert out["usage"] == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }


def test_parse_chat_completion_response_null_content_tool_calls():
    resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=None),
                finish_reason="tool_calls",
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=5, completion_tokens=10, total_tokens=15
        ),
        model="m",
    )
    out = parse_chat_completion_response(resp)
    assert out["answer"] == ""
    assert out["finish_reason"] == "tool_calls"
    assert out["usage"]["total_tokens"] == 15


def test_parse_chat_completion_response_raises_without_choices():
    resp = SimpleNamespace(choices=[], usage=None, model="")
    with pytest.raises(ValueError, match="choices"):
        parse_chat_completion_response(resp)


def test_normalize_usage_from_response_partial():
    u = SimpleNamespace(prompt_tokens=None, completion_tokens=3, total_tokens=None)
    assert normalize_usage_from_response(u) == {
        "prompt_tokens": 0,
        "completion_tokens": 3,
        "total_tokens": 0,
    }


def test_build_chat_messages_and_ensure_user_tail():
    msgs = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]
    built = build_chat_messages(msgs, system_prompt="sys")
    assert built[0]["role"] == "system"
    assert built[-1]["role"] == "assistant"
    ensure_messages_end_with_user(built)
    assert built[-1]["role"] == "user"
    assert built[-1]["content"] == "请继续。"


def test_ensure_messages_end_with_user_noop_when_user_last():
    built = [{"role": "user", "content": "x"}]
    ensure_messages_end_with_user(built)
    assert len(built) == 1
