# Pre-submission checklist

Run through this before emailing hr@wexa.ai — it's mapped directly to their
evaluation criteria (§8 of the assignment) so nothing gets missed.

## Methodology & fairness (25%)
- [ ] Ran `python scripts/prepare_dataset.py` and confirmed node/rel counts
      in `results/dataset_manifest.json` fall in the 100k–500k range.
- [ ] Filled in real credentials in `.env` (NOT committed) for all 5 platforms.
- [ ] Confirmed each platform's advertised specs in `config.yaml` match what
      you actually provisioned (screenshot the console page as backup evidence).
- [ ] Ran the full suite at least twice on different days
      (`results/raw/` should have ≥2 timestamped files per platform) to
      support `results/variance.md`.
- [ ] Reviewed README §6 caveats and added any new ones you hit in practice
      (throttling, timeouts, region mismatches, etc.) — don't delete the
      pre-written ones, they're real risks even if you didn't hit them.

## Completeness of metrics (20%)
- [ ] Every cell in README §5 (ingest, traversal x3 hops, point lookup,
      filtered lookup, aggregation, mixed workload x3 concurrency levels,
      footprint) is filled in for all 5 platforms — no "TBD" left over.
- [ ] `results/SUMMARY.md` was regenerated via `aggregate_results.py` AFTER
      the final run and pasted into README §5 (don't hand-edit numbers).

## Reproducibility & code quality (20%)
- [ ] `pip install -r requirements.txt` works in a clean venv.
- [ ] `python scripts/run_benchmark.py --platform cognodb` runs standalone
      without needing the other 4 platforms configured.
- [ ] No secrets anywhere in git history (`git log -p | grep -i password`
      should return nothing — check before your first push, not after).
- [ ] `.env.example` lists every required variable with no real values.

## README & analysis (15%)
- [ ] `docs/ANALYSIS.md` §2–3 (where CognoDB won/lost) are filled in with
      actual reasoning, not left as scaffolding text.
- [ ] Charts in `charts/` are generated and embedded/linked from README.

## Public communication & reach (20%)
- [ ] `docs/BLOG_POST.md` numbers section replaced with real findings.
- [ ] Post is published (LinkedIn, X, or blog) and set to public, not
      connections-only / unlisted.
- [ ] README links directly to the published post URL.
- [ ] Repo is public (check Settings -> General -> Danger Zone in GitHub,
      not just "not private by default").

## Final submission
- [ ] Email to hr@wexa.ai, subject line exactly:
      `CognoDB Assignment 1 – <Your Name>`
- [ ] Body includes both the repo URL and the published post/article URL.
- [ ] Sent within the 24-hour window from receipt.
