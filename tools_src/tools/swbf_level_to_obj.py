r"""swbf_level_to_obj.py - a Star Wars Battlefront (2004 / 2005, Zero engine) LEVEL with its own placements -> one .obj
for the Map Maker import (tools\map_import.py). main pc helper MAP MAKER, 11-30.

Input: an unmunged level folder (swbf_tools unmunge output), e.g. D:\zm_outbreak_downloads\swbf_tools\out_tan\tan1:
  world\<lvl>.wld + world\*.lyr   Object("name", "class", 1) { ChildRotation(w, x, y, z); ChildPosition(x, y, z); }
  odf\<class>.odf                 GeometryName = "<mesh>.msh"
  msh\<mesh>.msh                  Zero-engine mesh: HEDR > MSH2 > MODL (NAME, PRNT, FLGS, TRAN, GEOM > SEGM > POSL +
                                  STRP / NDXL)
Output: one OBJ, a group ("o") per placed object (named after the object, so "door" objects become Map Maker doors and
small objects become props), metres, Y up (the Map Maker reads "# units: m" / "# up: y").
Shadow volumes (sv_*), collision primitives (p_*) and hidden models are left out; objects without a mesh (control
zones, sound emitters, item spawns) are listed as skipped. Reads only; writes the .obj you name.

  py -3.12 tools\swbf_level_to_obj.py <level folder> <out.obj> [--layers all|wld] [--markers <markers.json>]

11-30 batch: the same object placed by two layers (the .wld and a game-mode .lyr) is written once; effect classes
(*_fx_*) are skipped. --markers also writes a Map Maker markers file (game units, Z up, like map_import's to_game):
  player_start   the first spawn-path node of the most central command post (control zone SpawnPath -> .pth)
  zombie_spawns  every command-post spawn-path node (2 m apart at least)
  doors          every object whose .odf class descends from "door" (not windows); these are left OUT of the .obj
                 so their doorway stays open, and the importer puts a buyable door there
  props          every object at most 3 m in size: its mesh goes to <out dir>\props\<mesh>.obj (model space) and it
                 is left out of the .obj (the importer treats such small groups as props anyway, never as walls)
  area           the play area: spawn nodes, command posts and every object under 120 m across, + 15 m (cuts the
                 huge backdrop rocks / skyline meshes)
"""
import argparse
import glob
import math
import os
import re
import struct
import sys

SKIP_MODEL = re.compile(r"^(sv_|p_|collision|shadowvolume|c_)", re.I)
SKIP_CLASS = re.compile(r"(sky|stars|_sfx_|_fx_|icon_disk|lightningball)", re.I)   # backdrops / effects, not geometry
INCH = 39.3701          # metres -> game units (map_import INCH["m"])
PROP_MAX_M = 3.0        # map_import prop_max 118 units
AREA_MAX_M = 120.0      # objects wider than this are backdrops (not used for the play area)
CORE_GROW_M = 100.0     # objects count for the play area when their middle is this close to the command posts / spawns
ZOMBIE_MAX = 40         # zombie spots kept (spread over the level)


def to_game(p):
    """Zero-engine metres, Y up -> game units, Z up (map_import.to_game with up y)"""
    return [round(p[0] * INCH, 1), round(-p[2] * INCH, 1), round(p[1] * INCH, 1)]


# ---------------------------------------------------------------- .msh
def chunks(buf, off, end):
    while off + 8 <= end:
        tag = buf[off:off + 4].decode("latin-1")
        size = struct.unpack_from("<I", buf, off + 4)[0]
        yield tag, off + 8, min(off + 8 + size, end)
        off += 8 + size


def qmat(x, y, z, w):
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def apply(m, t, s, p):
    return tuple(t[i] + sum(m[i][j] * p[j] * s[j] for j in range(3)) for i in range(3))


