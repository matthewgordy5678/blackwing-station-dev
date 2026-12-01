r"""dedupe_room_ids.py - find and fix DUPLICATE room ids in Map Maker import projects (data\maps\imp_*.json).

Older room splits (before map_maker_core.new_id checked rooms, 11-30) could give two DIFFERENT rooms the same id
(e.g. Harvest palisade_1 twice, side by side). Anything that names a room then points at an ambiguous room:
per-room streaming, the Map Port Readiness per-room nav score and the built GSC room tables.

Fix, per duplicate id:
  * the 2nd, 3rd ... room with that id gets a new unique id: <id>_d2, <id>_d3 ...
  * items that name ONE room and have a position (walls "center", props / spawns / perks / buys "pos") are
    re-assigned to the copy whose bounds contain that position (nearest bounds when none contains it);
  * lists of room ids (a door's "opens") get every copy, so a door that opened the room still opens all its parts.

  dedupe_room_ids.py check [project.json ...]     report only (default: every data\maps\imp_*.json but *_plan)
  dedupe_room_ids.py fix   [project.json ...]     rewrite the projects (writes <name>.json.bak_dedupe first)
Exit code: check -> 1 when duplicates exist; fix -> 0.
"""
import argparse
import glob
import json
import os
import shutil
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
Z_PAD = 64.0


def default_projects():
    return sorted(p for p in glob.glob(os.path.join(ROOT, "data", "maps", "imp_*.json"))
                  if not p.endswith("_plan.json"))


def duplicates(proj):
    rooms = [r for r in proj.get("rooms") or [] if isinstance(r, dict) and r.get("id")]
    c = Counter(r["id"] for r in rooms)
    return {k: v for k, v in c.items() if v > 1}


def box_dist(b, p):
    """0 when p is inside the room bounds (z padded), else the distance to the box"""
    x, y = p[0], p[1]
    z = p[2] if len(p) > 2 else b.get("floor_z", 0.0)
    lo = (b["x0"], b["y0"], b.get("floor_z", -1e9) - Z_PAD)
    hi = (b["x1"], b["y1"], b.get("ceiling_z", 1e9) + Z_PAD)
    d2 = 0.0
    for v, a, c in ((x, lo[0], hi[0]), (y, lo[1], hi[1]), (z, lo[2], hi[2])):
        if v < a:
            d2 += (a - v) ** 2
        elif v > c:
            d2 += (v - c) ** 2
    return d2 ** 0.5


def item_pos(it):
    for k in ("pos", "center", "origin"):
        v = it.get(k)
        if isinstance(v, (list, tuple)) and len(v) >= 2 and all(isinstance(x, (int, float)) for x in v[:2]):
            return v
    trig = it.get("trigger")
    if isinstance(trig, dict) and isinstance(trig.get("center"), list):
        return trig["center"]
    return None


def fix_project(proj):
    """-> list of change notes; edits proj in place"""
    notes = []
    dups = duplicates(proj)
    if not dups:
        return notes
    used = {r.get("id") for r in proj["rooms"] if isinstance(r, dict)}
    copies = {}                                   # old id -> [(new id, bounds), ...] in room order
    seen = Counter()
    for r in proj["rooms"]:
        rid = r.get("id") if isinstance(r, dict) else None
        if rid not in dups:
            continue
        seen[rid] += 1
        new = rid
        if seen[rid] > 1:
            n = seen[rid]
            while "%s_d%d" % (rid, n) in used:
                n += 1
            new = "%s_d%d" % (rid, n)
            used.add(new)
            r["id"] = new
            notes.append("room %s (copy %d) -> %s" % (rid, seen[rid], new))
        copies.setdefault(rid, []).append((new, r.get("bounds") or {}))
    moved = Counter()
    for key, items in proj.items():
        if key == "rooms" or not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            rid = it.get("room")
            if rid in copies:
                p = item_pos(it)
                cands = copies[rid]
                if p is not None and all(b for _n, b in cands):
                    best = min(cands, key=lambda c: box_dist(c[1], p))[0]
                else:
                    best = cands[0][0]
                if best != rid:
                    it["room"] = best
                    moved[(key, rid, best)] += 1
            for lk in ("opens", "rooms"):
                lst = it.get(lk)
                if isinstance(lst, list) and any(x in copies for x in lst):
                    out = []
                    for x in lst:
                        out.extend([c[0] for c in copies[x]] if x in copies else [x])
                    it[lk] = out
                    notes.append("%s %s: %s now lists every copy" % (key, it.get("id"), lk))
    for (key, old, new), n in sorted(moved.items()):
        notes.append("%d %s moved %s -> %s (by position)" % (n, key, old, new))
    log = proj.setdefault("log", [])
    if isinstance(log, list):
        log.append("dedupe_room_ids: %d duplicate id(s) fixed: %s" % (len(dups), ", ".join(sorted(dups))))
    return notes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "fix"])
    ap.add_argument("projects", nargs="*")
    a = ap.parse_args()
    paths = a.projects or default_projects()
    total = 0
    for p in paths:
        try:
            proj = json.load(open(p, encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print("skip %s: %s" % (os.path.basename(p), e))
            continue
        if not isinstance(proj, dict):
            continue
        dups = duplicates(proj)
        if not dups:
            continue
        total += len(dups)
        print("%s: %d duplicate room id(s): %s" % (os.path.basename(p), len(dups),
                                                   ", ".join("%s x%d" % kv for kv in sorted(dups.items()))))
        if a.cmd == "fix":
            shutil.copy2(p, p + ".bak_dedupe")
            notes = fix_project(proj)
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                json.dump(proj, f, indent=1)
            left = duplicates(json.load(open(p, encoding="utf-8")))
            for n in notes:
                print("   " + n)
            print("   fixed; duplicates left: %d (backup %s)" % (len(left), os.path.basename(p) + ".bak_dedupe"))
    print("%s: %d duplicate room id(s) in %d project(s) checked" % (a.cmd, total, len(paths)))
    return 1 if (a.cmd == "check" and total) else 0


if __name__ == "__main__":
    sys.exit(main())
