# 意图识别系统

> 如果你不熟悉 RAG 混合系统的意图识别概念：可以把意图识别想象成"问题分类器"——它决定用户的问题应该去查数据库表格，还是去知识库做向量检索，或者两者都要。

## 1. 概述

意图识别系统负责把用户的自然语言输入归类为三种处理路径之一：

| 路径 | 说明 | 典型问题 |
|------|------|----------|
| **DATA_QUERY** | 查本地结构化表（院校、专业、日程等） | "中药学可以报考哪些本科专业？" |
| **KNOWLEDGE_QUERY** | 知识库 RAG 检索 + LLM 生成 | "免试政策需要什么条件？" |
| **HYBRID** | 同时查表 + RAG，结果合并后返回 | "湖南中医药大学的考试科目和报名要求是什么？" |

系统入口是 [`resolve_intent()`](../../services/domain/intent/resolve.py)，采用**四级流水线**（L0 精确哈希 → L1 正则 → L2 向量检索 → L3 LLM JSON）逐级提升理解精度，并在必要时退化为纯 RAG。

---

## 2. 核心类型

### 2.1 RecognizedIntent

```python
@dataclass
class RecognizedIntent:
    primary: str              # 查询类型标识，如 "zydk"/"exam_subjects"/"rag"
    slots: Dict[str, str]     # 已提取的槽位，如 {"zkzy_hint": "中药学"}
    confidence: float = 0.0   # 置信度 0~1
    raw_model_usage: Optional[Dict[str, int]] = None  # LLM token 用量
```

一个 `RecognizedIntent` 表示"系统识别出用户想干什么"。`primary` 决定走哪张表或哪个检索策略；`slots` 是查询参数（如院校名、专业名）。

### 2.2 IntentType

```python
class IntentType(Enum):
    DATA_QUERY = "data_query"         # 仅结构化查表
    KNOWLEDGE_QUERY = "knowledge_query"  # 仅 RAG
    HYBRID = "hybrid"                 # 查表 + RAG 并行
```

`IntentType` 是**编排层的分派依据**。`resolve_intent()` 返回的 `IntentResult.type` 决定 `intent_router` 进入哪个分支。

### 2.3 IntentResult

```python
@dataclass
class IntentResult:
    type: IntentType
    recognized: Optional[List[RecognizedIntent]] = None  # 结构化意图列表
    rag_query: Optional[str] = None      # 交给 RAG 的查询文本
    fill_prompt: Optional[str] = None    # 缺槽时的补槽引导话术
    missing_slots: Optional[List[str]] = None  # 缺失的槽位名
    confidence: float = 0.0
    usage: Dict[str, int] = field(default_factory=dict)
    rewrite_suggested: bool = False      # L2 低置信时建议改写
```

关键行为：
- `needs_fill`（property）：`fill_prompt` 不为空时表示需要补槽
- `rewrite_suggested=True`：L2 向量检索分数过低，提示上层可考虑改写用户 query 后重试

### 2.4 IntentContext

```python
@dataclass
class IntentContext:
    history_summary: str = ""          # 历史对话摘要
    last_intent: Optional[RecognizedIntent] = None  # 上轮识别出的意图
    last_user_text: str = ""           # 上轮用户输入原文
```

`IntentContext` 由聊天编排层（`intent_router.run_resolve`）从会话元数据中构建，用于**跨轮意图保持**（如补槽场景）。注意：它**不持久化**，仅在单轮内存中传递。

---

## 3. 四级意图流水线

流水线的目标是：用尽可能低的成本（L0 哈希 < L1 正则 < L2 向量 < L3 LLM）得到可信的 `RecognizedIntent`。