def strip_tris(idx):
    """Zero-engine strips: a strip starts at two indices with the high bit set"""
    tris, cur = [], []
    i = 0
    while i < len(idx):
        v = idx[i]
        if v & 0x8000 and i + 1 < len(idx) and idx[i + 1] & 0x8000:
            cur = [v & 0x7FFF, idx[i + 1] & 0x7FFF]
            i += 2
            continue
        cur.append(v & 0x7FFF)
        if len(cur) >= 3:
            a, b, c = cur[-3], cur[-2], cur[-1]
            tris.append((a, b, c) if len(cur) % 2 else (b, a, c))
        i += 1
    return tris


def read_msh(path):
    """-> list of triangles (model space, after the model hierarchy's TRAN), metres"""
    buf = open(path, "rb").read()
    models = []

    def walk(off, end, depth=0):
        for tag, a, b in chunks(buf, off, end):
            if tag in ("HEDR", "MSH2"):
                walk(a, b, depth + 1)
            elif tag == "MODL":
                m = {"name": "", "parent": "", "flags": 0, "tran": None, "tris": []}
                for t2, a2, b2 in chunks(buf, a, b):
                    if t2 == "NAME":
                        m["name"] = buf[a2:b2].split(b"\0")[0].decode("latin-1")
                    elif t2 == "PRNT":
                        m["parent"] = buf[a2:b2].split(b"\0")[0].decode("latin-1")
                    elif t2 == "FLGS":
                        m["flags"] = struct.unpack_from("<I", buf, a2)[0]
                    elif t2 == "TRAN" and b2 - a2 >= 40:
                        v = struct.unpack_from("<10f", buf, a2)
                        m["tran"] = (v[0:3], v[3:7], v[7:10])
                    elif t2 == "GEOM":
                        for t3, a3, b3 in chunks(buf, a2, b2):
                            if t3 != "SEGM":
                                continue
                            pos, strp, ndxt = [], None, None
                            for t4, a4, b4 in chunks(buf, a3, b3):
                                if t4 == "POSL":
                                    n = struct.unpack_from("<I", buf, a4)[0]
                                    pos = [struct.unpack_from("<3f", buf, a4 + 4 + 12 * k) for k in range(n)]
                                elif t4 == "STRP":
                                    n = struct.unpack_from("<I", buf, a4)[0]
                                    if 4 + 2 * n <= b4 - a4:
                                        strp = list(struct.unpack_from("<%dH" % n, buf, a4 + 4))
                                elif t4 == "NDXT":
                                    n = struct.unpack_from("<I", buf, a4)[0]
                                    if 4 + 6 * n <= b4 - a4:
                                        v = struct.unpack_from("<%dH" % (3 * n), buf, a4 + 4)
                                        ndxt = [tuple(v[3 * k:3 * k + 3]) for k in range(n)]
                            # triangle strips (with the high-bit restart markers) first, else the triangle list
                            tri = strip_tris(strp) if strp else (ndxt or [])
                            for t in tri:
                                if max(t) < len(pos):
                                    m["tris"].append(tuple(pos[i] for i in t))
                models.append(m)
    walk(0, len(buf))
    by = {m["name"]: m for m in models}

    def world(m, p, depth=0):
        while m is not None and depth < 32:
            if m["tran"]:
                s, q, t = m["tran"]
                p = apply(qmat(*q), t, s, p)
            m = by.get(m["parent"]) if m["parent"] else None
            depth += 1
        return p

    out = []
    for m in models:
        if not m["tris"] or SKIP_MODEL.search(m["name"]) or (m["flags"] & 1):
            continue
        for t in m["tris"]:
            out.append(tuple(world(m, p) for p in t))
    return out


# ---------------------------------------------------------------- .wld / .lyr / .odf
def mirror_x(p):
    """11-30: the .wld / .pth world is left-handed, the .msh meshes are right-handed (Softimage XSI). Placing meshes
    as-is put 2 of 3 spawn-path nodes over no floor (tan1 46/135, mus1 48/121, dea1 17/45); mirroring the world X
    (positions x -> -x, rotations w x -y -z, path nodes x -> -x) puts them on floors (133/135, 106/121, 45/45) and keeps
    the meshes unmirrored (true handedness; earlier tan1.obj was a jumble of per-object mirrored rooms)."""
    return [-p[0], p[1], p[2]]


