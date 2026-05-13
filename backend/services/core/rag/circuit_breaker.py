"""
RAG 检索链简易熔断。

大白话解释：
- 短时间内连续报错太多，就先"断路"一小段时间，不再继续打检索链路。
- 断路期间直接走无检索兜底，优先保住可用性，避免把接口拖慢或拖挂。
"""

from __future__ import annotations

import threading
import time
from typing import Optional

from config.app import RAG_CIRCUIT_FAILURE_THRESHOLD, RAG_CIRCUIT_OPEN_SECONDS


class RAGCircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = RAG_CIRCUIT_FAILURE_THRESHOLD,
        open_seconds: int = RAG_CIRCUIT_OPEN_SECONDS,
    ):
        self._failure_threshold = max(1, failure_threshold)
        self._open_seconds = max(5, open_seconds)
        self._failures = 0
        self._opened_until: float = 0.0
        self._lock = threading.Lock()

    def is_open(self) -> bool:
        with self._lock:
            if self._opened_until <= 0:
                return False
            if time.monotonic() >= self._opened_until:
                # 到了恢复时间就自动闭合，失败计数也归零，重新观察系统状态。
                self._opened_until = 0.0
                self._failures = 0
                return False
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_until = 0.0

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self._failure_threshold:
                # 连续失败达到阈值才打开熔断，避免偶发抖动触发过度保护。
                self._opened_until = time.monotonic() + float(self._open_seconds)
                self._failures = 0


_singleton: Optional[RAGCircuitBreaker] = None
_singleton_lock = threading.Lock()


def get_rag_circuit() -> RAGCircuitBreaker:
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            _singleton = RAGCircuitBreaker()
        return _singleton
