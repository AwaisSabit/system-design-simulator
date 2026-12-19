"""Named scenarios: full configurations from everyday systems.

Each scenario loads a complete configuration, explains the concept
in plain words with a real-world example, and says what to watch
to try. Some schedule a failure a few seconds in, so the lesson
happens in front of you instead of being described.
"""

from __future__ import annotations

from .config import SimConfig
from .engine import Simulation

SCENARIOS: dict[str, dict] = {
    "lunch_rush": {
        "title": "Restaurant lunch rush",
        "concept": "Scalability + Caching + Message Queue",
        "explanation": (
            "Lunch time at a restaurant ordering platform: hundreds of "
            "customers open menus at once (reads), some place orders "
            "(writes). Menu reads are served from cache, menu images "
            "from the CDN, and each order drops a job in the queue for "
            "the kitchen notification workers instead of making the "
            "customer wait."
        ),
        "watch": "Throughput holding near the arrival rate, cache and CDN "
                 "hit ratios climbing, queue depth staying small.",
        "try": "Kill a server mid-rush. Then turn the cache off and "
               "watch database queries and latency jump.",
        "config": {
            "request_rate": 600, "read_ratio": 0.85, "static_ratio": 0.3,
            "server_count": 3, "cache_enabled": True, "cache_size": 300,
            "cdn_enabled": True, "queue_enabled": True,
            "worker_count": 18, "job_ratio": 0.6, "job_time_s": 0.4,
            "replica_count": 2,
        },
        "events": [],
    },
    "checkin_spike": {
        "title": "Morning check-in spike",
        "concept": "Scalability (bursts) + Load Balancing",
        "explanation": (
            "At 9 AM everyone checks in within the same minutes. "
            "An office attendance system is quiet, then spikes hard, "
            "then quiet again. The system must survive the spike "
            "without paying for peak capacity all day."
        ),
        "watch": "Error rate and p95 latency during each spike, server "
                 "queues filling, then draining when the spike passes.",
        "try": "Add servers before a spike. Compare round-robin with "
               "least-connections during the spike.",
        "config": {
            "request_rate": 100, "read_ratio": 0.4, "static_ratio": 0.0,
            "burst_pattern": "spikes", "burst_multiplier": 5.0,
            "burst_period": 45.0, "burst_duration": 12.0,
            "burst_offset_s": 33.0, "job_ratio": 0.1, "worker_count": 10,
            "server_count": 3, "cache_enabled": True,
        },
        "events": [],
    },
    "cache_stampede": {
        "title": "Cache stampede",
        "concept": "Caching (and its danger)",
        "explanation": (
            "One menu is extremely popular. While it sits in cache, "
            "the database rests. The moment it expires, hundreds of "
            "requests miss at the same time and all hit the database "
            "together — a stampede. Short TTLs on hot keys cause this "
            "in real systems."
        ),
        "watch": "Database queries spiking every time the hot keys "
                 "expire, stampede misses counter climbing.",
        "try": "Press 'Expire hot keys'. Then raise the TTL and watch "
               "the spikes calm down.",
        "config": {
            "request_rate": 500, "read_ratio": 0.95, "static_ratio": 0.0,
            "keyspace": 60, "zipf": 1.4, "cache_enabled": True,
            "cache_size": 60, "cache_ttl_s": 6.0, "server_count": 3,
        },
        "events": [],
    },
    "server_dies": {
        "title": "A server dies at peak",
        "concept": "Availability + Reliability / Fault Tolerance",
        "explanation": (
            "Hardware dies; that is normal, not bad luck. With three "
            "servers behind a load balancer, one dying should cost a "
            "few failed requests, not the whole website. Watch it "
            "happen about eight seconds in."
        ),
        "watch": "A small error blip when the server dies, then "
                 "throughput recovering as the load balancer routes "
                 "around it.",
        "try": "Revive the server. Then kill servers until none are "
               "left and watch every request fail.",
        "config": {
            "request_rate": 420, "read_ratio": 0.8, "static_ratio": 0.1,
            "server_count": 3, "server_capacity": 10, "worker_count": 12,
            "cache_enabled": True, "cdn_enabled": True,
        },
        "events": [(8.0, "kill_server", None)],
    },
    "queue_backlog": {
        "title": "Queue backlog",
        "concept": "Message Queue",
        "explanation": (
            "Every order sends a notification job to the queue, but "
            "only two workers are processing them. Jobs arrive faster "
            "than workers finish, so the backlog grows. Customers "
            "still get fast responses — the queue absorbs the burst — "
            "but notifications fall further and further behind."
        ),
        "watch": "Queue depth climbing, average job wait growing, "
                 "while request latency stays healthy.",
        "try": "Add workers and watch the backlog drain. Then turn "
               "the queue off and watch request latency explode "
               "because the slow job runs inline.",
        "config": {
            "request_rate": 400, "read_ratio": 0.5, "static_ratio": 0.0,
            "server_count": 4, "queue_enabled": True,
            "job_ratio": 0.9, "worker_count": 2, "job_time_s": 0.8,
        },
        "events": [],
    },
    "hot_shard": {
        "title": "Hot shard",
        "concept": "Sharding / Partitioning",
        "explanation": (
            "The database is split into four shards by key. But a few "
            "keys are far hotter than the rest, and they happen to "
            "land on the same shard. That shard queues while the "
            "others idle — sharding only helps if the load spreads."
        ),
        "watch": "One shard's primary queue and load far above the "
                 "others, p95 latency dragged up by that shard.",
        "try": "Turn the cache on to shield the database. Or add "
               "more shards and see whether the heat spreads.",
        "config": {
            "request_rate": 450, "read_ratio": 0.7, "static_ratio": 0.0,
            "keyspace": 200, "zipf": 1.6, "cache_enabled": False,
            "shard_count": 4, "replica_count": 1, "server_count": 4,
            "db_concurrency": 12, "worker_count": 16, "job_ratio": 0.15,
        },
        "events": [],
    },
    "primary_dies": {
        "title": "Primary database dies (CAP)",
        "concept": "Consistency — CAP Theorem + Replication",
        "explanation": (
            "The primary database dies about eight seconds in. In "
            "eventual mode, replicas keep serving reads — available, "
            "but staler every second — while writes fail. Switch to "
            "strong consistency and reads fail too, because strong "
            "reads refuse to answer without the primary. That choice "
            "is the CAP trade-off."
        ),
        "watch": "Writes failing, stale reads climbing in eventual "
                 "mode; read errors appearing in strong mode.",
        "try": "Switch consistency while the primary is down. Then "
               "revive the primary and watch the system heal.",
        "config": {
            "request_rate": 400, "read_ratio": 0.75, "static_ratio": 0.0,
            "server_count": 3, "cache_enabled": False,
            "replica_count": 2, "replication_lag_s": 1.5,
            "consistency": "eventual",
        },
        "events": [(8.0, "kill_primary", 0)],
    },
    "rate_limiting": {
        "title": "Rate limiting at the gateway",
        "concept": "Rate Limiting + API Gateway",
        "explanation": (
            "A flood of traffic — a bot, a bug, or a viral moment — "
            "hits the API gateway at more than double the safe rate. "
            "The token bucket lets the safe rate through and rejects "
            "the rest with 429s, so the servers behind it stay "
            "healthy for real customers."
        ),
        "watch": "Rate-limited count climbing while server error "
                 "rate and latency stay calm.",
        "try": "Turn rate limiting off mid-flood and watch the "
               "servers collapse under queue timeouts.",
        "config": {
            "request_rate": 1400, "read_ratio": 0.85, "static_ratio": 0.1,
            "server_count": 3, "cache_enabled": True, "cdn_enabled": True,
            "rate_limit_enabled": True, "rate_limit_rps": 550,
            "rate_limit_burst": 150,
        },
        "events": [],
    },
    "cdn_images": {
        "title": "CDN serves the menu images",
        "concept": "CDN",
        "explanation": (
            "Most of a restaurant platform's traffic is menu photos — "
            "static files that rarely change. The CDN keeps copies at "
            "the edge, close to customers, so image requests are "
            "answered in milliseconds and never touch the app servers."
        ),
        "watch": "CDN hit ratio climbing, origin fetches staying "
                 "small, server load dropping.",
        "try": "Turn the CDN off and watch the same image traffic "
               "land on the app servers and database.",
        "config": {
            "request_rate": 800, "read_ratio": 0.8, "static_ratio": 0.65,
            "server_count": 3, "cache_enabled": True,
            "cdn_enabled": True, "cdn_size": 150, "cdn_ttl_s": 45.0,
        },
        "events": [],
    },
}


def scenario_names() -> list[str]:
    return list(SCENARIOS.keys())


def load_scenario(sim: Simulation, name: str) -> dict:
    """Reset the simulation to a scenario; returns its public info."""
    scenario = SCENARIOS[name]
    config = SimConfig.from_dict(scenario["config"])
    sim.reset(config)
    for at_time, action, arg in scenario["events"]:
        sim.schedule(at_time, action, arg)
    sim.log_event(f"Scenario loaded: {scenario['title']}")
    return public_info(name)


def public_info(name: str) -> dict:
    scenario = SCENARIOS[name]
    return {
        "name": name,
        "title": scenario["title"],
        "concept": scenario["concept"],
        "explanation": scenario["explanation"],
        "watch": scenario["watch"],
        "try": scenario["try"],
    }


def all_public_info() -> list[dict]:
    return [public_info(name) for name in SCENARIOS]
