# Backend 错误码契约清单

## 目的

这份文档定义后端对外错误响应的稳定契约，避免重构后错误码与文案漂移。

统一响应结构：

```json
{"code": "ERROR_CODE", "message": "可读错误信息"}
```

## 统一处理入口

- 异常注册：`backend/api/exceptions.py` 的 `register_exception_handlers()`
- 服务层异常基类：`backend/services/errors.py` 的 `ServiceError`

## 核心错误码映射

| HTTP | code | 触发场景（示例） |
|---|---|---|
| 400 | `BAD_REQUEST` | 请求参数不合法、业务参数不满足约束 |
| 401 | `UNAUTHORIZED` | 鉴权失败 |
| 403 | `FORBIDDEN` | 权限不足 |
| 404 | `NOT_FOUND` | 资源不存在 |
| 404 | `SESSION_EXPIRED` | 会话失效或不存在 |
| 409 | `IDEMPOTENCY_CONFLICT` | 同一 `client_request_id` 对应不同消息 |
| 413 | `PAYLOAD_TOO_LARGE` | 上传体积超限 |
| 422 | `BAD_REQUEST` | FastAPI/Pydantic 请求体校验失败 |
| 500 | `CHAT_FAILED` | 聊天处理失败 |
| 500 | `SESSION_CREATE_FAILED` | 创建会话失败 |
| 500 | `MESSAGES_FAILED` | 获取消息失败 |
| 500 | `STATS_FAILED` | 获取统计失败 |
| 500 | `KNOWLEDGE_STATS_FAILED` | 获取知识库统计失败 |
| 500 | `INTERNAL_ERROR` | 未捕获异常（兜底） |

## 约束规则

- 路由层不再通过字符串匹配（如“包含不存在/过期”）判断错误类型。
- 新增业务异常必须继承 `ServiceError`，并显式声明 `code` 与 `status_code`。
- 500 兜底响应对外固定为 `INTERNAL_ERROR`，具体堆栈只写日志，不透给客户端。
- 任何接口错误结构必须保持 `{code, message}`，不得返回多套格式。

## 回归测试

- 契约测试：`backend/tests/test_error_code_contracts.py`
- 关键路由回归：`backend/tests/test_knowledge_admin_api.py`、`backend/tests/test_chat_turn_service_contract.py`

## 与可观测性日志的关联

错误响应与成功响应均可通过 **`X-Request-ID` / 日志字段 `request_id`** 对齐；聊天编排内还会注入 **`trace_session_id`、`trace_crid`** 与阶段打点，详见 `backend/docs/chat-observability.md`。
