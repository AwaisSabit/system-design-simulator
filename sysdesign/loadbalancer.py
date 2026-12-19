"""App servers and the load balancer that spreads requests across them.

A server holds a fixed number of concurrent requests (its capacity).
Requests beyond that wait in the server's own queue — that queue is
where latency comes from when a server is overloaded.

Load-balancing strategies:
- round_robin:        cycle through the alive servers in order.
- least_connections:  send to the server with the least work right now.
- random:             pick an alive server at random.
- sticky:             pin each client to one server (sessions). Shows
                      why stateless servers balance better: one heavy
                      client can overload its pinned server while the
                      others sit idle.
"""

from __future__ import annotations

import random
from collections import deque


class Server:
    """One app server with a concurrency capacity and a waiting queue."""

    _next_id = 1

    def __init__(self, capacity: int):
        self.id = Server._next_id
        Server._next_id += 1
        self.capacity = capacity
        self.alive = True
        self.draining = False      # scale-down: finish work, take no new
        self.active: set = set()   # requests currently holding a slot
        self.queue: deque = deque()  # requests waiting for a slot
        self.served = 0            # completed requests (lifetime)
        self.failed = 0            # requests that died with this server

    @property
    def load(self) -> float:
        """Fraction of capacity in use, 0..1 (queue not counted)."""
        if self.capacity <= 0:
            return 0.0
        return len(self.active) / self.capacity

    @property
    def busy(self) -> int:
        """Active + queued: the number least-connections looks at."""
        return len(self.active) + len(self.queue)

    def has_free_slot(self) -> bool:
        return len(self.active) < self.capacity

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "alive": self.alive,
            "draining": self.draining,
            "capacity": self.capacity,
            "active": len(self.active),
            "queued": len(self.queue),
            "load": round(self.load, 3),
            "served": self.served,
            "failed": self.failed,
        }


class LoadBalancer:
    """Chooses which alive server gets the next request."""

    def __init__(self, strategy: str = "round_robin"):
        self.strategy = strategy
        self._rr_index = 0
        self.routed = 0

    def choose(self, servers: list[Server], client_id: int,
               rng: random.Random) -> Server | None:
        alive = [s for s in servers if s.alive and not s.draining]
        if not alive:
            return None
        self.routed += 1
        if self.strategy == "least_connections":
            return min(alive, key=lambda s: (s.busy, s.id))
        if self.strategy == "random":
            return rng.choice(alive)
        if self.strategy == "sticky":
            # Same client, same server — as long as it stays alive.
            return alive[client_id % len(alive)]
        # round_robin (default)
        server = alive[self._rr_index % len(alive)]
        self._rr_index += 1
        return server
