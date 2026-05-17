"""
文本切分器
将长文本切分为适合向量化的语义片段
"""

import re
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field


@dataclass
class TextChunk:
    """文本片段"""
    content: str
    chunk_index: int = 0
    start_position: int = 0
    end_position: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'content': self.content,
            'chunk_index': self.chunk_index,
            'start_position': self.start_position,
            'end_position': self.end_position,
            'metadata': self.metadata
        }


class TextChunker:
    """
    文本切分器
    采用语义感知切分策略，保持段落完整性
    """

    def __init__(
        self,
        chunk_size: int = 800,
        chunk_overlap: int = 100,
        min_chunk_size: int = 100
    ):
        """
        初始化切分器

        Args:
            chunk_size: 目标块大小（字符数）
            chunk_overlap: 块间重叠大小（保持上下文连贯）
            min_chunk_size: 最小块大小（过小的块会被合并或丢弃）
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.min_chunk_size = min_chunk_size

        # 分隔符优先级（按语义完整性从高到低）
        self.separators = [
            '\n\n\n',  # 段落分隔（最高优先级）
            '\n\n',    # 段落分隔
            '。',      # 句号
            '；',      # 分号
            '！',      # 感叹号
            '？',      # 问号
            '\n',      # 换行
            ' ',       # 空格（最低优先级）
        ]
        self.heading_patterns = [
            re.compile(r'^[一二三四五六七八九十百]+[、.．]\s*\S+'),
            re.compile(r'^（[一二三四五六七八九十]+）\s*\S+'),
            re.compile(r'^\d+[、.．]\s*\S+'),
        ]
        # Markdown ATX：与 _is_heading 中逻辑一致
        self._md_atx_heading = re.compile(r'^#{1,6}\s+\S')

    def chunk(
        self,
        text: str,
        metadata: Optional[Dict[str, Any]] = None,
        is_markdown: bool = False,
    ) -> List[TextChunk]:
        """
        切分文本

        Args:
            text: 原始文本
            metadata: 元数据（会复制到每个 chunk）
            is_markdown: 是否为 Markdown 正文（启用 # 标题与列表友好切分）

        Returns:
            文本片段列表
        """
        if not text or not text.strip():
            return []

        metadata = metadata or {}

        # 首先按大段落分割
        paragraphs = self._split_to_paragraphs(text, is_markdown=is_markdown)

        chunks = []
        current_chunk = []
        current_size = 0
        chunk_index = 0
        global_position = 0

        for para in paragraphs:
            para_len = len(para)

            # 如果当前段落本身就超过 chunk_size，需要进一步切分
            if para_len > self.chunk_size:
                # 先保存当前的 chunk
                if current_chunk:
                    chunk_text = '\n\n'.join(current_chunk)
                    if len(chunk_text) >= self.min_chunk_size:
                        chunks.append(self._create_chunk(
                            chunk_text, chunk_index, global_position, metadata
                        ))
                        chunk_index += 1
                    current_chunk = []
                    current_size = 0

                # 切分长段落
                sub_chunks = self._split_long_text(para, is_markdown=is_markdown)
                for sub_chunk in sub_chunks:
                    if len(sub_chunk) >= self.min_chunk_size:
                        chunks.append(self._create_chunk(
                            sub_chunk, chunk_index, global_position, metadata
                        ))
                        chunk_index += 1
                    global_position += len(sub_chunk)

            # 如果加入当前段落后不超过 chunk_size，就加入
            elif current_size + para_len + 2 <= self.chunk_size:
                current_chunk.append(para)
                current_size += para_len + 2  # +2 是换行符

            # 否则保存当前 chunk，开始新的 chunk
            else:
                if current_chunk:
                    chunk_text = '\n\n'.join(current_chunk)
                    if len(chunk_text) >= self.min_chunk_size:
                        chunks.append(self._create_chunk(
                            chunk_text, chunk_index, global_position, metadata
                        ))
                        chunk_index += 1
                    global_position += len(chunk_text) + 2

                # 开始新 chunk，保留重叠部分
                if self.chunk_overlap > 0 and current_chunk:
                    # 从上一 chunk 末尾取重叠文本
                    overlap_text = self._get_overlap_text(current_chunk)
                    current_chunk = [overlap_text, para] if overlap_text else [para]
                    current_size = sum(len(c) for c in current_chunk) + 2 * (len(current_chunk) - 1)
                else:
                    current_chunk = [para]
                    current_size = para_len

        # 处理最后一个 chunk
        if current_chunk:
            chunk_text = '\n\n'.join(current_chunk)
            if len(chunk_text) >= self.min_chunk_size:
                chunks.append(self._create_chunk(
                    chunk_text, chunk_index, global_position, metadata
                ))

        return chunks

    def _split_to_paragraphs(self, text: str, is_markdown: bool = False) -> List[str]:
        """
        将文本分割为段落

        Args:
            text: 原始文本
            is_markdown: 是否按 Markdown 规则合并标题

        Returns:
            段落列表
        """
        # 按多个换行符分割
        paragraphs = re.split(r'\n\n+', text)
        # 清理每个段落
        paragraphs = [p.strip() for p in paragraphs if p.strip()]
        return self._merge_heading_paragraphs(paragraphs, is_markdown=is_markdown)

    def _split_long_text(self, text: str, is_markdown: bool = False) -> List[str]:
        """
        切分长文本（超过 chunk_size 的单个段落）

        Args:
            text: 长文本

        Returns:
            切分后的文本列表
        """
        heading_prefix, body_text = self._extract_heading_prefix(text, is_markdown=is_markdown)
        text_for_split = body_text if heading_prefix else text

        chunks = []
        start = 0
        text_len = len(text_for_split)

        while start < text_len:
            # 确定本次切分的结束位置
            end = min(start + self.chunk_size, text_len)

            # 如果不是文本结尾，尝试在分隔符处切分
            if end < text_len:
                # 从 end 向前查找合适的切分点
                split_pos = self._find_split_position(
                    text_for_split, start, end, is_markdown=is_markdown
                )
                if split_pos > start:
                    end = split_pos

            chunk = text_for_split[start:end].strip()
            if heading_prefix and chunk and not chunk.startswith(heading_prefix):
                chunk = f"{heading_prefix}\n{chunk}"
            if len(chunk) >= self.min_chunk_size:
                chunks.append(chunk)

            # 下一 chunk 的起始位置（考虑重叠）
            start = end - self.chunk_overlap if end < text_len else text_len
            if start >= text_len:
                break

        return chunks

    def _is_heading(self, paragraph: str, is_markdown: bool = False) -> bool:
        """判断段落是否为章节标题"""
        line = paragraph.strip().split('\n', 1)[0].strip()
        if is_markdown:
            # 略放宽长度，避免过长标题被误判为正文（仍防整段当标题）
            if len(line) <= 200 and self._md_atx_heading.match(line):
                return True
        if len(line) > 50:
            return False
        return any(pattern.match(line) for pattern in self.heading_patterns)

    def _merge_heading_paragraphs(
        self, paragraphs: List[str], is_markdown: bool = False
    ) -> List[str]:
        """将孤立标题与其后正文合并，避免语义断裂"""
        merged = []
        i = 0
        total = len(paragraphs)

        while i < total:
            current = paragraphs[i]
            if self._is_heading(current, is_markdown=is_markdown) and i + 1 < total:
                next_para = paragraphs[i + 1]
                if not self._is_heading(next_para, is_markdown=is_markdown):
                    merged.append(f"{current}\n{next_para}")
                    i += 2
                    continue
            merged.append(current)
            i += 1

        return merged

    def _extract_heading_prefix(
        self, text: str, is_markdown: bool = False
    ) -> Tuple[Optional[str], str]:
        """提取长段中的章节标题前缀，便于子块保留标题语义"""
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        if not lines:
            return None, text

        first_line = lines[0]
        if not self._is_heading(first_line, is_markdown=is_markdown):
            return None, text

        body = '\n'.join(lines[1:]).strip()
        if not body:
            return first_line, text
        return first_line, body

    def _find_markdown_split(self, search_text: str, search_start: int) -> Optional[int]:
        """
        在搜索窗口内查找 Markdown 友好切分点（双换行、水平线、列表新项）。
        返回全文中的 end 索引，若未找到则 None。
        """
        # 段落边界（双换行之后）
        pos = search_text.rfind('\n\n')
        if pos != -1:
            split_at = search_start + pos + 2
            if split_at > search_start:
                return split_at
        # 单独占行的 --- / ===（水平线）
        last_hr_end: Optional[int] = None
        for m in re.finditer(r'(?:^|\n)(---|===)\s*(?:\n|$)', search_text):
            last_hr_end = m.end()
        if last_hr_end is not None:
            split_at = search_start + last_hr_end
            if split_at > search_start:
                return split_at
        # 新列表项前的换行（切在新行起始，使当前块不含下一项）
        last_list = None
        for m in re.finditer(r'\n(?:[-*+]\s|\d{1,3}\.\s)', search_text):
            last_list = m
        if last_list is not None:
            split_at = search_start + last_list.start() + 1
            if split_at > search_start:
                return split_at
        return None

    def _find_split_position(
        self, text: str, start: int, end: int, is_markdown: bool = False
    ) -> int:
        """
        在指定范围内查找最佳切分位置
        优先在句子结束符处切分

        Args:
            text: 原文本
            start: 起始位置
            end: 目标结束位置
            is_markdown: 是否在句末之后尝试列表/水平线等边界

        Returns:
            最佳切分位置
        """
        # 搜索窗口（从 end 向前查找）
        search_window = min(200, end - start)  # 最多向前查找200字符
        search_start = end - search_window

        # 在搜索窗口内查找句子结束符
        search_text = text[search_start:end]

        # 优先查找的结束符（按优先级）
        end_marks = ['。', '；', '！', '？', '.', ';', '!', '?']

        for mark in end_marks:
            pos = search_text.rfind(mark)
            if pos != -1:
                return search_start + pos + 1  # +1 包含结束符

        if is_markdown:
            md_pos = self._find_markdown_split(search_text, search_start)
            if md_pos is not None:
                return md_pos

        # 如果没有找到结束符，尝试在空格或换行处切分
        for char in ['\n', ' ']:
            pos = search_text.rfind(char)
            if pos != -1:
                return search_start + pos

        # 实在不行就在 end 处切分
        return end

    def _get_overlap_text(self, chunks: List[str]) -> Optional[str]:
        """
        从 chunk 列表中获取重叠文本

        Args:
            chunks: 当前 chunk 中的段落列表

        Returns:
            重叠文本，如果没有合适的重叠则返回 None
        """
        if not chunks or self.chunk_overlap <= 0:
            return None

        # 取最后一个段落
        last_para = chunks[-1]

        # 如果最后一个段落本身就超过重叠大小，取其后半部分
        if len(last_para) > self.chunk_overlap:
            return last_para[-self.chunk_overlap:]

        # 否则返回整个最后一个段落
        return last_para

    def _create_chunk(
        self,
        content: str,
        chunk_index: int,
        start_position: int,
        metadata: Dict[str, Any]
    ) -> TextChunk:
        """
        创建 TextChunk 对象

        Args:
            content: 内容
            chunk_index: 序号
            start_position: 起始位置
            metadata: 元数据

        Returns:
            TextChunk 对象
        """
        end_position = start_position + len(content)

        return TextChunk(
            content=content,
            chunk_index=chunk_index,
            start_position=start_position,
            end_position=end_position,
            metadata=metadata.copy()
        )

    def estimate_chunks(self, text: str) -> int:
        """
        估算切分后的 chunk 数量

        Args:
            text: 文本

        Returns:
            估算的 chunk 数量
        """
        if not text:
            return 0

        text_len = len(text)

        # 粗略估算：每个 chunk 约 chunk_size - overlap/2 个字符
        effective_size = self.chunk_size - self.chunk_overlap // 2

        return max(1, (text_len + effective_size - 1) // effective_size)


class SectionAwareChunker:
    """章节感知切分器：以 Markdown ## 为首选边界。"""

    def __init__(self, chunk_size: int = 1200, hard_cap: int = 1600, chunk_overlap: int = 50):
        self.chunk_size = chunk_size
        self.hard_cap = hard_cap
        self.chunk_overlap = chunk_overlap
        self._base = TextChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap, min_chunk_size=100)

    def chunk(self, text: str, metadata: Optional[Dict[str, Any]] = None, is_markdown: bool = True) -> List[TextChunk]:
        if not text or not text.strip():
            return []
        metadata = metadata or {}
        sections = self._split_by_sections(text)

        # 层级继承：子章节正文前加上父标题；空父章节不生成 chunk
        enriched: List[tuple[str, str]] = []
        parent_title = ""
        for title, body in sections:
            level = 2 if title.startswith("## ") else 3 if title.startswith("###") else 1
            if level == 2:
                parent_title = title

            # 父章节正文为空 → 折叠，不单独成 chunk
            if level == 2 and not body.strip():
                continue

            # 子章节继承父标题前缀，增强语义上下文
            if level == 3 and parent_title:
                sec_text = f"{parent_title}\n{title}\n{body}" if body.strip() else f"{parent_title}\n{title}"
            else:
                sec_text = f"{title}\n{body}" if title else body

            sec_text = sec_text.strip()
            if sec_text:
                enriched.append((title, sec_text))

        all_chunks: List[TextChunk] = []
        global_idx = 0
        for sec_idx, (title, sec_text) in enumerate(enriched):
            sec_len = len(sec_text)
            if sec_len <= self.chunk_size:
                all_chunks.append(self._create_chunk(sec_text, global_idx, 0, metadata, section_title=title or "", section_index=sec_idx, chunk_type="section"))
                global_idx += 1
            elif sec_len <= self.hard_cap:
                # 1200 < len <= 1600：整章作为一个 chunk（不强制再切）
                all_chunks.append(self._create_chunk(sec_text, global_idx, 0, metadata, section_title=title or "", section_index=sec_idx, chunk_type="section"))
                global_idx += 1
            else:
                # >1600：用基础 chunker 切，但每块带标题前缀
                sub_chunks = self._base.chunk(sec_text, metadata=metadata, is_markdown=is_markdown)
                # 合并末尾小碎片（<=100 字）到前一块
                merged = self._merge_tail_fragments(sub_chunks)
                for i, sc in enumerate(merged):
                    all_chunks.append(self._create_chunk(
                        sc.content, global_idx, i, metadata,
                        section_title=title or "", section_index=sec_idx, chunk_type="paragraph"
                    ))
                    global_idx += 1
        return all_chunks

    def _split_by_sections(self, text: str) -> List[tuple]:
        lines = text.splitlines()
        sections: List[tuple] = []
        current_title = ""
        current_body: List[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("## ") or stripped.startswith("###"):
                if current_title or current_body:
                    sections.append((current_title, "\n".join(current_body).strip()))
                current_title = stripped
                current_body = []
            else:
                current_body.append(line)
        if current_title or current_body:
            sections.append((current_title, "\n".join(current_body).strip()))
        return sections

    def _merge_tail_fragments(self, chunks: List[TextChunk]) -> List[TextChunk]:
        if len(chunks) <= 1:
            return chunks
        merged = []
        for c in chunks:
            if merged and len(c.content) <= 100:
                last = merged[-1]
                combined = f"{last.content}\n\n{c.content}"
                if len(combined) <= self.hard_cap:
                    merged[-1] = TextChunk(content=combined, chunk_index=last.chunk_index, start_position=last.start_position, end_position=last.end_position + len(c.content), metadata=last.metadata)
                    continue
            merged.append(c)
        return merged

    def _create_chunk(self, content: str, chunk_index: int, paragraph_index: int, metadata: Dict[str, Any], section_title: str, section_index: int, chunk_type: str) -> TextChunk:
        meta = metadata.copy()
        meta.update({
            "section_title": section_title,
            "section_index": section_index,
            "paragraph_index": paragraph_index,
            "chunk_type": chunk_type,
        })
        return TextChunk(
            content=content,
            chunk_index=chunk_index,
            start_position=0,
            end_position=len(content),
            metadata=meta,
        )