OBJ_RE = re.compile(r'Object\("([^"]*)",\s*"([^"]*)"[^)]*\)\s*\{(.*?)\n\}', re.S)


def placements(world_dir, layers="all"):
    files = sorted(glob.glob(os.path.join(world_dir, "*.wld")))
    if layers == "all":
        files += sorted(glob.glob(os.path.join(world_dir, "*.lyr")))
    out = []
    for f in files:
        t = open(f, encoding="latin-1").read()
        for name, cls, body in OBJ_RE.findall(t):
            r = re.search(r"ChildRotation\(([^)]*)\)", body)
            p = re.search(r"ChildPosition\(([^)]*)\)", body)
            if not p:
                continue
            q = [float(v) for v in r.group(1).split(",")] if r else [1, 0, 0, 0]
            sp = re.search(r'SpawnPath\("([^"]*)"\)', body)
            q = [q[0], q[1], -q[2], -q[3]]              # the world mirror (see mirror_x): w x -y -z
            out.append({"name": name, "cls": cls, "rot": q, "pos": mirror_x([float(v) for v in p.group(1).split(",")]),
                        "file": os.path.basename(f), "spawn_path": sp.group(1) if sp else ""})
    return out


PATH_RE = re.compile(r'Path\("([^"]*)"\)\s*\{(.*?)\n\}', re.S)


def paths(world_dir):
    """every .pth path -> {lower name: [node positions]}"""
    out = {}
    for f in sorted(glob.glob(os.path.join(world_dir, "*.pth"))):
        t = open(f, encoding="latin-1").read()
        for name, body in PATH_RE.findall(t):
            pts = [mirror_x([float(v) for v in m.split(",")]) for m in re.findall(r"Position\(([^)]*)\)", body)]
            if pts:
                out.setdefault(name.lower(), []).extend(pts)
    return out


def odf_is_door(odf_dir, cls, depth=0):
    """class descends from the Zero engine's "door" class (ClassParent / ClassLabel door)"""
    if depth > 8:
        return False
    if cls.lower() == "door":
        return True
    p = os.path.join(odf_dir, cls + ".odf")
    if not os.path.isfile(p):
        return False
    t = open(p, encoding="latin-1").read()
    if re.search(r'ClassLabel\s*=\s*"door"', t, re.I):
        return True
    m = re.search(r'ClassParent\s*=\s*"([^"]+)"', t)
    return bool(m) and odf_is_door(odf_dir, m.group(1), depth + 1)


def odf_geometry(odf_dir, cls, seen=None):
    p = os.path.join(odf_dir, cls + ".odf")
    if not os.path.isfile(p):
        return None
    t = open(p, encoding="latin-1").read()
    m = re.search(r'GeometryName\s*=\s*"([^"]+)"', t)
    if m:
        g = m.group(1)
        return g[:-4] if g.lower().endswith(".msh") else g
    m = re.search(r'ClassParent\s*=\s*"([^"]+)"', t)
    seen = seen or set()
    if m and m.group(1) not in seen:
        seen.add(m.group(1))
        return odf_geometry(odf_dir, m.group(1), seen)
    return None


def bounds(pts):
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def write_obj(path, groups, header):
    """groups: [(name, [tri])] -> OBJ"""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        vbase = 1
        for nm, tris in groups:
            f.write("o %s\n" % nm)
            for tri in tris:
                for p in tri:
                    f.write("v %.4f %.4f %.4f\n" % tuple(p))
            for k in range(len(tris)):
                a = vbase + 3 * k
                f.write("f %d %d %d\n" % (a, a + 1, a + 2))
            vbase += 3 * len(tris)
    return (vbase - 1) // 3


