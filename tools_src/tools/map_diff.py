r"""map_diff.py - what changed between two Map Maker projects (two saves, a copy, a _spawns / _navfit variant ...).

diff(old, new, tol=1.0) -> {
    "old", "new", "summary": {category: {"added", "removed", "moved", "changed", "renamed", "same"}},
    "<category>": {"added": [ids], "removed": [ids], "moved": [{"id", "from", "to", "dist"}],
                   "changed": [{"id", "fields": {field: [old, new]}}], "renamed": [{"old", "new"}]},
    "header": {field: [old, new]}   (anchor_bo3 / anchor_bo7 / yaw / bo7map / budget / title / map ...),
    "rooms_budget": {room: {"old": {cat: n}, "new": {cat: n}, "delta": {cat: d}, "entities": [old, new, delta]}}}
categories: rooms, walls, doors, zombie_spawns, player_spawns, props, buys, perks, pads.
Matching is by id; a removed + added pair at the same spot (within tol) is reported as "renamed", not as two changes.

render_diff_png(old, new, out_png=None, result=None, level=None, size=1400) -> png path: top-down picture,
green = added, red = removed, yellow = moved (old -> new line) / changed, grey = unchanged.
old / new are paths or project dicts.

CLI: py -3.12 map_diff.py OLD.json NEW.json [--png out.png] [--json out.json] [--tol 1] [--level N] [--all]
"""
import argparse
import json
import math
import os
import sys

CATS = ("rooms", "walls", "doors", "zombie_spawns", "player_spawns", "props", "buys", "perks", "pads", "relic_spots")
HEADER = ("map", "title", "bo7map", "bo7_title", "anchor_bo3", "anchor_bo7", "yaw", "budget", "anchor_note", "builder",
          "base_plan")
# entity-costing categories counted per room for the budget deltas
ENT_CATS = ("walls", "props", "buys", "perks", "doors")
IGNORE = {"id"}


def _load(p):
    if isinstance(p, dict):
        return p
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def pos_of(cat, e):
    """a representative xyz for moved / drawn"""
    if cat == "rooms":
        b = e.get("bounds") or {}
        return [(b.get("x0", 0) + b.get("x1", 0)) / 2, (b.get("y0", 0) + b.get("y1", 0)) / 2, b.get("floor_z", 0)]
    if cat == "walls":
        return e.get("center")
    if cat == "doors":
        return (e.get("trigger") or {}).get("center")
    if cat == "pads":
        return e.get("a")
    return e.get("pos")


def _pos_field(cat):
    return {"rooms": None, "walls": "center", "doors": None, "pads": "a"}.get(cat, "pos")


def _dist(a, b):
    if a is None or b is None:
        return float("inf")
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def _same(a, b, tol):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) <= tol
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k], tol) for k in a)
    return a == b


def _room_of(cat, e, proj):
    if cat == "doors":
        o = e.get("opens") or []
        return o[0] if o else None
    if cat == "rooms":
        return e.get("id")
    return e.get("room")


