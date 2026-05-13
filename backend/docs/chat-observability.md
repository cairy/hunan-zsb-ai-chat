# 聊天链路可观测性（日志）

## 目标

在 stdout JSON 日志中，用 **`request_id` + `trace_session_id` + `trace_crid`** 把同一次 HTTP 请求内的多行日志串起来，并对单轮聊天打出 **分阶段耗时**，便于定位慢点与幂等问题。

## 字段说明（每行 JSON 常见键）

| 键 | 来源 | 含义 |
|---|---|---|
| `request_id` | `RequestIdMiddleware` / `logging_config.request_id_var` | HTTP 请求级 ID，响应头 `X-Request-ID` 一致 |
| `trace_session_id` | `bind_chat_trace` → `chat_session_id_var` | 当前编排内的会话 ID（编排开始后写入） |
| `trace_crid` | `bind_chat_trace` → `chat_client_request_id_var` | 客户端幂等键 `client_request_id`（截断至 128 字符） |
| `chat_event` | 阶段日志 | `phase` 表示一条阶段打点；非打点行为 `-` |
| `chat_metric_phase` | 阶段名 | 如 `prelude`、`resolve`、`execute_answer`、`persist`、`rag_build_payload`、`llm_stream`、`sse_turn_total` |
| `phase_elapsed_ms` | 耗时 | 该阶段 wall clock 毫秒；非打点行为 `-1` |
| `chat_ctx` | 附加 JSON | 该阶段的扁平维度（如 `handled`、`use_rag`），序列化字符串 |

## 代码入口

- 日志与 Filter：`backend/logging_config.py`
- 绑定与打点：`backend/services/domain/chat/turn/_turn_helpers.py`（`bind_chat_trace`、`log_chat_phase`）
- JSON 单轮编排：`backend/services/domain/chat/turn/json_turn.py`（`run_json_turn`）
- SSE：`backend/services/domain/chat/turn/stream_turn.py`（`run_stream_turn`；`turn_total` 在 resolve 结束时可带 `path=stream_resolve`）

整体排期与下一项优先级见 `backend/docs/backend-optimization-status.md`。

## 排查示例

1. 从网关或客户端取某次请求的 `X-Request-ID`。
2. 在日志中过滤 `request_id=<该值>`。
3. 按时间排序查看 `chat_metric_phase` 序列与 `phase_elapsed_ms`，对比 `turn_total` / `sse_turn_total` 与 `rag_build_payload`、`llm_stream` 占比。

## 与错误码契约的关系

HTTP 错误体仍为 `{code, message}`，见 `backend/docs/error-code-contract.md`。日志侧用 `request_id` 将「成功路径的阶段日志」与「异常处理日志」对齐即可。

## DEBUG 下的补充日志

在 `DEBUG=true` 时，以下 logger 会输出更细的 RAG/AI 组装信息（仍为 JSON 行，并带上 `trace_*` 维度）：

- `chat.ai`：`backend/services/domain/chat/turn/ai_completion.py`（缓存命中、RAG 命中摘要、非流式 rag+llm 分段耗时）
- `chat.rag_prompt`：`backend/services/domain/chat/turn/rag_prompt_builder.py`（检索统计、可用上下文判定）
- `retrieval.pipeline`：`backend/services/core/rag/search_pipeline.py`（`DEBUG=true` 时 `logger.debug`：`wall_ms`、`rewrite_ms`、`core_search_ms`、`threshold_ms`、`rerank_ms`、`result_filter_ms` 及各阶段条数）；混合检索时另含 `hybrid_embed_ms` / `hybrid_vector_ms` / `hybrid_bm25_ms` / `hybrid_rrf_ms`（由 `HybridRetrievalService.search` 写入，早退未走 RRF 时 `hybrid_rrf_ms` 为 0）。

## 终端输出格式

`logging_config.py` 根据 `ENVIRONMENT` 自动切换：

| 环境 | 格式 | 说明 |
|---|---|---|
| `development` | ANSI 彩色单行文本 | `_ColorFormatter` 给不同级别上色（INFO 绿、WARNING 黄、ERROR 红等），终端直接可读 |
| `production` | 单行 JSON | `pythonjsonlogger.json.JsonFormatter`，便于日志采集与检索 |

开发环境彩色格式示例：
```
14:32:10 [INFO] main: 使用 SQLite 数据库持久化
14:32:15 [INFO] chat.trace: chat.phase=resolve 意图命中 rid=abc sid=s1 crid=c1 ms=2726
```

## 第三方库降噪

`openai._base_client`、`httpcore`、`httpx` 等库的 `DEBUG` 日志会把每个 TCP 握手、TLS 连接、完整 prompt JSON 都打印出来，单次请求可刷屏十几行。`logging_config.py` 在 `setup_logging` 中统一将其级别提升到 `INFO`：

```python
for noisy in ("openai._base_client", "httpcore", "httpcore.connection",
              "httpcore.http11", "httpcore.http2", "httpx"):
    logging.getLogger(noisy).setLevel(logging.INFO)
```

## `chat.phase` 日志格式约定

`log_chat_phase` 消息固定为 **阶段名 + 中文任务/结果**，`_ColorFormatter` 再追加 `rid`、`sid`、`crid`、`ms`：

```
chat.phase=<phase> <中文detail> rid=... sid=... crid=... ms=...
```

`detail` 由调用方传入，描述本阶段做了什么或结果如何，使终端一眼可读。

### Phase 枚举

| phase | 中文 detail | 出现位置 | 说明 |
|---|---|---|---|
| `prelude` | 会话准备 | json_turn / stream_turn | 获取/创建 session、幂等检查、消息落库 |
| `short_circuit` | 幂等缓存命中 | json_turn / stream_turn | 命中缓存，直接返回历史答案 |
| `abort` | 流式错误 / 聊天错误 / 会话不存在 | json_turn / stream_turn | 提前终止，具体原因由 `reason` 字段区分 |
| `resolve` | 意图命中 / 意图未命中 | json_turn / stream_turn | 意图识别与路由；detail 根据 `handled` 动态决定 |
| `intent_only` | 意图直接应答 | json_turn | 意图分支直接处理（如查表命中），未走主 LLM |
| `execute_answer` | 大模型生成 | json_turn | 主 LLM 非流式生成答案 |
| `persist` | 消息落库 | json_turn | assistant 消息写入数据库 |
| `turn_total` | 整轮完成 | json_turn | 整轮总耗时，`path=json` |
| `sse_short_circuit` | SSE 幂等缓存 | stream_turn | SSE 流式路径命中幂等缓存 |
| `sse_intent_only` | SSE 意图直接应答 | stream_turn | SSE 流式路径意图直接应答 |
| `rag_build_payload` | RAG 检索 | stream_turn | 知识库检索与上下文组装 |
| `llm_stream` | LLM 流式生成 | stream_turn | 流式 LLM 生成耗时 |
| `sse_persist` | SSE 消息落库 | stream_turn | SSE 流结束后 assistant 消息落库 |
| `sse_turn_total` | SSE 整轮完成 | stream_turn | SSE 流式整轮总耗时 |

### 独立配置

- `DATABASE_ECHO`（`backend/config/typed_settings.py`）：控制 SQLAlchemy 是否输出原始 SQL，默认 `false`，与 `DEBUG` 解耦，避免开发时终端被 SQL 刷屏。需要排查 SQL 时单独打开即可。
