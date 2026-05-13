"""招生院校结构化查询测试。

覆盖场景：
- school 槽位为空 → 返回全量院校名单。
- school 槽位有值且精确命中 → 返回单个院校确认信息。
- school 槽位有值但未命中 → 返回未找到文案。
"""

from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine

from repositories.zsb_data_repo import (
    ZSB_DATASET_ENROLLMENT,
    ZsbDataRepository,
    ensure_default_datasets,
)
from services.core.types import RecognizedIntent
from services.domain.structured.schools import resolve as resolve_schools


@pytest.fixture()
def session_with_data():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        ensure_default_datasets(s)
        s.commit()
        repo = ZsbDataRepository(s)

        d_en = repo.get_dataset_by_key(ZSB_DATASET_ENROLLMENT)
        repo.replace_enrollment_schools(
            d_en.id,
            [
                {"universityCode": "10541", "universityName": "湖南中医药大学"},
                {"universityCode": "12661", "universityName": "湖南中医药大学湘杏学院"},
                {"universityCode": "10823", "universityName": "长沙医学院"},
            ],
            note="test://schools",
        )
        s.commit()
        yield s


def _intent(**slots) -> RecognizedIntent:
    return RecognizedIntent(primary="enrollment_schools", slots=dict(slots), confidence=0.95)


def test_empty_school_returns_full_list(session_with_data):
    """school 槽位为空 → 返回全量院校名单。"""
    result = resolve_schools(_intent(), session_with_data)
    assert result.found is True
    assert "共 3 所" in result.content
    assert "10541 湖南中医药大学" in result.content
    assert "12661 湖南中医药大学湘杏学院" in result.content


def test_school_exact_hit_returns_confirmation(session_with_data):
    """school 槽位精确命中 → 返回单个院校确认信息，不返回全量名单。"""
    result = resolve_schools(_intent(school="湖南中医药大学"), session_with_data)
    assert result.found is True
    assert "湖南中医药大学（10541）在湖南省专升本招生院校名单中" in result.content
    # 不应返回全量名单的标志性文案
    assert "共 3 所" not in result.content
    assert "长沙医学院" not in result.content


def test_school_substring_unique_hit_returns_confirmation(session_with_data):
    """school 槽位子串唯一命中（如"长沙医学院"无其他包含"长沙医学院"的院校）。"""
    result = resolve_schools(_intent(school="长沙医学院"), session_with_data)
    assert result.found is True
    assert "长沙医学院（10823）在湖南省专升本招生院校名单中" in result.content


def test_school_ambiguous_returns_miss(session_with_data):
    """school 槽位子串命中多条（如"中医药"同时命中本部和独立学院）→ 未找到文案。"""
    result = resolve_schools(_intent(school="中医药"), session_with_data)
    assert result.found is False
    assert "未找到" in result.content


def test_school_not_found_returns_miss(session_with_data):
    """school 槽位完全未命中 → 未找到文案。"""
    result = resolve_schools(_intent(school="北京大学"), session_with_data)
    assert result.found is False
    assert "未找到" in result.content
    assert "北京大学" in result.content
