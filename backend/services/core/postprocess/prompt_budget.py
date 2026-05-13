"""
按字符估算的 Prompt 预算裁剪（保守，避免顶满模型上下文）。
裁剪顺序：先删较早的 user/assistant 轮次，再缩短 system（多为 RAG 摘录）。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from config.app import CHAT_MESSAGE_OVERHEAD_TOKENS, TOKEN_ESTIMATE_CHARS_PER_TOKEN

# 与 build_rag_system_prompt 中片段标题一致；裁剪时须保留此前缀及之后的全部内容
RAG_REFERENCE_DOC_MARKER = "【参考文档】"


def estimate_prompt_tokens(
    system_prompt: str,
    messages: List[Dict[str, str]],
    *,
    chars_per_token: float = TOKEN_ESTIMATE_CHARS_PER_TOKEN,
    message_overhead: float = CHAT_MESSAGE_OVERHEAD_TOKENS,
) -> int:
    """粗算发送前 prompt token 量（非 tiktoken 精确值）。"""
    if chars_per_token <= 0.1:
        chars_per_token = 2.3
    text_len = len(system_prompt or "")
    for m in messages:
        text_len += len(_content_str(m))
    msg_units = (1 if system_prompt else 0) + len(messages)
    overhead = message_overhead * msg_units
    return int(text_len / chars_per_token + overhead)


def _content_str(m: Dict[str, str]) -> str:
    c = m.get("content")
    return c if isinstance(c, str) else str(c or "")


def trim_for_prompt_budget(
    system_prompt: str,
    messages: List[Dict[str, str]],
    *,
    max_prompt_tokens: int,
    completion_reserve_tokens: int,
    chars_per_token: float = TOKEN_ESTIMATE_CHARS_PER_TOKEN,
    message_overhead: float = CHAT_MESSAGE_OVERHEAD_TOKENS,
    system_floor_chars: int = 400,
) -> Tuple[str, List[Dict[str, str]]]:
    """
    将 system + messages 压到「估算 prompt tokens」上限内。
    max_prompt_tokens 一般为配置 CHAT_MAX_ESTIMATED_PROMPT_TOKENS。
    """
    cap = max(128, int(max_prompt_tokens - max(0, completion_reserve_tokens)))
    sys = system_prompt or ""
    msgs = list(messages)

    def est() -> int:
        return estimate_prompt_tokens(
            sys,
            msgs,
            chars_per_token=chars_per_token,
            message_overhead=message_overhead,
        )

    while est() > cap and len(msgs) > 1:
        msgs = msgs[1:]

    # RAG 系统提示将【参考文档】放在中后段；若从尾部按比例截断，会只剩规则、整段丢失摘录
    min_rule_head = 0  # 缩无可缩时允许只保留「参考+问题」尾段，仍优于无摘录
    shrink_rounds = 0
    while est() > cap and len(sys) > system_floor_chars:
        shrink_rounds += 1
        ref_at = sys.find(RAG_REFERENCE_DOC_MARKER)
        if ref_at >= 0:
            head, tail = sys[:ref_at], sys[ref_at:]
            if len(head) <= min_rule_head:
                break
            new_len = max(min_rule_head, int(len(head) * 0.82))
            head = head[:new_len].rstrip()
            sys = head + tail
        else:
            keep = max(system_floor_chars, int(len(sys) * 0.82))
            sys = sys[:keep].rstrip()
        if shrink_rounds > 40:
            break

    if est() > cap and len(msgs) == 1:
        m0 = dict(msgs[0])
        body = _content_str(m0)
        if len(body) > 200:
            m0["content"] = body[: max(120, int(len(body) * 0.85))].rstrip() + "…"
            msgs = [m0]

    return sys, msgs
