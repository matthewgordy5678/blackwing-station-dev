r"""budget_heatmap.py - per-area ENTITY LOAD of a Map Maker project (12-01): where on the map the BO7 entity budget runs
out, as a grid + a green / yellow / red heat map PNG with the worst spots listed.

Model (the same numbers map_import / lookalike use, read from them, not copied):
  fixed for the whole match   host base   map_import.host_base (measured value from data\maps\host_measured.json when higher)
                              machines    map_import.machine_models (perk / box / PaP models; wall-buys have none)
                              props       map_import.plan_props (import stand-ins that fit; harvest_pack: budget.visible);
                                          0 when the look-alike is on (it takes the stand-in props over: lookalike.TAKE_PROPS)
  streamed near the player    tiles       collision tiles of every room whose box is within the stream radius of the spot
                                          (map_import.stream_radius, 600; the look-alike sets it to its collrad, 300)
                              look-alike  pieces of the look-alike plan units in range (walls / landmarks 300, props 150),
                                          capped at the mode's slice (lookalike.budget_for)
  limits   hard cap 820 (crash risk), work cap = cap - 80 = 740 (the loader only builds a room when it fits under this),
           zombie margin 40 (map_import.WORK_MARGIN - 80): green <= 700, yellow <= 740, red above.
Each grid cell (default 128 units) inside a room is scored for a player standing on that room's floor; "held" is the
same with radius + 800 (rooms stream out only that far away), i.e. the worst case after walking around.

API
  compute(project, cell=128, lookalike="auto", plan=None)   -> result dict (cells, fixed, worst, limits, ...)
  render_png(result, path, panels=6)                         -> path (heat map panels per cluster + worst list)
  py -3.12 budget_heatmap.py <project.json|map key> [...] [--out DIR] [--cell 128] [--no-lookalike]
"""
import argparse
import contextlib
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import map_maker_core as M  # noqa: E402

HOLD_EXTRA = 800.0          # bo3_room_to_bo7_geo loader: a room streams out beyond radius + 800
LOOK_RADIUS = 300.0         # visible_walls / lookalike template: bw_vis/bw_look_<key>_radius default
GREEN, YELLOW, RED, DARK = (60, 190, 90), (240, 200, 50), (225, 60, 50), (150, 20, 120)


def _mi():
    import map_import as MI   # heavy: imported on first use
    return MI


def _load(project):
    if isinstance(project, dict):
        return project, None
    p = project
    if not os.path.isfile(p):
        p = os.path.join(M.MAPS_DIR, project + ".json")
    return M.load_project(p), p


