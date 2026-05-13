"""
OpenAI Chat Completions 兼容适配：消息组装、流式参数探测、响应解析。
新增厂商差异时优先改此模块，而非散落修改 LLMService。
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from config.typed_settings import get_settings

logger = logging.getLogger(__name__)


def _coerce_text_content(content: Any) -> str:
    """messages[].content 在文档中为字符串；兼容 None 或非字符串上游。"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return str(content)


def build_chat_messages(
    messages: List[Dict[str, str]],
    system_prompt: Optional[str] = None,
) -> List[Dict[str, str]]:
    """组装 OpenAI Chat Completions 的 messages（含可选 system）。"""
    chat_messages: List[Dict[str, str]] = []
    if system_prompt:
        chat_messages.append({"role": "system", "content": system_prompt})
    for msg in messages:
        chat_messages.append(
            {
                "role": msg.get("role", "user"),
                "content": _coerce_text_content(msg.get("content")),
            }
        )
    return chat_messages


def ensure_messages_end_with_user(chat_messages: List[Dict[str, str]]) -> None:
    """
    TokenHub / OpenAI 对话约定：messages 须以 user 结尾（见官方 messages 说明）。
    若末条为 assistant，追加一条占位 user，避免 400；若仅有 system，补一条 user。
    """
    if not chat_messages:
        return
    last_role = chat_messages[-1].get("role")
    if last_role == "user":
        return
    if last_role == "assistant":
        if get_settings().debug:
            logger.debug(
                "messages 末条为 assistant，已追加 user 以满足接口约定"
            )
        chat_messages.append({"role": "user", "content": "请继续。"})
        return
    if last_role == "system":
        if get_settings().debug:
            logger.debug(
                "messages 仅有 system 末条，已追加 user 以满足接口约定"
            )
        chat_messages.append({"role": "user", "content": "请回答。"})


def normalize_usage_from_response(usage: Any) -> Dict[str, int]:
    """从 SDK usage 对象或 None 得到统一 dict。"""
    if usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    return {
        "prompt_tokens": int(getattr(usage, "prompt_tokens", None) or 0),
        "completion_tokens": int(getattr(usage, "completion_tokens", None) or 0),
        "total_tokens": int(getattr(usage, "total_tokens", None) or 0),
    }


def parse_chat_completion_response(response: Any) -> Dict[str, Any]:
    """
    解析非流式 chat.completion 响应为业务 dict（供 chat_completion 与单测使用）。
    """
    if not getattr(response, "choices", None):
        raise ValueError("响应缺少 choices")
    choice0 = response.choices[0]
    msg = choice0.message
    raw_content = getattr(msg, "content", None)
    answer = _coerce_text_content(raw_content)
    finish_reason = getattr(choice0, "finish_reason", None)
    if finish_reason == "tool_calls" and not answer:
        answer = ""
    usage = normalize_usage_from_response(getattr(response, "usage", None))
    model = getattr(response, "model", "") or ""
    return {
        "answer": answer,
        "finish_reason": finish_reason,
        "model": model,
        "usage": usage,
    }


def usage_dict_from_chunk_usage(usage: Any) -> Dict[str, int]:
    return normalize_usage_from_response(usage)


def looks_like_stream_options_rejected(exc: Exception) -> bool:
    """判断是否为网关不支持 stream_options / include_usage 的典型错误。"""
    text = f"{type(exc).__name__} {exc}".lower()
    if "stream_options" in text or "include_usage" in text:
        return True
    if "unknown" in text and "parameter" in text:
        return True
    if "unsupported" in text and "stream" in text:
        return True
    code = getattr(exc, "status_code", None)
    if code == 400 and ("parameter" in text or "invalid" in text):
        return True
    return False


def utc_created_at_str() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
