# 后端说明（入门）

专升本政策问答服务：FastAPI + 关系库会话 + 可选向量检索（RAG）+ 省考结构化查表。完整架构见仓库根目录 [ARCHITECTURE.md](../ARCHITECTURE.md) 第 4 章。

**若本文件中的目录树与仓库不一致，以 `backend/services/` 下实际文件为准。**

## 环境与运行

- Python 虚拟环境：与 `miniProgram/` 同级推荐使用项目根目录 `.venv/`；依赖安装：`pip install -r backend/requirements-local.txt`（工作目录可为仓库根或 `backend/`，路径按你本地调整）。
- 本地启动：**约定在仓库根目录**执行（与 `.env.example` 中 `./data/` 等路径一致）：`uvicorn main:app --reload --app-dir backend`。若改为在 `backend/` 目录下启动，须把 `.env` 里 `DATABASE_URL`、`KNOWLEDGE_UPLOAD_DIR` 等改为 `../data/...`。
- 环境变量示例：[.env.example](.env.example)。
- 腾讯云 Web 函数与生产部署：[docs/tencent-cloud-deployment.md](docs/tencent-cloud-deployment.md)。
- 代码风格与 CI：根目录 [pyproject.toml](../pyproject.toml)（Ruff E/F）；可选 [requirements-dev.txt](requirements-dev.txt)（mypy 等）；启用 GitHub Actions 时见 [.github/workflows/backend-ci.yml](../.github/workflows/backend-ci.yml)。

## 推荐阅读顺序（约 15 分钟跟完主链）

1. [main.py](main.py) — 加载环境、日志后 `create_app()`。
2. [api/application.py](api/application.py) — 路由、生命周期、中间件；lifespan 内 `_build_chat_runtime_deps()` → `app.state.chat_runtime_deps`。
3. [api/deps.py](api/deps.py) — `ChatRuntimeDepsDep`（`Depends(get_chat_runtime_deps)`）。
4. [api/routes/chat.py](api/routes/chat.py) — 路由注入依赖并调用模块级 `execute_json_turn` / `execute_stream_turn`（无 Handler 类）。
5. [services/domain/chat/facade.py](services/domain/chat/facade.py) — `execute_json_turn` / `execute_stream_turn`：校验入参，委托 `json_turn` / `stream_turn`。
6. [services/domain/chat/turn/json_turn.py](services/domain/chat/turn/json_turn.py) — `POST /chat`：prelude → resolve → execute → persist（单库事务）。
7. [services/domain/chat/turn/stream_turn.py](services/domain/chat/turn/stream_turn.py) — `POST /chat/stream`：短事务 prelude+resolve → 释放连接 → 流式生成 → 第二次事务落库。
8. [services/domain/chat/turn/session_setup.py](services/domain/chat/turn/session_setup.py) — prelude（会话、幂等、写 user）。
9. [services/domain/chat/turn/intent_router.py](services/domain/chat/turn/intent_router.py) — `run_resolve` / `execute_ai_completion`（意图与三分支）。
10. 执行细节见 [services/domain/chat/turn/execute/](services/domain/chat/turn/execute/) 与 [rag_prompt_builder.py](services/domain/chat/turn/rag_prompt_builder.py)、[ai_completion.py](services/domain/chat/turn/ai_completion.py)。

进一步：意图识别见 [services/domain/intent/](services/domain/intent/)（`resolve.py` 为统一入口，`pipeline.py` 为 L1+L2 流水线，`llm_backend.py` 为 L3 JSON 意图模型，`slot_detection.py` 为缺槽检测注册表）；完整说明见 [backend/docs/intent-system.md](docs/intent-system.md)。检索实现以 [services/core/rag/](services/core/rag/) 与 [services/knowledge/service.py](services/knowledge/service.py) 为准。知识服务门面在 [services/knowledge/service.py](services/knowledge/service.py)，摘录/预算/重排/过滤等同包实现为 `excerpt.py`、`budget.py`、`reorder.py`、`chunk_filter.py`、`text_strip.py`（总览见根目录 [ARCHITECTURE.md](../ARCHITECTURE.md) 第 4 章）。

