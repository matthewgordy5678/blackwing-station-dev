"""validate_harden.py - Map Maker validation that never dies on one bad object.

Standalone, stdlib-only. Drop it in tools/ next to map_maker.pyw / map_maker_core.py.

Problem (verified against blackwing-station-dev main, 2026-12-01):
  * map_maker_core.run_checks() raises out of the whole function on one bad
    field: proj["budget"] missing (KeyError), a door price that is not a
    number (ValueError from int()), a spawn with no "pos" (KeyError), a room
    with no "bounds" (KeyError, via reachability / the navmesh survey).
  * map_maker.pyw _recheck() then synthesises a fake res with free=0 and
    empty room_tiles. The canvas then colours every room red
    (n tiles > 0 free) whenever the room-budget lookup also fails, and the
    room panel shows "n of 0" - a false cascade from one bad field.
  * map_maker_core.validate() raises out of the whole function on one
    malformed room/door/spawn (r["id"], d["id"], o["id"], p["pos"]), and
    run_validate() then shows a single "validation failed" row and no other
    validation rows.

What this module does:
  * budget_section / doors_section / spawns_section / navmesh_section /
    rooms_section: each check section guards its own malformed input and
    returns a named bad/warn row for that object instead of raising.
  * run_checks_safe(): runs the real run_checks() when it works; on failure
    falls back to the guarded sections, so one bad field costs one row.
  * validate_safe(): runs the real validate(); on failure it finds the bad
    object(s) with a scaffold oracle (each suspect object alone in an
    otherwise good project - if validate() raises, that object is the bad
    one), re-runs validation on the cleaned project, and appends one named
    bad row per bad object. The rest of validation still runs.
  * safe_res(): the _recheck path never synthesises free=0 again. On
    failure it keeps the last good res (marked stale), or - when there is
    no good res yet - returns a clearly-marked "checks unavailable" res
    with free=None, which the patched canvas / room panel treat as
    "unknown", not "over budget".

Scope: this is offline Map Maker tooling only. It does NOT make BO7 load
new BO3 models; that still waits for a supported loader (Kronos / Hina /
official tools). Nothing here touches the game, Kronos, or anti-tamper.
"""

import copy

__version__ = "1.0.0"

LEVEL_ORDER = {"bad": 0, "warn": 1, "info": 2, "ok": 3}

ALL_ID_LAYERS = ("rooms", "walls", "doors", "buys", "perks",
                 "zombie_spawns", "player_spawns", "props", "pads")


# ---------------------------------------------------------------------------------- small helpers

def sort_lines(lines):
    """bad, warn, info, ok (stable inside each level) - same order as core.sort_lines."""
    return sorted(lines, key=lambda kv: LEVEL_ORDER.get(kv[0], 4))


def _label(obj, i):
    """A human name for object number i of a layer: its id, or #i when it has none."""
    if isinstance(obj, dict):
        oid = obj.get("id")
        if oid is not None:
            return str(oid)
    return "#%d" % i


