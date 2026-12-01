"""minimap_build.py - in-game minimap pictures for imported map projects (BO7 Kronos, Blackwing Station).

Each imported map project (data\\maps\\imp_*.json, not *_plan.json) -> clean 2D floor plan PNG(s) for the
blackwing_minimap UI mod, plus the transform that puts the player's dot on them.

  py -3.12 minimap_build.py build [key ...] [--out DIR]     pictures + data (default: the 9 packs of the live bundle)
  py -3.12 minimap_build.py build --v2 [key ...]            v2 (12-01): + room names, no-navmesh rooms hatched (nav_survey
                                                            data), bw_mm_legend.png, Lua room table -> staging
                                                            blackwing_minimap_v2 (its main Lua is hand-written there)
  py -3.12 minimap_build.py patch-bundle [--src DIR] [--out DIR]
                                                            copy a BUILT import bundle and add the minimap thread to
                                                            every pack (same text map_import.py now generates), then
                                                            compile + GetZero check each part
  py -3.12 minimap_build.py check-lua [DIR]                 Lua 5.1 syntax check (lupa) of DIR\\lua\\*.lua

What the picture shows: rooms filled per level (one colour per level), walls as light bars, doors (orange bar + price),
perks (cyan dots), mystery box (yellow square), Pack-a-Punch (purple diamond), wall-buys (small orange dots), teleport
pads (magenta rings + the level they lead to), player spawns (green), north arrow.

Frames. A project point p (BO3 frame) becomes BO7 world  w = anchor_bo7 + R(yaw) * (p - anchor_bo3)  (yaw = map yaw,
0 for every pack so far; the per-level host fit already moved each level's rooms inside the project file). The minimap
works in the OFFSET frame d = p - anchor_bo3: the pack GSC writes the player's d (anchor + yaw dvar overrides taken
out), so the pictures never depend on where the anchor landed. Pixel: u = (dx - x0) * s, v = (y1 - dy) * s.

Levels of an imported map sit far apart on the host (each level on its own navmesh patch), so one map can need
several pictures ("sheets"): rooms closer than CLUSTER_GAP are one sheet; the Lua picks the sheet under the player.

Needs Pillow (Python 3.12 of bw_paths: py -3.12). Treyarch-map pictures (Giant, Kino, Origins) stay local.
"""
import argparse
import json
import math
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MAPS_DIR = os.path.join(ROOT, "data", "maps")
KRONOS = r"C:\BO7 Kronos\cod25\kronos"
LIVE_BUNDLE = os.path.join(KRONOS, "mods", "blackwing_import_maps_v4_tour")
STAGE = r"D:\zm_bo7_staging\minimap"
MOD_NAME = "blackwing_minimap"

LIVE_KEYS = ["imp_harvest_lf_v2", "imp_harvest_castle", "imp_mustafar_m_lf_v2", "imp_naboo_temple_v2",
             "imp_tantive_lf_v2", "imp_blackwing_ashes_v2", "imp_giant_fb_lf", "imp_giant_farm", "imp_giant_kowa_v2"]
TREYARCH = ("giant", "kino", "origins")      # pictures of these stay local (not for sharing)

CLUSTER_GAP = 1500.0     # rooms closer than this (units) share one picture
PAD = 320.0              # border around a sheet (units)
BIG_EXT = 6000.0         # sheets wider than this get a 1024 picture, else 512
SS = 2                   # supersampling (drawn at SS x, then shrunk = smooth edges)

LEVEL_COLOURS = [(64, 140, 220), (70, 180, 120), (210, 150, 60), (170, 90, 200), (200, 80, 90), (60, 180, 190),
                 (180, 180, 70), (120, 120, 220), (220, 110, 160), (110, 200, 80)]
BG = (10, 14, 24, 232)
FRAME = (120, 150, 190, 255)
WALL = (225, 232, 240, 235)
DOOR = (255, 140, 30, 255)
PERK = (70, 220, 255, 255)
BOX = (255, 214, 60, 255)
PAP = (190, 90, 255, 255)
WALLBUY = (255, 170, 90, 255)
PADC = (255, 80, 220, 255)
SPAWN = (90, 255, 120, 255)
NONAV = (255, 70, 60)    # v2: hatch over rooms with no host navmesh (zombies can't path there)

# v2 (build --v2): room names on the pictures, no-navmesh rooms hatched, one legend picture, a room table in the Lua
MOD_NAME_V2 = "blackwing_minimap_v2"
GENERIC_ROOM = re.compile(r"^Level (\d+) zone (\d+)b?$")


