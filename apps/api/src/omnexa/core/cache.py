"""Small in-process TTL cache (Phase 30).

Bounded size (LRU eviction), per-entry TTL, hit/miss/eviction stats.
Per-process only: entries are not shared across workers and vanish on
restart. Suitable for safe, repeatable reads (e.g. public web-search
results); never cache per-tenant or per-user data in a shared instance
unless the key includes that scope.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")


# Generic[...] (not PEP 695 syntax): the pinned mypy 1.8 cannot type-check
# `class TTLCache[K, V]` yet.
class TTLCache(Generic[K, V]):  # noqa: UP046
    """Thread-safe LRU cache with a fixed TTL per entry."""

    def __init__(
        self,
        *,
        maxsize: int = 256,
        ttl_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be > 0")
        self._maxsize = maxsize
        self._ttl = ttl_seconds
        self._clock = clock
        self._entries: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._expirations = 0

    def get(self, key: K) -> V | None:
        """Return the cached value, or None on miss/expiry.

        (Caching ``None`` itself is therefore indistinguishable from a
        miss; callers should cache non-None values.)
        """
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self._misses += 1
                return None
            expires_at, value = entry
            if expires_at <= now:
                del self._entries[key]
                self._expirations += 1
                self._misses += 1
                return None
            self._entries.move_to_end(key)
            self._hits += 1
            return value

    def set(self, key: K, value: V) -> None:
        now = self._clock()
        with self._lock:
            self._entries[key] = (now + self._ttl, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._maxsize:
                self._entries.popitem(last=False)
                self._evictions += 1

    def delete(self, key: K) -> bool:
        with self._lock:
            return self._entries.pop(key, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def stats(self) -> dict[str, int | float]:
        with self._lock:
            return {
                "size": len(self._entries),
                "maxsize": self._maxsize,
                "ttl_seconds": self._ttl,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
                "expirations": self._expirations,
            }
