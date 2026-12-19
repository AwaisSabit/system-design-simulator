# System Design Simulator

An advanced, honest system design simulator. A real discrete-event
engine in Python runs the system — request generator, API gateway,
rate limiter, CDN, load balancer, app servers, cache, sharded
database with replicas, message queue with workers — and a Flask
web UI shows it live with animated request flow, metrics and charts.

Every number on screen is computed by the engine. If the cache hit
ratio says 72%, the engine produced 72% from real lookups. Nothing
is scripted or hardcoded.

Built as part of a 30-day portfolio challenge, Nov–Dec 2026.

## Concepts covered

Thirteen of the fourteen concepts are simulated live; microservices
vs monolith is explained honestly in the concept guide instead of
being faked, because splitting an app into services is an
architecture decision, not a number a simulator can honestly
produce.

| Concept | How the simulator shows it |
| --- | --- |
| Scalability | Scale servers and workers up/down live under load; watch errors and p95 fall |
| Availability | Kill a server mid-run; the load balancer routes around it |
| Reliability / Fault Tolerance | Kill servers, kill the primary, flood the rate; see what the system absorbs |
| Load Balancing | Round-robin, least-connections, random and sticky strategies, per-server load bars |
| Caching | TTL, LRU eviction, live hit/miss counters, cache stampede on hot-key expiry |
| Database Replication | Primary + replicas, replication lag, honestly counted stale reads |
| Sharding / Partitioning | Key-hash routing across shards with a shard map; hot shard scenario |
| Message Queue | Producers, visible backlog, workers you add/remove; inline mode for contrast |
| Microservices vs Monolith | Explained in the concept guide with the Yemek Scan modular-monolith example |
| API Gateway | Single entry stage where rate limiting and routing happen |
| Consistency — CAP Theorem | Strong vs eventual read modes; kill the primary and see the trade-off live |
| Rate Limiting | Token bucket at the gateway; flood rejected with 429s while servers stay calm |
| Statelessness | Sticky sessions pin clients and imbalance load; stateless strategies spread it |
| CDN | Edge cache for static content with measured hit ratio and origin offload |

The in-app concept guide (`/concepts`) explains each one in plain
words — what it is, why we use it with examples from AttendFlow,
JobBoard, TICZEN and Yemek Scan, what to watch in the simulator,
and one honest rule.

## Scenarios

One click loads a full configuration with an explanation:

- **Yemek Scan lunch rush** — menu reads, CDN images, order queue
- **AttendFlow morning check-in spike** — quiet, then a 5x burst
- **Cache stampede** — hot keys expire and the database takes the hit
- **A server dies at peak** — scheduled failure, watch recovery
- **Queue backlog** — too few workers, depth climbs; add workers to drain
- **Hot shard** — skewed keys overload one shard while others idle
- **Primary database dies (CAP)** — eventual vs strong, live
- **Rate limiting at the gateway** — a flood rejected, servers protected
- **CDN serves the menu images** — edge hits vs origin load

## Controls

Play / pause / step, simulation speed, request rate, read/write and
static mix, key popularity skew, burst pattern, server count and
capacity, load-balancing strategy, cache on/off + size + TTL,
replicas, replication lag, shard count, consistency mode, queue
on/off + workers + job ratio, rate limiting, CDN on/off — plus
failure buttons: kill/revive a server (or click one in the diagram),
kill/revive the primary database, expire the hot cache keys.

Live metrics: throughput (successful req/s), average and p95
latency, error rate, cache and CDN hit ratios, queue depth, stale
reads, rate-limited count, database queries, per-server load, and
small live charts.

## Install and run

Windows:

```bat
cd system-design-simulator
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

macOS / Linux:

```bash
cd system-design-simulator
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Then open http://127.0.0.1:5000/ for the simulator and
http://127.0.0.1:5000/concepts for the concept guide.
Use `python run.py --port 8000` for a different port.

Try this first: load **A server dies at peak**, watch the error
blip and recovery, then click the dead server in the diagram to
revive it. Then load **Cache stampede** and press
**Expire hot keys**.

## Tests

```bash
pip install pytest
python -m pytest
```

91 tests, all deterministic (seeded): load-balancing distribution
per strategy, cache TTL/LRU/stampede, replication lag and stale
reads, strong vs eventual consistency, sharding distribution and
hot shard, queue backlog and draining, token-bucket rate limiting,
CDN offload, metrics percentiles, scenario presets, failure
handling, and the Flask API.

## Limitations

- This is a **teaching simulation with simplified timings**, not a
  load-testing tool. Service times, latencies and capacities are
  modelled numbers chosen so the behaviour is visible; they are not
  measured from real infrastructure and will not predict a real
  system's exact numbers.
- The engine is **single-process** and in-memory. It simulates one
  region; there is no real network, disk or multi-datacentre
  behaviour.
- Request timings use a fixed 5 ms simulation step, so very small
  latencies are quantised to that step.
- The moving dots are a visual sample of the real request flow
  (spawn rates proportional to measured throughput). The metrics,
  loads and counters are exact engine values.
- Microservices vs monolith is explained, not simulated (see above).
- The engine, API and pages are covered by tests, but a real visual
  check in a browser was not possible in the build workspace. To
  check it yourself: run the server, open the page, load a
  scenario, and confirm the diagram animates, metrics move, and
  clicking a server kills/revives it.
