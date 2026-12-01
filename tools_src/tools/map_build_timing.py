"""map_build_timing.py - level_fit speedup helpers + per-stage build timing.

Blackwing Station, BO7 Zombies mod via Kronos. OFFLINE ONLY: pure Python,
no game, no Kronos, no BO7 launch, no injection, no anti-tamper anything.
Nothing here makes BO7 load new BO3 models; it only makes the existing
offline map build faster and reports where its time goes.

Two parts:

1. level_fit speedup (exact-result-preserving)
   ------------------------------------------------
   map_import.py level_fit() scans up to LF_MAX_CANDS = 15000 candidate
   spots per level, and for EACH candidate it re-iterated the whole `rel`
   dict (all occupied cells of that level). The patch in
   patches/level_fit_speed.patch replaces ONLY the two candidate loops in
   level_fit() with the logic implemented here in scan_level_candidates()
   and scan_start_candidates(). The proof of exactness is in the comments
   on those functions (and repeated in the patch): the upper-bound prune
   can only abandon a candidate that provably cannot be chosen, ties keep
   the earliest candidate, and the inner-loop order cannot change the
   result because hit is an integer sum and clash is existential.

2. per-stage build timing
   -----------------------
   timed("stage.name") is both a context manager and a decorator. It logs
   `stage <name>: <s>s`, records into a process-global registry, and
   write_build_report() writes build_report.json (stage -> seconds, plus
   counts the caller passes in) next to the build output. The patch in
   patches/timing.patch decorates build_pack / build_bundle / level_fit
   (map_import.py), export_obj (visual_bundle.py) and convert
   (model_convert.py) and adds one write_build_report() call at the end of
   each. If this module is missing, the patched files fall back to no-op
   timing (see the try/except import block in the patch) and build exactly
   as before.

Usage (standalone, no Blackwing files needed):
    from map_build_timing import timed, write_build_report
    with timed("map_import.build_bundle"):
        ...build...
    write_build_report("build_report.json", counts={"packs": 3})

    @timed("visual_bundle.export")
    def export(...): ...
"""

import contextlib
import functools
import json
import os
import time

__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# per-stage timing
# ---------------------------------------------------------------------------

# Process-global registry: stage name -> {"seconds": float, "calls": int}.
# timed() accumulates here by default so a bundle build that calls
# build_pack once per pack still reports one build_pack total (plus a call
# count). write_build_report() snapshots it; reset_timings() clears it.
_STAGES = {}


def _record(stage, seconds):
    row = _STAGES.setdefault(stage, {"seconds": 0.0, "calls": 0})
    row["seconds"] += seconds
    row["calls"] += 1


def format_stage_line(stage, seconds):
    """The one log line every stage prints: `stage <name>: <s>s`."""
    return "stage %s: %.2fs" % (stage, seconds)


def get_stages():
    """A copy of the accumulated registry (stage -> {"seconds", "calls"})."""
    return dict((k, dict(v)) for k, v in _STAGES.items())


def reset_timings():
    """Clear the accumulated registry (outermost entry points call this
    after writing their report, so the next build in the same process
    starts clean)."""
    _STAGES.clear()


