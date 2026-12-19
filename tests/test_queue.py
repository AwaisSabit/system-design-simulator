"""Message queue backlog math and the token-bucket rate limiter."""

from sysdesign.config import SimConfig
from sysdesign.engine import Simulation
from sysdesign.queueing import MessageQueue
from sysdesign.ratelimit import TokenBucket


def test_queue_processes_jobs_in_order():
    queue = MessageQueue(worker_count=1)
    for _ in range(3):
        queue.enqueue(now=0.0, duration=1.0)
    assert queue.depth == 2          # one busy, two waiting
    queue.advance(1.0, now=1.0)
    assert queue.completed == 1
    assert queue.depth == 1
    queue.advance(2.0, now=3.0)
    assert queue.completed == 3
    assert queue.depth == 0


def test_backlog_grows_when_producers_outrun_workers():
    queue = MessageQueue(worker_count=1)
    now = 0.0
    for _ in range(20):              # 2 jobs/s in, 1 job/s out
        queue.enqueue(now, duration=1.0)
        queue.enqueue(now, duration=1.0)
        now += 1.0
        queue.advance(1.0, now)
    assert queue.depth > 10


def test_adding_workers_drains_backlog():
    queue = MessageQueue(worker_count=1)
    for _ in range(20):
        queue.enqueue(now=0.0, duration=1.0)
    assert queue.depth == 19
    queue.set_workers(10, now=0.0)
    queue.advance(2.0, now=2.0)
    assert queue.depth == 0
    assert queue.completed == 20


def test_removing_workers_never_drops_busy_jobs():
    queue = MessageQueue(worker_count=4)
    for _ in range(4):
        queue.enqueue(now=0.0, duration=1.0)
    queue.set_workers(1, now=0.0)
    queue.advance(1.0, now=1.0)
    assert queue.completed == 4      # all four finished their job


def test_zero_workers_means_nothing_completes():
    queue = MessageQueue(worker_count=0)
    queue.enqueue(now=0.0, duration=0.1)
    queue.advance(10.0, now=10.0)
    assert queue.completed == 0
    assert queue.depth == 1


def test_avg_wait_is_measured():
    queue = MessageQueue(worker_count=1)
    queue.enqueue(now=0.0, duration=2.0)
    queue.enqueue(now=0.0, duration=1.0)   # waits 2s for the worker
    queue.advance(2.0, now=2.0)
    assert queue.avg_wait_s == 1.0         # (0 + 2) / 2 started jobs


def test_engine_backlog_scenario_math():
    sim = Simulation(SimConfig(
        request_rate=400, read_ratio=0.5, server_count=4,
        queue_enabled=True, job_ratio=0.9, worker_count=2,
        job_time_s=0.8))
    sim.advance(8)
    assert sim.state()["queue"]["depth"] > 500
    # Stop the inflow and scale workers hard: backlog must drain.
    sim.update_config({"worker_count": 50, "job_ratio": 0.0})
    sim.advance(30)
    assert sim.state()["queue"]["depth"] < 50


def test_queue_off_runs_jobs_inline_and_hurts_latency():
    base = dict(request_rate=300, read_ratio=0.5, server_count=3,
                job_ratio=0.9, job_time_s=0.5)
    queued = Simulation(SimConfig(queue_enabled=True, worker_count=20, **base))
    queued.advance(15)
    inline = Simulation(SimConfig(queue_enabled=False, **base))
    inline.advance(15)
    assert (inline.state()["metrics"]["p95_latency_ms"]
            > queued.state()["metrics"]["p95_latency_ms"] * 2)


def test_token_bucket_allows_burst_then_rejects():
    bucket = TokenBucket(rate_rps=10, burst=5)
    results = [bucket.allow(now=0.0) for _ in range(8)]
    assert results == [True] * 5 + [False] * 3
    assert bucket.rejected == 3


def test_token_bucket_refills_over_time():
    bucket = TokenBucket(rate_rps=10, burst=5)
    for _ in range(5):
        bucket.allow(now=0.0)
    assert bucket.allow(now=0.0) is False
    assert bucket.allow(now=0.5) is True    # 5 tokens refilled
    assert bucket.allow(now=0.5) is True


def test_token_bucket_caps_at_burst():
    bucket = TokenBucket(rate_rps=100, burst=5)
    bucket.allow(now=1000.0)                # long idle, still capped
    results = [bucket.allow(now=1000.0) for _ in range(6)]
    assert results.count(True) == 4         # 5 - 1 already spent


def test_rate_limiter_protects_servers_in_engine():
    flood = dict(request_rate=1400, read_ratio=0.85, static_ratio=0.1,
                 server_count=3, cache_enabled=True, cdn_enabled=True)
    limited = Simulation(SimConfig(rate_limit_enabled=True,
                                   rate_limit_rps=550, rate_limit_burst=150,
                                   **flood))
    limited.advance(15)
    unprotected = Simulation(SimConfig(rate_limit_enabled=False, **flood))
    unprotected.advance(15)
    assert limited.state()["metrics"]["rate_limited"] > 1000
    assert limited.state()["metrics"]["error_rate"] < 0.05
    assert unprotected.state()["metrics"]["error_rate"] > 0.2
