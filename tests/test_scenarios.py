"""Metrics math, scenario presets and the concept guide content."""

import pytest

from sysdesign.concepts import CONCEPTS, concept_by_slug
from sysdesign.engine import Simulation
from sysdesign.metrics import Metrics, percentile
from sysdesign.scenarios import SCENARIOS, load_scenario, scenario_names


def test_percentile_nearest_rank():
    values = list(range(1, 101))          # 1..100
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 95
    assert percentile(values, 100) == 100
    assert percentile([], 95) == 0.0
    assert percentile([7], 95) == 7


def test_metrics_window_stats():
    metrics = Metrics()
    for i in range(100):
        metrics.record(now=10.0, latency_s=0.1, ok=True)
    for i in range(25):
        metrics.record(now=10.0, latency_s=0.1, ok=False)
    stats = metrics.window_stats(now=10.0)
    assert stats["error_rate"] == pytest.approx(0.2)
    assert stats["avg_latency_ms"] == pytest.approx(100.0)
    # Throughput counts successes only: 100 over the 10s window.
    assert stats["throughput_rps"] == pytest.approx(10.0)


def test_metrics_window_forgets_old_requests():
    metrics = Metrics()
    metrics.record(now=0.0, latency_s=5.0, ok=False)
    stats = metrics.window_stats(now=100.0)
    assert stats["window_requests"] == 0
    assert stats["error_rate"] == 0.0


def test_every_scenario_loads_and_runs():
    for name in scenario_names():
        sim = Simulation()
        info = load_scenario(sim, name)
        assert info["title"] and info["explanation"]
        sim.advance(20)
        state = sim.state()
        assert state["metrics"]["completed"] > 0, name


def test_scenario_configs_are_valid():
    for name, scenario in SCENARIOS.items():
        sim = Simulation()
        load_scenario(sim, name)
        # Every config key in the preset must be a real config field.
        for key in scenario["config"]:
            assert hasattr(sim.config, key), f"{name}: {key}"


def test_server_dies_scenario_actually_kills():
    sim = Simulation()
    load_scenario(sim, "server_dies")
    sim.advance(12)
    assert sum(1 for s in sim.servers if not s.alive) == 1


def test_primary_dies_scenario_actually_kills():
    sim = Simulation()
    load_scenario(sim, "primary_dies")
    sim.advance(12)
    assert sim.shards[0].primary.alive is False
    assert sim.state()["metrics"]["stale_reads"] > 0


def test_rate_limiting_scenario_rejects_flood():
    sim = Simulation()
    load_scenario(sim, "rate_limiting")
    sim.advance(15)
    state = sim.state()
    assert state["metrics"]["rate_limited"] > 1000
    assert state["metrics"]["error_rate"] < 0.05


def test_queue_backlog_scenario_builds_depth():
    sim = Simulation()
    load_scenario(sim, "queue_backlog")
    sim.advance(15)
    assert sim.state()["queue"]["depth"] > 500
    assert sim.state()["metrics"]["error_rate"] < 0.05


def test_concept_guide_covers_fourteen_concepts():
    assert len(CONCEPTS) == 14
    names = [c["name"] for c in CONCEPTS]
    for expected in ("Scalability", "Availability", "Load Balancing",
                     "Caching", "Database Replication",
                     "Sharding / Partitioning", "Message Queue",
                     "Microservices vs Monolith", "API Gateway",
                     "Rate Limiting", "Statelessness", "CDN"):
        assert expected in names
    assert any("CAP" in n for n in names)
    assert any("Fault Tolerance" in n for n in names)


def test_concept_entries_are_complete_and_honest():
    for concept in CONCEPTS:
        for field in ("slug", "name", "what", "why", "watch", "rule"):
            assert concept[field], f"{concept['slug']} missing {field}"
    simulated = [c for c in CONCEPTS if c["simulated"]]
    assert len(simulated) == 13
    micro = concept_by_slug("microservices")
    assert micro["simulated"] is False
