"""
Defines how each metric category in README §3 is actually executed against
a connected adapter, including warm-up discarding, percentile computation,
and the concurrent mixed read/write workload.
"""

import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import numpy as np

from adapters.base import GraphDBAdapter, QueryTiming


@dataclass
class WorkloadResult:
    op: str
    p50_ms: float
    p95_ms: float
    n: int
    errors: int
    error_samples: list = field(default_factory=list)


def _percentiles(timings: list[QueryTiming]) -> WorkloadResult:
    ok = [t.elapsed_ms for t in timings if t.error is None]
    errs = [t.error for t in timings if t.error is not None]
    if not ok:
        return WorkloadResult(op=timings[0].op if timings else "unknown", p50_ms=-1, p95_ms=-1, n=0, errors=len(errs), error_samples=errs[:5])
    arr = np.array(ok)
    return WorkloadResult(
        op=timings[0].op,
        p50_ms=float(np.percentile(arr, 50)),
        p95_ms=float(np.percentile(arr, 95)),
        n=len(ok),
        errors=len(errs),
        error_samples=errs[:5],
    )


def run_traversal_workload(adapter: GraphDBAdapter, start_nodes: list[int], hops: int, warmup: int, iters: int) -> WorkloadResult:
    for i in range(warmup):
        adapter.traversal(start_nodes[i % len(start_nodes)], hops)
    timings = [adapter.traversal(start_nodes[i % len(start_nodes)], hops) for i in range(iters)]
    return _percentiles(timings)


def run_point_lookup_workload(adapter: GraphDBAdapter, node_ids: list[int], warmup: int, iters: int) -> WorkloadResult:
    for i in range(warmup):
        adapter.point_lookup(node_ids[i % len(node_ids)])
    timings = [adapter.point_lookup(node_ids[i % len(node_ids)]) for i in range(iters)]
    return _percentiles(timings)


def run_filtered_lookup_workload(adapter: GraphDBAdapter, regions: list[str], warmup: int, iters: int) -> WorkloadResult:
    for i in range(warmup):
        adapter.filtered_lookup(regions[i % len(regions)])
    timings = [adapter.filtered_lookup(regions[i % len(regions)]) for i in range(iters)]
    return _percentiles(timings)


def run_aggregation_workload(adapter: GraphDBAdapter, warmup: int, iters: int) -> WorkloadResult:
    for _ in range(warmup):
        adapter.aggregation()
    timings = [adapter.aggregation() for _ in range(iters)]
    return _percentiles(timings)


def run_mixed_workload(
    adapter: GraphDBAdapter,
    node_ids: list[int],
    concurrency: int,
    duration_seconds: int,
    read_write_ratio: float,
    seed: int = 42,
) -> dict:
    """Runs a fixed-duration mixed read/write workload at a given client
    concurrency and returns sustained ops/sec plus latency percentiles.

    NOTE: adapters using an HTTP-based client (Arango, TigerGraph) are
    generally not thread-safe on a single shared connection object; this
    function assumes one adapter instance per worker thread. See
    run_benchmark.py for how per-thread adapters are constructed.
    """
    rng = random.Random(seed)
    stop_at = time.perf_counter() + duration_seconds
    timings: list[QueryTiming] = []

    def worker(worker_adapter: GraphDBAdapter):
        local_timings = []
        local_rng = random.Random(seed + id(worker_adapter))
        while time.perf_counter() < stop_at:
            nid = local_rng.choice(node_ids)
            if local_rng.random() < read_write_ratio:
                local_timings.append(worker_adapter.mixed_read(nid))
            else:
                tgt = local_rng.choice(node_ids)
                local_timings.append(worker_adapter.mixed_write(nid, tgt))
        return local_timings

    # Caller is responsible for passing already-connected, thread-dedicated
    # adapters via `adapter_factory` in run_benchmark.py; here we accept a
    # list of adapters, one per thread.
    raise NotImplementedError(
        "run_mixed_workload expects per-thread adapters; call run_mixed_workload_pool instead."
    )


def run_mixed_workload_pool(
    adapters: list[GraphDBAdapter],
    node_ids: list[int],
    duration_seconds: int,
    read_write_ratio: float,
    seed: int = 42,
) -> dict:
    """`adapters` is a list of already-connected adapter instances, one per
    desired concurrent client (i.e. len(adapters) == concurrency level)."""
    stop_at = time.perf_counter() + duration_seconds

    def worker(worker_adapter: GraphDBAdapter, worker_seed: int):
        local_timings = []
        local_rng = random.Random(worker_seed)
        while time.perf_counter() < stop_at:
            nid = local_rng.choice(node_ids)
            if local_rng.random() < read_write_ratio:
                local_timings.append(worker_adapter.mixed_read(nid))
            else:
                tgt = local_rng.choice(node_ids)
                local_timings.append(worker_adapter.mixed_write(nid, tgt))
        return local_timings

    all_timings: list[QueryTiming] = []
    with ThreadPoolExecutor(max_workers=len(adapters)) as pool:
        futures = [pool.submit(worker, a, seed + i) for i, a in enumerate(adapters)]
        for f in as_completed(futures):
            all_timings.extend(f.result())

    ok = [t for t in all_timings if t.error is None]
    errs = [t for t in all_timings if t.error is not None]
    ops_per_sec = len(ok) / duration_seconds if duration_seconds > 0 else 0.0
    latency_ms = np.array([t.elapsed_ms for t in ok]) if ok else np.array([0.0])

    return {
        "concurrency": len(adapters),
        "ops_per_sec": ops_per_sec,
        "p50_ms": float(np.percentile(latency_ms, 50)),
        "p95_ms": float(np.percentile(latency_ms, 95)),
        "total_ops": len(all_timings),
        "errors": len(errs),
    }