```
用户输入
   │
   ▼
┌─────────────┐     命中 ──→ RecognizedIntent（置信度=1.0）
│ L0 Exact    │                直接返回 DATA_QUERY
│   Match     │
└─────────────┘     未命中
   │
   ▼
┌─────────────┐     命中 ──→ RecognizedIntent（置信度=1.0）
│ L1 Pattern  │                直接返回 DATA_QUERY
│   Catalog   │
└─────────────┘     未命中
   │
   ▼
┌─────────────┐     高置信+足够间隔 ──→ 直接返回 DATA_QUERY
│ L2 Example  │     低置信 ──→ fallback RAG（KNOWLEDGE_QUERY）
│   Index     │     中置信 ──→ 进入 L3
└─────────────┘
   │
   ▼
┌─────────────┐     解析成功 ──→ DATA_QUERY / KNOWLEDGE_QUERY / HYBRID
│ L3 LLM JSON │     解析失败 ──→ fallback RAG
│   Backend   │
└─────────────┘
```

### 3.1 L0：ExactMatchIndex（精确哈希）

文件：[`services/domain/intent/exact_match.py`](../../services/domain/intent/exact_match.py)

**数据源**：[`config/app.py`](../../config/app.py) 中的 `QUICK_ACTIONS`（`primary` 非空条目）。前端通过 `GET /quick-actions` 拉取的快捷按钮文案，命中后直接短路 L1/L2/L3。

| 属性 | 说明 |
|------|------|
| 命中条件 | NFKC 标准化 + strip 后完全相等 |
| 置信度 | 1.0（确定性） |
| 延迟 | 微秒级 |

**标准化函数**：`normalize_for_exact_match()` —— `unicodedata.normalize("NFKC", text).strip()`，自动处理全角字母数字、全角空格。

**生命周期**：`get_exact_match_index()` 单例，首次调用时从内存 `QUICK_ACTIONS` 构建，被 `reset_intent_routing_caches_for_tests()` 在测试中重置。

### 3.2 L1：PatternCatalog（固定句式正则）

文件：[`services/domain/intent/patterns.py`](../../services/domain/intent/patterns.py)

从 [`intent_patterns.yaml`](../../settings/intent_patterns.yaml) 加载正则规则，命中即返回 `RecognizedIntent`（置信度固定为 1.0）。

规则格式（YAML）：

```yaml
patterns:
  - name: zydk_major_and_apply
    pattern: "(?P<zkzy_hint>.{1,80})可以报考哪些(本科)?专业"
    primary: zydk
    slots: {}
    slot_from_groups:
      zkzy_hint: zkzy_hint
```

- `pattern`：Python 正则，可含**命名捕获组**（`(?P<name>...)`）
- `slot_from_groups`：将捕获组名映射到槽位名，实现从用户输入中**自动提取参数**
- `must_not`：**黑词数组**，命中后若文本含任意黑词则跳过本条规则继续匹配下一条（降低误命中）
- `primary=rag` 的规则会被**跳过**（RAG 意图不需要正则匹配）

适用场景：句式模板化、关键词强信号的查询。不是"每种说法写一条规则"，而是用一条规则覆盖一个**句式族**（通过 `|` 和量词合并近义词）。

**FIRST-MATCH 顺序**：通用规则放后面，具体规则放前面——命中即停。

### 3.3 L2：IntentExampleIndex（范例向量检索）

文件：[`services/domain/intent/examples.py`](../../services/domain/intent/examples.py)

从 [`intent_examples.yaml`](../../settings/intent_examples.yaml) 加载范例，启动时批量嵌入为向量，在内存中建立**归一化向量矩阵**。

范例格式（YAML）：

```yaml
examples:
  - id: zydk_seed_major
    queries:
      - "种子生产与经营可以报考哪些专业"
      - "专科专业能报哪些本科专业"
    primary: zydk
    slots:
      zkzy_hint: ""
```

检索逻辑（余弦相似度）：
1. 对用户输入做嵌入 → 查询向量
2. 与内存中所有范例向量做点积（已归一化，点积=余弦相似度）
3. 取 top_k，计算 `margin = score1 - score2`