def diff_cat(cat, old, new, tol=1.0):
    oi = {e.get("id", "#%d" % i): e for i, e in enumerate(old)}
    ni = {e.get("id", "#%d" % i): e for i, e in enumerate(new)}
    res = {"added": [], "removed": [], "moved": [], "changed": [], "renamed": [], "same": 0}
    pf = _pos_field(cat)
    for k, a in oi.items():
        b = ni.get(k)
        if b is None:
            res["removed"].append(k)
            continue
        pa, pb = pos_of(cat, a), pos_of(cat, b)
        d = _dist(pa, pb) if pa is not None and pb is not None else 0.0
        fields = {}
        for f in sorted(set(a) | set(b)):
            if f in IGNORE or f == pf:
                continue
            if not _same(a.get(f), b.get(f), tol):
                fields[f] = [a.get(f), b.get(f)]
        moved = d > tol
        if cat in ("rooms", "doors"):          # their position lives inside bounds / trigger
            moved = moved and any(f in fields for f in ("bounds", "trigger"))
        if moved:
            res["moved"].append({"id": k, "from": pa, "to": pb, "dist": round(d, 2)})
            fields.pop("bounds" if cat == "rooms" else "trigger" if cat == "doors" else "", None)
        if fields:
            res["changed"].append({"id": k, "fields": fields})
        if not moved and not fields:
            res["same"] += 1
    res["added"] = [k for k in ni if k not in oi]
    # renamed: a removed + added pair at the same spot
    if res["added"] and res["removed"]:
        grid = {}
        for k in res["added"]:
            p = pos_of(cat, ni[k])
            if p is not None:
                grid.setdefault(tuple(round(float(v) / max(tol, 0.01)) for v in p), []).append(k)
        ren = []
        for k in list(res["removed"]):
            p = pos_of(cat, oi[k])
            if p is None:
                continue
            key = tuple(round(float(v) / max(tol, 0.01)) for v in p)
            if grid.get(key):
                n = grid[key].pop(0)
                ren.append({"old": k, "new": n})
        if ren:
            gone = {r["old"] for r in ren}
            came = {r["new"] for r in ren}
            res["removed"] = [k for k in res["removed"] if k not in gone]
            res["added"] = [k for k in res["added"] if k not in came]
            res["renamed"] = ren
    return res


def _counts(proj):
    out = {}
    for cat in CATS:
        if cat in ("rooms", "pads"):
            continue
        for e in proj.get(cat, []) or []:
            r = _room_of(cat, e, proj) or "(none)"
            out.setdefault(r, {}).setdefault(cat, 0)
            out[r][cat] += 1
    return out


def diff(old_path, new_path, tol=1.0):
    old, new = _load(old_path), _load(new_path)
    res = {"old": old_path if isinstance(old_path, str) else old.get("map"),
           "new": new_path if isinstance(new_path, str) else new.get("map"), "tol": tol, "summary": {}}
    for cat in CATS:
        r = diff_cat(cat, old.get(cat) or [], new.get(cat) or [], tol)
        res[cat] = r
        res["summary"][cat] = {k: (v if isinstance(v, int) else len(v)) for k, v in r.items()}
    hdr = {}
    for f in HEADER:
        if not _same(old.get(f), new.get(f), 0.0):
            hdr[f] = [old.get(f), new.get(f)]
    res["header"] = hdr
    co, cn = _counts(old), _counts(new)
    rb = {}
    for room in sorted(set(co) | set(cn)):
        a, b = co.get(room, {}), cn.get(room, {})
        delta = {c: b.get(c, 0) - a.get(c, 0) for c in sorted(set(a) | set(b)) if b.get(c, 0) != a.get(c, 0)}
        ea = sum(a.get(c, 0) for c in ENT_CATS)
        eb = sum(b.get(c, 0) for c in ENT_CATS)
        if delta:
            rb[room] = {"old": a, "new": b, "delta": delta, "entities": [ea, eb, eb - ea]}
    res["rooms_budget"] = rb
    res["total_changes"] = sum(s["added"] + s["removed"] + s["moved"] + s["changed"] for s in res["summary"].values()) \
        + len(hdr)
    return res


def report(res, log=print, limit=12):
    log("MAP DIFF  %s  ->  %s   (tol %s)" % (res["old"], res["new"], res["tol"]))
    if res["header"]:
        log("header:")
        for f, (a, b) in res["header"].items():
            log("  %-12s %s -> %s" % (f, json.dumps(a)[:90], json.dumps(b)[:90]))
    log("%-14s %6s %6s %6s %6s %6s %6s" % ("category", "added", "remov", "moved", "chang", "renam", "same"))
    for cat, s in res["summary"].items():
        log("%-14s %6d %6d %6d %6d %6d %6d" % (cat, s["added"], s["removed"], s["moved"], s["changed"], s["renamed"],
                                               s["same"]))
    for cat in CATS:
        r = res[cat]
        for k in ("added", "removed"):
            if r[k]:
                log("  %s %s: %s%s" % (cat, k, ", ".join(map(str, r[k][:limit])), " ..." if len(r[k]) > limit else ""))
        for m in r["moved"][:limit]:
            log("  %s moved %s by %.1f" % (cat, m["id"], m["dist"]))
        for c in r["changed"][:limit]:
            log("  %s changed %s: %s" % (cat, c["id"], ", ".join("%s %s -> %s" % (f, json.dumps(a)[:40], json.dumps(b)[:40])
                                                                for f, (a, b) in c["fields"].items())))
    if res["rooms_budget"]:
        log("per-room budget deltas (entities = walls + props + buys + perks + doors):")
        for room, v in list(res["rooms_budget"].items())[:40]:
            log("  %-16s %s   entities %d -> %d (%+d)" % (room, " ".join("%s %+d" % kv for kv in v["delta"].items()),
                                                         *v["entities"]))
    log("total changes: %d" % res["total_changes"])


