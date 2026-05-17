# 知识库构建流程

## 1. 文档处理流水线

```
原始文档 → 文档解析 → 文本清洗 → 智能切分 → 向量化 → 入库索引
```

| 阶段 | 工具/方法 | 说明 |
|------|----------|------|
| 文档解析 | PyPDF2 / python-docx / BeautifulSoup | 支持PDF/Word/HTML |
| 文本清洗 | 正则表达式 + NLP清洗 | 去除页眉页脚、修复OCR错误 |
| 智能切分 | `TextChunker` / `SectionAwareChunker` | Markdown 政策文档按 `##`/`###` 章节切分，子章节继承父标题前缀；非 Markdown 用语义感知递归切分（chunk_size=800, overlap=100） |
| 向量化 | `EmbeddingProvider`（BGE 本地 / DashScope 远程） | 维度与集合 schema 一致（BGE 768，DashScope text-embedding-v4 1024） |
| 入库索引 | Chroma 或 Milvus | 稠密向量写入，`metric_type: COSINE` |

## 2. 文档切分策略

非 Markdown 文档走 `TextChunker`（语义感知递归切分，段落优先，chunk_size=800，overlap=100）。Markdown 政策文档走 `SectionAwareChunker`：

```python
class SectionAwareChunker:
    """按 Markdown ##/### 切分，子章节继承父标题前缀，空父章节折叠。"""

    def chunk(self, text: str) -> List[TextChunk]:
        sections = self._split_by_sections(text)  # 按 ##/### 拆分
        enriched = []
        parent_title = ""
        for title, body in sections:
            level = 2 if title.startswith("## ") else 3 if title.startswith("###") else 1
            if level == 2:
                parent_title = title
            if level == 2 and not body.strip():
                continue  # 空父章节折叠
            if level == 3 and parent_title:
                sec_text = f"{parent_title}\n{title}\n{body}"
            else:
                sec_text = f"{title}\n{body}" if title else body
            enriched.append((title, sec_text.strip()))
        # 后续按 chunk_size=1200 / hard_cap=1600 成块
```

## 3. 知识库更新流程

```
新增政策 → 文档上传 → 异步处理 → 人工审核 → 发布上线
```

- **触发方式**：管理后台上传 / 定时抓取官方站点
- **处理模式**：异步队列，避免阻塞
- **审核机制**：关键政策变更需人工确认
- **版本管理**：支持文档版本追溯

## 4. 管理端 API

- `POST /knowledge/upload`：支持 PDF/Word/TXT 上传（异步索引）
- `GET /knowledge/documents`：分页列出所有文档
- `POST /knowledge/index/{doc_id}/reindex`：重新处理文档
- `DELETE /knowledge/documents/{doc_id}`：删除文档及向量
