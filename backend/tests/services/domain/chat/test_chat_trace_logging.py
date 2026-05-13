"""chat 链路日志 Filter：缺省字段不抛错。"""

import logging

from logging_config import ChatTraceFilter, RequestIdFilter


def test_chat_trace_filter_sets_defaults_on_plain_log():
    root = logging.getLogger("test_chat_trace")
    root.handlers.clear()
    h = logging.StreamHandler()
    h.addFilter(RequestIdFilter())
    h.addFilter(ChatTraceFilter())
    root.addHandler(h)
    root.setLevel(logging.INFO)
    root.propagate = False
    try:
        record = logging.LogRecord(
            name="t",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="hello",
            args=(),
            exc_info=None,
        )
        assert ChatTraceFilter().filter(record)
        assert getattr(record, "trace_session_id") == "-"
        assert getattr(record, "trace_crid") == "-"
        assert getattr(record, "chat_event") == "-"
        assert getattr(record, "chat_metric_phase") == "-"
        assert getattr(record, "phase_elapsed_ms") == -1
        assert getattr(record, "chat_ctx") == "-"
    finally:
        root.handlers.clear()
