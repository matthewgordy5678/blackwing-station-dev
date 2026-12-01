"""Stop the silent wrong props — Blackwing Station (BO7 / Kronos).

Standalone module for the 2026-12-01 fix to ``tools_src/tools/lookalike.py``
(dev repo matthewgordy5678/blackwing-station-dev, lookalike.py at commit
``700d62e``). Copy this file into ``tools/`` next to ``lookalike.py`` and
apply ``patches/lookalike.stop_silent_wrong_props.patch`` — see
``INTEGRATION.md``. The patched ``lookalike.py`` imports this module
(``import stop_silent_wrong_props as SSW``) and delegates the four fixed
paths to the functions here, so this file is the single implementation
and the patched repo code stays thin.

Offline only, stdlib only. This does NOT make BO7 load BO3 models,
characters or weapons in-game — Kronos v1.42 still cannot load new
models, materials, zones or world textures. It only stops the look-alike
builder from quietly producing WRONG props when its inputs are missing.

The four silent / crashy paths, and what they do now
----------------------------------------------------
1. ``import_machine_model()`` — when the staging GSC has no
   ``_ip_machrows()`` rows, or no row near the machine, it used to return
   a generic crate / drum (``sat_zm_large_ammo_crate`` for perks,
   ``military_loot_crate_01_br`` for the box,
   ``sat_storage_steel_drum_rusted_01`` for PaP) as the machine's
   "original" model. That generic is then restored when the look-alike
   turns OFF — the wrong prop, silently. Now ``machine_model_for()``
   raises ``NoMachineRowsError`` naming the map key, the machine kind,
   the position, what was searched, and the generic model that would
   have been substituted. ``machine_skins()`` catches it per machine,
   logs the named error, records it in the coverage rows and leaves
   that machine un-skinned (the import's small marker stays) instead
   of substituting.
2. ``handoff_door_boxes()`` — a missing or unreadable
   ``zm_bo7_handoff/<key>/entities.json`` used to return ``{}``, which
   ``door_fills()`` read as "no handoff" and silently fell back to the
   project door slab. Now it raises ``HandoffEntitiesMissingError`` /
   ``HandoffEntitiesUnreadableError`` naming the file and the map.
   ``door_fills()`` catches it, logs the named warning once and uses
   the project slabs (a legitimate fallback — the handoff is an
   enhancement, and the file is normally absent for maps without a
   handoff export). A file that exists but lists no clip boxes still
   returns ``{}``: that is a true empty, not a silent one.
3. ``plan()`` / ``seg_walls()`` — when NO palette wall model loads on
   the host (``usable`` empty), ``plan()`` crashed with a raw
   ``IndexError`` at ``sorted(usable)[0]`` and ``seg_walls()`` at
   ``sorted(lists)[0]``. Now ``require_palette_walls()`` /
   ``require_seg_wall_lists()`` raise ``NoPaletteWallError`` naming the
   palette, the host, the kinds tried and the fix (check
   ``data/prop_match/bo7_candidates_<host>.json`` or re-probe the host).
   ``seg_walls()`` also raises it when a room's kind names a wall kind
   the palette does not load at all, instead of a raw ``KeyError`` on
   ``lists[rk]``.
4. ``door_fills()`` — the fill pieces indexed ``d["opens"][0]``
   unguarded, so a door with no slab room and missing / empty ``opens``
   crashed with a raw ``IndexError``. Now ``door_fill_room()`` raises
   ``DoorOpensMissingError`` naming the door id and marker name, and
   ``door_fills()`` uses that room for both the level lookup and the
   piece (the old guarded ``(d.get("opens") or ["?"])[0]`` level line
   is replaced by the same value, so behaviour is unchanged whenever
   the door HAS a room).

All four errors subclass ``LookalikeError`` (a ``RuntimeError``), so a
caller can catch one type; the CLI entry point in the patched
``lookalike.py`` catches it and prints ``lookalike: ERROR: <message>``
with exit code 2 instead of a traceback.

What was deliberately NOT changed
---------------------------------
- ``prop_match.py``: read in full (2,083 lines). Its ``return None`` /
  ``return {}, None`` paths are typed no-match signals whose callers
  handle them; none of them silently substitutes a wrong prop, so no
  fix there. The four paths above are all in ``lookalike.py``.
- ``bo7_box()`` (lookalike.py): an unknown BO7 model still falls back
  to a default 32x32x64 box. That is a visible placeholder, not one of
  the four listed paths, and changing it would alter every plan that
  references an uncatalogued model — left alone, flagged here for a
  future item.
- No behaviour change on the happy path: same models, same rooms,
  same coverage rows whenever the inputs are present.

Usage (also see the CLI in ``main()``)::

    from stop_silent_wrong_props import (
        LookalikeError, NoMachineRowsError, HandoffEntitiesError,
        NoPaletteWallError, DoorOpensMissingError)

    rows, n_files, n_matched = load_machine_rows(STAGING, key)
    model = machine_model_for(rows, "perk", dx, dy, key=key,
                              staging_dir=STAGING, n_files=n_files,
                              n_matched=n_matched)
"""

