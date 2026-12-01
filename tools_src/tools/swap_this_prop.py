r"""swap_this_prop.py - "Swap this prop" in the Map Maker Validate tab.

Item 4, 2026-12-01. Offline only, stdlib only, no Tk import at module level.

What it does
------------
For every room, name the SINGLE prop swap that would raise that room's
look-alike score the most, as Validate rows in exactly the shape
map_maker_core.validate() uses ({"level": "bad"|"warn"|"info", "kind",
"text", "layer", "id"}). Each swap row reports the room, the old score,
the new score, the prop to swap out, the prop to swap in, and why
(shape / colour / material delta).

The arithmetic is lookalike.score() itself, not a new formula. In
score() (tools/lookalike.py, SCORE_W = walls .28, material .13,
colour .08, props .17, entities .10, floor .12, roof .12) a room's
score is the weighted mean of its parts, and the props part is

    props = 0.5 * min(1, placed / src) + 0.5 * mean(match of placed props)

A one-for-one prop swap changes nothing else: the placed count, the
wall / material / colour / entity / floor / roof parts and the room's
weight sum are all unchanged. So for a room whose parts are P and
whose weight sum is tw = sum(SCORE_W[k] for k in P):

    new_score = old_score + SCORE_W["props"] * (new_props - old_props) * 100 / tw
    new_props = 0.5 * min(1, placed / src) + 0.5 * new_mean_match

where new_mean_match is the mean of the placed prop match scores with
the swapped prop's score replaced by the candidate's. That is the
whole computation: no other part is touched, and no score is ever
guessed -- every candidate score is either measured by
lookalike.score1() (the exact function kitbash_props() uses) in a
fresh run, or supplied in the swap cache file (see below). If the best
swap cannot be computed for a room (no placed props, no candidate
data, a stale placed-prop list), the row says exactly that and no
swap is suggested for that room.

Where the inputs come from (three layers, never mixed silently)
---------------------------------------------------------------
1. The cached look-alike score file (data/maps/<map>_look_score.json,
   written by the Checks-tab "Look score" button) -- the room scores
   and parts, exactly as upgrade #6 reads them.
2. Placed props: the look-alike plan's panels of kind "prop"
   (model = the BO7 prop placed, src = the BO3 source model,
   score = the kitbash match score). lookalike.build() does NOT save
   the panels in <map>_lookalike_plan.json, so a fresh run writes them
   into the swap cache file instead (see 3).
3. The swap cache file, data/maps/<map>_swap_props.json, written by a
   fresh run (compute_swaps): {"placed": [...], "candidates": {src:
   [candidate, ...]}, "hand_picked": [...], "no_descriptor": [...]}.
   A candidate is {"model", "score", "parts", "dE", "mat_kind",
   "bo3_kind", "category"} -- "mat_kind" is the BO7 prop's material
   kind (a plan panel's "kind" is "prop" and is NOT a material kind).
   "parts" is the prop_match.score_pair
   component dict (cat / aspect / size / sil / colour / kind / theme
   / name), which is what the "why" is built from. The Validate tab
   keeps CACHED rows from the last explicit refresh (button "Swap
   this prop"), mirroring upgrade #6 and upgrade #1; run_validate()
   only appends the cache.

A fresh run (compute_swaps, needs the repo's tools/ on the path) does
one lookalike.plan() + one lookalike.score(pl=plan), then, per
distinct BO3 source model, scores every loadable BO7 prop with
lookalike.score1() -- the same pool and the same gates kitbash_props()
uses (loadable on this host, not MATCH_JUNK / LOOK_JUNK, size ratio
0.6..1.6, aspect >= 0.3, score >= MIN_SCORE 0.50) -- and keeps the
best three candidates per source. It does NOT re-derive the match:
score1() is the scorer kitbash already trusts. Hand picks
(lookalike.PROP_PICKS) are respected: a prop that IS the hand pick for
its source is never auto-swapped away (the hand pick exists because
the right kind of object beats the best shape score), and a hand pick
that is not currently placed is offered as a candidate at its score1
score, floored at MIN_SCORE exactly as kitbash does. The themed-map
ban (THEME_BAN) narrows the pool the same way kitbash does; the
farm-like tie-break inside kitbash is NOT re-applied to swap ranking
-- swaps are ranked by score1 total alone, and the README says so.

What it does NOT do
-------------------
* It does NOT change the project, the plan, or the generated GSC. A
  swap suggestion is advice: to make it stick, add / adjust the hand
  pick for that BO3 source in lookalike.PROP_PICKS (or the
  lookalike_match table prop_match reads) and rebuild the look-alike
  plan, then re-run Look score -- the plan is regenerated from the
  match, so hand-editing the placed model in a plan file or the GSC
  is overwritten on the next build. next_steps() says this.
* It does NOT load anything into BO7, change what Kronos can load,
  or touch BO7 / Kronos / game memory. Kronos v1.42 cannot load new
  models, materials, zones or world textures; the look-alike props
  (BO7 stock props kitbashed to resemble BO3) are the only look that
  loads in BO7 today. A swap only changes WHICH stock prop stands in
  for a BO3 prop. That is stated plainly, not as a limitation of this
  module: no tool here changes what Kronos can load.
* It does NOT run plan() / score() on every edit, and it does NOT
  re-run the in-game test. Fresh scoring is one button press.
* It does NOT publish anything. Run tools\publish_safety.py before
  anything goes to GitHub/Drive.

Row rules (this module's choice, documented here, not the repo's)
------------------------------------------------------------------
* Swap found, room gain >= 0.1 points -> one "info" row, kind
  "swap prop", layer "rooms", id = the room. (A suggestion is not a
  problem, so it is never "bad" or "warn"; the 0.1 floor keeps
  rounding-noise swaps out of the tab.)
* No candidate beats any placed prop -> NO row (the room is already
  at its best under the current match); counted in the summary.
* Room has no source props (props_src == 0) -> NO row; counted in
  the summary ("nothing to swap").
* Placed props exist but no candidate data for their sources, or the
  placed list disagrees with the cached score (stale), or the room
  has no score row at all -> one "warn" row saying exactly which
  piece is missing and what to run. Never a swap row, never a guess.
* One summary row, kind "swap prop": how many swaps, the best gain,
  how many rooms are already best, how many rooms could not be
  computed, how many have nothing to swap.

Thresholds: MIN_SCORE 0.50 (kitbash's floor, lookalike.MIN_SCORE),
MIN_ROOM_GAIN 0.1 room points (this module's choice).

Usage from Map Maker (see INTEGRATION.md for the patch):
  import swap_this_prop as SW
  result = SW.check_all(proj, project_path=..., score_path=...,
                        swap_cache_path=...)
  rows = result["rows"]            # Validate-tab rows, ready to append
  SW.next_steps(result)            # how to apply the best swap

CLI (headless, same verdicts):
  py -3.12 swap_this_prop.py check <project.json>
          [--score <look_score.json>] [--swap-cache <swap_props.json>]
          [--placed <placed.json>] [--candidates <candidates.json>]
          [--refresh] [--json]
  exit 0 = every room has a verdict (swap / already best / nothing
  to swap), 1 = at least one room could not be computed (warn rows),
  2 = no input / error. --refresh computes the score + candidates
  fresh with lookalike.plan()/score()/score1() (needs the repo's
  tools/ on the path) and writes the swap cache file.
"""

