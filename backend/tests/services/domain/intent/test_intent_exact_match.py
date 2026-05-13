"""L0 精确匹配索引。"""

import pytest

from services.domain.intent.exact_match import (
    ExactMatchIndex,
    normalize_for_exact_match,
    reset_exact_match_index_for_tests,
)
from services.core.types import RecognizedIntent


@pytest.fixture(autouse=True)
def _reset():
    reset_exact_match_index_for_tests()
    yield
    reset_exact_match_index_for_tests()


def test_normalize_strips():
    assert normalize_for_exact_match("  查询日程  ") == "查询日程"
    assert normalize_for_exact_match("hello world") == "hello world"


def test_index_lookup_returns_recognized():
    rows = [
        {
            "id": "4",
            "label": "考试科目",
            "query": "湖南省普通高校专升本各招生专业考试科目是什么",
            "primary": "exam_subjects",
            "slots": {},
        },
        {"id": "2", "label": "报名条件", "query": "...", "primary": None, "slots": {}},
    ]
    idx = ExactMatchIndex.from_rows(rows)
    hit = idx.lookup("湖南省普通高校专升本各招生专业考试科目是什么")
    assert hit is not None
    assert isinstance(hit, RecognizedIntent)
    assert hit.primary == "exam_subjects"
    assert hit.confidence == 1.0
    # primary=None 的行不入索引
    assert idx.lookup("...") is None


def test_index_normalizes_input():
    rows = [{"query": "查询日程", "primary": "key_schedule", "slots": {}}]
    idx = ExactMatchIndex.from_rows(rows)
    assert idx.lookup("  查询日程  ") is not None
