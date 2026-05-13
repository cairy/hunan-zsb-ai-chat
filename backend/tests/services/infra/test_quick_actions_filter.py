"""list_quick_actions 过滤内部字段。"""

from services.infra.session.api import list_quick_actions


def test_list_quick_actions_excludes_internal_fields():
    actions = list_quick_actions()
    assert len(actions) == 7
    for a in actions:
        assert set(a.keys()) <= {"id", "label", "query", "icon"}
        assert "primary" not in a
        assert "slots" not in a
