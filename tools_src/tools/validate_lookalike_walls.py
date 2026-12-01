r"""validate_lookalike_walls.py - feed the look-alike score + live wall results back into Map Maker Validate.

Upgrade #6, 2026-12-01. Offline only, stdlib only, no Tk import at module level.

What it does
------------
Map Maker already computes two things that never reached the Validate tab:

1. The LOOK SCORE (tools/lookalike.py score(), 0..100 per room + per map,
   weights SCORE_W = walls .28, material .13, colour .08, props .17,
   entities .10, floor .12, roof .12). The score *computation* is already
   wired to Map Maker's Checks tab ("Look score", map_maker.pyw look_score,
   ~L2834 in the 2026-12-01 file) and writes
   data/maps/<map>_look_score.json. What was NOT wired was feeding that
   score into Validate. This module reads the cached score file (or calls
   lookalike.score() fresh when asked) and turns it into Validate rows.
2. The LIVE WALL RESULTS from an in-game self-test run (main-pc Claude
   runs BO7; this module never launches it). The self-test writes
   cod25/kronos/blackwing_selftest_out/results.json (an nengine store:
   {"values": {"line_001": "START ...", ...}}) and the summary line
   "walls B/N blocked, door .., pad .., nav rooms R/T". This module
   ingests that file -- or a map_live_results.py results() dict saved as
   JSON, or the summary line as plain text -- and turns it into per-wall
   Validate rows, in exactly the shape map_maker_core.validate() uses
   ({"level": "bad"|"warn"|"info", "kind", "text", "layer", "id"}).

Per-wall verdicts (a wall that BLOCKS in every tile gets NO individual
row -- the tab lists problems; it is counted in the summary row, the same
rule validate_3d.py uses for passing rooms):

* a tile with result FAILS, a named badspot, or a jump Fail  -> "bad" row
  naming the wall, the tile class, and (for jumps) the peak vs the band top.
* a wall named in the summary's fail list ("fail: e0_b37 x3") but with no
  per-tile row parsed -> "bad" row that says so: the wall failed, but
  which tile is not recorded.
* a tile with result MISS (the test never reached that wall) -> "warn"
  row: inconclusive, re-test.
* a wall the live results name that is not in this project -> "warn" row.

The Barn rule (the reason this module exists)
---------------------------------------------
The Barn draft (AbacusAI, bw_barn_kowakujo_100clear_draft) test-built
81/81 tiles and in game the self-test read "walls 1/4 blocked" -- 3 of
4 walls let the player through -- but the self-test did not log wall
ids, so per-wall rows were Inconclusive. This module MUST NOT guess
which wall failed: when a results file has a blocked count below the
tested count and names no failing wall, it emits ONE "bad" summary row
saying exactly that ("which wall(s) failed is Inconclusive: the
self-test did not log wall ids -- re-test with per-wall ids, e.g. the
diag v2b pack, tools/upgrade_barn_wall_draft.py, which tags all 81 tile
rows with their source wall id e0_b37 / e0_b60 / e0_b72 / e0_b92 /
e0_b93") and NO per-wall fail rows. When the ids ARE present (diag v2b
or a fail list), the failing walls get named "bad" rows and the rest
are counted as passing.

Wall-geometry cross-check (diagnosis, not a fix)
------------------------------------------------
For every wall the live results implicate -- and, when no wall is
named, for every project wall whose numbers look wrong -- the module
compares the wall's collision band against its own half-height, both
taken from the project file (never hard-coded): band_top vs
center_z + half_z. A band that tops out well below the wall top is
surfaced as a "warn" row ("wall geometry"), e.g. "wall e0_b37:
collision band tops out at 148, 252 below the wall top 400
(centre z 192 + half-height 208) -- if the loader uses the band, the
top 252 in is open; compare the draft wall entries with a passing pack
(e.g. imp_mustafar_m_lf_v2) and check what the loader actually uses".
The numbers 148 / 192 / 208 for the Barn draft come from the
2026-12-01 group-chat findings and are NOT verified against repo
files (the Barn draft project is not in the public repo); the module
recomputes them from whatever project it is given, and the synthetic
Barn fixture in tests/ reproduces those reported numbers so the
arithmetic is checked, not the claim.

What it does NOT do
-------------------
* It does NOT fix walls by itself, change the project, or write a
  _wallfix copy. It surfaces the diagnosis so the fix can be made
  (map_live_results.fix_walls() already turns failed walls into
  per-wall actions on a COPY; this module only points at it).
* It does NOT load anything into BO7, change the look-alike, or touch
  BO7 / Kronos / game memory. Kronos v1.42 cannot load new models,
  materials, zones or world textures; the look-alike props (BO7 stock
  props kitbashed to resemble BO3) are the only look that loads in BO7
  today, which is why the look-alike score is the look that matters
  in Validate. That is stated plainly, not as a limitation of this
  module: no tool here changes what Kronos can load.
* It does NOT run the look-alike score on every edit, and it does NOT
  re-run the in-game test. The Validate tab keeps CACHED rows from the
  last explicit refresh (button "Look + live walls", or loading a
  results.json); run_validate() only appends the cache, mirroring
  validate_3d.py. A fresh score is computed only by the "Check look
  score" button (which runs the existing lookalike.score()).
* It does NOT publish anything. Live results stay local; run
  tools\\publish_safety.py before anything goes to GitHub/Drive.

Inputs (all optional, independently):
  project dict (needs rooms[].id, walls[].id/center/half/band/room).
  live: a map_live_results results() dict, or a path to results.json /
        a live-results JSON / a text file holding the summary line.
  score: a lookalike.score() dict, or a path to <map>_look_score.json.

Thresholds (this module's choice, documented here, not the repo's):
  look-alike room score < 50 -> "warn" row naming the score's reason;
  50..79 -> counted in the summary only; >= 80 -> nothing. A map
  score < 50 makes the summary row "warn", otherwise "info".

Usage from Map Maker (see INTEGRATION.md for the patch):
  import validate_lookalike_walls as VLW
  result = VLW.check_all(proj, project_path=..., results_path=...,
                         score_path=...)
  rows = result["rows"]            # Validate-tab rows, ready to append
  VLW.next_steps(result)           # what to check next (Barn checklist)

CLI (headless, same verdicts):
  py -3.12 validate_lookalike_walls.py check <project.json>
          [--results <results.json>] [--score <look_score.json>]
          [--refresh-score] [--json]
  exit 0 = no "bad" row, 1 = any "bad" row, 2 = no input / error.
  --refresh-score calls lookalike.score() fresh (needs the repo's
  tools/ on the path; it writes the cached score file) instead of
  reading the cache.
"""

