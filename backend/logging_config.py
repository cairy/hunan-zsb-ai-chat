"""
结构化 JSON 日志（stdout 单行 JSON，便于采集）

开发环境（ENVIRONMENT=development）自动切换为带 ANSI 颜色的可读格式，
避免终端里读 JSON 字符串；生产保持 JSON，便于采集与检索。
"""

import logging
import os
import sys
import uuid
from contextvars import ContextVar

from pythonjsonlogger.json import JsonFormatter

# 请求维度：在中间件中写入，日志 Filter 注入每条 record
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# 聊天链路维度：编排层 bind_chat_trace 写入，便于与 request_id 一起检索
chat_session_id_var: ContextVar[str] = ContextVar("chat_session_id", default="-")
chat_client_request_id_var: ContextVar[str] = ContextVar(
    "chat_client_request_id", default="-"
)


class RequestIdFilter(logging.Filter):
    """为每条日志注入 request_id（来自 contextvars）"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.request_id = request_id_var.get()
        except LookupError:
            record.request_id = "-"
        return True


class ChatTraceFilter(logging.Filter):
    """为每条日志注入聊天追踪维度；未进入聊天编排时均为占位符。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.trace_session_id = chat_session_id_var.get()
        except LookupError:
            record.trace_session_id = "-"
        try:
            record.trace_crid = chat_client_request_id_var.get()
        except LookupError:
            record.trace_crid = "-"
        if not hasattr(record, "chat_event"):
            record.chat_event = "-"
        if not hasattr(record, "chat_metric_phase"):
            record.chat_metric_phase = "-"
        if not hasattr(record, "phase_elapsed_ms"):
            record.phase_elapsed_ms = -1
        if not hasattr(record, "chat_ctx"):
            record.chat_ctx = "-"
        return True


class _ColorFormatter(logging.Formatter):
    """开发环境用 ANSI 彩色格式；不依赖第三方库。

    追踪字段（rid/sid/crid/chat_event 等）只在非占位符时动态拼接，避免启动日志一堆 ``-``。
    intent.trace 按 L0/L1/L2/L3/summary/decision 分层上色，提升终端可读性。
    """

    _COLORS = {
        "DEBUG": "\033[36m",      # cyan
        "INFO": "\033[32m",       # green
        "WARNING": "\033[33m",    # yellow
        "ERROR": "\033[31m",      # red
        "CRITICAL": "\033[35m",   # magenta
    }
    _RESET = "\033[0m"

    # intent.trace 消息按层级上色
    _INTENT_LEVEL_COLORS: dict[str, str] = {
        "l0": "\033[32m",        # 绿 — 精确匹配（命中即短路，好事）
        "l1": "\033[36m",        # 青 — 规则匹配（确定性）
        "l2": "\033[33m",        # 黄 — 范例检索（关注分数阈值）
        "l3": "\033[35m",        # 洋红 — LLM 意图（成本高，值得注意）
        "post": "\033[34m",      # 蓝 — 后处理/缺槽检测
        "pre": "\033[90m",       # 灰 — 前置检查
    }
    _INTENT_SPECIAL_COLORS: dict[str, str] = {
        "summary": "\033[1;97m",   # 白加粗 — 最终汇总，最醒目
        "decision": "\033[1;93m",  # 亮黄加粗 — 分支决策
        "pipeline": "\033[90m",    # 灰 — pipeline 阶段过渡
    }

    def _colorize_intent(self, msg: str) -> str:
        """根据 intent.level=xxx 或 intent.summary/decision/pipeline 给消息上色。"""
        # 先匹配特殊标记（summary/decision/pipeline），优先级高于 level
        for marker, color in self._INTENT_SPECIAL_COLORS.items():
            if f"intent.{marker}" in msg:
                return f"{color}{msg}{self._RESET}"
        # 再匹配层级（l0/l1/l2/l3/post/pre）
        for level, color in self._INTENT_LEVEL_COLORS.items():
            if f"intent.level={level}" in msg:
                return f"{color}{msg}{self._RESET}"
        return msg

    def format(self, record: logging.LogRecord) -> str:
        raw_level = record.levelname

        # 1) 时间戳 — 灰色
        timestamp = f"\033[90m{self.formatTime(record)}\033[0m"

        # 2) 日志级别 — 按级别上色（独立 reset，不污染后续）
        level = f"{self._COLORS.get(raw_level, '')}{raw_level}\033[0m"

        # 3) logger name — 按 name 区分颜色
        if record.name == "intent.trace":
            name = "\033[35mintent.trace\033[0m"
        elif record.name == "chat.trace":
            name = "\033[36mchat.trace\033[0m"
        else:
            name = record.name

        # 4) 消息主体 — intent.trace 按层级上色
        msg = record.getMessage()
        if record.name == "intent.trace":
            msg = self._colorize_intent(msg)

        base = f"{timestamp} [{level}] {name}: {msg}"
        record.levelname = raw_level  # 恢复，避免副作用

        # 5) 追踪字段 — 全部灰色（非关键信息降噪）
        extras: list[str] = []

        def _add_grey(s: str) -> None:
            extras.append(f"\033[90m{s}\033[0m")

        if getattr(record, "request_id", "-") != "-":
            _add_grey(f"rid={record.request_id}")
        if getattr(record, "trace_session_id", "-") != "-":
            _add_grey(f"sid={record.trace_session_id}")
        if getattr(record, "trace_crid", "-") != "-":
            _add_grey(f"crid={record.trace_crid}")
        if getattr(record, "phase_elapsed_ms", -1) != -1:
            _add_grey(f"ms={record.phase_elapsed_ms}")
        ctx = getattr(record, "chat_ctx", "-")
        if ctx and ctx != "-":
            _add_grey(f"ctx={ctx}")
        if extras:
            base += " " + " ".join(extras)

        # 异常信息（如有）
        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            base += f"\n\033[31m{exc_text}\033[0m"

        # 6) 轮次分隔线：prelude 前加开始线，turn_total / sse_turn_total 后加结束线
        phase = getattr(record, "chat_metric_phase", "-")
        if phase == "prelude":
            start_bar = "\033[1;96m══════════════════════════════════════════════════════════════════\033[0m"
            return f"{start_bar}\n{base}"
        if phase in ("turn_total", "sse_turn_total"):
            end_bar = "\033[1;90m──────────────────────────────────────────────────────────────────\033[0m"
            return f"{base}\n{end_bar}"
        return base


