"""build_context 前检索重排：资格类 / 考试科目类 / 日程类 的片段顺序。"""

from services.knowledge.service import (
    _cap_exam_subject_table_to_sample_rows,
    _drop_schedule_chunks_for_exam_subject_focus,
    _drop_schedule_chunks_for_operational_fee_query,
    _exam_subjects_user_named_school_or_major_code,
    _focus_eligibility_excerpt,
    _focus_examination_subjects_table_excerpt,
    _is_operational_fee_payment_howto_query,
    _reorder_chunks_for_query,
)
from services.core.rag.retrieval import RetrievalResult


def test_focus_eligibility_truncates_before_section_three_for_generic():
    """泛问报名条件时「二、」之后若接「三、」报名环节，不并入后续免试等段落。"""
    body = """# x
## 二、招生对象
普通考生……

## 三、报名方式
免试生三等功……
"""
    out = _focus_eligibility_excerpt(
        body,
        "湖南省2026年普通高等学校专升本考试招生工作实施方案",
        "专升本报名的报考条件有哪些",
        8000,
    )
    assert "二、招生对象" in out
    assert "三、报名" not in out
    assert "免试生三等功" not in out


def test_eligibility_query_moves_implementation_before_schedule():
    sched = RetrievalResult(
        chunk_id="c1",
        document_id="d1",
        content="日程正文",
        score=0.02,
        rank=1,
        metadata={"document_title": "湖南省专升本关键日程安排"},
    )
    impl = RetrievalResult(
        chunk_id="c2",
        document_id="d2",
        content="招生对象正文",
        score=0.018,
        rank=2,
        metadata={
            "document_title": "湖南省2026年普通高等学校专升本考试招生工作实施方案"
        },
    )
    q = "湖南省专升本报名需要什么条件？"
    out = _reorder_chunks_for_query([sched, impl], q)
    assert "实施方案" in (out[0].metadata.get("document_title") or "")


def test_exam_subjects_query_prioritizes_examination_subjects_doc():
    """「考试科目」类问题：标题含「考试科目」的摘录应排在日程/实施方案之前。"""
    sched = RetrievalResult(
        chunk_id="c1",
        document_id="d1",
        content="日程",
        score=0.02,
        rank=1,
        metadata={"document_title": "湖南省专升本关键日程安排"},
    )
    impl = RetrievalResult(
        chunk_id="c2",
        document_id="d2",
        content="政策",
        score=0.018,
        rank=2,
        metadata={
            "document_title": "湖南省2026年普通高等学校专升本考试招生工作实施方案"
        },
    )
    exam_list = RetrievalResult(
        chunk_id="c3",
        document_id="d3",
        content="各院校专业考试科目表",
        score=0.015,
        rank=3,
        metadata={
            "document_title": "湖南省专升本各招生专业考试科目（省教育考试院）"
        },
    )
    q = "湖南省普通高校专升本各招生专业考试科目与考试要求是什么"
    out = _reorder_chunks_for_query([sched, impl, exam_list], q)
    assert "考试科目" in (out[0].metadata.get("document_title") or "")

    # 仅有日程+实施方案、无「考试科目」标题摘录时：勿再把本问题误判为日程类把日程顶到 [1]
    out2 = _reorder_chunks_for_query([sched, impl], q)
    assert "日程" in (out2[0].metadata.get("document_title") or "")


def test_schedule_query_still_prioritizes_key_schedule():
    sched = RetrievalResult(
        chunk_id="c1",
        document_id="d1",
        content="日程",
        score=0.02,
        rank=1,
        metadata={"document_title": "湖南省专升本关键日程安排"},
    )
    impl = RetrievalResult(
        chunk_id="c2",
        document_id="d2",
        content="政策",
        score=0.018,
        rank=2,
        metadata={
            "document_title": "湖南省2026年普通高等学校专升本考试招生工作实施方案"
        },
    )
    out = _reorder_chunks_for_query([impl, sched], "报名注册时间安排")
    assert "日程" in (out[0].metadata.get("document_title") or "")


def test_operational_fee_howto_drops_schedule_calendar_chunks():
    """「如何缴费」类操作问句不应把《关键日程》整表喂给模型。"""
    assert _is_operational_fee_payment_howto_query("如何缴费") is True
    assert _is_operational_fee_payment_howto_query("缴费什么时候截止") is False
    sched = RetrievalResult(
        chunk_id="c1",
        document_id="d1",
        content="| bm | 报名 |",
        score=0.9,
        rank=1,
        metadata={"document_title": "湖南省专升本关键日程安排"},
    )
    portal = RetrievalResult(
        chunk_id="c2",
        document_id="d2",
        content="信息平台缴费说明",
        score=0.8,
        rank=2,
        metadata={"document_title": "湖南省专升本信息网与报名说明"},
    )
    out = _drop_schedule_chunks_for_operational_fee_query([sched, portal], "如何缴费")
    assert len(out) == 1 and "信息网" in (out[0].metadata.get("document_title") or "")


def test_focus_examination_subjects_skips_preface_to_table():
    """组装 Prompt 时应从「全量科目一览表」起截，避免首块只有目录。"""
    body = "# 标题\n\n## 院校目录\n\nx\n\n## 全量科目一览表\n\n| 院校代码 | 考试科目 |\n| --- | --- |\n| 1 | 大学英语 |"
    out = _focus_examination_subjects_table_excerpt(
        body,
        "湖南省专升本各招生专业考试科目（省教育考试院）",
        "湖南省普通高校专升本各招生专业考试科目是什么",
        5000,
    )
    assert "院校目录" not in out
    assert "全量科目一览表" in out
    assert "大学英语" in out


def test_cap_exam_subject_table_keeps_only_sample_rows_for_vague_query():
    body = """## 全量科目一览表
| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |
| --- | --- | --- | --- | --- |
| 1 | A | x | p1 | 英语 |
| 2 | B | y | p2 | 数学 |
| 3 | C | z | p3 | 语文 |
| 4 | D | w | p4 | 物理 |
| 5 | E | v | p5 | 化学 |
"""
    out = _cap_exam_subject_table_to_sample_rows(
        body,
        "湖南省专升本各招生专业考试科目（省教育考试院）",
        "湖南省普通高校专升本各招生专业考试科目与考试要求是什么",
    )
    assert out.count("| 1 |") == 1
    assert "| 5 |" not in out
    assert "仅含表中部分行" in out


def test_exam_subjects_named_heuristic_detects_school():
    assert not _exam_subjects_user_named_school_or_major_code(
        "湖南省普通高校专升本各招生专业考试科目是什么"
    )
    assert _exam_subjects_user_named_school_or_major_code("吉首大学小学教育专升本考试科目")


def test_exam_focus_drops_schedule_calendar_chunks():
    """仅问考试科目时 Prompt 不应含《关键日程》标题的摘录（避免模型复述日程表）。"""
    sched = RetrievalResult(
        chunk_id="c1",
        document_id="d1",
        content="| 阶段 | 时间 |",
        score=0.9,
        rank=1,
        metadata={"document_title": "湖南省专升本关键日程安排"},
    )
    exam = RetrievalResult(
        chunk_id="c2",
        document_id="d2",
        content="科目表",
        score=0.8,
        rank=2,
        metadata={"document_title": "湖南省专升本各招生专业考试科目（省教育考试院）"},
    )
    q = "湖南省普通高校专升本各招生专业考试科目与考试要求是什么"
    out = _drop_schedule_chunks_for_exam_subject_focus([sched, exam], q)
    assert len(out) == 1
    assert "考试科目" in (out[0].metadata.get("document_title") or "")