def image_name(key, n):
    return "bw_mm_%s_%d" % (key[4:] if key.startswith("imp_") else key, n)


def load(key):
    p = os.path.join(MAPS_DIR, key + ".json")
    with open(p, encoding="utf-8") as f:
        return json.load(f), p


def _font(px):
    from PIL import ImageFont
    for fn in ("arialbd.ttf", "segoeuib.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", fn), px)
        except OSError:
            continue
    return ImageFont.load_default()


# ------------------------------------------------------------------------------------------------ sheets (clusters)
def clusters(rects, gap=CLUSTER_GAP):
    """rects [(x0, y0, x1, y1)] -> lists of indices whose rectangles are within gap of each other (union-find)"""
    n = len(rects)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    order = sorted(range(n), key=lambda i: rects[i][0])
    for a_i, a in enumerate(order):
        ra = rects[a]
        for b in order[a_i + 1:]:
            rb = rects[b]
            if rb[0] - ra[2] > gap:
                break
            dx = max(0.0, rb[0] - ra[2], ra[0] - rb[2])
            dy = max(0.0, rb[1] - ra[3], ra[1] - rb[3])
            if dx <= gap and dy <= gap:
                pa, pb = find(a), find(b)
                if pa != pb:
                    par[pa] = pb
    out = {}
    for i in range(n):
        out.setdefault(find(i), []).append(i)
    return list(out.values())


def build_sheets(proj):
    a3 = proj["anchor_bo3"]
    rooms = proj["rooms"]
    rects = []
    for r in rooms:
        b = r["bounds"]
        rects.append((b["x0"] - a3[0], b["y0"] - a3[1], b["x1"] - a3[0], b["y1"] - a3[1]))
    groups = clusters(rects)
    sheets = []
    for g in groups:
        x0 = min(rects[i][0] for i in g)
        y0 = min(rects[i][1] for i in g)
        x1 = max(rects[i][2] for i in g)
        y1 = max(rects[i][3] for i in g)
        sheets.append({"rooms": sorted(g), "bounds": [x0, y0, x1, y1],
                       "levels": sorted(set(rooms[i].get("level", 0) for i in g)),
                       "area": sum((rects[i][2] - rects[i][0]) * (rects[i][3] - rects[i][1]) for i in g)})

    # start sheet (holds the anchor = offset 0 0) first, then biggest
    def has_start(s):
        b = s["bounds"]
        return b[0] - PAD <= 0 <= b[2] + PAD and b[1] - PAD <= 0 <= b[3] + PAD
    sheets.sort(key=lambda s: (0 if has_start(s) else 1, -s["area"]))
    for n, s in enumerate(sheets):
        b = s["bounds"]
        ext = max(b[2] - b[0], b[3] - b[1]) + 2 * PAD
        cx, cy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        px = 1024 if ext > BIG_EXT else 512
        s.update({"n": n + 1, "ext": ext, "px": px, "scale": px / ext, "x0": cx - ext / 2.0, "y1": cy + ext / 2.0})
    return sheets


