# 性能调优与成本控制

## 1. 聊天链路调优参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `LLM_MAX_TOKENS` | `1024` | 限制生成长度，降低长回答耗时 |
| `CHAT_HISTORY_LIMIT` | `6` | 仅保留最近对话轮次，控制 prompt token |
| `RAG_TOP_K` | `8` | 限制检索文档数量，减少上下文拼接 |
| `RAG_CONTEXT_MAX_LENGTH` | `2200` | 限制 RAG 上下文长度 |
| `LLM_TIMEOUT_SECONDS` | `60` | 单次LLM请求超时 |
| `LLM_RETRY_COUNT` | `1` | 短暂失败自动重试次数 |
| `CACHE_TTL_SECONDS` | `300` | 高频首轮问题缓存有效期 |

## 2. 缓存策略

```python
CACHE_STRATEGY = {
    # 会话缓存
    "session": {"ttl": 3600, "type": "redis"},

    # 热门问题缓存（预设常见问题）
    "hot_questions": {
        "ttl": 86400,
        "type": "redis",
        "questions": [
            "专升本报名时间",
            "专升本考试科目",
            "专升本录取率"
        ]
    },

    # 向量检索结果缓存（相同query）
    "vector_search": {"ttl": 300, "type": "redis"}
}
```

## 3. 成本控制

| 组件 | 免费额度 | 超出预估 |
|------|----------|----------|
| 云函数调用 | 100万次/月 | 0.02元/万次 |
| 混元API | 有免费试用额度 | 按token计费 |
| VectorDB | 有免费额度 | 按容量和查询计费 |
| Redis | 有免费额度 | 按规格计费 |
