"""PatternCatalog 固定句式。"""

import tempfile
from pathlib import Path

import yaml

from services.domain.intent.patterns import PatternCatalog


def test_match_named_group():
    raw = {
        "patterns": [
            {
                "name": "maj",
                "pattern": "(?P<zkzy_hint>.+)可以报考哪些专业",
                "primary": "zydk",
                "slots": {},
                "slot_from_groups": {"zkzy_hint": "zkzy_hint"},
            }
        ]
    }
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.yaml"
        p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
        cat = PatternCatalog.from_yaml_file(p)
        r = cat.match_first("软件工程可以报考哪些专业")
        assert r is not None
        _, si = r
        assert si.primary == "zydk"
        assert "软件工程" in si.slots.get("zkzy_hint", "")