# ------------------------------------------------------------------------------------------------ drawing
def draw_sheet(proj, sheet, path, extra=None):
    """extra (v2): {"names": [per room (lua name, map label)], "nonav": set of room indices}"""
    from PIL import Image, ImageDraw
    a3 = proj["anchor_bo3"]
    px = sheet["px"]
    W = px * SS
    s = sheet["scale"] * SS
    x0, y1 = sheet["x0"], sheet["y1"]
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")

    def P(x, y):           # project point (BO3 frame) -> supersampled pixel
        return ((x - a3[0] - x0) * s, (y1 - (y - a3[1])) * s)

    def inside(p, m=0):
        return -m <= p[0] <= W + m and -m <= p[1] <= W + m

    k = SS
    d.rounded_rectangle([1, 1, W - 2, W - 2], radius=14 * k, fill=BG, outline=FRAME, width=2 * k)
    rooms = proj["rooms"]
    lv_of_room = {r["id"]: r.get("level", 0) for r in rooms}
    room_ids = set(rooms[i]["id"] for i in sheet["rooms"])
    # rooms: low levels first, one colour per level
    outlines = []
    for i in sorted(sheet["rooms"], key=lambda i: (rooms[i].get("level", 0), rooms[i]["bounds"]["floor_z"])):
        r = rooms[i]
        b = r["bounds"]
        c = LEVEL_COLOURS[r.get("level", 0) % len(LEVEL_COLOURS)]
        p0, p1 = P(b["x0"], b["y1"]), P(b["x1"], b["y0"])
        fill = tuple(int(BG[j] + (c[j] - BG[j]) * 0.42) for j in range(3)) + (BG[3],)   # opaque mix: same look on any HUD
        d.rectangle([p0[0], p0[1], p1[0], p1[1]], fill=fill)
        outlines.append(([p0[0], p0[1], p1[0], p1[1]], c + (230,)))
    if extra and extra.get("nonav"):    # v2: red hatch over rooms with no host navmesh
        hatch = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hatch)
        step = 7 * k
        for o in range(-W, W, step):
            hd.line([(o, W), (o + W, 0)], fill=NONAV + (150,), width=max(1, int(1.5 * k)))
        mask = Image.new("L", (W, W), 0)
        md = ImageDraw.Draw(mask)
        for i in sheet["rooms"]:
            if i in extra["nonav"]:
                b = rooms[i]["bounds"]
                p0, p1 = P(b["x0"], b["y1"]), P(b["x1"], b["y0"])
                md.rectangle([p0[0], p0[1], p1[0], p1[1]], fill=255)
        img.alpha_composite(Image.composite(hatch, Image.new("RGBA", (W, W), (0, 0, 0, 0)), mask))
        d = ImageDraw.Draw(img, "RGBA")
    for box, c in outlines:             # outlines after all fills: overlapping levels stay readable
        d.rectangle(box, outline=c, width=max(1, k))
    # walls (rotated boxes)
    for w in proj.get("walls", []):
        if w.get("room") not in room_ids:
            continue
        cx, cy = w["center"][0], w["center"][1]
        hx, hy = w["half"][0], w["half"][1]
        yaw = math.radians(float(w.get("yaw", 0) or 0))
        co, si = math.cos(yaw), math.sin(yaw)
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            lx, ly = sx * hx, sy * hy
            pts.append(P(cx + lx * co - ly * si, cy + lx * si + ly * co))
        # keep thin walls visible: at least ~1.5 px wide
        d.polygon(pts, fill=WALL)
        if min(hx, hy) * 2 * s < 1.5 * k:
            d.line(pts + [pts[0]], fill=WALL, width=max(1, k))
    fsmall = _font(int((9 if px == 512 else 12) * k))
    fmid = _font(int((11 if px == 512 else 14) * k))

    def text(xy, t, fill, font):
        d.text(xy, t, font=font, fill=fill, anchor="mm", stroke_width=2 * k, stroke_fill=(0, 0, 0, 230))

    if extra and extra.get("names"):    # v2: one label per room name on this sheet (biggest room with space for it)
        by_lab = {}
        for i in sheet["rooms"]:
            full, lab = extra["names"][i]
            b = rooms[i]["bounds"]
            if lab:     # grouped by the full name: "Z1" of level 0 and "Z1" of level 2 both get a label
                by_lab.setdefault((full, lab), []).append(((b["x1"] - b["x0"]) * (b["y1"] - b["y0"]), i))
        marks = [P(o["pos"][0], o["pos"][1]) for grp in ("perks", "buys", "player_spawns") for o in proj.get(grp, [])]
        marks += [P(dr["trigger"]["center"][0], dr["trigger"]["center"][1]) for dr in proj.get("doors", [])]
        marks += [P(pd[e][0], pd[e][1]) for pd in proj.get("pads", []) for e in ("a", "b")]
        placed = []                         # label boxes already drawn

        def clear(cx, cy, tw, th):          # no icon / door price / pad tag / other label under the label
            m = 9 * k
            bx = (cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2)
            if any(bx[0] - m <= q[0] <= bx[2] + m and bx[1] - m - 8 * k <= q[1] <= bx[3] + m for q in marks):
                return False
            return not any(bx[0] < o[2] + 3 * k and o[0] < bx[2] + 3 * k and bx[1] < o[3] and o[1] < bx[3] for o in placed)
        for (_full, lab), cands in sorted(by_lab.items(), key=lambda kv: -max(a for a, _ in kv[1])):
            words = lab.split(" ")
            lines = [lab]
            if len(words) > 2:      # long names: two lines
                h = (len(words) + 1) // 2
                lines = [" ".join(words[:h]), " ".join(words[h:])]
            done = False
            for _a, i in sorted(cands, reverse=True):
                b = rooms[i]["bounds"]
                p0, p1 = P(b["x0"], b["y1"]), P(b["x1"], b["y0"])
                rw, rh = p1[0] - p0[0], p1[1] - p0[1]
                c = LEVEL_COLOURS[rooms[i].get("level", 0) % len(LEVEL_COLOURS)]
                col = tuple(min(255, int(v * 0.35 + 255 * 0.65)) for v in c) + (255,)
                for size in ((12, 10, 9) if px == 512 else (15, 13, 11)):
                    fnt = _font(int(size * k))
                    tw = max(d.textlength(t, font=fnt) for t in lines)
                    th = size * k * 1.15 * len(lines)
                    if tw > rw * 1.05 or th > rh * 0.9:
                        continue
                    cx, cy = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
                    ys = [cy + fy * (rh - th) / 2 for fy in (0, -0.5, 0.5, -0.9, 0.9)]
                    xs = [cx + fx * max(0, rw - tw) / 2 for fx in (0, -0.6, 0.6)]
                    spot = next(((x_, y_) for y_ in ys for x_ in xs if clear(x_, y_, tw, th)), None)
                    if spot is None:
                        continue        # crowded: smaller font, then the next room of that name, else no label
                    cx, cy = spot
                    for n, t in enumerate(lines):
                        yy = cy + (n - (len(lines) - 1) / 2.0) * size * k * 1.15
                        d.text((cx, yy), t, font=fnt, fill=col, anchor="mm", stroke_width=max(1, int(1.5 * k)),
                               stroke_fill=(0, 0, 0, 220))
                    placed.append((cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2))
                    done = True
                    break
                if done:
                    break

    # doors (+ price)
    for door in proj.get("doors", []):
        opens = door.get("opens") or []
        if not any(o in room_ids for o in opens):
            continue
        t = door["trigger"]
        c, h = t["center"], t["half"]
        p0, p1 = P(c[0] - h[0], c[1] + h[1]), P(c[0] + h[0], c[1] - h[1])
        # draw the door as a bar along its long side
        if (p1[0] - p0[0]) >= (p1[1] - p0[1]):
            m = (p0[1] + p1[1]) / 2
            d.rectangle([p0[0], m - 2 * k, p1[0], m + 2 * k], fill=DOOR)
        else:
            m = (p0[0] + p1[0]) / 2
            d.rectangle([m - 2 * k, p0[1], m + 2 * k, p1[1]], fill=DOOR)
        if door.get("price"):
            cc = P(c[0], c[1])
            text((cc[0], cc[1] - 8 * k), "%d" % int(door["price"]), DOOR, fsmall)
    # pads
    pad_n = 0
    for pd in proj.get("pads", []):
        pad_n += 1
        for end, other in (("a", "b"), ("b", "a")):
            pa = P(pd[end][0], pd[end][1])
            if not inside(pa):
                continue
            r = 5 * k
            d.ellipse([pa[0] - r, pa[1] - r, pa[0] + r, pa[1] + r], outline=PADC, width=2 * k)
            lv = pd.get("level_" + other, 0)
            text((pa[0], pa[1] - 10 * k), "L%d" % lv, PADC, fsmall)
    # machines

    def in_sheet(o):
        rid = o.get("room")
        if rid is not None and rid in lv_of_room:
            return rid in room_ids
        return inside(P(o["pos"][0], o["pos"][1]))
    for b in proj.get("buys", []):
        if not in_sheet(b):
            continue
        p = P(b["pos"][0], b["pos"][1])
        kind = (b.get("kind") or "").lower()
        if "box" in kind:
            r = 6 * k
            d.rectangle([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=BOX, outline=(0, 0, 0, 255), width=k)
            text(p, "?", (20, 20, 20, 255), fsmall)
        elif "pap" in kind or "pack" in kind:
            r = 8 * k
            d.polygon([(p[0], p[1] - r), (p[0] + r, p[1]), (p[0], p[1] + r), (p[0] - r, p[1])], fill=PAP,
                      outline=(0, 0, 0, 255))
            text(p, "P", (255, 255, 255, 255), fsmall)
        else:
            r = 2.5 * k
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=WALLBUY)
    for pk in proj.get("perks", []):
        if not in_sheet(pk):
            continue
        p = P(pk["pos"][0], pk["pos"][1])
        r = 5 * k
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=PERK, outline=(0, 0, 0, 255), width=k)
    for sp in proj.get("player_spawns", []):
        if not in_sheet(sp):
            continue
        p = P(sp["pos"][0], sp["pos"][1])
        r = 4 * k
        d.polygon([(p[0], p[1] - r), (p[0] + r, p[1] + r), (p[0] - r, p[1] + r)], fill=SPAWN)
    # north arrow + level legend
    nx, ny = W - 22 * k, 30 * k
    d.polygon([(nx, ny - 14 * k), (nx + 7 * k, ny + 4 * k), (nx, ny), (nx - 7 * k, ny + 4 * k)], fill=(230, 235, 245, 230))
    text((nx, ny + 14 * k), "N", (230, 235, 245, 255), fmid)
    lx, ly = 12 * k, W - 14 * k
    for lv in sheet["levels"][:8]:
        c = LEVEL_COLOURS[lv % len(LEVEL_COLOURS)]
        d.rectangle([lx, ly - 5 * k, lx + 10 * k, ly + 5 * k], fill=c + (220,))
        d.text((lx + 13 * k, ly), "L%d" % lv, font=fsmall, fill=(220, 228, 240, 255), anchor="lm",
               stroke_width=k, stroke_fill=(0, 0, 0, 220))
        lx += 40 * k
    if len(sheet["levels"]) > 8:
        d.text((lx, ly), "+%d" % (len(sheet["levels"]) - 8), font=fsmall, fill=(220, 228, 240, 255), anchor="lm")
    img = img.resize((px, px), Image.LANCZOS)
    img.save(path, optimize=True)