import argparse
import glob
import json
import math
import os
import re
import sys

# The old silent generics (lookalike.py import_machine_model, pre-fix).
# Kept as a named constant so tests can assert they are NEVER returned
# any more — and so an error message can name the model that would have
# been substituted. Do not use these as fallbacks.
FALLBACK_MACHINE_MODELS = {
    "perk": "sat_zm_large_ammo_crate",
    "box": "military_loot_crate_01_br",
    "pap": "sat_storage_steel_drum_rusted_01",
}

MACHROWS_RE = re.compile(r"_ip_machrows\(\)\s*\{(.*?)return r;", re.S)
MACHINE_ROW_RE = re.compile(r'r\[r\.size\] = "([^"]+)";')
NEAR_TOLERANCE = 24.0  # same tolerance as the old code (units from the row)


class LookalikeError(RuntimeError):
    """A named look-alike build failure: what is missing, and where.

    Raised instead of silently substituting a wrong prop / returning an
    empty result / crashing with a raw IndexError or KeyError.
    """


class NoMachineRowsError(LookalikeError):
    """No usable staging machine row for a perk / box / PaP machine."""


class HandoffEntitiesError(LookalikeError):
    """The handoff entities.json cannot be used for door fills."""


class HandoffEntitiesMissingError(HandoffEntitiesError):
    """The handoff entities.json file is absent."""


class HandoffEntitiesUnreadableError(HandoffEntitiesError):
    """The handoff entities.json file exists but cannot be parsed."""


class NoPaletteWallError(LookalikeError):
    """No palette wall model loads on this host (or for this room kind)."""


class DoorOpensMissingError(LookalikeError):
    """A door has no slab room and no 'opens' room to fill from."""


# ------------------------------------------------------------------------------------------------ 1. machine models


def parse_machine_rows(text):
    """(rows, matched) from one staging GSC text.

    ``rows`` is a list of ``(name, x, y, model)``; ``matched`` says
    whether the text contained an ``_ip_machrows()`` block at all.
    Malformed rows (fewer than 9 comma fields) are skipped, as before.
    """
    m = MACHROWS_RE.search(text)
    if not m:
        return [], False
    rows = []
    for row in MACHINE_ROW_RE.findall(m.group(1)):
        f = row.split(",")
        if len(f) >= 9:
            rows.append((f[0], float(f[3]), float(f[4]), f[7]))
    return rows, True


def load_machine_rows(staging_dir, key):
    """(rows, n_files, n_matched) from the import pack's staging GSCs.

    Reads ``<staging_dir>/blackwing_import_<key>/scripts/*.gsc`` — the
    same glob the old ``import_machine_model()`` used. ``n_files`` is
    how many GSC files were read, ``n_matched`` how many contained an
    ``_ip_machrows()`` block. Raises nothing for a missing staging
    folder: that surfaces as ``rows == []`` with ``n_files == 0`` in
    ``machine_model_for()``, which names it in the error.
    """
    rows, n_files, n_matched = [], 0, 0
    pattern = os.path.join(staging_dir, "blackwing_import_%s" % key, "scripts", "*.gsc")
    for g in sorted(glob.glob(pattern)):
        n_files += 1
        with open(g, encoding="utf-8", errors="replace") as fh:
            r, matched = parse_machine_rows(fh.read())
        rows.extend(r)
        if matched:
            n_matched += 1
    return rows, n_files, n_matched


