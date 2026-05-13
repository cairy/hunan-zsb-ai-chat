"""IntentExampleIndex：余弦检索与 margin（mock 嵌入）。"""

import tempfile
from pathlib import Path

import pytest

from services.domain.intent.examples import IntentExampleIndex, IntentExampleRow


class _FixedEmbed:
    """确定性向量：字符长度映射到单位方向（测试用）。"""

    dimension = 8

    def split_batch(self, texts):
        return [texts[i : i + 32] for i in range(0, len(texts), 32)]

    async def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * self.dimension
            for i, ch in enumerate(t[: self.dimension]):
                v[i] = float(ord(ch)) / 1000.0
            out.append(v)
        return out


@pytest.mark.asyncio
async def test_search_margin_two_rows():
    rows = [
        IntentExampleRow("a", "foo", "zydk", {}),
        IntentExampleRow("b", "bar", "zydk", {}),
    ]
    idx = IntentExampleIndex(rows)
    await idx.build(_FixedEmbed())
    q = [0.0] * 8
    for i, ch in enumerate("foo"[:8]):
        q[i] = float(ord(ch)) / 1000.0
    hits, margin = idx.search(q, 2)
    assert len(hits) == 2
    assert hits[0].query_text == "foo"
    assert margin == pytest.approx(hits[0].score - hits[1].score)


def test_from_yaml_file():
    yml = """
examples:
  - id: t1
    queries: ["问法一", "问法二"]
    primary: zydk
    slots: {zkzy_hint: ""}
"""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "e.yaml"
        p.write_text(yml.strip(), encoding="utf-8")
        idx = IntentExampleIndex.from_yaml_file(p)
        assert not idx.is_empty
