# RAG 检索系统

本文档描述知识库检索与 RAG 上下文组装的实现。若需了解聊天编排如何使用 RAG，见 [`chat-turn-orchestration.md`](chat-turn-orchestration.md)。

## 1. 概述

RAG（检索增强生成）在本项目中的流程：

```
用户 query
   │
   ▼
查询改写（可选）
   │
   ▼
混合检索（稠密向量 + BM25）→ RRF 合并
   │
   ▼
重排（可选 Cross-Encoder）
   │
   ▼
结果过滤 + chunk 级后处理
   │
   ▼
上下文组装（build_rag_snapshot）
   │
   ▼
拼入 LLM prompt → 生成回复
```

---

## 2. 检索流水线

文件：[`services/core/rag/search_pipeline.py`](../../services/core/rag/search_pipeline.py)

`SearchPipeline` 是检索的主入口，按配置编排各子阶段：

1. **查询改写**（`rewrite`）：对口语化 query 做 LLM 改写，提升检索命中率
2. **核心检索**：根据配置走稠密向量、BM25 稀疏、或混合检索
3. **阈值过滤**：按分数 cutoff 剔除低质结果
4. **重排**（`reranker`）：Cross-Encoder 精排
5. **结果过滤**（`result_filter`）：chunk 级合并、去重、预算控制

`DEBUG=true` 时，`retrieval.pipeline` logger 输出单行 JSON，含各阶段耗时（`wall_ms`、`rewrite_ms`、`core_search_ms` 等）与条数。

---

## 3. 混合检索

文件：[`services/core/rag/hybrid_retrieval.py`](../../services/core/rag/hybrid_retrieval.py)

`HybridRetrievalService` 同时执行：
- **稠密向量检索**：经 `EmbeddingProvider` 嵌入后查向量库
- **BM25 稀疏检索**：本地（Chroma 路径）或云端（Milvus/Zilliz 服务端能力）

两者结果用 **RRF（Reciprocal Rank Fusion）** 合并：
```
score = Σ 1 / (k + rank_i)
```

`DEBUG=true` 时输出 `hybrid_embed_ms` / `hybrid_vector_ms` / `hybrid_bm25_ms` / `hybrid_rrf_ms` 子阶段耗时。

---

## 4. 上下文组装

文件：[`services/core/rag/context_builder.py`](../../services/core/rag/context_builder.py)

`build_rag_snapshot` 对上层收口：
- 接收检索结果列表
- 按 `source_url` + `chunk_index` 去重
- 拼装 `context_text`（带引用标记 `[1]`, `[2]`...）
- 输出 `sources`（含标题、URL、片段等元数据）
- 判定 `has_sufficient_context`（上下文是否足够回答）

输出类型：`RagContextSnapshot`，供 `rag_prompt_builder.py` 使用。

---

## 5. 查询改写

文件：[`services/core/rag/rewrite.py`](../../services/core/rag/rewrite.py)

在检索前对口语化/模糊的 query 做 LLM 改写，例如：
- 输入："我想知道那个免试的事情"
- 改写："湖南省专升本免试录取政策条件"

改写失败时安全 fallback 为原文，不阻塞检索。

---

## 6. 重排

文件：[`services/core/rag/reranker.py`](../../services/core/rag/reranker.py)

`RerankerService` 使用 Cross-Encoder 对初筛结果做精排：
- 输入：`query` + `List[Chunk]`
- 输出：`List[RerankedResult]`（含重排分数）

在 `async def` 内使用 `run_in_executor` 避免阻塞事件循环。

---

## 7. 结果过滤

文件：[`services/core/rag/result_filter.py`](../../services/core/rag/result_filter.py)

`ResultFilterService` 负责 chunk 级后处理：
- 按文档来源合并相邻 chunk
- 去重（同 source_url + 重叠内容）
- 预算控制（总 token 数限制）
- 分数阈值二次过滤

与 `core/postprocess/` 的字符串级清洗区分：这里是 chunk/文档级决策。

---

## 8. 熔断

文件：[`services/core/rag/circuit_breaker.py`](../../services/core/rag/circuit_breaker.py)

检索链路熔断器：
- 当连续失败次数超过阈值时，短时间内直接拒绝检索调用
- 避免级联拖垮上游（如向量库不可用、embedding 服务超时）
- 自动恢复：冷却期后放行少量探测请求

---

## 9. 知识服务门面

文件：[`services/knowledge/service.py`](../../services/knowledge/service.py)

`KnowledgeService` 是业务层与检索系统的唯一交互点：
- `search_for_rag(query)` → 返回 `RagContextSnapshot`（供 `rag_prompt_builder` 使用）
- `retrieve(query)` → 返回原始检索结果列表
- 不暴露底层 `RetrievalService` 句柄给业务层

同包子模块（v1.18 起无下划线前缀）：
- `excerpt.py`：资格/日程/考试科目摘录策略
- `budget.py`：上下文预算控制
- `reorder.py`：结果重排策略
- `chunk_filter.py`：chunk 过滤与可用性判定
- `text_strip.py`：文本清洗

---

## 10. 信号与查询判定

文件：[`services/core/rag/signals.py`](../../services/core/rag/signals.py)

查询信号判定（与 `knowledge/service.py` 配合使用）：
- 资格类/时间类 query 判定
- 考试科目 query 判定
- 这些信号影响检索策略（如是否启用混合检索、top_k 调整）

---

## 11. 文件索引

`services/core/rag/` 目录：

| 文件 | 职责 |
|------|------|
| `search_pipeline.py` | 检索流水线编排：改写→检索→阈值→重排→过滤 |
| `hybrid_retrieval.py` | 稠密向量 + BM25 + RRF 混合检索 |
| `retrieval.py` | `RetrievalService`：核心检索；`get_vector_store_stats` / `reset_vector_store`：统计与重置 |
| `context_builder.py` | `build_rag_snapshot`：上下文组装与 sources 生成 |
| `rewrite.py` | 查询改写 |
| `reranker.py` | Cross-Encoder 精排 |
| `result_filter.py` | chunk 级结果过滤与合并 |
| `circuit_breaker.py` | 检索链路熔断器 |
| `signals.py` | 查询类型信号判定 |
| `indexing.py` | 文档索引流水线 |
| `exam_chunks.py` | 考试科目 chunk 处理 |

`services/knowledge/` 目录：

| 文件 | 职责 |
|------|------|
| `service.py` | `KnowledgeService` 门面 |
| `excerpt.py` | 摘录策略 |
| `budget.py` | 上下文预算 |
| `reorder.py` | 重排策略 |
| `chunk_filter.py` | chunk 过滤 |
| `text_strip.py` | 文本清洗 |
| `documents_admin.py` | 文档管理 |
