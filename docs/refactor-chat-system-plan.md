# Chat 系统重构计划

> 记录日期：2026-05-13
> 背景：当前系统已跑通基本功能，但存在代码过度分层、意图识别僵化、性能极差（33 秒首字延迟）、管理功能缺失等问题。
> 目标：在保证部署链路不变的前提下，把核心聊天链路改造为生产级可维护、高性能、模块完整的系统。

---

## 一、用户意图（目标）

1. **代码可维护性**：像常规 FastAPI 项目一样易于理解和修改，不追求代码量少，但要求逻辑线性、跳转少、职责清晰。
2. **语义理解准确**：意图识别不再依赖复杂的 pattern + 向量相似度 + 阈值三级流水线，而是能真正理解用户问题的语义，并准确给出答案。
3. **性能可接受**：单用户请求的端到端延迟控制在 3-5 秒内（目前 33 秒），SSE 流式输出时首 token 要尽快到达前端。
4. **管理功能完整**：文档管理、对话管理、检索质量评估与迭代闭环要可用。

---

## 二、现状诊断（基于代码事实）

### 2.1 知识库规模

- 文档数量：**4 个文件**
- 总大小：**约 28KB**
- 路径：`backend/data/uploads/`

这是一个极小规模的知识库，但系统却配置了完整的"企业级"检索链路。

### 2.2 33 秒延迟的根因

一条 KNOWLEDGE_QUERY 的完整链路：

```
HTTP 路由
  → facade
    → stream_turn / json_turn
      → session_setup（会话准备）
        → run_resolve
          → resolve_intent
            → resolve_intent_pipeline
              → L0 exact match（快）
              → L1 pattern match（快）
              → L2 向量检索：embed_single + search（每次查询都执行）
              → L3 optional LLM 意图识别
            → _dispatch_intent
              → _handle_hybrid（串行：查表 → 检索 → LLM）
                → RetrievalService()  ← **每次 new 实例**
                  → hybrid_service（初始化 HybridRetrievalService）
                  → query_rewriter（初始化 QueryRewriter）
                  → reranker（初始化 CrossEncoderReranker，**加载模型**）
                  → result_filter_service
                → search_pipeline
                  → query rewrite（可选 LLM 调用）
                  → multi-query 扩展（可选 LLM 调用）
                  → hybrid 检索：embed → vector search + BM25 → RRF fusion（池 48-64）
                  → adaptive threshold（8 个配置参数）
                  → CrossEncoder rerank（加载模型 + 推理）
                  → result filter
          → build_rag_payload
            → build_rag_system_prompt
              → build_rag_snapshot（再调一次 RetrievalService.search）
        → llm_service.chat_completion_stream（LLM 生成）
```

**核心问题**：

- `RetrievalService()` 每次请求都 new 实例，lazy property 全部重新初始化
- `CrossEncoderReranker` 首次加载模型可能耗时 **10-20 秒**
- 对 28KB 文档启用了：hybrid、rerank、query rewrite、diversity、multi-query、adaptive threshold——**全部为负收益**
- `_handle_hybrid` 中结构化查询与 RAG 检索是**串行**的，没有并行化
- 意图识别的 L2 阶段每次查询都独立做 embedding + 搜索

### 2.3 代码结构问题

| 模块 | 文件数 | 问题 |
|------|--------|------|
| `services/core/rag/` | 14 个模块 | 服务于 28KB 文档，过度设计。hybrid、rerank、diversity、query_expansion、rewrite、signals、circuit_breaker 对当前规模均为负收益 |
| `services/domain/intent/` | 13 个模块 | 三级流水线 + 8 个阈值配置，维护痛苦。`_infer_stage_hint_from_query` 硬编码关键字匹配 |
| `services/domain/chat/turn/` | 10 个模块 | json_turn 和 stream_turn 重复实现 95% 逻辑 |
| 链路跳转 | 8-10 层 | facade → json/stream → session_setup → intent_router → resolve_intent → pipeline → _handle_* → RetrievalService → search_pipeline → ... → LLM |

### 2.4 与 FastAPI 惯用模式的偏离

- 没有使用 `Depends` 做依赖注入，到处是 `new` 实例和 `get_default_factory()`
- Service 不是应用启动时初始化的单例，而是请求级 lazy 创建
- prompt 硬编码在业务层（`_handle_hybrid` 内直接拼接）

---

## 三、改造原则

