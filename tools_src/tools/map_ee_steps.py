r"""map_ee_steps.py - per-map Easter egg step list for the Blackwing Map Maker, checked against the project's rooms.
main pc helper MAP MAKER (EE steps), 12-01. Offline only; never starts BO7, never edits the project file or the EE
Maker's live data\ee\<map>.json (exports go to a COPY unless overwrite=True is passed for another path).

Step (positions in the project's BO3 layout units, like every other Map Maker layer):
  {"id": "s01", "title": "LIGHT THE FIRES", "room": "longhouse", "pos": [x, y, z], "trigger": "interact",
   "requires": ["s00"], "reward": {"kind": "points", "value": "500"}, "hint": "", "item": "", "radius": 80,
   "count": 1, "seconds": 0, "colour": "yellow"}
  trigger / reward kinds / colours = the EE Maker's (ee_core.TRIGGERS / REWARDS / COLOURS).
Stored in its own file data\ee_steps\<project map key>.json ({"map", "bo7map", "steps": [...]}) - the project json
is never touched.

API for the GUI:
  new_step(proj, pos=None, room=None) / add_step / remove_step       edit an in-memory step list
  load(proj_key) / save(doc)                                         data\ee_steps\<key>.json
  validate(proj, steps) -> [issue]                                   ids, deps exist, acyclic, room / reachable,
                                                                     trigger + reward kinds, item hand-offs
  order(steps) -> [ids]                                              topological play order (list order on ties)
  to_ee_maker(proj, steps, name=..) -> (ee dict, [(level, text)])    EE Maker format + ee_core.problems()
  export(proj, steps, out, overwrite=False)                          writes the EE Maker file copy
  from_ee_maker(ee, proj) -> steps                                   bring an EE Maker file back as steps
  icons()                                                            canvas icons per trigger

CLI:  py -3.12 tools\map_ee_steps.py check  <project.json> [steps.json]
      py -3.12 tools\map_ee_steps.py export <project.json> [steps.json] --out <file>
      py -3.12 tools\map_ee_steps.py import <project.json> <ee_maker.json> [--out steps.json]
"""
import argparse
import copy
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import map_buyables as MB  # noqa: E402   (room graph, room lookups)

STEPS_DIR = os.path.join(PROTO, "data", "ee_steps")
EE_LIVE_DIR = os.path.join(PROTO, "data", "ee")

try:
    import ee_core as EE   # the EE Maker core (read only: kinds, new_ee, problems)
except Exception:  # noqa: BLE001
    EE = None

TRIGGERS = list(EE.TRIGGERS) if EE else ["interact", "shoot", "kill", "collect", "survive", "round", "auto", "boss"]
REWARDS = list(EE.REWARDS) if EE else ["none", "points", "powerup", "perk", "text"]
COLOURS = list(EE.COLOURS) if EE else ["yellow", "red", "green", "blue", "cyan", "purple", "orange", "white"]
NO_SPOT = ("round", "auto")          # triggers that need no place on the map
ICONS = {"interact": ("E", "#facc15"), "shoot": ("X", "#f87171"), "kill": ("K", "#ef4444"),
         "collect": ("+", "#22d3ee"), "survive": ("S", "#4ade80"), "round": ("R", "#94a3b8"),
         "auto": ("A", "#94a3b8"), "boss": ("B", "#c084fc")}


def icons():
    return [{"trigger": t, "glyph": g, "colour": c, "shape": "diamond"} for t, (g, c) in ICONS.items()]


# ============================================================================================ data
def new_step(proj=None, pos=None, room=None, steps=None):
    """a new step; id s01.. (next free), requires = the previous step (a plain chain unless edited)"""
    steps = steps or []
    used = {s.get("id") for s in steps}
    n = len(steps) + 1
    while "s%02d" % n in used:
        n += 1
    pos = [round(float(v), 1) for v in (pos or [0.0, 0.0, 0.0])]
    if room is None and proj and proj.get("rooms") and pos:
        room = MB._M().nearest_room(proj["rooms"], pos[0], pos[1]) or ""
    return {"id": "s%02d" % n, "title": "New step", "room": room or "", "pos": pos, "trigger": "interact",
            "requires": [steps[-1]["id"]] if steps else [], "reward": {"kind": "none", "value": ""}, "hint": "",
            "item": "", "radius": 80, "count": 1, "seconds": 0, "colour": "yellow"}


