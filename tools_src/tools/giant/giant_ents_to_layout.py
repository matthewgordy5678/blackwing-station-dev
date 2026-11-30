"""giant_ents_to_layout.py - FALLBACK layout for BO3 The Giant (zm_factory) from its fastfile entity dump.

No world geometry is used (that is the Husky path). Instead the walkable floor is rebuilt from the map's own
gameplay points:
  pathnodes, negotiation (traversal) nodes, dog / riser / spawn structs, player start + respawn structs,
  zone volume origins (xy only), perk / box / gum / Pack-a-Punch spots, teleporter pads, door triggers.
Points of one zone are linked to each other (<= LINK units) with a floor strip; zones only join through a door
point or when two points are very close (open archways / bridges). The floor is written as one z-up .obj group
"giant_floor" of 32-unit quads (the importer's grid), plus one small box group per prop (perk machines, magic
box spots, gum machines, Pack-a-Punch) named after the BO3 model, so the importer's prop matcher picks stand-ins.

Also writes the markers .json (player_start, doors with BO3 costs, zombie_spawns) and a top-down debug PNG.

usage: py -3.12 tools\\giant\\giant_ents_to_layout.py [ents.json] [out_dir]
"""
import json
import math
import os
import sys

ENTS = r"D:\zm_outbreak_downloads\stock_ents\ee_looks2\zm_factory_ffents.json"
OUT = r"D:\zm_bo7_map_export\giant\fallback"
C = 32.0            # importer grid
LINK = 420.0        # same-zone link distance
LINK_X = 230.0      # cross-zone link distance without a door
HALF_W = 64.0       # half width of a floor strip (v2: 80 -> 64)
WIN_HALF = 192.0    # v2: a window barrier sits IN a wall: wall half length used as a hint
WIN_DEPTH = 320.0   # v2: floor of the window's own zone is carved this deep outside the wall
DOOR_EXTRA = 160.0  # v2: door wall line = door width / 2 + this on each side
MAX_SLOPE = 0.55    # dz / dist for a link (stairs steeper than this become separate levels)
PLAY_BOX = (-2100, -3300, 1900, 1500)   # drop the hidden teleport cut-scene rooms (x 2048..3008) and the EE island


def v3(s):
    return [float(t) for t in s.split()[:3]]


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def inside(p):
    return PLAY_BOX[0] <= p[0] <= PLAY_BOX[2] and PLAY_BOX[1] <= p[1] <= PLAY_BOX[3]


