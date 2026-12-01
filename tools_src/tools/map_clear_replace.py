#!/usr/bin/env python3
"""map_clear_replace.py -- clear-and-replace for Blackwing Station map builds.

Upgrade to tools/map_import.py's hostfit / build path (NOT a separate tool):
Matthew's words: "make a tool so we can build new ones and erase what is on
the default map to replace it with are stuff". Concrete case: "on Ash of the
Dam delete the fountain in the middle".

What the repo already does today (read 2026-12-01, commits c2f86e7 + 700d62e):
- map_import.py NEVER erases host entities. Its only delete() calls are on
  entities the pack itself spawned (GATE, ~L2006: ip_props delete on pack-off;
  self-test clones ~L3817/3880). Host content is only ever ADDED TO.
- Host handling that exists: pick_host() (~L1531) picks a host by navmesh fit;
  host_base() (~L1746) reads the MEASURED host entity count from
  data/maps/host_measured.json (Kowakujo probe 355, measured in game 455);
  build_pack() (~L5167) warns if the biggest room exceeds the free budget;
  build_bundle() (~L5542) fails a pack that alone exceeds BUNDLE_PART_MAX
  (2,400,000 bytes of GSC per script); lookalike.py HOST_FREE has exactly one
  measured entry (zm_sat_firefly/standard: 240) and BUDGETS standard free 330
  / survival 225 (lookalike.py:80-94).
- Host inventory in the repo is a MODEL CATALOGUE, not an entity list:
  data/prop_match/bo7_catalog_<host>.json (firefly: 2328 props, no origins)
  and bo7_candidates_<host>.json (firefly: 2359 loadable model names, no
  origins). There is NO per-entity host list (no classname / targetname /
  origin) anywhere in the public repo. So the fountain CANNOT be found in
  repo data -- see the worked example below.
- GSC constructs used here are all proven in the repo's own generated GSC:
  getentarray() with no args (map_import.py:2852, 3328), ent.origin
  (GATE player-origin checks), ent delete() (GATE ~L2006),
  spawn("script_model", pos) + setmodel() (GATE ~L2081), isdefined(),
  distance2d() (GATE), iprintln() (bo3_map_to_bo7.py play layer),
  level.<key> state fields, and the pack's own ip_props list (replacements
  are appended to it, so switching the pack off deletes them like the
  pack's own props).

What this module does:
1. inventory -- list what is on a host map, from (a) the repo catalogues
   (model names only, no origins -- labelled CATALOGUE-ONLY), (b) a
   host_entities.json dump (real per-entity data -- see `dump`), or (c) both.
2. dump -- write a small GSC that, run once in game, logs every host entity
   (classname / targetname / model / origin) so parse-dump can build the
   real host_entities.json. That dump is the FIRST step on Matthew's PC.
3. plan -- pick what to erase (all / by category / by id / by model /
   near a point) and what to replace it with (a BO7 model that is loadable
   on that host, verified against bo7_candidates_<host>.json). Produces a
   before/after list. NOTHING is ever erased silently.
4. validate -- fail fast when an erased entity is still referenced by a
   door, pad, spawn, buyable, machine or script in the project; when the
   replacement would exceed the host entity budget; when a replacement
   model is not loadable on the host; when a pack + clear block would
   exceed the 2.4 MB part limit. The 64-script cap is NOT increased by
   this: the clear code lives INSIDE the pack's existing GSC (0 new scripts).
5. gsc -- emit the clear/replace GSC block for a pack key, for
   map_import.py gen_import_gsc() to append (see the patch).

What it does NOT do (honest limits, also in README.md):
- It does NOT load new BO3 models/textures/materials into BO7. Replacements
  must be BO7 models loadable on the host (checked against the candidates
  file). Loading real BO3 models still waits for a supported loader.
- It does NOT edit the host map files. Erasing happens in GSC at match
  start, through the normal Kronos script path. Erased host entities stay
  gone for the rest of that match and are back next match.
- It can only erase SCRIPT entities: script_model ONLY (12-01 owner rule).
  Worldspawn brush geometry CANNOT be deleted by any GSC -- if the thing
  to erase turns out to be brush geometry, the tool REFUSES with a named
  error and suggests covering it instead (spawn a Blackwing prop over it,
  or wall it off). Whether the Ashes fountain is a script entity or brush
  geometry is UNKNOWN until the dump runs on the PC.
- The Ashes fountain is NOT in the public repo data. "fountain" appears
  nowhere in bo7_catalog_zm_sat_firefly.json (2328 props), in
  bo7_candidates_zm_sat_firefly.json (2359 names), in bo7_props_all.json,
  in lookalike.py, or in map_import.py (checked 2026-12-01). The worked
  example therefore uses a SYNTHETIC Ashes host entry in the real format,
  labelled synthetic everywhere, with synthetic coordinates. The first
  step on the PC is the dump; the synthetic entry is then replaced with
  the real id / model / origin from the dump.

CLAUDE MERGE 12-01 (owner rules, adapted from Muse's zip -- read before use):
- OFFLINE PLANNER / VALIDATOR first. The in-game clear is DEFAULT OFF: the gate
  call only runs when dvar bw_clear_replace is "1" (clear_gate_call), and the
  map_import.py wiring is NOT merged yet (pending patch in
  D:/zm_bo7_staging/muse_1201d/_pending/).
- Only SCRIPT entities (script_model only, 12-01 owner rule) can be erased; BO7
  world geometry cannot be removed (refused, cover it instead).
- Anything stock scripts can reference is REFUSED by the planner and skipped
  in GSC: entities with a targetname or script_noteworthy (that is how stock
  scripts find perk machines, quest items, spawners, doors, traps), plus
  door / buyable / spawn / machine kinds and machine / quest / spawner model
  names (PROTECTED_MODEL_WORDS). The GSC also needs the exact model to match
  and never touches the pack's own props.
- Host dumps are DECODED BO7 GAME DATA: parse-dump writes them to the local
  bo7_dump folder (bw_paths.bo7_dump()/host_entities, e.g. E:/zm_bo7) by
  default and they are never published (publish_safety blocks bo7_dump).
- Synthetic entries (the Muse worked example) can be planned but never turned
  into GSC or written into a project.

GSC rules followed (starter file): no literal 0 in generated GSC
(int("0") is used); state lives in level. fields; the generated block
compiles with the pack's own GSC (same #using lines, same key prefix).

Usage (all offline; paths are repo-relative or absolute):
  py -3.12 map_clear_replace.py inventory --host zm_sat_firefly [--data-dir tools_src/data] [--entities host_entities.json]
  py -3.12 map_clear_replace.py dump --host zm_sat_firefly --out zm_bw_host_dump.gsc
  py -3.12 map_clear_replace.py parse-dump <poi_reg.log> --host zm_sat_firefly --out host_entities.json
  py -3.12 map_clear_replace.py plan --host zm_sat_firefly --entities host_entities.json \\
      --erase-id ashes_fountain_center --replace ashes_fountain_center --with-model electrical_distribution_box_02 \\
      [--project data/maps/imp_harvest.json] --out clear_plan.json
  py -3.12 map_clear_replace.py validate --plan clear_plan.json [--project ...] [--data-dir ...]
  py -3.12 map_clear_replace.py gsc --plan clear_plan.json --key harvest [--out clear_block.gsc]
  py -3.12 map_clear_replace.py apply-to-project --plan clear_plan.json --project data/maps/imp_harvest.json --out copy.json
Exit codes: 0 ok / 1 validation failed / 2 bad input.
"""