class timed(object):
    """Time one build stage, as a context manager and as a decorator.

        with timed("map_import.level_fit"):
            level_fit(proj)

        @timed("map_import.build_pack")
        def build_pack(proj, ...): ...

    Logs `stage <name>: <s>s` (via print, or the `log` callable when one
    is given) and records into the global registry, or into `report` (a
    plain dict the caller owns) when one is passed. Timing never raises:
    if the wrapped code raises, the elapsed time is still recorded and
    the original exception propagates unchanged.
    """

    def __init__(self, stage, report=None, log=None):
        self.stage = stage
        self.report = report
        self.log = log if log is not None else print
        self._t0 = None
        self.seconds = None

    def __enter__(self):
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.seconds = time.perf_counter() - self._t0
        if self.report is not None:
            row = self.report.setdefault(self.stage, {"seconds": 0.0, "calls": 0})
            row["seconds"] += self.seconds
            row["calls"] += 1
        else:
            _record(self.stage, self.seconds)
        try:
            self.log(format_stage_line(self.stage, self.seconds))
        except Exception:
            pass
        return False  # never swallow the wrapped exception

    def __call__(self, fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with timed(self.stage, report=self.report, log=self.log):
                return fn(*args, **kwargs)
        return wrapper


def write_build_report(path, stages=None, counts=None):
    """Write build_report.json next to a build's output.

    {"tool": "map_build_timing", "version": "1.0.0",
     "generated": "<local time>", "stages": {name: seconds, ...},
     "stage_calls": {name: calls, ...},
     "total_seconds": <sum>, "counts": {...caller-supplied counts...}}

    stages: None = snapshot the global registry (what timed() recorded);
    or pass an explicit {name: seconds} / {name: {"seconds":..}} dict.
    Existing files are updated, not clobbered: stages already in the file
    are kept unless this call re-records them. Returns the dict written,
    or None when the file cannot be written (timing must never break a
    build -- callers wrap this in try/except anyway).
    """
    if stages is None:
        stages = get_stages()
    flat = {}
    calls = {}
    for name, row in stages.items():
        if isinstance(row, dict):
            flat[name] = float(row.get("seconds", 0.0))
            calls[name] = int(row.get("calls", 1))
        else:
            flat[name] = float(row)
            calls[name] = 1
    data = {"tool": "map_build_timing", "version": __version__,
            "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
            "stages": flat, "stage_calls": calls,
            "total_seconds": round(sum(flat.values()), 3),
            "counts": dict(counts or {})}
    try:
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    old = json.load(f)
            except (OSError, ValueError):
                old = {}
            if isinstance(old, dict) and isinstance(old.get("stages"), dict):
                merged = dict(old["stages"])
                merged.update(flat)
                data["stages"] = merged
                data["total_seconds"] = round(sum(merged.values()), 3)
                if isinstance(old.get("stage_calls"), dict):
                    mc = dict(old["stage_calls"])
                    mc.update(calls)
                    data["stage_calls"] = mc
                if isinstance(old.get("counts"), dict):
                    merged_counts = dict(old["counts"])
                    merged_counts.update(data["counts"])
                    data["counts"] = merged_counts
    except OSError:
        return None
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=1)
    except OSError:
        return None
    return data


# ---------------------------------------------------------------------------
# level_fit speedup -- reference implementations of the patched loops.
# The patch inlines this exact logic into map_import.py level_fit();
# these functions exist so tests and benchmarks can call the fast scan
# directly and compare it against the verbatim old loops.
# ---------------------------------------------------------------------------

def scan_level_candidates(cands, zmap, occupied, rel, flat_tol):
    """Fast version of the per-level (non-start) candidate scan in
    level_fit(). Returns the same (hit, ci, cj, cz) best tuple as the old
    loop, or None when no candidate is clear.

    Old loop (verbatim, map_import.py): for each candidate, skip it when
    its anchor cell is occupied, then walk all of rel: clash when any
    (ci+dx, cj+dy) is occupied, else hit += w for cells whose navmesh
    height is within flat_tol of the candidate height; keep the candidate
    only when hit is STRICTLY greater than the best so far.

    Exactness proof (why the prune cannot change the result):
    * rel is read ONCE into a list. The old code re-iterated the dict for
      every candidate; list(rel.items()) has the same entries.
    * The list is sorted heaviest-first. Order cannot change the result:
      hit is a sum of ints (commutative) and clash is existential (any
      occupied cell clashes, whatever the order).
    * rem = weight of the rel entries not yet visited. hit + rem is an
      upper bound on the candidate's final hit, because every unvisited
      entry can add at most its weight. A candidate is chosen only when
      its final hit is STRICTLY greater than best[0] (ties keep the
      earliest candidate in cands order, which is unchanged). So once
      hit + rem <= best[0], the candidate's final hit can never exceed
      best[0] and it can never be chosen: abandoning its scan (the
      `break`) changes nothing. A pruned candidate is skipped, never
      recorded as a clash -- it loses either way.
    * Once best hit equals the total weight of rel, no candidate can ever
      beat it (hit can never exceed the total), so the outer loop stops.
      Same argument as the prune, applied to the whole scan.
    """
    rel_list = sorted(rel.items(), key=lambda kv: -kv[1])
    total = sum(rel.values())
    zget = zmap.get
    best = None
    for (ci, cj), cz in cands:
        if (ci, cj) in occupied:
            continue
        hit = 0
        clash = False
        rem = total
        best_hit = best[0] if best is not None else -1
        for (dx, dy), w in rel_list:
            k = (ci + dx, cj + dy)
            if k in occupied:
                clash = True
                break
            z = zget(k)
            if z is not None and abs(z - cz) <= flat_tol:
                hit += w
            rem -= w
            if hit + rem <= best_hit:
                break  # prune: cannot beat best (see proof above)
        if clash:
            continue
        if rem and hit + rem <= best_hit:
            continue  # pruned above: cannot beat best
        if best is None or hit > best[0]:
            best = (hit, ci, cj, cz)
            if best[0] == total:
                break  # unbeatable: hit can never exceed the total weight
    return best


