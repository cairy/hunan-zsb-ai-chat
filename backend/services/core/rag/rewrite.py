"""
查询重写服务
提供意图识别、关键词提取和查询重构功能
"""

import re
from typing import List
from dataclasses import dataclass
from enum import Enum


class IntentType(str, Enum):
    """意图类型枚举"""

    ENROLLMENT = "enrollment"  # 报名相关
    EXAM = "exam"  # 考试相关
    ADMISSION = "admission"  # 录取相关
    SCORELINE = "scoreline"  # 分数线相关
    NOTICE = "notice"  # 通知公告
    GENERAL = "general"  # 通用/其他


@dataclass
class RewrittenQuery:
    """重写后的查询结果"""

    original: str  # 原始查询
    rewritten: str  # 重写后的主查询
    intent: IntentType  # 识别的意图
    intent_confidence: float  # 意图置信度
    keywords: List[str]  # 提取的关键词
    expanded_keywords: List[str]  # 扩展后的关键词
    query_variants: List[str]  # 查询变体列表


class QueryRewriter:
    """
    查询重写器
    提供湖南省专升本政策专用的查询理解和重写功能
    """

    # 意图识别关键词映射
    INTENT_KEYWORDS = {
        IntentType.ENROLLMENT: {
            "报名",
            "报考",
            "注册",
            "填报",
            "申请",
            "提交",
            "资格审核",
            "报名资格",
            "报考条件",
            "报名流程",
            "报名网址",
            "报名入口",
            "报名材料",
            "报名时间",
            "报名费用",
            "网上预报名",
            "现场确认",
            "招生",
            "招生对象",
            "招生条件",
            "报名对象",
            "报考对象",
        },
        IntentType.EXAM: {
            "考试",
            "笔试",
            "面试",
            "测试",
            "考核",
            "科目",
            "大纲",
            "考试大纲",
            "考试内容",
            "考试形式",
            "考试范围",
            "考试题型",
            "英语",
            "数学",
            "政治",
            "计算机",
            "专业课",
            "公共课",
            "考试时间",
            "考试地点",
            "考场安排",
            "准考证",
            "考试用品",
            "复习",
            "备考",
            "冲刺",
            "模拟",
            "历年真题",
        },
        IntentType.ADMISSION: {
            "录取",
            "招生",
            "录取结果",
            "录取通知书",
            "录取查询",
            "录取流程",
            "录取批次",
            "第一志愿",
            "第二志愿",
            "平行志愿",
            "投档",
            "退档",
            "调剂",
            "征集志愿",
            "补录",
            "征集",
            "录取分数",
            "录取人数",
            "录取规则",
            "录取比例",
            "预录取",
            "正式录取",
            "高校",
            "院校",
            "本科院校",
        },
        IntentType.SCORELINE: {
            "分数线",
            "录取线",
            "省控线",
            "投档线",
            "最低分",
            "最高分",
            "分数段",
            "一分一段表",
            "排名",
            "位次",
            "录取分数",
            "文科",
            "理科",
            "艺术类",
            "体育类",
            "专业分数线",
            "往年分数线",
            "历年分数",
            "预测分数",
            "录取标准",
        },
        IntentType.NOTICE: {
            "通知",
            "公告",
            "公示",
            "政策",
            "文件",
            "规定",
            "章程",
            "招生简章",
            "招生章程",
            "政策解读",
            "官方通知",
            "最新政策",
            "变化",
            "调整",
            "更新",
            "新规",
            "改革",
        },
    }

    # 同义词扩展映射
    SYNONYM_MAP = {
        # 报名相关同义词
        "报名": ["报考", "注册", "申请", "招生", "招录", "填报"],
        "报考": ["报名", "注册", "招生"],
        "招生": ["报名", "报考", "招录", "招收"],
        "报名对象": ["招生对象", "报考对象", "报名资格"],
        "对象": ["人员", "资格", "条件", "范围", "人群"],
        "啥时候": ["什么时候", "何时", "时间"],
        "什么时候": ["何时", "时间", "日期"],
        "费用": ["多少钱", "收费", "报名费", "考试费"],
        "多少钱": ["费用", "收费", "价格"],
        # 考试相关同义词
        "考什么": ["考试科目", "考试内容", "考哪些"],
        "科目": ["考试内容", "考什么", "考试范围"],
        "大纲": ["考试大纲", "考试范围", "考试内容"],
        # 录取相关同义词
        "录取": ["考上", "被录取", "招收"],
        "考上": ["录取", "被录取"],
        "结果": ["录取结果", "录取查询", "是否录取"],
        "通知书": ["录取通知书", "录取通知"],
        # 分数线相关同义词
        "分数线": ["录取线", "省控线", "投档线"],
        "录取线": ["分数线", "省控线", "最低分"],
        "多少分": ["分数线", "录取分数", "分数要求"],
        "要多少分": ["分数线", "录取分数", "分数要求"],
        # 通用同义词
        "咋": ["怎么", "如何"],
        "咋样": ["怎么样", "如何"],
        "咋办": ["怎么办", "如何解决"],
        "在哪": ["哪里", "什么地方", "网址"],
        "能不能": ["是否可以", "能否", "可不可以"],
        "可以吗": ["是否可以", "行不行"],
    }

    # 湖南省政策专用实体
    # 注意：region列表不包含"湖南省"本身，因为所有文档都是湖南省的
    # 只包含具体的地市，用于地区性政策过滤
    HUNAN_ENTITIES = {
        "region": [
            "长沙",
            "株洲",
            "湘潭",
            "衡阳",
            "邵阳",
            "岳阳",
            "常德",
            "张家界",
            "益阳",
            "郴州",
            "永州",
            "怀化",
            "娄底",
            "湘西",
        ],
        "year_keywords": ["2025", "2024", "今年", "去年", "明年", "往年", "历年"],
        "policy_keywords": ["统招", "全日制", "普通高等教育", "专升本", "专接本", "专插本"],
    }

    def __init__(self):
        """初始化查询重写器"""
        # 编译关键词匹配正则
        self._intent_patterns = {}
        for intent, keywords in self.INTENT_KEYWORDS.items():
            # 为每个意图创建匹配模式
            pattern = "|".join(re.escape(kw) for kw in keywords)
            self._intent_patterns[intent] = re.compile(pattern, re.IGNORECASE)

    async def rewrite(self, query: str) -> RewrittenQuery:
        """
        重写查询

        Args:
            query: 原始用户查询

        Returns:
            RewrittenQuery: 重写后的查询结果
        """
        if not query or not query.strip():
            return RewrittenQuery(
                original=query,
                rewritten="",
                intent=IntentType.GENERAL,
                intent_confidence=0.0,
                keywords=[],
                expanded_keywords=[],
                query_variants=[],
            )

        # 1. 清洗查询
        cleaned_query = self._clean_query(query)

        # 2. 识别意图
        intent, confidence = self._classify_intent(cleaned_query)

        # 3. 提取关键词
        keywords = self._extract_keywords(cleaned_query)

        # 4. 扩展关键词
        expanded_keywords = self._expand_keywords(keywords)

        # 5. 生成查询变体
        query_variants = self._generate_variants(cleaned_query, intent, expanded_keywords)

        # 6. 构建重写后的主查询
        rewritten = self._build_rewritten_query(cleaned_query, intent, expanded_keywords)

        return RewrittenQuery(
            original=query,
            rewritten=rewritten,
            intent=intent,
            intent_confidence=confidence,
            keywords=keywords,
            expanded_keywords=expanded_keywords,
            query_variants=query_variants,
        )

    def _clean_query(self, query: str) -> str:
        """清洗查询文本"""
        # 去除多余空格
        cleaned = " ".join(query.split())
        # 去除常见无意义前缀
        prefixes_to_remove = ["请问", "我想问", "问一下", "咨询一下", "了解一下"]
        for prefix in prefixes_to_remove:
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix) :].strip()
        return cleaned

    def _classify_intent(self, query: str) -> tuple:
        """
        识别查询意图

        Returns:
            (intent, confidence)
        """
        scores = {}
        query_lower = query.lower()

        for intent, pattern in self._intent_patterns.items():
            matches = pattern.findall(query_lower)
            # 计算匹配得分：匹配次数 * 关键词权重
            score = len(matches)
            # 额外加分：如果查询以该意图关键词开头
            for kw in self.INTENT_KEYWORDS[intent]:
                if query_lower.startswith(kw.lower()):
                    score += 2
            scores[intent] = score

        if not scores or max(scores.values()) == 0:
            return IntentType.GENERAL, 0.5

        # 获取最高分的意图
        best_intent = max(scores, key=scores.get)
        best_score = scores[best_intent]

        # 计算置信度
        total_score = sum(scores.values())
        confidence = best_score / total_score if total_score > 0 else 0.5

        # 如果最高分与其他分数差距不大，降低置信度
        sorted_scores = sorted(scores.values(), reverse=True)
        if len(sorted_scores) > 1 and sorted_scores[0] - sorted_scores[1] < 2:
            confidence *= 0.8

        return best_intent, min(confidence, 1.0)

    def _extract_keywords(self, query: str) -> List[str]:
        """提取关键词"""
        keywords = set()

        # 1. 直接匹配意图关键词
        query_lower = query.lower()
        for intent_keywords in self.INTENT_KEYWORDS.values():
            for kw in intent_keywords:
                if kw in query_lower:
                    keywords.add(kw)

        # 2. 提取年份
        year_pattern = r"20\d{2}"
        years = re.findall(year_pattern, query)
        keywords.update(years)

        # 3. 提取地区
        for region in self.HUNAN_ENTITIES["region"]:
            if region in query:
                keywords.add(region)

        # 4. 提取疑问词后的核心词组
        # 模式："什么时候报名" -> 提取"报名"
        patterns = [
            r"(?:什么|哪些|啥).{0,3}?(\S{2,6})",
            r"(?:怎么|咋).{0,3}?(\S{2,6})",
            r"(?:多少|几).{0,3}?(\S{2,6})",
        ]
        for pattern in patterns:
            matches = re.findall(pattern, query)
            keywords.update(matches)

        return list(keywords)

    def _expand_keywords(self, keywords: List[str]) -> List[str]:
        """扩展关键词（同义词扩展）"""
        expanded = set(keywords)

        for kw in keywords:
            if kw in self.SYNONYM_MAP:
                expanded.update(self.SYNONYM_MAP[kw])
            # 检查是否包含在映射中的短词
            for key, synonyms in self.SYNONYM_MAP.items():
                if key in kw and key not in expanded:
                    expanded.add(key)
                    expanded.update(synonyms)

        # 添加湖南省政策上下文关键词
        if any(kw in str(expanded) for kw in ["报名", "考试", "录取", "分数线"]):
            expanded.add("湖南省")
            expanded.add("专升本")

        return list(expanded)

    def _generate_variants(
        self, query: str, intent: IntentType, expanded_keywords: List[str]
    ) -> List[str]:
        """生成查询变体"""
        variants = [query]  # 原始查询

        # 根据意图生成专业化变体
        intent_prefixes = {
            IntentType.ENROLLMENT: "湖南省专升本报名",
            IntentType.EXAM: "湖南省专升本考试",
            IntentType.ADMISSION: "湖南省专升本录取",
            IntentType.SCORELINE: "湖南省专升本分数线",
            IntentType.NOTICE: "湖南省专升本政策通知",
            IntentType.GENERAL: "湖南省统招专升本",
        }

        prefix = intent_prefixes.get(intent, "湖南省专升本")

        # 变体1：添加地区限定
        variants.append(f"{prefix} {query}")

        # 变体2：提取核心关键词重构
        core_keywords = [kw for kw in expanded_keywords if kw not in ["湖南省", "专升本", "统招"]]
        if core_keywords:
            variant = f"{prefix} {' '.join(core_keywords[:3])}"
            variants.append(variant)

        # 变体3：疑问句改陈述句（去除疑问词）
        statement = query
        for qw in ["什么", "哪些", "怎么", "咋", "多少", "几", "吗", "呢"]:
            statement = statement.replace(qw, "")
        if statement != query and len(statement) > 5:
            variants.append(f"{prefix} {statement}")

        # 去重并返回
        return list(dict.fromkeys(variants))  # 保持顺序去重

    def _build_rewritten_query(
        self, query: str, intent: IntentType, expanded_keywords: List[str]
    ) -> str:
        """构建重写后的主查询"""
        # 含明确文档引用（附件、第X章等）的查询，添加上下文前缀会稀释引用语义
        if "附件" in query:
            return query

        # 宽泛主题词（规则、流程）受前缀改写影响大，保留原始语义
        if any(w in query for w in ("规则", "流程")):
            return query

        # 如果查询已经很完整，直接返回
        if "湖南省" in query and "专升本" in query:
            return query

        # 根据意图构建专业查询
        intent_templates = {
            IntentType.ENROLLMENT: "湖南省统招专升本报名",
            IntentType.EXAM: "湖南省统招专升本考试",
            IntentType.ADMISSION: "湖南省统招专升本录取",
            IntentType.SCORELINE: "湖南省统招专升本分数线",
            IntentType.NOTICE: "湖南省统招专升本政策通知",
            IntentType.GENERAL: "湖南省统招专升本",
        }

        base = intent_templates.get(intent, "湖南省统招专升本")

        # 短问句避免过度模板化，仅补齐地域和场景前缀
        if len(query) <= 8 and all(flag not in query for flag in ["湖南", "专升本"]):
            return f"湖南省专升本 {query}".strip()

        # 合并原始查询核心词，并去重避免"报名报名对象"噪声
        # 勿全局 replace「湖南」：会把「湖南医药学院」等校名写成「医药学院」，检索对齐失败
        core_content = query
        for term in ["湖南省", "专升本", "统招", "请问", "我想问", "问一下"]:
            core_content = core_content.replace(term, "")
        core_content = core_content.strip()

        if not core_content:
            return base

        base_terms = self._extract_terms(base)
        core_terms = self._extract_terms(core_content)

        deduped_terms = []
        seen = set(base_terms)
        for term in core_terms:
            if term not in seen:
                deduped_terms.append(term)
                seen.add(term)

        if deduped_terms:
            return f"{base} {' '.join(deduped_terms)}".strip()
        return base

    def _extract_terms(self, text: str) -> List[str]:
        """提取用于去重拼接的词项"""
        terms = re.findall(r"[一-龥]{2,8}|[a-zA-Z0-9_]+", text.lower())
        ordered = []
        seen = set()
        for term in terms:
            if term not in seen:
                ordered.append(term)
                seen.add(term)
        return ordered
