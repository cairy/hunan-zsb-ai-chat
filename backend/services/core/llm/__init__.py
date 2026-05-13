"""Core LLM 层：OpenAI-compatible LLM 调用。"""

from services.core.llm.service import (
    LLMService,
    init_llm_service,
    get_llm_service,
)

__all__ = ["LLMService", "init_llm_service", "get_llm_service"]
