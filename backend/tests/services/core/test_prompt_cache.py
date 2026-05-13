"""提示词构造函数缓存测试。

确认两类静态片段的 ``lru_cache`` 已就位：
- ``build_base_system_prompt`` 整体可缓存（无参纯函数）。
- ``build_rag_system_prompt`` / ``build_rag_no_reference_prompt`` 的静态部分按
  (exam, elig, time) 8 组合命中。
"""

from __future__ import annotations

from config import prompts as prompts_module
from config.prompts import (
    build_base_system_prompt,
    build_rag_system_prompt,
    build_rag_no_reference_prompt,
)


def test_build_base_system_prompt_cached_identity():
    a = build_base_system_prompt()
    b = build_base_system_prompt()
    assert a is b


def test_rag_static_section_cached_across_dynamic_context():
    """同一组 intent flag 下，不同 (context, question) 共享静态片段缓存。"""
    static_fn = prompts_module._rag_static_section
    static_fn.cache_clear()

    build_rag_system_prompt(context="ctx-A", question="q-A", exam_subjects_intent=True)
    build_rag_system_prompt(context="ctx-B", question="q-B", exam_subjects_intent=True)

    info = static_fn.cache_info()
    assert info.hits == 1, f"第二次相同 intent 应命中缓存: {info}"
    assert info.misses == 1


def test_rag_no_reference_constraints_cached_across_questions():
    static_fn = prompts_module._rag_no_reference_constraints
    static_fn.cache_clear()

    build_rag_no_reference_prompt(question="q-A", time_intent=True)
    build_rag_no_reference_prompt(question="q-B", time_intent=True)

    info = static_fn.cache_info()
    assert info.hits == 1, f"第二次相同 intent 应命中缓存: {info}"
    assert info.misses == 1