**判定策略**（基于 `INTENT_*` 配置）：

| 条件 | 结果 |
|------|------|
| `score1 >= HIGH_THRESHOLD` 且 `margin >= MIN_MARGIN` | **直接结构化**（返回 `structured_ready`） |
| `score1 < LOW_THRESHOLD` | **fallback RAG**（不浪费 LLM 调用） |
| 中置信 | 若 `INTENT_LLM_ENABLED` 且 `INTENT_LLM_AFTER_RETRIEVAL` → 进入 L3 |

`rewrite_suggested=True` 在 fallback RAG 时设置，提示上层可尝试改写 query 后重试。

### 3.4 L3：LlmJsonIntentBackend（JSON 意图 LLM）

文件：[`services/domain/intent/llm_backend.py`](../../services/domain/intent/llm_backend.py)

当 L2 判定为"中置信"且配置允许时，调用**小参数 LLM**（如混元轻量模型）输出 JSON 意图。

**支持的输出格式**：

单意图：
```json
{
  "primary": "zydk",
  "slots": {"zkzy_hint": "中药学"},
  "confidence": 0.95
}
```

多意图（同时涉及查表+知识问答时）：
```json
{
  "intents": [
    {"primary": "zydk", "slots": {"zkzy_hint": "中药学"}, "confidence": 0.9},
    {"primary": "rag", "slots": {"query": "湖南省专升本免试政策条件"}, "confidence": 0.85}
  ]
}
```

**RAG query 改写**：当 `primary=rag` 时，`slots.query` 可包含 LLM **改写后的检索文本**，用于提升向量检索命中率（如将口语化表达改写为标准政策术语）。

**容错与重试**：
- **JSON 格式重试**：当模型不支持 `response_format={"type": "json_object"}`（抛出 `BadRequestError`）时，系统会自动记录警告并**不带格式限制进行重试**，确保在不同模型间的兼容性。
- **解析兜底**：LLM 调用彻底失败或 JSON 解析失败时，安全退化为 `primary=rag`（KNOWLEDGE_QUERY），不抛异常给上层。

提示词定义在 [`services/domain/intent/prompts.py`](../../services/domain/intent/prompts.py) 的 `INTENT_JSON_SYSTEM`。

---

## 4. 意图解析入口：resolve_intent

文件：[`services/domain/intent/resolve.py`](../../services/domain/intent/resolve.py)

```python
async def resolve_intent(
    user_text: str,
    context: IntentContext,
    intent_backend: Optional[IntentUnderstandingBackend] = None,
) -> IntentResult:
```

执行流程：

1. **L0 + L1 + L2 流水线**：调用 `resolve_intent_pipeline(user_text)`
2. **fallback**：若 outcome 为 `fallback_rag` → 返回 `KNOWLEDGE_QUERY`
3. **直接命中**：若 outcome 为 `structured_ready` → 取 `RecognizedIntent`
4. **L3 LLM**：若 outcome 为 `need_llm` 且有 backend → 调用 `intent_backend.understand()`
   - 注入 `history_summary` 和 `last_intent_context` 作为上下文 hint
   - 注入 L2 检索到的 `intent_retrieval_hits` 作为 few-shot 参考
5. **多意图判定**：L3 返回多个意图时：
   - 若同时包含 data + rag → `IntentType.HYBRID`
   - `rag_query` 取自 rag 意图的 `slots.query` 或原始用户输入
6. **单意图处理**：
   - `primary=rag` → `KNOWLEDGE_QUERY`，`rag_query` 取 `slots.query` 或原文
   - `primary=data` → 进入**缺槽检测**
7. **缺槽检测**：调用 `detect_missing_slots(recognized)`
   - 有缺失 → 返回 `DATA_QUERY` + `fill_prompt` + `missing_slots`
   - 无缺 → 返回 `DATA_QUERY` + 完整的 `recognized`

---

## 5. 缺槽检测与补槽

