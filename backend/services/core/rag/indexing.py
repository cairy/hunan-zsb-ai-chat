"""
文档向量化入库流程
将原始文档处理为向量知识库
"""

import logging
import uuid
import time
import re
from typing import Optional, Dict, Any, List, Callable
from pathlib import Path

from services.core.document.parser import DocumentParser
from services.core.document.chunker import TextChunker, SectionAwareChunker
from services.core.document.cleaner import TextCleaner
from services.core.document.types import Document
from services.infra.vector.types import KnowledgeChunk
from services.infra.storage.base import DocumentStore
from services.infra.vector.base import VectorStore, VectorStoreError
from services.core.embedding.provider import EmbeddingProvider
from services.core.document.chunker import TextChunk

logger = logging.getLogger(__name__)


# phase, percent, message, chunks_total, chunks_done（后两者可为 None）
IndexingProgressFn = Callable[[str, int, str, Optional[int], Optional[int]], None]


def _index_clean_options(is_markdown: bool) -> Dict[str, Any]:
    """索引前清洗选项：Markdown 不误删短标题行/列表行，且不按「重复短行」删页眉。"""
    return {
        "remove_page_numbers": True,
        "remove_headers_footers": not is_markdown,
        "normalize_whitespace": True,
        "min_line_length": 0 if is_markdown else 5,
    }


