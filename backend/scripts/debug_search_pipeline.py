"""
诊断脚本：跟踪单次查询在检索流水线的各阶段结果。
"""

import asyncio
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from services.core.rag.retrieval import RetrievalService
from services.core.rag.search_pipeline import search_vector, search_hybrid
from services.core.rag.threshold import apply_adaptive_threshold
from config.retrieval import get_retrieval_config


async def debug_query(query: str):
    svc = RetrievalService()
    rc = get_retrieval_config()
    print(f"查询: 「{query}」")
    print(f"配置: dense_threshold={rc['dense_score_threshold']}, hybrid_relative={rc['hybrid_relative_threshold']}, hybrid_floor={rc['hybrid_absolute_floor']}")
    print()

    # 1. 纯向量检索
    vec_results = await search_vector(svc, query=query, top_k=5)
    print("--- 1. 纯向量检索 ---")
    print(f"返回 {len(vec_results)} 条")
    # 按分数排序显示
    sorted_vec = sorted(vec_results, key=lambda x: x.score, reverse=True)
    for i, r in enumerate(sorted_vec[:15]):
        dt = r.metadata.get("document_title", "")[:35]
        st = r.metadata.get("section_title", "")[:40]
        print(f"  {i+1}. score={r.score:.4f} | {dt} | {st}")
    print()

    # 2. 混合检索
    hybrid_results = await search_hybrid(svc, query=query, top_k=5, search_context=None)
    print("--- 2. 混合检索 ---")
    print(f"返回 {len(hybrid_results)} 条")
    # 显示最高和最低
    sorted_hyb = sorted(hybrid_results, key=lambda x: x.score, reverse=True)
    print("Top 15:")
    for i, r in enumerate(sorted_hyb[:15]):
        dt = r.metadata.get("document_title", "")[:35]
        st = r.metadata.get("section_title", "")[:40]
        print(f"  {i+1}. rrf={r.score:.4f} vec={r.vector_score:.4f} bm25={r.bm25_score:.4f} | {dt} | {st}")
    print("Bottom 5:")
    for i, r in enumerate(sorted_hyb[-5:]):
        dt = r.metadata.get("document_title", "")[:35]
        st = r.metadata.get("section_title", "")[:40]
        print(f"  {len(sorted_hyb)-4+i}. rrf={r.score:.4f} vec={r.vector_score:.4f} bm25={r.bm25_score:.4f} | {dt} | {st}")
    print()

    # 3. 阈值过滤
    if hybrid_results:
        from services.core.rag.types import RetrievalResult
        rr_inputs = [
            RetrievalResult(
                chunk_id=r.chunk_id, document_id=r.document_id,
                content=r.content, score=r.score, rank=0,
                metadata=r.metadata, vector_score=r.vector_score, bm25_score=r.bm25_score,
            )
            for r in sorted_hyb
        ]
        filtered, threshold, mode, reason = apply_adaptive_threshold(
            rr_inputs,
            retrieval_mode="hybrid",
            dense_score_threshold=rc["dense_score_threshold"],
            dense_min_results=rc["dense_min_results"],
            dense_min_score_floor=rc["dense_min_score_floor"],
            dense_adaptive_threshold_enabled=rc["dense_adaptive_threshold"],
            hybrid_relative_threshold=rc["hybrid_relative_threshold"],
            hybrid_min_results=rc["hybrid_min_results"],
            hybrid_absolute_floor=rc["hybrid_absolute_floor"],
        )
        print("--- 3. 阈值过滤 ---")
        print(f"mode={mode}, threshold={threshold:.4f}, reason={reason}")
        print(f"过滤后 {len(filtered)} 条")
        for i, r in enumerate(filtered[:15]):
            dt = r.metadata.get("document_title", "")[:35]
            st = r.metadata.get("section_title", "")[:40]
            print(f"  {i+1}. score={r.score:.4f} | {dt} | {st}")
        print()


async def main():
    await debug_query("报名时间")
    print("=" * 60)
    await debug_query("录取规则")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