def machine_model_for(rows, kind, dx, dy, *, key, staging_dir, n_files, n_matched):
    """The import pack's model for the machine at ``(dx, dy)``.

    Returns the nearest staging machine row's model (within 24 units,
    as before). Raises ``NoMachineRowsError`` — never the old generic
    crate / drum — when there are no rows at all, or no row near the
    machine. The message names the map, the kind, the position, what
    was searched and the generic model that would have been used.
    """
    fallback = FALLBACK_MACHINE_MODELS.get(kind)
    where = "%s/blackwing_import_%s/scripts/" % (staging_dir, key)
    if not rows:
        if n_files == 0:
            searched = "no staging GSC files found under %s" % where
        elif n_matched == 0:
            searched = ("%d staging GSC file(s) read under %s, none contained "
                        "_ip_machrows()" % (n_files, where))
        else:
            searched = ("%d staging GSC file(s) read under %s, %d contained "
                        "_ip_machrows() but yielded no usable rows"
                        % (n_files, where, n_matched))
        raise NoMachineRowsError(
            "lookalike: no _ip_machrows() machine rows for map '%s': %s — "
            "refusing to substitute a generic %s model%s; build the import "
            "pack first so its staging GSC has machine rows, then rebuild "
            "the look-alike" % (
                key, searched, kind,
                (" ('%s')" % fallback) if fallback else " (unknown kind '%s')" % kind))
    near = [r for r in rows if math.hypot(r[1] - dx, r[2] - dy) < NEAR_TOLERANCE]
    if near:
        return near[0][3]
    closest = min(rows, key=lambda r: math.hypot(r[1] - dx, r[2] - dy))
    dist = math.hypot(closest[1] - dx, closest[2] - dy)
    raise NoMachineRowsError(
        "lookalike: no machine row near (%s, %s) for %s machine on map "
        "'%s': %d row(s) loaded from staging, nearest is %s '%s' %.1f away "
        "at (%s, %s) — refusing to substitute a generic %s model%s; the "
        "import pack has no machine here (or its rows moved); check the "
        "staging GSC / rebuild the import pack" % (
            dx, dy, kind, key, len(rows), closest[0], closest[3], dist,
            closest[1], closest[2], kind,
            (" ('%s')" % fallback) if fallback else " (unknown kind '%s')" % kind))


# ------------------------------------------------------------------------------------------------ 2. handoff door boxes


def handoff_door_boxes(entities_path, *, key=None):
    """targetname -> (mins, maxs) from a handoff entities.json.

    Raises ``HandoffEntitiesMissingError`` when the file is absent and
    ``HandoffEntitiesUnreadableError`` when it cannot be parsed —
    never a silent ``{}``. A file that parses but lists no clip boxes
    returns ``{}`` (a true empty). ``key`` is the map key, used only
    to name the map in the error.
    """
    if not os.path.isfile(entities_path):
        raise HandoffEntitiesMissingError(
            "lookalike: handoff entities.json missing: %s (map '%s') — door "
            "fills cannot use clip_mins / clip_maxs; expected the export "
            "handoff at %s" % (entities_path, key or "?", entities_path))
    try:
        with open(entities_path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError) as e:
        raise HandoffEntitiesUnreadableError(
            "lookalike: handoff entities.json unreadable: %s (map '%s') — %s; "
            "door fills cannot use clip_mins / clip_maxs" % (entities_path, key or "?", e))
    out = {}
    ents = d if isinstance(d, list) else d.get("entities") or d.get("doors") or []
    for e in ents if isinstance(ents, list) else []:
        if isinstance(e, dict) and e.get("clip_mins") and e.get("clip_maxs"):
            for k in ("targetname", "target", "name"):
                if e.get(k):
                    out[str(e[k])] = (e["clip_mins"], e["clip_maxs"])
    return out


