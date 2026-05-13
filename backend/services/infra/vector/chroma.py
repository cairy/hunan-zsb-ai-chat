"""
Chroma 向量存储实现
基于 ChromaDB 的本地向量存储，支持持久化
新增：BM25关键词检索支持（混合检索）
"""

import asyncio
import logging
import os
from pathlib import Path
from typing import List, Optional, Dict, Any

from services.infra.vector.bm25 import BM25Index
from services.infra.vector.base import (
    SearchResult,
    VectorStore,
    VectorStoreError,
    normalize_bm25_score,
    normalize_cosine_distance,
    run_blocking,
)
from services.infra.vector.types import KnowledgeChunk

logger = logging.getLogger(__name__)


class ChromaStore(VectorStore):
    """
    ChromaDB 向量存储实现
    使用 ChromaDB 作为后端，支持本地持久化
    新增：BM25关键词检索支持（混合检索）
    """

    def __init__(
        self,
        persist_dir: str = "./data/chroma",
        collection_name: str = "policy_kb",
        dimension: int = 768,
        enable_bm25: bool = True
    ):
        """
        初始化 Chroma 存储

        Args:
            persist_dir: 持久化目录
            collection_name: 集合名称
            dimension: 向量维度
            enable_bm25: 是否启用BM25索引（混合检索）
        """
        super().__init__(dimension)
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.enable_bm25 = enable_bm25

        # 初始化BM25索引
        self._bm25_index = BM25Index() if enable_bm25 else None
        self._client = None
        self._collection = None

        try:
            self._ensure_chromadb()
        except ImportError:
            raise ImportError("请先安装 chromadb: pip install chromadb>=0.4.0")

        # 如果启用BM25，从现有数据构建索引
        if enable_bm25:
            asyncio.create_task(self._rebuild_bm25_index())

    def supports_bm25(self) -> bool:
        return self._bm25_index is not None

    def _ensure_chromadb(self) -> None:
        """创建持久化目录、Chroma 客户端与 collection（与 __init__ / ensure_ready 共用，幂等）。"""
        p = Path(self.persist_dir)
        p.mkdir(parents=True, exist_ok=True)
        if not os.access(p, os.W_OK):
            raise OSError(f"Chroma 持久化目录不可写: {p}")

        import chromadb
        from chromadb.config import Settings

        persist = str(p.resolve())
        self._client = chromadb.Client(
            Settings(persist_directory=persist, is_persistent=True)
        )
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    async def ensure_ready(self) -> None:
        await run_blocking(self._ensure_chromadb)
        if self.enable_bm25 and self._bm25_index is not None:
            await self._rebuild_bm25_index()

    async def _rebuild_bm25_index(self):
        """从Chroma集合重建BM25索引（best-effort：失败仅记录，不阻断启动）。"""
        if not self._bm25_index:
            return

        try:
            result = await run_blocking(
                lambda: self._collection.get(include=["documents", "metadatas"])
            )

            if result and result['ids']:
                for i, chunk_id in enumerate(result['ids']):
                    content = result['documents'][i] if result['documents'] else ""
                    self._bm25_index.add_document(chunk_id, content, chunk_id)

                logger.info("bm25 index rebuilt: %d docs", len(result['ids']))

        except Exception:
            logger.warning("chroma._rebuild_bm25_index 失败（保留旧索引）", exc_info=True)

    async def upsert(self, chunks: List[KnowledgeChunk]) -> bool:
        """
        批量插入或更新向量
        同时更新BM25索引（如果启用）

        Args:
            chunks: 知识块列表

        Returns:
            是否操作成功
        """
        if not chunks:
            return True

        try:
            ids = [chunk.chunk_id for chunk in chunks]
            embeddings = [chunk.vector for chunk in chunks]
            documents = [chunk.content for chunk in chunks]
            metadatas = [
                {
                    'document_id': chunk.document_id,
                    'chunk_index': chunk.chunk_index,
                    'start_position': chunk.start_position,
                    'end_position': chunk.end_position,
                    **chunk.metadata
                }
                for chunk in chunks
            ]

            await run_blocking(
                lambda: self._collection.upsert(
                    ids=ids,
                    embeddings=embeddings,
                    documents=documents,
                    metadatas=metadatas
                )
            )

            if self._bm25_index:
                for chunk in chunks:
                    self._bm25_index.add_document(chunk.chunk_id, chunk.content, chunk.chunk_id)

            return True

        except Exception as e:
            logger.exception("chroma.upsert 失败")
            raise VectorStoreError(f"chroma.upsert: {e}") from e

    async def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[SearchResult]:
        """
        向量相似度检索

        Args:
            query_vector: 查询向量
            top_k: 返回结果数量
            filters: 过滤条件

        Returns:
            搜索结果列表，按相似度降序
        """
        try:
            where_clause = self._convert_filters(filters) if filters else None

            results = await run_blocking(
                lambda: self._collection.query(
                    query_embeddings=[query_vector],
                    n_results=top_k,
                    where=where_clause,
                    include=["documents", "metadatas", "distances"]
                )
            )

            search_results = []
            if results and results['ids']:
                for i, chunk_id in enumerate(results['ids'][0]):
                    distance = results['distances'][0][i] if results['distances'] else 0
                    score = normalize_cosine_distance(distance)

                    metadata_raw = results['metadatas'][0][i] if results['metadatas'] else {}
                    metadata = dict(metadata_raw) if isinstance(metadata_raw, dict) else {}
                    metadata["_score_mode"] = "vector"
                    metadata["_raw_distance"] = float(distance)
                    metadata["_raw_score"] = float(score)
                    metadata["_norm_score"] = float(score)
                    content = results['documents'][0][i] if results['documents'] else ""

                    search_results.append(SearchResult(
                        chunk_id=chunk_id,
                        document_id=metadata.get('document_id', ''),
                        content=content,
                        score=score,
                        metadata=metadata
                    ))

            return search_results

        except Exception as e:
            logger.exception("chroma.search 失败")
            raise VectorStoreError(f"chroma.search: {e}") from e

    async def list_chunks_by_document(self, document_id: str) -> List[SearchResult]:
        """按 document_id 列出该文档全部 chunk，按 chunk_index 排序。"""
        try:
            results = await run_blocking(
                lambda: self._collection.get(
                    where={"document_id": document_id},
                    include=["documents", "metadatas"],
                ),
            )
            if not results:
                return []
            ids = results.get("ids")
            if ids is None:
                return []
            try:
                n = len(ids)
            except TypeError:
                return []
            if n == 0:
                return []

            docs = results.get("documents") or []
            metas = results.get("metadatas") or []

            rows = []
            for i in range(n):
                cid = ids[i]
                raw_doc = docs[i] if i < len(docs) else ""
                if raw_doc is None:
                    raw_doc = ""
                elif hasattr(raw_doc, "tolist"):
                    raw_doc = str(raw_doc)
                else:
                    raw_doc = str(raw_doc)

                raw_meta = metas[i] if i < len(metas) else {}
                meta = dict(raw_meta) if isinstance(raw_meta, dict) else {}
                idx_raw = meta.get("chunk_index", 0)
                try:
                    cidx = int(idx_raw)
                except (TypeError, ValueError):
                    cidx = 0
                rows.append((cidx, str(cid), raw_doc, meta))

            rows.sort(key=lambda x: (x[0], x[1]))
            return [
                SearchResult(
                    chunk_id=r[1],
                    document_id=document_id,
                    content=r[2],
                    score=1.0,
                    metadata=r[3],
                )
                for r in rows
            ]
        except Exception as e:
            logger.exception("chroma.list_chunks_by_document 失败")
            raise VectorStoreError(f"chroma.list_chunks_by_document: {e}") from e

    async def delete_by_document(self, document_id: str) -> bool:
        """
        按文档ID删除所有相关向量
        同时更新BM25索引

        Args:
            document_id: 文档ID

        Returns:
            是否删除成功
        """
        try:
            result = await run_blocking(
                lambda: self._collection.get(
                    where={"document_id": document_id},
                    include=[]
                )
            )

            chunk_ids = result['ids'] if result and result['ids'] else []

            await run_blocking(
                lambda: self._collection.delete(
                    where={"document_id": document_id}
                )
            )

            if self._bm25_index:
                for chunk_id in chunk_ids:
                    self._bm25_index.remove_document(chunk_id)

            return True
        except Exception as e:
            logger.exception("chroma.delete_by_document 失败")
            raise VectorStoreError(f"chroma.delete_by_document: {e}") from e

    async def delete_by_chunk_ids(self, chunk_ids: List[str]) -> bool:
        """
        按知识块ID删除
        同时更新BM25索引

        Args:
            chunk_ids: 知识块ID列表

        Returns:
            是否删除成功
        """
        try:
            await run_blocking(lambda: self._collection.delete(ids=chunk_ids))

            if self._bm25_index:
                for chunk_id in chunk_ids:
                    self._bm25_index.remove_document(chunk_id)

            return True
        except Exception as e:
            logger.exception("chroma.delete_by_chunk_ids 失败")
            raise VectorStoreError(f"chroma.delete_by_chunk_ids: {e}") from e

    @staticmethod
    def _chroma_first_or_empty(seq, default=None):
        """Chroma 可能返回 list 或 ndarray，禁止对 ndarray 做 `if seq` 布尔判断。"""
        if seq is None:
            return default
        try:
            n = len(seq)
        except TypeError:
            return default
        if n == 0:
            return default
        return seq[0]

    async def get_by_chunk_id(self, chunk_id: str) -> Optional[KnowledgeChunk]:
        """
        按ID获取知识块

        Args:
            chunk_id: 知识块ID

        Returns:
            知识块，不存在则返回None
        """
        try:
            results = await run_blocking(
                lambda: self._collection.get(
                    ids=[chunk_id],
                    include=["documents", "metadatas", "embeddings"]
                )
            )

            ids = results.get("ids") if results else None
            if ids is None:
                return None
            try:
                if len(ids) == 0:
                    return None
            except TypeError:
                return None

            raw_meta = self._chroma_first_or_empty(results.get("metadatas"), {})
            metadata = dict(raw_meta) if isinstance(raw_meta, dict) else {}
            doc_text = self._chroma_first_or_empty(results.get("documents"), "")
            if doc_text is None:
                doc_text = ""
            emb = self._chroma_first_or_empty(results.get("embeddings"), [])
            if emb is None:
                emb = []
            if hasattr(emb, "tolist"):
                emb = emb.tolist()

            def _scalar(x, default=0):
                if x is None:
                    return default
                if hasattr(x, "item"):
                    try:
                        return x.item()
                    except Exception:
                        pass
                return x

            return KnowledgeChunk(
                chunk_id=chunk_id,
                document_id=str(metadata.get("document_id", "") or ""),
                content=str(doc_text) if doc_text is not None else "",
                vector=list(emb) if emb is not None else [],
                chunk_index=int(_scalar(metadata.get("chunk_index"), 0)),
                start_position=int(_scalar(metadata.get("start_position"), 0)),
                end_position=int(_scalar(metadata.get("end_position"), 0)),
                metadata={
                    k: v
                    for k, v in metadata.items()
                    if k not in ["document_id", "chunk_index", "start_position", "end_position"]
                },
            )

        except Exception as e:
            logger.exception("chroma.get_by_chunk_id 失败")
            raise VectorStoreError(f"chroma.get_by_chunk_id: {e}") from e

    async def get_vectors_by_chunk_ids(self, chunk_ids: List[str]) -> Dict[str, List[float]]:
        if not chunk_ids:
            return {}
        out: Dict[str, List[float]] = {}
        batch_size = 100
        partial = False
        last_err: Optional[BaseException] = None
        for i in range(0, len(chunk_ids), batch_size):
            batch_ids = chunk_ids[i : i + batch_size]
            try:
                results = await run_blocking(
                    lambda: self._collection.get(
                        ids=batch_ids,
                        include=["embeddings"],
                    ),
                )
                ids = results.get("ids") if results else None
                embs = results.get("embeddings") if results else None
                if not ids or embs is None:
                    continue
                for cid, emb in zip(ids, embs):
                    vec = emb.tolist() if hasattr(emb, "tolist") else emb
                    out[str(cid)] = list(vec) if vec is not None else []
            except Exception as e:
                partial = True
                last_err = e
                logger.warning(
                    "chroma.get_vectors_by_chunk_ids 批次失败",
                    extra={"partial": True, "batch_start": i, "batch_size": len(batch_ids)},
                    exc_info=True,
                )
        if partial and not out:
            raise VectorStoreError(
                f"chroma.get_vectors_by_chunk_ids: 全部批次失败: {last_err}"
            ) from last_err
        return out

    async def count(self, filters: Optional[Dict[str, Any]] = None) -> int:
        """
        统计向量数量

        Args:
            filters: 过滤条件

        Returns:
            数量
        """
        try:
            if filters:
                where_clause = self._convert_filters(filters)
                result = await run_blocking(
                    lambda: self._collection.count(where=where_clause)
                )
            else:
                result = await run_blocking(self._collection.count)

            return result

        except Exception as e:
            logger.exception("chroma.count 失败")
            raise VectorStoreError(f"chroma.count: {e}") from e

    async def health_check(self) -> bool:
        """
        健康检查

        Returns:
            是否健康
        """
        try:
            await run_blocking(lambda: self._collection.count())
            return True
        except Exception as e:
            logger.exception("chroma.health_check 失败")
            raise VectorStoreError(f"chroma.health_check: {e}") from e

    async def close(self):
        """关闭连接，释放资源"""
        # Chroma 的持久化客户端无需显式关闭
        pass

    async def reset_collection(self) -> None:
        """删除业务集合并按当前配置重建空 collection（含 BM25 倒排重建）。"""

        def _run() -> None:
            self._ensure_chromadb()
            try:
                self._client.delete_collection(self.collection_name)
            except Exception:
                logger.info(
                    "chroma.reset_collection: delete_collection 跳过（多半为不存在）",
                    exc_info=True,
                )
            self._collection = None
            if self._bm25_index is not None:
                self._bm25_index = BM25Index()
            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )

        await run_blocking(_run)
        if self._bm25_index is not None:
            await self._rebuild_bm25_index()

    async def search_bm25(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[SearchResult]:
        """
        BM25关键词检索
        用于混合检索中的关键词匹配

        Args:
            query: 查询文本
            top_k: 返回结果数量
            filters: 过滤条件（可选，部分简单过滤支持）

        Returns:
            BM25搜索结果列表
        """
        if not self._bm25_index:
            logger.warning("chroma.search_bm25: BM25 索引未启用，返回空")
            return []

        try:
            bm25_results = self._bm25_index.search(query, top_k=top_k * 2)

            if not bm25_results:
                return []

            search_results = []
            for chunk_id, score in bm25_results:
                chunk = await self.get_by_chunk_id(chunk_id)
                if not chunk:
                    continue

                if filters:
                    metadata = chunk.metadata or {}
                    skip = False
                    for key, value in filters.items():
                        if key in metadata and metadata[key] != value:
                            skip = True
                            break
                    if skip:
                        continue

                normalized_score = normalize_bm25_score(score)
                metadata = dict(chunk.metadata or {})
                metadata["_score_mode"] = "bm25"
                metadata["_raw_score"] = float(score)
                metadata["_norm_score"] = float(normalized_score)

                search_results.append(SearchResult(
                    chunk_id=chunk_id,
                    document_id=chunk.document_id,
                    content=chunk.content,
                    score=normalized_score,
                    metadata=metadata
                ))

                if len(search_results) >= top_k:
                    break

            return search_results

        except VectorStoreError:
            raise
        except Exception as e:
            logger.exception("chroma.search_bm25 失败")
            raise VectorStoreError(f"chroma.search_bm25: {e}") from e

    def _convert_filters(self, filters: Dict[str, Any]) -> Dict[str, Any]:
        """
        将通用 filters 转换为 Chroma 的 where 格式
        支持复杂条件：$and, $or, $gt, $gte, $lt, $lte, $eq, $ne, $in, $nin

        Args:
            filters: 通用过滤条件

        Returns:
            Chroma 格式的 where 子句
        """
        if not filters:
            return None

        filters = self._normalize_filters(filters)

        # 处理逻辑操作符
        if "$and" in filters:
            return {"$and": [self._convert_filters(f) for f in filters["$and"]]}
        if "$or" in filters:
            return {"$or": [self._convert_filters(f) for f in filters["$or"]]}

        # 处理比较操作符
        chroma_where = {}
        for key, value in filters.items():
            if isinstance(value, dict):
                # 已经是操作符格式，直接传递
                chroma_where[key] = value
            elif isinstance(value, list):
                # 列表使用$in操作符
                chroma_where[key] = {"$in": value}
            else:
                # 简单等值匹配，直接使用值（不使用$eq包装）
                chroma_where[key] = value

        return chroma_where if chroma_where else None

    def _normalize_filters(self, filters: Dict[str, Any]) -> Dict[str, Any]:
        """
        将高级过滤条件规范化为标准 Chroma 格式（仅 document_id、source_type 等仍支持）。
        """
        if not filters:
            return filters

        # 高级检索里历史过滤维度；Chroma 元数据未建模，规范化时丢弃以免误传。
        _ignored_chroma_filter_keys = frozenset(
            {"year", "year_min", "year_max", "region", "regions", "category", "categories"}
        )
        normalized: Dict[str, Any] = {}
        and_conditions: List[Dict[str, Any]] = []

        for key, value in filters.items():
            if value is None or key in _ignored_chroma_filter_keys:
                continue

            if key == "source_type":
                and_conditions.append({"source_type": value})
            elif key == "document_id":
                and_conditions.append({"document_id": value})
            else:
                normalized[key] = value

        if and_conditions:
            if len(and_conditions) == 1:
                normalized.update(and_conditions[0])
            else:
                normalized["$and"] = and_conditions

        return normalized

    @staticmethod
    def build_filter(
        source_type: Optional[str] = None,
        document_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        便捷方法：构建过滤条件（source_type、document_id）。
        """
        filters: Dict[str, Any] = {}

        if source_type is not None:
            filters["source_type"] = source_type

        if document_id is not None:
            filters["document_id"] = document_id

        return filters