def convert(level, out, layers="all", markers=None):
    world_dir, odf_dir, msh_dir = (os.path.join(level, d) for d in ("world", "odf", "msh"))
    lvl = os.path.basename(os.path.normpath(level))
    pl = placements(world_dir, layers)
    cache, skipped, dup = {}, {}, 0
    seen_names, seen_place = {}, set()
    groups, doors, props, area_pts = [], [], [], []
    prop_dir = os.path.join(os.path.dirname(os.path.abspath(out)), "props")
    for o in pl:
        if SKIP_CLASS.search(o["cls"]):
            skipped[o["cls"]] = skipped.get(o["cls"], 0) + 1
            continue
        g = odf_geometry(odf_dir, o["cls"])
        mp = os.path.join(msh_dir, (g or "") + ".msh")
        if not g or not os.path.isfile(mp):
            skipped[o["cls"]] = skipped.get(o["cls"], 0) + 1
            continue
        if g not in cache:
            try:
                cache[g] = read_msh(mp)
            except Exception as e:  # noqa: BLE001
                print("  cannot read %s: %s" % (mp, e))
                cache[g] = []
        tris = cache[g]
        if not tris:
            skipped[o["cls"]] = skipped.get(o["cls"], 0) + 1
            continue
        # the .wld and a game-mode layer often place the same object: keep one
        pk = (g.lower(), tuple(round(v, 1) for v in o["pos"]), tuple(round(v, 2) for v in o["rot"]))
        if pk in seen_place:
            dup += 1
            continue
        seen_place.add(pk)
        w, x, y, z = o["rot"]
        ln = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
        m = qmat(x / ln, y / ln, z / ln, w / ln)
        t = o["pos"]
        wt = [tuple(apply(m, t, (1.0, 1.0, 1.0), p) for p in tri) for tri in tris]
        lo, hi = bounds([p for tri in wt for p in tri])
        size = [hi[i] - lo[i] for i in range(3)]
        nm = o["name"]
        seen_names[nm] = seen_names.get(nm, 0) + 1
        if seen_names[nm] > 1:
            nm = "%s_%d" % (nm, seen_names[nm])
        if max(size[0], size[2]) < AREA_MAX_M:
            area_pts += [lo, hi]
        if markers and odf_is_door(odf_dir, o["cls"]) and not re.search(r"window", o["cls"], re.I):
            gl, gh = bounds([to_game(lo), to_game(hi)])
            ex, ey = gh[0] - gl[0], gh[1] - gl[1]
            doors.append({"name": nm, "class": o["cls"], "pos": [round((gl[0] + gh[0]) / 2, 1),
                                                                  round((gl[1] + gh[1]) / 2, 1), gl[2]],
                          "along": "x" if ex >= ey else "y", "width": round(max(ex, ey, 64.0), 1)})
            continue
        if markers and max(size) <= PROP_MAX_M:
            # model space bbox centre (x, z) at its lowest point -> world -> game units; heading about Y -> yaw
            mlo, mhi = bounds([p for tri in tris for p in tri])
            mc = ((mlo[0] + mhi[0]) / 2, mlo[1], (mlo[2] + mhi[2]) / 2)
            yaw = math.degrees(math.atan2(m[0][2], m[0][0]))
            pf = os.path.join(prop_dir, g + ".obj")
            if not os.path.isfile(pf) or g not in props_written:
                os.makedirs(prop_dir, exist_ok=True)
                write_obj(pf, [(g, tris)], "# %s prop mesh (model space) from %s\n# units: m; up: y\n" % (g, lvl))
                props_written.add(g)
            props.append({"mesh": pf.replace("\\", "/"), "pos": to_game(apply(m, t, (1.0, 1.0, 1.0), mc)),
                          "yaw": round(yaw, 1), "units": "m", "up": "y", "name": nm, "class": o["cls"]})
            continue
        groups.append((nm, wt))
    header = ("# %s - Star Wars Battlefront level with its own placements (tools/swbf_level_to_obj.py)\n"
              "# units: m (Zero engine metres); up: y; one group per placed object\n" % lvl)
    if markers:
        header += "# doors (%d) and small props (%d) are in the markers file %s, not here\n" % (
            len(doors), len(props), os.path.basename(markers))
    ntri = write_obj(out, groups, header)
    print("level %s: %d placements, %d objects written to %s, %d triangles; %d duplicate placements dropped; "
          "skipped (no mesh): %s" % (level, len(pl), len(groups), out, ntri, dup,
                                     ", ".join("%s x%d" % kv for kv in sorted(skipped.items())) or "none"))
    if markers:
        write_markers(markers, lvl, pl, paths(world_dir), doors, props, area_pts, groups)
    return len(groups)


