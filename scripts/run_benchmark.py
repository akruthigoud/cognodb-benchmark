"""
Orchestrates a full benchmark run for one or all configured platforms:
  1. connect + wipe
  2. create indexes
  3. bulk load (timed -> ingest throughput)
  4. traversal / lookup / aggregation workloads (warmup + N iterations, percentiles)
  5. mixed concurrent read/write workload at each configured concurrency level
  6. footprint
  7. write raw JSON to results/raw/<platform>_<timestamp>.json

Usage:
    python scripts/run_benchmark.py --config config.yaml --all
    python scripts/run_benchmark.py --config config.yaml --platform cognodb
"""

import argparse
import csv
import json
import os
import random
import sys
import time
import traceback
from dataclasses import asdict

import yaml
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
from adapters.bolt_adapter import BoltAdapter
from adapters.arango_adapter import ArangoAdapter
from adapters.tigergraph_adapter import TigerGraphAdapter
from workloads import (
    run_traversal_workload,
    run_point_lookup_workload,
    run_filtered_lookup_workload,
    run_aggregation_workload,
    run_mixed_workload_pool,
)

load_dotenv()


def build_adapter(name: str, cfg: dict):
    ptype = cfg["adapter"]
    if ptype == "bolt":
        return BoltAdapter(
            label=cfg["label"],
            uri=os.environ[cfg["uri_env"]],
            user=os.environ[cfg["user_env"]],
            password=os.environ[cfg["password_env"]],
            advertised_specs=cfg["advertised_specs"],
        )
    elif ptype == "arango":
        return ArangoAdapter(
            label=cfg["label"],
            uri=os.environ[cfg["uri_env"]],
            user=os.environ[cfg["user_env"]],
            password=os.environ[cfg["password_env"]],
            db_name=os.environ[cfg["db_name_env"]],
            advertised_specs=cfg["advertised_specs"],
        )
    elif ptype == "tigergraph":
        return TigerGraphAdapter(
            label=cfg["label"],
            host=os.environ[cfg["host_env"]],
            user=os.environ[cfg["user_env"]],
            password=os.environ[cfg["password_env"]],
            graph_name=os.environ[cfg["graph_name_env"]],
            advertised_specs=cfg["advertised_specs"],
        )
    else:
        raise ValueError(f"Unknown adapter type: {ptype}")


def load_node_ids(nodes_csv: str) -> list[int]:
    with open(nodes_csv, newline="", encoding="utf-8") as f:
        return [int(row["id"]) for row in csv.DictReader(f)]


def load_regions(nodes_csv: str) -> list[str]:
    with open(nodes_csv, newline="", encoding="utf-8") as f:
        return sorted({row["region"] for row in csv.DictReader(f)})