import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# Weights from lookalike.SCORE_W (tools/lookalike.py, 2026-12-01 file,
# L2700). Copied here so the pure check works without the repo on the
# path; check_all() verifies them against lookalike.SCORE_W when it
# is importable and says so in the result when they differ.
SCORE_W = {"walls": 0.28, "material": 0.13, "colour": 0.08, "props": 0.17,
           "entities": 0.10, "floor": 0.12, "roof": 0.12}
MIN_SCORE = 0.50          # kitbash floor (lookalike.MIN_SCORE)
MIN_ROOM_GAIN = 0.1       # a swap must gain at least this many room points to earn a row
MIN_ASPECT = 0.3          # kitbash gate (lookalike.score1 callers)
SIZE_RATIO = (0.6, 1.6)   # kitbash gate: max BO3 size / max BO7 size
TOP_CANDIDATES = 3        # candidates kept per source in the swap cache file


# ------------------------------------------------------------------ small helpers


def _load_json(path):
    """-> (data, error-string-or-None)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except (OSError, ValueError) as e:
        return None, "could not read %s: %s" % (path, e)


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _room_ids(proj):
    return [r["id"] for r in (proj.get("rooms") or [])
            if isinstance(r, dict) and r.get("id")]


def _fmt(x):
    return ("%.1f" % x) if x is not None else "?"


# ------------------------------------------------------------------ paths


def default_score_path(proj, project_path=None):
    """Where <map>_look_score.json should be: lookalike.score_path()
    when lookalike is importable, else next to the project."""
    try:
        import lookalike as _LK
        return _LK.score_path(proj)
    except Exception:  # noqa: BLE001
        pass
    if project_path:
        base = os.path.dirname(os.path.abspath(project_path))
        return os.path.join(base, (proj.get("map") or "") + "_look_score.json")
    return None


def default_swap_cache_path(proj, project_path=None, score_path=None):
    """data/maps/<map>_swap_props.json: next to the score file when
    there is one, else next to the project. Mirrors score_path()."""
    if score_path:
        d, f = os.path.split(score_path)
        if f.endswith("_look_score.json"):
            return os.path.join(d, f[:-len("_look_score.json")] + "_swap_props.json")
        return os.path.join(d, (proj.get("map") or "") + "_swap_props.json")
    try:
        import lookalike as _LK
        return os.path.join(os.path.dirname(_LK.score_path(proj)),
                            proj["map"] + "_swap_props.json")
    except Exception:  # noqa: BLE001
        pass
    if project_path:
        return os.path.join(os.path.dirname(os.path.abspath(project_path)),
                            (proj.get("map") or "") + "_swap_props.json")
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


# ------------------------------------------------------------------ placed props + candidates (inputs)


def normalise_placed(raw):
    """Accept the shapes a caller may hand us -> {room: [prop, ...]}.

    A prop is {"src", "model", "score"} (score = the kitbash match
    score, 0..1). Accepted shapes: a {"placed": [...]} dict, a
    {"rooms": {room: [...]}} dict, a lookalike plan {"panels": [...]}
    (only kind == "prop" panels count -- landmarks, pillars, walls
    and machine skins are tiered / hand-placed and are never swapped
    by this module), or a bare list (each entry must carry "room").
    Anything else -> ({}, "unrecognised placed-props shape").
    """
    if raw is None:
        return {}, None
    panels = None
    if isinstance(raw, dict):
        if isinstance(raw.get("placed"), list):
            panels = raw["placed"]
        elif isinstance(raw.get("rooms"), dict):
            out = {}
            for rid, ps in raw["rooms"].items():
                if isinstance(ps, list):
                    out[rid] = [_clean_prop(p, rid) for p in ps if _clean_prop(p, rid)]
            return out, None
        elif isinstance(raw.get("panels"), list):
            panels = [p for p in raw["panels"] if p.get("kind") == "prop"]
        else:
            return {}, "unrecognised placed-props shape (need 'placed', 'rooms' or 'panels')"
    elif isinstance(raw, list):
        panels = raw
    else:
        return {}, "unrecognised placed-props shape (need a dict or a list)"
    out = {}
    for p in panels:
        c = _clean_prop(p, p.get("room") if isinstance(p, dict) else None)
        if c:
            out.setdefault(c["room"], []).append(c)
    return out, None


def _clean_prop(p, room=None):
    """One placed-prop entry -> {"room","src","model","score"} or None."""
    if not isinstance(p, dict):
        return None
    rid = p.get("room") or room
    src = p.get("src") or p.get("bo3_model")
    model = p.get("model") or p.get("bo7_model")
    sc = _num(p.get("score"))
    if not rid or not src or not model or sc is None:
        return None
    out = {"room": rid, "src": src, "model": model, "score": sc}
    # Component data rides along when the caller supplied it (the
    # "why" is built from it); absent components stay absent, never invented.
    if isinstance(p.get("parts"), dict):
        out["parts"] = dict(p["parts"])
    if _num(p.get("dE")) is not None:
        out["dE"] = _num(p.get("dE"))
    for key in ("mat_kind", "bo3_kind", "category"):
        if p.get(key):
            out[key] = p[key]
    return out


def normalise_candidates(raw):
    """Accept {"candidates": {src: [cand, ...]}} (or a bare {src: [...]})
    -> ({src: [cand, ...]}, error-or-None). A candidate is {"model",
    "score"} plus, when known, "parts" (prop_match.score_pair
    components), "dE", "mat_kind", "bo3_kind", "category". Scores are
    taken as given and never invented; entries without a model or a
    numeric score are dropped, not repaired."""
    if raw is None:
        return {}, None
    table = None
    if isinstance(raw, dict):
        if isinstance(raw.get("candidates"), dict):
            table = raw["candidates"]
        elif raw and all(isinstance(v, list) for v in raw.values()):
            table = raw
        else:
            return {}, "unrecognised candidates shape (need 'candidates': {src: [...]})"
    else:
        return {}, "unrecognised candidates shape (need a dict)"
    out = {}
    for src, cands in table.items():
        keep = []
        for c in cands or []:
            if not isinstance(c, dict):
                continue
            model = c.get("model") or c.get("bo7_model")
            sc = _num(c.get("score"))
            if not model or sc is None:
                continue
            keep.append({"model": model, "score": sc,
                         "parts": dict(c["parts"]) if isinstance(c.get("parts"), dict) else None,
                         "dE": _num(c.get("dE")),
                         "mat_kind": c.get("mat_kind") or c.get("kind"),
                         "bo3_kind": c.get("bo3_kind"),
                         "category": c.get("category")})
        if keep:
            out[src] = sorted(keep, key=lambda c: -c["score"])
    return out, None


def load_swap_cache(path):
    """<map>_swap_props.json -> ({"placed", "candidates", ...}|None, error-or-None)."""
    if not path:
        return None, "no swap cache file known"
    data, err = _load_json(path)
    if err:
        return None, err
    if not isinstance(data, dict):
        return None, "%s is not a swap cache file (not an object)" % path
    placed, perr = normalise_placed(data)
    cands, cerr = normalise_candidates(data)
    if perr and cerr:
        return None, "%s holds neither placed props nor candidates (%s; %s)" % (path, perr, cerr)
    return {"placed": placed, "candidates": cands,
            "hand_picked": list(data.get("hand_picked") or []),
            "no_descriptor": list(data.get("no_descriptor") or []),
            "generated": data.get("generated"), "path": path}, None


# ------------------------------------------------------------------ the swap itself (pure)


def props_part(n_placed, src_count, mean_match):
    """lookalike.score()'s props part, 0..1."""
    if not src_count:
        return None
    return 0.5 * min(1.0, n_placed / float(src_count)) + 0.5 * mean_match


