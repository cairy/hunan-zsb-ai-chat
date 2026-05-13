"""考试科目类 RAG 提示词：注入硬约束，抑制全国统招模板幻觉。"""

from config.prompts import RAG_EXAM_SUBJECT_INTENT_BLOCK, build_rag_system_prompt
from services.core.rag.signals import is_exam_subjects_focus_query


def test_exam_subjects_intent_injects_block():
    q = "湖南省普通高校专升本各招生专业考试科目与考试要求是什么"
    ctx = "| 院校代码 | 院校名称 | 招生专业 | 考试科目 |\n| 10531 | x | y | 科目一：大学英语 |"
    out = build_rag_system_prompt(ctx, q, exam_subjects_intent=True)
    assert RAG_EXAM_SUBJECT_INTENT_BLOCK.strip()[:40] in out
    assert "政治" in out or "师范类" in out  # 禁令关键词出现在块内


def test_exam_subjects_intent_off_by_default():
    out = build_rag_system_prompt("正文", "报名条件是什么")
    assert "回答结构 —— 仅在用户问" not in out


def test_exam_subjects_focus_query_detects_colloquial_phrases():
    assert is_exam_subjects_focus_query("我报湖南师范大学，会考哪些科目？")
    assert is_exam_subjects_focus_query("这个专业考什么科目")
    assert not is_exam_subjects_focus_query("专升本报名时间是什么时候")
