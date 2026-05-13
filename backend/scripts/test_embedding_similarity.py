"""
诊断脚本：测试查询与期望 chunk 的 embedding 余弦相似度。
"""

import asyncio
import math
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from services.infra.factory import get_default_factory
from tests.eval.golden_set import GOLDEN_QUERIES


def cosine_similarity(a: list, b: list) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


async def main():
    factory = get_default_factory()
    embed_provider = factory.create_embedding_provider()
    vector_store = factory.create_vector_store()

    # 从 DB 获取实际文档 ID
    from sqlalchemy import create_engine, text
    engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///./data/app.db"))
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT document_id, title FROM documents WHERE status = 'completed'")).fetchall()
        doc_ids = [(r.document_id, r.title) for r in rows]

    print(f"DB 中有 {len(doc_ids)} 个已完成文档:")
    for did, title in doc_ids:
        print(f"  {did} | {title}")
    print()

    # 获取所有 chunk（逐个文档查询）
    all_chunks = []
    for doc_id, title in doc_ids:
        chunks = await vector_store.list_chunks_by_document(doc_id)
        print(f"文档 {doc_id[:20]}... ({title[:30]}...) → {len(chunks)} chunks")
        all_chunks.extend(chunks)

    print(f"\n向量库中共有 {len(all_chunks)} 个 chunk\n")

    # 列出所有 section_title
    section_titles = set()
    for c in all_chunks:
        st = c.metadata.get("section_title", "")
        if st:
            section_titles.add((c.metadata.get("document_title", ""), st))
    print("所有 section_title:")
    for dt, st in sorted(section_titles):
        print(f"  [{dt[:35]}...] {st}")
    print()

    for gq in GOLDEN_QUERIES:
        q_emb = (await embed_provider.embed([gq.query]))[0]

        # 在向量库中找对应 section_title 的 chunk
        expected_chunks = []
        for c in all_chunks:
            dt = c.metadata.get("document_title", "")
            st = c.metadata.get("section_title", "")
            for exp_dt, exp_st in gq.expected_sections:
                if dt == exp_dt and st == exp_st:
                    expected_chunks.append(c)

        if not expected_chunks:
            print(f"⚠️  未找到期望 chunk: {gq.query} → {gq.expected_sections}")
            continue

        print(f"查询: 「{gq.query}」")
        for ec in expected_chunks:
            # 获取向量
            chunk_with_vec = await vector_store.get_by_chunk_id(ec.chunk_id)
            if chunk_with_vec and chunk_with_vec.vector:
                sim = cosine_similarity(q_emb, chunk_with_vec.vector)
                st = ec.metadata.get("section_title", "")
                content_preview = (ec.content or "")[:80].replace("\n", " ")
                print(f"  → sim={sim:.4f}  section={st[:40]}")
                print(f"     content={content_preview}...")
            else:
                st = ec.metadata.get("section_title", "")
                print(f"  → [{ec.metadata.get('document_title','')[:30]}...] section={st[:40]}  (no vector)")
        print()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
