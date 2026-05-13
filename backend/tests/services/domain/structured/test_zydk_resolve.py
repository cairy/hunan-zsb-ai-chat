"""专本对应结构化查询：not-found 路径文案不含臆测词。"""

from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine

from repositories.zsb_data_repo import ensure_default_datasets
from services.core.types import RecognizedIntent
from services.domain.structured.zydk import resolve as resolve_zydk


@pytest.fixture()
def session_zydk_empty():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        ensure_default_datasets(s)
        s.commit()
        yield s


def _intent(**slots) -> RecognizedIntent:
    return RecognizedIntent(primary="zydk", slots=dict(slots), confidence=0.9)


def test_zydk_no_match_no_speculation(session_zydk_empty):
    """本地表无匹配行时，文案不得出现'可能/或许/...'等臆测语气词。"""
    result = resolve_zydk(_intent(zkzy_hint="不存在的专科专业"), session_zydk_empty)
    assert result.found is False
    text = result.content
    for tok in ("可能", "或许", "也许", "推测", "估计", "大概", "应该是", "似乎"):
        assert tok not in text, f"zydk no-match 文案含臆测词 {tok!r}: {text!r}"
    # 用户明确要求删除的具体短语不再出现
    assert "可能未同步、名称/简称与目录不一致" not in text


def test_zydk_no_match_paragraph_layout(session_zydk_empty):
    """no-match 文案：platform 行前必空行（段落分隔）。"""
    result = resolve_zydk(_intent(zkzy_hint="不存在的专科专业"), session_zydk_empty)
    text = result.content
    idx = text.find("省专升本信息平台")
    assert idx >= 2 and text[idx - 2 : idx] == "\n\n", (
        f"'省专升本信息平台' 前应有空行（\\n\\n），实际：{text!r}"
    )
