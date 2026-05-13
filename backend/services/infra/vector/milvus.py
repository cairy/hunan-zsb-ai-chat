"""
Milvus / Zilliz Cloud 向量存储（pymilvus，VECTOR_PROVIDER=cloud）。

**BM25 全文检索**：新创建的集合会启用 `FunctionType.BM25`（Zilliz/Milvus 2.4+ 全文能力）：
`content` 段开启分词，稀疏向量字段由服务端在写入时生成，检索与 Chroma 侧「进程内 BM25」
语义类似（混合检索中均为关键词相关性），但实现为服务端倒排/BM25，不占用应用内存。

**旧集合**：在引入本 schema 前已建且仅有稠密向量的 collection 不含 `bm25_sparse` 字段，此时
`supports_bm25()` 为 False、混合检索仅稠密，需**换集合名或迁移重建**以启用 Function BM25。
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

from services.infra.vector.base import (
    SearchResult,
    VectorStore,
    VectorStoreError,
    normalize_bm25_score,
)
from services.infra.vector.types import KnowledgeChunk

_CONN_ALIAS = "vector_store_milvus"
# 用于在连接目标 database 前尝试创建非 default 库，避免与主连接 alias 冲突
_DB_BOOTSTRAP_ALIAS = f"{_CONN_ALIAS}_db_bootstrap"
# 与 Milvus `FunctionType.BM25` 的稀疏输出字段名一致
BM25_SPARSE_FIELD = "bm25_sparse"
BM25_FUNCTION_NAME = "policy_content_bm25"
logger = logging.getLogger(__name__)


def _milvus_escape(s: str) -> str:
    return str(s).replace("\\", "\\\\").replace('"', '\\"')


class MilvusVectorStore(VectorStore):
    """基于 pymilvus 的远程向量库（Zilliz Cloud 或 Milvus 2.4+）。"""

    def __init__(
        self,
        uri: str,
        token: str,
        database_name: str,
        collection_name: str,
        dimension: int = 768,
    ):
        super().__init__(dimension)
        if not uri or not token:
            raise ValueError("云端 Milvus 需要配置 VECTOR_MILVUS_URI 与 VECTOR_MILVUS_TOKEN")
        self._uri = uri.strip()
        self._token = token.strip()
        self._database_name = database_name or "default"
        self._collection_name = collection_name
        self._collection: Any = None
        self._connected = False
        # 仅当 collection schema 含 BM25 稀疏列（新集合或已迁移）时为 True
        self._has_function_bm25: bool = False

    def supports_bm25(self) -> bool:
        return self._has_function_bm25

    def _ensure_connection_sync(self) -> None:
        from pymilvus import connections

        if self._connected and connections.has_connection(_CONN_ALIAS):
            return
        try:
            connections.connect(
                alias=_CONN_ALIAS,
                uri=self._uri,
                token=self._token,
                db_name=self._database_name,
            )
        except TypeError:
            connections.connect(
                alias=_CONN_ALIAS,
                uri=self._uri,
                token=self._token,
            )
        self._connected = True

    @staticmethod
    def _detect_function_bm25(col: Any) -> bool:
        from pymilvus import DataType

        try:
            for f in col.schema.fields:
                if f.name == BM25_SPARSE_FIELD and f.dtype == DataType.SPARSE_FLOAT_VECTOR:
                    return True
        except Exception:
            pass
        return False

    def _collection_sync(self) -> Any:
        from pymilvus import Collection, utility, Function, FunctionType
        from pymilvus import FieldSchema, CollectionSchema, DataType

        self._ensure_connection_sync()
        if self._collection is not None:
            return self._collection

        if utility.has_collection(self._collection_name, using=_CONN_ALIAS):
            col = Collection(self._collection_name, using=_CONN_ALIAS)
            col.load()
            self._collection = col
            self._has_function_bm25 = self._detect_function_bm25(col)
            if not self._has_function_bm25:
                logger.info(
                    "集合 %r 无 %s 字段，服务端 Function BM25 未启用，混合检索仅使用稠密向量。",
                    self._collection_name,
                    BM25_SPARSE_FIELD,
                )
            return col

        # 新建集合：稠密 + Function BM25 稀疏（Zilliz Cloud / Milvus 2.4+）
        fields = [
            FieldSchema(
                name="chunk_id",
                dtype=DataType.VARCHAR,
                is_primary=True,
                auto_id=False,
                max_length=512,
            ),
            FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=self.dimension),
            FieldSchema(name="document_id", dtype=DataType.VARCHAR, max_length=256),
            FieldSchema(
                name="content",
                dtype=DataType.VARCHAR,
                max_length=65532,
                enable_analyzer=True,
            ),
            FieldSchema(name="chunk_index", dtype=DataType.INT64),
            FieldSchema(name="start_position", dtype=DataType.INT64),
            FieldSchema(name="end_position", dtype=DataType.INT64),
            FieldSchema(name="source_type", dtype=DataType.VARCHAR, max_length=128),
            FieldSchema(name="meta_json", dtype=DataType.VARCHAR, max_length=65532),
            FieldSchema(
                name=BM25_SPARSE_FIELD,
                dtype=DataType.SPARSE_FLOAT_VECTOR,
            ),
        ]
        bm25_function = Function(
            name=BM25_FUNCTION_NAME,
            input_field_names=["content"],
            output_field_names=[BM25_SPARSE_FIELD],
            function_type=FunctionType.BM25,
        )
        schema = CollectionSchema(
            fields,
            description="policy_kb chunks (dense + Function BM25)",
            functions=[bm25_function],
        )
        col = Collection(
            name=self._collection_name,
            schema=schema,
            using=_CONN_ALIAS,
        )
        try:
            col.create_index(
                field_name="embedding",
                index_params={"index_type": "AUTOINDEX", "metric_type": "COSINE", "params": {}},
            )
        except Exception:
            col.create_index(
                field_name="embedding",
                index_params={
                    "index_type": "HNSW",
                    "metric_type": "COSINE",
                    "params": {"M": 16, "efConstruction": 200},
                },
            )
        try:
            col.create_index(
                field_name=BM25_SPARSE_FIELD,
                index_params={
                    "index_type": "SPARSE_INVERTED_INDEX",
                    "metric_type": "BM25",
                    "params": {"inverted_index_algo": "DAAT_MAXSCORE"},
                },
            )
        except Exception as e1:
            logger.warning("BM25 稀疏索引用 SPARSE_INVERTED_INDEX 失败: %s，回退到 AUTOINDEX", e1)
            col.create_index(
                field_name=BM25_SPARSE_FIELD,
                index_params={
                    "index_type": "AUTOINDEX",
                    "metric_type": "BM25",
                    "params": {},
                },
            )
        col.flush()
        col.load()
        self._collection = col
        self._has_function_bm25 = True
        return col

    def _probe_target_database_reachable(self) -> bool:
        """
        以与主连接相同的 `db_name` 试连。托管云常见有库可读写，但无
        DescribeDatabase/CreateDatabase/list 等元数据权限；避免用 describe 触发
        拒权 ERROR 及 pymilvus 堆栈。
        """
        from pymilvus import connections

        alias = f"{_DB_BOOTSTRAP_ALIAS}_probe"
        if connections.has_connection(alias):
            try:
                connections.disconnect(alias)
            except Exception:
                pass
        try:
            try:
                connections.connect(
                    alias=alias,
                    uri=self._uri,
                    token=self._token,
                    db_name=self._database_name,
                )
            except TypeError:
                return False
            return True
        except Exception:
            return False
        finally:
            if connections.has_connection(alias):
                try:
                    connections.disconnect(alias)
                except Exception:
                    pass

    def _maybe_create_nondefault_database(self) -> None:
        """
        若 VECTOR_DATABASE_NAME 非 default，在服务端支持时尝试建库；失败仅记日志，
        仍可能依赖云控制台预建或已有实例。
        """
        if (self._database_name or "default") == "default":
            return
        # 不依赖 list/describe 权限，先试连与业务库名一致的连接
        if self._probe_target_database_reachable():
            return
        try:
            from pymilvus import connections, db
        except ImportError:
            return

        if connections.has_connection(_DB_BOOTSTRAP_ALIAS):
            try:
                connections.disconnect(_DB_BOOTSTRAP_ALIAS)
            except Exception:
                pass
        try:
            connections.connect(
                alias=_DB_BOOTSTRAP_ALIAS,
                uri=self._uri,
                token=self._token,
            )
            dbs = db.list_database(using=_DB_BOOTSTRAP_ALIAS)
            if self._database_name in dbs:
                return
            try:
                db.create_database(self._database_name, using=_DB_BOOTSTRAP_ALIAS)
            except Exception as e:
                if self._probe_target_database_reachable():
                    logger.debug(
                        "Milvus database %r 可连接，已跳过建库"
                        "（与 list/创建元数据结果不一致时常见于托管云）",
                        self._database_name,
                    )
                    return
                msg = str(e).lower()
                if "already" not in msg and "exist" not in msg and "duplicate" not in msg:
                    logger.warning(
                        "Milvus 无法创建 database %r: %s（若使用自定义库，请在实例侧预建）",
                        self._database_name,
                        e,
                    )
        except Exception as e:
            logger.warning(
                "Milvus 检查/创建 database 时出现异常: %s（可忽略若库已存在）", e
            )
        finally:
            if connections.has_connection(_DB_BOOTSTRAP_ALIAS):
                try:
                    connections.disconnect(_DB_BOOTSTRAP_ALIAS)
                except Exception:
                    pass

    def _ensure_milvus_ready_sync(self) -> None:
        self._maybe_create_nondefault_database()
        self._collection_sync()

    async def ensure_ready(self) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._ensure_milvus_ready_sync)

    @staticmethod
    def _meta_str(meta: Dict[str, Any], key: str, default: str = "") -> str:
        v = meta.get(key)
        if v is None:
            return default
        return str(v)

    def _chunk_row(self, chunk: KnowledgeChunk) -> Dict[str, Any]:
        meta = chunk.metadata or {}
        return {
            "chunk_id": chunk.chunk_id,
            "embedding": list(chunk.vector),
            "document_id": chunk.document_id,
            "content": (chunk.content or "")[:65532],
            "chunk_index": int(chunk.chunk_index),
            "start_position": int(chunk.start_position),
            "end_position": int(chunk.end_position),
            "source_type": self._meta_str(meta, "source_type", "official")[:128],
            "meta_json": json.dumps(meta, ensure_ascii=False, default=str)[:65532],
        }

    def _row_to_metadata(self, row: Dict[str, Any]) -> Dict[str, Any]:
        meta: Dict[str, Any] = {}
        raw = row.get("meta_json") or ""
        if raw:
            try:
                meta = json.loads(raw)
            except json.JSONDecodeError:
                meta = {}
        for k in ("source_type",):
            if k in row and row[k] is not None and k not in meta:
                v = row[k]
                if v == "":
                    continue
                meta[k] = v
        return meta

    @staticmethod
    def _extract_hit_row(hit: Any, field_names: List[str]) -> Dict[str, Any]:
        """
        兼容不同 pymilvus 返回结构，稳定提取输出字段。
        优先走 hit.get(field)；失败时回退 hit.entity.get(field)。
        """
        row: Dict[str, Any] = {}
        for field in field_names:
            value = None
            try:
                value = hit.get(field)
            except Exception:
                value = None
            if value is None:
                try:
                    ent = hit.entity
                    value = ent.get(field) if ent is not None else None
                except Exception:
                    value = None
            row[field] = value
        return row

    def _build_filter_expr(self, filters: Optional[Dict[str, Any]]) -> Optional[str]:
        if not filters:
            return None
        conditions: List[str] = []
        for key, value in filters.items():
            if key == "document_id":
                conditions.append(f'document_id == "{_milvus_escape(str(value))}"')
            elif key == "source_type":
                conditions.append(f'source_type == "{_milvus_escape(str(value))}"')
            else:
                if isinstance(value, str):
                    conditions.append(f'{key} == "{_milvus_escape(value)}"')
                elif isinstance(value, (int, float)):
                    conditions.append(f"{key} == {value}")
        if not conditions:
            return None
        return " and ".join(conditions)

    async def upsert(self, chunks: List[KnowledgeChunk]) -> bool:
        if not chunks:
            return True

        def _run() -> None:
            col = self._collection_sync()
            rows = [self._chunk_row(c) for c in chunks]
            col.upsert(rows)
            col.flush()

        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, _run)
            return True
        except Exception as e:
            logger.exception("milvus.upsert 失败")
            raise VectorStoreError(f"milvus.upsert: {e}") from e

    async def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        expr = self._build_filter_expr(filters)

        def _run() -> List[SearchResult]:
            col = self._collection_sync()
            output_fields = [
                "document_id",
                "content",
                "chunk_index",
                "start_position",
                "end_position",
                "meta_json",
                "source_type",
            ]
            res = col.search(
                data=[list(query_vector)],
                anns_field="embedding",
                param={"metric_type": "COSINE", "params": {"ef": 64}},
                limit=top_k,
                expr=expr,
                output_fields=output_fields,
            )
            out: List[SearchResult] = []
            if not res or len(res) == 0:
                return out
            for hit in res[0]:
                cid = hit.id
                dist = float(hit.distance) if hit.distance is not None else 0.0
                # Milvus COSINE metric 的 distance 即实际余弦相似度（非 1 - similarity），
                # 直接透传，避免旧公式 1.0 - dist 把高分切成低分。
                norm_score = max(0.0, min(1.0, dist))
                row = self._extract_hit_row(hit, output_fields)
                meta = self._row_to_metadata(row)
                meta["_score_mode"] = "vector"
                meta["_raw_distance"] = dist
                meta["_raw_score"] = norm_score
                meta["_norm_score"] = norm_score
                out.append(
                    SearchResult(
                        chunk_id=str(cid),
                        document_id=str(row.get("document_id") or ""),
                        content=str(row.get("content") or ""),
                        score=norm_score,
                        metadata=meta,
                    )
                )
            return out

        try:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, _run)
        except Exception as e:
            logger.exception("milvus.search 失败")
            raise VectorStoreError(f"milvus.search: {e}") from e

    async def delete_by_document(self, document_id: str) -> bool:
        expr = f'document_id == "{_milvus_escape(document_id)}"'

        def _run() -> None:
            col = self._collection_sync()
            col.delete(expr)

        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, _run)
            return True
        except Exception as e:
            logger.exception("milvus.delete_by_document 失败")
            raise VectorStoreError(f"milvus.delete_by_document: {e}") from e

    async def delete_by_chunk_ids(self, chunk_ids: List[str]) -> bool:
        if not chunk_ids:
            return True
        parts = ", ".join(f'"{_milvus_escape(cid)}"' for cid in chunk_ids)
        expr = f"chunk_id in [{parts}]"

        def _run() -> None:
            col = self._collection_sync()
            col.delete(expr)

        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, _run)
            return True
        except Exception as e:
            logger.exception("milvus.delete_by_chunk_ids 失败")
            raise VectorStoreError(f"milvus.delete_by_chunk_ids: {e}") from e

    async def list_chunks_by_document(self, document_id: str) -> List[SearchResult]:
        expr = f'document_id == "{_milvus_escape(document_id)}"'

        def _run() -> List[SearchResult]:
            col = self._collection_sync()
            rows = col.query(
                expr=expr,
                output_fields=[
                    "chunk_id",
                    "document_id",
                    "content",
                    "chunk_index",
                    "start_position",
                    "end_position",
                    "meta_json",
                ],
                limit=16384,
            )
            parsed: List[tuple] = []
            for row in rows or []:
                cid = row.get("chunk_id")
                try:
                    cidx = int(row.get("chunk_index") or 0)
                except (TypeError, ValueError):
                    cidx = 0
                meta = self._row_to_metadata(row)
                parsed.append(
                    (
                        cidx,
                        str(cid),
                        str(row.get("content") or ""),
                        meta,
                    )
                )
            parsed.sort(key=lambda x: (x[0], x[1]))
            return [
                SearchResult(
                    chunk_id=r[1],
                    document_id=document_id,
                    content=r[2],
                    score=1.0,
                    metadata=r[3],
                )
                for r in parsed
            ]

        try:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, _run)
        except Exception as e:
            logger.exception("milvus.list_chunks_by_document 失败")
            raise VectorStoreError(f"milvus.list_chunks_by_document: {e}") from e

    async def get_by_chunk_id(self, chunk_id: str) -> Optional[KnowledgeChunk]:
        expr = f'chunk_id == "{_milvus_escape(chunk_id)}"'

        def _run() -> Optional[KnowledgeChunk]:
            col = self._collection_sync()
            rows = col.query(
                expr=expr,
                output_fields=[
                    "chunk_id",
                    "document_id",
                    "content",
                    "embedding",
                    "chunk_index",
                    "start_position",
                    "end_position",
                    "meta_json",
                ],
                limit=1,
            )
            if not rows:
                return None
            row = rows[0]
            meta = self._row_to_metadata(row)
            emb = row.get("embedding") or []
            if hasattr(emb, "tolist"):
                emb = emb.tolist()
            return KnowledgeChunk(
                chunk_id=str(row.get("chunk_id") or chunk_id),
                document_id=str(row.get("document_id") or ""),
                content=str(row.get("content") or ""),
                vector=list(emb),
                chunk_index=int(row.get("chunk_index") or 0),
                start_position=int(row.get("start_position") or 0),
                end_position=int(row.get("end_position") or 0),
                metadata=meta,
            )

        try:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, _run)
        except Exception as e:
            logger.exception("milvus.get_by_chunk_id 失败")
            raise VectorStoreError(f"milvus.get_by_chunk_id: {e}") from e

    async def get_vectors_by_chunk_ids(self, chunk_ids: List[str]) -> Dict[str, List[float]]:
        if not chunk_ids:
            return {}

        def _run(batch_ids: List[str]) -> Dict[str, List[float]]:
            col = self._collection_sync()
            id_expr = ", ".join(f'"{_milvus_escape(cid)}"' for cid in batch_ids)
            expr = f"chunk_id in [{id_expr}]"
            rows = col.query(
                expr=expr,
                output_fields=["chunk_id", "embedding"],
                limit=len(batch_ids),
            )
            out: Dict[str, List[float]] = {}
            for row in rows or []:
                cid = str(row.get("chunk_id") or "")
                emb = row.get("embedding") or []
                if hasattr(emb, "tolist"):
                    emb = emb.tolist()
                out[cid] = list(emb)
            return out

        result: Dict[str, List[float]] = {}
        loop = asyncio.get_running_loop()
        batch = 100
        partial = False
        last_err: Optional[Exception] = None
        for i in range(0, len(chunk_ids), batch):
            part = chunk_ids[i : i + batch]
            try:
                part_out = await loop.run_in_executor(None, lambda p=part: _run(p))
                result.update(part_out)
            except Exception as e:
                # 单批失败不放弃其他批次（保留旧行为），但显式标记 partial 让上游能感知。
                partial = True
                last_err = e
                logger.warning(
                    "milvus.get_vectors_by_chunk_ids 部分批次失败 batch_start=%s err=%s",
                    i,
                    e,
                    exc_info=True,
                )
        if partial and not result:
            raise VectorStoreError(
                f"milvus.get_vectors_by_chunk_ids: 全部批次失败: {last_err}"
            ) from last_err
        return result

    async def count(self, filters: Optional[Dict[str, Any]] = None) -> int:
        expr = self._build_filter_expr(filters)

        def _count_all() -> int:
            col = self._collection_sync()
            return int(col.num_entities)

        def _count_filtered() -> int:
            col = self._collection_sync()
            rows = col.query(expr=expr, output_fields=["chunk_id"], limit=100000)
            return len(rows or [])

        try:
            loop = asyncio.get_running_loop()
            if expr:
                return await loop.run_in_executor(None, _count_filtered)
            return await loop.run_in_executor(None, _count_all)
        except Exception as e:
            logger.exception("milvus.count 失败")
            raise VectorStoreError(f"milvus.count: {e}") from e

    async def health_check(self) -> bool:
        def _run() -> bool:
            from pymilvus import utility

            self._ensure_connection_sync()
            return utility.has_collection(self._collection_name, using=_CONN_ALIAS)

        try:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, _run)
        except Exception as e:
            logger.exception("milvus.health_check 失败")
            raise VectorStoreError(f"milvus.health_check: {e}") from e

    async def close(self) -> None:
        def _run() -> None:
            from pymilvus import connections

            if connections.has_connection(_DB_BOOTSTRAP_ALIAS):
                try:
                    connections.disconnect(_DB_BOOTSTRAP_ALIAS)
                except Exception:
                    pass
            if connections.has_connection(_CONN_ALIAS):
                connections.disconnect(_CONN_ALIAS)
            self._connected = False
            self._collection = None

        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, _run)
        except Exception:
            self._collection = None
            self._connected = False

    async def reset_collection(self) -> None:
        def _run() -> None:
            from pymilvus import utility

            self._ensure_connection_sync()
            if utility.has_collection(self._collection_name, using=_CONN_ALIAS):
                utility.drop_collection(self._collection_name, using=_CONN_ALIAS)
            self._collection = None
            self._has_function_bm25 = False
            self._collection_sync()

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _run)

    def _search_bm25_sync(
        self,
        query: str,
        top_k: int,
        filters: Optional[Dict[str, Any]],
    ) -> List[SearchResult]:
        if not self._has_function_bm25 or not (query and query.strip()):
            return []
        col = self._collection_sync()
        expr = self._build_filter_expr(filters)
        res = col.search(
            data=[query],
            anns_field=BM25_SPARSE_FIELD,
            param={"metric_type": "BM25", "params": {"drop_ratio_search": 0.2}},
            limit=top_k * 2,
            expr=expr,
            output_fields=[
                "document_id",
                "content",
                "chunk_index",
                "start_position",
                "end_position",
                "meta_json",
                "source_type",
            ],
        )
        out: List[SearchResult] = []
        if not res or len(res) == 0:
            return out
        output_fields = [
            "document_id",
            "content",
            "chunk_index",
            "start_position",
            "end_position",
            "meta_json",
            "source_type",
        ]
        for hit in res[0]:
            cid = hit.id
            dist = hit.distance
            norm_score = normalize_bm25_score(dist)
            row = self._extract_hit_row(hit, output_fields)
            meta = self._row_to_metadata(row)
            meta["_score_mode"] = "bm25"
            meta["_raw_distance"] = float(dist) if dist is not None else 0.0
            meta["_raw_score"] = float(dist) if dist is not None else 0.0
            meta["_norm_score"] = norm_score
            out.append(
                SearchResult(
                    chunk_id=str(cid),
                    document_id=str(row.get("document_id") or ""),
                    content=str(row.get("content") or ""),
                    score=norm_score,
                    metadata=meta,
                )
            )
            if len(out) >= top_k:
                break
        return out

    async def search_bm25(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        if not self._has_function_bm25:
            return []
        try:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(
                None,
                lambda: self._search_bm25_sync(query, top_k, filters),
            )
        except Exception as e:
            logger.exception("milvus.search_bm25 失败")
            raise VectorStoreError(f"milvus.search_bm25: {e}") from e