class IndexingPipeline:
    """
    文档索引流水线
    处理流程：文档解析 -> 文本清洗 -> 智能切分 -> 向量化 -> 入库
    """

    def __init__(
        self,
        document_store: Optional[DocumentStore] = None,
        vector_store: Optional[VectorStore] = None,
        embedding_provider: Optional[EmbeddingProvider] = None,
        chunk_size: int = 800,
        chunk_overlap: int = 100,
    ):
        """
        初始化索引流水线

        Args:
            document_store: 文档存储（默认从工厂获取）
            vector_store: 向量存储（默认从工厂获取）
            embedding_provider: 嵌入模型（默认从工厂获取）
            chunk_size: 切分块大小
            chunk_overlap: 块间重叠
        """
        self.parser = DocumentParser()
        self.cleaner = TextCleaner()
        self.chunker = TextChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

        # 获取 Provider（延迟加载）
        self._document_store = document_store
        self._vector_store = vector_store
        self._embedding_provider = embedding_provider

    @property
    def document_store(self) -> DocumentStore:
        """获取文档存储（延迟初始化）"""
        if self._document_store is None:
            from services.infra.factory import get_default_factory
            self._document_store = get_default_factory().create_document_store()
        return self._document_store

    @property
    def vector_store(self) -> VectorStore:
        """获取向量存储（延迟初始化）"""
        if self._vector_store is None:
            from services.infra.factory import get_default_factory
            self._vector_store = get_default_factory().create_vector_store()
        return self._vector_store

    @property
    def embedding_provider(self) -> EmbeddingProvider:
        """获取嵌入模型（延迟初始化）"""
        if self._embedding_provider is None:
            from services.infra.factory import get_default_factory
            self._embedding_provider = get_default_factory().create_embedding_provider()
        return self._embedding_provider

    def _report(
        self,
        progress: Optional[IndexingProgressFn],
        phase: str,
        percent: int,
        message: str,
        *,
        chunks_total: Optional[int] = None,
        chunks_done: Optional[int] = None,
    ) -> None:
        if not progress:
            return
        try:
            progress(phase, max(0, min(100, percent)), message, chunks_total, chunks_done)
        except Exception as e:
            print(f"[Warning] 索引进度回调失败: {e}")

    def _chunks_for_index(
        self,
        cleaned_text: str,
        *,
        is_markdown: bool,
        metadata: Dict[str, Any],
    ) -> List[TextChunk]:
        """去 YAML front matter；按文档类型分流切块并补充结构标签。"""
        from services.core.document.markdown_preprocess import (
            strip_exam_subjects_index_preface,
            strip_yaml_frontmatter,
        )

        text = cleaned_text
        if is_markdown:
            text = strip_yaml_frontmatter(text)
            text = strip_exam_subjects_index_preface(text)

        # 附件检测与 metadata 富化
        doc_title = str(metadata.get("document_title") or "")
        attachment_match = re.search(r"附件\s*(\d+)", doc_title)
        is_attachment = bool(attachment_match)
        attachment_number = attachment_match.group(1) if attachment_match else None
        metadata["is_attachment"] = is_attachment
        metadata["attachment_number"] = attachment_number

        if not is_markdown:
            chunks = self.chunker.chunk(text, metadata=metadata, is_markdown=False)
            return self._annotate_chunk_structure(chunks, metadata)

        if self._is_table_or_schedule_document(text, metadata):
            chunks = self._chunk_markdown_table_windows(text, metadata)
        elif len(text) > 1500 and "##" in text:
            # 大段 markdown 政策文档使用章节感知切分
            section_chunker = SectionAwareChunker()
            chunks = section_chunker.chunk(text, metadata=metadata, is_markdown=True)
        else:
            chunks = self.chunker.chunk(text, metadata=metadata, is_markdown=True)
        return self._annotate_chunk_structure(chunks, metadata)

    @staticmethod
    def _is_table_or_schedule_document(text: str, metadata: Dict[str, Any]) -> bool:
        title = str(metadata.get("document_title") or "")
        if any(k in title for k in ("日程", "考试科目", "招生高校名单")):
            return True
        if "## 日程总表" in text or "## 全量科目一览表" in text:
            return True
        return bool(re.search(r"^\|.+\|$", text, flags=re.MULTILINE))

    def _chunk_markdown_table_windows(self, text: str, metadata: Dict[str, Any]) -> List[TextChunk]:
        """
        表格/日程文档按"表头锚点窗口"切分：
        - 优先从标题或表头位置切分
        - 每窗约 1400 字，保留 160 字重叠
        """
        anchors: List[int] = []
        for marker in (
            "## 日程总表",
            "## 全量科目一览表",
            "| 阶段代码 |",
            "| 院校代码 |",
        ):
            pos = text.find(marker)
            if pos >= 0:
                anchors.append(pos)

        if not anchors:
            return self.chunker.chunk(text, metadata=metadata, is_markdown=True)

        anchors = sorted(set(anchors))
        chunks: List[TextChunk] = []
        window = 1400
        overlap = 160
        chunk_index = 0
        for start in anchors:
            cursor = max(0, start - 120)
            text_len = len(text)
            while cursor < text_len:
                end = min(text_len, cursor + window)
                piece = text[cursor:end].strip()
                if len(piece) >= 80:
                    chunks.append(
                        TextChunk(
                            content=piece,
                            chunk_index=chunk_index,
                            start_position=cursor,
                            end_position=end,
                            metadata=dict(metadata),
                        )
                    )
                    chunk_index += 1
                if end >= text_len:
                    break
                cursor = max(cursor + 1, end - overlap)

        deduped: List[TextChunk] = []
        seen = set()
        for c in chunks:
            sig = (c.start_position, c.end_position)
            if sig in seen:
                continue
            seen.add(sig)
            deduped.append(c)
        deduped.sort(key=lambda x: (x.start_position, x.end_position))
        for i, c in enumerate(deduped):
            c.chunk_index = i
        return deduped

    @staticmethod
    def _annotate_chunk_structure(
        chunks: List[TextChunk],
        metadata: Dict[str, Any],
    ) -> List[TextChunk]:
        title = str(metadata.get("document_title") or "")
        for chunk in chunks:
            meta = dict(chunk.metadata or {})
            content = chunk.content or ""
            if "|" in content and re.search(r"^\|.+\|$", content, flags=re.MULTILINE):
                meta["section_type"] = "table_window"
                meta["table_window"] = True
            elif re.search(r"^##\s+", content, flags=re.MULTILINE):
                meta["section_type"] = "section_heading"
            else:
                meta["section_type"] = "narrative"

            policy_hint = any(k in title for k in ("实施方案", "办法", "招生工作"))
            clause_hint = bool(re.search(r"(^|\n)([一二三四五六七八九十]+、|\d+\.)", content))
            meta["is_policy_clause"] = bool(policy_hint and clause_hint)
            chunk.metadata = meta
        return chunks

    async def index_file(
        self,
        file_path: str,
        metadata: Optional[Dict[str, Any]] = None,
        progress: Optional[IndexingProgressFn] = None,
    ) -> Document:
        """
        索引单个文件

        Args:
            file_path: 文件路径
            metadata: 文档元数据（如 title, source_type, source_url 等）

        Returns:
            处理后的 Document 对象
        """
        metadata = metadata or {}
        start_time = time.time()

        try:
            # 1. 创建文档记录
            doc = Document(
                document_id=metadata.get("document_id", str(uuid.uuid4())),
                filename=Path(file_path).name,
                title=metadata.get("title"),
                source_type=metadata.get("source_type", "official"),
                source_url=metadata.get("source_url"),
                file_type=Path(file_path).suffix.lower().lstrip("."),
                status="processing",
                publish_date=metadata.get("publish_date"),
            )

            logger.info("[Indexing] 开始处理文档: %s", doc.filename)
            self._report(progress, "starting", 5, "开始索引")

            # 2. 上传原始文件到文档存储
            try:
                with open(file_path, "rb") as f:
                    upload_result = await self.document_store.upload(
                        file=f, filename=doc.filename, metadata={"document_id": doc.document_id}
                    )
                # 回写存储路径到文档记录
                doc.file_path = f"local://{upload_result.document_id}"
                logger.info(
                    "[Indexing] 文档已上传到存储: %s, 路径: %s",
                    upload_result.document_id,
                    doc.file_path,
                )
            except Exception as e:
                logger.warning("[Indexing] 文档上传存储失败（非阻断）: %s", e)

            # 3. 解析文档
            parsed = self.parser.parse(file_path)
            logger.info("[Indexing] 文档解析完成，原始长度: %s 字符", len(parsed.content))
            self._report(progress, "parsing", 18, f"解析完成（{len(parsed.content)} 字符）")

            # 3. 清洗文本
            is_markdown = Path(file_path).suffix.lower() in (".md", ".markdown")
            cleaned_text = self.cleaner.clean(
                parsed.content,
                options=_index_clean_options(is_markdown),
            )
            logger.info("[Indexing] 文本清洗完成，清洗后长度: %s 字符", len(cleaned_text))
            self._report(progress, "cleaning", 30, f"清洗完成（{len(cleaned_text)} 字符）")

            # 更新文档标题（如果解析到了）
            if parsed.title and not doc.title:
                doc.title = parsed.title

            # 4. 切分文本（Markdown：去 YAML；短文整篇单块）
            chunks = self._chunks_for_index(
                cleaned_text,
                is_markdown=is_markdown,
                metadata={
                    "document_id": doc.document_id,
                    "document_title": doc.title or doc.filename,
                    "source_type": doc.source_type,
                    "source_url": doc.source_url,
                    "publish_date": doc.publish_date,
                },
            )
            logger.info("[Indexing] 文本切分完成，共 %s 个片段", len(chunks))
            n_chunks = len(chunks)
            self._report(
                progress,
                "chunking",
                38,
                f"已切分 {n_chunks} 个片段",
                chunks_total=n_chunks,
                chunks_done=0,
            )

            if not chunks:
                doc.update_status("failed", "文档内容为空或无法提取有效文本")
                return doc

            # 5. 向量化
            chunk_texts = [chunk.content for chunk in chunks]

            def on_embed_batch(batch_end: int, total: int) -> None:
                if total <= 0:
                    return
                # 嵌入阶段占 38%～93%
                pct = 38 + int(55 * batch_end / total)
                self._report(
                    progress,
                    "embedding",
                    pct,
                    f"向量化 {batch_end}/{total}",
                    chunks_total=total,
                    chunks_done=batch_end,
                )

            embeddings = await self._embed_batch(chunk_texts, on_embed_batch=on_embed_batch)
            logger.info("[Indexing] 向量化完成，共 %s 个向量", len(embeddings))
            self._report(
                progress,
                "embedding",
                93,
                f"向量化完成（{len(embeddings)} 条）",
                chunks_total=len(chunks),
                chunks_done=len(chunks),
            )

            # 6. 构建 KnowledgeChunk
            knowledge_chunks = []
            for i, (chunk, vector) in enumerate(zip(chunks, embeddings)):
                knowledge_chunks.append(
                    KnowledgeChunk(
                        chunk_id=str(uuid.uuid4()),
                        document_id=doc.document_id,
                        content=chunk.content,
                        vector=vector,
                        chunk_index=chunk.chunk_index,
                        start_position=chunk.start_position,
                        end_position=chunk.end_position,
                        metadata=chunk.metadata,
                    )
                )

            # 7. 存入向量数据库
            self._report(progress, "storing", 96, "写入向量库…")
            success = await self.vector_store.upsert(knowledge_chunks)
            if not success:
                raise Exception("向量入库失败")

            logger.info("[Indexing] 向量入库完成")
            self._report(progress, "completed", 100, "索引完成")

            # 8. 更新文档状态
            doc.set_chunk_count(len(knowledge_chunks))
            doc.update_status("completed")

            elapsed = time.time() - start_time
            logger.info(
                "[Indexing] 文档处理完成: %s，耗时 %.2fs，生成 %s 个片段",
                doc.filename,
                elapsed,
                len(knowledge_chunks),
            )

            return doc

        except Exception as e:
            err_msg = str(e).strip() if str(e).strip() else f"{type(e).__name__}（无详细错误信息）"
            logger.error("[Error] 文档索引失败: %s, %s", file_path, err_msg)
            doc = Document(filename=Path(file_path).name, status="failed", error_message=err_msg)
            return doc

    async def index_text(
        self,
        text: str,
        title: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        progress: Optional[IndexingProgressFn] = None,
    ) -> Document:
        """
        索引纯文本

        Args:
            text: 文本内容
            title: 标题
            metadata: 元数据

        Returns:
            处理后的 Document 对象
        """
        metadata = metadata or {}
        filename = metadata.get("filename", "text.txt")
        is_markdown = (
            bool(metadata.get("is_markdown"))
            or metadata.get("content_type") == "markdown"
            or str(filename).lower().endswith((".md", ".markdown"))
        )

        doc = Document(
            document_id=str(uuid.uuid4()),
            title=title or metadata.get("title", "未命名文档"),
            filename=filename,
            source_type=metadata.get("source_type", "guide"),
            source_url=metadata.get("source_url"),
            file_type="md" if is_markdown else "txt",
            status="processing",
            publish_date=metadata.get("publish_date"),
        )

        try:
            self._report(progress, "starting", 5, "开始索引")
            # 1. 将原文存储到文档存储
            try:
                import io

                text_bytes = text.encode("utf-8")
                with io.BytesIO(text_bytes) as f:
                    upload_result = await self.document_store.upload(
                        file=f, filename=doc.filename, metadata={"document_id": doc.document_id}
                    )
                # 回写存储路径到文档记录
                doc.file_path = f"local://{upload_result.document_id}"
                logger.info(
                    "[Indexing] 文本已存储: %s, 路径: %s",
                    upload_result.document_id,
                    doc.file_path,
                )
            except Exception as e:
                logger.warning("[Indexing] 文本存储失败（非阻断）: %s", e)

            # 2. 清洗
            cleaned_text = self.cleaner.clean(text, options=_index_clean_options(is_markdown))
            self._report(progress, "cleaning", 30, f"清洗完成（{len(cleaned_text)} 字符）")

            # 2. 切分（Markdown：去 YAML；短文整篇单块）
            chunks = self._chunks_for_index(
                cleaned_text,
                is_markdown=is_markdown,
                metadata={
                    "document_id": doc.document_id,
                    "document_title": doc.title,
                    "source_type": doc.source_type,
                    "source_url": doc.source_url,
                    "publish_date": doc.publish_date,
                },
            )
            n_chunks = len(chunks)
            self._report(
                progress,
                "chunking",
                38,
                f"已切分 {n_chunks} 个片段",
                chunks_total=n_chunks,
                chunks_done=0,
            )

            if not chunks:
                doc.update_status("failed", "无法提取有效文本")
                return doc

            # 3. 向量化
            chunk_texts = [chunk.content for chunk in chunks]

            def on_embed_batch(batch_end: int, total: int) -> None:
                if total <= 0:
                    return
                pct = 38 + int(55 * batch_end / total)
                self._report(
                    progress,
                    "embedding",
                    pct,
                    f"向量化 {batch_end}/{total}",
                    chunks_total=total,
                    chunks_done=batch_end,
                )

            embeddings = await self._embed_batch(chunk_texts, on_embed_batch=on_embed_batch)

            # 4. 构建 KnowledgeChunk
            knowledge_chunks = []
            for chunk, vector in zip(chunks, embeddings):
                knowledge_chunks.append(
                    KnowledgeChunk(
                        chunk_id=str(uuid.uuid4()),
                        document_id=doc.document_id,
                        content=chunk.content,
                        vector=vector,
                        chunk_index=chunk.chunk_index,
                        start_position=chunk.start_position,
                        end_position=chunk.end_position,
                        metadata=chunk.metadata,
                    )
                )

            # 5. 入库
            self._report(
                progress,
                "embedding",
                93,
                f"向量化完成（{len(embeddings)} 条）",
                chunks_total=len(chunks),
                chunks_done=len(chunks),
            )
            self._report(progress, "storing", 96, "写入向量库…")
            await self.vector_store.upsert(knowledge_chunks)
            self._report(progress, "completed", 100, "索引完成")

            # 6. 更新状态
            doc.set_chunk_count(len(knowledge_chunks))
            doc.update_status("completed")

            return doc

        except VectorStoreError:
            # 写入路径不降级：让上层后台任务感知到向量库故障，避免静默失败
            raise
        except Exception as e:
            err_msg = str(e).strip() if str(e).strip() else f"{type(e).__name__}（无详细错误信息）"
            doc.update_status("failed", err_msg)
            return doc

    async def delete_document(self, document_id: str) -> bool:
        """
        删除文档及其向量

        Args:
            document_id: 文档ID

        Returns:
            是否删除成功

        Raises:
            VectorStoreError: 向量库底层故障（写路径不静默降级）
        """
        # 删除向量。VectorStoreError 直接上抛，让 admin 删除请求显式失败而非静默 200。
        await self.vector_store.delete_by_document(document_id)
        logger.info("[Indexing] 已删除文档向量: %s", document_id)
        return True

    async def _embed_batch(
        self,
        texts: List[str],
        on_embed_batch: Optional[Callable[[int, int], None]] = None,
    ) -> List[List[float]]:
        """
        批量向量化
        处理大批量文本的分批处理

        Args:
            texts: 文本列表
            on_embed_batch: 每完成一批后回调 (已累计条数, 总条数)

        Returns:
            向量列表
        """
        if not texts:
            return []

        batch_size = self.embedding_provider.max_batch_size
        total = len(texts)

        # 分批处理
        all_embeddings = []
        for i in range(0, total, batch_size):
            batch = texts[i : i + batch_size]
            embeddings = await self.embedding_provider.embed(batch)
            all_embeddings.extend(embeddings)
            if on_embed_batch:
                on_embed_batch(min(i + len(batch), total), total)

        return all_embeddings
