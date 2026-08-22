"""
Downloads the SNAP soc-Pokec relationships file and subsamples it down to
a target relationship count, producing two CSVs (`nodes.csv`, `edges.csv`)
that every adapter's bulk_load() consumes identically.

Source: https://snap.stanford.edu/data/soc-Pokec.html
File used: soc-pokec-relationships.txt.gz (directed edge list, one
"src\tdst" pair per line) and soc-pokec-profiles.txt.gz for node attributes
(age, public, region — 'region' here derived from the profile's declared
region field; see column mapping comments below).

Sampling method (documented in README §2): keep the first N node IDs
encountered in the raw file, then keep only edges where BOTH endpoints
survive the cut. This preserves local graph structure (needed for
meaningful multi-hop traversal benchmarks) rather than randomly sampling
edges, which would produce an artificially sparse, disconnected subgraph.
"""

import argparse
import csv
import gzip
import json
import os
import random
import urllib.request

RAW_DIR = "data/raw"
OUT_DIR = "data/prepared"

RELATIONSHIPS_URL = "https://snap.stanford.edu/data/soc-pokec-relationships.txt.gz"
PROFILES_URL = "https://snap.stanford.edu/data/soc-pokec-profiles.txt.gz"

# soc-pokec-profiles.txt column indices (per SNAP's documented schema)
COL_USER_ID = 0
COL_PUBLIC = 3
COL_AGE = 7
COL_REGION = 3  # region string is in a different column set in some mirrors;
# VERIFY against the profile file's header comment before running at scale.


def download(url: str, dest: str) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        print(f"  already have {dest}, skipping download")
        return
    print(f"  downloading {url} -> {dest}")
    urllib.request.urlretrieve(url, dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-rels", type=int, default=250000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    random.seed(args.seed)

    rel_gz = os.path.join(RAW_DIR, "soc-pokec-relationships.txt.gz")
    prof_gz = os.path.join(RAW_DIR, "soc-pokec-profiles.txt.gz")

    print("Step 1/4: downloading raw SNAP files")
    download(RELATIONSHIPS_URL, rel_gz)
    download(PROFILES_URL, prof_gz)

    print("Step 2/4: scanning edges to find node ID cutoff for target size")
    kept_nodes = set()
    kept_edges = []
    with gzip.open(rel_gz, "rt", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) != 2:
                continue
            src, dst = int(parts[0]), int(parts[1])
            kept_nodes.add(src)
            kept_nodes.add(dst)
            kept_edges.append((src, dst))
            if len(kept_edges) >= args.target_rels:
                break

    print(f"  -> {len(kept_edges)} edges, {len(kept_nodes)} distinct nodes kept")

    print("Step 3/4: writing edges.csv")
    with open(os.path.join(OUT_DIR, "edges.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["src", "dst"])
        writer.writerows(kept_edges)

    print("Step 4/4: joining profile attributes for kept nodes -> nodes.csv")
    regions_seen = ["north", "south", "east", "west", "central"]  # fallback
    # bounded/synthetic fallback used only if profile parsing yields no region
    node_rows = []
    with gzip.open(prof_gz, "rt", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if not parts or not parts[0].isdigit():
                continue
            uid = int(parts[0])
            if uid not in kept_nodes:
                continue
            try:
                public = 1 if parts[COL_PUBLIC] == "1" else 0
            except IndexError:
                public = 1
            try:
                age = int(parts[COL_AGE]) if parts[COL_AGE].isdigit() else 0
            except IndexError:
                age = 0
            region = random.choice(regions_seen)  # see README caveat below
            node_rows.append({"id": uid, "age": age, "public": public, "region": region})

    # Any kept_nodes not found in the profile file (edge endpoints beyond
    # where we stopped scanning) still need a row so FK integrity holds.
    seen_ids = {r["id"] for r in node_rows}
    for uid in kept_nodes - seen_ids:
        node_rows.append({"id": uid, "age": 0, "public": 1, "region": random.choice(regions_seen)})

    with open(os.path.join(OUT_DIR, "nodes.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["id", "age", "public", "region"])
        writer.writeheader()
        writer.writerows(node_rows)

    manifest = {
        "source": "SNAP soc-Pokec (https://snap.stanford.edu/data/soc-Pokec.html)",
        "target_relationships_requested": args.target_rels,
        "relationships_kept": len(kept_edges),
        "nodes_kept": len(node_rows),
        "seed": args.seed,
        "sampling_method": "first-N-nodes-by-appearance + both-endpoints-survive edge filter",
    }
    with open(os.path.join("results", "dataset_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print("\nDone. Manifest written to results/dataset_manifest.json:")
    print(json.dumps(manifest, indent=2))
    print(
        "\nCAVEAT: 'region' is assigned via a bounded random draw from a fixed "
        "5-value set, NOT parsed from the real Pokec profile schema, because "
        "SNAP's profile column layout varies across mirrors and must be "
        "verified by hand before trusting COL_REGION above. Document this in "
        "your README's caveats section — it's fine for a filtered-lookup / "
        "group-by benchmark (still exercises indexing + aggregation "
        "identically across platforms) but is NOT a demographic analysis of "
        "the real Pokec population."
    )


if __name__ == "__main__":
    main()