文件：[`services/domain/intent/slot_detection.py`](../../services/domain/intent/slot_detection.py)

不同查询类型需要不同的必填参数。例如：
- `exam_subjects` 需要 `school` + `major`
- `zydk` 需要 `zkzy_hint`（专科专业名）
- `key_schedule` 不需要槽位

### 5.1 注册表机制

系统采用**注册表模式**，避免在核心逻辑中硬编码各 primary 的缺槽规则：

```python
# 简单 AND 逻辑：声明必需槽位
register_required_slots("zydk", {"zkzy_hint"})

# 复杂逻辑：注册专用检测函数
register_slot_detector("exam_subjects", detect_missing_exam_slots)

# 补槽话术 builder
register_fill_prompt_builder("exam_subjects", build_exam_fill_prompt)
```

**优先级**：专用 detector > 必需槽位 AND 逻辑 > 无缺槽。

### 5.2 示例：exam_subjects 的缺槽处理

文件：[`services/domain/intent/exam_pending.py`](../../services/domain/intent/exam_pending.py)

```python
def detect_missing_exam_slots(recognized: RecognizedIntent) -> List[str]:
    missing = []
    slots = recognized.slots or {}
    if not slots.get("university_code") and not slots.get("school"):
        missing.append("school")
    if not slots.get("enrollment_major_code") and not slots.get("major"):
        missing.append("major")
    return missing

def build_exam_fill_prompt(recognized, missing, user_text, context):
    # 结合上轮意图中的槽位信息，生成最精简的引导话术
    if "school" in missing and "major" in missing:
        return "请问您想查哪个院校的哪个专业？"
    # ...
```

**懒注册**：`exam_pending.py` 使用 `_ensure_registered()` 在模块导入时延迟注册，避免循环依赖。

**Dispatcher 入口的 name→code 解析**：意图层把 `school` / `major` 名字视为"槽位齐全"，不要求 `university_code` / `enrollment_major_code`。**[`structured/exam_subjects.resolve`](../../services/domain/structured/exam_subjects.py)** 在入口完成两阶段解析：(1) 院校先 `find_school_by_name_exact`，失败再 `find_schools_by_name_substring`，命中 1 条用其 code、≥2 条/0 条返回院校未唯一文案；(2) 专业取 `find_exam_majors_for_school(uc, major_substring)` 后优先精确等于命中，0 条 → not_found 文案、≥2 条 → 候选列表请用户选（超过阈值则提示"提供更精确的名字"）。

---

## 6. 多意图（HYBRID）处理

当用户问题**同时涉及可查表的事实和需要解释的政策**时，L3 LLM 可返回多意图：

```
用户："湖南中医药大学的考试科目和报名要求是什么？"
       │                    │              │
       │                    │              └─→ 政策知识问答（RAG）
       │                    └─→ 查表：exam_subjects
       └─→ 槽位：school=湖南中医药大学
```

L3 输出：
```json
{
  "intents": [
    {"primary": "exam_subjects", "slots": {"school": "湖南中医药大学"}},
    {"primary": "rag", "slots": {"query": "湖南中医药大学专升本报名要求"}}
  ]
}
```

`resolve_intent()` 将其组装为 `IntentResult(type=HYBRID, recognized=[...], rag_query=...)`。

编排层（`intent_router._handle_hybrid`）的处理：
1. 对每个 data 意图执行 `execute_structured_single`（查表）
2. 同时执行 `execute_rag_with_merge`（RAG 检索 + LLM 生成）
3. `merge_output` 将查表结果和 RAG 答案合并为单一回复

**注意**：HYBRID 路径中 data 意图也会执行缺槽检测，但**不阻塞**——即使槽位不完整，也会继续执行并交给 `merge_output` 处理不完整结果。

---

## 7. 配置

### 7.1 YAML 文件