1. **保留外围，重写核心**：部署链路（SCF、小程序、向量库）、数据模型、API 路由、管理端接口不变。只改 `services/domain/chat/` 和 `services/core/rag/` 的核心链路。
2. **先修性能，再重构架构**：先通过配置和单例化把 33 秒降到 3 秒，让系统可用；再逐步压平代码结构。
3. **按规模设计**：28KB 文档不需要企业级检索链路。纯向量 top-5 足够。不要为"未来扩展"保留复杂抽象。
4. **文档即代码**：每步改造同步更新本文档和 `CLAUDE.md`。

---

## 四、分阶段改造方案

### Phase A：急救性能（立即执行，预计 1 天）

目标：把 33 秒降到 3-5 秒，不做架构变更。

#### A1. 关闭过度检索功能

在 `.env` 中关闭对 28KB 文档无用的功能：

```bash
RETRIEVAL_HYBRID_ENABLED=false
RETRIEVAL_RERANK_ENABLED=false
RETRIEVAL_QUERY_REWRITE_ENABLED=false
RETRIEVAL_DIVERSITY_ENABLED=false
MULTI_QUERY_ENABLED=false
```

#### A2. RetrievalService 改为全局单例

在 `main.py` lifespan 中初始化一次 `RetrievalService`，注入到 `ChatRuntimeDeps`，所有调用方共用。

#### A3. `_handle_hybrid` 并行化

结构化查询和 RAG 检索用 `asyncio.gather` 并行执行。

#### A4. 验证延迟

对比改造前后的 `rag_build_ms`、`llm_ms`、`turn_total` 日志。

---

### Phase B：压平意图识别（第 2-3 周）

目标：把 13 个模块的三级流水线替换为 1 个 LLM 调用，提升语义理解能力，降低维护成本。

#### B1. 设计新的意图分类 prompt

用一个结构化的 LLM prompt 替代 exact + pattern + vector + threshold：

```
你是湖南省统招专升本政策助手的意图识别模块。

用户输入：{user_text}
历史上下文：{history_summary}

请判断用户意图，从以下类型中选择：
- DATA_QUERY：需要查询具体数据（院校、专业、科目、时间等）
- KNOWLEDGE_QUERY：需要解释政策、流程、条件等
- HYBRID：既需要数据又需要政策解释

如果是 DATA_QUERY 或 HYBRID，提取以下槽位：
- query_type: schools / exam_subjects / schedule / zydk / competition_exemption
- 相关参数（如 school_name, major_name, year 等）

输出严格 JSON 格式：
{"intent": "...", "slots": {...}, "rag_query": "..."}
```

#### B2. 实现 `classify_intent()`

新建 `services/domain/intent/classify.py`，只有一个 async 函数：

```python
async def classify_intent(user_text: str, history_summary: str, llm_service) -> IntentResult
```

#### B3. 删除旧意图模块

在 `classify_intent()` 验证稳定后，删除：
- `services/domain/intent/pipeline.py`
- `services/domain/intent/examples.py`
- `services/domain/intent/exact_match.py`
- `services/domain/intent/patterns.py`
- `services/domain/intent/llm_backend.py`
- `services/domain/intent/llm_response_helpers.py`
- `services/domain/intent/merge_output.py`
- `services/domain/intent/slot_detection.py`（部分逻辑移入 classify prompt）
- `settings/intent_patterns.yaml`
- `settings/intent_examples.yaml`

保留：
- `services/domain/intent/types.py`（数据模型）
- `services/domain/intent/competition_exemption_slots.py`
- `services/domain/intent/exam_pending.py`
- `services/domain/structured/` 下的查表逻辑不变

---

### Phase C：压平 RAG 检索（第 3-4 周）

目标：把 14 个模块的 RAG 系统压缩为 3 个模块。

#### C1. 简化检索链路

`RetrievalService.search()` 简化为：

```python
async def search(self, query: str, top_k: int = 5) -> list[RetrievalResult]:
    query_vector = await self.embedding_provider.embed_single(query)
    results = await self.vector_store.search(query_vector, top_k=top_k)
    return [RetrievalResult(...) for r in results]
```

删除以下模块：
- `services/core/rag/hybrid.py`（HybridRetrievalService + RRF）
- `services/core/rag/reranker.py`（CrossEncoderReranker + SimpleReranker）
- `services/core/rag/diversity.py`（MMR）
- `services/core/rag/query_expansion.py`（multi-query）
- `services/core/rag/rewrite.py`（QueryRewriter）
- `services/core/rag/signals.py`（硬编码关键字判断）
- `services/core/rag/circuit_breaker.py`
- `services/core/rag/result_filter.py`（如无必要）

