"""应用层通用配置。"""

import os

# 结构化查表与 ZSB 展示（原 config.knowledge）
ZSB_DEFAULT_SELF_SERVICE_URL = os.environ.get(
    "ZSB_DEFAULT_SELF_SERVICE_URL", "https://zsb.hneao.cn/ks/"
)
STRUCTURED_QUERY_PROFILES_PATH = (
    os.environ.get("STRUCTURED_QUERY_PROFILES_PATH") or ""
).strip()

CHAT_HISTORY_LIMIT = int(os.environ.get('CHAT_HISTORY_LIMIT', '6'))
RAG_TOP_K = int(os.environ.get('RAG_TOP_K', '5'))
RAG_CONTEXT_MAX_LENGTH = int(os.environ.get('RAG_CONTEXT_MAX_LENGTH', '2200'))

CACHE_TTL_SECONDS = int(os.environ.get('CACHE_TTL_SECONDS', '300'))

# Prompt 预算：按字符粗算 token（偏保守，非 tiktoken 精确值）
CHAT_MAX_ESTIMATED_PROMPT_TOKENS = int(
    os.environ.get('CHAT_MAX_ESTIMATED_PROMPT_TOKENS', '7200')
)
TOKEN_ESTIMATE_CHARS_PER_TOKEN = float(
    os.environ.get('TOKEN_ESTIMATE_CHARS_PER_TOKEN', '2.3')
)
CHAT_MESSAGE_OVERHEAD_TOKENS = float(
    os.environ.get('CHAT_MESSAGE_OVERHEAD_TOKENS', '4')
)

# RAG 检索链连续失败后短时熔断，跳过向量检索
RAG_CIRCUIT_FAILURE_THRESHOLD = int(os.environ.get('RAG_CIRCUIT_FAILURE_THRESHOLD', '3'))
RAG_CIRCUIT_OPEN_SECONDS = int(os.environ.get('RAG_CIRCUIT_OPEN_SECONDS', '60'))

# 快捷语句配置（小程序仅通过 GET /quick-actions 拉取，勿在 miniProgram/pages/chat/chat.js 再维护一份）
# 设计要点：与知识库文档标题/章节用语、QueryRewriter 意图关键词对齐，便于向量+BM25 命中
# — 时间类含「关键日程」「阶段」以匹配日程总表与结构化数据文档
# — 「报名条件」默认只问普通轨「招生对象/应届资格」，勿与免试同句，减少检索与模型跨轨合并
# — 「免试计划」覆盖退役免试、竞赛免试、立功免试等全部专项，命中实施方案中专项条款
# — 「志愿填报」独立入口，命中《实施方案》"六、（二）志愿填报"章节
# — 「成绩查询」命中成绩公告与《实施方案》"九、评卷及公布成绩"章节
# — 考试科目保留「各招生专业考试科目」子串以触发考试科目意图与平台引导
QUICK_ACTIONS = [
    {
        'id': '1',
        'label': '关键日程',
        'query': '湖南省统招专升本关键日程安排，各阶段起止时间',
        'icon': '📅',
        'primary': 'key_schedule',
        'slots': {},
    },
    {
        'id': '2',
        'label': '报名条件',
        'query': '湖南省统招专升本《实施方案》规定的招生对象有哪些；普通高职专科应届毕业生报考条件是什么',
        'icon': '📝',
        'primary': None,
        'slots': {},
    },
    {
        'id': '3',
        'label': '免试计划',
        'query': '湖南省统招专升本免试计划（含退役大学生士兵免试、竞赛获奖学生免试、立功免试）的报考资格、报名材料与申请规定',
        'icon': '🔖',
        'primary': None,
        'slots': {},
    },
    {
        'id': '4',
        'label': '志愿填报',
        'query': '湖南省统招专升本志愿填报规则、志愿设置、首次志愿与征集志愿的填报要求',
        'icon': '🎯',
        'primary': None,
        'slots': {},
    },
    {
        'id': '5',
        'label': '考试科目',
        'query': '湖南省普通高校专升本各招生专业考试科目是什么',
        'icon': '📚',
        'primary': 'exam_subjects',
        'slots': {},
    },
    {
        'id': '6',
        'label': '成绩查询',
        'query': '湖南省统招专升本成绩查询时间、查询方式、成绩复核流程与规定',
        'icon': '📊',
        'primary': None,
        'slots': {},
    },
    {
        'id': '7',
        'label': '录取流程',
        'query': '湖南省统招专升本录取流程、投档规则与征集志愿是怎样规定的',
        'icon': '🏆',
        'primary': None,
        'slots': {},
    },
]
