"""首轮答案缓存能力。"""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Optional

from config.app import CACHE_TTL_SECONDS


def build_cache_key(message: str) -> str:
    return "q:" + " ".join(message.strip().lower().split())[:128]


def get_cached_response(response_cache: OrderedDict, cache_key: str) -> Optional[dict]:
    now = time.time()
    item = response_cache.get(cache_key)
    if not item:
        return None

    if item["expires_at"] <= now:
        response_cache.pop(cache_key, None)
        return None

    response_cache.move_to_end(cache_key)
    cached_payload = item["payload"].copy()
    cached_payload["latency_ms"] = 1
    return cached_payload


def set_cached_response(response_cache: OrderedDict, cache_key: str, payload: dict) -> None:
    if CACHE_TTL_SECONDS <= 0:
        return
    response_cache[cache_key] = {
        "expires_at": time.time() + CACHE_TTL_SECONDS,
        "payload": payload.copy(),
    }
    response_cache.move_to_end(cache_key)
    while len(response_cache) > 200:
        response_cache.popitem(last=False)


__all__ = [
    "build_cache_key",
    "get_cached_response",
    "set_cached_response",
]