def add_step(steps, proj=None, pos=None, room=None):
    s = new_step(proj, pos, room, steps)
    steps.append(s)
    return s


def remove_step(steps, sid):
    """removes the step and re-links whoever required it to its own requirements"""
    s = next((x for x in steps if x.get("id") == sid), None)
    if s is None:
        return False
    steps.remove(s)
    for o in steps:
        if sid in o.get("requires", []):
            o["requires"] = [r for r in o["requires"] if r != sid] + [r for r in s.get("requires", [])
                                                                       if r not in o["requires"]]
    return True


def path_of(key):
    return os.path.join(STEPS_DIR, key + ".json")


def load(key):
    with open(path_of(key), encoding="utf-8-sig") as fh:
        return json.load(fh)


def save(doc, out=None):
    p = os.path.abspath(out or path_of(doc["map"]))
    if os.path.normcase(os.path.dirname(p)) == os.path.normcase(os.path.abspath(os.path.join(PROTO, "data", "maps"))) \
            and os.path.exists(p):
        raise ValueError("refusing to overwrite a project file %s" % p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)
    return p


def doc_for(proj, steps):
    return {"format": "blackwing_map_ee_steps", "version": 1, "map": proj.get("map", ""),
            "bo7map": proj.get("bo7map", ""), "saved": time.strftime("%Y-%m-%d %H:%M"), "steps": steps}


# ============================================================================================ order / checks
def order(steps):
    """topological order of the step ids (Kahn; ties keep the list order) -> (ids, cycle ids or [])"""
    ids = [s["id"] for s in steps]
    deps = {s["id"]: [r for r in s.get("requires", []) if r in ids] for s in steps}
    done, out = set(), []
    while len(out) < len(ids):
        nxt = next((i for i in ids if i not in done and all(d in done for d in deps[i])), None)
        if nxt is None:
            return out, [i for i in ids if i not in done]
        done.add(nxt)
        out.append(nxt)
    return out, []


def _iss(out, level, code, sid, text):
    out.append({"level": level, "code": code, "id": sid, "text": text})


