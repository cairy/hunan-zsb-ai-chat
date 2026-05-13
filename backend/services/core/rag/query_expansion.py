"""查询扩展：将复合查询拆分为多个子查询，用于 multi-query 检索。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Protocol


class QueryExpansionBackend(Protocol):
    async def expand(self, query: str, intent_hints: Optional[dict] = None) -> QueryExpansionResult:
        ...


@dataclass
class QueryExpansionResult:
    sub_queries: List[str]
    strategy: str
    usage: Optional[Dict[str, int]] = None


class IdentityExpander:
    """不做扩展，直接返回原查询。"""

    async def expand(self, query: str, intent_hints: Optional[dict] = None) -> QueryExpansionResult:
        return QueryExpansionResult(sub_queries=[query], strategy="identity")


class LlmQueryExpander:
    """基于 LLM 的查询拆解器。"""

    _JSON_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")

    def __init__(self, llm=None, max_sub: int = 4, temperature: float = 0.1, max_tokens: int = 256):
        self._llm = llm
        self.max_sub = max_sub
        self.temperature = temperature
        self.max_tokens = max_tokens

    async def expand(self, query: str, intent_hints: Optional[dict] = None) -> QueryExpansionResult:
        if not query or not query.strip():
            return QueryExpansionResult(sub_queries=[query], strategy="identity")

        # 优先复用 L3 提供的 sub_queries
        if intent_hints and intent_hints.get("sub_queries"):
            provided = [q for q in intent_hints["sub_queries"] if q.strip()]
            if provided:
                return QueryExpansionResult(
                    sub_queries=self._normalize([query] + provided),
                    strategy="intent_slots",
                )

        raw = await self._call_llm(query)
        if raw is None:
            return QueryExpansionResult(sub_queries=[query], strategy="llm")

        normalized = self._normalize([query] + raw)
        return QueryExpansionResult(sub_queries=normalized, strategy="llm")

    async def _call_llm(self, query: str) -> Optional[List[str]]:
        if self._llm is None:
            return None
        prompt = (
            "你是湖南省专升本政策查询拆解助手。"
            "将用户的复合查询拆成 2-4 个独立子查询，每个聚焦一个具体政策方面。"
            "若查询涉及免试计划（含退役免试、竞赛免试、立功免试等），"
            "请确保扩展出的子查询覆盖各专项子主题。"
            "只输出 JSON 数组，不要解释。\n\n"
            f"用户查询：{query}\n"
            '输出：["子查询1", "子查询2", ...]'
        )
        try:
            result = await self._llm.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
            answer = (result or {}).get("answer") or ""
            return self._parse_json_array(answer)
        except Exception:
            return None

    def _parse_json_array(self, raw: str) -> Optional[List[str]]:
        s = self._JSON_FENCE.sub("", raw.strip()).strip()
        if not s:
            return None
        try:
            data = json.loads(s)
        except json.JSONDecodeError:
            return None
        if isinstance(data, list):
            return [str(item).strip() for item in data if str(item).strip()]
        return None

    def _normalize(self, queries: List[str]) -> List[str]:
        # 去重（精确字符串匹配），保持顺序
        seen = set()
        out = []
        for q in queries:
            if q not in seen:
                seen.add(q)
                out.append(q)
        # 截断
        if len(out) > self.max_sub:
            out = out[: self.max_sub]
        return out