import argparse
import json
import math
import os
import re
import sys

ENTITY_CAP = 760          # map_import.py / lookalike.py: the loader stops at 760 map entities
WORK_MARGIN = 120         # map_import.py:1697 -- 80 work cap + 40 zombies/drops
BUNDLE_PART_MAX = 2400000  # map_import.py:5538 -- bytes of GSC source per bundle script
MAX_PROPS = 80            # map_import.py:1649

# Measured host budgets (lookalike.py:94 HOST_FREE + host_budgets_measured.zip):
#   firefly/standard 240 MEASURED (in-game log, 11-30); hornet/Kowakujo 305
#   DERIVED from a measured base of 455; everything else is the lookalike
#   BUDGETS default (standard 330 / survival 225, estimated, NOT measured).
HOST_FREE = {
    ("zm_sat_firefly", "standard"): (240, "measured"),
    ("zm_sat_hornet", "standard"): (305, "derived_from_measured_base"),
    ("zm_sat_ruby", "standard"): (263, "estimated"),
    ("zm_sat_locust", "standard"): (367, "estimated"),
    ("zm_sat_mantis", "standard"): (323, "estimated"),
}
HOST_TITLES = {
    "zm_sat_firefly": "Ashes of the Damned",
    "zm_sat_ruby": "Astra Malorum",
    "zm_sat_hornet": "Kowakujo",
    "zm_sat_locust": "Totenreich",
    "zm_sat_mantis": "Paradox Junction",
}

# GSC can only delete script entities. Worldspawn / brush geometry cannot be
# deleted by any script -- the tool refuses those with a named error.
ERASABLE_CLASSNAMES = {"script_model"}   # 12-01 owner rule (merge d2): script_model ONLY, never a brush entity
BRUSH_CLASSNAMES = {"worldspawn", "func_brushmodel", "script_brushmodel_brush"}

CATEGORIES = ("prop", "door", "buyable", "spawn", "machine", "brush", "other")

# Claude merge 12-01: kinds and model words stock scripts depend on -- never erased
PROTECTED_KINDS = {"door", "buyable", "spawn", "machine", "brush"}
PROTECTED_MODEL_WORDS = (
    "perk", "vending", "wunderfizz", "packapunch", "pack_a_punch", "pap_", "mystery", "magic_box", "magicbox",
    "chest", "spawner", "quest", "craft", "buildable", "part_", "ee_", "easter", "trap", "power", "generator",
    "door", "debris", "barrier", "barricade", "window", "board", "zipline", "teleport", "wallbuy", "wall_buy",
    "weapon", "chalk", "lock", "key", "elevator", "lift", "gate", "switch", "lever", "button", "trigger",
    "objective", "exfil", "rift", "portal", "altar", "aether", "crystal", "radio", "audio_log", "workbench",
    "armor", "ammo", "gobble", "gum", "fx_",
)
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(TOOLS_DIR), "data")           # blackwing_bo7_prototype\data
try:   # LOCAL ONLY: decoded BO7 data lives in the bo7_dump folder (bw_paths), never in a published tree
    sys.path.insert(0, TOOLS_DIR)
    import bw_paths as _bwp
    DUMP_DIR = os.path.join(_bwp.bo7_dump(), "host_entities")
except Exception:  # noqa: BLE001
    DUMP_DIR = os.path.join(DATA_DIR, "bo7_dump")                      # publish_safety blocks any bo7_dump folder


def protected_reason(e):
    """Why stock scripts may depend on this entity (so it must never be erased), or None."""
    if e.get("brush") or not e.get("erasable"):
        return "not a script entity (%s): BO7 world geometry cannot be removed" % (e.get("classname") or "no classname")
    if e.get("targetname"):
        return "has targetname %r: stock scripts find entities by targetname" % e["targetname"]
    if e.get("noteworthy"):
        return "has script_noteworthy %r: stock scripts find entities by it" % e["noteworthy"]
    if e.get("kind") in PROTECTED_KINDS:
        return "kind %s (doors, buyables, spawns, machines belong to stock scripts)" % e["kind"]
    model = str(e.get("model") or "")
    if not model:
        return "no model name: the in-game clear only deletes an exact model match"
    low = model.lower()
    for w in PROTECTED_MODEL_WORDS:
        if w in low:
            return "model %s looks script-owned (contains %r: machine / quest / spawner / door words)" % (model, w)
    return None

