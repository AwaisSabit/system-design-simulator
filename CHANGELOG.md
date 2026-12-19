# Changelog

## 1.0.0

First release of the advanced system design simulator.

- Deterministic discrete-event engine (seeded): request generator
  with read/write/static mix, Zipf hot keys, weighted clients and
  burst patterns.
- API gateway stage with token-bucket rate limiting.
- CDN edge cache for static content with measured hit ratio and
  origin offload.
- Load balancer with round-robin, least-connections, random and
  sticky-session strategies; server pool with capacity, queues,
  live scale up/down (draining) and click-to-kill.
- Cache with TTL, LRU eviction, live hit/miss counters and
  stampede detection on hot-key expiry.
- Sharded database: primary + replicas per shard, replication lag
  with honestly counted stale reads, strong vs eventual
  consistency modes, hot-shard behaviour.
- Message queue with visible backlog and live worker scaling;
  inline mode for contrast.
- Failure injection: kill/revive servers and the primary database,
  expire hot cache keys, scheduled scenario failures.
- Live metrics: successful throughput, average and p95 latency,
  error rate, cache/CDN hit ratios, queue depth, stale reads,
  rate-limited count, database queries — with live charts.
- Nine named scenarios from everyday systems (restaurant lunch
  rush, morning check-in spike, cache stampede, server dies at peak,
  queue backlog, hot shard, primary dies/CAP, rate limiting,
  CDN menu images).
- Concept guide covering all fourteen concepts in plain words;
  thirteen simulated live, microservices vs monolith explained
  honestly.
- Flask web UI with animated architecture view and full controls;
  JSON API for state, config, scenarios and failure injection.
- 91 deterministic tests.
