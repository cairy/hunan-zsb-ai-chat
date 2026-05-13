"""
向量存储实现

base:  抽象接口（VectorStore / SearchResult）
chroma: ChromaDB 本地实现
milvus: Milvus / Zilliz Cloud 实现
bm25:   进程内 BM25 倒排索引（供 Chroma 混合检索共用）
"""

from services.infra.vector.base import SearchResult, VectorStore
from services.infra.vector.chroma import ChromaStore
from services.infra.vector.milvus import MilvusVectorStore
from services.infra.vector.bm25 import BM25Index

__all__ = [
    "SearchResult",
    "VectorStore",
    "ChromaStore",
    "MilvusVectorStore",
    "BM25Index",
]
