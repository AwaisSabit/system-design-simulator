"""An in-memory cache with TTL expiry and LRU eviction.

The same class backs the app cache and the CDN edge cache. Counters
are kept here so the hit ratio on screen is always hits / lookups
from real lookups the engine performed — never a made-up number.
"""

from __future__ import annotations

from collections import OrderedDict


class LRUCache:
    """Fixed-size cache; least-recently-used entry evicted when full."""

    def __init__(self, size: int, ttl_s: float):
        self.size = max(0, size)
        self.ttl_s = ttl_s
        self._entries: OrderedDict = OrderedDict()  # key -> stored_at
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.expirations = 0

    def get(self, key, now: float) -> bool:
        """True on a live hit. Expired entries count as misses."""
        stored_at = self._entries.get(key)
        if stored_at is None:
            self.misses += 1
            return False
        if now - stored_at >= self.ttl_s:
            del self._entries[key]
            self.expirations += 1
            self.misses += 1
            return False
        self._entries.move_to_end(key)  # most recently used
        self.hits += 1
        return True

    def peek(self, key, now: float) -> bool:
        """Like get(), but without touching counters or LRU order."""
        stored_at = self._entries.get(key)
        return stored_at is not None and now - stored_at < self.ttl_s

    def put(self, key, now: float) -> None:
        if self.size <= 0:
            return
        if key in self._entries:
            self._entries.move_to_end(key)
        self._entries[key] = now
        while len(self._entries) > self.size:
            self._entries.popitem(last=False)  # evict LRU
            self.evictions += 1

    def invalidate(self, key) -> bool:
        return self._entries.pop(key, None) is not None

    def resize(self, size: int, ttl_s: float) -> None:
        self.size = max(0, size)
        self.ttl_s = ttl_s
        while len(self._entries) > self.size:
            self._entries.popitem(last=False)
            self.evictions += 1

    def clear(self) -> None:
        self._entries.clear()

    @property
    def entries(self) -> int:
        return len(self._entries)

    @property
    def hit_ratio(self) -> float:
        lookups = self.hits + self.misses
        return self.hits / lookups if lookups else 0.0

    def snapshot(self) -> dict:
        return {
            "size": self.size,
            "entries": self.entries,
            "ttl_s": self.ttl_s,
            "hits": self.hits,
            "misses": self.misses,
            "hit_ratio": round(self.hit_ratio, 4),
            "evictions": self.evictions,
            "expirations": self.expirations,
        }