保留：
- `services/core/rag/retrieval.py`（简化后的门面）
- `services/core/rag/indexing.py`（文档入库）
- `services/core/rag/context_builder.py`（检索结果 → prompt 上下文）
- `services/core/rag/search_pipeline.py`（大幅简化后保留为编排函数）
- `services/core/rag/types.py`（数据模型）

#### C2. `_handle_hybrid` prompt 迁移

把 `intent_router.py` 中硬编码的 prompt 拼接逻辑移到 `config/prompts.py`：

```python
def build_hybrid_system_prompt(structured_summary: str, rag_snippets: list[str], query: str) -> str
```

---

### Phase D：统一 SSE/JSON 路径（第 4 周）

目标：消除 json_turn 和 stream_turn 的重复逻辑。

#### D1. 合并为单条链路

```python
async def run_turn(
    *,
    deps: ChatRuntimeDeps,
    session_id: str,
    message: str,
    user_id: str,
    client_request_id: str | None,
    stream: bool = False,
) -> dict | AsyncGenerator[str, None]:
    # 共用：会话准备、意图分类、信息收集
    # stream=True：yield SSE events
    # stream=False：return JSON dict
```

#### D2. 删除 `json_turn.py` 和 `stream_turn.py`

合并到 `services/domain/chat/turn.py`。

---

### Phase E：FastAPI 惯用化（第 5 周）

#### E1. 依赖注入

用 FastAPI `Depends` 替代全局工厂：

```python
async def chat(
    req: ChatRequest,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    retriever: Retriever = Depends(get_retriever),
):
    ...
```

#### E2. 移除 `get_default_factory()` 的隐式调用

所有 service 在 lifespan 中显式初始化，通过 `Depends` 注入到 handler。

---

### Phase F：管理端与评估闭环（第 6 周起，持续）

#### F1. 检索质量看板

记录每次对话的 `(query, retrieved_chunks, user_feedback)`。

#### F2. 意图命中率追踪

在 `classify_intent` 中记录分类结果，管理端可查看 miss 案例。

#### F3. Prompt A/B 测试

支持不同 prompt 版本的小流量对比。

#### F4. 对话管理

历史会话列表、消息回溯、会话删除。

---

## 五、验收标准

| 指标 | 当前 | 目标 | 验证方式 |
|------|------|------|----------|
| 首字延迟（SSE） | ~33s | < 5s | 前端计时 + 后端 `first_token_ms` 日志 |
| 端到端延迟（JSON） | ~33s | < 5s | 后端 `turn_total` 日志 |
| 意图识别准确率 | ~60%（主观） | > 85% | 人工标注 50 条测试用例 |
| 代码跳转层数 | 8-10 层 | 3-4 层 | 从 HTTP handler 到 LLM 的文件数 |
| 核心模块数（RAG） | 14 | 3-4 | `services/core/rag/` 下的文件数 |
| 核心模块数（意图） | 13 | 2-3 | `services/domain/intent/` 下的文件数 |

---

## 六、风险与回退策略

| 风险 | 影响 | 回退策略 |
|------|------|----------|
| LLM 意图分类成本高于旧方案 | 每次对话多一次 LLM 调用 | LLM 分类可缓存（相同 query 复用结果）；成本可控（用户量极少） |
| 纯向量检索准确率低于 hybrid | 知识库问答质量下降 | 28KB 文档的 hybrid 提升有限；如确实下降，可保留简化版 BM25 |
| 重构引入回归 bug | 已上线功能不可用 | 每阶段完成后跑通端到端测试；保留 git 分支可回退 |
| CrossEncoder rerank 删除后效果变差 | 检索结果排序不准 | 对 4 个文档，rerank 几乎无提升；如需要，可延迟加载轻量 reranker |

---

## 七、相关文档索引

- `CLAUDE.md` — 项目整体架构与约定
- `AGENTS.md` — 后端 Python 代码风格指南
- `ARCHITECTURE.md` — 详细架构图
- `docs/intent-system.md` — 旧意图系统文档（将被重构）
- `docs/rag-system.md` — 旧 RAG 系统文档（将被重构）
- `docs/chat-turn-orchestration.md` — 当前 turn 编排文档（将被重构）