## RAG 在本项目里的一句话

从知识库**检索相关文本块** → **拼进系统/用户 prompt** → 调用**主 LLM**生成回复；响应里的 **`sources`** 来自检索块的标题/片段等元数据，无命中时可为空列表。

## 术语表（迷你）

| 术语 | 含义（本项目） |
|------|----------------|
| **chunk** | 索引与检索的最小文本单元（切块后写入向量库并带 metadata）。 |
| **embedding** | 将文本变为向量，用于相似度检索；实现见 `services/core/embedding/`。 |
| **vector store** | 存向量与元数据的存储抽象；实现见 `services/infra/vector/`（`VECTOR_PROVIDER` 等见配置）。 |
| **Chroma** | 本地进程内向量库路径；稀疏侧可走进程内 BM25（`bm25_index`）。 |
| **Milvus / Zilliz** | 云端向量库路径；稀疏检索可走服务端 BM25 等能力。 |
| **混合检索 + RRF** | 稠密向量检索与 BM25 稀疏检索结果用 Reciprocal Rank Fusion 合并，见 `HybridRetrievalService`。 |
| **`build_rag_snapshot`** | 模块级函数：经 `KnowledgeService` 一次拉取检索结果、拼上下文、`sources` 与可用性判定；供 `rag_prompt_builder` 使用（`services/core/rag/context_builder.py`）。 |
| **`search_for_rag`** | `KnowledgeService` 侧面向「要拿去喂 LLM」的检索入口（经 `services/core/rag/retrieval.py` 等）。 |

## 领域词指针（非通用 RAG）

- **zsb**：省考专升本结构化数据与查表能力（`services/domain/zsb/`、`repositories/zsb_data_repo.py`）。
- **pending / `dialog_state`**：查表缺槽时的挂起状态，见 ARCHITECTURE **4.2.2.1** 与对话路由说明。
- **意图识别**（与主答 RAG 分离）：`services/domain/intent/`（`resolve.py` 为统一入口，`pipeline.py` 为 L1+L2 流水线，`llm_backend.py` 为 L3 JSON 意图模型，`slot_detection.py` 为缺槽检测注册表），完整说明见 [backend/docs/intent-system.md](docs/intent-system.md)。范例与 YAML 配置以仓库内 `backend/settings/` 与相关模块为准。

## 单轮请求主链（简图）

非流式 `POST /chat`：`json_turn` 在**同一** DB 会话内完成 prelude → resolve →（若未 `handled`）execute → persist。流式 `POST /chat/stream`：`stream_turn` 在**第一次**短事务内完成 prelude → resolve，关闭连接后再流式生成，最后用**第二次**短事务 persist。

```mermaid
flowchart TD
  http[POST_chat_or_stream]
  deps[ChatRuntimeDeps_from_app_state]
  facade[chat_facade]
  jsonp[json_turn]
  streamp[stream_turn]
  prelude[session_setup]
  resolve[intent_router.run_resolve]
  exec[execute_ai_completion_or_stream]
  persist[persist_assistant]
  http --> deps --> facade
  facade --> jsonp
  facade --> streamp
  jsonp --> prelude --> resolve --> exec --> persist
  streamp --> prelude --> resolve
  resolve --> exec
```

## 可执行文档（测试当读本）

从外到内阅读时可配合断点或以下测试：

- [tests/test_chat_turn_service_contract.py](tests/test_chat_turn_service_contract.py)
- [tests/test_hybrid_retrieval.py](tests/test_hybrid_retrieval.py)
- [tests/test_chat_handler_exam_pending_flow.py](tests/test_chat_handler_exam_pending_flow.py)

脚本与同步：[scripts/README.md](scripts/README.md)。