import argparse
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# Look-alike thresholds (see module docstring: this module's choice).
LOOK_WARN_BELOW = 50.0
LOOK_GOOD_AT = 80.0
GEOMETRY_LIST_MAX = 5          # max walls named in one geometry row

# --- self-test summary line, same grammar as map_live_results.RE_SUM ---
RE_SUM = re.compile(r"walls (\d+)/(\d+) blocked(.*?), door (.+?), pad (.+?), nav rooms (\d+)/(\d+)")
RE_FAILS = re.compile(r"; walls \d+/\d+ blocked \(fail:([^)]*)\)")
RE_JUMPSUM = re.compile(r"; jump (\d+)/(\d+) held(?: \(over:([^)]*)\))?")
RE_DOORWAY = re.compile(r"; doorway (.*)$")
RE_TILE = re.compile(r"\[(?:(\S+) )?((?:m:\S+)|\d+x\d+x\d+) yaw (-?\d+) mid-ground (-?\d+) push (-?\d+)/(-?\d+)\]")
RE_TILE_AT = re.compile(r"tile at (-?\d+) (-?\d+) (-?\d+)")
RE_SRC = re.compile(r"\{src (-?\d+) (-?\d+)(?: clone #(\d+))?")
RE_RES = re.compile(r"=(BLOCKS|FAILS|MISS)")
RE_JUMP = re.compile(r"\(jump (Pass|Fail)[^)]*?peak (-?\d+) vs top")
RE_BAD = re.compile(r"(?:(\S+) @ )?(-?\d+) (-?\d+);")
RE_SOURCE_WALL = re.compile(r"source wall (e0_\w+)")


# ------------------------------------------------------------------ small helpers


