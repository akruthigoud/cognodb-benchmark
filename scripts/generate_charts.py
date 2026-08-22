"""
Generates the charts referenced in README §5 from results/raw/*.json:
  - charts/ingest_throughput.png
  - charts/traversal_latency.png (grouped bar, p50 & p95 by hop depth)
  - charts/mixed_throughput_vs_concurrency.png (line chart)
"""

import glob
import json
import os
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def load_latest_per_platform():
    runs_by_platform = defaultdict(list)
    for path in sorted(glob.glob("results/raw/*.json")):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        runs_by_platform[data["platform"]].append(data)
    return {p: sorted(r, key=lambda x: x["timestamp"])[-1] for p, r in runs_by_platform.items()}


def chart_ingest(results):
    labels = [r["label"] for r in results.values()]
    rels_per_sec = [r.get("load", {}).get("rels_per_sec", 0) for r in results.values()]

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(labels, rels_per_sec, color="#4C72B0")
    ax.set_ylabel("Relationships/sec")
    ax.set_title("Ingest throughput by platform")
    plt.xticks(rotation=20, ha="right")
    plt.tight_layout()
    plt.savefig("charts/ingest_throughput.png", dpi=150)
    plt.close(fig)


def chart_traversal(results):
    hops = ["1hop", "2hop", "3hop"]
    fig, ax = plt.subplots(figsize=(9, 5))
    width = 0.12
    x = range(len(hops))
    for i, (platform, r) in enumerate(results.items()):
        p50s = [r.get("traversals", {}).get(h, {}).get("p50_ms", 0) for h in hops]
        ax.bar([xi + i * width for xi in x], p50s, width=width, label=r["label"])
    ax.set_xticks([xi + width * (len(results) - 1) / 2 for xi in x])
    ax.set_xticklabels(["1-hop", "2-hop", "3-hop"])
    ax.set_ylabel("p50 latency (ms)")
    ax.set_title("Traversal latency (p50) by hop depth")
    ax.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig("charts/traversal_latency.png", dpi=150)
    plt.close(fig)


def chart_mixed(results):
    fig, ax = plt.subplots(figsize=(8, 5))
    for platform, r in results.items():
        mw = sorted(r.get("mixed_workload", []), key=lambda m: m["concurrency"])
        if not mw:
            continue
        ax.plot([m["concurrency"] for m in mw], [m["ops_per_sec"] for m in mw], marker="o", label=r["label"])
    ax.set_xlabel("Concurrent clients")
    ax.set_ylabel("Sustained ops/sec")
    ax.set_title("Mixed read/write throughput vs. concurrency")
    ax.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig("charts/mixed_throughput_vs_concurrency.png", dpi=150)
    plt.close(fig)


def main():
    os.makedirs("charts", exist_ok=True)
    results = load_latest_per_platform()
    if not results:
        print("No results found in results/raw/. Run scripts/run_benchmark.py first.")
        return
    chart_ingest(results)
    chart_traversal(results)
    chart_mixed(results)
    print("Wrote charts/ingest_throughput.png, traversal_latency.png, mixed_throughput_vs_concurrency.png")


if __name__ == "__main__":
    main()