def main():
    ents = load(sys.argv[1] if len(sys.argv) > 1 else ENTS)
    out = sys.argv[2] if len(sys.argv) > 2 else OUT
    os.makedirs(out, exist_ok=True)

    vols = [(e["targetname"], v3(e["origin"])) for e in ents if e.get("classname") == "info_volume"
            and e.get("script_noteworthy") == "player_volume" and inside(v3(e["origin"]))]
    zones = sorted(set(z for z, _ in vols))
    pts = []        # dict(p, zone, r, kind)

    def add(p, zone, r, kind):
        if inside(p):
            pts.append({"p": p, "zone": zone, "r": r, "kind": kind})

    for e in ents:
        cn, tn, sn = e.get("classname"), e.get("targetname", ""), e.get("script_noteworthy", "")
        if "origin" not in e:
            continue
        p = v3(e["origin"])
        if cn == "script_struct" and sn in ("dog_location", "riser_location") and tn.endswith("_spawners"):
            add(p, tn[:-len("_spawners")] + "_zone", 96, sn)
        elif cn == "node_pathnode":
            add(p, None, 96, "pathnode")
        elif cn in ("node_negotiation_begin", "node_negotiation_end"):
            add(p, None, 64, "traversal")
        elif cn == "info_player_start" or tn in ("initial_spawn_points", "player_respawn_point") or \
                tn.startswith("origin_teleport_player"):
            add(p, sn if tn == "player_respawn_point" and sn.endswith("_zone") else None, 144, "player")
        elif tn in ("telepad_0", "telepad_1", "telepad_2", "homepad"):
            add(p, None, 96, "telepad")
        elif tn == "zm_perk_machine" or cn in ("zbarrier_zmcore_MagicBox", "zbarrier_zmcore_bgb_machine",
                                              "zbarrier_zmcore_packapunch"):
            add(p, None, 96, "machine")
    # player_respawn_point uses a typo for the start zone
    for q in pts:
        if q["zone"] == "reciever_zone":
            q["zone"] = "receiver_zone"
    # zone volume origins: xy only, floor z from the nearest point of that zone
    for zn, o in vols:
        same = [q for q in pts if q["zone"] == zn]
        if same:
            n = min(same, key=lambda q: (q["p"][0] - o[0]) ** 2 + (q["p"][1] - o[1]) ** 2 + 4 * (q["p"][2] - o[2]) ** 2)
            add([o[0], o[1], n["p"][2]], zn, 144, "volume")
    labelled = [q for q in pts if q["zone"]]
    for q in pts:
        if not q["zone"]:
            n = min(labelled, key=lambda a: (a["p"][0] - q["p"][0]) ** 2 + (a["p"][1] - q["p"][1]) ** 2
                    + 4 * (a["p"][2] - q["p"][2]) ** 2)
            q["zone"] = n["zone"]

    # v2: machine origins are not always on the floor (Quick Revive 156 on a 186 floor): snap them to the nearest
    # walkable point's height so they do not make a one-cell step island the importer drops
    for m in [q for q in pts if q["kind"] == "machine"]:
        near = [q for q in pts if q["kind"] not in ("machine",) and math.dist(q["p"][:2], m["p"][:2]) < 260
                and abs(q["p"][2] - m["p"][2]) < 64]
        if near:
            nz = min(near, key=lambda q: math.dist(q["p"][:2], m["p"][:2]))["p"][2]
            nz = max(nz, m["p"][2])          # only lift a machine that sits under its floor
            if abs(nz - m["p"][2]) > 12:
                print("  machine at %.0f %.0f snapped z %.0f -> %.0f" % (m["p"][0], m["p"][1], m["p"][2], nz))
            m["p"] = [m["p"][0], m["p"][1], nz]

    # doors: buyable zombie_door / zombie_debris triggers + their brush / model parts (spread -> along / width)
    parts = {}
    for e in ents:
        if e.get("classname") in ("script_brushmodel", "script_model", "zbarrier_zm_factory_debris") and "origin" in e:
            parts.setdefault(e.get("targetname", ""), []).append(v3(e["origin"]))
    doors, seen = [], set()
    for e in ents:
        if e.get("classname") != "trigger_use" or e.get("targetname") not in ("zombie_door", "zombie_debris"):
            continue
        tgt = e.get("target", "")
        if tgt in seen:          # outside_east_door has two triggers
            continue
        seen.add(tgt)
        p = v3(e["origin"])
        ps = parts.get(tgt, []) + [p]
        ex = max(q[0] for q in ps) - min(q[0] for q in ps)
        ey = max(q[1] for q in ps) - min(q[1] for q in ps)
        along = "x" if ex >= ey else "y"
        width = max(112.0, min(256.0, max(ex, ey) + 64))
        # floor height: nearest walkable point (the trigger sits ~30-60 over the floor)
        near = min(pts, key=lambda q: (q["p"][0] - p[0]) ** 2 + (q["p"][1] - p[1]) ** 2 + 9 * max(0, q["p"][2] - p[2]) ** 2)
        fz = near["p"][2] if abs(near["p"][2] - p[2]) < 140 else p[2] - 40
        doors.append({"name": tgt, "pos": [p[0], p[1], fz], "along": along, "width": round(width),
                      "cost": int(e.get("zombie_cost", 1000)), "kind": e["targetname"],
                      "electric": e.get("script_noteworthy") == "electric_door", "flag": e.get("script_flag", "")})
        add([p[0], p[1], fz], "door:" + tgt, 128, "door")

    # v2 wall hints: window barriers (forward = inside, the exterior_goal sits 3 units behind) and door lines
    walls_h = []         # (a, b, z, kind, owner)
    windows = []
    for e in ents:
        if not e.get("classname", "").startswith("zbarrier_zmcore_basicwoodbarrier") or "origin" not in e:
            continue
        o = v3(e["origin"])
        if not inside(o):
            continue
        yaw = math.radians(v3(e.get("angles", "0 0 0"))[1])
        fwd, perp = (math.cos(yaw), math.sin(yaw)), (-math.sin(yaw), math.cos(yaw))
        ins = [o[0] + fwd[0] * 96, o[1] + fwd[1] * 96, o[2]]
        zl = [q for q in pts if q["zone"] and not q["zone"].startswith("door:")]
        zone = min(zl, key=lambda q: (q["p"][0] - ins[0]) ** 2 + (q["p"][1] - ins[1]) ** 2 + 4 * (q["p"][2] - ins[2]) ** 2)["zone"]
        windows.append({"o": o, "fwd": fwd, "perp": perp, "zone": zone})
        walls_h.append(((o[0] - perp[0] * WIN_HALF, o[1] - perp[1] * WIN_HALF),
                        (o[0] + perp[0] * WIN_HALF, o[1] + perp[1] * WIN_HALF), o[2], "window", None))
    for d in doors:
        hx = d["width"] / 2.0 + DOOR_EXTRA
        x, y, z = d["pos"]
        a_, b_ = ((x - hx, y), (x + hx, y)) if d["along"] == "x" else ((x, y - hx), (x, y + hx))
        walls_h.append((a_, b_, z, "door", "door:" + d["name"]))

    def cross(p1, p2, q1, q2):
        def o(a, b, c):
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return o(p1, p2, q1) * o(p1, p2, q2) < 0 and o(q1, q2, p1) * o(q1, q2, p2) < 0

    def blocked(a, b):
        for w0, w1, wz, kind, owner in walls_h:
            if owner and owner in (a["zone"], b["zone"]):
                continue                     # the door point itself joins both sides
            if abs((a["p"][2] + b["p"][2]) / 2 - wz) > 140:
                continue
            if cross(a["p"], b["p"], w0, w1):
                return True
        return False

    # links
    links = []
    nblk = 0
    for i, a in enumerate(pts):
        for b in pts[i + 1:]:
            d = math.hypot(a["p"][0] - b["p"][0], a["p"][1] - b["p"][1])
            dz = abs(a["p"][2] - b["p"][2])
            if d < 1 or dz > MAX_SLOPE * d + 20:
                continue
            door = a["kind"] == "door" or b["kind"] == "door"
            if a["kind"] == "spawn_location" or b["kind"] == "spawn_location":
                continue         # handled below: each joins its nearest zone point only
            lim = LINK if (a["zone"] == b["zone"]) else (300.0 if door else LINK_X)
            if d <= lim:
                if blocked(a, b):
                    nblk += 1
                    continue
                links.append((a, b))
    # v2: every machine (perk / box / Pack-a-Punch / gum) joins its 2 nearest walkable points of a similar height,
    # so it never ends on a tiny floor island that the importer drops (Quick Revive, Mule Kick, 2 boxes in v2a)
    for m in [q for q in pts if q["kind"] == "machine"]:
        cand = [q for q in pts if q is not m and q["kind"] not in ("machine", "door")
                and abs(q["p"][2] - m["p"][2]) <= MAX_SLOPE * math.dist(q["p"][:2], m["p"][:2]) + 40]
        for q in sorted(cand, key=lambda q: math.dist(q["p"][:2], m["p"][:2]))[:2]:
            links.append((m, q))
    for s in [q for q in pts if q["kind"] == "spawn_location"]:
        cand = [q for q in pts if q["zone"] == s["zone"] and q["kind"] != "spawn_location"]
        if cand:
            links.append((s, min(cand, key=lambda q: math.dist(q["p"], s["p"]))))

    # v2: the wall hints can cut a floor off from the rest (the importer then skips it as a roof / outside floor).
    # Join every point cluster to the start cluster through its closest walkable pair (<= 600, slope ok), unblocked.
    def clusters():
        par = {id(q): id(q) for q in pts}

        def f(x):
            while par[x] != x:
                par[x] = par[par[x]]
                x = par[x]
            return x
        for a_, b_ in links:
            par[f(id(a_))] = f(id(b_))
        out_ = {}
        for q in pts:
            out_.setdefault(f(id(q)), []).append(q)
        return out_
    start_p = next(v3(e["origin"]) for e in ents if e.get("classname") == "info_player_start")
    njoin = 0
    joins = []
    for _ in range(40):
        cl = clusters()
        main_k = min(cl, key=lambda k: min(math.dist(q["p"], start_p) for q in cl[k]))
        best = None
        for k, grp in cl.items():
            if k == main_k:
                continue
            for a_ in grp:
                for b_ in cl[main_k]:
                    d = math.dist(a_["p"][:2], b_["p"][:2])
                    if d <= 600 and abs(a_["p"][2] - b_["p"][2]) <= MAX_SLOPE * d + 20 and (best is None or d < best[0]):
                        best = (d, a_, b_)
        if not best:
            break
        joins.append((best[1], best[2]))
        links.append((best[1], best[2]))
        njoin += 1
    cl = clusters()
    print("v2 joins: %d clusters joined to the start; %d clusters left apart (%s points)"
          % (njoin, len(cl) - 1, sorted((len(g) for g in cl.values()), reverse=True)[1:12]))

    # rasterize: per cell keep z layers (separate when > 100 apart). v2: inside a layer the height is a distance-
    # weighted mean of every source (smooth floor, no plateau steps at disc edges), the nearest source names the zone
    cells = {}

    def put(i, j, z, dist, zone, wscale=1.0):
        lay = cells.setdefault((i, j), [])
        w = wscale / (dist + 24.0) ** 2
        for L in lay:
            if abs(L[0] - z) <= 100:
                L[3] += z * w
                L[4] += w
                L[0] = L[3] / L[4]
                if dist < L[1]:
                    L[1], L[2] = dist, zone
                return
        lay.append([z, dist, zone, z * w, w])

    for q in pts:
        x, y, z = q["p"]
        r = q["r"]
        for i in range(int(math.floor((x - r) / C)), int(math.floor((x + r) / C)) + 1):
            for j in range(int(math.floor((y - r) / C)), int(math.floor((y + r) / C)) + 1):
                cx, cy = (i + 0.5) * C, (j + 0.5) * C
                dd = math.hypot(cx - x, cy - y)
                if dd <= r:
                    put(i, j, z, dd, q["zone"])
    jset = set((id(a), id(b)) for a, b in joins)
    for a, b in links:
        low = 400.0 if (id(a), id(b)) in jset else 0.0      # join strips only fill empty floor
        (x0, y0, z0), (x1, y1, z1) = a["p"], b["p"]
        L = math.hypot(x1 - x0, y1 - y0)
        for i in range(int(math.floor((min(x0, x1) - HALF_W) / C)), int(math.floor((max(x0, x1) + HALF_W) / C)) + 1):
            for j in range(int(math.floor((min(y0, y1) - HALF_W) / C)), int(math.floor((max(y0, y1) + HALF_W) / C)) + 1):
                cx, cy = (i + 0.5) * C, (j + 0.5) * C
                t = max(0.0, min(1.0, ((cx - x0) * (x1 - x0) + (cy - y0) * (y1 - y0)) / (L * L)))
                px, py = x0 + t * (x1 - x0), y0 + t * (y1 - y0)
                dd = math.hypot(cx - px, cy - py)
                if dd <= HALF_W:
                    put(i, j, z0 + t * (z1 - z0), dd + 8 + low, a["zone"] if t < 0.5 else b["zone"],
                        0.05 if low else 1.0)

    # v2: smooth each layer with its neighbours (heights within 40) so walkable steps stay under the importer's 18
    for _it in range(4):
        new = {}
        for (i, j), lay in cells.items():
            for li, L in enumerate(lay):
                acc, n = L[0] * 2.0, 2.0
                for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    for M_ in cells.get((i + di, j + dj), []):
                        if abs(M_[0] - L[0]) <= 40:
                            acc += M_[0]
                            n += 1
                new[(i, j, li)] = acc / n
        for (i, j, li), z in new.items():
            cells[(i, j)][li][0] = z

    # v2: carve each window zone's floor that leaked through its wall (outside half, near the window)
    ncarve = 0
    for w in windows:
        o, f_, pp = w["o"], w["fwd"], w["perp"]
        r = int(WIN_DEPTH / C) + 7
        ci, cj = int(math.floor(o[0] / C)), int(math.floor(o[1] / C))
        for i in range(ci - r, ci + r + 1):
            for j in range(cj - r, cj + r + 1):
                lay = cells.get((i, j))
                if not lay:
                    continue
                dx, dy = (i + 0.5) * C - o[0], (j + 0.5) * C - o[1]
                depth = -(dx * f_[0] + dy * f_[1])
                lat = abs(dx * pp[0] + dy * pp[1])
                if not (8 <= depth <= WIN_DEPTH and lat <= WIN_HALF):
                    continue
                keep = [L for L in lay if not (L[2] == w["zone"] and abs(L[0] - o[2]) < 120)]
                ncarve += len(lay) - len(keep)
                if keep:
                    cells[(i, j)] = keep
                else:
                    del cells[(i, j)]
    print("v2 wall hints: %d windows, %d door lines; links blocked %d; window-zone floor carved %d cells"
          % (len(windows), len(doors), nblk, ncarve))

    # OBJ (z-up, game units)
    vlines, flines = [], []

    def quad(x0, y0, x1, y1, z):
        n = len(vlines)
        vlines.extend(["v %.1f %.1f %.1f" % (x0, y0, z), "v %.1f %.1f %.1f" % (x1, y0, z),
                       "v %.1f %.1f %.1f" % (x1, y1, z), "v %.1f %.1f %.1f" % (x0, y1, z)])
        flines.append("f %d %d %d" % (n + 1, n + 2, n + 3))
        flines.append("f %d %d %d" % (n + 1, n + 3, n + 4))

    body = ["g giant_floor"]
    for (i, j), lay in sorted(cells.items()):
        for z, *_r in lay:
            quad(i * C + 1, j * C + 1, (i + 1) * C - 1, (j + 1) * C - 1, round(z / 2.0) * 2.0)   # v2: inset 1 so the importer samples each quad in its own cell only
    body += flines
    flines.clear()

    # props: boxes (size in units: x along the machine's facing-right, y depth, z height)
    props = []
    for e in ents:
        cn, tn = e.get("classname"), e.get("targetname", "")
        if "origin" not in e:
            continue
        p = v3(e["origin"])
        yaw = v3(e.get("angles", "0 0 0"))[1]
        if tn == "zm_perk_machine":
            props.append((e.get("model", "p7_zm_vending_jugg"), p, yaw, (52, 40, 100), e.get("script_noteworthy", "")))
        elif cn == "zbarrier_zmcore_MagicBox":
            props.append(("p7_zm_magic_box", p, yaw, (100, 36, 40), e.get("script_noteworthy", "")))
        elif cn == "zbarrier_zmcore_bgb_machine":
            props.append(("p7_zm_zod_bubblegum_machine", p, yaw, (44, 40, 96), e.get("script_noteworthy", "")))
        elif cn == "zbarrier_zmcore_packapunch":
            props.append(("p7_zm_vending_packapunch", p, yaw, (88, 60, 80), "pack_a_punch"))
    # Deadshot and Stamin-Up share one spot in the stock entities (random perk machine slot): keep both, offset 1
    for k, (model, p, yaw, (sx, sy, sz), note) in enumerate(props):
        if not inside(p):
            continue
        near = [q for q in pts if math.hypot(q["p"][0] - p[0], q["p"][1] - p[1]) < 200]
        fz = min((q["p"][2] for q in near if abs(q["p"][2] - p[2]) < 120), key=lambda z: abs(z - p[2]), default=p[2])
        ca, sa = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        corners = []
        for dz in (0, sz):
            for dx, dy in ((-sx / 2, -sy / 2), (sx / 2, -sy / 2), (sx / 2, sy / 2), (-sx / 2, sy / 2)):
                corners.append((p[0] + dx * ca - dy * sa, p[1] + dx * sa + dy * ca, min(fz, p[2]) + dz))
        body.append("g %s__%d" % (model, k))
        n = len(vlines)
        vlines.extend("v %.1f %.1f %.1f" % c for c in corners)
        for f in ((1, 3, 2), (1, 4, 3), (5, 6, 7), (5, 7, 8), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6),
                  (3, 4, 8), (3, 8, 7), (4, 1, 5), (4, 5, 8)):
            body.append("f %d %d %d" % tuple(n + v for v in f))

    obj = os.path.join(out, "giant_layout.obj")
    with open(obj, "w", encoding="utf-8") as f:
        f.write("# BO3 zm_factory (The Giant) FALLBACK layout from entities, z-up, game units (inches)\n")
        f.write("# up_axis: z\n")
        f.write("\n".join(vlines) + "\n")
        f.write("\n".join(body) + "\n")

    # markers
    start = next(v3(e["origin"]) for e in ents if e.get("classname") == "info_player_start")
    spawns = [q["p"] for q in pts if q["kind"] in ("riser_location", "dog_location")]
    # one zombie spot per ~250 units is plenty: thin the dog/riser points
    keep = []
    for s in spawns:
        if all(math.dist(s, k) > 250 for k in keep):
            keep.append(s)
    mk = {"_about": "BO3 The Giant (zm_factory) markers from the fastfile entities (giant_ents_to_layout.py). "
                    "Game units. Doors = zombie_door / zombie_debris triggers with their BO3 costs (the importer "
                    "prices doors by depth; the BO3 cost is kept in 'cost' for reference).",
          "units": "game",
          "area": [PLAY_BOX[0], PLAY_BOX[1], PLAY_BOX[2], PLAY_BOX[3]],
          "player_start": start,
          "doors": [{"pos": d["pos"], "along": d["along"], "width": d["width"], "cost": d["cost"], "name": d["name"],
                     "kind": d["kind"], "electric": d["electric"], "flag": d["flag"]} for d in doors],
          "zombie_spawns": [[round(v, 1) for v in s] for s in keep]}
    mpath = os.path.join(out, "giant_markers.json")
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(mk, f, indent=1)

    ncell = sum(len(v) for v in cells.values())
    print("points %d (zones %d), links %d, floor cells %d (%d columns), doors %d, zombie spots %d, props %d"
          % (len(pts), len(zones), len(links), ncell, len(cells), len(doors), len(keep), len(props)))
    print("wrote", obj)
    print("wrote", mpath)

    try:
        from PIL import Image, ImageDraw
        x0, y0, x1, y1 = PLAY_BOX
        s = 0.25
        W, H = int((x1 - x0) * s), int((y1 - y0) * s)
        im = Image.new("RGB", (W, H), (20, 20, 24))
        dr = ImageDraw.Draw(im)
        tx = lambda x, y: ((x - x0) * s, (y1 - y) * s)
        for (i, j), lay in cells.items():
            for z, *_r in lay:
                g = int(max(40, min(255, 60 + (z + 50) * 0.6)))
                a = tx(i * C, (j + 1) * C)
                b = tx((i + 1) * C, j * C)
                dr.rectangle([a, b], fill=(g // 2, g, g // 2) if len(lay) == 1 else (g, g // 2, g))
        for d in doors:
            px, py = tx(d["pos"][0], d["pos"][1])
            dr.rectangle([px - 5, py - 5, px + 5, py + 5], fill=(255, 200, 0))
            dr.text((px + 6, py - 6), "%s %d" % (d["name"], d["cost"]), fill=(255, 220, 120))
        for w0, w1, _wz, kind, _ow in walls_h:
            dr.line([tx(*w0), tx(*w1)], fill=(255, 60, 60) if kind == "window" else (255, 200, 0), width=2)
        for model, p, yaw, _sz, note in props:
            px, py = tx(p[0], p[1])
            dr.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(80, 160, 255))
        px, py = tx(start[0], start[1])
        dr.ellipse([px - 7, py - 7, px + 7, py + 7], outline=(255, 255, 255), width=2)
        for zn, o in vols:
            px, py = tx(o[0], o[1])
            dr.text((px, py), zn.replace("_zone", ""), fill=(255, 255, 255))
        png = os.path.join(out, "giant_layout_top.png")
        im.save(png)
        print("wrote", png)
    except ImportError:
        pass


if __name__ == "__main__":
    main()
