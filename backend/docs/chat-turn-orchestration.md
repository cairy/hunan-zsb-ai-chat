# 聊天单轮编排

本文档描述 `POST /chat` 与 `POST /chat/stream` 的单轮请求在服务端如何被处理。若需了解意图识别细节，见 [`intent-system.md`](intent-system.md)。

## 1. 概述

编排层的职责是把一次 HTTP 请求拆成有序阶段，管理好事务边界、幂等、日志与错误处理。

```
POST /chat
   │
   ▼
facade.execute_json_turn / execute_stream_turn（校验入参，委托）
   │
   ▼
json_turn.run_json_turn ──→ 单 DB 会话内完成全部阶段
   │
   ├── session_setup.run_user_turn_prelude
   │      ├── 解析/创建 Session
   │      ├── 幂等检查（client_request_id）
   │      └── 写 user 消息行
   │
   ├── intent_router.run_resolve
   │      ├── 构建 IntentContext（从 SessionModel.meta 读取上轮意图）
   │      ├── resolve_intent（三级流水线，见 intent-system.md）
   │      └── 按 IntentType 分派
   │
   ├── execute_ai_completion（仅 KNOWLEDGE_QUERY 且 handled=False 时）
   │      └── RAG 检索 + LLM 生成
   │
   └── persist
          └── 写 assistant 消息行
```

---

## 2. JSON 路径：`json_turn.py`

文件：[`services/domain/chat/turn/json_turn.py`](../../services/domain/chat/turn/json_turn.py)

四阶段在**同一 DB 会话**内完成：

1. **prelude**（`session_setup`）：会话解析 → 幂等回放/写 user 行
2. **resolve**（`intent_router.run_resolve`）：意图识别 + 分派
3. **execute**（可选）：若 `handled=False`（KNOWLEDGE_QUERY），调用 `execute_ai_completion` 做 RAG + LLM
4. **persist**：写 assistant 消息行并提交事务

**幂等锁**：相同 `(user_id, session_id, client_request_id)` 的并发 JSON 请求在进程内串行化（`asyncio.Lock`），防止双写导致的 `IntegrityError`。

---

## 3. SSE 路径：`stream_turn.py`

文件：[`services/domain/chat/turn/stream_turn.py`](../../services/domain/chat/turn/stream_turn.py)

流式接口分**两个事务**：

1. **第一次短事务**：prelude + resolve
   - resolve 后立即释放 DB 连接
   - SSE `start` 事件返回（当前**不携带** `dialog_state`）
2. **流式生成**：在已释放的连接上，通过 `get_ai_response` 流式输出 LLM 结果
3. **第二次短事务**：persist 落库

这种设计允许长耗时的 LLM 生成不占用数据库连接。

---

## 4. Prelude：`session_setup.py`

文件：[`services/domain/chat/turn/session_setup.py`](../../services/domain/chat/turn/session_setup.py)

输入：`session_id`（可为空）、`user_id`、`message`、`client_request_id`
输出：`PreludeResult`，包含：
- `session_id`：有效会话 ID（可能新建）
- `session_replaced`：是否替换了客户端传入的失效 ID
- `idempotent_replay`：若命中幂等，返回缓存的上轮 assistant 消息
- `stream_error` / `chat_error`：前置错误

**历史压缩**：`_compress_history` 将会话消息列表压缩为文本摘要，供 `IntentContext` 使用。

---

## 5. 意图路由：`intent_router.py`

文件：[`services/domain/chat/turn/intent_router.py`](../../services/domain/chat/turn/intent_router.py)

### 5.1 `run_resolve`

1. 从 `SessionModel.meta` 读取 `last_recognized_intent`，构建 `IntentContext`
2. 调用 `resolve_intent(user_text, context, intent_backend)`
3. 按 `IntentResult.type` 分派到对应 handler

### 5.2 三分支处理

| 分支 | 处理 | 返回 |
|------|------|------|
| **DATA_QUERY** | `execute_structured_single` 并行查表 → `format_structured_results` | `handled=True`，直接返回答案 |
| **KNOWLEDGE_QUERY** | 返回 `handled=False` | 由编排层调 `execute_ai_completion` |
| **HYBRID** | 并行查表 + `execute_rag_with_merge` | `handled=True`，返回合并后的答案 |

**DATA_QUERY 查无数据**：直接告知"未找到"，**不回落 RAG**。

**缺槽**：`IntentResult.needs_fill=True` 时，返回补槽引导话术，`handled=True`。

---

## 6. 执行层：`execute/` 子目录

| 文件 | 职责 |
|------|------|
| [`structured.py`](../../services/domain/chat/turn/execute/structured.py) | 结构化查表：`execute_structured_single` 调用 `dispatcher.dispatch()` |
| [`rag.py`](../../services/domain/chat/turn/execute/rag.py) | RAG 执行：`execute_rag_single` 检索+生成；`execute_rag_with_merge` 合并 HYBRID 结果 |
| [`formatter.py`](../../services/domain/chat/turn/execute/formatter.py) | 结构化结果格式化：多结果拼接、未找到处理 |

---

## 7. 辅助模块

| 文件 | 职责 |
|------|------|
| [`ai_completion.py`](../../services/domain/chat/turn/ai_completion.py) | `get_ai_response`：RAG prompt 组装 → LLM 调用 → 答案后处理 |
| [`rag_prompt_builder.py`](../../services/domain/chat/turn/rag_prompt_builder.py) | 系统 prompt + 检索上下文 + 用户输入拼接 |
| [`answer_cache.py`](../../services/domain/chat/turn/answer_cache.py) | 答案缓存（按 session+message hash） |
| [`_turn_helpers.py`](../../services/domain/chat/turn/_turn_helpers.py) | `bind_chat_trace`、`log_chat_phase`、持久化辅助 |

---

## 8. 开发者速查

| 符号 | 作用 |
|------|------|
| `run_json_turn` / `run_stream_turn` | JSON 与 SSE 编排入口 |
| `run_resolve` | 单轮决策：resolve_intent → 三分支 |
| `execute_ai_completion` | RAG + LLM 生成（KNOWLEDGE_QUERY 路径） |
| `execute_rag_single` / `execute_rag_with_merge` | RAG 执行与 HYBRID 合并 |
| `execute_structured_single` | 结构化查表（DATA_QUERY 路径） |
| `format_structured_results` | 多结果规则拼接 |