def _load_json(path):
    """-> (data, error-string-or-None)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except (OSError, ValueError) as e:
        return None, "could not read %s: %s" % (path, e)


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def _fmt_mtime(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "?"


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _wall_ids(proj):
    return [w["id"] for w in (proj.get("walls") or [])
            if isinstance(w, dict) and w.get("id")]


def _room_ids(proj):
    return [r["id"] for r in (proj.get("rooms") or [])
            if isinstance(r, dict) and r.get("id")]


# ------------------------------------------------------------------ live-results parsing
# map_live_results.py is the reference parser (parse_summary /
# parse_tiles / parse_badspots); it is used when importable, and the
# regexes above are the fallback so this module stays stdlib-only and
# usable next to a bare results.json. The diag v2b pack appends
# "<source wall e0_b37>" to the self-test tile detail string; both
# paths extract that id when the tile bracket carries no box.


def _live_parsers():
    """(parse_summary, parse_tiles, parse_badspots) from map_live_results, or None."""
    try:
        import map_live_results as _LR
        return _LR.parse_summary, _LR.parse_tiles, _LR.parse_badspots
    except Exception:  # noqa: BLE001 - the fallback regexes below cover it
        return None


def parse_summary_text(text):
    """'walls B/N blocked, door .., pad .., nav rooms R/T[; ...]' -> dict or None."""
    parsers = _live_parsers()
    if parsers:
        s = parsers[0](text or "")
        if s is not None:
            return s
    m = RE_SUM.search(text or "")
    if not m:
        return None
    out = {"walls_blocked": int(m.group(1)), "walls_tested": int(m.group(2)),
           "door": m.group(4).strip(), "pad": m.group(5).strip(),
           "nav_rooms": int(m.group(6)), "nav_total": int(m.group(7)),
           "source_switched": "source brush switched" in m.group(3),
           "fail_boxes": {}, "jump": None, "doorway": None}
    rest = (text or "")[m.end():]
    f = RE_FAILS.search(rest)
    if f:
        for part in f.group(1).split(","):
            pm = re.match(r"\s*(\S+) x(\d+)", part)
            if pm:
                out["fail_boxes"][pm.group(1)] = int(pm.group(2))
    j = RE_JUMPSUM.search(rest)
    if j:
        out["jump"] = {"held": int(j.group(1)), "tried": int(j.group(2)),
                       "over": (j.group(3) or "").split()}
    d = RE_DOORWAY.search(rest)
    if d:
        out["doorway"] = parse_doorway_text(d.group(1))
    return out


def parse_doorway_text(text):
    text = (text or "").strip()
    res = text.split(" ", 1)[0] if text else "none"
    boxes = []
    m = re.search(r"closed by our walls:([^;]*);", text)
    if m:
        boxes = m.group(1).split()
    return {"result": res, "boxes": boxes, "text": text}


def parse_tiles_text(text):
    """selftest_walls text -> [{box, cls, yaw, mid, push_solid, push_open, at, src, result, jump}]."""
    parsers = _live_parsers()
    if parsers:
        tiles = parsers[1](text or "")
        return [_fix_tile_source_wall(t, text) for t in tiles]
    heads = list(RE_TILE.finditer(text or ""))
    out = []
    for i, h in enumerate(heads):
        seg = (text or "")[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(text or "")]
        box = h.group(1)
        t = {"box": box if box and box != "?" else None, "cls": h.group(2),
             "yaw": int(h.group(3)), "mid": int(h.group(4)),
             "push_solid": int(h.group(5)), "push_open": int(h.group(6)),
             "at": None, "src": None, "result": None, "jump": None}
        a = RE_TILE_AT.search(seg)
        if a:
            t["at"] = [int(a.group(1)), int(a.group(2)), int(a.group(3))]
        s = RE_SRC.search(seg)
        if s:
            t["src"] = {"x": int(s.group(1)), "y": int(s.group(2)),
                        "clone": int(s.group(3)) if s.group(3) else None}
        r = RE_RES.search(seg)
        if r:
            t["result"] = r.group(1)
        jm = RE_JUMP.search(seg)
        if jm:
            t["jump"] = {"result": jm.group(1), "peak": int(jm.group(2))}
        out.append(_fix_tile_source_wall(t, seg))
    return out


def _fix_tile_source_wall(tile, seg):
    """Diag v2b: '<source wall e0_b37>' in the tile detail names the wall
    even when the tile bracket carries no box (or a '?')."""
    if tile.get("box"):
        return tile
    m = RE_SOURCE_WALL.search(seg or "")
    if m:
        tile = dict(tile)
        tile["box"] = m.group(1)
    return tile


def parse_badspots_text(text):
    """'tiles that let the player through at: e0_b37 @ x y; ...' -> [{box, x, y}]."""
    parsers = _live_parsers()
    if parsers:
        return parsers[2](text or "")
    body = (text or "").split(":", 1)[1] if ":" in (text or "") else (text or "")
    return [{"box": m.group(1), "x": int(m.group(2)), "y": int(m.group(3))}
            for m in RE_BAD.finditer(body)]


def _lines_from_store(data):
    """nengine-store results.json -> the self-test lines, in order."""
    vals = data.get("values", data) if isinstance(data, dict) else {}
    keys = sorted(k for k in vals if isinstance(k, str) and k.startswith("line_"))
    lines = [str(vals[k]) for k in keys]
    if not lines and isinstance(vals, dict):
        # a store that kept the lines under other keys, or a flat dict
        lines = [str(v) for k, v in sorted(vals.items())
                 if isinstance(v, str) and ("walls " in v or "selftest" in v.lower())]
    return lines


def load_results_file(path):
    """results.json / live-results JSON / summary text -> normalised live dict.

    -> {"source", "summary": dict|None, "tiles": [...], "badspots": [...],
        "doorway": dict|None, "mtime": float|None, "notes": [...]}
    Tiles/badspots carry "wall" (the project wall id) as well as "box".
    Never raises for a malformed file: the error lands in "notes" and
    the summary stays None, so the caller can say "no usable live
    results" instead of crashing Validate.
    """
    out = {"source": path, "summary": None, "tiles": [], "badspots": [],
           "doorway": None, "mtime": _mtime(path), "notes": []}
    if not path or not os.path.isfile(path):
        out["notes"].append("live results file not found: %s" % path)
        return out
    data, err = _load_json(path)
    lines = []
    if err is None and isinstance(data, dict):
        if "values" in data or any(str(k).startswith("line_") for k in data):
            lines = _lines_from_store(data)
        elif isinstance(data.get("summary"), dict) and isinstance(data.get("tiles"), list):
            # map_live_results results() dict saved as JSON
            out["summary"] = dict(data["summary"])
            out["tiles"] = [dict(t) for t in data["tiles"]]
            out["badspots"] = [dict(b) for b in (data.get("badspots") or [])]
            out["doorway"] = dict(data["doorway"]) if isinstance(data.get("doorway"), dict) else None
            for t in out["tiles"]:
                t.setdefault("wall", t.get("wall") or t.get("box"))
            for b in out["badspots"]:
                b.setdefault("wall", b.get("wall") or b.get("box"))
            if isinstance(out["summary"].get("doorway"), dict) and out["doorway"] is None:
                out["doorway"] = out["summary"]["doorway"]
            return out
        elif isinstance(data.get("summary"), str):
            lines = [data["summary"]]
        elif data.get("walls_blocked") is not None:
            out["summary"] = {"walls_blocked": int(data["walls_blocked"]),
                              "walls_tested": int(data.get("walls_tested") or 0),
                              "door": str(data.get("door", "?")), "pad": str(data.get("pad", "?")),
                              "nav_rooms": int(data.get("nav_rooms") or 0),
                              "nav_total": int(data.get("nav_total") or 0),
                              "fail_boxes": dict(data.get("fail_boxes") or {}),
                              "jump": data.get("jump"), "doorway": data.get("doorway")}
            return out
        elif isinstance(data.get("summary_text"), str):
            lines = [data["summary_text"]]
        else:
            out["notes"].append("live results file %s is JSON but holds no summary, "
                                "tiles, or line_* values I recognise" % path)
            return out
    else:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = [ln.rstrip("\r\n") for ln in f]
        except OSError as e:
            out["notes"].append("could not read live results file %s: %s" % (path, e))
            return out
    for ln in lines:
        s = parse_summary_text(ln)
        if s is not None and out["summary"] is None:
            out["summary"] = s
            if s.get("doorway"):
                out["doorway"] = s["doorway"]
        if "selftest_walls" in ln or RE_TILE.search(ln):
            for t in parse_tiles_text(ln):
                t.setdefault("wall", t.get("box"))
                out["tiles"].append(t)
        if "let the player through" in ln or "badspot" in ln.lower():
            for b in parse_badspots_text(ln):
                b.setdefault("wall", b.get("box"))
                out["badspots"].append(b)
        if "doorway" in ln.lower() and out["doorway"] is None:
            m = RE_DOORWAY.search(ln)
            if m:
                out["doorway"] = parse_doorway_text(m.group(1))
    if out["summary"] is None and not out["tiles"] and not out["badspots"]:
        out["notes"].append("no self-test summary / wall tiles found in %s" % path)
    return out


# ------------------------------------------------------------------ look-alike score


def default_score_path(proj, project_path=None):
    """Where <map>_look_score.json should be: the lookalike.score_path()
    location when lookalike is importable, else next to the project."""
    try:
        import lookalike as _LK
        return _LK.score_path(proj)
    except Exception:  # noqa: BLE001
        pass
    if project_path:
        base = os.path.dirname(os.path.abspath(project_path))
        for cand in (os.path.join(base, (proj.get("map") or "") + "_look_score.json"),
                     os.path.join(base, "data", "maps", (proj.get("map") or "") + "_look_score.json")):
            if os.path.isfile(cand):
                return cand
        return os.path.join(base, (proj.get("map") or "") + "_look_score.json")
    return None


def load_look_score(score_path=None, proj=None, project_path=None):
    """Cached score file -> (score dict|None, error-or-None)."""
    path = score_path or (default_score_path(proj, project_path) if proj else None)
    if not path:
        return None, "no look-alike score file known (no project path)"
    data, err = _load_json(path)
    if err:
        return None, err
    if not isinstance(data, dict) or not isinstance(data.get("rooms"), list):
        return None, "%s is not a look-alike score file (no rooms list)" % path
    data = dict(data)
    data.setdefault("path", path)
    return data, None


def compute_look_score(proj, write=False):
    """Fresh lookalike.score() (the same call the Checks-tab button
    makes). Raises ImportError when lookalike.py is not importable --
    callers that only need the cache should use load_look_score()."""
    import lookalike as _LK
    return _LK.score(proj, log=lambda *a: None, write=write)


def check_look_score(proj, score=None, score_path=None, project_path=None):
    """Score dict/file -> {"status", "score", "rows", "rooms", "source"}.

    status: "pass" | "warn" | "no_score". Per-room rows only for rooms
    under LOOK_WARN_BELOW; 50..79 rooms are counted in the summary.
    """
    result = {"status": "no_score", "score": None, "rows": [],
              "rooms": {}, "source": score_path, "summary": ""}
    err = None
    if score is None:
        score, err = load_look_score(score_path, proj, project_path)
        if score is not None:
            result["source"] = score.get("path") or score_path
    if score is None:
        result["rows"] = [{"level": "warn", "kind": "look score",
                           "text": "No look-alike score yet -- run Look score "
                                   "(Checks tab) first%s" % (" (%s)" % err if err else ""),
                           "layer": None, "id": None}]
        result["summary"] = "look-alike score: none yet (run Look score)"
        return result
    rooms = {}
    rows = []
    n_warn = 0
    for r in score.get("rooms") or []:
        rid = r.get("room")
        if not rid:
            continue
        sc = _num(r.get("score"))
        rooms[rid] = {"score": sc, "parts": r.get("parts") or {},
                      "reason": r.get("reason") or "",
                      "wall_len": r.get("wall_len"), "wall_cov": r.get("wall_cov"),
                      "wall_area_cov": r.get("wall_area_cov"),
                      "props_src": r.get("props_src"), "props_placed": r.get("props_placed"),
                      "pieces": r.get("pieces")}
        if sc is not None and sc < LOOK_WARN_BELOW:
            n_warn += 1
            rows.append({"level": "warn", "kind": "look score",
                         "text": "look-alike score %.1f/100 for room %s -- %s"
                                 % (sc, rid, (r.get("reason") or "lowest part: %s" % r.get("worst"))),
                         "layer": "rooms", "id": rid})
    msc = _num(score.get("score"))
    worst = (score.get("rooms") or [{}])[0] if score.get("rooms") else {}
    result["rooms"] = rooms
    result["score"] = msc
    result["status"] = "warn" if (msc is not None and msc < LOOK_WARN_BELOW) or n_warn else "pass"
    result["summary"] = ("look-alike score: %.1f/100 for %s on %s; %d room(s) under %d"
                         % (msc if msc is not None else 0.0, score.get("map", "?"),
                            score.get("host", "?"), n_warn, LOOK_WARN_BELOW)
                         + ("; worst room %s %.1f (%s)"
                            % (worst.get("room"), _num(worst.get("score")) or 0.0,
                               (worst.get("reason") or "")[:80]) if worst.get("room") else ""))
    rows.append({"level": "warn" if result["status"] == "warn" else "info",
                 "kind": "look score", "text": result["summary"],
                 "layer": None, "id": None})
    result["rows"] = rows
    return result


# ------------------------------------------------------------------ wall geometry (diagnosis, from the project)


def wall_geometry(proj, wall_id):
    """One project wall -> {"wall", "band", "top", "band_top", "gap", ...} or None.

    band = w["band"] or [center_z - half_z, center_z + half_z]; top =
    center_z + half_z. gap = top - band_top: how much of the wall's own
    height the collision band does not cover. A missing band is not an
    error (the loader falls back to centre +/- half) and is reported
    as gap None, not as a finding.
    """
    walls = {w["id"]: w for w in (proj.get("walls") or [])
             if isinstance(w, dict) and w.get("id")}
    w = walls.get(wall_id)
    if not w:
        return None
    cz = _num((w.get("center") or [0, 0, 0])[2] if len(w.get("center") or []) > 2 else None)
    hz = _num((w.get("half") or [0, 0, 0])[2] if len(w.get("half") or []) > 2 else None)
    if cz is None or hz is None:
        return {"wall": wall_id, "band": None, "top": None, "band_top": None,
                "gap": None, "note": "wall %s has no usable centre/half z" % wall_id}
    band = w.get("band")
    if band is None:
        return {"wall": wall_id, "band": None, "top": cz + hz, "band_top": cz + hz,
                "gap": None, "note": "no band recorded (loader falls back to centre +/- half)"}
    try:
        b0, b1 = float(band[0]), float(band[1])
    except (TypeError, ValueError, IndexError):
        return {"wall": wall_id, "band": band, "top": cz + hz, "band_top": None,
                "gap": None, "note": "wall %s has an unreadable band %r" % (wall_id, band)}
    return {"wall": wall_id, "band": [b0, b1], "top": cz + hz, "band_top": b1,
            "gap": (cz + hz) - b1, "centre_z": cz, "half_z": hz,
            "note": ""}


def geometry_rows(proj, wall_ids, reason):
    """'warn' rows for walls whose band tops out below the wall top.

    reason: why these walls are being checked (e.g. "failed live" or
    "unattributed live failure"). Walls with no band, or a band that
    covers the full height, get no row.
    """
    findings = []
    for wid in wall_ids:
        g = wall_geometry(proj, wid)
        if g and g.get("gap") is not None and g["gap"] > 1:
            findings.append(g)
    if not findings:
        return []
    named = findings[:GEOMETRY_LIST_MAX]
    extra = len(findings) - len(named)
    text = "; ".join(
        "wall %s: collision band tops out at %g, %g below the wall top %g "
        "(centre z %g + half-height %g)"
        % (g["wall"], g["band_top"], g["gap"], g["top"], g["centre_z"], g["half_z"])
        for g in named)
    if extra:
        text += "; (+%d more wall(s) with a short band)" % extra
    text += (" -- %s; if the loader uses the band, the top is open: compare "
             "these wall entries with a passing pack (e.g. imp_mustafar_m_lf_v2) "
             "and check what the loader actually uses (band or half-height)" % reason)
    return [{"level": "warn", "kind": "wall geometry", "text": text,
             "layer": "walls", "id": named[0]["wall"]}]


# ------------------------------------------------------------------ live walls -> rows


def check_walls(proj, live=None, results_path=None, project_path=None):
    """Live results -> {"status", "rows", "walls", "summary", ...}.

    status: "pass" | "fail" | "warn" | "no_data". "fail" = a wall is
    known to have let the player through, or the summary says walls
    failed with no wall named (Inconclusive -- see module docstring).
    """
    result = {"status": "no_data", "rows": [], "walls": {},
              "summary": "", "source": results_path, "next": []}
    if live is None:
        if not results_path:
            result["rows"] = [{"level": "info", "kind": "live wall",
                               "text": "No live wall results loaded -- pick a "
                                       "results.json (in-game self-test) to feed back here",
                               "layer": None, "id": None}]
            result["summary"] = "live walls: no results loaded"
            return result
        live = load_results_file(results_path)
    if isinstance(live, str):
        live = load_results_file(live)
    result["source"] = live.get("source") or results_path
    for n in live.get("notes") or []:
        result["rows"].append({"level": "warn", "kind": "live wall", "text": n,
                               "layer": None, "id": None})
    walls = {w["id"]: w for w in (proj.get("walls") or [])
             if isinstance(w, dict) and w.get("id")}
    summ = live.get("summary") or {}
    per = {}

    def rec(wid):
        return per.setdefault(wid, {"fails": 0, "blocks": 0, "miss": 0,
                                    "jumped": [], "badspots": [], "classes": set(),
                                    "named_in_summary": 0, "detail": "tile"})

    for t in live.get("tiles") or []:
        wid = t.get("wall") or t.get("box")
        if not wid:
            continue
        r = rec(wid)
        if t.get("cls"):
            r["classes"].add(str(t["cls"]))
        if t.get("result") == "FAILS":
            r["fails"] += 1
        elif t.get("result") == "BLOCKS":
            r["blocks"] += 1
        elif t.get("result") == "MISS":
            r["miss"] += 1
        if isinstance(t.get("jump"), dict) and t["jump"].get("result") == "Fail":
            r["jumped"].append(t["jump"].get("peak"))
    for box, n in (summ.get("fail_boxes") or {}).items():
        r = rec(box)
        r["named_in_summary"] += int(n or 0)
        if r["fails"] == 0 and r["blocks"] == 0:
            r["detail"] = "summary-only"
    for b in live.get("badspots") or []:
        wid = b.get("wall") or b.get("box")
        if not wid:
            continue
        r = rec(wid)
        r["fails"] += 1
        r["badspots"].append((b.get("x"), b.get("y")))
    for box in ((summ.get("jump") or {}).get("over") or []):
        if box in per and not per[box]["jumped"]:
            per[box]["jumped"].append(None)
    dw = live.get("doorway") or summ.get("doorway") or {}
    doorway_boxes = dw.get("boxes") or [] if isinstance(dw, dict) else []
    doorway_fail = isinstance(dw, dict) and dw.get("result") == "Fail"

    rows = list(result["rows"])
    failed_walls, passed_walls, inconclusive_walls = [], [], []
    for wid, r in sorted(per.items()):
        r["classes"] = sorted(r["classes"])
        result["walls"][wid] = r
        if wid not in walls:
            rows.append({"level": "warn", "kind": "live wall",
                         "text": "live results name wall %s, which is not in this project "
                                 "(stale results, or a renamed wall?)" % wid,
                         "layer": None, "id": None})
            continue
        if r["fails"] or r["named_in_summary"]:
            failed_walls.append(wid)
            if r["detail"] == "summary-only" and not r["fails"]:
                rows.append({"level": "bad", "kind": "live wall",
                             "text": "live wall %s: failed in %d tile(s) named in the "
                                     "self-test summary, with no per-tile detail "
                                     "(which tile failed is not recorded)"
                                     % (wid, r["named_in_summary"] or r["fails"]),
                             "layer": "walls", "id": wid})
            else:
                extra = ""
                if r["badspots"]:
                    extra = " (badspot at %s)" % ", ".join(
                        "%s %s" % (x, y) for x, y in r["badspots"][:3])
                rows.append({"level": "bad", "kind": "live wall",
                             "text": "live wall %s: player went through in %d tile(s)%s%s"
                                     % (wid, r["fails"],
                                        (" (class %s)" % ", ".join(r["classes"])) if r["classes"] else "",
                                        extra),
                             "layer": "walls", "id": wid})
        elif r["miss"]:
            inconclusive_walls.append(wid)
            rows.append({"level": "warn", "kind": "live wall",
                         "text": "live wall %s: test did not reach this wall (MISS) -- "
                                 "inconclusive, re-test" % wid,
                         "layer": "walls", "id": wid})
        elif r["blocks"]:
            passed_walls.append(wid)
        if r["jumped"]:
            peaks = [p for p in r["jumped"] if p is not None]
            g = wall_geometry(proj, wid)
            top = g["band_top"] if g and g.get("band_top") is not None else None
            rows.append({"level": "bad", "kind": "live wall",
                         "text": "live wall %s: player jumped over (peak %s vs band top %s)"
                                 % (wid, max(peaks) if peaks else "?",
                                    ("%g" % top) if top is not None else "?"),
                         "layer": "walls", "id": wid})
    if doorway_fail:
        for box in doorway_boxes:
            if box in walls:
                rows.append({"level": "bad", "kind": "live wall",
                             "text": "live wall %s: doorway check failed -- this wall closes "
                                     "the doorway; shorten or move it by hand" % box,
                             "layer": "walls", "id": box})
                if box not in failed_walls:
                    failed_walls.append(box)

    # --- the summary, and the Barn rule: never guess which wall failed
    blocked = summ.get("walls_blocked")
    tested = summ.get("walls_tested")
    n_failed_known = len(failed_walls)
    if blocked is not None and tested is not None:
        n_failed = max(0, tested - blocked)
        unattributed = n_failed - n_failed_known
        summ_text = ("live walls: %d/%d blocked, door %s, pad %s, nav rooms %d/%d"
                     % (blocked, tested, summ.get("door", "?"), summ.get("pad", "?"),
                        summ.get("nav_rooms", 0), summ.get("nav_total", 0)))
        if n_failed == 0:
            result["summary"] = summ_text + " -- all tested walls blocked"
            rows.append({"level": "info", "kind": "live walls", "text": result["summary"],
                         "layer": None, "id": None})
            result["status"] = "fail" if any(p["level"] == "bad" for p in rows) else "pass"
        elif n_failed_known == 0:
            result["summary"] = summ_text + " -- which wall(s) failed is Inconclusive"
            rows.append({"level": "bad", "kind": "live walls",
                         "text": "%s -- which wall(s) failed is Inconclusive: "
                                 "the self-test did not log wall ids, so no "
                                 "per-wall row can be given (guessing would blame the wrong "
                                 "wall). Re-test with per-wall ids (diag v2b pack, "
                                 "tools/upgrade_barn_wall_draft.py) and load that results.json."
                                 % summ_text,
                         "layer": None, "id": None})
            result["status"] = "fail"
            rows += geometry_rows(proj, _wall_ids(proj),
                                  "no failing wall is named, so every wall is a suspect")
        else:
            result["summary"] = summ_text + (" -- failed wall(s): %s"
                                             % ", ".join(failed_walls))
            if unattributed > 0:
                rows.append({"level": "warn", "kind": "live walls",
                             "text": "%s -- %d of the %d failed wall(s) are not named in "
                                     "these results (Inconclusive which one(s)); the named "
                                     "wall(s) above are certain, the rest are not"
                                     % (summ_text, unattributed, n_failed),
                             "layer": None, "id": None})
            else:
                rows.append({"level": "bad", "kind": "live walls", "text": result["summary"],
                             "layer": None, "id": None})
            result["status"] = "fail"
            rows += geometry_rows(proj, failed_walls, "failed in the live test")
    elif per:
        # tiles / badspots but no summary line: derive the picture from them
        result["summary"] = ("live walls: %d wall(s) failed (%s), %d passed, %d inconclusive "
                             "(no summary line in these results)"
                             % (len(failed_walls), ", ".join(failed_walls) or "-",
                                len(passed_walls), len(inconclusive_walls)))
        rows.append({"level": "bad" if failed_walls else "info", "kind": "live walls",
                     "text": result["summary"], "layer": None, "id": None})
        result["status"] = "fail" if failed_walls else ("warn" if inconclusive_walls else "pass")
        if failed_walls:
            rows += geometry_rows(proj, failed_walls, "failed in the live test")
    else:
        result["summary"] = "live walls: no wall results in %s" % (result["source"] or "input")
        rows.append({"level": "warn", "kind": "live walls", "text": result["summary"],
                     "layer": None, "id": None})
        result["status"] = "warn"

    # stale results: the project changed after the test ran
    if results_path and project_path:
        rm, pm = _mtime(results_path), _mtime(project_path)
        if rm is not None and pm is not None and pm > rm:
            rows.append({"level": "warn", "kind": "live walls",
                         "text": "live results are older than the project (results %s, project "
                                 "saved %s) -- these walls may already have changed; re-test"
                                 % (_fmt_mtime(rm), _fmt_mtime(pm)),
                         "layer": None, "id": None})
            if result["status"] == "pass":
                result["status"] = "warn"
    result["rows"] = rows
    result["counts"] = {"failed": len(failed_walls), "passed": len(passed_walls),
                        "inconclusive": len(inconclusive_walls),
                        "blocked": blocked, "tested": tested}
    return result


# ------------------------------------------------------------------ combined check


def check_all(proj, project_path=None, results_path=None, score_path=None,
              live=None, score=None, refresh_score=False):
    """Both feeds at once -> {"status", "rows", "walls", "look", "summary", "next_steps"}.

    status: "pass" | "warn" | "fail" | "no_data". A missing feed is a
    warn/info row, never a crash; a "bad" row anywhere makes it "fail".
    """
    if refresh_score:
        try:
            score = compute_look_score(proj, write=True)
        except Exception as e:  # noqa: BLE001 - fall back to the cache
            score = None
            _refresh_err = str(e)
        else:
            _refresh_err = None
    else:
        _refresh_err = None
    look = check_look_score(proj, score=score, score_path=score_path,
                            project_path=project_path)
    if _refresh_err:
        look["rows"].append({"level": "warn", "kind": "look score",
                             "text": "fresh look-alike score failed (%s); showing the cached score"
                                     % _refresh_err, "layer": None, "id": None})
    walls = check_walls(proj, live=live, results_path=results_path,
                        project_path=project_path)
    rows = list(look["rows"]) + list(walls["rows"])
    if look["status"] == "no_score" and walls["status"] == "no_data":
        status = "no_data"
    elif any(p["level"] == "bad" for p in rows):
        status = "fail"
    elif any(p["level"] == "warn" for p in rows):
        status = "warn"
    else:
        status = "pass"
    result = {"status": status, "rows": rows, "walls": walls,
              "look": look, "project": proj.get("map"),
              "summary": "%s | %s" % (look["summary"], walls["summary"])}
    result["next_steps"] = next_steps(result)
    return result


def validate_rows(proj, project_path=None, results_path=None, score_path=None,
                  live=None, score=None):
    """Validate-tab rows only (what map_maker_core calls). Never raises."""
    try:
        return check_all(proj, project_path=project_path, results_path=results_path,
                         score_path=score_path, live=live, score=score)["rows"]
    except Exception as e:  # noqa: BLE001 - a check failure is a row, never a crash
        return [{"level": "warn", "kind": "live wall",
                 "text": "Look-alike / live-wall check failed: %s" % e,
                 "layer": None, "id": None}]


def next_steps(result):
    """What to check next, from the combined result (Barn checklist)."""
    steps = []
    walls = result.get("walls") or {}
    look = result.get("look") or {}
    counts = walls.get("counts") or {}
    if walls.get("status") == "fail" and counts.get("blocked") is not None \
            and counts.get("tested") is not None and not (walls.get("walls") or {}):
        steps.append("Re-test with per-wall ids: the diag v2b pack "
                     "(tools/upgrade_barn_wall_draft.py) tags all 81 tile rows with "
                     "their source wall id (e0_b37 / e0_b60 / e0_b72 / e0_b92 / e0_b93); "
                     "load that pack alone, run the self-test, and load its results.json here.")
    failed = [wid for wid, r in (walls.get("walls") or {}).items() if r.get("fails")]
    if failed:
        steps.append("Compare the failed wall(s) %s with a passing pack "
                     "(e.g. imp_mustafar_m_lf_v2): check the wall entries the loader "
                     "actually uses -- band vs half-height -- and whether the failing "
                     "walls' bands top out below their wall tops." % ", ".join(failed))
        steps.append("Fix the wall(s) in Map Maker (band top, piece class, or source), "
                     "then re-test in game; this module does not change the project. "
                     "map_live_results.fix_walls() can draft per-wall actions on a COPY.")
    if walls.get("status") == "pass" and counts.get("blocked"):
        steps.append("Walls pass in game (%d/%d blocked); no wall fix needed from "
                     "these results." % (counts["blocked"], counts.get("tested") or 0))
    if look.get("status") == "warn":
        worst = (look.get("rooms") or {})
        low = sorted(((v.get("score") or 0, k) for k, v in worst.items() if (v.get("score") or 0) < LOOK_WARN_BELOW))
        if low:
            steps.append("Lowest look-alike room(s): %s -- %s"
                         % (", ".join("%s %.1f" % (k, s) for s, k in low[:3]),
                            (worst[low[0][1]].get("reason") or "")))
        steps.append("Improve the look-alike in the lowest room(s) first (wall coverage / "
                     "material / props); re-run Look score and refresh this tab. The "
                     "look-alike is the only look Kronos v1.42 can load in BO7.")
    return steps


# ------------------------------------------------------------------ CLI


def _print_result(result, as_json=False):
    if as_json:
        print(json.dumps(result, indent=1, default=str))
        return
    for r in result["rows"]:
        mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "missing": "MISS"}.get(
            r["level"], "?")
        print("%-4s %-14s %s" % (r["level"].upper(), r["kind"], r["text"]))
    print(result["summary"])
    for s in result.get("next_steps") or []:
        print("NEXT: %s" % s)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="Validate rows for one project")
    c.add_argument("project", help="project json")
    c.add_argument("--results", default=None, help="results.json / live-results JSON / summary text file")
    c.add_argument("--score", default=None, help="look-alike score json (default: the cached file)")
    c.add_argument("--refresh-score", action="store_true",
                   help="compute the look-alike score fresh with lookalike.score() instead of the cache")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    proj, err = _load_json(a.project)
    if err or not isinstance(proj, dict):
        print("cannot read project: %s" % (err or "not a project"), file=sys.stderr)
        return 2
    try:
        result = check_all(proj, project_path=a.project, results_path=a.results,
                           score_path=a.score, refresh_score=a.refresh_score)
    except Exception as e:  # noqa: BLE001
        print("check failed: %s" % e, file=sys.stderr)
        return 2
    _print_result(result, as_json=a.json)
    return 1 if any(p["level"] == "bad" for p in result["rows"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
