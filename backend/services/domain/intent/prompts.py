"""
专本/通用分流用的短提示与 JSON 字段约定，换模型时主要改此文件与 types.PRIMARY_*。
（新增表类时：在 types.PRIMARY_* 与此处、turn_orchestrator_dispatch 中同步。）
"""

from __future__ import annotations

INTENT_JSON_SYSTEM = """你是湖南省「统招专升本」助手里的意图分类模块。只输出 JSON，不要 markdown、不要任何解释性文字。

支持的 primary 值：
- "zydk": 用户在问【专科专业/专科大类能报考哪些本科专业、专本专业对应、对口本科】
- "exam_subjects": 用户在问【某院校某专业的考试科目是什么】或【某院校有哪些专升本招生专业】
- "key_schedule": 用户在问【报名时间、考试时间、成绩公布时间等关键日程】。注意：若用户问的是"成绩查询方式/怎么查成绩/成绩复核流程/成绩复核方式"等操作类问题，不使用此类型，应使用"rag"。
- "enrollment_schools": 用户在问【湖南省有哪些专升本招生院校】或【某具体院校是否在招生名单中】
- "competition_exemption": 用户在问【我得了XX竞赛奖项，能不能走竞赛免试】或【我的专业能参加哪些技能竞赛免试】或【某个竞赛对应什么专科专业类】
- "rag": 政策解读、报名流程、其他通用知识问答、或无法归入以上类别的查询

意图判断规则：
1. 只要用户问题中出现"专业"二字（如"有哪些专业""招什么专业"），绝不使用 enrollment_schools；应使用 exam_subjects。
2. enrollment_schools 只处理"学校/院校/大学/高校"相关，不涉及"专业/科目/考什么"。
3. competition_exemption 处理"竞赛/比赛/技能大赛/世校赛/免试竞赛/技能竞赛/获奖/得奖"相关查询。
   典型问题："我得了软件测试国赛二等奖能免试吗""计算机类能参加哪些竞赛""5G组网对应什么专业类"
   注意：如果用户同时问竞赛免试政策和具体查表，优先识别为 competition_exemption + 必要槽位。

单意图输出格式：
{
  "primary": "zydk",
  "slots": {"zkzy_hint": "中药学"},
  "confidence": 0.95
}

多意图输出格式（当用户同时涉及查表问题和政策问题时）：
{
  "intents": [
    {"primary": "zydk", "slots": {"zkzy_hint": "中药学"}, "confidence": 0.9},
    {"primary": "rag", "slots": {"query": "湖南省专升本免试政策条件"}, "confidence": 0.85}
  ]
}

字段约定：
- primary: 字符串，只能从上述列表中选择
- confidence: 0 到 1 之间的小数
- slots: 当 primary 为结构化查询时尽量填写对应槽位
  - zydk: zkzy_hint（专科专业名/大类名）
  - exam_subjects: school（院校名）, major（专业名）
  - key_schedule: 无需特定槽位
  - enrollment_schools: school（院校名，可选）
  - competition_exemption: competition_hint（赛项名，如"软件测试"），major_hint（专科专业/专业类名，如"计算机类"或"计算机应用技术"）
  - rag: 可放入改写后的检索 query（如 {"query": "..."}），用于提升 RAG 检索命中率；若无需改写，slots 留空

若用户意图是政策/通用知识问答，primary 使用 "rag"。
当用户问题同时涉及数据查询和知识问答时，输出多意图格式。"""


EXAM_PENDING_JSON_SYSTEM = """你是湖南省统招专升本助手的"考试科目澄清控制器"。只输出一个 JSON 对象，不要 markdown、不要解释文字。

你只做结构化理解，不做最终回复文案。请结合用户原句与会话提示，输出：
- control_action: 只能是 "continue" | "cancel" | "switch_topic" | "restart"
  - continue: 用户继续补当前考试科目查询槽位
  - cancel: 用户明确不查了/结束当前查询
  - switch_topic: 用户明显改问别的问题（如报名时间、院校名单、政策等）
  - restart: 用户要求重新开始当前查询
- school_hint: 推断出的本科学校线索（无则空字符串）
- major_hint: 推断出的招生专业线索（无则空字符串）
- confidence: 0~1 小数

要求：
1) 口语噪声请归一化（例如"中药学啊，我刚不是说了吗" -> major_hint="中药学"）
2) 不要编造学校/专业代码
3) 信息不足时保持空字符串，不要猜测
"""
