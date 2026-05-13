"""聊天服务共享类型（单轮依赖、请求参数、执行结果等；供 handler 与 domain/chat 共用）。"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Protocol, runtime_checkable

from services.core.types import IntentType
from services.domain.intent.types import IntentUnderstandingBackend
from services.knowledge.service import KnowledgeService


@runtime_checkable
class LLMServicePort(Protocol):
    """LLM 调用接口，约束 executor 实际使用的底层服务。

    对应实现为 ``services.core.llm.service.LLMService``。
    仅约束异步创建方法，其他同步方法不在此接口约束范围内。
    """

    async def acreate(self, messages: list[dict], model: str, **kwargs) -> dict: ...


@dataclass
class ChatRuntimeDeps:
    """执行聊天单轮所需的运行时依赖。"""

    llm_service: LLMServicePort | None
    knowledge_service: KnowledgeService | None
    use_rag: bool
    use_mock_fallback: bool
    response_cache: OrderedDict[str, Any]
    intent_backend: IntentUnderstandingBackend | None = None


@dataclass
class TurnOutcome:
    """单轮 resolve 阶段结果，供 json_turn / stream_turn 消费。"""

    handled: bool
    use_rag: bool
    answer: str = ""
    sources: List[dict] = field(default_factory=list)
    intent_usage: Dict[str, int] = field(default_factory=dict)
    requires_slot_fill: bool = False
    intent_type: IntentType | None = None


@dataclass
class TurnExecutionResult:
    """供 JSON/SSE 呈现层复用的统一单轮结果。"""

    session_id: str
    session_replaced: bool
    handled: bool
    idempotent_replay: bool
    message_id: str = ""
    answer: str = ""
    sources: list[dict] | None = None
    usage: dict | None = None
    latency_ms: int = 0
    stream_error: tuple[str, str] | None = None
    intent_type: IntentType | None = None