def make_icons(img_dir):
    """bw_mm_dot (white ring + dot) and bw_mm_arrow (white arrow pointing EAST = +X = yaw 0), 64 x 64; the Lua tints them"""
    from PIL import Image, ImageDraw
    k = 4
    W = 64 * k
    im = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([4 * k, 4 * k, 60 * k, 60 * k], fill=(0, 0, 0, 150))
    d.ellipse([12 * k, 12 * k, 52 * k, 52 * k], fill=(255, 255, 255, 255))
    im.resize((64, 64), Image.LANCZOS).save(os.path.join(img_dir, "bw_mm_dot.png"))
    im = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pts = [(62 * k, 32 * k), (14 * k, 10 * k), (24 * k, 32 * k), (14 * k, 54 * k)]
    d.polygon(pts, fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
    d.line(pts + [pts[0]], fill=(0, 0, 0, 255), width=3 * k)
    im.resize((64, 64), Image.LANCZOS).save(os.path.join(img_dir, "bw_mm_arrow.png"))


def room_names(proj):
    """v2: per room (name the Lua shows, label on the picture). Split rooms ("The Docksb") take their base name;
    generic import names "Level 2 zone 3" -> Lua "Level 2 - Zone 3" (+ " (start)" for the player-start zone),
    picture "Z3" (the fill colour gives the level)."""
    rooms = proj["rooms"]
    real = set(r.get("name", "") for r in rooms)
    start_rooms = set(sp.get("room") for sp in proj.get("player_spawns", []))
    start_zones = set()
    for r in rooms:
        m = GENERIC_ROOM.match(r.get("name", ""))
        if m and r["id"] in start_rooms:
            start_zones.add((m.group(1), m.group(2)))
    out = []
    for r in rooms:
        nm = (r.get("name") or r["id"]).strip()
        m = GENERIC_ROOM.match(nm)
        if m:
            z = (m.group(1), m.group(2))
            out.append(("Level %s - Zone %s%s" % (z[0], z[1], " (start)" if z in start_zones else ""), "Z" + z[1]))
            continue
        while nm.endswith("b") and nm[:-1] in real:      # "Palisade Walkbb" -> "Palisade Walk"
            nm = nm[:-1]
        out.append((nm, nm))
    return out


def nav_states(proj, log=print):
    """v2: per room 'nav' / 'none' / 'unknown' from the host navmesh data (nav_survey.py, same 5-point rule as fit());
    None when there is no data. Rooms 'none' are hatched (zombies have no path there)."""
    try:
        sys.path.insert(0, HERE) if HERE not in sys.path else None
        import nav_survey as N
        nm = N.load_navmap(proj["bo7map"], log=lambda s: None)
        if not nm.points:
            return None
        rooms = [{"id": r["id"], "name": r.get("name"), "bounds": r["bounds"], "level": r.get("level", 0)}
                 for r in proj["rooms"]]
        _on, _unk, st = N.score(nm, N._rot(N.room_points(proj, rooms), float(proj.get("yaw", 0) or 0)),
                                [float(v) for v in proj["anchor_bo7"]], 96.0, 300.0, True)
        return st
    except Exception as e:     # navmesh data is optional
        log("  navmesh data not used: %s" % e)
        return None


def make_legend(img_dir):
    """v2: bw_mm_legend.png (512 x 64): the icon key shown under the map in the Lua panel"""
    from PIL import Image, ImageDraw
    k = 2
    W, H = 512 * k, 64 * k
    im = Image.new("RGBA", (W, H), BG)
    d = ImageDraw.Draw(im, "RGBA")
    f = _font(13 * k)
    items = ["door", "perk", "box", "pap", "gun", "pad", "start", "nonav"]
    words = {"door": "door + price", "perk": "perk", "box": "mystery box", "pap": "Pack-a-Punch",
             "gun": "wall-buy", "pad": "teleport pad", "start": "player start", "nonav": "no zombie path"}
    for n, it in enumerate(items):
        cx = (8 + (n % 4) * 126) * k
        cy = (17 + (n // 4) * 30) * k
        x = cx + 8 * k
        if it == "door":
            d.rectangle([x - 8 * k, cy - 2 * k, x + 8 * k, cy + 2 * k], fill=DOOR)
        elif it == "perk":
            d.ellipse([x - 5 * k, cy - 5 * k, x + 5 * k, cy + 5 * k], fill=PERK, outline=(0, 0, 0, 255), width=k)
        elif it == "box":
            d.rectangle([x - 6 * k, cy - 6 * k, x + 6 * k, cy + 6 * k], fill=BOX, outline=(0, 0, 0, 255), width=k)
            d.text((x, cy), "?", font=_font(9 * k), fill=(20, 20, 20, 255), anchor="mm")
        elif it == "pap":
            r = 8 * k
            d.polygon([(x, cy - r), (x + r, cy), (x, cy + r), (x - r, cy)], fill=PAP, outline=(0, 0, 0, 255))
            d.text((x, cy), "P", font=_font(9 * k), fill=(255, 255, 255, 255), anchor="mm")
        elif it == "gun":
            d.ellipse([x - 3 * k, cy - 3 * k, x + 3 * k, cy + 3 * k], fill=WALLBUY)
        elif it == "pad":
            d.ellipse([x - 5 * k, cy - 5 * k, x + 5 * k, cy + 5 * k], outline=PADC, width=2 * k)
        elif it == "start":
            r = 5 * k
            d.polygon([(x, cy - r), (x + r, cy + r), (x - r, cy + r)], fill=SPAWN)
        elif it == "nonav":
            pw, ph = 16 * k, 12 * k
            patch = Image.new("RGBA", (pw, ph), (52, 80, 116, 255))
            pd_ = ImageDraw.Draw(patch)
            for o in range(-ph, pw, 5 * k):
                pd_.line([(o, ph), (o + ph, 0)], fill=NONAV + (255,), width=max(1, int(1.5 * k)))
            im.paste(patch, (int(x - pw / 2), int(cy - ph / 2)))
        d.text((cx + 20 * k, cy), words[it], font=f, fill=(225, 232, 240, 255), anchor="lm",
               stroke_width=k, stroke_fill=(0, 0, 0, 220))
    im.resize((512, 64), Image.LANCZOS).save(os.path.join(img_dir, "bw_mm_legend.png"), optimize=True)


def build(keys, out, log=print, v2=False):
    img_dir = os.path.join(out, "images")
    lua_dir = os.path.join(out, "lua")
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(lua_dir, exist_ok=True)
    make_icons(img_dir)
    if v2:
        make_legend(img_dir)
    data = {"made_by": "tools/minimap_build.py", "frame": "offset d = project point - anchor_bo3 (BO3 frame); "
            "pixel u = (dx - x0) * scale, v = (y1 - dy) * scale; BO7 world w = anchor_bo7 + R(yaw) * d",
            "packs": {}}
    for key in keys:
        proj, path = load(key)
        sheets = build_sheets(proj)
        a3, a7, yaw = proj["anchor_bo3"], proj["anchor_bo7"], float(proj.get("yaw", 0) or 0)
        extra, room_rows, name_list = None, None, None
        if v2:
            names = room_names(proj)
            st = nav_states(proj, log)
            nonav = set(i for i, s in enumerate(st or []) if s == "none")
            extra = {"names": names, "nonav": nonav}
            # room table for the Lua (offset frame, whole units): x0 y0 x1 y1 floor_z name-index
            name_list, idx, room_rows = [], {}, []
            for r, (lua_name, _lab) in zip(proj["rooms"], names):
                if lua_name not in idx:
                    idx[lua_name] = len(name_list) + 1
                    name_list.append(lua_name)
                b = r["bounds"]
                room_rows.append((int(round(b["x0"] - a3[0])), int(round(b["y0"] - a3[1])), int(round(b["x1"] - a3[0])),
                                  int(round(b["y1"] - a3[1])), int(round(b.get("floor_z", a3[2]) - a3[2])),
                                  idx[lua_name]))
            log("  %s: %d rooms, %d names, navmesh %s" % (key, len(room_rows), len(name_list),
                                                          "none" if st is None else "%d rooms hatched" % len(nonav)))
        out_sheets = []
        for sh in sheets:
            name = image_name(key, sh["n"])
            draw_sheet(proj, sh, os.path.join(img_dir, name + ".png"), extra)
            b = sh["bounds"]
            out_sheets.append({
                "image": name, "px": sh["px"], "x0": round(sh["x0"], 1), "y1": round(sh["y1"], 1),
                "scale": round(sh["scale"], 6), "ext": round(sh["ext"], 1),
                "bounds": [round(v, 1) for v in b], "levels": sh["levels"], "rooms": len(sh["rooms"]),
                # same picture in BO7 world units (default anchor, yaw 0 packs only): u = (wx - wx0) * scale ...
                "bo7_x0": round(a7[0] + sh["x0"], 1) if yaw == 0 else None,
                "bo7_y1": round(a7[1] + sh["y1"], 1) if yaw == 0 else None,
            })
        title = re.sub(r"\s*\(per-level host fit\)", "", proj.get("title", key)).strip() or key
        data["packs"][key] = {"title": title, "bo7map": proj.get("bo7map"),
                              "anchor_bo3": a3, "anchor_bo7": a7, "yaw": yaw, "project": path,
                              "local_only": any(t in key for t in TREYARCH), "sheets": out_sheets}
        if v2:
            data["packs"][key]["room_names"] = name_list
            data["packs"][key]["room_rows"] = room_rows
        log("%-24s %d sheet(s): %s" % (key, len(out_sheets), ", ".join(
            "%s %dpx L%s" % (s["image"], s["px"], ",".join(str(v) for v in s["levels"][:6]) +
                             ("..." if len(s["levels"]) > 6 else "")) for s in out_sheets)))
    dj = os.path.join(os.path.dirname(os.path.abspath(out)),                       # next to the mod, not in it
                      "minimap_data_v2.json" if v2 else "minimap_data.json")
    with open(dj, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1)
    write_lua_data(data, os.path.join(lua_dir, "blackwing_minimap_data_post.lua"))
    log("data: %s" % dj)
    return data


def _lstr(s):
    return '"' + re.sub(r'[\\"]', lambda m: "\\" + m.group(0), str(s)).replace("\n", " ") + '"'


def write_lua_data(data, path):
    """BLACKWING_MINIMAP_DATA = { packs = { [key] = { title, sheets = { {img, px, x0, y1, s, b = {x0,y0,x1,y1}, lv} } } } }
    set with rawset (no bare global in UI Lua)"""
    L = ["-- GENERATED by blackwing_bo7_prototype/tools/minimap_build.py - do not hand edit.",
         "-- Minimap sheets per imported pack (offset frame: d = project point - anchor_bo3; u = (dx - x0) * s,",
         "-- v = (y1 - dy) * s in picture pixels of px x px). Read by blackwing_minimap_post.lua.",
         "do", "  local packs = {}"]
    for key, p in data["packs"].items():
        L.append("  packs[%s] = { title = %s, sheets = {" % (_lstr(key), _lstr(p["title"])))
        for s in p["sheets"]:
            b = s["bounds"]
            L.append("    { img = %s, px = %d, x0 = %.1f, y1 = %.1f, s = %.6f, b = { %.1f, %.1f, %.1f, %.1f }, lv = %s },"
                     % (_lstr(s["image"]), s["px"], s["x0"], s["y1"], s["scale"], b[0], b[1], b[2], b[3],
                        _lstr(",".join(str(v) for v in s["levels"]))))
        if p.get("room_rows") is not None:
            # v2 room table as ONE string per pack (one Lua constant, parsed on first use: no constant-limit risk):
            # "x0 y0 x1 y1 floor_z nameIndex;..." in the offset frame; names = { "Harvest Barn", ... }
            L.append("  }, names = { %s }," % ", ".join(_lstr(n) for n in p["room_names"]))
            L.append("  rooms = %s }" % _lstr(";".join(" ".join(str(v) for v in row) for row in p["room_rows"])))
        else:
            L.append("  } }")
    L += ["  rawset(_G, \"BLACKWING_MINIMAP_DATA\", { packs = packs })", "end", ""]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


# ------------------------------------------------------------------------------------------------ GSC bundle patch
def patch_bundle(src, out, log=print):
    sys.path.insert(0, HERE)
    import map_import as MI
    import bo3_room_to_bo7_geo as geo
    info = json.load(open(os.path.join(src, "bundle.json"), encoding="utf-8"))
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns("compiled"))
    ok = True
    by_script = {}
    for p in info["packs"]:
        by_script.setdefault(p["script"], []).append(p["key"])
    for fn, keys in by_script.items():
        gp = os.path.join(out, "scripts", fn)
        text = open(gp, encoding="utf-8").read()
        for key in keys:
            if ("gp_%s_mm()" % key) in text:
                log("  %s: %s already has the minimap thread" % (fn, key))
                continue
            after = MI.MINIMAP_GATE_AFTER.replace("@KEY@", key)
            if text.count(after) != 1:
                raise SystemExit("%s: gate anchor for %s found %d times" % (fn, key, text.count(after)))
            text = text.replace(after, after + MI.MINIMAP_GATE_START.replace("@KEY@", key))
            text = text.rstrip("\n") + "\n" + MI.MINIMAP_GSC.replace("@KEY@", key)
        with open(gp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        size = os.path.getsize(gp)
        log("  %s: %d packs patched, %d bytes%s" % (fn, len(keys), size,
                                                    "  OVER part max %d!" % MI.BUNDLE_PART_MAX if size > MI.BUNDLE_PART_MAX else ""))
        if size > MI.BUNDLE_PART_MAX:
            ok = False
        r = geo.compile_check(gp)
        ok = ok and r is not False
    log("PATCH %s -> %s" % ("OK" if ok else "FAILED", out))
    return ok


# ------------------------------------------------------------------------------------------------ Lua check
def check_lua(d, log=print):
    from lupa import lua51
    rt = lua51.LuaRuntime(unpack_returned_tuples=True)
    ok = True
    for fn in sorted(os.listdir(os.path.join(d, "lua"))):
        if not fn.endswith(".lua"):
            continue
        src = open(os.path.join(d, "lua", fn), encoding="utf-8").read()
        f, err = rt.eval("function(s, n) local f, e = loadstring(s, n) return f ~= nil, e end")(src, fn)
        log("  %s: %s" % (fn, "syntax OK" if f else "ERROR " + str(err)))
        ok = ok and f
        # bare globals: any assignment to an undeclared name at the top level of a chunk is a global
        g = rt.eval("""function(s, n)
            local f = loadstring(s, n); if not f then return "" end
            local seen = {}
            local real = _G
            local env
            env = setmetatable({}, { __index = function(t, k) if k == "_G" then return env end return real[k] end,
                                     __newindex = function(t, k, v) seen[#seen + 1] = tostring(k); rawset(t, k, v) end })
            setfenv(f, env)
            pcall(f)
            return table.concat(seen, ",")
        end""")(src, fn)
        if g:
            log("    WARNING globals set: %s" % g)
            ok = False
    log("LUA %s" % ("OK" if ok else "FAILED"))
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("keys", nargs="*")
    b.add_argument("--out", default=None, help="default: staging blackwing_minimap (v1) / blackwing_minimap_v2")
    b.add_argument("--v2", action="store_true", help="room names, no-navmesh hatch, legend picture, Lua room table")
    pb = sub.add_parser("patch-bundle")
    pb.add_argument("--src", default=LIVE_BUNDLE)
    pb.add_argument("--out", default=os.path.join(STAGE, "blackwing_import_maps_v4_tour"))
    cl = sub.add_parser("check-lua")
    cl.add_argument("dir", nargs="?", default=os.path.join(STAGE, MOD_NAME))
    a = ap.parse_args(argv)
    if a.cmd == "build":
        build(a.keys or LIVE_KEYS, a.out or os.path.join(STAGE, MOD_NAME_V2 if a.v2 else MOD_NAME), v2=a.v2)
    elif a.cmd == "patch-bundle":
        return 0 if patch_bundle(a.src, a.out) else 1
    elif a.cmd == "check-lua":
        return 0 if check_lua(a.dir) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
