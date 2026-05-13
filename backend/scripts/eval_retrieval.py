"""
RAG 检索基线评测脚本

用法:
  python scripts/eval_retrieval.py
"""

import asyncio
import os
import sys
from typing import List, Dict, Any

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config.typed_settings import get_settings
from services.knowledge.service import KnowledgeService
from tests.eval.golden_set import GOLDEN_QUERIES


QUERIES = [
    "报名时间",
    "报名对象",
    "谁可以报名",
    "报名条件",
]


async def _eval_golden_set(service: KnowledgeService) -> Dict[str, Any]:
    """评估 golden set 召回指标。"""
    hits = 0
    total_sections = 0
    found_sections_total = 0
    attachment_queries = 0
    attachment_hits = 0
    per_query: List[Dict[str, Any]] = []

    for gq in GOLDEN_QUERIES:
        results, ctx = await service.search_for_rag(query=gq.query, top_k=5)
        found_sections = set()
        for r in results:
            dt = r.metadata.get("document_title", "")
            st = r.metadata.get("section_title", "")
            found_sections.add((dt, st))

        expected = set(gq.expected_sections)
        matched = expected & found_sections
        has_hit = bool(matched)
        if has_hit:
            hits += 1

        total_sections += len(expected)
        found_sections_total += len(matched)

        is_attachment_query = any("附件" in dt for dt, _ in expected)
        if is_attachment_query:
            attachment_queries += 1
            if any("附件" in dt for dt, _ in matched):
                attachment_hits += 1

        per_query.append({
            "query": gq.query,
            "category": gq.category,
            "matched": len(matched),
            "expected": len(expected),
            "hit": has_hit,
            "found_titles": [dt for dt, _ in found_sections],
        })

    return {
        "recall_at_5": hits / len(GOLDEN_QUERIES) if GOLDEN_QUERIES else 0,
        "section_hit_rate": found_sections_total / total_sections if total_sections else 0,
        "attachment_recalled": attachment_hits / attachment_queries if attachment_queries else 0,
        "per_query": per_query,
    }


def _extract_titles(results: List[Any], limit: int = 3) -> List[str]:
    titles = []
    for item in results[:limit]:
        title = item.metadata.get("document_title", "未知文档")
        titles.append(title)
    return titles


async def run_eval() -> int:
    service = KnowledgeService()

    print("=" * 72)
    print("RAG 检索基线评测")
    print("=" * 72)
    print(f"DEBUG={get_settings().debug}")
    print()

    # Golden set 评估
    golden = await _eval_golden_set(service)

    print(f"Golden set recall@5   = {golden['recall_at_5']:.2f}")
    print(f"Section hit rate      = {golden['section_hit_rate']:.2f}")
    print(f"Attachment recalled   = {golden['attachment_recalled']:.2f}")
    print()

    # Markdown 报告
    lines = ["# RAG 检索评测报告\n", f"- recall@5: {golden['recall_at_5']:.2f}", f"- section_hit_rate: {golden['section_hit_rate']:.2f}", f"- attachment_recalled: {golden['attachment_recalled']:.2f}", "\n| # | 查询 | 类型 | 命中 | 期望 | 实际召回 |", "|---|------|------|------|------|----------|"]
    for i, row in enumerate(golden["per_query"], start=1):
        lines.append(f"| {i} | {row['query'][:20]}... | {row['category']} | {'✓' if row['hit'] else '✗'} | {row['expected']} | {row['matched']} |")
    report = "\n".join(lines)
    print(report)
    print()
    print("=" * 72)

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_eval()))