# ------------------------------------------------------------------------------------------------ 3. palette walls


def require_palette_walls(palette, host, usable, palette_walls, default_kind):
    """The default wall kind for a plan, or raise ``NoPaletteWallError``.

    ``usable`` is the set of palette wall kinds with at least one
    loadable model on ``host``; ``palette_walls`` is the palette's
    ``walls`` dict (kind -> [models]); ``default_kind`` is the
    palette's default. Returns the default kind when it is usable,
    else the first usable kind alphabetically — the old behaviour when
    anything was usable. Raises when ``usable`` is empty (the old code
    crashed with a raw ``IndexError`` on ``sorted(usable)[0]``).
    """
    if not usable:
        tried = ", ".join(
            "%s (%d models)" % (k, len(v)) for k, v in sorted(palette_walls.items()))
        raise NoPaletteWallError(
            "lookalike: no palette wall model loads for palette '%s' on host "
            "'%s' — none of the palette's wall models are in the loadable "
            "set (tried: %s); refusing to build walls from nothing — check "
            "data/prop_match/bo7_candidates_%s.json or re-probe the host" % (
                palette, host, tried or "no wall kinds in this palette", host))
    if default_kind in usable:
        return default_kind
    return sorted(usable)[0]


def require_seg_wall_lists(palette, host, lists):
    """Guard for ``seg_walls()``: raise ``NoPaletteWallError`` when no wall family loads.

    ``lists`` is kind -> [loadable models]. Returns the first kind
    alphabetically (the family ``seg_walls()`` plans first). Raises
    instead of the old raw ``IndexError`` on ``sorted(lists)[0]``.
    """
    if not lists:
        raise NoPaletteWallError(
            "lookalike: no palette wall model loads for palette '%s' on host "
            "'%s' — seg_walls has no wall family to plan from; check "
            "data/prop_match/bo7_candidates_%s.json or re-probe the host" % (
                palette, host, host))
    return sorted(lists)[0]


def require_seg_wall_kind(palette, host, room_id, map_name, kind, lists):
    """Guard for ``seg_walls()``: a room's wall kind must load something.

    Raises ``NoPaletteWallError`` naming the room and kind instead of
    the old raw ``KeyError`` on ``lists[rk]``. Returns ``kind``.
    """
    if kind not in lists:
        raise NoPaletteWallError(
            "lookalike: seg_walls: room '%s' of map '%s' wants wall kind '%s', "
            "but palette '%s' on host '%s' loads no model of that kind "
            "(usable kinds: %s); fix the room's kind or the palette" % (
                room_id, map_name, kind, palette, host,
                ", ".join(sorted(lists)) or "none"))
    return kind


# ------------------------------------------------------------------------------------------------ 4. door fills


def door_fill_room(door, slab):
    """The room a door fill belongs to: the slab's room, else ``opens[0]``.

    ``door`` is a project door dict, ``slab`` its project door-slab
    wall dict (or ``None``). Raises ``DoorOpensMissingError`` naming
    the door id and marker name when there is neither a slab room nor
    a non-empty ``opens`` list — the old code indexed ``d["opens"][0]``
    unguarded and crashed with a raw ``IndexError``.
    """
    room = (slab or {}).get("room")
    if room:
        return room
    opens = door.get("opens") or []
    if opens:
        return opens[0]
    raise DoorOpensMissingError(
        "lookalike: door '%s' (marker '%s') has no room: no project door "
        "slab and 'opens' is missing/empty — refusing to guess a room for "
        "its door fill; add the door's slab or its 'opens' room list in "
        "the project" % (door.get("id", "?"), door.get("marker_name") or "-"))


