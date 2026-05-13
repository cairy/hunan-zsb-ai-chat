"""intent_pipeline 分支（隔离默认 YAML）。"""

import tempfile
from pathlib import Path

import pytest
import yaml

from config.typed_settings import reset_settings_cache
from services.domain.intent.pipeline import (
    reset_intent_routing_caches_for_tests,
    resolve_intent_pipeline,
)


@pytest.fixture(autouse=True)
def _reset_cat():
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()
    yield
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()


@pytest.mark.asyncio
async def test_pattern_short_circuits_retrieval(monkeypatch: pytest.MonkeyPatch):
    raw = {
        "patterns": [
            {
                "name": "uniq_zydk_test",
                "pattern": "^PIPE_TEST_UNIQUE_PHRASE$",
                "primary": "zydk",
                "slots": {"zkzy_hint": "hint"},
            }
        ]
    }
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "pat.yaml"
        p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
        monkeypatch.setenv("INTENT_PATTERN_YAML_PATH", str(p))
        reset_settings_cache()
        reset_intent_routing_caches_for_tests()
        out = await resolve_intent_pipeline("PIPE_TEST_UNIQUE_PHRASE")
        assert out.outcome == "structured_ready"
        assert out.structured and out.structured.primary == "zydk"


@pytest.mark.asyncio
async def test_empty_paths_fallback_without_llm(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INTENT_PATTERN_YAML_PATH", "/__n__/p.yaml")
    monkeypatch.setenv("INTENT_EXAMPLES_YAML_PATH", "/__n__/e.yaml")
    monkeypatch.setenv("INTENT_LLM_ENABLED", "false")
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()
    out = await resolve_intent_pipeline("任意一句话没有范例")
    assert out.outcome == "fallback_rag"


@pytest.mark.asyncio
async def test_empty_paths_need_llm_when_llm_enabled(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INTENT_PATTERN_YAML_PATH", "/__n__/p.yaml")
    monkeypatch.setenv("INTENT_EXAMPLES_YAML_PATH", "/__n__/e.yaml")
    monkeypatch.setenv("INTENT_LLM_ENABLED", "true")
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()
    out = await resolve_intent_pipeline("任意一句话没有范例")
    assert out.outcome == "need_llm"


@pytest.mark.asyncio
async def test_l0_exact_short_circuits_pattern(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    from config import app as app_cfg
    from services.domain.intent import exact_match as l0_mod

    monkeypatch.setattr(
        app_cfg,
        "QUICK_ACTIONS",
        [{"id": "x", "query": "查考试科目", "primary": "exam_subjects", "slots": {}}],
    )
    l0_mod.reset_exact_match_index_for_tests()

    # 同时让 L1 也能命中 "考试科目"
    pat = {
        "patterns": [
            {"name": "fallback_exam", "pattern": "考试科目", "primary": "exam_subjects", "slots": {}}
        ]
    }
    p = tmp_path / "patterns.yaml"
    p.write_text(yaml.safe_dump(pat, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("INTENT_PATTERN_YAML_PATH", str(p))
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()

    out = await resolve_intent_pipeline("查考试科目")
    assert out.outcome == "structured_ready"
    assert out.trace and out.trace.stage == "l0_exact_hit"
    assert out.structured and out.structured.primary == "exam_subjects"
