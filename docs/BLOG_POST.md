# We benchmarked CognoDB Cloud against 4 other graph databases on identical free-tier hardware — here's what actually happened

*A reproducible methodology, an open repo, and the numbers, including the
places CognoDB didn't win.*

---

Free-tier cloud databases get compared constantly, and almost none of those
comparisons control for the one variable that decides everything on a small
instance: **resources**. Pit a burstable 0.5-vCPU free tier against a paid
4-vCPU tier and of course the paid one wins — that's not a database
benchmark, it's a hardware benchmark wearing a database's name.

So we did it differently. We took **CognoDB Cloud's free tier** — 0.5
vCPU (burstable), 256 MB RAM, 1 GB disk — and benchmarked it against three
other graph platforms matched as closely as possible to that same hardware
envelope: **Memgraph, ArangoDB, and TigerGraph Cloud**. Same dataset. Same
queries (or the closest logical equivalent in each platform's query
language). Same client machine. We also attempted Neo4j AuraDB Free but
excluded it after its free-tier instance couldn't be brought to a stable
authenticated state within our testing window — documented honestly rather
than papered over.

Full code, raw results, and the exact resource specs of every instance are
in the repo — nothing here is asserted without a script you can re-run
yourself: **[github.com/akruthigoud/cognodb-benchmark](https://github.com/akruthigoud/cognodb-benchmark)**

## The setup, in short

- **Dataset:** a ~250k-relationship, 111,754-node slice of Stanford's
  [SNAP soc-Pokec social network](https://snap.stanford.edu/data/soc-Pokec.html),
  loaded identically into all four platforms.
- **Workloads:** ingest throughput, 1/2/3-hop traversals, point + filtered
  lookups, aggregation, and a concurrent mixed read/write test at 1, 10, and
  40 clients — each read workload run 100+ times after warm-up, reporting
  p50/p95, not just averages.
- **Fairness:** every platform's advertised specs are printed in the
  README. Memgraph and ArangoDB ended up running in locally-hosted,
  resource-capped Docker containers rather than their own cloud free tiers
  after hitting free-trial/billing walls during setup — a real limitation
  on cloud-vs-cloud fairness that's called out explicitly rather than
  hidden (see the repo's caveats section).

## What we found

The single most important finding shapes how to read everything else: **deployment location dominated every other variable.** CognoDB and TigerGraph, both accessed as genuine managed cloud services over the public internet, landed in the 250-310ms range on every read query regardless of complexity. Memgraph and ArangoDB, run locally in resource-capped Docker containers (more on why below), answered the same queries in well under 2ms. That gap is roughly 150-1500x — far too large to be about "database quality," and almost entirely explained by network round-trip time.

**Ingest throughput:** Memgraph's local in-memory engine loaded 250k relationships in 3 seconds (84,507 rels/sec). CognoDB's genuine cloud free tier took 67 seconds for the same data (3,737 rels/sec) — a real, honest number for what a 0.5-vCPU burstable cloud instance actually delivers, not a criticism of the engine.

**CognoDB's standout result:** across every workload and every concurrency level we tested (1, 10, and 40 simultaneous clients), CognoDB recorded **zero errors**. Its free tier didn't throttle, timeout, or degrade under load — throughput scaled smoothly from 3.3 to 137.9 ops/sec as concurrency increased. For a burstable free instance, that's a genuinely good sign of stability.

**Where CognoDB was slowest:** its aggregation query (422ms p50) was slower than TigerGraph's equivalent on a comparably cloud-hosted path (284ms) — a ~140ms gap that, since both platforms face similar network latency, likely reflects real differences in aggregation-engine efficiency rather than network overhead. Neither platform's free tier exposes internal profiling to confirm exactly why.

**The most surprising result:** ArangoDB and Memgraph moved in *opposite* directions as concurrency increased. ArangoDB's throughput scaled up 7.5x from 1 to 10 concurrent clients; Memgraph's throughput actually *dropped* 30% over the same range before plateauing — a sign of possible lock contention under concurrent writes that ArangoDB's engine didn't show.

**An honest fairness caveat:** two of our five target platforms (Neo4j AuraDB Free and, initially, Memgraph Cloud / ArangoDB Oasis) hit real obstacles during setup — free-tier billing walls and authentication issues that took substantial troubleshooting to resolve or work around. We ended up running Memgraph and ArangoDB locally in Docker, capped to the same hardware envelope as CognoDB's free tier, rather than on their own cloud free tiers. That satisfies the *hardware* fairness rule but not full network-path parity — the local containers skip the round-trip that CognoDB and TigerGraph incur, which is very likely the dominant reason for the large gaps above. Neo4j AuraDB Free is excluded entirely rather than reported with broken numbers.

## Caveats, stated plainly

Free-tier and locally-hosted instances both carry caveats — full
run-to-run variance is in `results/variance.md`, not smoothed over. Two
platforms (CognoDB, Memgraph) share the same Cypher query text and driver;
ArangoDB (AQL) and TigerGraph (GSQL) don't, so some of what we're measuring
is inevitably "the query language and driver," not only "the engine." We
called that out explicitly rather than pretending four platforms on three
query languages are a perfectly controlled experiment. Neo4j AuraDB Free
was attempted but excluded after its free-tier instance could not be
brought to a stable authenticated state within the assignment window —
documented in the repo's README rather than glossed over.

## Try it yourself

Everything — data loaders, workload runners, the exact Cypher/AQL/GSQL text
each platform ran, and the raw JSON behind every number above — is in the
public repo. Free-tier accounts take about fifteen minutes to set up;
`python scripts/run_benchmark.py --all` does the rest.

**Repo:** [github.com/akruthigoud/cognodb-benchmark](https://github.com/akruthigoud/cognodb-benchmark)

If you spot a methodology gap or want to add a sixth platform, PRs are
welcome — that's the point of publishing the harness, not just the numbers.

---

*Disclosure: this benchmark was produced as part of an evaluation for
CognoDB's parent company. The methodology, code, and analysis above are our
own; we do not have a financial stake in any platform's result.*