| 文件 | 说明 |
|------|------|
| `backend/settings/intent_patterns.yaml` | 固定句式正则规则（L1） |
| `backend/settings/intent_examples.yaml` | 范例向量库（L2） |

### 7.2 环境变量

在 [`config/typed_settings.py`](../../config/typed_settings.py) 中定义：

| 变量 | 说明 |
|------|------|
| `INTENT_LLM_ENABLED` | 是否启用 L3 意图 LLM |
| `INTENT_LLM_AFTER_RETRIEVAL` | L2 中置信时是否进 L3 |
| `INTENT_LLM_MODEL` / `INTENT_LLM_TEMPERATURE` / ... | L3 LLM 参数 |
| `INTENT_RETRIEVAL_TOP_K` | L2 检索 top_k |
| `INTENT_RETRIEVAL_HIGH_THRESHOLD` | L2 直接结构化的高分阈值 |
| `INTENT_RETRIEVAL_LOW_THRESHOLD` | L2 fallback 的低分阈值 |
| `INTENT_RETRIEVAL_MIN_MARGIN` | L2 直接结构化的最小间隔 |

---

## 8. 规则书写规范

L1 规则不是"每种说法写一条"，而是用一条正则覆盖一个**句式族**。推荐三种模式：

### 模式 A：关键词 + 句尾问句锚定

适合 `key_schedule`、`enrollment_schools` 这类 wh-question，关键词本身即强信号。

```yaml
- name: schedule_when
  pattern: "(什么时候|何时|啥时候|哪天).{0,12}(报名|考试|出政策|公布|发布)"
  primary: key_schedule
  slots: {}
  slot_from_groups: {}
  must_not: []
```

### 模式 B：关键词共现 + 否定前缀 / must_not

适合 `exam_subjects` 等需要降低误命中的场景。

```yaml
- name: exam_subjects_strict
  pattern: "(?<![不无没未还]).{0,15}考试科目.{0,15}(是什么|有哪些|包括|怎么|如何|什么)"
  primary: exam_subjects
  slots: {}
  slot_from_groups: {}
  must_not: ["还没", "不知道", "没定", "未定"]
```

### 模式 C：疑问句格式约束

适合槽位提取场景（如 `zydk`）。

```yaml
- name: zydk_hint_apply
  pattern: "(?P<zkzy_hint>.{1,80})可以报考哪些(本科)?专业"
  primary: zydk
  slots: {}
  slot_from_groups:
    zkzy_hint: zkzy_hint
  must_not: []
```

**要点**：
- 用 `|` 合并近义词，用 `{0,N}` 控制间隔，不要拆成多条几乎一样的规则
- 通用规则放 yaml 后面，具体规则放前面（first-match）
- 每条规则提交时至少配 3 条正例 + 1 条反例

---

## 9. 信息密度判定（规则 vs 范例）

新 query 该进 L1（规则）还是 L2（范例）？用四问决策：

| 问题 | L1 条件 |
|------|------|
| 句式是否相对固定？变体 ≤ 3 种？ | 是 |
| 关键词是否强信号？误命中风险 ≤ 10%？ | 是 |
| 能否用 1 条正则（含 `\|`、量词）覆盖大多数变体？ | 是 |
| 是否需要确定性、可解释的命中？ | 是 |

四个都"是"→ L1。任一"否"→ L2。

**反例对比**：

```yaml
# 好的 L1（1 条覆盖族）
pattern: "(什么时候|何时|啥时候|哪天).{0,12}(报名|考试|出政策)"

# 坏的 L1（列举近义，该进 L2）
pattern: "什么时候报名"
pattern: "何时报名"
pattern: "哪天报名"
```

---

## 10. 扩充流程

收到新 query（来自日志/客服反馈）→ 按决策树处理：

1. **前端按钮文案** → 加进 `QUICK_ACTIONS` 并标注 `primary/slots`（走 L0）
2. **模板化**（四问全"是"）→ 加进 `intent_patterns.yaml`（走 L1）
3. **同义改写 / 口语化** → 加进 `intent_examples.yaml`（走 L2）
4. **歧义 / 多意图** → 视情况开启 L3（`INTENT_LLM_ENABLED=true`）

