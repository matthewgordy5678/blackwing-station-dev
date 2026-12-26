# bw_zone_step_planner — staged zone-load planner (blocker row 12)

**The blocker.** Kino's geometry on the native map. The ceiling is on OUR
zones: 13 of our own zones is the most that has loaded together, and the
host's stock zones do NOT count toward it (a Kino run with 13 own zones on
Ashes played 12 minutes clean, 2026-12-08). Points stack the same way:
the default points cap is 8,200,000 — proven bounds: works at 8,110,794
(W327, 13 zones, 700 s, no ejection), ejected at 8.58M (per Claude 9,
2026-12-08; the 8.1M figure is the zone-merge cap, not the live-load
ceiling). Loads bigger than the cap still get staged, one stage per
session. This tool plans the stages.

**What it does**
- Reads an SMZ log and extracts every served zone with its size, in order —
  or reads a zones CSV/JSON manifest instead.
- Packs our zones, in order, into stages under both ceilings: ≤ 13 of our
  zones per stage and ≤ 8,200,000 of our points per stage (default cap;
  proven-live Kino total is 8,110,794). Both caps are flags (`--max-zones`, `--points-cap`).
  `--host-zones` / `--host-points` are context only and are never charged
  against the caps (fixed 2026-12-08 after Claude 9's check — the first
  version counted the host; the second used the 8.1M merge cap as the
  live cap and split off walk_der, which the proven set contradicts).
- `--points points.csv` (columns: name,points) fills in real per-zone
  points and makes the plan points-true.

**Samples (included)** — from the real Kino SMZ log (2026-12-08 12:59):
- `sample_plan_kino.md` (count only): all 13 of our zones fit one stage.
- `sample_plan_kino_points.md` (points-true, `kino_points.csv` from
  `kino_zone_points.json`, supplied 2026-12-08): the full set totals
  8,110,794 points and fits ONE stage at the proven-live cap — the same
  set that played 12 minutes clean. Biggest zones: guns 1,797,501;
  walk_der 926,640; theater_06 754,382.

**Run it (PC)**

```
py -3.12 bw_zone_step_planner.py <smz log or zones.csv> [--points points.csv] [--out plan.md]
```

**Honest limits**
- Collision-only zones (coll2d) carry no model points and count as 0.
- The 13-zone figure and the 8,200,000-point default cap rest on proven
  bounds, not hard limits — works at 8,110,794 (W327, 700 s, no
  ejection), ejected at 8.58M; the true ceiling sits between them.
  Treat a stage crash as new data (the plan tells you to split that
  stage, not retry it whole).
- Tests (5, all passing): log parsing uses the real SMZ log line shape;
  packing tests use synthetic manifests, including the our-zones-only cap.
- Read-only: it plans; it does not enable, install, or load anything.