def _quiet(fn, *a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        v = fn(*a)
    return v, [ln.strip() for ln in buf.getvalue().splitlines() if ln.strip()]


def tile_counts(proj, path=None, plan=None):
    """room id -> collision tiles. Uses the saved <map>_plan.json when it is newer than the project, else derive_plan."""
    if plan is None and path:
        pp = os.path.join(M.MAPS_DIR, proj["map"] + "_plan.json")
        if os.path.isfile(pp) and os.path.getmtime(pp) >= os.path.getmtime(path):
            plan = M.load_json(pp)
    if plan is None:
        plan = M.derive_plan(proj)[0]
    out = {}
    for r in plan["rooms"]:
        out[r["room"]] = out.get(r["room"], 0) + len(r.get("tiles") or [])
    return out


def _look_plan(proj, lookalike):
    if lookalike in (None, False, "off"):
        return None
    if isinstance(lookalike, dict):
        return lookalike
    p = lookalike if isinstance(lookalike, str) and os.path.isfile(lookalike) else \
        os.path.join(M.MAPS_DIR, proj["map"] + "_lookalike_plan.json")
    return M.load_json(p) if os.path.isfile(p) else None


def _box_dist(px, py, pz, b, zpad=0.0):
    dx = max(b["x0"] - px, 0.0, px - b["x1"])
    dy = max(b["y0"] - py, 0.0, py - b["y1"])
    z0 = b.get("floor_z", 0.0)
    z1 = b.get("ceiling_z", z0 + M.CAP)
    dz = max(z0 - zpad - pz, 0.0, pz - z1)
    return math.sqrt(dx * dx + dy * dy + dz * dz)


class _Grid:
    """coarse bucket index of rectangles for 'what is within R of this point'"""

    def __init__(self, items, size=1024.0):
        self.s, self.b = size, {}
        for i, (x0, y0, x1, y1) in enumerate(items):
            for gx in range(int(math.floor(x0 / size)), int(math.floor(x1 / size)) + 1):
                for gy in range(int(math.floor(y0 / size)), int(math.floor(y1 / size)) + 1):
                    self.b.setdefault((gx, gy), []).append(i)

    def near(self, x, y, r):
        s, got = self.s, set()
        for gx in range(int(math.floor((x - r) / s)), int(math.floor((x + r) / s)) + 1):
            for gy in range(int(math.floor((y - r) / s)), int(math.floor((y + r) / s)) + 1):
                got.update(self.b.get((gx, gy), ()))
        return got


def compute(project, cell=128.0, lookalike="auto", plan=None):
    proj, path = _load(project)
    MI = _mi()
    notes = []
    bud = proj.get("budget") or {}
    cap = int(bud.get("cap", 820) or 820)
    wcap = cap - 80
    zmargin = MI.WORK_MARGIN - 80
    base, n = _quiet(MI.host_base, proj)
    machines, n2 = _quiet(MI.machine_models, proj)
    importish = proj.get("builder") != "harvest_pack"
    if importish:
        props, n3 = _quiet(MI.plan_props, proj)
    else:
        props, n3 = int(bud.get("visible", 0) or 0), []
    radius, n4 = _quiet(MI.stream_radius, proj)
    notes += sorted(set(t for t in n + n2 + n3 + n4 if "WARNING" in t))[:4]   # map_import chatter (perk notes) dropped
    lp = _look_plan(proj, lookalike)
    look = None
    if lp:
        lb = lp.get("budget") or {}
        look = {"slice": int(lb.get("slice", 110)), "collrad": int(lb.get("collrad", 0) or 0),
                "prop_radius": 150.0, "radius": LOOK_RADIUS, "units": lp.get("units") or [], "pieces": lp.get("pieces")}
        if look["collrad"] >= 128:
            radius = look["collrad"]
        props_taken = props
        props = 0
        notes.append("look-alike plan on (%d pieces, slice %d): stand-in props (%d) taken over, collision radius %d"
                     % (look["pieces"] or 0, look["slice"], props_taken, radius))
    tiles = tile_counts(proj, path, plan)
    rooms = proj["rooms"]
    fixed = base + machines + props
    rects = [(r["bounds"]["x0"], r["bounds"]["y0"], r["bounds"]["x1"], r["bounds"]["y1"]) for r in rooms]
    rg = _Grid(rects)
    ug = _Grid([(u["cx"] - u.get("hx", 0), u["cy"] - u.get("hy", 0), u["cx"] + u.get("hx", 0), u["cy"] + u.get("hy", 0))
                for u in look["units"]]) if look else None
    hold = radius + HOLD_EXTRA
    cells = {}
    for ri, r in enumerate(rooms):
        b = r["bounds"]
        fz = float(b.get("floor_z", 0.0))
        pz = fz + 60.0
        for gx in range(int(math.floor(b["x0"] / cell)), int(math.ceil(b["x1"] / cell))):
            for gy in range(int(math.floor(b["y0"] / cell)), int(math.ceil(b["y1"] / cell))):
                x, y = (gx + 0.5) * cell, (gy + 0.5) * cell
                if not (b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"]):
                    x, y = min(max(x, b["x0"]), b["x1"]), min(max(y, b["y0"]), b["y1"])
                t_in, t_hold, near = 0, 0, []
                for j in rg.near(x, y, hold):
                    d = _box_dist(x, y, pz, rooms[j]["bounds"], 64.0)
                    tj = tiles.get(rooms[j]["id"], 0)
                    if d <= radius:
                        t_in += tj
                        near.append((tj, rooms[j]["id"]))
                    if d <= hold:
                        t_hold += tj
                lk = 0
                if look:
                    for ui in ug.near(x, y, look["radius"]):
                        u = look["units"][ui]
                        if abs(float(u.get("floor", fz)) - fz) > 200:
                            continue
                        d = math.hypot(max(abs(x - u["cx"]) - u.get("hx", 0), 0.0), max(abs(y - u["cy"]) - u.get("hy", 0), 0.0))
                        if d <= (look["prop_radius"] if u.get("tier") == 1 else look["radius"]):
                            lk += int(u.get("count", 0))
                    lk = min(lk, look["slice"])
                live = fixed + t_in + lk
                k = (gx, gy)
                old = cells.get(k)
                if old is None or live > old["live"]:
                    near.sort(reverse=True)
                    cells[k] = {"x": round(x, 1), "y": round(y, 1), "z": fz, "room": r["id"], "live": live,
                                "held": fixed + t_hold + lk, "tiles": t_in, "look": lk, "rooms_in": len(near),
                                "top": ["%s %d" % (rid, t) for t, rid in near[:4]]}
    lim_g = wcap - zmargin

    def level(v):
        return "green" if v <= lim_g else "yellow" if v <= wcap else "red"
    per_room = {}
    for c in cells.values():
        c["level"] = level(c["live"])
        if c["room"] not in per_room or c["live"] > per_room[c["room"]]["live"]:
            per_room[c["room"]] = c
    names = {r["id"]: r.get("name", "") for r in rooms}
    worst = []
    for c in sorted(per_room.values(), key=lambda c: (-c["live"], -c["held"])):
        # one entry per hot spot: skip rooms whose worst cell sits within half a stream radius of a listed one
        if any(math.hypot(c["x"] - w["x"], c["y"] - w["y"]) < radius / 2.0 and abs(c["z"] - w["z"]) < 200 for w in worst):
            continue
        worst.append(dict(c, name=names.get(c["room"], "")))
        if len(worst) >= 15:
            break
    big = [(rid, t) for rid, t in tiles.items() if fixed + t > wcap]
    if big:
        notes.append("%d room(s) alone exceed the work cap next to the fixed load (never stream in): %s" % (
            len(big), ", ".join("%s %d" % kv for kv in sorted(big, key=lambda kv: -kv[1])[:6])))
    cnt = {"green": 0, "yellow": 0, "red": 0}
    for c in cells.values():
        cnt[c["level"]] += 1
    return {"map": proj["map"], "title": proj.get("title", proj["map"]), "host": proj.get("bo7map"), "cell": cell,
            "radius": radius, "held_radius": hold, "fixed": {"host": base, "machines": machines, "props": props, "total": fixed},
            "limits": {"hard_cap": cap, "work_cap": wcap, "zombie_margin": zmargin, "green_max": lim_g},
            "lookalike": ({k: v for k, v in look.items() if k != "units"} if look else None),
            "total_tiles": sum(tiles.values()), "max_room_tiles": max(tiles.values() or [0]),
            "cells": cells, "counts": cnt, "worst": worst, "peak": worst[0]["live"] if worst else fixed, "notes": notes,
            "rooms": [{"id": r["id"], "bounds": r["bounds"], "level": r.get("level", 0)} for r in rooms]}


def _colour(v, lim):
    if v > lim["hard_cap"]:
        return DARK
    if v > lim["work_cap"]:
        return RED
    if v > lim["green_max"]:
        return YELLOW
    t = max(0.0, min(1.0, (v - lim["green_max"] * 0.6) / (lim["green_max"] * 0.4)))   # light -> deep green
    return tuple(int(a + (b - a) * t) for a, b in zip((40, 120, 70), GREEN))


def render_png(res, path, panels=6, px=420):
    """heat map: one panel per room cluster (the worst clusters first), legend + the worst spots on the right"""
    from PIL import Image, ImageDraw
    import minimap_build as MB          # clusters() + _font(): the same sheet grouping the minimap uses
    rooms = res["rooms"]
    rects = [(r["bounds"]["x0"], r["bounds"]["y0"], r["bounds"]["x1"], r["bounds"]["y1"]) for r in rooms]
    groups = MB.clusters(rects) if rects else []
    by_room = {}
    for c in res["cells"].values():
        by_room.setdefault(c["room"], []).append(c)
    rid_idx = {r["id"]: i for i, r in enumerate(rooms)}
    gpeak = []
    for g in groups:
        ids = {rooms[i]["id"] for i in g}
        pk = max([c["live"] for i in ids for c in by_room.get(i, [])] or [0])
        gpeak.append((pk, len(g), g))
    gpeak.sort(key=lambda t: (-t[0], -t[1]))
    gpeak = gpeak[:panels]
    cols = min(3, max(1, len(gpeak)))
    rows = max(1, (len(gpeak) + cols - 1) // cols)
    side = 470
    W, H = cols * px + side, max(rows * px + 40, 640)
    img = Image.new("RGB", (W, H), (14, 17, 26))
    d = ImageDraw.Draw(img, "RGBA")
    f, fb, fs = MB._font(13), MB._font(16), MB._font(11)
    lim = res["limits"]
    cs = res["cell"]
    worst_ids = [w["room"] for w in res["worst"][:8]]
    for n, (pk, _cnt, g) in enumerate(gpeak):
        ox, oy = (n % cols) * px, 40 + (n // cols) * px
        x0 = min(rects[i][0] for i in g) - 128
        y0 = min(rects[i][1] for i in g) - 128
        x1 = max(rects[i][2] for i in g) + 128
        y1 = max(rects[i][3] for i in g) + 128
        ext = max(x1 - x0, y1 - y0)
        s = (px - 16) / ext
        mx, my = ox + 8 + (ext - (x1 - x0)) * s / 2, oy + 8 + (ext - (y1 - y0)) * s / 2

        def P(x, y):
            return (mx + (x - x0) * s, my + (y1 - y) * s)
        d.rectangle([ox + 2, oy + 2, ox + px - 2, oy + px - 2], outline=(60, 70, 90), width=1)
        for i in g:
            b = rooms[i]["bounds"]
            d.rectangle([P(b["x0"], b["y1"]), P(b["x1"], b["y0"])], fill=(34, 40, 56))
        for i in g:
            for c in by_room.get(rooms[i]["id"], []):
                a = P(c["x"] - cs / 2, c["y"] + cs / 2)
                e = P(c["x"] + cs / 2, c["y"] - cs / 2)
                d.rectangle([a, (max(e[0] - 1, a[0]), max(e[1] - 1, a[1]))], fill=_colour(c["live"], lim) + (235,))
        for i in g:
            b = rooms[i]["bounds"]
            d.rectangle([P(b["x0"], b["y1"]), P(b["x1"], b["y0"])], outline=(200, 210, 230, 120), width=1)
        for k, rid in enumerate(worst_ids):
            if rid in rid_idx and rid_idx[rid] in g:
                w = res["worst"][k]
                p = P(w["x"], w["y"])
                d.ellipse([p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9], outline=(255, 255, 255), width=2)
                d.text((p[0] + 11, p[1]), str(k + 1), font=fb, fill=(255, 255, 255), anchor="lm",
                       stroke_width=2, stroke_fill=(0, 0, 0))
        lv = sorted(set(rooms[i].get("level", 0) for i in g))
        d.text((ox + 8, oy + 6), "%d rooms, L%s  peak %d" % (len(g), ",".join(map(str, lv[:5])) + ("..." if len(lv) > 5 else ""), pk),
               font=fs, fill=(220, 228, 240), stroke_width=1, stroke_fill=(0, 0, 0))
    fx = res["fixed"]
    d.text((10, 10), "ENTITY LOAD  %s  on %s   peak %d / work cap %d / hard cap %d" % (
        res["title"].replace(" (per-level host fit)", "")[:48], res["host"], res["peak"], lim["work_cap"], lim["hard_cap"]), font=fb, fill=(235, 240, 250))
    sx, y = cols * px + 14, 44
    lines = ["fixed: host %d + machines %d + props %d = %d" % (fx["host"], fx["machines"], fx["props"], fx["total"]),
             "stream radius %d (held %d), cell %d" % (res["radius"], res["held_radius"], cs),
             "tiles %d total, biggest room %d" % (res["total_tiles"], res["max_room_tiles"])]
    if res["lookalike"]:
        lines.append("look-alike: %s pieces, slice %d" % (res["lookalike"]["pieces"], res["lookalike"]["slice"]))
    for t in lines:
        d.text((sx, y), t, font=f, fill=(200, 210, 225))
        y += 18
    y += 4
    for col, txt in ((GREEN, "<= %d  ok (room + zombies fit)" % lim["green_max"]),
                     (YELLOW, "<= %d  tight (zombie margin eaten)" % lim["work_cap"]),
                     (RED, "> %d  rooms wait / never build" % lim["work_cap"]),
                     (DARK, "> %d  over the hard cap" % lim["hard_cap"])):
        d.rectangle([sx, y, sx + 14, y + 12], fill=col)
        d.text((sx + 20, y + 6), txt, font=f, fill=(220, 228, 240), anchor="lm")
        y += 18
    c = res["counts"]
    d.text((sx, y + 2), "cells: green %d, yellow %d, red %d" % (c["green"], c["yellow"], c["red"]), font=f, fill=(220, 228, 240))
    y += 30
    d.text((sx, y), "WORST SPOTS (live = fixed + tiles + look-alike)", font=fb, fill=(255, 255, 255))
    y += 22
    for k, w in enumerate(res["worst"][:12]):
        d.rectangle([sx, y + 2, sx + 10, y + 12], fill=_colour(w["live"], lim))
        d.text((sx + 16, y), "%2d %-8s %-16s %d (held %d)" % (k + 1, w["room"][:8], w["name"][:16], w["live"], w["held"]),
               font=f, fill=(230, 235, 245))
        y += 16
        d.text((sx + 34, y), "tiles %d in %d rooms: %s" % (w["tiles"], w["rooms_in"], ", ".join(w["top"][:3])),
               font=fs, fill=(160, 170, 190))
        y += 17
        if y > H - 30:
            break
    for t in res["notes"][-3:]:
        if y > H - 18:
            break
        d.text((sx, y + 4), t[:70], font=fs, fill=(240, 190, 120))
        y += 15
    img.save(path, optimize=True)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description="entity load heat map of a Map Maker project")
    ap.add_argument("projects", nargs="+")
    ap.add_argument("--out", default=os.path.join(M.MAPS_DIR, "previews"))
    ap.add_argument("--cell", type=float, default=128.0)
    ap.add_argument("--no-lookalike", action="store_true")
    o = ap.parse_args(argv)
    os.makedirs(o.out, exist_ok=True)
    for p in o.projects:
        r = compute(p, o.cell, None if o.no_lookalike else "auto")
        png = render_png(r, os.path.join(o.out, r["map"] + "_budget_heat.png"))
        print("%s: peak %d (work cap %d), fixed %d, cells %s -> %s" % (r["map"], r["peak"], r["limits"]["work_cap"],
                                                                      r["fixed"]["total"], r["counts"], png))
        for k, w in enumerate(r["worst"][:5]):
            print("  %d. %s %s live %d held %d tiles %d (%s)" % (k + 1, w["room"], w["name"], w["live"], w["held"],
                                                                  w["tiles"], ", ".join(w["top"])))
        for t in r["notes"]:
            print("  note: " + t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