---

## 11. 规模上限与健康指标

| 指标 | 上限 | 信号 |
|------|------|------|
| L1 规则总数 | ≤ 30 条 | 超过则迁部分到 L2 |
| L2 范例 | 80–200 条（每类 20–50） | 阈值附近需调参 |
| L1 命中占比 | 50–70% | 过低说明规则不够；过高可能太宽 |
| 近义规则 | 差几个字的新规则 | 信号：该迁 L2 |

---

## 12. 与聊天编排的衔接

```
POST /chat
   │
   ▼
json_turn.run_json_turn
   │
   ├── session_setup（prelude：会话、幂等、写 user 行）
   │
   ├── intent_router.run_resolve
   │   │
   │   ├── 构建 IntentContext（从 SessionModel.meta 读取 last_recognized_intent）
   │   │
   │   ├── resolve_intent(user_text, context, intent_backend)
   │   │      │
   │   │      ├── L0 ExactMatchIndex
   │   │      ├── L1 PatternCatalog
   │   │      ├── L2 IntentExampleIndex
   │   │      └── L3 LlmJsonIntentBackend（若需）
   │   │
   │   └── 按 IntentType 分派：
   │       ├── DATA_QUERY → _handle_data_query → execute_structured_single
   │       ├── KNOWLEDGE_QUERY → _handle_knowledge_query → handled=False → execute_ai_completion
   │       └── HYBRID → _handle_hybrid → execute_structured_single + execute_rag_with_merge
   │
   └── persist（写 assistant 行）
```

会话元数据中持久化上轮意图：
- `SessionModel.meta["last_recognized_intent"]`：上轮的 `RecognizedIntent`，用于跨轮补槽

---

## 13. 文件索引

`services/domain/intent/` 目录：

| 文件 | 职责 |
|------|------|
| [`resolve.py`](../../services/domain/intent/resolve.py) | 统一入口 `resolve_intent()`；四级流水线编排 + 缺槽判断 |
| [`pipeline.py`](../../services/domain/intent/pipeline.py) | L0 + L1 + L2 流水线：`resolve_intent_pipeline()`；单例管理 |
| [`exact_match.py`](../../services/domain/intent/exact_match.py) | L0：`ExactMatchIndex`，`QUICK_ACTIONS` 精确哈希匹配 |
| [`llm_backend.py`](../../services/domain/intent/llm_backend.py) | L3 JSON 意图 LLM：`LlmJsonIntentBackend.understand()`；支持单/多意图解析 |
| [`slot_detection.py`](../../services/domain/intent/slot_detection.py) | 缺槽检测注册表：`SlotDetector` / `FillPromptBuilder` |
| [`exam_pending.py`](../../services/domain/intent/exam_pending.py) | `exam_subjects` 的专用缺槽检测与补槽话术（懒注册） |
| [`patterns.py`](../../services/domain/intent/patterns.py) | `PatternCatalog`：YAML 正则加载与匹配 |
| [`examples.py`](../../services/domain/intent/examples.py) | `IntentExampleIndex`：范例向量索引构建与检索 |
| [`prompts.py`](../../services/domain/intent/prompts.py) | `INTENT_JSON_SYSTEM` 提示词与 JSON 字段约定 |
| [`types.py`](../../services/domain/intent/types.py) | 领域类型：`IntentPipelineResult`、`IntentRoutingTrace`、`IntentUnderstandingBackend` |
| [`merge_output.py`](../../services/domain/intent/merge_output.py) | HYBRID 路径的查表结果与 RAG 答案合并逻辑 |

共享类型（`services/core/types.py`）：`IntentType`、`RecognizedIntent`、`IntentContext`、`IntentResult`、`QueryResult`。
