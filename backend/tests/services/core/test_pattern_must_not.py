"""PatternCatalog must_not 黑词字段。"""

import tempfile
from pathlib import Path

import yaml

from services.domain.intent.patterns import PatternCatalog


def test_must_not_skips_when_present():
    raw = {
        "patterns": [
            {
                "name": "exam_subjects_strict",
                "pattern": "考试科目",
                "primary": "exam_subjects",
                "slots": {},
                "slot_from_groups": {},
                "must_not": ["还没", "不知道", "没定", "未定"],
            }
        ]
    }
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "patterns.yaml"
        p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
        cat = PatternCatalog.from_yaml_file(p)
        assert cat.match_first("我考试科目还没定下来") is None
        r = cat.match_first("长沙学院考试科目是什么")
        assert r is not None
        _, si = r
        assert si.primary == "exam_subjects"


def test_must_not_empty_list_is_accepted():
    raw = {
        "patterns": [
            {
                "name": "exam_no_block",
                "pattern": "考试科目",
                "primary": "exam_subjects",
                "slots": {},
                "slot_from_groups": {},
                "must_not": [],
            }
        ]
    }
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "patterns.yaml"
        p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
        cat = PatternCatalog.from_yaml_file(p)
        r = cat.match_first("考试科目")
        assert r is not None
        _, si = r
        assert si.primary == "exam_subjects"
