# Analysis

## 1. Headline takeaway

On identical resource tiers, ingest and read latency both split cleanly along one axis: **local vs. cloud-network deployment**, not "database quality." Memgraph (self-hosted locally) and ArangoDB (also self-hosted locally in this run) post sub-2ms traversal latencies and 17-38k relationships/sec ingest. CognoDB and TigerGraph, both accessed over the public internet to a genuine managed cloud instance, post 250-310ms latencies dominated by round-trip network time, not query execution. This is the single most important caveat for reading every other number in this report: a "300ms" cloud number and a "1ms" local number are not measuring the same thing end-to-end, and a fair *cloud-vs-cloud* comparison would need Memgraph and ArangoDB also hosted on a comparable cloud tier (see §7 for why we couldn't do that this round, and §5 caveats).

## 2. Where CognoDB won and why

CognoDB was not the fastest on any raw metric in this run, but it was the **most consistent under load**: 0 errors at every workload and every concurrency level (1/10/40 clients), including the free 0.5-vCPU burstable tier holding steady rather than throttling or timing out. Its p95 latencies also stayed close to its p50s throughout (e.g. 1-hop: 307ms p50 / 368ms p95 — a ~20% spread), suggesting predictable, low-variance behavior rather than occasional slow outliers. For a free tier explicitly advertised as burstable and small, that stability is a genuinely positive signal.

## 3. Where CognoDB lost and why

CognoDB's aggregation query was the slowest of any platform measured (422ms p50, 476ms p95) — even TigerGraph, on a comparable cloud-network path, finished the same aggregation in 284ms. Since both are cloud-hosted with similar round-trip latency, this ~140ms gap likely reflects genuine differences in query-execution/aggregation-engine efficiency rather than network overhead. We can't attribute this further without internal profiling access, which the free tier doesn't expose — an honest "not observable" rather than a guess.

## 4. Traversal depth scaling (1-hop → 3-hop)

Across every platform, 1-hop → 3-hop p50 latency barely moved (CognoDB: 307→292→307ms; TigerGraph: 270→274→250ms; ArangoDB: 0.8→1.0→1.7ms; Memgraph: 0.2→0.2→0.2ms). For the two cloud platforms, this strongly suggests network round-trip time dominates the measured latency far more than the actual graph-traversal computation — the extra 2 hops of work are essentially "free" compared to the fixed cost of the request itself. ArangoDB's p95 does show one clear outlier at 3-hop (20ms vs. 1.4ms at 1-hop), the one case in this dataset where deeper traversal cost became visible above noise.

## 5. Query-language confound

None of our 4 working platforms shared identical query text this round (CognoDB uses Cypher; Memgraph also speaks Cypher via the same Bolt adapter code; ArangoDB uses AQL; TigerGraph uses GSQL). CognoDB and Memgraph *did* share literal Cypher text and the same Python driver, which is the cleanest same-language comparison available: Memgraph's local deployment beat CognoDB's cloud deployment by roughly 1500x on 1-hop latency (0.23ms vs. 307ms) and ~20x on ingest throughput — a gap far too large to attribute to query language, and consistent with the local-vs-cloud explanation in §1.

## 6. Concurrency behavior

The most striking result in the whole benchmark: **ArangoDB and Memgraph moved in opposite directions from 1→10 concurrent clients.** ArangoDB scaled up 7.5x (343 → 2582 ops/sec) and then held steady at 40 clients. Memgraph *dropped* by 30% (2026 → 1403 ops/sec) between 1 and 10 clients and then plateaued — suggesting a single-writer or lock-contention bottleneck in this Memgraph deployment under concurrent read/write load that ArangoDB's engine doesn't share. CognoDB and TigerGraph both scaled up gently and monotonically (roughly 40x from 1→40 clients) with zero errors throughout, consistent with the earlier finding that their bottleneck is network latency, not local compute or lock contention — concurrent requests queue behind network round-trips rather than server-side contention.

## 7. Fairness limitations acknowledged

This round's results mix genuine managed-cloud instances (CognoDB, TigerGraph) with locally-hosted Docker containers (Memgraph, ArangoDB) — a direct result of hitting free-trial/billing walls on Memgraph Cloud and ArangoDB Oasis during setup (see README §6). The local containers were resource-capped to the same 0.5 vCPU / 256MB-1GB envelope as CognoDB's free tier, satisfying the *hardware* fairness rule, but they inherently skip the network round-trip that CognoDB and TigerGraph incur, which is very likely the dominant factor in the ~1000x latency gap observed. This is a real, material limitation on any "which database is fastest" conclusion — it is not a "which deployment path is fastest" experiment as run, and should be read as such.

## 8. What we'd measure next

With more time/budget: (1) get Memgraph and ArangoDB onto genuine free-tier cloud instances rather than local Docker, isolating engine differences from deployment-location differences; (2) resolve the Neo4j AuraDB Free authentication issue (documented in §6) to include a fifth, Cypher-speaking data point; (3) re-run the concurrency sweep with a longer duration and repeated trials to confirm whether Memgraph's 1→10 client throughput drop is a stable finding or a one-off artifact of this run; (4) profile CognoDB's aggregation path specifically, since it was the single largest platform-vs-platform gap on a like-for-like cloud comparison.
