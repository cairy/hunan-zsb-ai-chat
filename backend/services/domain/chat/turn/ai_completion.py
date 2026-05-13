"""主问答执行、降级与 token 使用量合并。"""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from typing import Any, Optional

from config.typed_settings import get_settings
from services.domain.chat.turn.answer_cache import (
    build_cache_key,
    get_cached_response,
    set_cached_response,
)
from services.domain.chat.turn.limits import ChatLimits
from services.domain.chat.turn.rag_prompt_builder import build_rag_payload
from services.knowledge.service import KnowledgeService
from services.core.postprocess.answer_postprocess import sanitize_answer_text

logger = logging.getLogger("chat.ai")


def merge_token_usage(a, b) -> dict:
    """累加两路 token 统计（意图小模型 + 主 RAG/对话）。"""
    a = a or {}
    b = b or {}
    if not a and not b:
        return {}
    pt = int(a.get("prompt_tokens", a.get("prompt", 0)) or 0) + int(
        b.get("prompt_tokens", b.get("prompt", 0)) or 0
    )
    ct = int(a.get("completion_tokens", a.get("completion", 0)) or 0) + int(
        b.get("completion_tokens", b.get("completion", 0)) or 0
    )
    tot = int(a.get("total_tokens", a.get("total", 0)) or 0) + int(
        b.get("total_tokens", b.get("total", 0)) or 0
    )
    if tot == 0 and (pt or ct):
        tot = pt + ct
    return {
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": tot,
    }


def generate_mock_answer(message: str) -> str:
    message_lower = message.lower()
    responses = {
        "报名": "2025年专升本报名时间为3月1日至3月15日，考生需登录省教育考试院官网进行网上报名。报名时需准备身份证、学生证、近期免冠照片等材料。",
        "条件": "专升本报名条件：1.全日制普通高校专科应届毕业生；2.在校期间无处分记录；3.成绩合格；4.符合报考专业的相关要求。",
        "科目": "湖南省统招专升本各招生专业考试科目以当年招生高校公布的简章及《各招生专业考试科目》查询结果为准。请登录湖南省普通高等学校专升本考试信息管理平台（https://zsb.hneao.cn/ks/）按院校与专业查询，勿以其它省份科目模板替代。",
        "流程": "专升本录取流程：1.网上报名（3月）；2.资格审核；3.打印准考证；4.参加考试（4月）；5.成绩查询；6.志愿填报；7.录取通知。",
        "分数": "往年录取分数线因专业而异：文科类一般在200-250分，理科类在180-230分，艺术类在150-200分。具体分数线每年会根据报考情况调整。",
        "时间": "2025年专升本考试时间预计为4月中下旬，具体时间以官方通知为准。建议考生提前1-2个月开始系统复习。",
        "费用": "专升本报名费用一般为每人120-150元，考试费用另计。具体收费标准以各省教育考试院公布为准。",
        "志愿": "专升本志愿填报一般在成绩公布后进行，考生可填报多个平行志愿。填报时要注意梯度，合理分配冲刺、稳妥、保底志愿。",
        "调剂": "如果第一志愿未被录取，可以申请调剂到其他未满额的专业或院校。调剂一般在第一批录取结束后进行。",
    }
    for keyword, response in responses.items():
        if keyword in message_lower:
            return response
    return "您好！我是专升本政策AI助手。我可以为您解答关于统招专升本的报名时间、报名条件、考试科目、录取流程等问题。请问您想了解哪方面的信息？"


async def get_ai_response(
    *,
    llm_service: Any,
    knowledge_service: Optional[KnowledgeService],
    use_mock_fallback: bool,
    use_rag: bool,
    session_id: str,
    message: str,
    db_session: Any,
    allow_answer_cache: bool,
    response_cache: OrderedDict,
    chat_limits: ChatLimits | None = None,
) -> dict:
    """调用 LLM 获取回答（支持 RAG）；与 JSON/SSE 单轮链路一致。"""
    if use_mock_fallback or not llm_service:
        return {
            "answer": generate_mock_answer(message),
            "sources": [],
            "usage": {},
            "latency_ms": 0,
        }

    t0 = time.time()

    sp_trimmed, ctx_trimmed, sources, history_messages = await build_rag_payload(
        knowledge_service=knowledge_service,
        use_rag=use_rag,
        message=message,
        session_id=session_id,
        db_session=db_session,
        history_limit=chat_limits.history_limit if chat_limits else None,
        max_tokens=chat_limits.max_tokens if chat_limits else None,
    )
    t_after_rag = time.time()

    cache_key = build_cache_key(message)
    _dbg = get_settings().debug
    if allow_answer_cache and len(history_messages) <= 1:
        cached_result = get_cached_response(response_cache, cache_key)
        if cached_result:
            if _dbg:
                logger.debug("首轮缓存命中 cache_key=%s", cache_key)
            return cached_result

    if _dbg and use_rag and knowledge_service:
        first_source = sources[0]["title"] if sources else None
        logger.debug(
            "RAG 命中摘要 session_id=%s sources_count=%s first_source=%s empty_sources=%s",
            session_id,
            len(sources),
            first_source,
            len(sources) == 0,
        )

    _s = get_settings()
    result = await llm_service.chat_completion(
        messages=ctx_trimmed,
        model=_s.llm_model,
        temperature=_s.llm_temperature,
        top_p=_s.llm_top_p,
        max_tokens=chat_limits.max_tokens if chat_limits else _s.llm_max_tokens,
        system_prompt=sp_trimmed,
        seed=_s.llm_seed,
    )
    t_after_llm = time.time()

    result["answer"] = sanitize_answer_text(result.get("answer", ""))
    result["sources"] = sources

    if allow_answer_cache and len(history_messages) <= 1:
        set_cached_response(response_cache, cache_key, result)

    if _dbg:
        logger.debug(
            "AI 非流链路耗时 session_id=%s rag_build_ms=%s llm_ms=%s total_ms=%s",
            session_id,
            int((t_after_rag - t0) * 1000),
            int((t_after_llm - t_after_rag) * 1000),
            int((t_after_llm - t0) * 1000),
        )

    return result


__all__ = [
    "generate_mock_answer",
    "get_ai_response",
    "merge_token_usage",
]
