"""The simulation engine.

A deterministic, seeded, tick-based discrete-event simulation. Every
request is a real object that flows through the gateway, load
balancer, a server slot, the cache and/or the database, holding its
server slot while downstream calls run — exactly where real latency
and queueing come from. Nothing on screen is scripted: throughput,
latency, hit ratios and backlogs are all measured from these
requests finishing (or failing).
"""

from __future__ import annotations

import bisect
import math
import random
from dataclasses import dataclass, field

from .cache import LRUCache
from .cdn import CDN, EDGE_HIT_MS
from .config import SimConfig
from .database import Shard, VersionStore, shard_for_key
from .loadbalancer import LoadBalancer, Server
from .metrics import Metrics
from .queueing import MessageQueue
from .ratelimit import TokenBucket

DT = 0.005              # internal step, simulated seconds (5 ms)
DEADLINE_S = 10.0       # client gives up after this long


@dataclass(eq=False)  # identity hash: requests live in server/node sets
class Request:
    id: int
    client_id: int
    kind: str                       # read | write | static
    key: int
    arrival: float
    stage: str = "gateway"
    time_left: float = 0.0
    server: Server | None = None
    db_node: object | None = None
    queue_wait: float = 0.0
    stale: bool = False
    cdn_populate: bool = False
    cache_fetch: bool = False       # this read is fetching for the cache
    done: bool = False


