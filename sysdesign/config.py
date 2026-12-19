"""Simulation configuration.

One dataclass holds every knob the simulator exposes. Values are
validated and clamped on update so a bad slider value can never put
the engine into a nonsense state.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

LB_STRATEGIES = ("round_robin", "least_connections", "random", "sticky")
CONSISTENCY_MODES = ("eventual", "strong")
BURST_PATTERNS = ("steady", "spikes")

# field -> (min, max) for numeric clamping
_RANGES = {
    "request_rate": (1.0, 5000.0),
    "read_ratio": (0.0, 1.0),
    "static_ratio": (0.0, 0.95),
    "keyspace": (1, 100_000),
    "zipf": (0.0, 2.0),
    "clients": (1, 10_000),
    "burst_multiplier": (1.0, 20.0),
    "burst_period": (5.0, 600.0),
    "burst_duration": (1.0, 300.0),
    "burst_offset_s": (0.0, 600.0),
    "server_count": (1, 12),
    "server_capacity": (1, 200),
    "app_time_ms": (0.1, 1000.0),
    "request_timeout_s": (0.05, 30.0),
    "cache_size": (0, 100_000),
    "cache_ttl_s": (0.1, 3600.0),
    "cache_time_ms": (0.0, 100.0),
    "db_read_ms": (0.1, 2000.0),
    "db_write_ms": (0.1, 2000.0),
    "db_concurrency": (1, 500),
    "replica_count": (0, 6),
    "replication_lag_s": (0.0, 60.0),
    "shard_count": (1, 16),
    "job_ratio": (0.0, 1.0),
    "worker_count": (0, 50),
    "job_time_s": (0.01, 30.0),
    "rate_limit_rps": (1.0, 10_000.0),
    "rate_limit_burst": (0.0, 10_000.0),
    "cdn_size": (0, 100_000),
    "cdn_ttl_s": (0.1, 3600.0),
    "gateway_time_ms": (0.0, 100.0),
}

_INT_FIELDS = {
    "seed", "keyspace", "clients", "server_count", "server_capacity",
    "cache_size", "db_concurrency", "replica_count", "shard_count",
    "worker_count", "cdn_size",
}

_BOOL_FIELDS = {"cache_enabled", "queue_enabled", "rate_limit_enabled", "cdn_enabled"}


@dataclass
class SimConfig:
    """Every knob the simulator exposes, with sane teaching defaults."""

    seed: int = 42

    # --- request generator ---
    request_rate: float = 300.0        # requests per simulated second
    read_ratio: float = 0.8            # fraction of non-static requests that read
    static_ratio: float = 0.0          # fraction that are static assets (CDN)
    keyspace: int = 1000               # number of distinct keys
    zipf: float = 1.0                  # key popularity skew; 0 = uniform
    clients: int = 50                  # distinct clients (for sticky sessions)
    burst_pattern: str = "steady"      # steady | spikes
    burst_multiplier: float = 4.0      # rate multiplier during a spike
    burst_period: float = 60.0         # seconds between spike starts
    burst_duration: float = 15.0       # seconds each spike lasts
    burst_offset_s: float = 0.0        # phase shift, so spikes can start later

    # --- load balancer + servers ---
    lb_strategy: str = "round_robin"
    server_count: int = 3
    server_capacity: int = 8           # concurrent requests one server holds
    app_time_ms: float = 8.0           # app work before downstream calls
    request_timeout_s: float = 1.5     # max time waiting for a server slot

    # --- cache ---
    cache_enabled: bool = True
    cache_size: int = 200              # entries
    cache_ttl_s: float = 30.0
    cache_time_ms: float = 1.0

    # --- database ---
    db_read_ms: float = 40.0
    db_write_ms: float = 60.0
    db_concurrency: int = 16           # concurrent queries per DB node
    replica_count: int = 2             # replicas per shard
    replication_lag_s: float = 1.0
    consistency: str = "eventual"      # eventual | strong
    shard_count: int = 1

    # --- message queue ---
    queue_enabled: bool = True
    job_ratio: float = 0.25            # fraction of writes that enqueue a job
    worker_count: int = 8
    job_time_s: float = 0.5

    # --- rate limiting (at the gateway) ---
    rate_limit_enabled: bool = False
    rate_limit_rps: float = 500.0
    rate_limit_burst: float = 100.0

    # --- CDN (edge cache for static content) ---
    cdn_enabled: bool = False
    cdn_size: int = 100
    cdn_ttl_s: float = 60.0

    gateway_time_ms: float = 1.0

    def update(self, changes: dict) -> dict:
        """Apply validated changes; return the changes actually applied."""
        applied = {}
        known = {f.name for f in fields(self)}
        for key, value in (changes or {}).items():
            if key not in known:
                continue
            if key == "lb_strategy" and value not in LB_STRATEGIES:
                continue
            if key == "consistency" and value not in CONSISTENCY_MODES:
                continue
            if key == "burst_pattern" and value not in BURST_PATTERNS:
                continue
            if key in _BOOL_FIELDS:
                value = bool(value)
            elif key in _RANGES:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    continue
                low, high = _RANGES[key]
                value = max(low, min(high, value))
                if key in _INT_FIELDS:
                    value = int(round(value))
            elif key in _INT_FIELDS:
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            setattr(self, key, value)
            applied[key] = value
        return applied

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: dict | None) -> "SimConfig":
        cfg = cls()
        if data:
            cfg.update(data)
        return cfg
