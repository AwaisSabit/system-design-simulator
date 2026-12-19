"""Replication lag, consistency modes, sharding, primary failure."""

from sysdesign.config import SimConfig
from sysdesign.database import Shard, VersionStore, shard_for_key
from sysdesign.engine import Simulation


def test_version_store_stale_until_lag_passes():
    store = VersionStore()
    store.record_write(key=7, when=10.0)
    assert store.primary_version(7) == 1
    assert store.replica_version(7, now=10.5, lag_s=1.0) == 0
    assert store.is_stale(7, now=10.5, lag_s=1.0) is True
    assert store.replica_version(7, now=11.5, lag_s=1.0) == 1
    assert store.is_stale(7, now=11.5, lag_s=1.0) is False


def test_version_store_unknown_key_is_version_zero():
    store = VersionStore()
    assert store.primary_version(99) == 0
    assert store.is_stale(99, now=100, lag_s=5) is False


def test_shard_routing_is_stable():
    for key in range(50):
        assert shard_for_key(key, 4) == shard_for_key(key, 4)
        assert 0 <= shard_for_key(key, 4) < 4


def test_shard_routing_spreads_uniform_keys():
    counts = [0, 0, 0, 0]
    for key in range(4000):
        counts[shard_for_key(key, 4)] += 1
    for count in counts:
        assert 800 < count < 1200


def test_strong_reads_need_primary():
    shard = Shard(0, replica_count=2, concurrency=4)
    assert shard.read_node("strong") is shard.primary
    shard.primary.alive = False
    assert shard.read_node("strong") is None


def test_eventual_reads_use_replicas_and_fall_back():
    shard = Shard(0, replica_count=2, concurrency=4)
    node = shard.read_node("eventual")
    assert node in shard.replicas
    for replica in shard.replicas:
        replica.alive = False
    assert shard.read_node("eventual") is shard.primary
    shard.primary.alive = False
    assert shard.read_node("eventual") is None


def test_eventual_reads_go_stale_with_lag_and_writes():
    sim = Simulation(SimConfig(
        request_rate=400, read_ratio=0.7, cache_enabled=False,
        replica_count=2, replication_lag_s=2.0, consistency="eventual"))
    sim.advance(15)
    assert sim.state()["metrics"]["stale_reads"] > 0


def test_strong_reads_never_stale():
    sim = Simulation(SimConfig(
        request_rate=400, read_ratio=0.7, cache_enabled=False,
        replica_count=2, replication_lag_s=2.0, consistency="strong"))
    sim.advance(15)
    assert sim.state()["metrics"]["stale_reads"] == 0


def test_zero_lag_means_no_stale_reads():
    sim = Simulation(SimConfig(
        request_rate=400, read_ratio=0.7, cache_enabled=False,
        replica_count=2, replication_lag_s=0.0, consistency="eventual"))
    sim.advance(15)
    assert sim.state()["metrics"]["stale_reads"] == 0


def test_primary_death_fails_writes_but_not_eventual_reads():
    sim = Simulation(SimConfig(
        request_rate=400, read_ratio=0.75, cache_enabled=False,
        replica_count=2, consistency="eventual"))
    sim.advance(5)
    errors_before = sim.state()["metrics"]["errors"]
    assert sim.kill_primary(0) is True
    sim.advance(10)
    state = sim.state()
    # Writes (25% of traffic) fail; reads keep succeeding.
    assert state["metrics"]["errors"] > errors_before
    assert state["metrics"]["throughput_rps"] > 200
    assert state["metrics"]["error_rate"] < 0.4


def test_primary_death_fails_strong_reads_too():
    sim = Simulation(SimConfig(
        request_rate=400, read_ratio=0.75, cache_enabled=False,
        replica_count=2, consistency="strong"))
    sim.advance(5)
    sim.kill_primary(0)
    sim.advance(10)
    # Everything needs the primary now: near-total failure.
    assert sim.state()["metrics"]["error_rate"] > 0.8


def test_revive_primary_heals():
    sim = Simulation(SimConfig(request_rate=300, read_ratio=0.8,
                               cache_enabled=False))
    sim.advance(5)
    sim.kill_primary(0)
    sim.advance(5)
    assert sim.revive_primary(0) is True
    sim.advance(12)
    assert sim.state()["metrics"]["error_rate"] < 0.05


def test_hot_shard_takes_most_queries():
    sim = Simulation(SimConfig(
        request_rate=450, read_ratio=0.7, keyspace=200, zipf=1.6,
        cache_enabled=False, shard_count=4, replica_count=1,
        server_count=4, db_concurrency=12))
    sim.advance(20)
    queries = [s["queries"] for s in sim.state()["shards"]]
    assert max(queries) > 3 * min(queries)


def test_more_replicas_spread_read_load():
    few = Simulation(SimConfig(request_rate=500, read_ratio=0.9,
                               cache_enabled=False, replica_count=1))
    few.advance(15)
    many = Simulation(SimConfig(request_rate=500, read_ratio=0.9,
                                cache_enabled=False, replica_count=4))
    many.advance(15)
    few_replica = few.state()["shards"][0]["replicas"][0]
    many_replicas = many.state()["shards"][0]["replicas"]
    assert all(r["queries"] < few_replica["queries"] for r in many_replicas)