class Simulation:
    def __init__(self, config: SimConfig | None = None):
        self.config = config or SimConfig()
        self._build()

    # ------------------------------------------------------------------
    # construction / reset
    # ------------------------------------------------------------------
    def _build(self) -> None:
        cfg = self.config
        self.rng = random.Random(cfg.seed)
        self.now = 0.0
        self.lb = LoadBalancer(cfg.lb_strategy)
        self.servers = [Server(cfg.server_capacity)
                        for _ in range(cfg.server_count)]
        self.cache = LRUCache(cfg.cache_size, cfg.cache_ttl_s)
        self.cdn = CDN(cfg.cdn_size, cfg.cdn_ttl_s)
        self.rate_limiter = TokenBucket(cfg.rate_limit_rps, cfg.rate_limit_burst)
        self.shards = [Shard(i, cfg.replica_count, cfg.db_concurrency)
                       for i in range(cfg.shard_count)]
        self.versions = VersionStore()
        self.queue = MessageQueue(cfg.worker_count)
        self.metrics = Metrics()
        self.inflight: list[Request] = []
        self.events: list[dict] = []
        self.scheduled: list[tuple] = []   # (time, action, arg)
        self._fetch_inflight: dict[int, int] = {}
        self._next_request_id = 1
        self._rebuild_distributions()

    def reset(self, config: SimConfig | None = None) -> None:
        if config is not None:
            self.config = config
        self._build()

    def _rebuild_distributions(self) -> None:
        cfg = self.config
        weights = [1.0 / (i + 1) ** cfg.zipf for i in range(cfg.keyspace)]
        total = sum(weights)
        cdf, acc = [], 0.0
        for w in weights:
            acc += w / total
            cdf.append(acc)
        cdf[-1] = 1.0
        self._key_cdf = cdf
        cweights = [1.0 / (i + 1) ** 0.8 for i in range(cfg.clients)]
        ctotal = sum(cweights)
        ccdf, acc = [], 0.0
        for w in cweights:
            acc += w / ctotal
            ccdf.append(acc)
        ccdf[-1] = 1.0
        self._client_cdf = ccdf

    def log_event(self, message: str) -> None:
        self.events.append({"t": round(self.now, 1), "message": message})
        self.events = self.events[-50:]

    # ------------------------------------------------------------------
    # live configuration
    # ------------------------------------------------------------------
    def update_config(self, changes: dict) -> dict:
        cfg = self.config
        applied = cfg.update(changes)
        if not applied:
            return applied
        if "lb_strategy" in applied:
            self.lb.strategy = cfg.lb_strategy
        if "server_capacity" in applied:
            for s in self.servers:
                s.capacity = cfg.server_capacity
        if "server_count" in applied:
            self._scale_servers(cfg.server_count)
        if "cache_size" in applied or "cache_ttl_s" in applied:
            self.cache.resize(cfg.cache_size, cfg.cache_ttl_s)
        if "cdn_size" in applied or "cdn_ttl_s" in applied:
            self.cdn.resize(cfg.cdn_size, cfg.cdn_ttl_s)
        if "rate_limit_rps" in applied or "rate_limit_burst" in applied:
            self.rate_limiter.configure(cfg.rate_limit_rps, cfg.rate_limit_burst)
        if "worker_count" in applied:
            self.queue.set_workers(cfg.worker_count, self.now)
        if "replica_count" in applied or "db_concurrency" in applied:
            for shard in self.shards:
                shard.primary.concurrency = cfg.db_concurrency
                for replica in shard.replicas:
                    replica.concurrency = cfg.db_concurrency
                removed = shard.set_replicas(cfg.replica_count,
                                             cfg.db_concurrency)
                for node in removed:
                    self._fail_node_requests(node)
        if "shard_count" in applied:
            self.shards = [Shard(i, cfg.replica_count, cfg.db_concurrency)
                           for i in range(cfg.shard_count)]
            self.log_event(f"Database resharded into {cfg.shard_count} shard(s)")
        if "keyspace" in applied or "zipf" in applied or "clients" in applied:
            self._rebuild_distributions()
        return applied

    def _scale_servers(self, target: int) -> None:
        alive = [s for s in self.servers if s.alive and not s.draining]
        if len(alive) < target:
            # Un-drain first, then add fresh servers.
            for s in self.servers:
                if len(alive) >= target:
                    break
                if s.alive and s.draining:
                    s.draining = False
                    alive.append(s)
            while len(alive) < target:
                server = Server(self.config.server_capacity)
                self.servers.append(server)
                alive.append(server)
            self.log_event(f"Scaled up to {target} server(s)")
        elif len(alive) > target:
            excess = alive[target:]
            for s in excess:
                s.draining = True   # finish current work, take no new
            self.log_event(f"Scaling down to {target} server(s) (draining)")

    # ------------------------------------------------------------------
    # main advance loop
    # ------------------------------------------------------------------
    def advance(self, seconds: float) -> None:
        remaining = max(0.0, seconds)
        while remaining > 1e-9:
            dt = min(DT, remaining)
            self._step(dt)
            remaining -= dt

    def _step(self, dt: float) -> None:
        self._run_scheduled()
        self._generate_arrivals(dt)
        self.queue.advance(dt, self.now)
        self._advance_requests(dt)
        self._admit_waiting()
        self._reap_drained_servers()
        self.metrics.maybe_sample(self.now, {
            "queue_depth": self.queue.depth,
            "cache_hit_ratio": round(self.cache.hit_ratio, 4),
            "cdn_hit_ratio": round(self.cdn.edge.hit_ratio, 4),
            "inflight": len(self.inflight),
        })
        self.now += dt

    def _run_scheduled(self) -> None:
        due = [e for e in self.scheduled if e[0] <= self.now]
        if not due:
            return
        self.scheduled = [e for e in self.scheduled if e[0] > self.now]
        for _, action, arg in due:
            handler = getattr(self, action, None)
            if handler is not None:
                handler(arg)

    # ------------------------------------------------------------------
    # arrivals
    # ------------------------------------------------------------------
    def current_rate(self) -> float:
        cfg = self.config
        rate = cfg.request_rate
        if cfg.burst_pattern == "spikes":
            phase = (self.now + cfg.burst_offset_s) % cfg.burst_period
            if phase < cfg.burst_duration:
                rate *= cfg.burst_multiplier
        return rate

    def _poisson(self, lam: float) -> int:
        if lam <= 0:
            return 0
        if lam < 30:
            limit = math.exp(-lam)
            k, p = 0, 1.0
            while True:
                p *= self.rng.random()
                if p <= limit:
                    return k
                k += 1
        return max(0, round(self.rng.gauss(lam, math.sqrt(lam))))

    def _sample_key(self) -> int:
        return bisect.bisect_left(self._key_cdf, self.rng.random())

    def _sample_client(self) -> int:
        return bisect.bisect_left(self._client_cdf, self.rng.random())

    def _generate_arrivals(self, dt: float) -> None:
        cfg = self.config
        count = self._poisson(self.current_rate() * dt)
        for _ in range(count):
            roll = self.rng.random()
            if roll < cfg.static_ratio:
                kind = "static"
            elif self.rng.random() < cfg.read_ratio:
                kind = "read"
            else:
                kind = "write"
            req = Request(
                id=self._next_request_id,
                client_id=self._sample_client(),
                kind=kind,
                key=self._sample_key(),
                arrival=self.now,
            )
            self._next_request_id += 1
            self._admit(req)

    def _admit(self, req: Request) -> None:
        cfg = self.config
        # Rate limiting happens at the gateway, before anything else.
        if cfg.rate_limit_enabled and not self.rate_limiter.allow(self.now):
            self.metrics.rate_limited += 1
            return
        if req.kind == "static" and cfg.cdn_enabled:
            asset = self._asset_id(req.key)
            if self.cdn.lookup(asset, self.now):
                req.stage = "cdn_hit"
                req.time_left = EDGE_HIT_MS / 1000.0
                self.inflight.append(req)
                return
            req.cdn_populate = True
        req.stage = "gateway"
        req.time_left = cfg.gateway_time_ms / 1000.0
        self.inflight.append(req)

    def _asset_id(self, key: int) -> int:
        assets = max(10, self.config.keyspace // 5)
        return key % assets

    # ------------------------------------------------------------------
    # request progression
    # ------------------------------------------------------------------
    def _jitter(self) -> float:
        return self.rng.uniform(0.6, 1.6)

    def _advance_requests(self, dt: float) -> None:
        survivors = []
        for req in self.inflight:
            if req.done:
                continue
            if self.now - req.arrival > DEADLINE_S:
                self._finish(req, ok=False)
                continue
            if req.stage == "server_queue":
                req.queue_wait += dt
                if req.queue_wait > self.config.request_timeout_s:
                    if req.server is not None and req in req.server.queue:
                        req.server.queue.remove(req)
                    self._finish(req, ok=False)
                    continue
                survivors.append(req)
                continue
            if req.stage == "db_queue":
                survivors.append(req)
                continue
            req.time_left -= dt
            if req.time_left > 0:
                survivors.append(req)
                continue
            # Stage finished — transition (may finish the request).
            self._transition(req)
            if not req.done:
                survivors.append(req)
        self.inflight = survivors

    def _transition(self, req: Request) -> None:
        cfg = self.config
        if req.stage == "cdn_hit":
            self._finish(req, ok=True)
        elif req.stage == "gateway":
            server = self.lb.choose(self.servers, req.client_id, self.rng)
            if server is None:
                self._finish(req, ok=False)   # no server alive: 503
                return
            req.server = server
            if server.has_free_slot():
                self._start_app(req)
            else:
                req.stage = "server_queue"
                req.queue_wait = 0.0
                server.queue.append(req)
        elif req.stage == "app":
            self._downstream(req)
        elif req.stage == "cache":
            if self.cache.get(req.key, self.now):
                self._finish(req, ok=True)
            else:
                if self._fetch_inflight.get(req.key, 0) > 0:
                    # Another request is already fetching this key and
                    # we still went to the database: a stampede miss.
                    self.metrics.stampede_misses += 1
                req.cache_fetch = True
                self._fetch_inflight[req.key] = \
                    self._fetch_inflight.get(req.key, 0) + 1
                self._start_db(req, write=False)
        elif req.stage == "db":
            self._db_done(req)
        elif req.stage == "inline_job":
            self._finish(req, ok=True)
        else:  # pragma: no cover - defensive
            self._finish(req, ok=True)

    def _start_app(self, req: Request) -> None:
        req.server.active.add(req)
        req.stage = "app"
        req.time_left = self.config.app_time_ms / 1000.0 * self._jitter()

    def _downstream(self, req: Request) -> None:
        cfg = self.config
        if req.kind == "write":
            self._start_db(req, write=True)
        elif req.kind == "static":
            self._start_db(req, write=False)      # origin fetch
        elif cfg.cache_enabled:
            req.stage = "cache"
            req.time_left = cfg.cache_time_ms / 1000.0
        else:
            self._start_db(req, write=False)

    def _start_db(self, req: Request, write: bool) -> None:
        cfg = self.config
        shard = self.shards[shard_for_key(req.key, len(self.shards))]
        if write:
            node = shard.primary if shard.primary.alive else None
        else:
            node = shard.read_node(cfg.consistency)
        if node is None:
            self._finish(req, ok=False)
            return
        req.db_node = node
        req.stale = (
            not write
            and node.role == "replica"
            and self.versions.is_stale(req.key, self.now,
                                       cfg.replication_lag_s)
        )
        base_ms = cfg.db_write_ms if write else cfg.db_read_ms
        req.time_left = base_ms / 1000.0 * self._jitter()
        if node.has_free_slot():
            node.active.add(req)
            req.stage = "db"
        else:
            req.stage = "db_queue"
            node.queue.append(req)

    def _db_done(self, req: Request) -> None:
        cfg = self.config
        node = req.db_node
        if node is not None:
            node.active.discard(req)
            node.queries += 1
            req.db_node = None
        self.metrics.db_queries += 1
        if req.kind == "write":
            self.versions.record_write(req.key, self.now)
            if cfg.cache_enabled:
                self.cache.invalidate(req.key)
            if self.rng.random() < cfg.job_ratio:
                if cfg.queue_enabled:
                    self.queue.enqueue(self.now,
                                       cfg.job_time_s * self._jitter())
                    self._finish(req, ok=True)
                else:
                    # No queue: the slow job runs inline, holding the
                    # server slot and the user's request with it.
                    req.stage = "inline_job"
                    req.time_left = cfg.job_time_s * self._jitter()
                return
            self._finish(req, ok=True)
            return
        # read / static origin fetch
        if req.cache_fetch:
            self.cache.put(req.key, self.now)
            self._fetch_inflight[req.key] -= 1
            if self._fetch_inflight[req.key] <= 0:
                del self._fetch_inflight[req.key]
            req.cache_fetch = False
        if req.cdn_populate:
            self.cdn.store(self._asset_id(req.key), self.now)
            req.cdn_populate = False
        if req.stale:
            self.metrics.stale_reads += 1
        self._finish(req, ok=True)

    def _finish(self, req: Request, ok: bool) -> None:
        if req.done:
            return
        req.done = True
        if req.cache_fetch:
            self._fetch_inflight[req.key] = \
                self._fetch_inflight.get(req.key, 1) - 1
            if self._fetch_inflight[req.key] <= 0:
                self._fetch_inflight.pop(req.key, None)
            req.cache_fetch = False
        if req.db_node is not None:
            req.db_node.active.discard(req)
            if req in req.db_node.queue:
                req.db_node.queue.remove(req)
            req.db_node = None
        if req.server is not None:
            req.server.active.discard(req)
            if ok:
                req.server.served += 1
        self.metrics.record(self.now, self.now - req.arrival, ok)

    def _fail_node_requests(self, node) -> None:
        for req in list(self.inflight):
            if req.db_node is node and not req.done:
                self._finish(req, ok=False)
        node.active.clear()
        node.queue.clear()

    def _admit_waiting(self) -> None:
        for server in self.servers:
            while server.queue and server.has_free_slot() and server.alive:
                req = server.queue.popleft()
                if not req.done:
                    self._start_app(req)
        for shard in self.shards:
            for node in [shard.primary, *shard.replicas]:
                while node.queue and node.has_free_slot() and node.alive:
                    req = node.queue.popleft()
                    if not req.done:
                        node.active.add(req)
                        req.stage = "db"

    def _reap_drained_servers(self) -> None:
        self.servers = [
            s for s in self.servers
            if not (s.draining and not s.active and not s.queue)
        ]

    # ------------------------------------------------------------------
    # failure injection
    # ------------------------------------------------------------------
    def schedule(self, at_time: float, action: str, arg=None) -> None:
        """Schedule an engine action (used by scenarios)."""
        self.scheduled.append((at_time, action, arg))

    def kill_server(self, server_id: int | None = None) -> bool:
        """Kill a server mid-run. Its in-flight and queued requests
        fail; the load balancer routes new requests around it."""
        target = None
        for s in self.servers:
            if s.alive and (server_id is None or s.id == server_id):
                target = s
                break
        if target is None:
            return False
        target.alive = False
        target.draining = False
        victims = [r for r in self.inflight if r.server is target]
        for req in victims:
            target.failed += 1
            self._finish(req, ok=False)
        target.active.clear()
        target.queue.clear()
        self.log_event(
            f"Server {target.id} died — {len(victims)} request(s) failed, "
            "load balancer routing around it")
        return True

    def revive_server(self, server_id: int | None = None) -> bool:
        for s in self.servers:
            if not s.alive and (server_id is None or s.id == server_id):
                s.alive = True
                self.log_event(f"Server {s.id} is back online")
                return True
        return False

    def kill_primary(self, shard_id: int = 0) -> bool:
        """Kill a shard's primary. Writes and strong reads to that
        shard fail; eventual reads keep serving from replicas and
        grow staler — the CAP trade-off, live."""
        if not (0 <= shard_id < len(self.shards)):
            return False
        primary = self.shards[shard_id].primary
        if not primary.alive:
            return False
        primary.alive = False
        self._fail_node_requests(primary)
        self.log_event(
            f"Primary database (shard {shard_id}) died — writes failing, "
            "replicas still serving reads")
        return True

    def revive_primary(self, shard_id: int = 0) -> bool:
        if not (0 <= shard_id < len(self.shards)):
            return False
        primary = self.shards[shard_id].primary
        if primary.alive:
            return False
        primary.alive = True
        self.log_event(f"Primary database (shard {shard_id}) is back")
        return True

    def expire_hot_keys(self, count: int = 5) -> int:
        """Expire the hottest cache keys at once (stampede trigger)."""
        expired = 0
        for key in range(min(count, self.config.keyspace)):
            if self.cache.invalidate(key):
                expired += 1
        self.log_event(
            f"Hottest {count} cache keys expired — watch the database")
        return expired

    # ------------------------------------------------------------------
    # snapshot for the UI / API
    # ------------------------------------------------------------------
    def state(self) -> dict:
        stage_counts: dict[str, int] = {}
        for req in self.inflight:
            stage_counts[req.stage] = stage_counts.get(req.stage, 0) + 1
        return {
            "now": round(self.now, 2),
            "config": self.config.to_dict(),
            "current_rate": round(self.current_rate(), 1),
            "metrics": self.metrics.snapshot(self.now),
            "servers": [s.snapshot() for s in self.servers],
            "cache": {**self.cache.snapshot(),
                      "enabled": self.config.cache_enabled},
            "cdn": {**self.cdn.snapshot(),
                    "enabled": self.config.cdn_enabled},
            "rate_limiter": {**self.rate_limiter.snapshot(),
                             "enabled": self.config.rate_limit_enabled},
            "shards": [s.snapshot() for s in self.shards],
            "queue": {**self.queue.snapshot(),
                      "enabled": self.config.queue_enabled},
            "inflight": len(self.inflight),
            "stage_counts": stage_counts,
            "history": self.metrics.history[-120:],
            "events": self.events[-20:],
        }
