"""The concept guide: fourteen system design concepts in plain words.

Each entry follows the same shape:
what it is, why we use it (with a real-world example),
what to watch in this simulator, and one honest rule.

Thirteen concepts are simulated live by the engine. Microservices
vs monolith is explained honestly rather than faked: the simulator's
own stages (gateway, app servers, queue workers, database) show the
separation, but splitting one app into services is an architecture
decision, not a number this engine can honestly produce.
"""

from __future__ import annotations

CONCEPTS: list[dict] = [
    {
        "slug": "scalability",
        "name": "Scalability",
        "simulated": True,
        "what": "Handling more load by adding more capacity — more "
                "servers, more workers, more replicas — instead of "
                "one bigger machine.",
        "why": "A restaurant platform at lunch: traffic multiplies "
               "for an hour. Scaling out lets you add servers for the "
               "rush and remove them after, instead of buying for the peak.",
        "watch": "Raise the request rate until errors appear, then "
                 "add servers live and watch error rate and p95 "
                 "latency fall. Try the morning check-in spike.",
        "rule": "Scale the bottleneck you measured, not the one you "
                "imagined.",
    },
    {
        "slug": "availability",
        "name": "Availability",
        "simulated": True,
        "what": "The system stays up and answering even when parts "
                "of it fail. Measured as the share of requests that "
                "succeed.",
        "why": "If one server dies during lunch and the restaurant "
               "site still takes orders, that is availability. "
               "Customers do not care which server answered.",
        "watch": "Run 'A server dies at peak'. A few requests fail, "
                 "throughput recovers, the site never goes down.",
        "rule": "Availability comes from redundancy plus routing "
                "around failure — one server is a single point of "
                "failure no matter how good it is.",
    },
    {
        "slug": "reliability",
        "name": "Reliability / Fault Tolerance",
        "simulated": True,
        "what": "The system keeps behaving correctly when things go "
                "wrong: dead servers, slow databases, traffic "
                "floods. Fault tolerance is designing for failure "
                "instead of hoping it never happens.",
        "why": "An office attendance system at 9 AM: a spike, a "
               "slow database, one server restarting. Check-ins must "
               "still record, or people are marked absent wrongly.",
        "watch": "Kill servers, kill the primary, flood the rate. "
                 "Watch which failures the system absorbs and which "
                 "ones take it down.",
        "rule": "Everything fails eventually; the design question "
                "is what the user sees when it does.",
    },
    {
        "slug": "load-balancing",
        "name": "Load Balancing",
        "simulated": True,
        "what": "A load balancer spreads incoming requests across "
                "servers so no single server drowns while others "
                "idle. Strategies: round-robin (take turns), "
                "least-connections (send to the emptiest), random, "
                "and sticky (pin each client to one server).",
        "why": "A job board website with three app servers: the "
               "balancer is why adding a server actually helps instead "
               "of one server taking everything.",
        "watch": "Switch strategies under load and compare per-"
                 "server load bars. Sticky looks fine until one "
                 "heavy client overloads its pinned server.",
        "rule": "Least-connections wins when requests have uneven "
                "cost; round-robin is fine when they are uniform.",
    },
    {
        "slug": "caching",
        "name": "Caching",
        "simulated": True,
        "what": "Keep a copy of hot data in fast memory so most "
                "reads never reach the database. Entries expire "
                "after a TTL; when the cache is full, the least "
                "recently used entry is evicted (LRU).",
        "why": "Restaurant menus change rarely but are read "
               "constantly. Caching the menu means the database "
               "only works when a menu actually changes.",
        "watch": "Cache hit ratio climbing as hot keys fill the "
                 "cache. Then run 'Cache stampede' and watch the "
                 "database get hit by everyone at once on expiry.",
        "rule": "A cache is a promise that slightly old data is "
                "acceptable — and hot keys need protection from "
                "stampedes when they expire.",
    },
    {
        "slug": "replication",
        "name": "Database Replication",
        "simulated": True,
        "what": "The primary database takes writes and copies them "
                "to replicas. Replicas serve reads, spreading read "
                "load. Copying takes time — replication lag — so a "
                "replica can briefly serve yesterday's answer.",
        "why": "A job board website is read-heavy: thousands "
               "browse jobs, few post them. Replicas absorb the "
               "browsing; a new job appearing a second late harms nobody.",
        "watch": "Stale reads counter rising with lag and write "
                 "rate. Add replicas and watch read load spread.",
        "rule": "Replication buys read scale and survival, paid "
                "for with stale reads. Know which reads may be "
                "stale before you replicate.",
    },
    {
        "slug": "sharding",
        "name": "Sharding / Partitioning",
        "simulated": True,
        "what": "Split the data itself across databases by key: "
                "each shard owns a slice. Writes scale too, not "
                "just reads — but only if the load spreads evenly.",
        "why": "Orders at an online watch store split by customer: "
                "each shard holds its customers' orders. One celebrity "
                "customer ordering non-stop would cook a single shard.",
        "watch": "Run 'Hot shard': one shard's queue and load tower "
                 "over the others while they idle.",
        "rule": "Sharding is the last resort, not the first — and "
                "the shard key choice decides whether it works.",
    },
    {
        "slug": "message-queue",
        "name": "Message Queue",
        "simulated": True,
        "what": "Slow work goes into a queue; workers process it in "
                "the background. The user gets a fast response, "
                "bursts are absorbed by the backlog, and workers "
                "scale independently of the web servers.",
        "why": "A restaurant order triggers kitchen notifications, "
               "receipts and reports. The customer should not wait "
               "for any of that — the queue holds it.",
        "watch": "Run 'Queue backlog': depth climbing while "
                 "request latency stays healthy. Add workers to "
                 "drain it. Turn the queue off to feel inline work.",
        "rule": "A queue turns a traffic spike into a delay "
                "instead of an outage — but watch the depth, or "
                "the delay becomes the outage.",
    },
    {
        "slug": "microservices",
        "name": "Microservices vs Monolith",
        "simulated": False,
        "what": "A monolith is one deployable app; microservices "
                "split it into small services (orders, payments, "
                "notifications), each deployable and scalable alone, "
                "talking over the network.",
        "why": "A growing restaurant platform chose a modular "
               "monolith first: one app with clean module boundaries. "
               "Splitting into services now would add network failure "
               "modes before the team or load needs it.",
        "watch": "This one is explained, not simulated — honestly. "
                 "The simulator's stages (gateway, app servers, "
                 "queue workers, database) already show separated "
                 "responsibilities scaling independently, which is "
                 "the benefit microservices formalise.",
        "rule": "Start with a modular monolith; split a service "
                "out only when a measured bottleneck or team "
                "boundary demands it.",
    },
    {
        "slug": "api-gateway",
        "name": "API Gateway",
        "simulated": True,
        "what": "One front door for all traffic. The gateway "
                "authenticates, rate-limits and routes requests to "
                "the right place, so backend servers never face "
                "raw internet traffic directly.",
        "why": "A restaurant platform's public menu traffic and "
               "owner dashboard traffic enter through one door, where "
               "abuse is stopped before it reaches the app.",
        "watch": "Every request in the simulator passes the "
                 "gateway stage first; rate limiting happens there, "
                 "before servers see the flood.",
        "rule": "Put cross-cutting defences — auth, rate limits, "
                "logging — at the gateway once, not in every "
                "service.",
    },
    {
        "slug": "cap-consistency",
        "name": "Consistency — CAP Theorem",
        "simulated": True,
        "what": "When the network or a node fails (partition), a "
                "system must choose: consistency (every read sees "
                "the latest write, or refuse) or availability "
                "(always answer, possibly with stale data). You "
                "cannot fully have both during a failure.",
        "why": "A restaurant menu price read can be a second stale "
               "(availability). A payment balance cannot "
               "(consistency). Different data, different choice.",
        "watch": "Run 'Primary database dies': eventual mode keeps "
                 "answering stale; strong mode refuses reads. Same "
                 "failure, opposite trade-off.",
        "rule": "CAP is a choice you make per feature before the "
                "failure, not during it.",
    },
    {
        "slug": "rate-limiting",
        "name": "Rate Limiting",
        "simulated": True,
        "what": "Cap how many requests are accepted per second. "
                "A token bucket allows short bursts up to its size, "
                "then rejects excess with 429 instead of letting it "
                "crush the servers.",
        "why": "A bot scraping a job board or a buggy client "
               "retrying in a loop can take the site down for everyone. "
               "Rate limiting sacrifices the flood to save the "
               "customers.",
        "watch": "Run 'Rate limiting at the gateway': rejected "
                 "count climbing while servers stay calm. Turn it "
                 "off mid-flood and watch collapse.",
        "rule": "Rejecting some requests on purpose beats failing "
                "all of them by accident.",
    },
    {
        "slug": "statelessness",
        "name": "Statelessness",
        "simulated": True,
        "what": "Servers keep no session state between requests; "
                "any server can handle any request. State lives in "
                "the database or cache, not in one server's memory.",
        "why": "Office check-ins can land on any server "
               "because nothing about the user lives on one "
               "machine. That is what makes scaling and failover "
               "trivial.",
        "watch": "Switch the load balancer to sticky sessions: "
                 "clients pin to servers, one heavy client "
                 "overloads its server. Switch back to round-robin "
                 "— that even spread is statelessness paying off.",
        "rule": "If killing a server loses user sessions, the "
                "server was holding state it should not have.",
    },
    {
        "slug": "cdn",
        "name": "CDN",
        "simulated": True,
        "what": "A content delivery network caches static files at "
                "edge locations near customers. Image and asset "
                "requests are answered in milliseconds from the "
                "edge and never reach your servers.",
        "why": "Restaurant menu photos are most of the bytes and "
               "rarely change. A CDN serves them near the customer "
               "and your servers only handle real work.",
        "watch": "Run 'CDN serves the menu images': hit ratio "
                 "climbing, origin fetches staying small. Turn it "
                 "off and watch image traffic land on the servers.",
        "rule": "Static content belongs on a CDN from day one; it "
                "is the cheapest scale you will ever buy.",
    },
]


def concept_by_slug(slug: str) -> dict | None:
    for concept in CONCEPTS:
        if concept["slug"] == slug:
            return concept
    return None