def validate(proj, steps, reach=None):
    """-> [issue {level error|warn|info, code, id, text}]"""
    out = []
    if not steps:
        _iss(out, "error", "empty", None, "no steps")
        return out
    M = MB._M()
    rooms = proj.get("rooms", [])
    rb = MB.room_by_id(proj)
    need = reach if reach is not None else MB.room_doors(proj)
    ids = [s.get("id") for s in steps]
    for s in steps:
        sid = s.get("id")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", str(sid or "")):
            _iss(out, "error", "id", sid, "step id %r: letters / digits / _ . - only" % sid)
        if ids.count(sid) > 1:
            _iss(out, "error", "dup_id", sid, "step id %s used twice" % sid)
        if not str(s.get("title", "")).strip():
            _iss(out, "warn", "title", sid, "%s has no title" % sid)
        for r in s.get("requires", []):
            if r == sid:
                _iss(out, "error", "self_dep", sid, "%s requires itself" % sid)
            elif r not in ids:
                _iss(out, "error", "missing_dep", sid, "%s requires %s, which does not exist" % (sid, r))
        tr = s.get("trigger", "interact")
        if tr not in TRIGGERS:
            _iss(out, "error", "trigger", sid, "%s: unknown trigger %r (%s)" % (sid, tr, ", ".join(TRIGGERS)))
        rw = s.get("reward") or {}
        if not isinstance(rw, dict) or rw.get("kind", "none") not in REWARDS:
            _iss(out, "error", "reward", sid, "%s: unknown reward %r" % (sid, rw))
        elif rw.get("kind") == "points" and not str(rw.get("value", "")).strip().isdigit():
            _iss(out, "error", "reward", sid, "%s: points reward needs a whole number" % sid)
        if s.get("colour", "yellow") not in COLOURS:
            _iss(out, "warn", "colour", sid, "%s: unknown marker colour" % sid)
        if tr == "boss":
            _iss(out, "info", "boss", sid, "%s: boss step - export with boss=<EE Maker boss dict> or fill the EE "
                                           "Maker's Boss tab" % sid)
        if tr in NO_SPOT:
            continue
        pos = s.get("pos")
        if not pos or len(pos) < 2:
            _iss(out, "error", "pos", sid, "%s (%s) needs a position" % (sid, tr))
            continue
        rid = M.room_at(rooms, pos[0], pos[1])
        if not rid:
            _iss(out, "error", "outside", sid, "%s: position %s is outside every room" % (sid, pos[:2]))
            continue
        if s.get("room") and s["room"] != rid:
            if s["room"] not in rb:
                _iss(out, "error", "room", sid, "%s: room %r does not exist" % (sid, s["room"]))
            elif not M.room_at([rb[s["room"]]], pos[0], pos[1]):
                _iss(out, "warn", "room", sid, "%s: room says %s, the spot is in %s" % (sid, s["room"], rid))
        if need:
            if rid not in need:
                _iss(out, "error", "unreachable", sid, "%s: room %s cannot be reached from the start" % (sid, rid))
            elif need[rid]:
                _iss(out, "info", "doors", sid, "%s: needs door(s) %s (%d Essence)" % (
                    sid, ", ".join(need[rid]), MB.door_cost(proj, need[rid])))
        r = rb.get(rid)
        if r and len(pos) > 2:
            fz, cz = float(r["bounds"].get("floor_z", 0)), float(r["bounds"].get("ceiling_z", 1e9))
            if pos[2] < fz - 24 or pos[2] > cz:
                _iss(out, "warn", "height", sid, "%s: height %.0f off room %s (%.0f..%.0f)" % (sid, pos[2], rid, fz, cz))
    ordered, cyc = order(steps)
    if cyc:
        _iss(out, "error", "cycle", cyc[0], "requires form a loop (or wait on a loop): %s" % ", ".join(cyc))
    else:
        roots = [s["id"] for s in steps if not [r for r in s.get("requires", []) if r in ids]]
        if len(roots) > 1:
            _iss(out, "info", "parallel", None, "%d steps have no requirement (%s): the EE Maker runs one chain, they "
                                                "are played in list order" % (len(roots), ", ".join(roots)))
        if ordered != ids:
            _iss(out, "info", "reorder", None, "export plays the steps as %s" % " > ".join(ordered))
        pos_of = {s["id"]: s for s in steps}
        given = {}
        for sid in ordered:
            s = pos_of[sid]
            if s.get("item"):
                given[s["item"]] = sid
            nd = s.get("needs") or ""
            if nd and nd not in given:
                _iss(out, "warn", "needs", sid, "%s needs item %r that no earlier step gives" % (sid, nd))
    return out


def summary(issues):
    c = {"error": 0, "warn": 0, "info": 0}
    for i in issues:
        c[i["level"]] = c.get(i["level"], 0) + 1
    return c


# ============================================================================================ EE Maker format
def _anchors(proj):
    a3 = list(proj.get("anchor_bo3") or [0.0, 0.0, 0.0])
    a7 = list(proj.get("anchor_bo7") or [0.0, 0.0, 0.0])
    return a3, a7


