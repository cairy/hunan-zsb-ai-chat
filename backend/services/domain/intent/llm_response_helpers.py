"""OpenAI-compatible 响应字典解析（merge_output 等共用）。"""

from __future__ import annotations

from typing import Any, Dict, Optional


def extract_content(resp: Dict[str, Any]) -> Optional[str]:
    """从 OpenAI-compatible 响应字典中提取文本内容。"""
    choices = resp.get("choices") or resp.get("output", {}).get("choices", [])
    if choices:
        return choices[0].get("message", {}).get("content") or choices[0].get("text", "")
    return None


def extract_usage(resp: Dict[str, Any]) -> dict:
    """从响应字典中提取 token 用量。"""
    if isinstance(resp, dict):
        u = resp.get("usage", {})
        return {
            "prompt_tokens": int(u.get("prompt_tokens", 0) or 0),
            "completion_tokens": int(u.get("completion_tokens", 0) or 0),
            "total_tokens": int(u.get("total_tokens", 0) or 0),
        }
    return {}