def default_png(new_path):
    base = new_path if isinstance(new_path, str) else "map_diff.json"
    return os.path.splitext(base)[0] + "_diff.png"


def render_diff_png(old_path, new_path, out_png=None, result=None, level=None, size=1400):
    """top-down diff picture -> png path. level: only rooms / things on that room level (None = all)"""
    from PIL import Image, ImageDraw
    old, new = _load(old_path), _load(new_path)
    res = result or diff(old, new)
    lv_rooms = None
    if level is not None:
        lv_rooms = {r["id"] for p in (old, new) for r in p.get("rooms", []) if r.get("level", 0) == level}

    def keep(e, cat, proj):
        if lv_rooms is None:
            return True
        return _room_of(cat, e, proj) in lv_rooms
    xs, ys = [], []
    for p in (old, new):
        for r in p.get("rooms", []):
            if lv_rooms is None or r["id"] in lv_rooms:
                b = r["bounds"]
                xs += [b["x0"], b["x1"]]
                ys += [b["y0"], b["y1"]]
    if not xs:
        xs, ys = [0, 1], [0, 1]
    x0, x1, y0, y1 = min(xs) - 128, max(xs) + 128, min(ys) - 128, max(ys) + 128
    s = (size - 20) / max(x1 - x0, y1 - y0)
    W, H = int((x1 - x0) * s) + 20, int((y1 - y0) * s) + 90
    im = Image.new("RGB", (max(W, 700), H), (24, 26, 30))
    d = ImageDraw.Draw(im)

    def tp(x, y):
        return (10 + (x - x0) * s, 10 + (y1 - y) * s)
    GREY, DIM = (90, 96, 108), (60, 64, 72)
    GREEN, RED, YEL, ORG = (70, 220, 90), (235, 70, 60), (240, 215, 60), (240, 160, 50)

    def ids(cat, k):
        return set(res[cat][k]) if k in ("added", "removed") else {m["id"] for m in res[cat][k]}

    def wall_poly(w):
        c, h, yw = w["center"], w["half"], math.radians(float(w.get("yaw", 0) or 0))
        cy, sy = math.cos(yw), math.sin(yw)
        return [tp(c[0] + lx * h[0] * cy - ly * h[1] * sy, c[1] + lx * h[0] * sy + ly * h[1] * cy)
                for lx, ly in ((-1, -1), (1, -1), (1, 1), (-1, 1))]

    # rooms
    ra, rr, rm, rc = ids("rooms", "added"), ids("rooms", "removed"), ids("rooms", "moved"), ids("rooms", "changed")
    for r in old.get("rooms", []):
        if r["id"] in rr | rm and keep(r, "rooms", old):
            b = r["bounds"]
            d.rectangle([tp(b["x0"], b["y1"]), tp(b["x1"], b["y0"])], outline=RED, width=2)
    for r in new.get("rooms", []):
        if not keep(r, "rooms", new):
            continue
        b = r["bounds"]
        col = GREEN if r["id"] in ra else YEL if r["id"] in rm | rc else DIM
        d.rectangle([tp(b["x0"], b["y1"]), tp(b["x1"], b["y0"])], outline=col, width=2 if col != DIM else 1)
    # walls
    wa, wr, wm, wc = ids("walls", "added"), ids("walls", "removed"), ids("walls", "moved"), ids("walls", "changed")
    for w in new.get("walls", []):
        if keep(w, "walls", new) and w["id"] not in wa | wm | wc:
            d.polygon(wall_poly(w), fill=GREY)
    for w in old.get("walls", []):
        if keep(w, "walls", old) and w["id"] in wr | wm:
            d.polygon(wall_poly(w), outline=RED)
    for w in new.get("walls", []):
        if keep(w, "walls", new) and w["id"] in wa | wm | wc:
            d.polygon(wall_poly(w), fill=GREEN if w["id"] in wa else YEL)
    # points: spawns, props, buys, perks, doors, pads
    old_by = {cat: {e.get("id"): e for e in old.get(cat, []) or []} for cat in CATS}
    for cat, rad in (("doors", 7), ("props", 4), ("buys", 5), ("perks", 5), ("zombie_spawns", 3), ("player_spawns", 4),
                     ("pads", 5)):
        a, rv, mv, ch = ids(cat, "added"), ids(cat, "removed"), ids(cat, "moved"), ids(cat, "changed")
        for e in old.get(cat, []) or []:
            if e.get("id") in rv and keep(e, cat, old) and pos_of(cat, e):
                x, y = tp(*pos_of(cat, e)[:2])
                d.line([x - rad, y - rad, x + rad, y + rad], fill=RED, width=2)
                d.line([x - rad, y + rad, x + rad, y - rad], fill=RED, width=2)
        for e in new.get(cat, []) or []:
            p = pos_of(cat, e)
            if not p or not keep(e, cat, new):
                continue
            x, y = tp(*p[:2])
            k = e.get("id")
            if k in a:
                d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=GREEN)
            elif k in mv:
                op = pos_of(cat, old_by[cat].get(k) or {})
                if op:
                    d.line([tp(*op[:2]), (x, y)], fill=YEL, width=2)
                d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=YEL)
            elif k in ch:
                d.ellipse([x - rad, y - rad, x + rad, y + rad], outline=ORG, width=2)
            else:
                d.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=GREY)
    ty = H - 74
    sm = res["summary"]
    d.text((10, ty), "MAP DIFF  %s  ->  %s%s" % (os.path.basename(str(res["old"])), os.path.basename(str(res["new"])),
                                                 "   level %s" % level if level is not None else ""), fill=(235, 235, 235))
    d.text((10, ty + 18), "  ".join("%s +%d -%d ~%d *%d" % (c, v["added"], v["removed"], v["moved"], v["changed"])
                                    for c, v in sm.items() if v["added"] or v["removed"] or v["moved"] or v["changed"])
           or "no entity changes", fill=(200, 200, 200))
    hd = ", ".join(res["header"]) or "none"
    d.text((10, ty + 36), "header changes: %s" % hd[:160], fill=(200, 200, 200))
    xx = 10
    for lab, col in (("added", GREEN), ("removed", RED), ("moved", YEL), ("changed", ORG), ("unchanged", GREY)):
        d.rectangle([xx, ty + 56, xx + 10, ty + 66], fill=col)
        d.text((xx + 14, ty + 55), lab, fill=(210, 210, 210))
        xx += 24 + 7 * len(lab) + 14
    out = out_png or default_png(new_path)
    im.save(out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Diff two Map Maker projects")
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--png", help="write the top-down diff picture here (default: <new>_diff.png with --png-default)")
    ap.add_argument("--png-default", action="store_true")
    ap.add_argument("--json", help="write the full diff dict here")
    ap.add_argument("--tol", type=float, default=1.0)
    ap.add_argument("--level", type=int)
    ap.add_argument("--all", action="store_true", help="list every id, not the first 12")
    a = ap.parse_args(argv)
    res = diff(a.old, a.new, a.tol)
    report(res, limit=10 ** 9 if a.all else 12)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
        print("json %s" % a.json)
    if a.png or a.png_default:
        print("png %s" % render_diff_png(a.old, a.new, a.png, res, a.level))
    return 0 if res["total_changes"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