def room_gain(room_row, placed, old_score, new_score):
    """Room-score gain of swapping one placed prop's match score from
    old_score to new_score (lookalike.score() weights; see module
    docstring). Returns (gain, new_room_score) or (None, None) when
    the room row carries no usable props term."""
    parts = room_row.get("parts") or {}
    if "props" not in parts:
        return None, None
    src = _num(room_row.get("props_src"))
    n = len(placed)
    if not src or n == 0:
        return None, None
    if n != _num(room_row.get("props_placed"), n):
        return None, None  # stale: the caller reports this, we do not compute on it
    tw = sum(SCORE_W[k] for k in parts if k in SCORE_W)
    if not tw:
        return None, None
    old_mean = sum(p["score"] for p in placed) / n
    new_mean = (sum(p["score"] for p in placed) - old_score + new_score) / n
    old_props = props_part(n, src, old_mean)
    new_props = props_part(n, src, new_mean)
    if old_props is None or new_props is None:
        return None, None
    old_room = _num(room_row.get("score"))
    if old_room is None:
        return None, None
    gain = SCORE_W["props"] * (new_props - old_props) * 100.0 / tw
    return gain, old_room + gain


def best_swap_for_room(room_row, placed, candidates_by_src):
    """The single best swap for one room -> swap dict or None.

    placed: the room's placed props [{"src","model","score"}].
    candidates_by_src: {src: [{"model","score","parts","dE",...}]}.
    Only candidates that beat the placed prop's score (and clear
    MIN_SCORE) count; the winner is the largest room-score gain
    (equivalently the largest candidate-minus-current score gap, the
    room's n and weights being constant), ties broken by the higher
    candidate score, then by model name so the answer is stable.
    Returns None when no placed prop has a beating candidate -- the
    caller distinguishes "no better swap" from "no data" itself.
    The returned dict carries everything a row needs, including the
    "why" built from the candidate parts when they were supplied.
    """
    if not placed:
        return None
    best = None
    for p in placed:
        cands = candidates_by_src.get(p["src"]) or []
        for c in cands:
            if c["model"] == p["model"]:
                continue
            if c["score"] < MIN_SCORE or c["score"] <= p["score"]:
                continue
            gain, new_room = room_gain(room_row, placed, p["score"], c["score"])
            if gain is None or gain < MIN_ROOM_GAIN:
                continue
            key = (gain, c["score"])
            if best is None or key > best["_key"]:
                best = {"room": room_row.get("room"),
                        "old_score": _num(room_row.get("score")),
                        "new_score": new_room, "gain": gain,
                        "swap_out": dict(p), "swap_in": dict(c),
                        "why": why_text(p, c), "_key": key}
    if best is not None:
        del best["_key"]
    return best