def find_door_opens_problems(proj):
    """[DoorOpensMissingError, ...] for every door of a project with no room.

    Non-raising scan for checks / the CLI: a door counts as fine when
    it has a project door slab (``walls`` entry with ``purpose ==
    "door"``) or a non-empty ``opens`` list.
    """
    slabs = {w.get("targetname"): w for w in proj.get("walls", [])
             if w.get("purpose") == "door"}
    problems = []
    for d in proj.get("doors", []):
        try:
            door_fill_room(d, slabs.get(d.get("id")))
        except DoorOpensMissingError as e:
            problems.append(e)
    return problems


# ------------------------------------------------------------------------------------------------ CLI


def _cli_machines(a):
    rows, n_files, n_matched = load_machine_rows(a.staging, a.key)
    model = machine_model_for(rows, a.kind, a.dx, a.dy, key=a.key,
                              staging_dir=a.staging, n_files=n_files,
                              n_matched=n_matched)
    print("OK: %s machine at (%s, %s) on map '%s' -> %s "
          "(%d rows from %d GSC file(s), %d with _ip_machrows())"
          % (a.kind, a.dx, a.dy, a.key, model, len(rows), n_files, n_matched))
    return 0


def _cli_handoff(a):
    out = handoff_door_boxes(a.path, key=a.key)
    print("OK: %s -> %d door box(es)%s" % (
        a.path, len(out),
        (" (none: file lists no clip boxes)" if not out else "")))
    return 0


def _cli_doors(a):
    with open(a.project, encoding="utf-8") as fh:
        proj = json.load(fh)
    problems = find_door_opens_problems(proj)
    if problems:
        for e in problems:
            print("ERROR: %s" % e, file=sys.stderr)
        return 2
    print("OK: %d door(s) in %s all have a room (slab or opens)"
          % (len(proj.get("doors", [])), a.project))
    return 0


def _cli_palette(a):
    with open(a.walls, encoding="utf-8") as fh:
        palette_walls = json.load(fh)
    with open(a.loadable, encoding="utf-8") as fh:
        ok = set(json.load(fh))
    usable = {k for k, names in palette_walls.items() if any(n in ok for n in names)}
    default = require_palette_walls(a.palette, a.host, usable, palette_walls, a.default)
    first = require_seg_wall_lists(a.palette, a.host,
                                   {k: [n for n in v if n in ok] for k, v in palette_walls.items()
                                    if any(n in ok for n in v)})
    print("OK: palette '%s' on host '%s': usable kinds %s, default '%s', first family '%s'"
          % (a.palette, a.host, sorted(usable), default, first))
    return 0


def main(argv=None):
    """Minimal offline CLI for the four checks (exit 2 + named error on failure)."""
    ap = argparse.ArgumentParser(
        description="Stop the silent wrong props: check one look-alike input. "
                    "Exit 0 = OK, exit 2 = the named error below.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("machines", help="check staging machine rows for one machine")
    p.add_argument("--staging", required=True, help="staging dir (contains blackwing_import_<key>/scripts/*.gsc)")
    p.add_argument("--key", required=True, help="map key, e.g. harvest")
    p.add_argument("--kind", required=True, choices=sorted(FALLBACK_MACHINE_MODELS))
    p.add_argument("--dx", type=float, required=True)
    p.add_argument("--dy", type=float, required=True)
    p.set_defaults(fn=_cli_machines)
    p = sub.add_parser("handoff", help="check a handoff entities.json")
    p.add_argument("--path", required=True)
    p.add_argument("--key", default=None)
    p.set_defaults(fn=_cli_handoff)
    p = sub.add_parser("doors", help="check every door of a project json has a room")
    p.add_argument("--project", required=True)
    p.set_defaults(fn=_cli_doors)
    p = sub.add_parser("palette", help="check a palette loads a wall model on a host")
    p.add_argument("--palette", required=True)
    p.add_argument("--host", required=True)
    p.add_argument("--walls", required=True, help="json: {kind: [models]} for the palette")
    p.add_argument("--default", required=True, help="palette default kind")
    p.add_argument("--loadable", required=True, help="json: [loadable model names on the host]")
    p.set_defaults(fn=_cli_palette)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except LookalikeError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