def to_ee_maker(proj, steps, name=None, start_text=None, end_text=None, reward=None, boss=None):
    """-> (EE Maker dict for data\\ee\\<bo7map>.json, ee_core.problems() list). Frame 'anchor': positions = BO3
    layout point minus the project's BO3 anchor, placed at the project's BO7 anchor + yaw (the import pack's own
    transform). Steps play in topological order; each points 'next' to the following one; 'needs' = the item of the
    nearest required step that gives one."""
    a3, a7 = _anchors(proj)
    bo7map = proj.get("bo7map") or "unknown_map"
    if EE:
        ee = EE.new_ee(bo7map)
    else:
        ee = {"version": 1, "id": bo7map + "_ee", "name": "", "map": bo7map, "map_title": "",
              "frame": {"mode": "anchor", "anchor": [0, 0, 0], "yaw": 0, "follow": "-"}, "start_text": "",
              "end_text": "", "reward": {"kind": "none", "value": ""}, "steps": [], "boss": None}
    ee["id"] = re.sub(r"[^a-z0-9_]", "_", (proj.get("map") or bo7map).lower()) + "_ee"
    ee["name"] = name or ("%s EASTER EGG" % (proj.get("title") or proj.get("map") or bo7map)).upper()[:60]
    ee["map_title"] = "%s (%s layout)" % (proj.get("bo7_title") or bo7map, proj.get("title") or proj.get("map", ""))
    ee["frame"] = {"mode": "anchor", "anchor": a7, "yaw": proj.get("yaw", 0) or 0, "follow": "-", "bo3_anchor": a3,
                   "note": "made by map_ee_steps.py from Map Maker project %s: positions = BO3 layout point minus the "
                           "BO3 anchor; anchor = the project's BO7 anchor" % proj.get("map", "")}
    if start_text:
        ee["start_text"] = start_text
    if end_text is not None:
        ee["end_text"] = end_text
    if reward:
        ee["reward"] = reward
    if boss:
        ee["boss"] = copy.deepcopy(boss)     # an EE Maker boss dict (ee_core.new_boss()), arena pos in anchor units
    ordered, cyc = order(steps)
    if cyc:
        ordered = ordered + cyc          # still exported; problems() and validate() report it
    by = {s["id"]: s for s in steps}
    out_steps = []
    for k, sid in enumerate(ordered):
        s = by[sid]
        p = list(s.get("pos") or [0.0, 0.0, 0.0]) + [0.0, 0.0, 0.0]
        needs = s.get("needs") or ""
        if not needs:
            for r in reversed(s.get("requires", [])):
                if by.get(r, {}).get("item"):
                    needs = by[r]["item"]
                    break
        es = EE.new_step(k + 1) if EE else {}
        es.update({"id": sid, "name": s.get("title") or sid, "hint": s.get("hint", ""),
                   "trigger": s.get("trigger", "interact"),
                   "pos": [round(p[0] - a3[0], 1), round(p[1] - a3[1], 1), round(p[2] - a3[2], 1)],
                   "radius": s.get("radius", 80), "count": s.get("count", 1), "seconds": s.get("seconds", 0),
                   "item": s.get("item", ""), "needs": needs, "colour": s.get("colour", "yellow"),
                   "reward": copy.deepcopy(s.get("reward") or {"kind": "none", "value": ""}),
                   "next": "", "marker": s.get("trigger") not in NO_SPOT,
                   "source": "map_ee_steps %s room %s" % (proj.get("map", ""), s.get("room", ""))})
        out_steps.append(es)
    ee["steps"] = out_steps
    probs = EE.problems(ee) if EE else []
    return ee, probs


def export(proj, steps, out, overwrite=False, **kw):
    """writes the EE Maker file to `out`; refuses data\\ee\\<map>.json (the live EE Maker data) and any existing
    file unless overwrite=True. -> (path, problems)"""
    ee, probs = to_ee_maker(proj, steps, **kw)
    p = os.path.abspath(out)
    live = os.path.normcase(os.path.dirname(p)) == os.path.normcase(os.path.abspath(EE_LIVE_DIR))
    if live and not overwrite:
        raise ValueError("refusing to write the EE Maker's live data %s (pass overwrite=True on purpose)" % p)
    if os.path.exists(p) and not overwrite:
        raise ValueError("%s exists (pass overwrite=True)" % p)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(ee, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)
    return p, probs


