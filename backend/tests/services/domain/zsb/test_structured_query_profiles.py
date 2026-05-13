"""structured_query_profiles：YAML 加载与校验。"""

import textwrap

import pytest

from repositories.zsb_data_repo import ZSB_DATASET_ENROLLMENT, ZSB_DATASET_ZYDK
from services.domain.zsb.query_profiles import (
    get_structured_query_profile,
    reset_structured_query_profiles_cache,
    validate_structured_query_profiles_file,
)


def test_get_profile_merges_defaults():
    reset_structured_query_profiles_cache()
    en = get_structured_query_profile(ZSB_DATASET_ENROLLMENT)
    assert (en.citation or "").strip()
    assert en.list_max_items == 0
    zd = get_structured_query_profile(ZSB_DATASET_ZYDK)
    assert zd.list_max_items >= 1


def test_validate_default_file_ok():
    reset_structured_query_profiles_cache()
    err = validate_structured_query_profiles_file()
    assert err == []


def test_missing_dataset_key_errors(tmp_path, monkeypatch):
    f = tmp_path / "p.yaml"
    f.write_text(
        textwrap.dedent(
            """
            version: 1
            defaults: { list_max_items: 0 }
            profiles: {}
            """
        ).strip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("STRUCTURED_QUERY_PROFILES_PATH", str(f))
    reset_structured_query_profiles_cache()
    with pytest.raises(KeyError, match="dataset_key"):
        get_structured_query_profile(ZSB_DATASET_ENROLLMENT)
    err = validate_structured_query_profiles_file()
    assert err
    monkeypatch.delenv("STRUCTURED_QUERY_PROFILES_PATH", raising=False)
    reset_structured_query_profiles_cache()
