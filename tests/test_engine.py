"""Engine behaviour: determinism, scaling, failures, traffic shape."""

from sysdesign.config import SimConfig
from sysdesign.engine import Simulation


def test_same_seed_same_numbers():
    a = Simulation(SimConfig(seed=123, request_rate=400))
    b = Simulation(SimConfig(seed=123, request_rate=400))
    a.advance(15)
    b.advance(15)
    assert a.state()["metrics"] == b.state()["metrics"]
    assert a.state()["cache"] == b.state()["cache"]
    assert a.state()["queue"] == b.state()["queue"]


def test_different_seed_different_numbers():
    a = Simulation(SimConfig(seed=1, request_rate=400))
    b = Simulation(SimConfig(seed=2, request_rate=400))
    a.advance(15)
    b.advance(15)
    assert a.state()["metrics"]["completed"] != b.state()["metrics"]["completed"]


def test_throughput_tracks_arrival_rate_when_healthy():
    sim = Simulation(SimConfig(request_rate=300, server_count=4))
    sim.advance(20)
    throughput = sim.state()["metrics"]["throughput_rps"]
    assert 270 < throughput < 330


def test_killed_server_gets_no_new_requests():
    sim = Simulation(SimConfig(request_rate=400, server_count=3))
    sim.advance(5)
    victim = sim.servers[0]
    served_at_kill = victim.served
    assert sim.kill_server(victim.id) is True
    sim.advance(10)
    assert victim.served == served_at_kill
    assert victim.active == set() and len(victim.queue) == 0
    # The survivors carried the load.
    assert sim.state()["metrics"]["throughput_rps"] > 300


def test_killing_all_servers_fails_everything():
    sim = Simulation(SimConfig(request_rate=200, server_count=2))
    sim.advance(5)
    sim.kill_server()
    sim.kill_server()
    sim.advance(10)
    assert sim.state()["metrics"]["error_rate"] > 0.95
    assert sim.state()["metrics"]["throughput_rps"] < 10


def test_revive_server_restores_capacity():
    sim = Simulation(SimConfig(request_rate=350, server_count=2))
    sim.advance(5)
    sim.kill_server()
    sim.advance(5)
    assert sim.state()["metrics"]["error_rate"] > 0.05  # hurting
    assert sim.revive_server() is True
    sim.advance(15)   # let the error window clear
    assert sim.state()["metrics"]["error_rate"] < 0.05


def test_burst_pattern_spikes_rate():
    sim = Simulation(SimConfig(
        request_rate=100, burst_pattern="spikes", burst_multiplier=5,
        burst_period=45, burst_duration=12, burst_offset_s=33))
    sim.advance(5)
    assert sim.current_rate() == 100
    sim.advance(10)   # now inside the spike window
    assert sim.current_rate() == 500


def test_read_write_mix_is_respected():
    # All writes: every request must reach the database primary.
    sim = Simulation(SimConfig(request_rate=200, read_ratio=0.0,
                               cache_enabled=True, server_count=4))
    sim.advance(15)
    metrics = sim.state()["metrics"]
    assert metrics["db_queries"] >= metrics["completed"] * 0.95
    assert sim.state()["cache"]["hits"] == 0


def test_zipf_makes_hot_keys_dominate_cache():
    sim = Simulation(SimConfig(request_rate=400, read_ratio=1.0,
                               keyspace=1000, zipf=1.4, cache_size=50,
                               cache_ttl_s=120))
    sim.advance(20)
    # 50 entries out of 1000 keys, yet most reads hit: hot keys.
    assert sim.state()["cache"]["hit_ratio"] > 0.6


def test_uniform_keys_hit_cache_less():
    hot = Simulation(SimConfig(request_rate=400, read_ratio=1.0,
                               keyspace=1000, zipf=1.4, cache_size=50,
                               cache_ttl_s=120))
    hot.advance(20)
    flat = Simulation(SimConfig(request_rate=400, read_ratio=1.0,
                                keyspace=1000, zipf=0.0, cache_size=50,
                                cache_ttl_s=120))
    flat.advance(20)
    assert (hot.state()["cache"]["hit_ratio"]
            > flat.state()["cache"]["hit_ratio"] + 0.3)


def test_cdn_offloads_static_traffic():
    base = dict(request_rate=800, read_ratio=0.8, static_ratio=0.65,
                server_count=3)
    with_cdn = Simulation(SimConfig(cdn_enabled=True, cdn_size=150, **base))
    with_cdn.advance(20)
    without = Simulation(SimConfig(cdn_enabled=False, **base))
    without.advance(20)
    assert with_cdn.state()["cdn"]["hit_ratio"] > 0.6
    assert (with_cdn.state()["metrics"]["db_queries"]
            < without.state()["metrics"]["db_queries"])


def test_sticky_sessions_imbalance_load():
    base = dict(request_rate=600, read_ratio=0.8, clients=12,
                server_count=3, cache_enabled=True)
    sticky = Simulation(SimConfig(lb_strategy="sticky", **base))
    sticky.advance(15)
    balanced = Simulation(SimConfig(lb_strategy="round_robin", **base))
    balanced.advance(15)
    def spread(sim):
        served = [s["served"] for s in sim.state()["servers"]]
        return max(served) - min(served)
    assert spread(sticky) > spread(balanced) * 2


def test_config_update_clamps_and_validates():
    sim = Simulation()
    applied = sim.update_config({
        "request_rate": 99999, "lb_strategy": "nonsense",
        "server_count": 0, "unknown_knob": 5, "cache_enabled": 0,
    })
    assert sim.config.request_rate == 5000        # clamped to max
    assert sim.config.lb_strategy == "round_robin"  # invalid rejected
    assert sim.config.server_count == 1           # clamped to min
    assert "unknown_knob" not in applied
    assert sim.config.cache_enabled is False


def test_scheduled_failure_fires():
    sim = Simulation(SimConfig(request_rate=300, server_count=3))
    sim.schedule(5.0, "kill_server", None)
    sim.advance(4)
    assert all(s.alive for s in sim.servers)
    sim.advance(3)
    assert sum(1 for s in sim.servers if not s.alive) == 1
    assert any("died" in e["message"] for e in sim.events)


def test_state_snapshot_shape():
    sim = Simulation()
    sim.advance(3)
    state = sim.state()
    for key in ("now", "config", "metrics", "servers", "cache", "cdn",
                "rate_limiter", "shards", "queue", "inflight",
                "stage_counts", "history", "events"):
        assert key in state
    assert state["history"], "history samples should exist after 3s"