# ---------------------------------------------------------------- inventory


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def catalogue_models(data_dir, host):
    """Loadable BO7 model names on this host (bo7_candidates_<host>.json).

    Real repo file: a flat list of model-name strings (firefly: 2359).
    No origins, no classnames -- catalogue only, never an entity list.
    Returns (set_of_names, source_path_or_None).
    """
    p = os.path.join(data_dir, "prop_match", "bo7_candidates_%s.json" % host)
    if not os.path.isfile(p):
        return set(), None
    try:
        data = load_json(p)
    except (OSError, ValueError):
        return set(), None
    if isinstance(data, list):
        names = {str(x) for x in data if isinstance(x, str)}
    elif isinstance(data, dict):
        names = {str(x) for x in data.get("props", []) if isinstance(x, str)}
        names |= {str(k) for k in data.keys() if k not in ("bo7map", "count", "candidates")}
    else:
        names = set()
    return names, p


def host_base_count(data_dir, host, project=None):
    """Host entities at match start, same rule as map_import.host_base().

    Measured value from data/maps/host_measured.json when present and
    higher, else the project's budget base. host_measured.json is NOT in
    the public repo (PC-only); without it the project base is used and the
    result is labelled an estimate.
    """
    base = None
    if project:
        try:
            base = int(project.get("budget", {}).get("base", 0) or 0)
        except (TypeError, ValueError):
            base = None
    measured = None
    p = os.path.join(data_dir, "maps", "host_measured.json")
    try:
        measured = int(load_json(p).get("hosts", {}).get(host, {}).get("base", 0) or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        measured = None
    if measured:
        return max(measured, base or 0), "measured"
    return base, ("project-base (host_measured.json not found -- estimate)" if base else "unknown")


def build_inventory(host, data_dir, entities_path=None):
    """Host inventory: catalogue models + (when given) real entity rows.

    Entity row format (host_entities.json, from `parse-dump` or hand-made):
      {"id": str, "classname": str, "model": str|null, "targetname": str|null,
       "origin": [x, y, z], "kind": "prop|door|buyable|spawn|machine|brush|other",
       "radius": float, "source": "dump|synthetic|hand"}
    """
    models, cat_path = catalogue_models(data_dir, host)
    entities = []
    if entities_path:
        data = load_json(entities_path)
        rows = data.get("entities", data) if isinstance(data, dict) else data
        for row in rows:
            entities.append(normalise_entity(row))
    base, base_how = host_base_count(data_dir, host)
    return {
        "host": host,
        "title": HOST_TITLES.get(host, host),
        "catalogue_models": len(models),
        "catalogue_path": cat_path,
        "host_base": base,
        "host_base_how": base_how,
        "entities": entities,
        "entities_source": entities_path or None,
    }


def normalise_entity(row):
    if not isinstance(row, dict):
        raise ValueError("entity row is not an object: %r" % (row,))
    eid = str(row.get("id") or row.get("targetname") or row.get("model") or "?")
    origin = row.get("origin") or row.get("pos")
    if origin is None or len(origin) != 3:
        raise ValueError("entity %s has no 3-number origin" % eid)
    try:
        origin = [float(v) for v in origin]
    except (TypeError, ValueError):
        raise ValueError("entity %s origin is not numeric: %r" % (eid, origin))
    if not all(math.isfinite(v) for v in origin):
        raise ValueError("entity %s origin is not finite: %r" % (eid, origin))
    kind = str(row.get("kind") or "other").lower()
    if kind not in CATEGORIES:
        kind = "other"
    classname = str(row.get("classname") or "")
    return {
        "id": eid,
        "classname": classname,
        "model": row.get("model"),
        "targetname": row.get("targetname"),
        "noteworthy": row.get("noteworthy") or row.get("script_noteworthy"),
        "origin": origin,
        "kind": kind,
        "radius": float(row.get("radius") or 64.0),
        "source": str(row.get("source") or "hand"),
        "erasable": classname in ERASABLE_CLASSNAMES,
        "brush": classname in BRUSH_CLASSNAMES or kind == "brush",
    }


# ---------------------------------------------------------------- dump


def dump_gsc(host):
    """GSC that logs every host entity once, for parse-dump.

    Uses only constructs proven in the repo's own GSC: getentarray() with
    no args (map_import.py:2852), iprintln() (bo3_map_to_bo7.py play layer),
    isdefined(), ent.origin. Run it once in game on the host map with no
    import pack on; the lines land in the console log (poi_reg.log).
    """
    return """// zm_bw_host_dump_%s.gsc -- GENERATED by tools/map_clear_replace.py (dump)
// Host-entity dump for the clear/replace tool. Run once in game on %s
// with NO import pack on. Every host entity is logged once as:
//   bw_host_dump2 <classname> <targetname|-> <script_noteworthy|-> <model|-> <x> <y> <z>
// Then run: py -3.12 map_clear_replace.py parse-dump <poi_reg.log> --host %s
// This file only READS entities; it deletes nothing.
bw_host_dump()
{
    level.bw_hd_a = getentarray();
    for (level.bw_hd_i = int("0"); level.bw_hd_i < level.bw_hd_a.size; level.bw_hd_i++)
    {
        level.bw_hd_e = level.bw_hd_a[level.bw_hd_i];
        if (!isdefined(level.bw_hd_e) || !isdefined(level.bw_hd_e.origin))
        {
            continue;
        }
        level.bw_hd_c = "-";
        if (isdefined(level.bw_hd_e.classname))
        {
            level.bw_hd_c = level.bw_hd_e.classname;
        }
        level.bw_hd_t = "-";
        if (isdefined(level.bw_hd_e.targetname))
        {
            level.bw_hd_t = level.bw_hd_e.targetname;
        }
        level.bw_hd_n = "-";
        if (isdefined(level.bw_hd_e.script_noteworthy))
        {
            level.bw_hd_n = level.bw_hd_e.script_noteworthy;
        }
        level.bw_hd_m = "-";
        if (isdefined(level.bw_hd_e.model))
        {
            level.bw_hd_m = level.bw_hd_e.model;
        }
        iprintln("bw_host_dump2 " + level.bw_hd_c + " " + level.bw_hd_t + " " + level.bw_hd_n + " " + level.bw_hd_m + " " + int(level.bw_hd_e.origin[int("0")]) + " " + int(level.bw_hd_e.origin[1]) + " " + int(level.bw_hd_e.origin[2]));
    }
    iprintln("bw_host_dump2 DONE " + level.bw_hd_a.size + " entities");
}
""" % (host.replace("zm_sat_", ""), HOST_TITLES.get(host, host), host)


_DUMP_RE = re.compile(
    r"bw_host_dump\s+(\S+)\s+(\S+)\s+(\S+)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
_DUMP2_RE = re.compile(   # Claude merge 12-01: + script_noteworthy
    r"bw_host_dump2\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


def parse_dump_log(text, host):
    """poi_reg.log text -> host_entities.json dict. Skips the DONE line."""
    entities = []
    seen = set()
    rows = [(g[0], g[1], "-", g[2], g[3], g[4], g[5]) for g in (m.groups() for m in _DUMP_RE.finditer(text))]
    rows += [m.groups() for m in _DUMP2_RE.finditer(text)]
    for classname, targetname, noteworthy, model, x, y, z in rows:
        if classname == "DONE":
            continue
        eid = "ent_%d" % len(entities)   # Claude merge 12-01: unique ids (targetnames / models repeat)
        key = (classname, targetname, model, x, y, z)
        if key in seen:
            continue
        seen.add(key)
        kind = "brush" if classname in BRUSH_CLASSNAMES else "prop"
        if "door" in classname.lower() or (targetname != "-" and "door" in targetname.lower()):
            kind = "door"
        entities.append({
            "id": eid,
            "classname": classname,
            "model": None if model == "-" else model,
            "targetname": None if targetname == "-" else targetname,
            "noteworthy": None if noteworthy == "-" else noteworthy,
            "origin": [float(x), float(y), float(z)],
            "kind": kind,
            "radius": 64.0,
            "source": "dump",
        })
    return {"host": host, "entities": entities}


# ---------------------------------------------------------------- plan


def select_entities(inventory, selector):
    """selector: dict with one of all / categories / ids / models / near.

    near = {"x":..,"y":..,"z":..,"r":..} -- origin within r units (2D) and
    64 in z, the same distance rule the generated GSC uses.
    """
    ents = inventory["entities"]
    if selector.get("all"):
        return list(ents)
    out = []
    cats = set(selector.get("categories") or [])
    ids = set(selector.get("ids") or [])
    models = set(selector.get("models") or [])
    near = selector.get("near")
    for e in ents:
        if cats and e["kind"] in cats:
            out.append(e)
        elif ids and e["id"] in ids:
            out.append(e)
        elif models and e.get("model") in models:
            out.append(e)
        elif near:
            dx = e["origin"][0] - float(near["x"])
            dy = e["origin"][1] - float(near["y"])
            dz = abs(e["origin"][2] - float(near.get("z", e["origin"][2])))
            if math.hypot(dx, dy) <= float(near.get("r", 64.0)) and dz <= 64.0:
                out.append(e)
    # de-duplicate, keep inventory order
    seen, uniq = set(), []
    for e in out:
        if e["id"] not in seen:
            seen.add(e["id"])
            uniq.append(e)
    return uniq


class ClearReplaceError(ValueError):
    """Named error: a plan that must not be built. Message says why."""


def check_erasable(selected):
    """Brush / worldspawn geometry cannot be deleted by any GSC."""
    bad = [e for e in selected if e.get("brush") or not e.get("erasable")]
    prot = [(e, protected_reason(e)) for e in selected if e not in bad and protected_reason(e)]
    if prot:
        raise ClearReplaceError("refused - stock scripts may depend on: " + "; ".join(
            "%s (%s)" % (e["id"], why) for e, why in prot))
    if bad:
        names = ", ".join("%s (%s)" % (e["id"], e.get("classname") or "no classname") for e in bad)
        raise ClearReplaceError(
            "cannot erase by GSC (brush / worldspawn geometry, or classname "
            "unknown -- GSC delete() only works on script_model / "
            "script_brushmodel): %s. Cover it instead: spawn a Blackwing prop "
            "over it, or wall it off -- do not try to delete it." % names)
    return True


def find_references(project, selected):
    """References to an erased entity in the project, by id or by origin.

    Checks doors, pads, zombie spawns, perks/buys/machines, and props.
    A reference is an id match, or a position within the entity's radius.
    Returns [(entity_id, where, detail), ...].
    """
    refs = []
    if not project:
        return refs
    ids = {e["id"] for e in selected}
    targets = [(e["id"], e["origin"], e["radius"]) for e in selected]

    def near(pos):
        if not pos or len(pos) < 2:
            return None
        for eid, origin, radius in targets:
            if math.hypot(float(pos[0]) - origin[0], float(pos[1]) - origin[1]) <= radius:
                return eid
        return None

    def check(where, obj, pos=None, ref=None):
        if ref and ref in ids:
            refs.append((ref, where, "id %s" % ref))
        hit = near(pos) if pos is not None else None
        if hit:
            refs.append((hit, where, "position %s is inside %s" % (pos, hit)))

    for d in project.get("doors", []) or []:
        check("door %s" % d.get("id"), d, (d.get("trigger") or {}).get("center"), d.get("id"))
        check("door %s" % d.get("id"), d, d.get("pos"))
    for pd in project.get("pads", []) or []:
        for end in ("a", "b"):
            check("pad %s" % end, pd, (pd.get(end) or [None, None]))
    for lay in ("zombie_spawns", "player_spawns", "spawns", "zspawns"):   # Claude merge: real project layers
        for s in project.get(lay, []) or []:
            check(lay.rstrip("s").replace("_", " "), s, s.get("pos"), s.get("id"))
    for b in (project.get("perks", []) or []) + (project.get("buys", []) or []):
        check("machine %s" % b.get("kind"), b, b.get("pos"), b.get("id"))
    for p in project.get("props", []) or []:
        check("prop %s" % p.get("name"), p, p.get("pos"))
    for r in project.get("rooms", []) or []:
        check("room %s" % r.get("id"), r, None, r.get("id"))
    return refs


def budget_check(host, mode, selected, replacements, project=None, data_dir=None):
    """Entity budget after erase + replace.

    Freed slots = one per erased script entity (host_base counts entities).
    Projected = host_base - erased + replacements + plan props + machines.
    Must fit under ENTITY_CAP - WORK_MARGIN. Returns a report dict; the
    caller refuses when report["ok"] is False.
    """
    free, free_how = HOST_FREE.get((host, mode or "standard"), (None, None))
    if free is None:
        free = 330 if (mode or "standard") == "standard" else 225
        free_how = "lookalike BUDGETS default (estimated, NOT measured)"
    base, base_how = (None, None)
    if data_dir is not None:
        base, base_how = host_base_count(data_dir, host, project)
    nprops = 0
    nmach = 0
    biggest_room = 0
    if project:
        nprops = len(project.get("props", []) or [])
        nmach = len(project.get("perks", []) or []) + len(project.get("buys", []) or [])
        biggest_room = max([len(r.get("tiles", []) or []) for r in project.get("rooms", [])] or [0])
    erased = len(selected)
    added = len(replacements)
    # free slots under the cap, before this plan: measured free when known
    free_now = free
    projected_free = free_now + erased - added
    ok = projected_free >= 0
    # second, independent check when a base count is known: the streamed
    # room must still fit (map_import.room_free rule).
    room_free = None
    if base is not None:
        room_free = ENTITY_CAP - WORK_MARGIN - (base - erased) - nprops - nmach
        if biggest_room and room_free is not None and biggest_room > room_free:
            ok = False
    return {
        "host": host, "mode": mode or "standard",
        "free_now": free_now, "free_how": free_how,
        "host_base": base, "host_base_how": base_how,
        "erased": erased, "replacements": added,
        "projected_free": projected_free,
        "room_free": room_free, "biggest_room": biggest_room,
        "ok": ok,
    }


def validate_plan(plan, project=None, data_dir=None):
    """Full validation. Returns (errors, warnings, budget_report).

    Errors refuse the build; warnings are printed but do not refuse.
    """
    errors, warnings = [], []
    host = plan["host"]
    models = set()
    if data_dir:
        models, _ = catalogue_models(data_dir, host)
    selected = [e for e in plan.get("erase", [])]
    try:
        check_erasable(selected)
    except ClearReplaceError as e:
        errors.append(str(e))
    for r in plan.get("replace", []):
        model = r.get("model")
        if not model:
            errors.append("replacement for %s has no model" % r.get("erase_id"))
            continue
        if models and model not in models:
            errors.append("replacement model %s is NOT loadable on %s "
                          "(not in bo7_candidates_%s.json) -- pick a model "
                          "from the host candidates file" % (model, host, host))
        if r.get("erase_id") not in {e["id"] for e in selected}:
            errors.append("replacement %s names erase_id %s, which is not "
                          "in the erase list" % (model, r.get("erase_id")))
    refs = find_references(project, selected)
    for eid, where, detail in refs:
        errors.append("erased entity %s is still referenced by %s (%s) -- "
                      "move or remove that reference first" % (eid, where, detail))
    budget = budget_check(host, plan.get("mode", "standard"), selected,
                          plan.get("replace", []), project, data_dir)
    if not budget["ok"]:
        errors.append("entity budget exceeded: %d free now + %d erased - %d "
                      "replacements = %d free (must be >= 0; %s)"
                      % (budget["free_now"], budget["erased"],
                         budget["replacements"], budget["projected_free"],
                         budget["free_how"]))
        if budget["room_free"] is not None and budget["biggest_room"] > budget["room_free"]:
            errors.append("biggest room (%d tiles) exceeds room_free (%d) "
                          "after this plan" % (budget["biggest_room"], budget["room_free"]))
    try:   # Claude merge: size estimate only (refusals are already in errors)
        est = len(gsc_block(plan.get("key") or "test", plan, allow_synthetic=True).encode("utf-8"))
    except ClearReplaceError:
        est = 0
    if est > 200000:
        warnings.append("clear GSC block is %d bytes; check the pack still "
                        "fits under the %d-byte part limit" % (est, BUNDLE_PART_MAX))
    if any(e.get("source") == "synthetic" for e in selected):
        warnings.append("erase list contains SYNTHETIC host entries (real "
                        "id / model / origin not yet confirmed by a dump) -- "
                        "run the dump on the PC and replace them first")
    return errors, warnings, budget


def make_plan(host, inventory, selector, replacements, mode="standard", key=None, project=None, data_dir=None):
    selected = select_entities(inventory, selector)
    plan = {
        "tool": "map_clear_replace",
        "host": host,
        "title": HOST_TITLES.get(host, host),
        "mode": mode,
        "key": key,
        "erase": selected,
        "replace": replacements,
        "before": {
            "host_entities_listed": len(inventory["entities"]),
            "catalogue_models": inventory["catalogue_models"],
            "host_base": inventory["host_base"],
        },
    }
    errors, warnings, budget = validate_plan(plan, project, data_dir)
    plan["validation"] = {"errors": errors, "warnings": warnings, "budget": budget}
    plan["after"] = {
        "erased": len(selected),
        "replacements": len(replacements),
        "projected_free": budget["projected_free"],
    }
    return plan


# ---------------------------------------------------------------- GSC


def _gsc_str(s):
    return str(s).replace('"', "").replace("\n", " ").replace("\r", " ")


def _gsc_num(v):
    """A GSC number with no literal 0: zero is float("0"), like the repo's
    own int("0") rule (starter file: no literal 0, GetZero check)."""
    v = float(v)
    return 'float("0")' if v == 0.0 else ("%.1f" % v)


def gsc_block(key, plan, allow_synthetic=False):
    """Clear/replace GSC for pack `key`. Only repo-proven constructs.

    One thread, run once when the pack switches on (called from the pack
    gate -- see the map_import.py patch). Each erase row matches host
    entities by ORIGIN (distance2d within radius, |dz| <= 64) with an
    optional model guard that is skipped when ent.model is undefined
    (isdefined check), so an unreadable .model can never block the erase.
    Replacements are spawned like the pack's own props and appended to
    level.gp_<key>_ip_props, so pack-off deletes them (GATE ~L2006).
    No literal 0: int("0") everywhere, per the GSC rules.
    """
    k = key
    if not allow_synthetic and any(e.get("source") == "synthetic" for e in plan.get("erase", [])):
        raise ClearReplaceError("plan has SYNTHETIC host entries: dump the real host first (no GSC from made-up data)")
    for e in plan.get("erase", []):
        why = protected_reason(e)
        if why:
            raise ClearReplaceError("refused %s: %s" % (e.get("id"), why))
    lines = []
    lines.append("// clear/replace (tools/map_clear_replace.py) -- host %s (%s), %d erased, %d replacements"
                 % (plan.get("host"), plan.get("title"), len(plan.get("erase", [])),
                    len(plan.get("replace", []))))
    lines.append("// Erased host entities stay gone for the rest of the match; the host map files are never")
    lines.append("// edited, so they are back next match. Replacements are pack props: pack-off deletes them.")
    lines.append("gp_%s_clear()" % k)
    lines.append("{")
    lines.append('    if (isdefined(level.gp_%s_ip_clr_done) && level.gp_%s_ip_clr_done == 1)' % (k, k))
    lines.append("    {")
    lines.append("        return;")
    lines.append("    }")
    lines.append('    level.gp_%s_ip_clr_done = int("1");' % k)
    lines.append('    level.gp_%s_ip_clr_n = int("0");' % k)
    lines.append('    level.gp_%s_ip_clr_miss = int("0");' % k)
    by_id = {e["id"]: e for e in plan.get("erase", [])}
    for e in plan.get("erase", []):
        x, y, z = e["origin"]
        r = float(e.get("radius") or 64.0)
        lines.append('    // erase %s (%s%s) at (%.0f %.0f %.0f) radius %.0f'
                     % (_gsc_str(e["id"]), _gsc_str(e.get("classname") or "?"),
                        (", model " + _gsc_str(e["model"])) if e.get("model") else "",
                        x, y, z, r))
        lines.append('    level.gp_%s_ip_clr_t = (%s, %s, %s);' % (k, _gsc_num(x), _gsc_num(y), _gsc_num(z)))
        lines.append('    level.gp_%s_ip_clr_a = getentarray();' % k)
        lines.append('    level.gp_%s_ip_clr_hit = int("0");' % k)
        lines.append('    for (level.gp_%s_ip_clr_i = int("0"); level.gp_%s_ip_clr_i < level.gp_%s_ip_clr_a.size; level.gp_%s_ip_clr_i++)'
                     % (k, k, k, k))
        lines.append("    {")
        lines.append('        level.gp_%s_ip_clr_e = level.gp_%s_ip_clr_a[level.gp_%s_ip_clr_i];' % (k, k, k))
        lines.append('        if (!isdefined(level.gp_%s_ip_clr_e) || !isdefined(level.gp_%s_ip_clr_e.origin))' % (k, k))
        lines.append("        {")
        lines.append("            continue;")
        lines.append("        }")
        lines.append('        if (distance2d(level.gp_%s_ip_clr_e.origin, level.gp_%s_ip_clr_t) > %.1f || level.gp_%s_ip_clr_e.origin[2] - level.gp_%s_ip_clr_t[2] > 64 || level.gp_%s_ip_clr_t[2] - level.gp_%s_ip_clr_e.origin[2] > 64)'
                     % (k, k, r, k, k, k, k))
        lines.append("        {")
        lines.append("            continue;")
        lines.append("        }")
        # Claude merge 12-01: script entities only, nothing a stock script can find, exact model, never our props
        lines.append('        if (!isdefined(level.gp_%s_ip_clr_e.classname) || level.gp_%s_ip_clr_e.classname != "script_model")' % (k, k))
        lines.append("        {")
        lines.append("            continue;")
        lines.append("        }")
        lines.append('        if (isdefined(level.gp_%s_ip_clr_e.targetname) || isdefined(level.gp_%s_ip_clr_e.script_noteworthy))' % (k, k))
        lines.append("        {")
        lines.append("            continue;")
        lines.append("        }")
        lines.append('        if (!isdefined(level.gp_%s_ip_clr_e.model) || level.gp_%s_ip_clr_e.model != "%s")'
                     % (k, k, _gsc_str(e["model"])))
        lines.append("        {")
        lines.append("            continue;")
        lines.append("        }")
        lines.append('        level.gp_%s_ip_clr_own = int("0");' % k)
        lines.append('        if (isdefined(level.gp_%s_ip_props))' % k)
        lines.append("        {")
        lines.append('            for (level.gp_%s_ip_clr_j = int("0"); level.gp_%s_ip_clr_j < level.gp_%s_ip_props.size; level.gp_%s_ip_clr_j++)' % (k, k, k, k))
        lines.append("            {")
        lines.append('                if (level.gp_%s_ip_props[level.gp_%s_ip_clr_j] == level.gp_%s_ip_clr_e)' % (k, k, k))
        lines.append("                {")
        lines.append('                    level.gp_%s_ip_clr_own = int("1");' % k)
        lines.append("                }")
        lines.append("            }")
        lines.append("        }")
        lines.append('        if (level.gp_%s_ip_clr_own == 1)' % k)
        lines.append("        {")
        lines.append("            continue;")
        lines.append("        }")
        lines.append('        level.gp_%s_ip_clr_e delete();' % k)
        lines.append('        level.gp_%s_ip_clr_hit = level.gp_%s_ip_clr_hit + 1;' % (k, k))
        lines.append("    }")
        lines.append('    if (level.gp_%s_ip_clr_hit == int("0"))' % k)
        lines.append("    {")
        lines.append('        level.gp_%s_ip_clr_miss = level.gp_%s_ip_clr_miss + 1;' % (k, k))
        lines.append('        gp_%s_log("clear", "erase %s: NO host entity found at that spot (already gone, or wrong origin)");'
                     % (k, _gsc_str(e["id"])))
        lines.append("    }")
        lines.append('    level.gp_%s_ip_clr_n = level.gp_%s_ip_clr_n + level.gp_%s_ip_clr_hit;' % (k, k, k))
    for rep in plan.get("replace", []):
        target = by_id.get(rep.get("erase_id") or "")
        pos = rep.get("pos") or (target["origin"] if target else [0.0, 0.0, 0.0])
        lines.append('    // replace %s with %s at (%.0f %.0f %.0f)'
                     % (_gsc_str(rep.get("erase_id") or "?"), _gsc_str(rep.get("model") or "?"),
                        pos[0], pos[1], pos[2]))
        lines.append('    level.gp_%s_ip_m = spawn("script_model", (%s, %s, %s));'
                     % (k, _gsc_num(pos[0]), _gsc_num(pos[1]), _gsc_num(pos[2])))
        lines.append('    if (isdefined(level.gp_%s_ip_m))' % k)
        lines.append("    {")
        lines.append('        level.gp_%s_ip_m setmodel("%s");' % (k, _gsc_str(rep.get("model") or "")))
        lines.append('        level.gp_%s_ip_m.angles = (int("0"), %s, int("0"));' % (k, _gsc_num(rep.get("yaw", 0))))
        if float(rep.get("scale", 1.0)) != 1.0:
            lines.append('        level.gp_%s_ip_m setscale(%.2f);' % (k, float(rep.get("scale"))))
        lines.append('        level.gp_%s_ip_props[level.gp_%s_ip_props.size] = level.gp_%s_ip_m;' % (k, k, k))
        lines.append("    }")
    lines.append('    gp_%s_log("clear", "clear/replace done: " + level.gp_%s_ip_clr_n + " host entities erased, " + level.gp_%s_ip_clr_miss + " erase rows found nothing");'
                 % (k, k, k))
    lines.append("}")
    return "\n".join(lines) + "\n"


def clear_gate_call(key):
    """The call the map_import.py patch inserts into the pack gate, right
    after the machines log line (inside the props-spawn-once block)."""
    # Claude merge 12-01: DEFAULT OFF -- runs only when dvar bw_clear_replace is "1"
    return ('        if (!isdefined(level.gp_%s_ip_clr) && getdvar("bw_clear_replace") == "1")\n'
            '        {\n'
            '            level.gp_%s_ip_clr = int("1");\n'
            '            level thread gp_%s_clear();\n'
            '        }' % (key, key, key))


# ---------------------------------------------------------------- CLI


def _load_project(path):
    return load_json(path) if path else None


def _parse_replacements(args):
    reps = []
    for spec in args.replace or []:
        # erase_id=model[,x,y,z[,yaw[,scale]]]
        if "=" not in spec:
            raise SystemExit("bad --replace %r (want erase_id=model[,x,y,z[,yaw[,scale]]])" % spec)
        eid, rest = spec.split("=", 1)
        parts = rest.split(",")
        rep = {"erase_id": eid, "model": parts[0]}
        if len(parts) >= 4:
            rep["pos"] = [float(parts[1]), float(parts[2]), float(parts[3])]
        if len(parts) >= 5:
            rep["yaw"] = float(parts[4])
        if len(parts) >= 6:
            rep["scale"] = float(parts[5])
        reps.append(rep)
    return reps


def main(argv=None):
    ap = argparse.ArgumentParser(prog="map_clear_replace.py",
                                 description="Clear-and-replace: erase host-map stuff and replace it with Blackwing's own (GSC, normal Kronos path).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inventory", help="list what is on a host map")
    p.add_argument("--host", required=True)
    p.add_argument("--data-dir", default=DATA_DIR)
    p.add_argument("--entities")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("dump", help="write the host-entity dump GSC (run once in game)")
    p.add_argument("--host", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("parse-dump", help="poi_reg.log -> host_entities.json (default: the local bo7_dump folder, never published)")
    p.add_argument("log")
    p.add_argument("--host", required=True)
    p.add_argument("--out", help="default <bo7_dump>/host_entities/host_entities_<host>.json (decoded BO7 data: never published)")
    p = sub.add_parser("plan", help="pick erases + replacements, validate, write a plan")
    p.add_argument("--host", required=True)
    p.add_argument("--data-dir", default=DATA_DIR)
    p.add_argument("--entities")
    p.add_argument("--mode", default="standard", choices=["standard", "survival"])
    p.add_argument("--key")
    p.add_argument("--project")
    p.add_argument("--erase-all", action="store_true")
    p.add_argument("--erase-category", action="append", default=[])
    p.add_argument("--erase-id", action="append", default=[])
    p.add_argument("--erase-model", action="append", default=[])
    p.add_argument("--erase-near", help="x,y,z,r")
    p.add_argument("--replace", action="append", default=[],
                   help="erase_id=model[,x,y,z[,yaw[,scale]]]")
    p.add_argument("--out", required=True)
    p = sub.add_parser("validate", help="validate a plan file")
    p.add_argument("--plan", required=True)
    p.add_argument("--project")
    p.add_argument("--data-dir", default=DATA_DIR)
    p = sub.add_parser("gsc", help="emit the clear/replace GSC block")
    p.add_argument("--plan", required=True)
    p.add_argument("--key")
    p.add_argument("--out")
    p.add_argument("--allow-synthetic", action="store_true", help="tests only: emit GSC for synthetic rows")
    p = sub.add_parser("apply-to-project", help="write a plan into a COPY of a project (never the original)")
    p.add_argument("--plan", required=True)
    p.add_argument("--project", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    if a.cmd == "inventory":
        inv = build_inventory(a.host, a.data_dir, a.entities)
        if a.json:
            print(json.dumps(inv, indent=1))
        else:
            print("%s (%s): %d catalogue models, host base %s (%s)"
                  % (a.host, inv["title"], inv["catalogue_models"],
                     inv["host_base"], inv["host_base_how"]))
            if not inv["entities"]:
                print("no per-entity rows: run `dump` in game, then `parse-dump`, "
                      "and pass --entities host_entities.json (catalogue models "
                      "have no origins, so nothing can be erased by position yet)")
            by_kind = {}
            for e in inv["entities"]:
                by_kind[e["kind"]] = by_kind.get(e["kind"], 0) + 1
            for kind in sorted(by_kind):
                print("  %-8s %d" % (kind, by_kind[kind]))
            for e in inv["entities"]:
                print("  %-28s %-18s %-10s %s %s" % (
                    e["id"], e.get("classname") or "-", e["kind"],
                    e["origin"], "ERASABLE" if e["erasable"] else "NOT-ERASABLE"))
        return 0

    if a.cmd == "dump":
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(dump_gsc(a.host))
        print("dump GSC written to %s -- run it once in game on %s with no "
              "import pack on, then parse-dump the log" % (a.out, a.host))
        return 0

    if a.cmd == "parse-dump":
        with open(a.log, encoding="utf-8", errors="replace") as f:
            data = parse_dump_log(f.read(), a.host)
        if not a.out:
            os.makedirs(DUMP_DIR, exist_ok=True)
            a.out = os.path.join(DUMP_DIR, "host_entities_%s.json" % a.host)
        data["note"] = "decoded BO7 host data from an in-game dump: LOCAL ONLY, never publish"
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        print("parsed %d host entities from %s -> %s"
              % (len(data["entities"]), a.log, a.out))
        return 0

    if a.cmd == "plan":
        inv = build_inventory(a.host, a.data_dir, a.entities)
        selector = {"all": a.erase_all, "categories": a.erase_category,
                    "ids": a.erase_id, "models": a.erase_model}
        if a.erase_near:
            parts = a.erase_near.split(",")
            if len(parts) != 4:
                raise SystemExit("--erase-near wants x,y,z,r")
            selector["near"] = {"x": float(parts[0]), "y": float(parts[1]),
                                "z": float(parts[2]), "r": float(parts[3])}
        if not (a.erase_all or a.erase_category or a.erase_id or a.erase_model or a.erase_near):
            raise SystemExit("nothing selected to erase -- pass --erase-all, "
                             "--erase-category, --erase-id, --erase-model or --erase-near")
        project = _load_project(a.project)
        plan = make_plan(a.host, inv, selector, _parse_replacements(a),
                         mode=a.mode, key=a.key, project=project, data_dir=a.data_dir)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=1)
        errs = plan["validation"]["errors"]
        print("plan %s: erase %d, replace %d, projected free %d (%s)"
              % (a.out, plan["after"]["erased"], plan["after"]["replacements"],
                 plan["after"]["projected_free"], plan["validation"]["budget"]["free_how"]))
        for w in plan["validation"]["warnings"]:
            print("  WARNING %s" % w)
        for e in errs:
            print("  ERROR %s" % e)
        return 1 if errs else 0

    if a.cmd == "validate":
        plan = load_json(a.plan)
        project = _load_project(a.project)
        errors, warnings, budget = validate_plan(plan, project, a.data_dir)
        for w in warnings:
            print("  WARNING %s" % w)
        for e in errors:
            print("  ERROR %s" % e)
        print("validate %s: %d errors, %d warnings, projected free %d"
              % (a.plan, len(errors), len(warnings), budget["projected_free"]))
        return 1 if errors else 0

    if a.cmd == "gsc":
        plan = load_json(a.plan)
        key = a.key or plan.get("key")
        if not key:
            raise SystemExit("no pack key: pass --key or set key in the plan")
        errors, _w, _b = validate_plan(plan, None, None)
        if errors:
            for e in errors:
                print("  ERROR %s" % e)
            return 1
        try:
            text = gsc_block(key, plan, allow_synthetic=a.allow_synthetic)
        except ClearReplaceError as e:
            print("  ERROR %s" % e)
            return 1
        if a.out:
            with open(a.out, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("clear GSC (%d bytes) written to %s" % (len(text.encode("utf-8")), a.out))
        else:
            print(text)
        return 0

    if a.cmd == "apply-to-project":
        plan = load_json(a.plan)
        project = load_json(a.project)
        if os.path.abspath(a.out) == os.path.abspath(a.project):
            raise SystemExit("--out must be a COPY, not the project itself")
        errors, _w, _b = validate_plan(plan, project, DATA_DIR)
        if any(e.get("source") == "synthetic" for e in plan.get("erase", [])):
            errors.append("plan has SYNTHETIC host entries: dump the real host first")
        if errors:
            for e in errors:
                print("  ERROR %s" % e)
            return 1
        project.setdefault("import", {})["clear_replace"] = {
            "default": "OFF in game: dvar bw_clear_replace 1 turns it on",
            "erase": plan["erase"], "replace": plan["replace"],
            "host": plan["host"], "mode": plan.get("mode", "standard"),
        }
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(project, f, indent=1)
        print("wrote %s (copy -- the original %s was not changed)"
              % (a.out, a.project))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
