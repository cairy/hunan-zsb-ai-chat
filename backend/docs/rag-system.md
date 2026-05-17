# RAG 检索系统

本文档描述知识库检索与 RAG 上下文组装的实现。若需了解聊天编排如何使用 RAG，见 [`chat-turn-orchestration.md`](chat-turn-orchestration.md)。

## 1. 概述

RAG（检索增强生成）在本项目中的流程（Phase C 已简化）：

```
用户 query
   │
   ▼
向量化 (Embedding)
   │
   ▼
向量库搜索 (Dense, COSINE)
   │
   ▼
结果过滤 (空内容过滤)
   │
   ▼
上下文组装 (build_rag_snapshot)
   │
   ▼
拼入 LLM prompt → 生成回复
```

---

## 2. 检索流水线

文件：[`services/core/rag/search_pipeline.py`](../../services/core/rag/search_pipeline.py)

`SearchPipeline` 是检索的主入口，当前已简化为纯向量检索以降低延迟：

1. **向量化**：调用配置的 `EmbeddingProvider`
2. **核心检索**：执行 `vector_store.search`，请求 `top_k * 2` 条候选以抵消后续过滤
3. **内容过滤**：剔除长度小于 10 字符的空内容 chunk（标题行除外）
4. **结果截断**：取前 `top_k` 条作为最终结果

> **注意**：原有的查询改写、混合检索（BM25）、重排（Cross-Encoder）逻辑已暂时下线，代码保留在相关模块中供后续扩展。

`DEBUG=true` 时，`retrieval.pipeline` logger 输出单行 JSON，含检索耗时与结果条数。

---

## 3. 混合检索 (已下线)

文件：[`services/core/rag/hybrid_retrieval.py`](../../services/core/rag/hybrid_retrieval.py)

原有 `HybridRetrievalService` 支持向量与 BM25 的 RRF 融合。当前版本已默认关闭，由 `search_pipeline` 直接调用向量库。

---

## 4. 上下文组装

文件：[`services/core/rag/context_builder.py`](../../services/core/rag/context_builder.py)

`build_rag_snapshot` 对上层收口：
- 接收检索结果列表
- 按 `source_url` + `chunk_index` 去重
- 按章节（section）分组合并，子章节自动继承父标题
- 拼装 `context_text`（带引用标记 `[1]`, `[2]`...）
- 输出 `sources`（含标题、URL、片段等元数据）
- 判定 `has_sufficient_context`（上下文是否足够回答）

输出类型：`RagContextSnapshot`，供 `rag_prompt_builder.py` 使用。

---

## 5. 查询改写 (已下线)

文件：[`services/core/rag/rewrite.py`](../../services/core/rag/rewrite.py)

原支持对口语化 query 做 LLM 改写。当前为降低延迟已跳过此阶段。

---

## 6. 重排 (已下线)

文件：[`services/core/rag/reranker.py`](../../services/core/rag/reranker.py)

原支持使用 Cross-Encoder 对初筛结果做精排。当前已跳过。

---

## 7. 结果过滤 (已简化)

文件：[`services/core/rag/result_filter.py`](../../services/core/rag/result_filter.py)

原有 `ResultFilterService` 负责复杂的 chunk 级后处理。当前主要过滤逻辑已内联至 `search_pipeline`。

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

---

## 10. 信号与查询判定 (已下线)

文件：[`services/core/rag/signals.py`](../../services/core/rag/signals.py)

原有查询信号判定用于动态调整检索策略。当前采用统一检索策略，该模块暂不使用。

---

## 11. 文件索引

`services/core/rag/` 目录：

| 文件 | 职责 |
|------|------|
| `search_pipeline.py` | 检索流水线编排：向量化→检索→过滤 |
| `indexing.py` | 文档索引流水线，支持 `SectionAwareChunker` |
| `retrieval.py` | `RetrievalService`：核心检索；`get_vector_store_stats` / `reset_vector_store`：统计与重置 |
| `context_builder.py` | `build_rag_snapshot`：上下文组装与 sources 生成 |
| `circuit_breaker.py` | 检索链路熔断器 |
| `hybrid_retrieval.py` | (已下线) 混合检索 |
| `rewrite.py` | (已下线) 查询改写 |
| `reranker.py` | (已下线) Cross-Encoder 精排 |
| `result_filter.py` | (已简化) 结果过滤 |
| `signals.py` | (已下线) 查询信号判定 |
| `exam_chunks.py` | (已下线) 考试科目 chunk 处理 |