props_written = set()


def floor_index(groups, cell=2.0):
    """flat-ish triangles (|normal y| > 0.7) of the written structure, bucketed by 2 m cells (x, z)"""
    idx = {}
    for _nm, tris in groups:
        for a, b, c in tris:
            u = [b[i] - a[i] for i in range(3)]
            v = [c[i] - a[i] for i in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            ln = math.sqrt(sum(q * q for q in n))
            if ln < 1e-9 or abs(n[1]) / ln < 0.7:
                continue
            for i in range(int(math.floor(min(a[0], b[0], c[0]) / cell)), int(math.floor(max(a[0], b[0], c[0]) / cell)) + 1):
                for j in range(int(math.floor(min(a[2], b[2], c[2]) / cell)), int(math.floor(max(a[2], b[2], c[2]) / cell)) + 1):
                    idx.setdefault((i, j), []).append((a, b, c))
    return idx


def floor_below(idx, p, down=4.0, up=1.0, cell=2.0):
    """height of the highest floor triangle under p (p.y - down .. p.y + up), else None"""
    best = None
    for a, b, c in idx.get((int(math.floor(p[0] / cell)), int(math.floor(p[2] / cell))), []):
        d = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
        if abs(d) < 1e-12:
            continue
        l1 = ((b[2] - c[2]) * (p[0] - c[0]) + (c[0] - b[0]) * (p[2] - c[2])) / d
        l2 = ((c[2] - a[2]) * (p[0] - c[0]) + (a[0] - c[0]) * (p[2] - c[2])) / d
        l3 = 1 - l1 - l2
        if min(l1, l2, l3) < -1e-6:
            continue
        y = l1 * a[1] + l2 * b[1] + l3 * c[1]
        if p[1] - down <= y <= p[1] + up and (best is None or y > best):
            best = y
    return best


def write_markers(path, lvl, pl, pths, doors, props, area_pts, groups=()):
    import json
    cps = [o for o in pl if re.search(r"controlzone|_cp\d|^cp\d", o["cls"] + " " + o["name"], re.I)]
    spawn_sets = []
    for o in cps:
        nodes = pths.get(o["spawn_path"].lower(), []) if o["spawn_path"] else []
        if nodes:
            spawn_sets.append((o, nodes))
    allnodes = [n for _o, ns in spawn_sets for n in ns]
    if not allnodes:      # no command-post spawn paths: any path named *spawn*
        for k, ns in pths.items():
            if "spawn" in k:
                spawn_sets.append(({"name": k, "pos": ns[0]}, ns))
        allnodes = [n for _o, ns in spawn_sets for n in ns]
    # spawn nodes float above the floor (or sit over a lift / jump): drop each onto the level floor under it (4 m);
    # nodes with no floor under them are not used
    fi = floor_index(groups)
    nfloat = 0
    dropped = []
    for o, ns in spawn_sets:
        keep = []
        for n in ns:
            y = floor_below(fi, n) if fi else n[1]
            if y is None:
                nfloat += 1
                continue
            keep.append([n[0], y + 0.05, n[2]])
        if keep:
            dropped.append((o, keep))
    spawn_sets = dropped
    allnodes = [n for _o, ns in spawn_sets for n in ns]
    start, why = None, ""
    if allnodes:
        mx = sum(n[0] for n in allnodes) / len(allnodes)
        mz = sum(n[2] for n in allnodes) / len(allnodes)
        # the main floor: the 1 m height band holding the most spawn nodes (11-30 tan1: the most central post
        # was on a 1 282-cell lower deck, the main deck has 10 268); the most central post with a node there
        band = {}
        for n in allnodes:
            band[int(math.floor(n[1]))] = band.get(int(math.floor(n[1])), 0) + 1
        top = max(band, key=lambda b: band[b] + band.get(b - 1, 0) + band.get(b + 1, 0))
        on_main = lambda n: abs(math.floor(n[1]) - top) <= 1
        cand = [s for s in spawn_sets if any(on_main(n) for n in s[1])] or spawn_sets
        best = min(cand, key=lambda s: (sum(n[0] for n in s[1]) / len(s[1]) - mx) ** 2 +
                   (sum(n[2] for n in s[1]) / len(s[1]) - mz) ** 2)
        node = next((n for n in best[1] if on_main(n)), best[1][0])
        start, why = node, "a spawn node of %s (the most central command post on the main floor), on the floor" % (
            best[0]["name"])
    if nfloat:
        print("  %d spawn nodes have no floor within 4 m under them (left out)" % nfloat)
    zs = []
    for n in allnodes:
        if all(math.dist(n, q) >= 2.0 for q in zs):
            zs.append(n)
    if len(zs) > ZOMBIE_MAX:      # spread: farthest-point sampling from the start
        pick = [start or zs[0]]
        rest = [n for n in zs if n is not pick[0]]
        while rest and len(pick) < ZOMBIE_MAX:
            far = max(rest, key=lambda n: min(math.dist(n, q) for q in pick))
            pick.append(far)
            rest.remove(far)
        zs = [n for n in pick if n in zs]
    # play area: the command posts and spawn nodes (the fought-over core) + every object (under 120 m across) whose
    # middle is within CORE_GROW_M of that core (a far fly-by TIE fighter or skyline prop does not stretch it)
    core = allnodes + [o["pos"] for o in cps]
    pts = list(core)
    if core:
        clo, chi = bounds(core)
        for a, b in zip(area_pts[0::2], area_pts[1::2]):
            mx, mz = (a[0] + b[0]) / 2, (a[2] + b[2]) / 2
            if clo[0] - CORE_GROW_M <= mx <= chi[0] + CORE_GROW_M and clo[2] - CORE_GROW_M <= mz <= chi[2] + CORE_GROW_M:
                pts += [a, b]
    else:
        pts = list(area_pts)
    lo, hi = bounds(pts)
    g0, g1 = to_game([lo[0] - 15, 0, hi[2] + 15]), to_game([hi[0] + 15, 0, lo[2] - 15])
    mk = {"_about": "Map Maker import markers for Star Wars Battlefront II (2005) level %s, made by "
                    "tools/swbf_level_to_obj.py --markers from the level's own data (game units, Z up). Start: %s; "
                    "zombie spots: command-post spawn-path nodes; doors: the level's door objects (left out of the "
                    "OBJ); props: objects up to 3 m (meshes in props\\, left out of the OBJ); area: the play area "
                    "without the far backdrops." % (lvl, why or "none found (importer picks one)"),
          "units": "game",
          "area": [min(g0[0], g1[0]), min(g0[1], g1[1]), max(g0[0], g1[0]), max(g0[1], g1[1])]}
    if start:
        mk["player_start"] = to_game(start)
    mk["zombie_spawns"] = [to_game(n) for n in zs]
    mk["doors"] = doors
    mk["props"] = props
    with open(path, "w", encoding="utf-8") as f:
        json.dump(mk, f, indent=1)
    print("markers %s: start %s, %d zombie spots, %d doors, %d props (%d meshes), area %s" % (
        path, "yes" if start else "no", len(zs), len(doors), len(props), len({p["mesh"] for p in props}), mk["area"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("level")
    ap.add_argument("out")
    ap.add_argument("--layers", default="all", choices=["all", "wld"])
    ap.add_argument("--markers", help="also write a Map Maker markers .json (start, zombie spots, doors, props, area)")
    a = ap.parse_args()
    return 0 if convert(a.level, a.out, a.layers, a.markers) else 1


if __name__ == "__main__":
    sys.exit(main())