def setup_logging(debug: bool = False) -> None:
    """配置根 logger 与 uvicorn 相关 logger。

    生产环境输出 JSON；开发环境输出带颜色的单行文本，更易读。
    """
    level = logging.DEBUG if debug else logging.INFO
    is_dev = os.environ.get("ENVIRONMENT", "development") == "development"

    handler = logging.StreamHandler(sys.stdout)
    if is_dev:
        formatter: logging.Formatter = _ColorFormatter()
    else:
        formatter = JsonFormatter(
            "%(asctime)s %(name)s %(levelname)s %(message)s "
            "%(request_id)s %(trace_session_id)s %(trace_crid)s "
            "%(chat_event)s %(chat_metric_phase)s %(phase_elapsed_ms)s %(chat_ctx)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
            json_ensure_ascii=False,
        )
    handler.setFormatter(formatter)
    handler.addFilter(RequestIdFilter())
    handler.addFilter(ChatTraceFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    root.addHandler(handler)

    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
        lg.setLevel(level)

    # uvicorn.access 每个 HTTP 请求打一行，开发环境也设为 WARNING 降噪
    access_lg = logging.getLogger("uvicorn.access")
    access_lg.handlers.clear()
    access_lg.propagate = True
    access_lg.setLevel(logging.WARNING if is_dev else level)

    # 关闭第三方库的 DEBUG 噪音（openai/httpcore/httpx 会把每个 TCP 握手、
    # TLS 连接、完整 prompt JSON 都打印出来，刷屏严重）
    for noisy in ("openai._base_client", "httpcore", "httpcore.connection",
                  "httpcore.http11", "httpcore.http2", "httpx"):
        logging.getLogger(noisy).setLevel(logging.INFO)


def new_request_id() -> str:
    return str(uuid.uuid4())
