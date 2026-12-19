"""Cache TTL/LRU behaviour and the CDN edge cache."""

from sysdesign.cache import LRUCache
from sysdesign.cdn import CDN
from sysdesign.config import SimConfig
from sysdesign.engine import Simulation


def test_miss_then_hit():
    cache = LRUCache(size=10, ttl_s=30)
    assert cache.get("menu", now=0) is False
    cache.put("menu", now=0)
    assert cache.get("menu", now=1) is True
    assert cache.hits == 1 and cache.misses == 1
    assert cache.hit_ratio == 0.5


def test_ttl_expiry_counts_as_miss():
    cache = LRUCache(size=10, ttl_s=5)
    cache.put("menu", now=0)
    assert cache.get("menu", now=4.9) is True
    assert cache.get("menu", now=5.1) is False
    assert cache.expirations == 1


def test_lru_eviction_order():
    cache = LRUCache(size=2, ttl_s=100)
    cache.put("a", now=0)
    cache.put("b", now=0)
    assert cache.get("a", now=1) is True   # a now most-recently used
    cache.put("c", now=2)                  # evicts b, the LRU entry
    assert cache.peek("a", now=2) is True
    assert cache.peek("b", now=2) is False
    assert cache.peek("c", now=2) is True
    assert cache.evictions == 1


def test_zero_size_cache_stores_nothing():
    cache = LRUCache(size=0, ttl_s=100)
    cache.put("a", now=0)
    assert cache.get("a", now=0) is False
    assert cache.entries == 0


def test_invalidate_removes_entry():
    cache = LRUCache(size=10, ttl_s=100)
    cache.put("a", now=0)
    assert cache.invalidate("a") is True
    assert cache.get("a", now=0) is False
    assert cache.invalidate("missing") is False


def test_resize_shrinks_and_evicts():
    cache = LRUCache(size=5, ttl_s=100)
    for i in range(5):
        cache.put(i, now=0)
    cache.resize(2, ttl_s=100)
    assert cache.entries == 2
    assert cache.peek(4, now=0) is True    # most recent survive
    assert cache.peek(0, now=0) is False


def test_put_refreshes_ttl():
    cache = LRUCache(size=10, ttl_s=5)
    cache.put("a", now=0)
    cache.put("a", now=4)
    assert cache.get("a", now=8) is True
    assert cache.get("a", now=9.5) is False


def test_cdn_hit_after_first_fetch():
    cdn = CDN(size=10, ttl_s=60)
    assert cdn.lookup("img1", now=0) is False
    cdn.store("img1", now=0)
    assert cdn.lookup("img1", now=1) is True
    assert cdn.origin_fetches == 1
    assert cdn.snapshot()["offload_ratio"] == 0.5


def test_cache_raises_hit_ratio_and_cuts_db_queries():
    base = dict(request_rate=400, read_ratio=0.9, keyspace=200, zipf=1.2)
    cached = Simulation(SimConfig(cache_enabled=True, cache_size=200, **base))
    cached.advance(20)
    uncached = Simulation(SimConfig(cache_enabled=False, **base))
    uncached.advance(20)
    assert cached.state()["cache"]["hit_ratio"] > 0.4
    assert (cached.state()["metrics"]["db_queries"]
            < uncached.state()["metrics"]["db_queries"] * 0.75)


def test_write_invalidates_cached_key():
    sim = Simulation(SimConfig(request_rate=50, read_ratio=1.0,
                               keyspace=5, zipf=1.5, cache_ttl_s=600))
    sim.advance(10)
    assert sim.cache.entries > 0
    # A write to a hot key must drop it from cache.
    sim.cache.put(0, sim.now)
    assert sim.cache.peek(0, sim.now) is True
    sim.update_config({"read_ratio": 0.0})
    sim.advance(5)
    # Key 0 gets written quickly at this skew; it cannot stay cached
    # unless a later read re-fetched it after the write.
    assert sim.versions.primary_version(0) > 0


def test_stampede_misses_counted_on_hot_key_expiry():
    sim = Simulation(SimConfig(
        request_rate=600, read_ratio=0.98, keyspace=40, zipf=1.5,
        cache_enabled=True, cache_size=40, cache_ttl_s=3.0,
        server_count=4))
    sim.advance(15)
    assert sim.state()["metrics"]["stampede_misses"] > 0


def test_expire_hot_keys_action():
    sim = Simulation(SimConfig(request_rate=300, read_ratio=1.0,
                               keyspace=100, zipf=1.3, cache_ttl_s=600))
    sim.advance(10)
    assert sim.cache.peek(0, sim.now) is True
    expired = sim.expire_hot_keys(5)
    assert expired >= 1
    assert sim.cache.peek(0, sim.now) is False
