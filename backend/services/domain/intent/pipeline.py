"""
结构化意图三级流水线：PatternCatalog → IntentExampleIndex → 可选意图 JSON 小模型。

单独模块便于单测与观测；与 ``resolve_intent`` 编排衔接。
"""

from __future__ import annotations

import asyncio
import json
import logging

from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.typed_settings import get_settings

from services.domain.intent.examples import (
    get_or_build_intent_example_index,
    reset_intent_example_index_for_tests,
)
from services.domain.intent.exact_match import (
    get_exact_match_index,
    reset_exact_match_index_for_tests,
)
from services.domain.intent.patterns import PatternCatalog
from services.domain.intent.types import (
    IntentPipelineResult,
    IntentRoutingTrace,
    RecognizedIntent,
)

_intent_logger = logging.getLogger("intent.trace")

_pattern_catalog_singleton: Optional[PatternCatalog] = None
_pattern_catalog_lock = asyncio.Lock()


def _log_intent(msg: str, **ctx: Any) -> None:
    extra: dict[str, Any] = {}
    if ctx:
        extra["chat_ctx"] = json.dumps(ctx, ensure_ascii=False, default=str)
    _intent_logger.info(msg, extra=extra)


def _hits_to_str(hits: List[Any]) -> str:
    payload: List[dict] = []
    for h in hits:
        payload.append(
            {
                "id": h.example_id,
                "q": h.query_text,
                "pri": h.primary,
                "s": round(float(h.score), 4),
            }
        )
    return json.dumps(payload, ensure_ascii=False)


@lru_cache(maxsize=1)
def _locate_settings_dir() -> Path:
    """从本模块往上递归查找首个含 ``settings/`` 子目录的祖先。

    lru_cache 让路径解析与告警日志在进程内只执行一次。极端找不到时
    打 WARN 并退回 ``parents[3]``，调用方按既有 ``examples_empty``
    路径继续降级；测试场景通过 ``reset_intent_routing_caches_for_tests``
    清缓存。
    """
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        if (ancestor / "settings").is_dir():
            return ancestor / "settings"
    fallback = here.parents[3] / "settings"
    _intent_logger.warning(
        "intent.settings_dir_missing scanned_from=%s fallback=%s "
        "(hint: set INTENT_PATTERN_YAML_PATH / INTENT_EXAMPLES_YAML_PATH)",
        here,
        fallback,
        extra={
            "chat_ctx": json.dumps(
                {"scanned_from": str(here), "fallback": str(fallback)},
                ensure_ascii=False,
            )
        },
    )
    return fallback


def _resolve_pattern_path() -> Path:
    raw = get_settings().intent_pattern_yaml_path.strip()
    if raw:
        return Path(raw)
    return _locate_settings_dir() / "intent_patterns.yaml"


def _resolve_examples_path() -> Path:
    raw = get_settings().intent_examples_yaml_path.strip()
    if raw:
        return Path(raw)
    return _locate_settings_dir() / "intent_examples.yaml"


async def _get_pattern_catalog() -> PatternCatalog:
    global _pattern_catalog_singleton
    if _pattern_catalog_singleton is None:
        async with _pattern_catalog_lock:
            if _pattern_catalog_singleton is None:
                _pattern_catalog_singleton = PatternCatalog.from_yaml_file(
                    _resolve_pattern_path()
                )
    return _pattern_catalog_singleton


def reset_intent_routing_caches_for_tests() -> None:
    """测试用：清空 pattern、范例向量、精确匹配单例与 settings 路径缓存。"""
    global _pattern_catalog_singleton
    _pattern_catalog_singleton = None
    _locate_settings_dir.cache_clear()
    reset_intent_example_index_for_tests()
    reset_exact_match_index_for_tests()


