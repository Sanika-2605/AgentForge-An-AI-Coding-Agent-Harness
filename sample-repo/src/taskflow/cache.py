"""TTL-aware LRU Cache (contains deliberate edge-case bugs for benchmarking)."""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Any, Callable


class LRUCache:
    """In-memory LRU cache with optional per-entry TTL expiration.

    Expected behavior:
    - capacity must be an int >= 0 (reject bool or negative with ValueError).
    - capacity == 0 acts as a no-op cache: put() stores nothing, get() returns default.
    - default_ttl, if not None, must be > 0 (otherwise raise ValueError).
    - clock is an injectable callable returning current time in seconds (float).
    - Cache must safely store None as a legitimate cached value.
    - get(key, default=None): returns default if missing or expired; removes expired entry;
      refreshes key as most-recently-used on hit.
    - put(key, value, ttl=None): if ttl is provided and <= 0, raise ValueError;
      updating an existing key refreshes its recency & TTL WITHOUT evicting another key;
      before evicting LRU entry for capacity, purge expired entries first.
    - __len__(): returns number of non-expired entries.
    - __contains__(key): returns True iff key exists and is not expired (does NOT refresh LRU).
    - keys(): returns list of non-expired keys ordered from least-recently-used to most-recently-used.
    """

    def __init__(
        self,
        capacity: int,
        default_ttl: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity = capacity
        self.default_ttl = default_ttl
        self.clock = clock
        self._store: OrderedDict[Any, tuple[Any, float | None]] = OrderedDict()

    def get(self, key: Any, default: Any = None) -> Any:
        entry = self._store.get(key)
        if entry is None:
            return default
        value, _expires_at = entry
        # BUG: ignores expiration, fails on None value distinction, does not move to end
        if value is None:
            return default
        return value

    def put(self, key: Any, value: Any, ttl: float | None = None) -> None:
        # BUG: crashes when capacity == 0, evicts even when updating existing key, ignores TTL
        if len(self._store) >= self.capacity:
            self._store.popitem(last=False)
        effective_ttl = self.default_ttl if ttl is None else ttl
        expires_at = None if effective_ttl is None else self.clock() + effective_ttl
        self._store[key] = (value, expires_at)

    def __len__(self) -> int:
        return len(self._store)

    def __contains__(self, key: object) -> bool:
        return key in self._store

    def keys(self) -> list[Any]:
        return list(self._store.keys())