def run_one_platform(name: str, platform_cfg: dict, full_cfg: dict) -> dict:
    print(f"\n=== {platform_cfg['label']} ===")
    result = {
        "platform": name,
        "label": platform_cfg["label"],
        "advertised_specs": platform_cfg["advertised_specs"],
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "errors": [],
    }

    nodes_csv = os.path.join(full_cfg["dataset"]["csv_dir"], "nodes.csv")
    edges_csv = os.path.join(full_cfg["dataset"]["csv_dir"], "edges.csv")
    all_node_ids = load_node_ids(nodes_csv)
    regions = load_regions(nodes_csv)

    rng = random.Random(full_cfg["dataset"]["seed"])
    sample_pool_size = full_cfg["workloads"]["random_start_node_count"]
    start_nodes = rng.sample(all_node_ids, min(sample_pool_size, len(all_node_ids)))

    adapter = build_adapter(name, platform_cfg)
    try:
        adapter.connect()
        print("  connected. wiping existing data...")
        adapter.wipe()

        print("  creating indexes...")
        adapter.create_indexes()
        result["index_query"] = adapter.last_query

        print("  bulk loading dataset (this is the ingest-throughput measurement)...")
        load_result = adapter.bulk_load(nodes_csv, edges_csv)
        result["load"] = asdict(load_result)
        nps = load_result.nodes_loaded / load_result.wall_clock_seconds if load_result.wall_clock_seconds else 0
        rps = load_result.rels_loaded / load_result.wall_clock_seconds if load_result.wall_clock_seconds else 0
        result["load"]["nodes_per_sec"] = nps
        result["load"]["rels_per_sec"] = rps
        print(f"    loaded {load_result.nodes_loaded} nodes / {load_result.rels_loaded} rels "
              f"in {load_result.wall_clock_seconds:.1f}s ({nps:.0f} nodes/s, {rps:.0f} rels/s)")

        wl_cfg = full_cfg["workloads"]
        warmup, iters = wl_cfg["warmup_iterations"], wl_cfg["read_iterations"]

        print("  running traversal workloads (1/2/3-hop)...")
        result["traversals"] = {}
        for hops in wl_cfg["traversal_hops"]:
            wr = run_traversal_workload(adapter, start_nodes, hops, warmup, iters)
            result["traversals"][f"{hops}hop"] = asdict(wr)
            print(f"    {hops}-hop: p50={wr.p50_ms:.2f}ms p95={wr.p95_ms:.2f}ms errors={wr.errors}")

        print("  running point + filtered lookups...")
        pl = run_point_lookup_workload(adapter, start_nodes, warmup, iters)
        fl = run_filtered_lookup_workload(adapter, regions, warmup, iters)
        result["point_lookup"] = asdict(pl)
        result["filtered_lookup"] = asdict(fl)
        print(f"    point p50={pl.p50_ms:.2f}ms p95={pl.p95_ms:.2f}ms | filtered p50={fl.p50_ms:.2f}ms p95={fl.p95_ms:.2f}ms")

        print("  running aggregation workload...")
        agg = run_aggregation_workload(adapter, warmup, iters)
        result["aggregation"] = asdict(agg)
        print(f"    p50={agg.p50_ms:.2f}ms p95={agg.p95_ms:.2f}ms")

        print("  running mixed read/write workload at each concurrency level...")
        result["mixed_workload"] = []
        mw_cfg = wl_cfg["mixed_workload"]
        for concurrency in mw_cfg["concurrency_levels"]:
            print(f"    concurrency={concurrency} ...")
            worker_adapters = [adapter]
            for _ in range(concurrency - 1):
                a = build_adapter(name, platform_cfg)
                a.connect()
                worker_adapters.append(a)
            try:
                mw_result = run_mixed_workload_pool(
                    worker_adapters, all_node_ids, mw_cfg["duration_seconds"], mw_cfg["read_write_ratio"],
                    seed=full_cfg["dataset"]["seed"],
                )
                result["mixed_workload"].append(mw_result)
                print(f"      {mw_result['ops_per_sec']:.1f} ops/sec, p50={mw_result['p50_ms']:.2f}ms, "
                      f"p95={mw_result['p95_ms']:.2f}ms, errors={mw_result['errors']}")
            finally:
                for a in worker_adapters[1:]:
                    a.close()

        print("  collecting footprint...")
        fp = adapter.footprint()
        result["footprint"] = asdict(fp)

    except Exception as e:  # noqa: BLE001 - record and move on, don't kill the whole suite
        tb = traceback.format_exc()
        print(f"  !! ERROR on {name}: {e}\n{tb}")
        result["errors"].append(str(e))
        result["traceback"] = tb
    finally:
        adapter.close()

    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--platform", help="run a single platform by config key")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    with open(args.config) as f:
        cfg = yaml.safe_load(f)

    os.makedirs("results/raw", exist_ok=True)

    targets = [args.platform] if args.platform else list(cfg["platforms"].keys())
    if not args.platform and not args.all:
        print("Specify --platform <name> or --all")
        sys.exit(1)

    for name in targets:
        platform_cfg = cfg["platforms"][name]
        result = run_one_platform(name, platform_cfg, cfg)
        ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        out_path = f"results/raw/{name}_{ts}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print(f"  -> wrote {out_path}")


if __name__ == "__main__":
    main()