def _delta(parts_old, parts_new, key):
    """(old, new) for one score_pair component, or None when either side is missing."""
    if not parts_old or not parts_new:
        return None
    o, n = _num(parts_old.get(key)), _num(parts_new.get(key))
    if o is None or n is None:
        return None
    return o, n


def why_text(old_prop, new_cand):
    """Why the swap helps, from the candidate component data when it
    was supplied -- shape (aspect / silhouette / size), colour
    (colour part + dE), material (kind part + kind names). Components
    that were not supplied are left out, never invented; the match
    scores themselves are always stated, so the row stands even with
    no component data at all."""
    old_parts = old_prop.get("parts") if isinstance(old_prop, dict) else None
    new_parts = new_cand.get("parts") if isinstance(new_cand, dict) else None
    bits = []
    shape = []
    for key, label in (("aspect", "aspect"), ("sil", "silhouette"), ("size", "size")):
        d = _delta(old_parts, new_parts, key)
        if d and abs(d[1] - d[0]) >= 0.005:
            shape.append("%s %.2f->%.2f" % (label, d[0], d[1]))
    if shape:
        bits.append("shape %s" % ", ".join(shape))
    colour = []
    d = _delta(old_parts, new_parts, "colour")
    if d and abs(d[1] - d[0]) >= 0.005:
        colour.append("match %.2f->%.2f" % (d[0], d[1]))
    dE_old = _num(old_prop.get("dE")) if isinstance(old_prop, dict) else None
    dE_new = _num(new_cand.get("dE")) if isinstance(new_cand, dict) else None
    if dE_old is not None and dE_new is not None and abs(dE_new - dE_old) >= 0.05:
        colour.append("colour distance %.1f->%.1f" % (dE_old, dE_new))
    if colour:
        bits.append("colour %s" % ", ".join(colour))
    material = []
    d = _delta(old_parts, new_parts, "kind")
    if d and abs(d[1] - d[0]) >= 0.005:
        material.append("kind match %.2f->%.2f" % (d[0], d[1]))
    bo3_kind = new_cand.get("bo3_kind") or old_prop.get("bo3_kind")
    old_kind = old_prop.get("mat_kind") or old_prop.get("kind")
    new_kind = new_cand.get("mat_kind") or new_cand.get("kind")
    if old_kind and new_kind and old_kind != new_kind:
        material.append("%s -> %s (BO3 is %s)" % (old_kind, new_kind, bo3_kind or "?"))
    elif bo3_kind and new_kind and new_kind != bo3_kind:
        material.append("BO7 %s vs BO3 %s" % (new_kind, bo3_kind))
    if material:
        bits.append("material %s" % ", ".join(material))
    base = "match %.2f -> %.2f" % (old_prop["score"], new_cand["score"])
    return base + (" (%s)" % "; ".join(bits) if bits else " (no component data supplied)")