def from_ee_maker(ee, proj):
    """EE Maker dict -> step list in the project's BO3 layout units. Frame 'anchor' with a bo3_anchor: pos + that
    anchor (yaw ignored: the EE Maker's offsets are already in the layout's own axes); frame 'world': the BO7 point
    is moved back through the project's anchors. The chain ('next', else the following step) becomes 'requires'."""
    fr = ee.get("frame") or {}
    a3p, a7p = _anchors(proj)
    st = ee.get("steps") or []
    ids = [s.get("id") for s in st]
    prev = {}
    i, guard = 0, 0
    while 0 <= i < len(st) and guard < 1000:
        guard += 1
        nx = st[i].get("next") or ""
        if nx == "end":
            break
        j = ids.index(nx) if nx in ids else i + 1
        if j < len(st) and ids[j] not in prev:
            prev[ids[j]] = ids[i]
        elif j < len(st):
            break
        i = j
    out = []
    M = MB._M()
    for s in st:
        p = list(s.get("pos") or [0, 0, 0]) + [0, 0, 0]
        if fr.get("mode") == "anchor":
            b3 = fr.get("bo3_anchor") or a3p
            pos = [p[0] + b3[0], p[1] + b3[1], p[2] + b3[2]]
        else:
            pos = [p[0] - a7p[0] + a3p[0], p[1] - a7p[1] + a3p[1], p[2] - a7p[2] + a3p[2]]
        pos = [round(v, 1) for v in pos]
        rid = M.room_at(proj.get("rooms", []), pos[0], pos[1]) or ""
        out.append({"id": s.get("id"), "title": s.get("name", ""), "room": rid, "pos": pos,
                    "trigger": s.get("trigger", "interact"), "requires": [prev[s["id"]]] if s.get("id") in prev else [],
                    "reward": copy.deepcopy(s.get("reward") or {"kind": "none", "value": ""}), "hint": s.get("hint", ""),
                    "item": s.get("item", ""), "needs": s.get("needs", ""), "radius": s.get("radius", 80),
                    "count": s.get("count", 1), "seconds": s.get("seconds", 0), "colour": s.get("colour", "yellow")})
    return out


# ============================================================================================ CLI
def _steps_from(proj, path):
    if path:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
        return d["steps"] if isinstance(d, dict) else d
    return load(proj["map"])["steps"]


def _print(issues, info=False):
    for i in issues:
        if i["level"] != "info" or info:
            print("%-5s %-12s %s" % (i["level"].upper(), i["code"], i["text"]))
    print("summary:", summary(issues))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Map Maker Easter egg steps: check / export to the EE Maker format")
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("check")
    c.add_argument("project")
    c.add_argument("steps", nargs="?")
    c.add_argument("--info", action="store_true")
    e = sp.add_parser("export")
    e.add_argument("project")
    e.add_argument("steps", nargs="?")
    e.add_argument("--out", required=True)
    e.add_argument("--overwrite", action="store_true")
    i = sp.add_parser("import")
    i.add_argument("project")
    i.add_argument("ee")
    i.add_argument("--out")
    a = ap.parse_args(argv)
    proj = MB.load_project(a.project)
    if a.cmd == "check":
        _print(validate(proj, _steps_from(proj, a.steps)), a.info)
    elif a.cmd == "export":
        p, probs = export(proj, _steps_from(proj, a.steps), a.out, overwrite=a.overwrite)
        for lv, t in probs:
            print("EE %-5s %s" % (lv.upper(), t))
        print("written:", p)
    else:
        with open(a.ee, encoding="utf-8-sig") as fh:
            steps = from_ee_maker(json.load(fh), proj)
        _print(validate(proj, steps), True)
        if a.out:
            print("written:", save(doc_for(proj, steps), a.out))
        else:
            print(json.dumps(steps, indent=1)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
