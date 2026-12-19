"""Database: shards, each with one primary and read replicas.

Writes always go to the shard's primary. Reads go to the primary in
strong consistency mode, or to a replica in eventual mode. A replica
only sees writes older than the replication lag, so an eventual read
can honestly return a stale version — the engine counts those.

Every DB node has a concurrency limit; queries beyond it queue at the
node. That is what makes a hot shard hurt: its node queues while the
other shards sit idle.

Version tracking: each key keeps the list of times its writes
completed on the primary. Primary version = number of writes.
Replica version at time t = writes completed before t - lag.
"""

from __future__ import annotations

import bisect
import zlib
from collections import deque


def shard_for_key(key: int, shard_count: int) -> int:
    """Stable hash routing: same key, same shard, every run."""
    return zlib.crc32(str(key).encode()) % max(1, shard_count)


class DBNode:
    """One database node (a primary or a replica) with a query queue."""

    def __init__(self, shard_id: int, role: str, concurrency: int):
        self.shard_id = shard_id
        self.role = role            # "primary" | "replica"
        self.concurrency = concurrency
        self.alive = True
        self.active: set = set()
        self.queue: deque = deque()
        self.queries = 0            # completed queries (lifetime)

    @property
    def load(self) -> float:
        if self.concurrency <= 0:
            return 0.0
        return len(self.active) / self.concurrency

    def has_free_slot(self) -> bool:
        return len(self.active) < self.concurrency

    def snapshot(self) -> dict:
        return {
            "role": self.role,
            "alive": self.alive,
            "active": len(self.active),
            "queued": len(self.queue),
            "load": round(self.load, 3),
            "queries": self.queries,
        }


class Shard:
    """One shard: a primary plus its replicas, round-robin read pick."""

    def __init__(self, shard_id: int, replica_count: int, concurrency: int):
        self.id = shard_id
        self.primary = DBNode(shard_id, "primary", concurrency)
        self.replicas = [DBNode(shard_id, "replica", concurrency)
                         for _ in range(replica_count)]
        self._rr = 0

    def read_node(self, consistency: str) -> DBNode | None:
        """Pick the node a read should go to, or None if it must fail.

        Strong reads need the primary. Eventual reads prefer a live
        replica and fall back to the primary if every replica is down.
        """
        if consistency == "strong":
            return self.primary if self.primary.alive else None
        live = [r for r in self.replicas if r.alive]
        if live:
            node = live[self._rr % len(live)]
            self._rr += 1
            return node
        return self.primary if self.primary.alive else None

    def set_replicas(self, count: int, concurrency: int) -> list[DBNode]:
        """Grow/shrink the replica set. Returns removed nodes."""
        removed = []
        while len(self.replicas) < count:
            self.replicas.append(DBNode(self.id, "replica", concurrency))
        while len(self.replicas) > count:
            removed.append(self.replicas.pop())
        return removed

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "primary": self.primary.snapshot(),
            "replicas": [r.snapshot() for r in self.replicas],
            "queries": self.primary.queries
                       + sum(r.queries for r in self.replicas),
        }


class VersionStore:
    """Write history per key, used to decide stale reads honestly."""

    def __init__(self):
        self._writes: dict[int, list[float]] = {}

    def record_write(self, key: int, when: float) -> int:
        times = self._writes.setdefault(key, [])
        times.append(when)
        return len(times)

    def primary_version(self, key: int) -> int:
        return len(self._writes.get(key, ()))

    def replica_version(self, key: int, now: float, lag_s: float) -> int:
        times = self._writes.get(key)
        if not times:
            return 0
        return bisect.bisect_right(times, now - lag_s)

    def is_stale(self, key: int, now: float, lag_s: float) -> bool:
        return self.replica_version(key, now, lag_s) < self.primary_version(key)
