import pytest
from unittest.mock import AsyncMock

from services.core.rag.query_expansion import IdentityExpander, LlmQueryExpander


class TestIdentityExpander:
    @pytest.mark.asyncio
    async def test_returns_original_query(self):
        expander = IdentityExpander()
        result = await expander.expand("报名时间")
        assert result.sub_queries == ["报名时间"]
        assert result.strategy == "identity"


class TestLlmQueryExpander:
    @pytest.mark.asyncio
    async def test_expands_compound_query(self):
        mock_llm = AsyncMock()
        mock_llm.chat_completion.return_value = {
            "answer": '["退役免试报考条件", "竞赛免试获奖要求"]',
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        }
        expander = LlmQueryExpander(llm=mock_llm, max_sub=4)
        result = await expander.expand("免试生和退役士兵的报考资格")
        assert result.sub_queries[0] == "免试生和退役士兵的报考资格"
        assert len(result.sub_queries) >= 2
        assert result.strategy == "llm"

    @pytest.mark.asyncio
    async def test_malformed_json_fallback(self):
        mock_llm = AsyncMock()
        mock_llm.chat_completion.return_value = {"answer": "not json", "usage": {}}
        expander = LlmQueryExpander(llm=mock_llm)
        result = await expander.expand("报名时间")
        assert result.sub_queries == ["报名时间"]
        assert result.strategy == "llm"

    @pytest.mark.asyncio
    async def test_dedupes_original_query(self):
        mock_llm = AsyncMock()
        mock_llm.chat_completion.return_value = {
            "answer": '["报名时间", "报名时间", "报名条件"]',
            "usage": {},
        }
        expander = LlmQueryExpander(llm=mock_llm)
        result = await expander.expand("报名时间")
        assert result.sub_queries == ["报名时间", "报名条件"]

    @pytest.mark.asyncio
    async def test_max_sub_truncation(self):
        mock_llm = AsyncMock()
        mock_llm.chat_completion.return_value = {
            "answer": '["a", "b", "c", "d", "e", "f"]',
            "usage": {},
        }
        expander = LlmQueryExpander(llm=mock_llm, max_sub=4)
        result = await expander.expand("q")
        assert len(result.sub_queries) <= 4
        assert result.sub_queries[0] == "q"
