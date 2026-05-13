"""按 IntentType 分档的对话上下文限额。"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from services.core.types import IntentType

logger = logging.getLogger("chat.limits")


@dataclass(frozen=True, slots=True)
class ChatLimits:
    """单次对话调用的输出/上下文限额。"""

    max_tokens: int
    history_limit: int


_DEFAULTS: dict[IntentType, ChatLimits] = {
    IntentType.DATA_QUERY: ChatLimits(max_tokens=192, history_limit=2),
    IntentType.KNOWLEDGE_QUERY: ChatLimits(max_tokens=1024, history_limit=6),
    IntentType.HYBRID: ChatLimits(max_tokens=320, history_limit=4),
}


def resolve_chat_limits(intent_type: IntentType) -> ChatLimits:
    """按意图类型返回 max_tokens / history_limit 三档限额，可被环境变量覆盖。"""
    base = _DEFAULTS[intent_type]
    name = intent_type.name

    def _int_env(key: str, default: int) -> int:
        raw = os.environ.get(key)
        if raw is None:
            return default
        try:
            return int(raw)
        except ValueError:
            logger.warning("环境变量 %s 值为 %r，非法整数，回退到默认 %d", key, raw, default)
            return default

    return ChatLimits(
        max_tokens=_int_env(f"CHAT_LIMITS_{name}_TOKENS", base.max_tokens),
        history_limit=_int_env(f"CHAT_LIMITS_{name}_HISTORY", base.history_limit),
    )