# ------------------------------------------------------------------ fresh run (needs the repo's tools/)


def _hand_pick_for(LK, pal, src):
    """The PROP_PICKS hand pick for one BO3 source, or None. Same
    lookup kitbash_props() does (first regex that matches, first
    loadable name wins)."""
    try:
        picks = [(re_compile(rx), names) for rx, names in LK.PROP_PICKS.get(pal, [])]
    except Exception:  # noqa: BLE001
        return None
    import re as _re
    for rx, names in picks:
        if _re.search(rx, src):
            return names
    return None


def re_compile(rx):  # small indirection so _hand_pick_for reads plainly
    import re
    return re.compile(rx)


def compute_swaps(proj, project_path=None, log=None, write=True):
    """Fresh: one lookalike.plan() + score(), then score1() over the
    loadable BO7 pool per distinct BO3 source (see module docstring).

    Returns the check_all() result dict (rows + per-room swaps). When
    write is true it also writes the swap cache file
    (<map>_swap_props.json next to the score file) and the score file
    itself is left to the Checks-tab button -- this function calls
    score(write=False) and never writes the score file.
    Raises ImportError when lookalike / prop_match are not importable
    (no repo tools/ on the path); check_all() turns that into warn
    rows instead of crashing.
    """
    import lookalike as LK
    import prop_match as PM  # noqa: F401  (score_pair parts for the "why")

    log = log or (lambda *a: None)
    host = proj["bo7map"]
    pl = LK.plan(proj, host, log=log)
    sc = LK.score(proj, log=lambda *a: None, pl=pl, write=False)
    placed, _err = normalise_placed({"panels": pl.get("panels") or []})
    pal = LK.palette_of(proj)
    theme = LK.PALETTES[pal]["theme"]
    # The BO7 pool, built the way kitbash_props() builds it.
    full7 = {p["name"]: p for p in PM.load_bo7(host)}
    ok = LK.loadable_set(host)
    bo7 = [p for p in full7.values()
           if p["name"] in ok and not PM.MATCH_JUNK.search(p["name"])
           and not LK.LOOK_JUNK.search(p["name"])]
    sprops = bool(pl.get("placements"))  # GrayWolf placements were the prop source
    if sprops:
        bo7 = [p for p in bo7 if not LK.GW_MATCH_JUNK.search(p["name"])]
    ban = LK.THEME_BAN.get(theme) if LK.THEMED else None
    if ban:  # merge 12-01: same as kitbash_props now - the theme ban ALWAYS holds (stop_silent_wrong_props)
        bo7 = [p for p in bo7 if not ban.search(p["name"])]
    # BO3 descriptors, the way kitbash_props() reads them.
    import json as _json
    cat3 = {}
    cp = os.path.join(LK.PROP_DIR, "bo3_catalog_%s.json" % LK.map_key(proj))
    if os.path.isfile(cp):
        cat3 = _json.load(open(cp, encoding="utf-8")).get("models", {})
    by_src = {}
    for ps in placed.values():
        for p in ps:
            by_src.setdefault(p["src"], p)
    candidates, hand_picked, no_descriptor = {}, [], []
    for src in sorted(by_src):
        d = cat3.get(src)
        if not d:
            no_descriptor.append(src)
            continue
        cur = by_src[src]
        hand = _hand_pick_for(LK, pal, src)
        if hand and ban:  # merge 12-01: kitbash_props never places a theme-banned hand pick
            hand = [n for n in hand if not ban.search(n)] or None
        if hand and cur["model"] in hand:
            hand_picked.append(src)  # the hand pick stands; never auto-swapped away
            continue
        sc1 = LK.score1
        toks = PM.tokens(src)
        d3 = dict(d, size=list(d["size"]))
        d3.setdefault("category", PM.category(src))
        scored = []
        for p in bo7:
            if not SIZE_RATIO[0] <= max(d3["size"]) / max(max(p["size"]), 0.5) <= SIZE_RATIO[1]:
                continue
            r = sc1(d3, toks, p, theme)
            if r and r["score"] >= MIN_SCORE and r["aspect"] >= MIN_ASPECT:
                scored.append((r, p))
        scored.sort(key=lambda t: -t[0]["score"])
        keep = []
        for r, p in scored[:TOP_CANDIDATES]:
            parts = None
            dE = None
            try:
                sp = PM.score_pair(d3, toks, p, theme)
                if sp:
                    parts, dE = sp.get("parts"), sp.get("dE")
            except Exception:  # noqa: BLE001 - parts are annotation only; the score1 score stands
                pass
            keep.append({"model": p["name"], "score": r["score"], "parts": parts,
                         "dE": dE, "mat_kind": p.get("kind"), "bo3_kind": d3.get("kind"),
                         "category": p.get("category")})
        if hand:  # a hand pick that is not currently placed is a candidate too, floored like kitbash
            hand7 = {n: p for n, p in full7.items() if n in ok and not LK.LOOK_JUNK.search(n)}
            if hand[0] in hand7:
                p = hand7[hand[0]]
                r = sc1(d3, toks, p, theme) or {"bo7_model": p["name"], "score": 0.0, "aspect": 0.0}
                entry = {"model": p["name"], "score": max(r["score"], MIN_SCORE),
                         "parts": None, "dE": None, "mat_kind": p.get("kind"),
                         "bo3_kind": d3.get("kind"), "category": p.get("category")}
                if all(e["model"] != entry["model"] for e in keep):
                    keep = sorted(keep + [entry], key=lambda e: -e["score"])[:TOP_CANDIDATES]
        if keep:
            candidates[src] = keep
    cache = {"map": proj.get("map"), "host": host,
             "generated": time.strftime("%Y-%m-%d %H:%M"),
             "placed": [p for ps in placed.values() for p in ps],
             "candidates": candidates, "hand_picked": hand_picked,
             "no_descriptor": no_descriptor}
    cache_path = None
    if write:
        score, _serr = load_look_score(None, proj, project_path)
        cache_path = default_swap_cache_path(proj, project_path,
                                             score.get("path") if score else None)
        if cache_path:
            try:
                with open(cache_path, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(cache, f, indent=1)
            except OSError as e:
                log("swap cache write failed: %s" % e)
                cache_path = None
    return check_all(proj, project_path=project_path, score=sc,
                     placed=placed, candidates=candidates,
                     swap_cache_path=cache_path,
                     _fresh_notes={"hand_picked": hand_picked,
                                   "no_descriptor": no_descriptor})


# ------------------------------------------------------------------ combined check


def check_all(proj, project_path=None, score_path=None, swap_cache_path=None,
              placed=None, candidates=None, score=None, refresh=False,
              _fresh_notes=None):
    """Score + placed props + candidates -> {"status", "rows", "rooms",
    "summary", "next_steps"}.

    status: "pass" | "warn" | "no_data". There is no "fail" here: a
    swap suggestion is advice, never a defect, and a room that cannot
    be computed gets a warn row, not a bad one. With refresh=True the
    fresh run (compute_swaps) is attempted first and its ImportError
    becomes warn rows, never a crash.
    """
    if refresh:
        try:
            return compute_swaps(proj, project_path=project_path, write=True)
        except ImportError as e:
            score = None
            _refresh_err = "fresh swap scoring needs the repo tools/ (lookalike.py): %s" % e
        except Exception as e:  # noqa: BLE001 - a fresh-run failure is warn rows, never a crash
            score = None
            _refresh_err = "fresh swap scoring failed: %s" % e
    else:
        _refresh_err = None
    if score is None:
        score, serr = load_look_score(score_path, proj, project_path)
    else:
        serr = None
    if placed is None or candidates is None:
        _cache_err = None
        cache_path = swap_cache_path or default_swap_cache_path(
            proj, project_path, score.get("path") if score else score_path)
        cache, cerr = load_swap_cache(cache_path)
        if cache is not None:
            if placed is None:
                placed = cache["placed"]
            if candidates is None:
                candidates = cache["candidates"]
            if _fresh_notes is None:
                _fresh_notes = {"hand_picked": cache.get("hand_picked") or [],
                                "no_descriptor": cache.get("no_descriptor") or []}
        else:
            if placed is None:
                placed = {}
            if candidates is None:
                candidates = {}
            _cache_err = cerr
    else:
        _cache_err = None
        cache_path = swap_cache_path
    rows = []
    rooms = {}
    counts = {"swaps": 0, "already_best": 0, "no_props": 0, "no_data": 0}
    best_gain = 0.0
    best_room = None
    if score is None:
        rows.append({"level": "warn", "kind": "swap prop",
                     "text": "No look-alike score yet -- run Look score (Checks tab) first%s"
                             % (" (%s)" % serr if serr else ""),
                     "layer": None, "id": None})
        if _refresh_err:
            rows.append({"level": "warn", "kind": "swap prop", "text": _refresh_err,
                         "layer": None, "id": None})
        elif _cache_err:
            rows.append({"level": "warn", "kind": "swap prop",
                         "text": "No swap data yet -- run Swap this prop (fresh) to score candidates%s"
                                 % (" (%s)" % _cache_err if _cache_err else ""),
                         "layer": None, "id": None})
        result = {"status": "no_data", "rows": rows, "rooms": rooms,
                  "summary": "Swap this prop: no look-alike score yet (run Look score)",
                  "counts": counts}
        result["next_steps"] = next_steps(result)
        return result
    # The weights this module uses are lookalike's; say so when they are not.
    try:
        import lookalike as _LK
        if dict(_LK.SCORE_W) != SCORE_W:
            rows.append({"level": "warn", "kind": "swap prop",
                         "text": "lookalike.SCORE_W has changed since this module was built "
                                 "(%s) -- the swap gains below use the built-in weights %s; "
                                 "re-check the arithmetic before trusting them"
                                 % (_LK.SCORE_W, SCORE_W),
                         "layer": None, "id": None})
    except Exception:  # noqa: BLE001 - without the repo the built-in weights stand
        pass
    score_rooms = {r.get("room"): r for r in (score.get("rooms") or []) if r.get("room")}
    for rid in _room_ids(proj):
        rrow = score_rooms.get(rid)
        if rrow is None:
            counts["no_data"] += 1
            rooms[rid] = {"status": "no_score"}
            rows.append({"level": "warn", "kind": "swap prop",
                         "text": "room %s: no look-alike score row -- run Look score first; "
                                 "no swap can be computed without it" % rid,
                         "layer": "rooms", "id": rid})
            continue
        src = _num(rrow.get("props_src"), 0)
        if not src:
            counts["no_props"] += 1
            rooms[rid] = {"status": "no_props", "score": _num(rrow.get("score"))}
            continue  # nothing to swap; counted in the summary, no row
        room_placed = (placed or {}).get(rid, [])
        if not room_placed:
            counts["no_data"] += 1
            rooms[rid] = {"status": "no_placed", "score": _num(rrow.get("score"))}
            rows.append({"level": "warn", "kind": "swap prop",
                         "text": "room %s: the score says %d source prop(s) but no placed "
                                 "props are recorded -- run Swap this prop (fresh) to read "
                                 "the plan; no swap can be computed without them"
                                 % (rid, int(src)), "layer": "rooms", "id": rid})
            continue
        if len(room_placed) != _num(rrow.get("props_placed"), len(room_placed)):
            counts["no_data"] += 1
            rooms[rid] = {"status": "stale_placed", "score": _num(rrow.get("score"))}
            rows.append({"level": "warn", "kind": "swap prop",
                         "text": "room %s: placed-prop list has %d prop(s) but the cached "
                                 "score says %d placed -- the swap data is stale (the plan "
                                 "changed since the last fresh run); re-run Swap this prop, "
                                 "no swap suggested from stale data"
                                 % (rid, len(room_placed), int(_num(rrow.get("props_placed")) or 0)),
                         "layer": "rooms", "id": rid})
            continue
        missing = sorted({p["src"] for p in room_placed
                          if p["src"] not in (candidates or {})})
        if missing:
            counts["no_data"] += 1
            rooms[rid] = {"status": "no_candidates", "score": _num(rrow.get("score")),
                          "missing_sources": missing}
            rows.append({"level": "warn", "kind": "swap prop",
                         "text": "room %s: no candidate prop scored for BO3 source(s) %s -- "
                                 "run Swap this prop (fresh) to score them; no swap can be "
                                 "computed without candidate scores (none are guessed)"
                                 % (rid, ", ".join(missing)),
                         "layer": "rooms", "id": rid})
            continue
        swap = best_swap_for_room(rrow, room_placed, candidates)
        if swap is None:
            counts["already_best"] += 1
            rooms[rid] = {"status": "already_best", "score": _num(rrow.get("score")),
                          "placed": room_placed}
            continue
        counts["swaps"] += 1
        rooms[rid] = {"status": "swap", "score": _num(rrow.get("score")),
                      "new_score": swap["new_score"], "gain": swap["gain"],
                      "swap_out": swap["swap_out"], "swap_in": swap["swap_in"],
                      "why": swap["why"]}
        if swap["gain"] > best_gain:
            best_gain, best_room = swap["gain"], rid
        rows.append({"level": "info", "kind": "swap prop",
                     "text": "room %s: swap out %s (BO3 %s, match %.2f) for %s "
                             "(match %.2f) -- look score %.1f -> %.1f (+%.1f); why: %s"
                             % (rid, swap["swap_out"]["model"], swap["swap_out"]["src"],
                                swap["swap_out"]["score"], swap["swap_in"]["model"],
                                swap["swap_in"]["score"], swap["old_score"],
                                swap["new_score"], swap["gain"], swap["why"]),
                     "layer": "rooms", "id": rid})
    # Rooms in the score file but not in the project any more: stale, say so once.
    for rid in sorted(set(score_rooms) - set(_room_ids(proj))):
        rows.append({"level": "warn", "kind": "swap prop",
                     "text": "score file has room %s, which is not in this project -- "
                             "stale score, re-run Look score" % rid,
                     "layer": None, "id": None})
    if _refresh_err:
        rows.append({"level": "warn", "kind": "swap prop", "text": _refresh_err,
                     "layer": None, "id": None})
    notes = _fresh_notes or {}
    for src in notes.get("hand_picked") or []:
        rows.append({"level": "info", "kind": "swap prop",
                     "text": "BO3 %s keeps its hand pick (PROP_PICKS) -- no auto swap suggested for it"
                             % src, "layer": None, "id": None})
    for src in notes.get("no_descriptor") or []:
        rows.append({"level": "warn", "kind": "swap prop",
                     "text": "BO3 %s has no descriptor in the BO3 catalogue -- no candidate "
                             "could be scored for it; no swap suggested" % src,
                     "layer": None, "id": None})
    summary = ("Swap this prop: %d swap(s) found%s, %d room(s) already at their best, "
               "%d room(s) with nothing to swap, %d room(s) with no swap data"
               % (counts["swaps"],
                  (" (best +%.1f in %s)" % (best_gain, best_room)) if best_room else "",
                  counts["already_best"], counts["no_props"], counts["no_data"]))
    rows.append({"level": "warn" if counts["no_data"] else "info",
                 "kind": "swap prop", "text": summary, "layer": None, "id": None})
    status = "warn" if counts["no_data"] or any(p["level"] == "warn" for p in rows) else "pass"
    result = {"status": status, "rows": rows, "rooms": rooms,
              "summary": summary, "counts": counts,
              "best_gain": best_gain, "best_room": best_room}
    result["next_steps"] = next_steps(result)
    return result


def validate_rows(proj, project_path=None, score_path=None, swap_cache_path=None,
                  placed=None, candidates=None):
    """Validate-tab rows only (what map_maker_core calls). Never raises."""
    try:
        return check_all(proj, project_path=project_path, score_path=score_path,
                         swap_cache_path=swap_cache_path, placed=placed,
                         candidates=candidates)["rows"]
    except Exception as e:  # noqa: BLE001 - a check failure is a row, never a crash
        return [{"level": "warn", "kind": "swap prop",
                 "text": "Swap-this-prop check failed: %s" % e,
                 "layer": None, "id": None}]


def next_steps(result):
    """How to use the result: applying a swap, and what to re-run."""
    steps = []
    rooms = result.get("rooms") or {}
    swaps = sorted(((v.get("gain") or 0, k) for k, v in rooms.items()
                    if v.get("status") == "swap"), reverse=True)
    if swaps:
        gain, rid = swaps[0]
        v = rooms[rid]
        steps.append("Best swap first: room %s, swap out %s for %s (+%.1f: %.1f -> %.1f). "
                     "To make it stick, add / adjust the hand pick for BO3 %s in "
                     "lookalike.PROP_PICKS (or the lookalike_match table), rebuild the "
                     "look-alike plan, and re-run Look score -- hand-editing the placed "
                     "model in a plan file or the GSC is overwritten on the next build."
                     % (rid, v["swap_out"]["model"], v["swap_in"]["model"], gain,
                        v["score"], v["new_score"], v["swap_out"]["src"]))
        steps.append("A single swap moves a room by well under a point when the room "
                     "already places several props (the props part is 0.17 of the score "
                     "and the gain is shared across the room's placed props); expect "
                     "the in-game difference to be visible only up close, and confirm "
                     "it by eye in BO7 after the rebuild -- the score is a guide, not "
                     "a look.")
    if (result.get("counts") or {}).get("no_data"):
        steps.append("Rooms with no swap data need a fresh run: click Swap this prop "
                     "(fresh) on the Validate tab -- it runs lookalike.plan() once and "
                     "scores candidates with score1(). No candidate score is ever guessed.")
    if (result.get("counts") or {}).get("already_best"):
        steps.append("Rooms already at their best need no swap; their next look gain "
                     "has to come from walls, material, floor or roof, not props.")
    return steps


# ------------------------------------------------------------------ CLI


def _print_result(result, as_json=False):
    if as_json:
        print(json.dumps(result, indent=1, default=str))
        return
    for r in result["rows"]:
        print("%-4s %-14s %s" % (r["level"].upper(), r["kind"], r["text"]))
    print(result["summary"])
    for s in result.get("next_steps") or []:
        print("NEXT: %s" % s)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="Validate rows for one project")
    c.add_argument("project", help="project json")
    c.add_argument("--score", default=None, help="look-alike score json (default: the cached file)")
    c.add_argument("--swap-cache", default=None, help="swap cache json <map>_swap_props.json (default: next to the score file)")
    c.add_argument("--placed", default=None, help="placed-props json ({'placed': [...]} or plan {'panels': [...]})")
    c.add_argument("--candidates", default=None, help="candidates json ({'candidates': {src: [...]}})")
    c.add_argument("--refresh", action="store_true",
                   help="compute the score + candidates fresh with lookalike.plan()/score()/score1() and write the swap cache")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    proj, err = _load_json(a.project)
    if err or not isinstance(proj, dict):
        print("cannot read project: %s" % (err or "not a project"), file=sys.stderr)
        return 2
    placed = candidates = None
    if a.placed:
        raw, err = _load_json(a.placed)
        if err:
            print("cannot read placed props: %s" % err, file=sys.stderr)
            return 2
        placed, perr = normalise_placed(raw)
        if perr:
            print("placed props: %s" % perr, file=sys.stderr)
            return 2
    if a.candidates:
        raw, err = _load_json(a.candidates)
        if err:
            print("cannot read candidates: %s" % err, file=sys.stderr)
            return 2
        candidates, cerr = normalise_candidates(raw)
        if cerr:
            print("candidates: %s" % cerr, file=sys.stderr)
            return 2
    try:
        result = check_all(proj, project_path=a.project, score_path=a.score,
                           swap_cache_path=a.swap_cache, placed=placed,
                           candidates=candidates, refresh=a.refresh)
    except Exception as e:  # noqa: BLE001
        print("check failed: %s" % e, file=sys.stderr)
        return 2
    _print_result(result, as_json=a.json)
    if result["status"] == "no_data":
        return 2
    return 1 if any(p["level"] == "warn" for p in result["rows"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