def _hits_to_hint_payload(hits: List[Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for h in hits:
        out.append(
            {
                "query_text": h.query_text,
                "primary": h.primary,
                "slots": dict(h.slots),
                "score": round(float(h.score), 6),
            }
        )
    return out


def _llm_or_rag_fallback(
    hits_payload: List[Dict[str, Any]],
    trace: IntentRoutingTrace,
) -> IntentPipelineResult:
    """无检索或检索不可用时的退化：意图 LLM（若启用）否则主 RAG。"""
    if get_settings().intent_llm_enabled:
        return IntentPipelineResult(
            outcome="need_llm",
            retrieval_hits=hits_payload,
            trace=IntentRoutingTrace(
                stage="need_llm_no_retrieval",
                detail=trace.detail or trace.stage,
            ),
        )
    return IntentPipelineResult(outcome="fallback_rag", trace=trace)


async def resolve_intent_pipeline(
    user_text: str,
) -> IntentPipelineResult:
    """
    在 route_sync 已返回未 handled 且准入通过后调用。

    返回 outcome:
    - structured_ready: 已得可信 RecognizedIntent，可直接 dispatch_table_intent
    - need_llm: 需调用 LlmJsonIntentBackend.understand（可带 intent_retrieval_hits）
    - fallback_rag: 交主 RAG
    """
    t = (user_text or "").strip()
    if not t:
        _log_intent("intent.level=pre check=empty_text", level="pre", check="empty_text")
        return IntentPipelineResult(
            outcome="fallback_rag",
            trace=IntentRoutingTrace(stage="empty_text", detail="no user text"),
        )

    # 0) 精确哈希（前端快捷按钮文案），命中则短路全部
    exact_idx = await get_exact_match_index()
    exact_hit = exact_idx.lookup(t)
    if exact_hit is not None:
        return IntentPipelineResult(
            outcome="structured_ready",
            structured=exact_hit,
            trace=IntentRoutingTrace(stage="l0_exact_hit"),
        )

    # 1) 固定句式（与前端约定），命中则不再检索
    cat = await _get_pattern_catalog()
    m = cat.match_first(t)
    if m:
        _cp, structured = m
        _log_intent(
            f"intent.level=l1 hit=pattern pattern={_cp.name} "
            f"primary={_cp.primary} slots={dict(structured.slots)}",
            level="l1",
            hit="pattern",
            pattern=_cp.name,
            primary=_cp.primary,
            slots=dict(structured.slots),
        )
        return IntentPipelineResult(
            outcome="structured_ready",
            structured=structured,
            trace=IntentRoutingTrace(
                stage="pattern_hit",
                pattern_name=_cp.name,
                top_score=1.0,
                margin=1.0,
            ),
        )
    _log_intent(
        f"intent.level=l1 skip=pattern checked={cat.rule_count} rules",
        level="l1",
        skip="pattern",
        checked=cat.rule_count,
    )

    # 2) 进程内范例向量
    ex_path = _resolve_examples_path()
    try:
        from services.infra.factory import get_default_factory
        emb = get_default_factory().create_embedding_provider()
    except Exception as e:
        if get_settings().debug:
            print(f"[intent_pipeline] embedding provider init failed: {e!r}")
        _log_intent(
            f"intent.level=l2 fail=embed_init error={e}",
            level="l2", fail="embed_init", error=str(e),
        )
        return _llm_or_rag_fallback(
            [],
            IntentRoutingTrace(stage="embed_init_fail", detail=str(e)),
        )

    try:
        index = await get_or_build_intent_example_index(ex_path, emb)
    except Exception as e:
        if get_settings().debug:
            print(f"[intent_pipeline] index build failed: {e!r}")
        _log_intent(
            f"intent.level=l2 fail=index_build error={e}",
            level="l2", fail="index_build", error=str(e),
        )
        return _llm_or_rag_fallback(
            [],
            IntentRoutingTrace(stage="index_fail", detail=str(e)),
        )

    if index.is_empty:
        _log_intent(
            f"intent.level=l2 skip=examples_empty path={ex_path}",
            level="l2", skip="examples_empty",
        )
        return _llm_or_rag_fallback(
            [],
            IntentRoutingTrace(stage="examples_empty", detail=str(ex_path)),
        )

    try:
        qv = await emb.embed_single(t)
    except Exception as e:
        if get_settings().debug:
            print(f"[intent_pipeline] query embed failed: {e!r}")
        _log_intent(
            f"intent.level=l2 fail=query_embed error={e}",
            level="l2", fail="query_embed", error=str(e),
        )
        return _llm_or_rag_fallback(
            [],
            IntentRoutingTrace(stage="query_embed_fail", detail=str(e)),
        )

    _cfg = get_settings()
    top_k = max(1, int(_cfg.intent_retrieval_top_k))
    hits, margin = index.search(qv, top_k)

    hits_payload = _hits_to_hint_payload(hits)

    _log_intent(
        f"intent.level=l2 enter=retrieval examples={len(index._rows)} top_k={top_k}",
        level="l2", enter="retrieval", examples=len(index._rows), top_k=top_k,
    )
    if hits:
        _log_intent(
            f"intent.level=l2 hits={_hits_to_str(hits)}",
            level="l2", hits=hits_payload,
        )

    if not hits:
        _log_intent(
            "intent.level=l2 decision=search_empty → fallback_rag",
            level="l2", decision="search_empty", outcome="fallback_rag",
        )
        return _llm_or_rag_fallback(
            [],
            IntentRoutingTrace(stage="search_empty", top_score=0.0, margin=0.0),
        )

    s1 = hits[0].score
    high_th = float(_cfg.intent_retrieval_high_threshold)
    low_th = float(_cfg.intent_retrieval_low_threshold)
    min_m = float(_cfg.intent_retrieval_min_margin)

    _log_intent(
        f"intent.level=l2 score={s1:.4f} margin={margin:.4f} "
        f"high={high_th} low={low_th} min_margin={min_m}",
        level="l2",
        score=round(s1, 4),
        margin=round(margin, 4),
        threshold_high=high_th,
        threshold_low=low_th,
        min_margin=min_m,
    )

    # 高置信 + 间隔足够：范例直接结构化查表。
    if s1 >= high_th and margin >= min_m:
        h0 = hits[0]
        _log_intent(
            f"intent.level=l2 decision=high_direct "
            f"primary={h0.primary} slots={dict(h0.slots)} → structured_ready",
            level="l2",
            decision="high_direct",
            primary=h0.primary,
            slots=dict(h0.slots),
            outcome="structured_ready",
        )
        return IntentPipelineResult(
            outcome="structured_ready",
            structured=RecognizedIntent(
                primary=h0.primary,
                slots=dict(h0.slots),
                confidence=float(s1),
            ),
            retrieval_hits=hits_payload,
            trace=IntentRoutingTrace(
                stage="retrieval_high_direct",
                top_score=s1,
                margin=margin,
            ),
        )

    # 分数过低：主 RAG（不再意图 LLM），避免噪声句浪费调用。
    if s1 < low_th:
        _log_intent(
            f"intent.level=l2 decision=low score={s1:.4f} < low={low_th} → fallback_rag",
            level="l2", decision="low", score=round(s1, 4),
            threshold=low_th, outcome="fallback_rag",
        )
        return IntentPipelineResult(
            outcome="fallback_rag",
            retrieval_hits=hits_payload,
            trace=IntentRoutingTrace(
                stage="retrieval_low",
                top_score=s1,
                margin=margin,
                detail="below LOW_THRESHOLD",
            ),
            rewrite_suggested=True,
        )

    after_llm = _cfg.intent_llm_after_retrieval
    if not after_llm:
        _log_intent(
            f"intent.level=l2 decision=mid_disabled_llm "
            f"score={s1:.4f} → fallback_rag",
            level="l2", decision="mid_disabled_llm",
            score=round(s1, 4), outcome="fallback_rag",
        )
        return IntentPipelineResult(
            outcome="fallback_rag",
            retrieval_hits=hits_payload,
            trace=IntentRoutingTrace(
                stage="retrieval_mid_disabled_llm",
                top_score=s1,
                margin=margin,
            ),
        )

    if not _cfg.intent_llm_enabled:
        _log_intent(
            f"intent.level=l2 decision=mid_no_llm_config "
            f"score={s1:.4f} → fallback_rag",
            level="l2", decision="mid_no_llm_config",
            score=round(s1, 4), outcome="fallback_rag",
        )
        return IntentPipelineResult(
            outcome="fallback_rag",
            retrieval_hits=hits_payload,
            trace=IntentRoutingTrace(
                stage="retrieval_mid_no_llm_config",
                top_score=s1,
                margin=margin,
            ),
        )

    _log_intent(
        f"intent.level=l2 decision=need_llm score={s1:.4f} margin={margin:.4f} → need_llm",
        level="l2", decision="need_llm",
        score=round(s1, 4), margin=round(margin, 4), outcome="need_llm",
    )
    return IntentPipelineResult(
        outcome="need_llm",
        retrieval_hits=hits_payload,
        trace=IntentRoutingTrace(
            stage="need_llm_after_retrieval",
            top_score=s1,
            margin=margin,
        ),
    )