def scan_start_candidates(cands0, zmap, forbidden, fb, ob, rel0, relst,
                          nst, flat_tol):
    """Fast version of the start-level candidate scan in level_fit().
    Returns the same (key, ci, cj, cz) best tuple as the old loop, or None.

    Old loop (verbatim, map_import.py): for each candidate, skip it when
    its footprint touches `forbidden` (after a bounding-box quick reject),
    then hs = weight of the START ROOM cells on navmesh within flat_tol
    of the candidate height, h0 = the same for ALL of level 0, and
    key = (min(int(hs / nst * 10 + 1e-9), 9), h0); keep the candidate
    only when key is STRICTLY greater than the best so far.

    Exactness proof:
    * The two old passes (first over relst, then over rel0) are merged
      into ONE pass over rel0 with the start-room weight carried alongside
      each entry (relst.get(k, 0)). hs and h0 are sums of ints, so the
      merged pass gives the same totals; carrying the weight instead of
      relying on relst keys being a subset of rel0 keys makes the merge
      exact even if that subset property ever broke.
    * Entries are sorted heaviest-first (by level-0 weight). Order cannot
      change the sums, and the forbidden pre-check is unchanged and runs
      before the pass, exactly as before.
    * rem_st / rem_0 = start-room / level-0 weight not yet visited.
      hs + rem_st bounds the final hs from above and h0 + rem_0 bounds
      the final h0, so (bucket(hs + rem_st), h0 + rem_0) bounds the final
      key from above: bucket() is monotone in hs, so if the final bucket
      is below the bound bucket the final key is below the bound key
      whatever h0 is, and if the buckets are equal the final h0 is at
      most h0 + rem_0. A candidate is chosen only when its final key is
      STRICTLY greater than the best key. So once the bound key is <= the
      best key, the candidate can never be chosen and abandoning its scan
      changes nothing. Ties keep the earliest candidate in cands0 order,
      which is unchanged.
    * Once the best key equals the maximum possible key
      (min(int(total_start / nst * 10 + 1e-9), 9), total_level0), no
      candidate can beat it, so the outer loop stops.
    """
    merged = sorted(
        ((dx, dy, w, relst.get((dx, dy), 0)) for (dx, dy), w in rel0.items()),
        key=lambda t: -t[2])
    tot0 = sum(rel0.values())
    totst = sum(relst.values())
    max_key = (min(int(totst / nst * 10 + 1e-9), 9), tot0)
    zget = zmap.get
    best0 = None
    for (ci, cj), cz in cands0:
        if not (ci + ob[2] < fb[0] or ci + ob[0] > fb[2] or
                cj + ob[3] < fb[1] or cj + ob[1] > fb[3]):
            if any((ci + dx, cj + dy) in forbidden for dx, dy in rel0):
                continue
        hs = 0
        h0 = 0
        rem_st = totst
        rem_0 = tot0
        best_key = best0[0] if best0 is not None else None
        pruned = False
        for dx, dy, w, wst in merged:
            z = zget((ci + dx, cj + dy))
            if z is not None and abs(z - cz) <= flat_tol:
                h0 += w
                hs += wst
            rem_st -= wst
            rem_0 -= w
            if best_key is not None:
                bk = min(int((hs + rem_st) / nst * 10 + 1e-9), 9)
                if (bk, h0 + rem_0) <= best_key:
                    pruned = True
                    break  # prune: cannot beat best (see proof above)
        if pruned:
            continue
        key = (min(int(hs / nst * 10 + 1e-9), 9), h0)
        if best0 is None or key > best0[0]:
            best0 = (key, ci, cj, cz)
            if best0[0] == max_key:
                break  # unbeatable
    return best0


def _noop(*_args, **_kwargs):
    return None


# Backwards-friendly alias: the stage name in the log line is "stage ...".
__all__ = ["timed", "format_stage_line", "get_stages", "reset_timings",
           "write_build_report", "scan_level_candidates",
           "scan_start_candidates", "__version__"]
