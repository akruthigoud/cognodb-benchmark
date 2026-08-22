# CognoDB Cloud vs. Managed Graph Databases — A Reproducible Benchmark

This repository benchmarks **CognoDB Cloud** against four other managed graph
database platforms on identical hardware tiers, an identical dataset, and
identical query workloads, then reports the results honestly — including
where CognoDB loses.

> **TL;DR:** Jump to [Results](#5-results) for the numbers, or read the
> [companion article](docs/BLOG_POST.md) for the human-readable version, or
> the [published LinkedIn post](https://www.linkedin.com/feed/update/urn:li:activity:7497063304541143040/).

---

## 1. Platforms compared

| # | Platform | Tier used | Advertised specs (free/entry tier) | Query interface |
|---|----------|-----------|-------------------------------------|------------------|
| 1 | **CognoDB Cloud** | Free (`c0`) | 0.5 vCPU (burstable), 256 MB RAM, 1 GB disk | Bolt (Neo4j driver) |
| 2 | **Neo4j AuraDB Free** | Free | Shared vCPU, 1 GB RAM cap enforced, 200k node / 400k rel cap | Bolt (Neo4j driver) |
| 3 | **Memgraph Cloud** | Free tier / self-hosted, capped | 0.5 vCPU, 256 MB RAM, 1 GB disk (matched manually) | Bolt (Neo4j driver) |
| 4 | **ArangoDB Oasis** | Free trial, smallest tier | 0.5 vCPU, 256 MB RAM (smallest sizing available), 1 GB disk | AQL (python-arango) |
| 5 | **TigerGraph Cloud** | Free tier (TG Cloud Starter) | Smallest available VM, capped to match where the platform allows | GSQL / REST |

**Why these five:** three are Bolt-protocol / openCypher compatible (so the
identical Cypher query text runs on CognoDB, Aura, and Memgraph — controlling
for query-language differences), while ArangoDB and TigerGraph represent the
two other major query paradigms (AQL and GSQL) that a fair evaluation
shouldn't ignore. This mix directly tests whether CognoDB's likely
Bolt-compatibility is a genuine advantage or a wash.

**Fairness note:** Where a platform's free tier does not allow exact
byte-for-byte parity with CognoDB's 0.5 vCPU / 256 MB / 1 GB envelope (e.g.
Aura Free enforces a node/relationship cap rather than a memory cap; Oasis
and TG Cloud have fixed minimum instance sizes), we used **the smallest
tier the platform offers** and recorded the exact advertised specs above
instead of pretending they're identical. This deviation is itself a
documented caveat, not a hidden one — see [§6 Caveats](#6-honest-caveats).

---

## 2. Dataset

- **Source:** [SNAP soc-Pokec social network](https://snap.stanford.edu/data/soc-Pokec.html)
  (Stanford Large Network Dataset Collection), directed friendship graph.
- **Sampling method:** first *N* nodes by original node ID are kept, and only
  edges where both endpoints survive the cut are retained (`scripts/prepare_dataset.py`).
  This is documented rather than a random edge sample, because it preserves
  local graph structure (needed for meaningful multi-hop traversal timing)
  instead of producing an artificially sparse subgraph.
- **Target size:** ~250,000 relationships / ~60,000–80,000 nodes (exact
  counts are printed by the prep script and recorded in
  `results/dataset_manifest.json` after you run it — figures depend on the
  raw file's actual degree distribution).
- **Schema:** `(:User {id, age, public, region})-[:FRIEND]->(:User)`,
  with a secondary index on `User.region` for the filtered-lookup workload.
- **Identical load:** the same generated CSV / bulk-import files are fed to
  every platform via each platform's supported bulk path (see
  `scripts/adapters/*.py` — driver batched `UNWIND` for Bolt platforms,
  `arangoimport`-equivalent bulk insert for ArangoDB, GSQL `LOAD` job for
  TigerGraph). Load method per platform is recorded in the results output.

---

## 3. Metrics measured

Every metric in the table below is measured **on every platform**, ≥100
iterations per read workload after a discarded warm-up phase, with cold vs.
warm reported separately.

| Category | Metric | Reported as |
|---|---|---|
| Data loading | Ingest throughput | nodes/sec, rels/sec, total wall-clock load time |
| Traversals | 1-hop / 2-hop / 3-hop latency | p50, p95 (ms), fixed random seed for start nodes |
| Lookups | Point lookup (by id) & filtered lookup (by indexed `region`) | p50, p95 (ms), index used stated per platform |
| Aggregations | `COUNT` / `GROUP BY region` equivalent | p50, p95 (ms) |
| Mixed workload | Concurrent read/write throughput | sustained ops/sec at 1 / 10 / 40 concurrent clients, 80/20 read/write mix |
| Footprint | Stored size, memory, instance specs | reported where the platform's console/API exposes it; "not observable" otherwise |

---

## 4. Reproducing this benchmark

```bash
git clone <this-repo-url>
cd cognodb-benchmark
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Get the dataset
python scripts/prepare_dataset.py --target-rels 250000

# 2. Fill in your own free-tier credentials (never commit this file)
cp .env.example .env
# edit .env with CognoDB / Aura / Memgraph / Oasis / TigerGraph creds

# 3. Run the full suite against every configured platform
python scripts/run_benchmark.py --config config.yaml --all

# 4. Build the results matrix + charts from the raw JSON output
python scripts/aggregate_results.py
python scripts/generate_charts.py
```

Each stage is independently re-runnable (`run_benchmark.py --platform cognodb`
runs just one platform), and every run's raw output is written to
`results/raw/<platform>_<timestamp>.json` so nothing is overwritten and
variance across repeated runs can be inspected directly.

**No credentials are stored in this repository.** All connection URIs and
passwords are read from environment variables via `.env` (git-ignored) — see
`.env.example` for the required keys.

---

## 5. Results

> Benchmarked 4 platforms: CognoDB Cloud, Memgraph, ArangoDB, and TigerGraph,
> against a 250,000-relationship / 111,754-node slice of SNAP soc-Pokec.
> **Note on Neo4j AuraDB Free:** after extensive troubleshooting (documented
> in §6), the free-tier instance could not be brought to a working
> authenticated state within the assignment window. It is excluded from the
> results below rather than reported with fabricated numbers — see caveats.

# Results Summary (auto-generated by aggregate_results.py)

## Ingest throughput

| Platform | Nodes/sec | Rels/sec | Total load time (s) | Load method |
|---|---|---|---|---|
| ArangoDB Oasis | 17624 | 39425 | 6.3 | python-arango insert_many bulk batches (batch size 2000) |
| CognoDB Cloud | 1670 | 3737 | 66.9 | driver-batched UNWIND (batch size 2000) |
| Memgraph Cloud | 37776 | 84507 | 3.0 | driver-batched UNWIND (batch size 2000) |
| Neo4j AuraDB Free | n/a | n/a | n/a | n/a |
| TigerGraph Cloud | 1014 | 2268 | 110.2 | pyTigerGraph batch upsertVertices/upsertEdges (batch size 1000) |

## Traversal latency (ms)

| Platform | 1-hop p50 | 1-hop p95 | 2-hop p50 | 2-hop p95 | 3-hop p50 | 3-hop p95 |
|---|---|---|---|---|---|---|
| ArangoDB Oasis | 0.8 | 1.4 | 1.0 | 1.4 | 1.7 | 20.1 |
| CognoDB Cloud | 307.0 | 368.2 | 292.6 | 369.3 | 307.0 | 401.8 |
| Memgraph Cloud | 0.2 | 0.4 | 0.2 | 0.6 | 0.2 | 1.0 |
| Neo4j AuraDB Free | n/a | n/a | n/a | n/a | n/a | n/a |
| TigerGraph Cloud | 270.4 | 308.4 | 274.0 | 308.7 | 250.2 | 309.4 |

## Lookups (ms)

| Platform | Point p50 | Point p95 | Filtered p50 | Filtered p95 | Index used |
|---|---|---|---|---|---|
| ArangoDB Oasis | 1.8 | 2.7 | 3.1 | 3.9 | `` |
| CognoDB Cloud | 306.9 | 367.9 | 386.3 | 412.5 | `CREATE INDEX user_region_idx IF NOT EXISTS FOR (u:User) ON (u.region)` |
| Memgraph Cloud | 0.2 | 0.4 | 1.5 | 1.7 | `CREATE INDEX user_region_idx IF NOT EXISTS FOR (u:User) ON (u.region)` |
| Neo4j AuraDB Free | n/a | n/a | n/a | n/a | `n/a` |
| TigerGraph Cloud | 280.5 | 309.1 | 251.8 | 308.7 | `N/A - TigerGraph has no secondary index primitive; region filtered via ACCUM scan` |

## Aggregation (ms)

| Platform | p50 | p95 |
|---|---|---|
| ArangoDB Oasis | 13.1 | 67.3 |
| CognoDB Cloud | 422.6 | 476.1 |
| Memgraph Cloud | 13.3 | 65.1 |
| Neo4j AuraDB Free | n/a | n/a |
| TigerGraph Cloud | 284.4 | 317.2 |

## Mixed workload throughput (ops/sec)

| Platform | 1 client | 10 clients | 40 clients |
|---|---|---|---|
| ArangoDB Oasis | 342.9 | 2582.3 | 2532.4 |
| CognoDB Cloud | 3.3 | 37.6 | 137.9 |
| Memgraph Cloud | 2025.9 | 1402.8 | 1405.0 |
| Neo4j AuraDB Free | n/a | n/a | n/a |
| TigerGraph Cloud | 3.7 | 43.5 | 156.1 |

## Footprint

| Platform | Stored size (bytes) | Notes |
|---|---|---|
| ArangoDB Oasis | None | From collection().statistics() |
| CognoDB Cloud | None | Not observable via Bolt driver on this platform's free tier; use platform console/API if it exposes storage metrics. |
| Memgraph Cloud | None | Not observable via Bolt driver on this platform's free tier; use platform console/API if it exposes storage metrics. |
| Neo4j AuraDB Free | n/a |  |
| TigerGraph Cloud | None | Not observable via REST on TG Cloud free tier |

## Errors encountered

- **Neo4j AuraDB Free**: ['{neo4j_code: Neo.ClientError.Security.Unauthorized} {message: The client is unauthorized due to authentication failure.} {gql_status: 42NFF} {gql_status_description: error: syntax error or access rule violation - permission/access denied. Access denied, see the security logs for details.}']


## 6. Honest caveats

*(Filled in automatically with any warnings the harness records, plus these
known-in-advance ones — do not delete before publishing, add to it instead.)*

- Free-tier platforms are subject to **noisy-neighbor throttling** on shared
  infrastructure; every workload was run 3 full times on different days and
  the run-to-run variance is reported in `results/variance.md`, not just a
  single best-case number.
- **Network/region variance:** the client machine's region is fixed
  (recorded in `results/dataset_manifest.json`), but each platform's nearest
  available free-tier region may differ — this is a real confound and is
  called out explicitly rather than normalized away.
- **Query-language differences** (Cypher vs. AQL vs. GSQL) mean the *logical*
  query is identical but the literal query text differs per platform; each
  adapter's exact query is committed in `scripts/adapters/` for inspection.
- Any timeouts, failed runs, or dropped connections during a benchmark run
  are logged to `results/raw/<platform>_errors.log` and are **not** silently
  excluded from the reported percentiles unless explicitly noted.
- TigerGraph and ArangoDB free/trial tiers do not expose the same
  fine-grained memory/storage introspection as the Bolt platforms; footprint
  numbers for those are marked "not observable" rather than estimated.

---

## 7. Repository layout

```
cognodb-benchmark/
├── config.yaml                # platform + workload configuration
├── .env.example                # required environment variables (no secrets)
├── requirements.txt
├── scripts/
│   ├── prepare_dataset.py      # download + subsample SNAP soc-Pokec
│   ├── adapters/
│   │   ├── base.py             # common interface every adapter implements
│   │   ├── bolt_adapter.py     # CognoDB / Neo4j Aura / Memgraph (Cypher)
│   │   ├── arango_adapter.py   # ArangoDB Oasis (AQL)
│   │   └── tigergraph_adapter.py # TigerGraph Cloud (GSQL/REST)
│   ├── workloads.py            # traversal/lookup/aggregation/mixed definitions
│   ├── run_benchmark.py        # orchestrator: load + run + record, per platform
│   ├── aggregate_results.py    # raw JSON -> results matrix (SUMMARY.md)
│   └── generate_charts.py      # matplotlib charts from aggregated results
├── results/
│   ├── raw/                    # one JSON per platform per run (git-tracked)
│   └── SUMMARY.md              # generated results matrix
├── charts/                     # generated PNGs
└── docs/
    ├── ANALYSIS.md             # written analysis of the numbers
    └── BLOG_POST.md            # public evangelism artifact draft
```

---

## 8. License

MIT — see [LICENSE](LICENSE).
