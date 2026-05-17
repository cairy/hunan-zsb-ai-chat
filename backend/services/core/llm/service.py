"""
大模型服务封装（LLM Service）
使用 OpenAI 客户端调用任意 OpenAI-compatible API
支持：TokenHub、OpenAI、Azure、本地模型(Ollama)等
"""

import logging
import time
import asyncio
from typing import Any, Dict, List, Optional

import openai
from openai import AsyncOpenAI

from config.typed_settings import get_settings

from services.core.llm.openai_compatible import (
    build_chat_messages,
    ensure_messages_end_with_user,
    parse_chat_completion_response,
    usage_dict_from_chunk_usage,
    looks_like_stream_options_rejected,
    utc_created_at_str,
)

logger = logging.getLogger(__name__)


class LLMService:
    """
    大模型服务类
    基于 OpenAI 客户端封装，支持任意 OpenAI-compatible API
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = None,
        timeout: int = 60,
    ):
        """
        初始化LLM服务

        Args:
            api_key: API Key（支持TokenHub、OpenAI等）
            base_url: API基础URL（默认从配置文件读取）
            timeout: 请求超时时间（秒）
        """
        if not api_key:
            raise ValueError("API Key不能为空")

        self.api_key = api_key
        settings = get_settings()
        # 优先使用传入的 base_url，其次使用类型化配置中的网关地址。
        self.base_url = base_url or settings.llm_base_url
        self.retry_count = max(0, settings.llm_retry_count)
        self._debug = settings.debug

        # 初始化 OpenAI 客户端
        self.client = AsyncOpenAI(
            api_key=api_key,
            base_url=self.base_url,
            timeout=timeout,
        )

        if self._debug:
            logger.info("LLMService 初始化完成，base_url: %s", self.base_url)

    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: str = "hunyuan-2.0-thinking-20251109",
        temperature: float = 0.3,
        top_p: float = 0.9,
        max_tokens: int = 1024,
        system_prompt: Optional[str] = None,
        seed: Optional[int] = None,
        response_format: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        调用大模型进行对话（非流式）。流式请使用 chat_completion_stream。

        Args:
            messages: 对话历史消息列表
            model: 模型名称 / 服务 ID
            temperature: 采样温度 [0, 2]
            top_p: 核采样参数
            max_tokens: 最大生成 token 数
            system_prompt: 系统提示词
            seed: 随机种子（若服务端支持，同参下更稳定）
            response_format: 若上游支持 OpenAI 风格 json_object，可传 {"type": "json_object"}

        Returns:
            包含 answer、usage 等信息的字典
        """
        try:
            chat_messages = build_chat_messages(messages, system_prompt)
            ensure_messages_end_with_user(chat_messages)

            if self._debug:
                logger.info("调用模型: %s", model)
                logger.info("消息数: %d", len(chat_messages))

            start_time = time.time()

            create_kw: Dict[str, Any] = dict(
                model=model,
                messages=chat_messages,
                temperature=temperature,
                top_p=top_p,
                max_tokens=max_tokens,
                stream=False,
            )
            if seed is not None:
                create_kw["seed"] = seed
            if response_format is not None:
                create_kw["response_format"] = response_format

            response = None
            for attempt in range(self.retry_count + 1):
                try:
                    response = await self.client.chat.completions.create(**create_kw)
                    break
                except Exception:
                    if attempt >= self.retry_count:
                        raise
                    await asyncio.sleep(0.25 * (attempt + 1))

            latency_ms = int((time.time() - start_time) * 1000)
            parsed = parse_chat_completion_response(response)

            if self._debug:
                logger.info("调用成功，延迟: %dms", latency_ms)
                logger.info("Tokens: %s", parsed["usage"])

            parsed["latency_ms"] = latency_ms
            parsed["created_at"] = utc_created_at_str()
            return parsed

        except Exception as e:
            # 如果是 BadRequestError 且包含 response_format 错误，可能是模型不支持 json_object，
            # 这种情况由调用方决定是否重试，此处不打印堆栈以减少日志干扰。
            if isinstance(e, openai.BadRequestError) and "response_format" in str(e):
                logger.warning("LLM 调用失败 (模型可能不支持 response_format): %s", e)
            else:
                logger.exception("LLM 调用失败 model=%s", model)
            raise RuntimeError("调用模型失败") from e

    async def chat_completion_stream(
        self,
        messages: List[Dict[str, str]],
        model: str = "hunyuan-2.0-thinking-20251109",
        temperature: float = 0.3,
        top_p: float = 0.9,
        max_tokens: int = 1024,
        system_prompt: Optional[str] = None,
        seed: Optional[int] = None,
        stream_usage: Optional[Dict[str, int]] = None,
    ):
        """
        流式调用大模型。yield 文本片段。

        Args:
            stream_usage: 若传入空 dict，流式结束后尽可能写入 prompt_tokens /
                completion_tokens / total_tokens（依赖上游是否支持 stream_options.include_usage）。

        Yields:
            文本片段（str）
        """
        try:
            chat_messages = build_chat_messages(messages, system_prompt)
            ensure_messages_end_with_user(chat_messages)

            if self._debug:
                logger.info("流式调用模型: %s", model)

            create_kw: Dict[str, Any] = dict(
                model=model,
                messages=chat_messages,
                temperature=temperature,
                top_p=top_p,
                max_tokens=max_tokens,
                stream=True,
            )
            if seed is not None:
                create_kw["seed"] = seed

            create_base = dict(create_kw)
            event_stream = None
            for attempt in range(self.retry_count + 1):
                try:
                    try:
                        event_stream = await self.client.chat.completions.create(
                            **create_base,
                            stream_options={"include_usage": True},
                        )
                    except Exception as inner_e:
                        if looks_like_stream_options_rejected(inner_e):
                            event_stream = await self.client.chat.completions.create(**create_base)
                        else:
                            raise
                    break
                except Exception:
                    if attempt >= self.retry_count:
                        raise
                    await asyncio.sleep(0.25 * (attempt + 1))

            last_usage: Optional[Any] = None
            async for chunk in event_stream:
                u = getattr(chunk, "usage", None)
                if u is not None:
                    last_usage = u

                if not chunk.choices:
                    continue

                choice = chunk.choices[0]
                text_piece = ""

                if getattr(choice, "delta", None) and getattr(choice.delta, "content", None):
                    text_piece = choice.delta.content

                if (
                    not text_piece
                    and getattr(choice, "message", None)
                    and getattr(choice.message, "content", None)
                ):
                    text_piece = choice.message.content

                if text_piece:
                    yield text_piece

            if stream_usage is not None and last_usage is not None:
                stream_usage.update(usage_dict_from_chunk_usage(last_usage))

        except Exception as e:
            logger.exception("LLM 流式调用失败 model=%s", model)
            raise RuntimeError("流式调用模型失败") from e

    async def acreate(
        self,
        messages: List[Dict[str, str]],
        model: str,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """兼容 ``LLMServicePort.acreate``：返回原始 OpenAI 响应字典（含 choices / usage）。"""
        chat_messages = build_chat_messages(messages, kwargs.pop("system_prompt", None))
        ensure_messages_end_with_user(chat_messages)

        create_kw: Dict[str, Any] = dict(
            model=model,
            messages=chat_messages,
            temperature=kwargs.pop("temperature", 0.3),
            top_p=kwargs.pop("top_p", 0.9),
            max_tokens=kwargs.pop("max_tokens", 1024),
            stream=False,
        )
        if "seed" in kwargs:
            create_kw["seed"] = kwargs.pop("seed")
        create_kw.update(kwargs)

        response = await self.client.chat.completions.create(**create_kw)
        return response.model_dump()


# 单例模式实例
_llm_service: Optional[LLMService] = None


def init_llm_service(api_key: str, base_url: str = None) -> LLMService:
    """
    初始化全局LLM服务实例

    Args:
        api_key: API Key
        base_url: API基础URL

    Returns:
        LLMService实例
    """
    global _llm_service
    _llm_service = LLMService(api_key, base_url)
    return _llm_service


def get_llm_service() -> Optional[LLMService]:
    """
    获取全局LLM服务实例

    Returns:
        LLMService实例，如果未初始化则返回None
    """
    return _llm_service