def _num(value):
    """float(value) or None when value is missing / not a number (bool counts as not a number)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pos_xy(pos):
    """(x, y) floats from a [x, y, ...] pos, or None when pos is missing / malformed."""
    if not isinstance(pos, (list, tuple)) or len(pos) < 2:
        return None
    x, y = _num(pos[0]), _num(pos[1])
    if x is None or y is None:
        return None
    return (x, y)


def _layer(proj, name):
    """proj[name] as a list (or [] when it is missing / not a list)."""
    if not isinstance(proj, dict):
        return []
    objs = proj.get(name)
    return objs if isinstance(objs, list) else []


# ---------------------------------------------------------------------------------- guarded sections
# Each returns [(level, text), ...] and never raises on malformed input.

def budget_section(proj):
    """The entity-budget head of run_checks section 1 -> (lines, free).

    free is an int when the budget reads, else None (never a synthesised 0:
    0 would make every room look over budget downstream).
    """
    if not isinstance(proj, dict):
        return ([("bad", "budget unreadable: project is not an object")], None)
    bud = proj.get("budget")
    if not isinstance(bud, dict):
        return ([("bad", "budget unreadable: project has no budget "
                         "(imported project without one?) - entity budget not checked")], None)
    cap, base, vis = _num(bud.get("cap")), _num(bud.get("base")), _num(bud.get("visible"))
    if cap is None or base is None or vis is None:
        bad_field = ("cap" if cap is None else "base" if base is None else "visible")
        return ([("bad", "budget unreadable: budget.%s is %r, not a number - "
                         "entity budget not checked" % (bad_field, bud.get(bad_field)))], None)
    free = int(cap - base - vis)
    return ([("ok", "Entities: %d free per room (cap %d - map %d - visible %d)"
              % (free, int(cap), int(base), int(vis)))], free)


def rooms_section(proj):
    """Rooms that cannot even be named or measured: missing id / missing bounds / duplicate ids."""
    lines = []
    seen = {}
    for i, r in enumerate(_layer(proj, "rooms")):
        if not isinstance(r, dict):
            lines.append(("bad", "room #%d is not an object: skipped" % i))
            continue
        rid = r.get("id")
        if rid is None:
            lines.append(("bad", "room #%d has no id: skipped (every other room is still checked)" % i))
            continue
        seen[rid] = seen.get(rid, 0) + 1
        b = r.get("bounds")
        if not isinstance(b, dict) or any(_num(b.get(k)) is None for k in ("x0", "y0", "x1", "y1")):
            lines.append(("bad", "room %s has no usable bounds: skipped "
                                 "(navmesh / reachability cannot measure it)" % rid))
    for rid, n in sorted(seen.items(), key=lambda kv: str(kv[0])):
        if n > 1:
            lines.append(("bad", "room id %s used %d times" % (rid, n)))
    return lines


def doors_section(proj, slabs=None):
    """run_checks section 2, per door: slab / zone / price. A bad price is one
    row naming the door, never a ValueError out of the whole check.

    slabs: {door id: slab tile count} when the caller has it, else None (the
    slab check is skipped, not guessed).
    """
    lines = []
    unpriced, no_slab, nozone = [], [], []
    for i, d in enumerate(_layer(proj, "doors")):
        if not isinstance(d, dict):
            lines.append(("bad", "door #%d is not an object: skipped" % i))
            continue
        did = d.get("id")
        if did is None:
            lines.append(("bad", "door #%d has no id: skipped" % i))
            continue
        if slabs is not None and not slabs.get(did):
            no_slab.append(str(did))
        if not d.get("zone_a") or not d.get("zone_b"):
            nozone.append(str(did))
        price = _num(d.get("price", 0))
        if price is None:
            lines.append(("bad", "door %s: price %r is not a number - treated as unpriced, "
                                 "the other doors are still checked" % (did, d.get("price"))))
            unpriced.append(str(did))
        elif price <= 0:
            unpriced.append(str(did))
    if no_slab:
        lines.append(("warn", "Doors with no collision slab (open before you buy them): %s"
                      % ", ".join(no_slab)))
    if nozone:
        lines.append(("warn", "Doors without two rooms to open: %s" % ", ".join(nozone)))
    if unpriced:
        lines.append(("warn", "Doors with no price: %s" % ", ".join(unpriced)))
    return lines


def spawns_section(proj, in_rects_fn=None, rects=None, room_at_fn=None):
    """run_checks section 4, per spawn: a spawn with no / malformed pos is one
    row naming the spawn, never a KeyError out of the whole check.

    in_rects_fn/rects and room_at_fn are the real checkers when the caller
    has them (map_maker_core._in_rects / room_at); without them only the
    pos itself is validated, the wall/room checks are skipped, not guessed.
    """
    lines = []
    bad_z, bad_p, out_z = [], [], []
    for kind, layer, bad in (("zombie", "zombie_spawns", bad_z),
                             ("player", "player_spawns", bad_p)):
        for i, s in enumerate(_layer(proj, layer)):
            if not isinstance(s, dict):
                lines.append(("bad", "%s spawn #%d is not an object: skipped" % (kind, i)))
                continue
            sid = _label(s, i)
            xy = _pos_xy(s.get("pos"))
            if xy is None:
                lines.append(("bad", "%s spawn %s has no usable pos (%r): skipped - "
                                     "the other spawns are still checked"
                             % (kind, sid, s.get("pos"))))
                continue
            if in_rects_fn is not None and rects is not None:
                try:
                    if in_rects_fn(rects, s["pos"]):
                        bad.append(str(sid))
                except Exception as e:  # noqa: BLE001 - a bad tile rect must not kill spawns
                    lines.append(("warn", "%s spawn %s: wall check skipped (%s)" % (kind, sid, e)))
            if kind == "zombie" and room_at_fn is not None:
                try:
                    if not room_at_fn(_layer(proj, "rooms"), xy[0], xy[1]):
                        out_z.append(str(sid))
                except Exception:  # noqa: BLE001 - a room with no bounds is rooms_section's row
                    pass
    n_z = len(_layer(proj, "zombie_spawns"))
    n_p = len(_layer(proj, "player_spawns"))
    lines.append(("bad" if bad_z or bad_p else "ok",
                  "Spawns: %d zombie, %d player; inside a wall: %s"
                  % (n_z, n_p, ", ".join(bad_z + bad_p) or "none")))
    if out_z:
        lines.append(("warn", "Zombie spawns outside every room: %s" % ", ".join(out_z)))
    return lines


def navmesh_section(proj, host_background_fn=None, already_reported=None):
    """run_checks section 5, per room: a room with no bounds is one row naming
    the room, never a KeyError out of the whole check.

    host_background_fn is map_maker_core.host_background when the caller has
    it; without it (or without a probe) the section reports "skipped".
    already_reported: room ids another section already named for bad bounds
    (rooms_section) - they are not reported twice.
    """
    if host_background_fn is None:
        return [("warn", "No probe reader available: navmesh checks skipped")]
    try:
        bg = host_background_fn(proj.get("bo7map"))
    except Exception as e:  # noqa: BLE001
        return [("warn", "Navmesh checks skipped: probe read failed (%s)" % e)]
    if bg is None:
        return [("warn", "No probe json for %s: navmesh checks skipped" % proj.get("bo7map"))]
    lines = []
    per = {}
    for i, r in enumerate(_layer(proj, "rooms")):
        if not isinstance(r, dict):
            continue
        rid = _label(r, i)
        b = r.get("bounds")
        if not isinstance(b, dict) or any(_num(b.get(k)) is None for k in ("x0", "y0", "x1", "y1")):
            if already_reported and rid in already_reported:
                continue
            lines.append(("bad", "room %s has no usable bounds: navmesh not surveyed for it" % rid))
            continue
        # The survey itself stays the caller's: without to_bo7 / nav_state we
        # can only say the room is measurable, not its navmesh share.
        per[rid] = True
    if per:
        lines.append(("info", "Navmesh survey: %d room(s) measurable (host probe %s); "
                              "per-room on/off shares come from the full check"
                      % (len(per), proj.get("bo7map"))))
    return lines


# ---------------------------------------------------------------------------------- run_checks_safe

def _lazy_core():
    """map_maker_core when importable (it is, from tools/), else None. Never raises."""
    try:
        import map_maker_core as _core
        return _core
    except Exception:  # noqa: BLE001
        return None


def _fallback_res(proj, plan, err):
    """The guarded-section res: same shape as run_checks(), free=None when the
    budget did not read, every bad object its own named row."""
    lines = [("warn", "Some checks ran in safe mode: the full check failed (%s) - "
                      "each bad object is listed below, the rest still ran" % err)]
    core = _lazy_core()
    _bl, free = budget_section(proj)
    lines += _bl
    lines += rooms_section(proj)
    bad_bounds_ids = {str(r.get("id")) for r in _layer(proj, "rooms")
                      if isinstance(r, dict) and r.get("id") is not None
                      and (not isinstance(r.get("bounds"), dict)
                           or any(_num(r["bounds"].get(k)) is None
                                  for k in ("x0", "y0", "x1", "y1")))}
    # Door slabs come from the plan's tiles when a plan is available.
    slabs = None
    if isinstance(plan, dict):
        slabs = {}
        for r in plan.get("rooms", []) or []:
            if not isinstance(r, dict):
                continue
            for t in r.get("tiles", []) or []:
                if isinstance(t, dict) and str(t.get("flag", "")).startswith("d:"):
                    slabs[t["flag"][2:]] = slabs.get(t["flag"][2:], 0) + 1
    lines += doors_section(proj, slabs)
    rects = None
    if core is not None and isinstance(plan, dict):
        try:
            rects = core._tile_rects(plan, {})  # empty tiles -> [] (no crash on a bad plan)
        except Exception:  # noqa: BLE001
            rects = None
    lines += spawns_section(proj,
                            in_rects_fn=(core._in_rects if core is not None else None),
                            rects=rects,
                            room_at_fn=(core.room_at if core is not None else None))
    if core is not None and isinstance(plan, dict):
        try:
            reach = core.reachability(proj, rects or [])
            if reach.get("unreached"):
                lines.append(("bad", "Rooms you can't reach (doors open): %s"
                              % ", ".join(reach["unreached"])))
            else:
                lines.append(("ok", "Every room reachable with the doors open "
                                    "(%d of %d floor cells free, %d cut off)"
                              % (reach.get("reached", 0), reach.get("free", 0),
                                 reach.get("cut_off", 0))))
        except Exception as e:  # noqa: BLE001 - one bad room must not kill reachability's row
            lines.append(("warn", "Reachability skipped: %s" % e))
    lines += navmesh_section(proj,
                             host_background_fn=(core.host_background if core is not None else None),
                             already_reported=bad_bounds_ids)
    room_tiles = {}
    total_tiles = 0
    if isinstance(plan, dict):
        for r in plan.get("rooms", []) or []:
            if isinstance(r, dict) and r.get("room") is not None:
                n = len(r.get("tiles", []) or [])
                room_tiles[r["room"]] = n
                total_tiles += n
    return {"lines": sort_lines(lines), "room_tiles": room_tiles, "free": free,
            "room_cap": free, "reach": {}, "nav": {}, "total_tiles": total_tiles,
            "fit": None, "safe_mode": True}


def run_checks_safe(proj, plan=None, catfull=None, run_checks_fn=None):
    """run_checks() that never dies on one bad object.

    Tries the real run_checks() first (unchanged result when it works). On
    any exception, falls back to the guarded sections above: one named row
    per bad object, everything else still checked. Never raises for a
    malformed project (a non-dict project returns the checks-unavailable res).
    """
    if not isinstance(proj, dict):
        return {"lines": [("bad", "checks unavailable: project is not an object")],
                "room_tiles": {}, "free": None, "room_cap": None, "reach": {},
                "nav": {}, "total_tiles": 0, "fit": None, "safe_mode": True}
    if run_checks_fn is None:
        core = _lazy_core()
        run_checks_fn = getattr(core, "run_checks", None) if core is not None else None
    if run_checks_fn is not None:
        try:
            return run_checks_fn(proj, plan, catfull)
        except Exception as e:  # noqa: BLE001 - fall through to the guarded sections
            err = e
        if plan is None:
            core = _lazy_core()
            if core is not None:
                try:
                    plan, _cat = core.derive_plan(proj)
                except Exception:  # noqa: BLE001 - fallback works without a plan
                    plan = None
        return _fallback_res(proj, plan, err)
    return _fallback_res(proj, plan, "no run_checks available")


# ---------------------------------------------------------------------------------- validate_safe

def _try_validate(validate_fn, proj, res, mm):
    """(rows, exc): rows when validate() worked, else (None, the exception)."""
    try:
        return validate_fn(proj, copy.deepcopy(res) if isinstance(res, dict) else res, mm), None
    except Exception as e:  # noqa: BLE001
        return None, e


def _bad_row(layer, obj, i, exc):
    return {"level": "bad", "kind": "malformed",
            "text": "%s %s is malformed (%s): skipped - the rest of validation still ran"
                    % (layer, _label(obj, i), exc),
            "layer": layer, "id": obj.get("id") if isinstance(obj, dict) else None,
            "fix": None}


# One known-good room + one zombie / one player spawn: the smallest project
# the real validate() accepts. The oracle below swaps one suspect object
# into its layer; if validate() then raises, that object is the bad one.
_SCAFFOLD = {
    "map": "_vh", "title": "_vh", "bo7map": "zm_test", "builder": "drawn",
    "budget": {"cap": 820, "base": 500, "visible": 0},
    "anchor_bo7": [0, 0, 0], "anchor_bo3": [100, 100, 0], "yaw": 0,
    "rooms": [{"id": "_vh_room", "name": "Scaffold",
               "bounds": {"x0": 0, "y0": 0, "x1": 512, "y1": 512, "floor_z": 0}}],
    "walls": [], "doors": [], "buys": [], "perks": [], "props": [], "pads": [],
    "zombie_spawns": [{"id": "_vh_z", "pos": [100, 100, 0], "room": "_vh_room"}],
    "player_spawns": [{"id": "_vh_p", "pos": [120, 120, 0], "room": "_vh_room"}],
}


def _is_bad_object(validate_fn, layer, obj, res, mm):
    """True when validate() raises on the scaffold with this one object in
    its layer - i.e. this object alone is enough to kill validation.
    Returns (is_bad, exc_or_None). Never raises."""
    trial = copy.deepcopy(_SCAFFOLD)
    trial[layer] = [copy.deepcopy(obj)]
    _rows, exc = _try_validate(validate_fn, trial, res, mm)
    return exc is not None, exc


def validate_safe(proj, res=None, mm=None, validate_fn=None):
    """validate() that never dies on one bad object.

    Runs the real validate(); when it raises, finds the bad object(s) with
    the scaffold oracle (each suspect object alone in an otherwise good
    project - if validate() raises, that object is the bad one), re-runs
    validation on the project minus the bad objects, and appends one named
    bad row per bad object. The rest of validation still runs. Anything
    the oracle cannot isolate falls back to a whole-layer row, and a
    failure that cannot be isolated at all becomes one honest row.
    Never raises.
    """
    if not isinstance(proj, dict):
        return [{"level": "bad", "kind": "malformed",
                 "text": "validation failed: project is not an object",
                 "layer": None, "id": None, "fix": None}]
    if validate_fn is None:
        core = _lazy_core()
        validate_fn = getattr(core, "validate", None) if core is not None else None
    if validate_fn is None:
        return [{"level": "bad", "kind": "malformed",
                 "text": "validation failed: no validate() available",
                 "layer": None, "id": None, "fix": None}]
    rows, exc = _try_validate(validate_fn, proj, res, mm)
    if exc is None:
        return rows
    bad_rows = []
    work = copy.deepcopy(proj)
    # 1. The scaffold itself must validate clean, or the oracle is meaningless.
    _s_rows, scaffold_exc = _try_validate(validate_fn, _SCAFFOLD, res, mm)
    if scaffold_exc is None:
        # 2. Oracle pass: every object, one at a time. Each bad object found
        #    is removed from the working copy.
        for layer in ALL_ID_LAYERS:
            objs = work.get(layer)
            if not isinstance(objs, list):
                continue
            keep = []
            for i, obj in enumerate(objs):
                is_bad, obj_exc = _is_bad_object(validate_fn, layer, obj, res, mm)
                if is_bad:
                    bad_rows.append(_bad_row(layer, obj, i, obj_exc))
                else:
                    keep.append(obj)
            work[layer] = keep
    # 3. Re-run on the cleaned project. If it still raises, the badness is
    #    in how objects combine: drop one layer at a time until it passes.
    rows, exc = _try_validate(validate_fn, work, res, mm)
    if exc is not None:
        for layer in ALL_ID_LAYERS:
            objs = work.get(layer)
            if not isinstance(objs, list) or not objs:
                continue
            trial = copy.deepcopy(work)
            trial[layer] = []
            _r, exc2 = _try_validate(validate_fn, trial, res, mm)
            if exc2 is None:
                bad_rows.append({"level": "bad", "kind": "malformed",
                                 "text": "%s layer skipped as a whole (%d object(s)): "
                                         "validation failed until the layer was dropped (%s) - "
                                         "the rest of validation still ran"
                                         % (layer, len(objs), exc),
                                 "layer": layer, "id": None, "fix": None})
                work = trial
                rows, exc = _try_validate(validate_fn, work, res, mm)
                if exc is None:
                    break
    if exc is not None:
        # Could not isolate it: say so in one row, never raise, never fake rows.
        return [{"level": "bad", "kind": "malformed",
                 "text": "validation failed: %s (the bad object could not be isolated - "
                         "fix the project and re-run Validate)" % exc,
                 "layer": None, "id": None, "fix": None}]
    rows = list(rows or []) + bad_rows
    rows.sort(key=lambda p: LEVEL_ORDER.get(p.get("level"), 4))
    return rows


# ---------------------------------------------------------------------------------- safe_res

def _is_poisoned(res):
    """The old _recheck fake res: free=0, no room tiles, one 'check failed' line.
    It must never be kept as a 'last good' res - it is the cascade itself."""
    if not isinstance(res, dict):
        return True
    lines = res.get("lines") or []
    return (res.get("free") == 0 and not res.get("room_tiles")
            and any(isinstance(t, str) and t.startswith("check failed:") for _lv, t in lines))


def safe_res(last_good, err=None):
    """The _recheck fallback: never synthesise free=0.

    * last_good is a real res (numeric free) -> a copy of it, marked stale,
      with one warn row saying the checks are from before the failure.
      The rooms keep their real budget, so nothing goes red.
    * no good res yet (or the last one is the old poisoned fake) -> a
      clearly-marked 'checks unavailable' res with free=None. The patched
      canvas / room panel treat None as 'unknown' (?), never as '0 free',
      so no room goes red from it.
    Never raises; err is the exception (or message) that killed the check.
    """
    msg = str(err) if err is not None else "unknown error"
    if isinstance(last_good, dict) and not _is_poisoned(last_good):
        free = last_good.get("free")
        if isinstance(free, (int, float)) and not isinstance(free, bool):
            out = copy.deepcopy(last_good)
            out["stale"] = True
            lines = list(out.get("lines") or [])
            lines.insert(0, ("warn", "checks unavailable (%s) - showing the last good checks" % msg))
            out["lines"] = sort_lines(lines)
            return out
    return {"lines": [("bad", "checks unavailable: %s (no good checks yet - "
                              "fix the project and re-run)" % msg)],
            "room_tiles": {}, "free": None, "room_cap": None, "reach": {},
            "nav": {}, "total_tiles": 0, "fit": None, "stale": True,
            "safe_mode": True}
