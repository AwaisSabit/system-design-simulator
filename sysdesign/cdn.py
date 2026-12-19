"""CDN: an edge cache for static content, close to the customer.

Static requests (menu images, CSS, JS) check the edge cache first.
A hit is served in a few milliseconds and never touches your servers.
A miss goes to the origin (load balancer, app server, database) once,
then the edge keeps a copy until its TTL expires. The origin offload
you see is exactly the edge hit ratio the engine measured.
"""

from __future__ import annotations

from .cache import LRUCache

EDGE_HIT_MS = 4.0      # serving from the edge, close to the customer
EDGE_MISS_MS = 2.0     # edge lookup time before going to origin


class CDN:
    def __init__(self, size: int, ttl_s: float):
        self.edge = LRUCache(size, ttl_s)
        self.origin_fetches = 0

    def lookup(self, key, now: float) -> bool:
        """True if the edge can serve this static asset right now."""
        return self.edge.get(key, now)

    def store(self, key, now: float) -> None:
        self.origin_fetches += 1
        self.edge.put(key, now)

    def resize(self, size: int, ttl_s: float) -> None:
        self.edge.resize(size, ttl_s)

    def snapshot(self) -> dict:
        snap = self.edge.snapshot()
        snap["origin_fetches"] = self.origin_fetches
        snap["offload_ratio"] = snap["hit_ratio"]
        return snap
