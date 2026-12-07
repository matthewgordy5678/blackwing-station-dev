r"""map_import.py - "copy-paste a map from any game into BO7": the engine-agnostic IMPORT path of the Map Maker.
main pc helper MAP MAKER, 11-29.

  map mesh (.obj / .glb / .gltf; .fbx -> convert to .glb first) from any extractor (Greyhound = CoD, FModel = Unreal,
  Frosty / Kyber = Frostbite, our own exporters) + optional markers JSON
    -> Map Maker project data\maps\<key>.json:
       rooms      = walkable floor islands (flood fill over a 32-unit height grid, steps <= 18, head room 72),
                    cut into streaming cells so each room fits the entity budget alone
       walls      = the island's edge cells that geometry blocks (+ a fence where the floor just ends), merged into
                    axis-aligned boxes; Map Maker tiles them with the proven UNTURNED player-solid BO7 brushes
       spawns     = markers, else a start near the middle and 2 zombie spots per room
       props      = small mesh groups / marker props, matched to a BO7 stand-in by shape + size (prop_match scoring)
       host       = every geo-probed BO7 map is tried; auto anchor picks the best navmesh fit
    -> Build pack: mods\blackwing_import_<key>\ (geo loader GSC + gate + teleport + stand-in props), OFF unless
       kronos\geo_<key>_cfg\settings.json run = 1 (Test in BO7) or dvar geo_<key> 1.

What it can NOT do (BO7 / Kronos today): new models, materials, collision or navmesh. So in BO7 an imported map is
invisible collision walls on a host map's own ground + BO7 look-alike props; zombies walk the host's navmesh.

Commands (E:\bw_tools_build\venv\Scripts\python.exe -I or py -3.12):
  map_import.py import <mesh> [--name key] [--title T] [--units auto|m|cm|in] [--up auto|y|z] [--markers json]
                       [--floor-facing auto|up|down] [--host auto|zm_sat_firefly] [--margin 384] [--no-fence] [--room 1024]
  map_import.py build <project.json> [--no-compile] [--mod-dir DIR]
  map_import.py switch <project.json> on|off|status
"""
import argparse
import copy
import json
import math
import os
import re
import shlex
import struct
import sys
import time
import zlib
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# 12-01 Muse merge d2: the pack build cache (map_build_cache.py) records every data file this process reads from here
# on (audit hook), BEFORE the other tools modules load their data, so a cached pack is re-checked against all of it.
try:
    import map_build_cache as _MBC  # noqa: E402
    _MBC.install_tracker()
except Exception:  # noqa: BLE001 - the cache is optional, never break a build
    _MBC = None
import bo3_room_to_bo7_geo as geo  # noqa: E402
import map_maker_core as M  # noqa: E402
from bo7_native.modular_room_adapter import MapCoordinateTransform  # noqa: E402
import import_sources as IS  # noqa: E402   11-30 SOURCE TOOLS: Cast / SEModel / xmodel_export / PSK / FBX / USD readers
import map_import_marker_checks as MIC  # noqa: E402   # 12-01 crash hardening: marker pos + door-group + gap cap

# map_build_timing (Muse 12-01, merge d2): per-stage build timing (stage <name>: <s>s + build report json).
# The build works exactly as before when the module is absent.
try:
    from map_build_timing import timed, write_build_report, reset_timings  # noqa: E402
except ImportError:  # noqa: BLE001 - timing is optional, never break a build
    class timed(object):  # noqa: N801 - matches map_build_timing.timed
        """No-op stand-in: usable as both decorator and context manager."""

        def __init__(self, _stage, _report=None, log=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __call__(self, fn):
            return fn

    def write_build_report(_path, _stages=None, _counts=None):
        return None

    def reset_timings():
        return None

C = 32.0          # grid cell (units)
STEP = 18.0       # walkable step
HEAD = 72.0       # head room a player needs
INCH = {"m": 39.3701, "cm": 0.393701, "in": 1.0}


# ===================================================================================================== mesh loading
def load_obj(path):
    """groups of triangles. When the file has vertex normals (vn), every face votes whether its winding agrees with
    them (area weighted): the importer then knows which way floors face without guessing."""
    verts, norms, groups, cur = [], [], {}, "mesh"
    votes = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("vn "):
                p = line.split()
                norms.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith(("o ", "g ")):
                cur = line[2:].strip() or "mesh"
            elif line.startswith("f "):
                idx, nidx = [], []
                for t in line.split()[1:]:
                    parts = t.split("/")
                    i = int(parts[0])
                    idx.append(i - 1 if i > 0 else len(verts) + i)
                    if len(parts) > 2 and parts[2]:
                        j = int(parts[2])
                        nidx.append(j - 1 if j > 0 else len(norms) + j)
                g = groups.setdefault(cur, [])
                for k in range(1, len(idx) - 1):
                    t = (verts[idx[0]], verts[idx[k]], verts[idx[k + 1]])
                    g.append(t)
                    if len(nidx) == len(idx):
                        nn = _norm(t)
                        if nn is not None:
                            vn = norms[nidx[0]]
                            d = nn[0] * vn[0] + nn[1] * vn[1] + nn[2] * vn[2]
                            v = votes.setdefault(cur, [0.0, 0.0])
                            v[0 if d >= 0 else 1] += nn[3]
    return [{"name": n, "tris": t, "vn_vote": votes.get(n)} for n, t in groups.items() if t]


def _qmat(q):
    x, y, z, w = q
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def _node_mat(n):
    if "matrix" in n:
        m = n["matrix"]       # column major
        return [[m[0], m[4], m[8], m[12]], [m[1], m[5], m[9], m[13]], [m[2], m[6], m[10], m[14]], [0, 0, 0, 1]]
    r = _qmat(n.get("rotation", [0, 0, 0, 1]))
    s = n.get("scale", [1, 1, 1])
    t = n.get("translation", [0, 0, 0])
    return [[r[i][0] * s[0], r[i][1] * s[1], r[i][2] * s[2], t[i]] for i in range(3)] + [[0, 0, 0, 1]]


def _mm(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def load_gltf(path):
    """.glb / .gltf: every mesh primitive (triangles) of every node, with the node transforms. Skins ignored."""
    raw = open(path, "rb").read()
    if raw[:4] == b"glTF":
        off, js, binc = 12, None, b""
        while off < len(raw):
            ln, typ = struct.unpack_from("<I4s", raw, off)
            chunk = raw[off + 8: off + 8 + ln]
            if typ == b"JSON":
                js = json.loads(chunk.decode("utf-8"))
            elif typ == b"BIN\x00":
                binc = chunk
            off += 8 + ln
        buffers = [binc]
    else:
        js = json.loads(raw.decode("utf-8"))
        buffers = []
        for b in js.get("buffers", []):
            buffers.append(open(os.path.join(os.path.dirname(path), b["uri"]), "rb").read())
    CT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def acc(i):
        a = js["accessors"][i]
        bv = js["bufferViews"][a["bufferView"]]
        fmt, sz = CT[a["componentType"]]
        nc = NC[a["type"]]
        stride = bv.get("byteStride") or sz * nc
        base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        buf = buffers[bv.get("buffer", 0)]
        return [struct.unpack_from("<" + fmt * nc, buf, base + k * stride) for k in range(a["count"])]

    out = []

    def walk(ni, parent):
        n = js["nodes"][ni]
        m = _mm(parent, _node_mat(n))
        if "mesh" in n:
            mesh = js["meshes"][n["mesh"]]
            tris = []
            for pr in mesh.get("primitives", []):
                if pr.get("mode", 4) != 4 or "POSITION" not in pr.get("attributes", {}):
                    continue
                pos = [tuple(m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + m[i][3] for i in range(3))
                       for p in acc(pr["attributes"]["POSITION"])]
                idx = [t[0] for t in acc(pr["indices"])] if "indices" in pr else list(range(len(pos)))
                for k in range(0, len(idx) - 2, 3):
                    tris.append((pos[idx[k]], pos[idx[k + 1]], pos[idx[k + 2]]))
            if tris:
                out.append({"name": n.get("name") or mesh.get("name") or "mesh%d" % ni, "tris": tris})
        for c in n.get("children", []):
            walk(c, m)

    ident = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    scene = js.get("scenes", [{}])[js.get("scene", 0)] if js.get("scenes") else {"nodes": list(range(len(js.get("nodes", []))))}
    for ni in scene.get("nodes", []):
        walk(ni, ident)
    return out


def load_mesh(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in IS.NATIVE_EXTS:          # read by import_sources.py, already in game units (inches, Z up)
        return IS.load_groups(path, log=lambda s: print("  " + s)), "z"
    if ext == ".obj":
        up = "y"
        with open(path, encoding="utf-8", errors="replace") as f:
            head = "".join(f.readline() for _ in range(12)).lower()
        if re.search(r"z[ -]?up|up[_ ]axis[: ]+z|husky", head):      # Husky (CoD map exporter) writes Z-up OBJs
            up = "z"
        return load_obj(path), up
    if ext in (".glb", ".gltf"):
        return load_gltf(path), "y"           # glTF is Y-up metres by definition
    if ext == ".fbx":
        raise SystemExit("FBX is a closed binary format: convert it to .glb first (Blender: File > Import FBX, "
                         "Export glTF; or FBX2glTF), then import the .glb.")
    raise SystemExit("unknown mesh type %s (use .obj, .glb or .gltf)" % ext)


def to_game(groups, up, units, header=""):
    """-> groups in game units (inches), Z up; units 'auto' = metres for a small model, else inches"""
    for g in groups:      # extractors sometimes write nan / inf vertices: drop those triangles
        g["tris"] = [t for t in g["tris"] if all(math.isfinite(v) for p in t for v in p)]
    groups[:] = [g for g in groups if g["tris"]]
    pts = [p for g in groups for t in g["tris"] for p in t]
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    diag = math.sqrt(sum((hi[i] - lo[i]) ** 2 for i in range(3)))
    if units == "auto":
        units = "m" if diag < 600 else "in"
    s = INCH[units]
    if up == "y":
        conv = lambda p: (p[0] * s, -p[2] * s, p[1] * s)
    else:
        conv = lambda p: (p[0] * s, p[1] * s, p[2] * s)
    for g in groups:
        g["tris"] = [tuple(conv(p) for p in t) for t in g["tris"]]
    return groups, units, round(diag, 2)


# ===================================================================================================== analysis
def _norm(t):
    a, b, c = t
    u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
    return (n[0] / ln, n[1] / ln, n[2] / ln, ln / 2.0) if ln > 1e-9 else None


def rasterize(groups, floor_sign=1.0):
    """samples every triangle every ~16 units -> floors[cell] = [z], occ[cell] = [z] (any surface)"""
    floors, occ = {}, {}
    sp = C / 2.0
    for g in groups:
        for t in g["tris"]:
            nn = _norm(t)
            if nn is None:
                continue
            a, b, c = t
            e = max(math.dist(a, b), math.dist(b, c), math.dist(c, a))
            n = max(1, int(math.ceil(e / sp)))
            fl = nn[2] * floor_sign > 0.7
            for i in range(n + 1):
                for j in range(n + 1 - i):
                    u, v = i / n, j / n
                    w = 1 - u - v
                    x = a[0] * w + b[0] * u + c[0] * v
                    y = a[1] * w + b[1] * u + c[1] * v
                    z = a[2] * w + b[2] * u + c[2] * v
                    k = (int(math.floor(x / C)), int(math.floor(y / C)))
                    occ.setdefault(k, []).append(z)
                    if fl:
                        floors.setdefault(k, []).append(z)
    return floors, occ


def infer_floor_sign(groups, facing="auto"):
    """Choose the dominant winding for floor triangles; exporters differ on face orientation."""
    if facing == "up":
        return 1.0
    if facing == "down":
        return -1.0
    # 11-29 map maker: the file's own vertex normals decide when it has them (our Radiant / Greyhound OBJ exports do);
    # without them OBJ / glTF are counter-clockwise by convention (+1). The old area vote ("area") is still available:
    # it picked "down" for the Kyber temple and the Mustafar export, which put the ground on ceilings.
    agree = sum((g.get("vn_vote") or [0.0, 0.0])[0] for g in groups)
    disagree = sum((g.get("vn_vote") or [0.0, 0.0])[1] for g in groups)
    if agree + disagree > 0:
        return 1.0 if agree >= disagree else -1.0
    if facing != "area":
        return 1.0
    up_area = down_area = 0.0
    for g in groups:
        for tri in g["tris"]:
            nn = _norm(tri)
            if nn is None or abs(nn[2]) <= 0.7:
                continue
            if nn[2] > 0:
                up_area += nn[3]
            else:
                down_area += nn[3]
    return -1.0 if down_area > up_area else 1.0


def walk_levels(floors, occ, ground, box):
    """walkable heights per cell: a floor surface (or the ground plane inside box) with HEAD clear above it"""
    lv = {}
    x0, y0, x1, y1 = box
    for i in range(x0, x1 + 1):
        for j in range(y0, y1 + 1):
            cand = sorted(set(round(z) for z in floors.get((i, j), [])))
            if ground is not None:
                cand.append(round(ground))
            o = occ.get((i, j), [])
            ok = []
            for z in sorted(set(cand)):
                if any(z + 10 < q < z + HEAD for q in o):
                    continue
                if ok and z - ok[-1] < 24:
                    continue
                ok.append(z)
            if ok:
                lv[(i, j)] = ok
    return lv


def islands(lv, start):
    """flood fill over (cell, level) with steps <= STEP -> list of islands {cells: {cell: z}}, the start's first"""
    seen = set()
    out = []
    keys = sorted(((k, z) for k, zs in lv.items() for z in zs),
                  key=lambda kz: (math.hypot(kz[0][0] - start[0], kz[0][1] - start[1]),
                                  abs(kz[1] - start[2]) if len(start) > 2 else 0))
    for k0, z0 in keys:
        if (k0, z0) in seen:
            continue
        isl, todo = {}, [(k0, z0)]
        seen.add((k0, z0))
        while todo:
            k, z = todo.pop()
            isl[k] = z
            for n in ((k[0] + 1, k[1]), (k[0] - 1, k[1]), (k[0], k[1] + 1), (k[0], k[1] - 1)):
                for zn in lv.get(n, ()):
                    if abs(zn - z) <= STEP and (n, zn) not in seen and n not in isl:
                        seen.add((n, zn))
                        todo.append((n, zn))
                        break
        out.append(isl)
    return out


def rects(cells):
    """greedy merge of a set of grid cells into axis-aligned rectangles (runs along x, then stacked along y)"""
    runs = {}
    for j in sorted(set(c[1] for c in cells)):
        xs = sorted(c[0] for c in cells if c[1] == j)
        s = p = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == p + 1:
                p = x
                continue
            runs.setdefault((s, p), []).append(j)
            if x is not None:
                s = p = x
    out = []
    for (s, p), js in runs.items():
        js.sort()
        a = b = js[0]
        for j in js[1:] + [None]:
            if j is not None and j == b + 1:
                b = j
                continue
            out.append((s, a, p, b))
            if j is not None:
                a = b = j
    return out


# ===================================================================================================== levels, zones, doors, pads
TIER_H = 1.0e9       # levels split where floors STACK (a cell holds one height per level), not by height bands
ASSUME_MIN = 256      # a level with no stairs found needs this many cells + a ceiling over 60% to get an assumed pad
MIN_LEVEL = 48        # cells (~48 x 32 x 32 = 49 000 sq units) for a level to count
ERODE = 3             # cells: passages up to ~2 x 3 x 32 = 192 wide close up when eroded -> zone borders
DOOR_MAX = 8          # a zone border of at most this many cells (256 units) is a doorway
ZONE_MIN = 160        # cells: smaller zones join their neighbour (no chain of doors along a corridor)
PRICES = [750, 1000, 1250, 1500, 2000]
NEI4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def level_graph(lv, start_node):
    """nodes (cell, z) joined by steps <= STEP. Same-tier joins make a LEVEL (connected component); joins across tiers
    (a ramp or stairs climbing more than TIER_H from the start floor) become LINKS between levels.
    -> comps [ {cell: z} ], comp index per node, links {(a, b): [(ka, za, kb, zb)]}"""
    base = start_node[1]
    tier = lambda z: int(math.floor((z - base + TIER_H / 2) / TIER_H))
    comp = {}
    comps = []
    nodes = [(k, z) for k, zs in lv.items() for z in zs]
    nodes.sort(key=lambda n: (n != start_node, ))
    links = {}
    for n0 in nodes:
        if n0 in comp:
            continue
        ci = len(comps)
        cells = {}
        comp[n0] = ci
        todo = [n0]
        t0 = tier(n0[1])
        while todo:
            k, z = todo.pop()
            if k in cells:
                continue
            cells[k] = z
            for dx, dy in NEI4:
                nk = (k[0] + dx, k[1] + dy)
                for zn in lv.get(nk, ()):
                    if abs(zn - z) <= STEP and (nk, zn) not in comp and tier(zn) == t0 and nk not in cells:
                        comp[(nk, zn)] = ci
                        todo.append((nk, zn))
                        break
        comps.append(cells)
    for (k, z), ci in comp.items():
        for dx, dy in NEI4:
            nk = (k[0] + dx, k[1] + dy)
            for zn in lv.get(nk, ()):
                cj = comp.get((nk, zn))
                if cj is not None and cj != ci and abs(zn - z) <= STEP:
                    key = (min(ci, cj), max(ci, cj))
                    links.setdefault(key, []).append((k, z, nk, zn) if ci < cj else (nk, zn, k, z))
    return comps, comp, links


def indoor_share(cells, occ):
    """share of a level's cells with geometry overhead (72..600 above): a floor indoors, not a roof"""
    n = 0
    for k, z in cells.items():
        if any(z + HEAD <= q <= z + 600 for q in occ.get(k, ())):
            n += 1
    return n / float(max(1, len(cells)))


def dist_inside(cells):
    """4-neighbour distance (in cells) from each cell to the nearest cell outside the set"""
    d = {}
    todo = []
    for k in cells:
        if any((k[0] + dx, k[1] + dy) not in cells for dx, dy in NEI4):
            d[k] = 1
            todo.append(k)
    i = 0
    while i < len(todo):
        k = todo[i]
        i += 1
        for dx, dy in NEI4:
            n = (k[0] + dx, k[1] + dy)
            if n in cells and n not in d:
                d[n] = d[k] + 1
                todo.append(n)
    return d


def zones_of(cells):
    """erode the level by ERODE cells: what is left falls apart at narrow passages -> one zone per core, every cell
    to its nearest core. -> {cell: zone index}, number of zones"""
    d = dist_inside(cells)
    core = {k for k, v in d.items() if v > ERODE}
    zid, nz = {}, 0
    for k0 in core:
        if k0 in zid:
            continue
        comp, todo = [], [k0]
        zid[k0] = -2
        while todo:
            k = todo.pop()
            comp.append(k)
            for dx, dy in NEI4:
                n = (k[0] + dx, k[1] + dy)
                if n in core and n not in zid:
                    zid[n] = -2
                    todo.append(n)
        if len(comp) >= 12:
            for k in comp:
                zid[k] = nz
            nz += 1
        else:
            for k in comp:
                del zid[k]
    if nz == 0:
        return {k: 0 for k in cells}, 1
    todo = [k for k, z in zid.items() if z >= 0]
    i = 0
    while i < len(todo):
        k = todo[i]
        i += 1
        for dx, dy in NEI4:
            n = (k[0] + dx, k[1] + dy)
            if n in cells and n not in zid:
                zid[n] = zid[k]
                todo.append(n)
    for k in cells:
        zid.setdefault(k, 0)
    # small zones (corridor segments, alcoves) join the neighbour they share the longest border with, so a corridor
    # does not turn into a chain of doors; then renumber 0..n-1
    while True:
        size = {}
        for z in zid.values():
            size[z] = size.get(z, 0) + 1
        if len(size) < 2:
            break
        small = min(size, key=lambda z: size[z])
        if size[small] >= ZONE_MIN:
            break
        border = {}
        for k, z in zid.items():
            if z != small:
                continue
            for dx, dy in NEI4:
                n = (k[0] + dx, k[1] + dy)
                if n in zid and zid[n] != small:
                    border[zid[n]] = border.get(zid[n], 0) + 1
        if not border:          # cannot happen in one connected level; stop rather than loop
            break
        into = max(border, key=lambda z: border[z])
        for k in [k for k, z in zid.items() if z == small]:
            zid[k] = into
    ren = {z: i for i, z in enumerate(sorted(set(zid.values())))}
    return {k: ren[z] for k, z in zid.items()}, len(ren)


def zone_borders(cells, zid):
    """{(za, zb): [(cell a, cell b)]} for adjacent cells in different zones"""
    out = {}
    for k in cells:
        for dx, dy in ((1, 0), (0, 1)):
            n = (k[0] + dx, k[1] + dy)
            if n in cells and zid[n] != zid[k]:
                a, b = zid[k], zid[n]
                out.setdefault((min(a, b), max(a, b)), []).append((k, n) if a < b else (n, k))
    return out


def door_from_border(pairs):
    """a doorway across a narrow zone border -> centre (x, y), runs along 'x' or 'y', width"""
    xs = [(a[0] + b[0] + 1) * C / 2.0 for a, b in pairs]
    ys = [(a[1] + b[1] + 1) * C / 2.0 for a, b in pairs]
    horiz = sum(1 for a, b in pairs if a[1] == b[1])    # neighbours side by side in x -> the border runs along y
    along = "y" if horiz >= len(pairs) / 2.0 else "x"
    span = (max(ys) - min(ys)) if along == "y" else (max(xs) - min(xs))
    return (sum(xs) / len(xs), sum(ys) / len(ys)), along, span + C + 32


def zone_prices(nz, borders, doors_between, start_zone):
    """0-1 BFS over the zone graph from the start zone: crossing a door costs one step -> BO3-style price per door"""
    adj = {z: [] for z in range(nz)}
    for (a, b), _p in borders.items():
        w = 1 if (a, b) in doors_between else 0
        adj[a].append((b, w))
        adj[b].append((a, w))
    dist = {start_zone: 0}
    dq = [start_zone]
    while dq:
        z = dq.pop(0)
        for n, w in adj[z]:
            nd = dist[z] + w
            if nd < dist.get(n, 1 << 30):
                dist[n] = nd
                if w:
                    dq.append(n)
                else:
                    dq.insert(0, n)
    return dist


def _holds_marker(cells, feats):
    """a level (cells: {cell: z}) holds a BO3 gameplay marker point (x, y, z) within 2 cells and 96 in height"""
    for p in feats:
        k = (int(math.floor(p[0] / C)), int(math.floor(p[1] / C)))
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                z = cells.get((k[0] + dx, k[1] + dy))
                if z is not None and abs(z - p[2]) < 96:
                    return True
    return False


def build_levels(lv, occ, start_node, room, log, named_doors=(), min_level=MIN_LEVEL, feats=()):
    """-> list of levels to keep: {cells, zid, nz, offset (dx, dy, dz), why}, pads, doors (world positions after the
    offsets), rooms seeds. The start level stays in place; every other level is moved onto the host ground beside it
    (BO7 has only the host's ground and navmesh) and joined by teleport pads at its ramps / stairs."""
    comps, comp, links = level_graph(lv, start_node)
    s0 = comp.get(start_node, 0)
    keep = {s0: "start"}
    # levels reached through ramps / stairs (links), breadth first from the start
    todo = [s0]
    while todo:
        a = todo.pop(0)
        for (x, y), ls in links.items():
            b = y if x == a else x if y == a else None
            if b is None or b in keep or len(comps[b]) < min_level:
                continue
            keep[b] = "ramp / stairs"
            todo.append(b)
    # levels with no stairs found: indoor floors get an assumed pad (lifts, ladders, jump-downs); roofs are skipped
    skipped = []
    for ci, cells in enumerate(comps):
        if ci in keep or len(cells) < min_level:
            continue
        if len(cells) >= ASSUME_MIN and indoor_share(cells, occ) >= 0.6:
            keep[ci] = "assumed (no stairs found)"
        elif feats and _holds_marker(cells, feats):
            # 11-30 (Origins / Kino lost their PaP + Double Tap): a level holding a BO3 gameplay marker (door / perk /
            # box / PaP / wall-buy) is kept even outdoors or without stairs; it gets an assumed pad
            keep[ci] = "assumed (holds a marker)"
        else:
            skipped.append(len(cells))
    log("levels: %d kept (%s), %d skipped as roofs / outside, %d tiny" % (
        len(keep), ", ".join("%d cells %s" % (len(comps[c]), w) for c, w in sorted(keep.items(), key=lambda kv: -len(comps[kv[0]])))[:300],
        len(skipped), sum(1 for c in comps if len(c) < min_level)))
    base_z = start_node[1]
    order = sorted(keep, key=lambda c: (c != s0, -len(comps[c])))
    placed = []          # (x0, y0, x1, y1) of in-place / placed levels, in cells
    offs = {}
    bb = lambda cells: (min(k[0] for k in cells), min(k[1] for k in cells), max(k[0] for k in cells), max(k[1] for k in cells))
    occupied, moved = set(), []
    zmed_of = {}
    for c in order:
        cells = comps[c]
        zs = sorted(cells.values())
        zmed_of[c] = zs[len(zs) // 2]
        if c == s0 or not any(k in occupied for k in cells):
            # the host has ONE ground: a level whose cells are free keeps its x / y and is brought to the start
            # floor's height
            offs[c] = (0, 0, float(base_z - zmed_of[c]) if c != s0 else 0.0)
            occupied |= set(cells)
        else:
            moved.append(c)
    # stacked levels: shelf-packed in rows south of the in-place layout (512 apart), so the whole map stays compact
    ib = bb(occupied)
    row_w = max(ib[2] - ib[0], 128)
    cx, top, row_h = ib[0], ib[1] - 16, 0
    for c in sorted(moved, key=lambda c: -len(comps[c])):
        b = bb(comps[c])
        w, h = b[2] - b[0] + 1, b[3] - b[1] + 1
        if cx > ib[0] and cx + w > ib[0] + row_w:
            top, cx, row_h = top - row_h - 16, ib[0], 0
        offs[c] = (cx - b[0], top - b[3], float(base_z - zmed_of[c]))
        cx += w + 16
        row_h = max(row_h, h)
    levels = []
    for c in order:
        cells = comps[c]
        zid, nz = zones_of(cells)
        levels.append({"comp": c, "cells": cells, "zid": zid, "nz": nz, "off": offs[c], "why": keep[c],
                       "moved": offs[c][:2] != (0, 0)})
    # pads: one per linked pair (the link nearest the middle of all its links), plus assumed ones
    pads = []
    idx = {lv_["comp"]: i for i, lv_ in enumerate(levels)}
    dists = {lv_["comp"]: dist_inside(lv_["cells"]) for lv_ in levels}
    for (a, b), ls in links.items():
        if a not in idx or b not in idx:
            continue
        mx = sum(l[0][0] for l in ls) / float(len(ls))
        my = sum(l[0][1] for l in ls) / float(len(ls))
        ka, za, kb, zb = min(ls, key=lambda l: (l[0][0] - mx) ** 2 + (l[0][1] - my) ** 2)
        ca, cb = comps[a], comps[b]
        ka = inward(ca, dists[a], ka)
        kb = inward(cb, dists[b], kb)
        pads.append({"a": (idx[a], ka, ca[ka]), "b": (idx[b], kb, cb[kb]), "dir": (kb[0] - ka[0], kb[1] - ka[1]),
                     "why": "ramp / stairs"})
    linked = {0}
    for p in pads:
        linked |= {p["a"][0], p["b"][0]}
    for i, L in enumerate(levels):
        if i in linked:
            continue
        # nearest kept level in 2D (by sampled cells), original positions
        best = None
        dl = dists[L["comp"]]
        mine = [kz for kz in L["cells"].items() if dl.get(kz[0], 0) >= 4][::4] or list(L["cells"].items())
        for j, M2 in enumerate(levels):
            if j == i or j not in linked:
                continue
            d2 = dists[M2["comp"]]
            theirs = [kz for kz in M2["cells"].items() if d2.get(kz[0], 0) >= 4][::4] or list(M2["cells"].items())
            for k, z in mine[:400]:
                for k2, z2 in theirs[:400]:
                    d = (k[0] - k2[0]) ** 2 + (k[1] - k2[1]) ** 2
                    if best is None or d < best[0]:
                        best = (d, j, k2, z2, k, z)
        if best:
            _d, j, k2, z2, k, z = best
            pads.append({"a": (j, k2, z2), "b": (i, k, z), "dir": (0, 0), "why": "assumed (no stairs found)"})
            linked.add(i)
    used = {}
    for pd in pads:
        for end in ("a", "b"):
            li, k, _z = pd[end]
            L = levels[li]
            near = used.setdefault(li, [])
            if any((k[0] - u[0]) ** 2 + (k[1] - u[1]) ** 2 < 36 for u in near):
                k = spread(L["cells"], dists[L["comp"]], k, near)
                pd[end] = (li, k, L["cells"][k])
            near.append(k)
    return levels, pads, len(skipped)


def thicken(r, cells, want=3, info=None):
    """a thin wall rectangle (1-2 cells) grows away from the walkable side to `want` cells, over cells that are not
    floor: BO7's player-solid tiles are 69-129 thick, centred on the box, so a 32-thick box would push half a tile
    into the corridor (and close passages under ~130 wide).
    info (dict, optional) gets: floor_side = (axis, +1 if the floor is on the + side else -1) when the floor is on ONE
    side only (the tiler then puts the tile flush with that face), back_free = free (non-floor) room behind the grown
    box in units, grown = cells added."""
    i0, j0, i1, j1 = r
    side = None
    grown = 0
    back = 0
    if j1 - j0 + 1 >= i1 - i0 + 1 and i1 - i0 + 1 < max(want, 3):     # runs along y: grow in x
        west = sum(1 for j in range(j0, j1 + 1) if (i0 - 1, j) in cells)
        east = sum(1 for j in range(j0, j1 + 1) if (i1 + 1, j) in cells)
        if east > 0 and west == 0:
            side = (0, 1)
        elif west > 0 and east == 0:
            side = (0, -1)
        while i1 - i0 + 1 < want:
            if east >= west and not any((i0 - 1, j) in cells for j in range(j0, j1 + 1)):
                i0 -= 1
                grown += 1
            elif west > east and not any((i1 + 1, j) in cells for j in range(j0, j1 + 1)):
                i1 += 1
                grown += 1
            else:
                break
        if side:
            for k in range(1, 9):       # free cells behind the grown box (the tile may stick out there)
                col = (i0 - k) if side[1] > 0 else (i1 + k)
                if any((col, j) in cells for j in range(j0, j1 + 1)):
                    break
                back = k
    elif i1 - i0 + 1 > j1 - j0 + 1 and j1 - j0 + 1 < max(want, 3):   # runs along x: grow in y
        south = sum(1 for i in range(i0, i1 + 1) if (i, j0 - 1) in cells)
        north = sum(1 for i in range(i0, i1 + 1) if (i, j1 + 1) in cells)
        if north > 0 and south == 0:
            side = (1, 1)
        elif south > 0 and north == 0:
            side = (1, -1)
        while j1 - j0 + 1 < want:
            if north >= south and not any((i, j0 - 1) in cells for i in range(i0, i1 + 1)):
                j0 -= 1
                grown += 1
            elif south > north and not any((i, j1 + 1) in cells for i in range(i0, i1 + 1)):
                j1 += 1
                grown += 1
            else:
                break
        if side:
            for k in range(1, 9):
                row = (j0 - k) if side[1] > 0 else (j1 + k)
                if any((i, row) in cells for i in range(i0, i1 + 1)):
                    break
                back = k
    if info is not None:
        info.update({"floor_side": list(side) if side else None, "back_free": back * C, "grown": grown})
    return (i0, j0, i1, j1)


def inward(cells, dist, k, need=4):
    """the nearest cell to k (within the level) at least `need` cells from its edge: pads must not sit under the
    wall tiles that stick out of the walls"""
    if dist.get(k, 0) >= need:
        return k
    seen, todo = {k}, [k]
    best = k
    i = 0
    while i < len(todo) and i < 20000:
        c = todo[i]
        i += 1
        if dist.get(c, 0) >= need:
            return c
        if dist.get(c, 0) > dist.get(best, 0):
            best = c
        for dx, dy in NEI4:
            n = (c[0] + dx, c[1] + dy)
            if n in cells and n not in seen:
                seen.add(n)
                todo.append(n)
    return best


def spread(cells, dist, k, used, need=4, gap=6):
    """nearest cell to k that is `need` cells inside the level and `gap` cells from every pad end already there"""
    seen, todo, i = {k}, [k], 0
    while i < len(todo) and i < 40000:
        c = todo[i]
        i += 1
        if dist.get(c, 0) >= need and all((c[0] - u[0]) ** 2 + (c[1] - u[1]) ** 2 >= gap * gap for u in used):
            return c
        for dx, dy in NEI4:
            n = (c[0] + dx, c[1] + dy)
            if n in cells and n not in seen:
                seen.add(n)
                todo.append(n)
    return k


def shift_cell(L, k):
    return (k[0] + L["off"][0], k[1] + L["off"][1])


def cell_xyz(L, k, z):
    s = shift_cell(L, k)
    return [(s[0] + 0.5) * C, (s[1] + 0.5) * C, z + L["off"][2]]


# ===================================================================================================== props
def match_prop(tris, name, bo7map, cache={}):
    """BO7 stand-in by shape + size: prop_match's own describe() + score_pair() on the host's loadable props"""
    try:
        import prop_match as PM
    except Exception as e:  # noqa: BLE001
        return {"bo7_model": "", "score": 0, "why": "prop_match unavailable: %s" % e}
    if bo7map not in cache:
        try:
            props = PM.load_bo7(bo7map)
            cache[bo7map] = [p for p in props if not PM.MATCH_JUNK.search(p["name"])]
        except Exception as e:  # noqa: BLE001
            cache[bo7map] = []
            print("  prop catalog for %s unavailable: %s" % (bo7map, e))
    pos, tri = [], []
    for t in tris:
        tri.append((len(pos), len(pos) + 1, len(pos) + 2))
        pos += list(t)
    d3 = PM.describe([dict(pos=pos, uv=[], tris=tri, tuv=[], mat=name, tex=None, alpha="opaque", vflip=True)], name)
    if not d3:
        return {"bo7_model": "", "score": 0, "why": "empty"}
    d3["category"] = PM.category(name)
    tok = PM.tokens(name)
    best = None
    for p in cache[bo7map]:
        if not 0.25 <= max(d3["size"]) / max(max(p["size"]), 0.5) <= 4.0:
            continue
        try:
            r = PM.score_pair(d3, tok, p, "")
        except Exception:  # noqa: BLE001
            r = None
        if r and (best is None or r["score"] > best["score"]):
            best = r
    if not best:
        return {"bo7_model": "", "score": 0, "why": "no BO7 prop of that size", "size": d3["size"]}
    best["size"] = d3["size"]
    return best


# ===================================================================================================== import
def key_of(s):
    k = re.sub(r"[^a-z0-9_]", "_", os.path.splitext(os.path.basename(s))[0].lower())
    return ("imp_" + re.sub(r"_+", "_", k).strip("_"))[:40].rstrip("_")


# hosts never picked by the host search (11-30: the depth-relative push rule let a Rex Infernus class through; the
# map crashes in Directed mode and its pushes had a weak control)
EXCLUDED_HOSTS = {"zm_sat_scarab": "Rex Infernus: no firm wall class (weak push control) and Directed mode crashes"}


def probed_hosts(log=print):
    """every BO7 map with a VALID geo probe (shared folder + the per-map folders of probe v0.9)"""
    names = set()
    for d in [M.PROBE_DIR] + [os.path.join(M.KRONOS, x) for x in (os.listdir(M.KRONOS) if os.path.isdir(M.KRONOS) else [])
                              if x.startswith("geo_port_probe_") and x != "geo_port_probe_cfg"]:
        if os.path.isdir(d):
            names |= {fn[:-5] for fn in os.listdir(d) if fn.endswith(".json") and fn.startswith("zm_")}
    out = []
    for n in sorted(names):
        if n in EXCLUDED_HOSTS:
            log("host %s skipped: %s" % (n, EXCLUDED_HOSTS[n]))
            continue
        ok, why = M.probe_valid(n)
        if ok:
            try:      # a host needs at least one brush class that stopped the player (11-30: Rex Infernus has none)
                geo.load_catalog(M.probe_path(n), False)
            except SystemExit as e:
                ok, why = False, "no wall class: %s" % str(e)[-70:]
        if ok:
            out.append(n)
        else:
            log("host %s skipped: %s" % (n, why))
    return out


def source_asset_manifest(mesh_path, marker_path=None, markers=None):
    """Keep source dependencies discoverable. These files are references only; BO7 does not load them."""
    mesh_dir = os.path.dirname(os.path.abspath(mesh_path))
    assets = {}

    def add(path, kind, ref_dir=None, embedded=False):
        if embedded:
            key = "embedded:" + path
            rec = assets.setdefault(key, {"path": path, "kinds": [], "embedded": True,
                                          "exists": True, "bytes": None,
                                          "runtime": "reference_only_not_loaded_by_bo7"})
        else:
            ref_dir = ref_dir or mesh_dir
            full = os.path.abspath(path if os.path.isabs(path) else os.path.join(ref_dir, path))
            try:
                rel = os.path.relpath(full, mesh_dir).replace("\\", "/")
            except ValueError:
                rel = os.path.basename(full)
            exists = os.path.isfile(full)
            size = os.path.getsize(full) if exists else None
            key = os.path.normcase(full)
            rec = assets.setdefault(key, {"path": rel, "kinds": [], "embedded": False,
                                          "exists": exists, "bytes": size,
                                          "runtime": "reference_only_not_loaded_by_bo7" if exists else "missing_source_file"})
        if kind not in rec["kinds"]:
            rec["kinds"].append(kind)

    def add_uri(uri, kind, ref_dir):
        if uri.startswith("data:"):
            add(kind + ":embedded", kind, embedded=True)
        elif "://" in uri:
            key = "uri:" + uri
            rec = assets.setdefault(key, {"path": uri, "kinds": [], "embedded": False,
                                          "exists": None, "bytes": None,
                                          "runtime": "external_reference_not_downloaded"})
            if kind not in rec["kinds"]:
                rec["kinds"].append(kind)
        else:
            add(unquote(uri), kind, ref_dir)

    def texture_name(args):
        fixed = {"-blendu": 1, "-blendv": 1, "-cc": 1, "-clamp": 1, "-texres": 1,
                 "-bm": 1, "-imfchan": 1, "-type": 1, "-mm": 2}
        variable = {"-o", "-s", "-t"}
        i = 0
        while i < len(args):
            opt = args[i].lower()
            if opt in fixed:
                i += 1 + fixed[opt]
            elif opt in variable:
                i += 1
                used = 0
                while i < len(args) and used < 3:
                    try:
                        float(args[i])
                    except ValueError:
                        break
                    i += 1
                    used += 1
            elif opt.startswith("-"):
                i += 1
            else:
                break
        return " ".join(args[i:]).strip() if i < len(args) else ""

    def gltf_doc(path):
        with open(path, "rb") as f:
            raw = f.read()
        if raw[:4] != b"glTF":
            return json.loads(raw.decode("utf-8"))
        off = 12
        while off + 8 <= len(raw):
            length, kind = struct.unpack_from("<I4s", raw, off)
            chunk = raw[off + 8:off + 8 + length]
            if kind == b"JSON":
                return json.loads(chunk.decode("utf-8"))
            off += 8 + length
        return {}

    def scan(path, source_dir=None):
        source_dir = source_dir or mesh_dir
        full = path if os.path.isabs(path) else os.path.join(source_dir, path)
        ext = os.path.splitext(path)[1].lower()
        if ext == ".obj":
            try:
                with open(full, encoding="utf-8", errors="replace") as f:
                    mtls = [m for line in f if line.lower().startswith("mtllib ")
                            for m in shlex.split(line[7:].strip(), posix=True)]
            except (OSError, ValueError):
                return
            for mtl in mtls:
                add(mtl, "material_library", os.path.dirname(full))
                mtl_full = os.path.join(os.path.dirname(full), mtl)
                if not os.path.isfile(mtl_full):
                    continue
                try:
                    with open(mtl_full, encoding="utf-8", errors="replace") as f:
                        for line in f:
                            parts = line.strip().split(None, 1)
                            if len(parts) != 2:
                                continue
                            command = parts[0].lower()
                            if not (command.startswith("map_") or command in ("bump", "norm", "disp", "decal")):
                                continue
                            try:
                                args = shlex.split(parts[1], posix=True)
                            except ValueError:
                                args = parts[1].split()
                            tex = texture_name(args)
                            if tex:
                                add(tex, "texture", os.path.dirname(mtl_full))
                except OSError:
                    pass
        elif ext in (".gltf", ".glb"):
            try:
                doc = gltf_doc(full)
            except (OSError, ValueError, struct.error):
                return
            for i, image in enumerate(doc.get("images", [])):
                uri = image.get("uri")
                if uri:
                    add_uri(uri, "texture", os.path.dirname(full))
                elif "bufferView" in image:
                    add("image:%d:bufferView:%s" % (i, image["bufferView"]), "embedded_texture", embedded=True)
            for i, buf in enumerate(doc.get("buffers", [])):
                uri = buf.get("uri")
                if uri:
                    add_uri(uri, "mesh_buffer", os.path.dirname(full))
                else:
                    add("buffer:%d" % i, "embedded_mesh_buffer", embedded=True)

    mesh_abs = os.path.abspath(mesh_path)
    add(mesh_abs, "source_mesh")
    scan(mesh_abs)
    if marker_path:
        add(os.path.abspath(marker_path), "marker_metadata")
    marker_dir = os.path.dirname(os.path.abspath(marker_path)) if marker_path else mesh_dir
    for prop in (markers or {}).get("props", []):
        prop_mesh = prop.get("mesh") if isinstance(prop, dict) else None
        if prop_mesh:
            add(prop_mesh, "marker_prop_mesh", marker_dir)
            scan(prop_mesh, marker_dir)
    rows = sorted(assets.values(), key=lambda a: (a["path"].lower(), a["kinds"]))
    return {"format": "blackwing_source_asset_manifest", "version": 1,
            "paths_relative_to": "directory_of_import.source",
            "runtime": "reference_only_not_loaded_by_bo7",
            "note": "Source files are recorded for conversion and review. The current BO7 import pack does not load source meshes, materials, or textures.",
            "assets": rows,
            "summary": {"files_found": sum(1 for a in rows if a["exists"] and not a["embedded"]),
                        "files_missing": sum(1 for a in rows if a["exists"] is False),
                        "external_references": sum(1 for a in rows if a["exists"] is None),
                        "embedded_assets": sum(1 for a in rows if a["embedded"])}}


# working machines (perks / box / Pack-a-Punch / wall-buys) of an imported map: BO3-style names of mesh groups or marker
# props with a "kind". They become use points in the import pack (gp_<key>_ip_mach*), not shape-matched props.
MACHINE_KINDS = [("pap", r"pack_?a_?punch|packapunch|weapon_upgrade"), ("box", r"magic_?box|mystery_?box|treasure_chest"),
                 ("perk", r"vending|perk_?machine|perkacola")]
MACHINE_COST = {"box": 950, "pap": 5000, "perk": 0}
MACHINE_MARK = {"perk": "sat_zm_large_ammo_crate", "wallbuy": "military_dom_flag_neutral",
                "box": "military_loot_crate_01_br", "pap": "sat_storage_steel_drum_rusted_01"}   # Every mode / all maps
# 12-01 BO3-STYLE MACHINES (claude-sr-machines): the real BO7 (BO6 t10 / sat) machine models every zombies host loads
# (data\prop_match\bo7_catalog_zm_sat_*.json lists all three on all 6 hosts). A perk gets its own BO6 machine from
# data\prop_match\lookalike_gameplay.json (perk_machine.perks.<id>.bo7_model_on) when listed, else the Juggernog one.
MACHINE_LOOK = {"perk": "t10_zm_machine_juggernog_on", "box": "sat_zm_mystery_box_base", "pap": "sat_zm_pap_clean_falloff"}
# model front, degrees from the model's +X: BO7 perk machines / PaP are thin in X (front +X, IW convention); the box is
# long in X so its front is a long side (+Y). Row yaw = facing - front. Facing = record "facing" (degrees, the way the
# front looks, layout frame) else the project convention yaw + 90 (map_buyables SIDE_YAW: yaw 0 = front looks +Y).
MACHINE_FRONT = {"sat_zm_mystery_box_base": 90.0, "sat_zm_mystery_box": 90.0}
# hudoutline colours BO7 has (phantom_menu uses all seven); used for the perk's colour glow near players
OUTLINE_COLOURS = ("red", "orange", "yellow", "green", "cyan", "blue", "purple")
PERK_FROM_NAME = [(r"revive", "Quick Revive"), (r"jugg", "Juggernog"), (r"doubletap|double_tap", "Double Tap"),
                  (r"sleight|speed_?cola", "Speed Cola"), (r"marathon|stamin", "Stamin-Up"), (r"deadshot", "Deadshot"),
                  (r"mule", "Mule Kick"), (r"phd|flopper", "PhD Flopper"), (r"widow", "Widow's Wine"),
                  (r"cherry", "Electric Cherry"), (r"three_?gun", "Mule Kick"), (r"vending_ads|_ads_|_ads$", "Deadshot")]


def machine_kind(name):
    n = (name or "").lower()
    for k, rx in MACHINE_KINDS:
        if re.search(rx, n):
            return k
    return None


def perk_from_name(name):
    for rx, nm in PERK_FROM_NAME:
        if re.search(rx, (name or "").lower()):
            return nm
    return re.sub(r"^(p7_)?zm_?(vending_)?|__\d+$", "", name or "perk") or "perk"


def add_machine(proj, kind, pos, yaw=0.0, what="", price=None, bo7_model="", name=""):
    """perk -> proj perks, box / pap / wall-buy -> proj buys (the Harvest project lists use the same records)"""
    rid = M.nearest_room(proj["rooms"], pos[0], pos[1]) if proj.get("rooms") else ""
    pos = [round(float(v), 1) for v in pos]
    if kind == "perk":
        nm = what or perk_from_name(name)
        proj["perks"].append({"id": "perk%d" % (len(proj["perks"]) + 1), "perk": re.sub(r"[^a-z]", "_", nm.lower()),
                              "name": nm, "pos": pos, "yaw": float(yaw), "room": rid, "bo7_model": bo7_model,
                              "from": name})
        return
    kk = {"box": "mystery box", "pap": "pap", "wallbuy": "wall-buy", "wall-buy": "wall-buy"}.get(kind, kind)
    proj["buys"].append({"id": "buy%d" % (len(proj["buys"]) + 1), "kind": kk, "what": what,
                         "price": int(price if price is not None else MACHINE_COST.get(kind, 1000)), "pos": pos,
                         "yaw": float(yaw), "room": rid, "bo7_model": bo7_model, "from": name})


def import_mesh(path, name=None, title=None, units="auto", up="auto", markers=None, host="auto", margin=384.0,
                fence=True, room=1024.0, prop_max=118.0, floor_facing="auto", area=None, ground_plane="auto",
                log=print, wall_cells=3):
    t0 = time.time()
    groups, up0 = load_mesh(path)
    if not groups or not any(g.get("tris") for g in groups):
        raise SystemExit("No triangle geometry found in the selected mesh. Export a level mesh as OBJ, GLB, or glTF.")
    up = up0 if up == "auto" else up
    if os.path.splitext(path)[1].lower() in IS.NATIVE_EXTS:
        units = "in"                   # import_sources.load_groups returns game units
    groups, units, diag = to_game(groups, up, units)
    ntris = sum(len(g["tris"]) for g in groups)
    log("mesh %s: %d groups, %d triangles, units %s, up %s (source diagonal %s)" % (path, len(groups), ntris, units, up, diag))
    mk = {}
    if markers:
        try:
            with open(markers, encoding="utf-8") as f:
                mk = json.load(f)
        except (OSError, ValueError) as e:
            raise SystemExit("Could not read markers JSON %s: %s" % (markers, e))
        if not isinstance(mk, dict):
            raise SystemExit("Markers JSON must be an object with optional player_start, zombie_spawns, doors, and props fields.")
    asset_manifest = source_asset_manifest(path, markers, mk)
    log("source assets: %d found, %d missing, %d embedded; references only (not loaded in BO7)" % (
        asset_manifest["summary"]["files_found"], asset_manifest["summary"]["files_missing"],
        asset_manifest["summary"]["embedded_assets"]))
    mconv = (lambda p: [float(v) for v in p]) if mk.get("units", "game") == "game" else \
        (lambda p: list(to_game([{"name": "m", "tris": [(tuple(p), tuple(p), tuple(p))]}], up, mk["units"])[0][0]["tris"][0][0]))
    # play area (game units x0 y0 x1 y1): only triangles whose middle is inside (big backdrops / terrain cut away)
    area = area or mk.get("area")       # 11-30: the command line's --area beats the markers file
    if area:
        x0a, y0a, x1a, y1a = [float(v) for v in area]
        for g in groups:
            g["tris"] = [t for t in g["tris"] if x0a <= (t[0][0] + t[1][0] + t[2][0]) / 3.0 <= x1a
                         and y0a <= (t[0][1] + t[1][1] + t[2][1]) / 3.0 <= y1a]
        groups[:] = [g for g in groups if g["tris"]]
        log("area %s: %d triangles left" % (area, sum(len(g["tris"]) for g in groups)))
    # door meshes by name (Radiant script_brushmodel door_*, Unreal BP_Door*, Frostbite *door*): thin upright slabs.
    # Token match only (MIC.is_door_group): "outdoor" / "indoor" ground groups are NOT doors.
    named_doors = []
    for g in list(groups):
        if not MIC.is_door_group(g["name"]):
            continue
        pts = [q for t in g["tris"] for q in t]
        lo_, hi_ = [min(q[i] for q in pts) for i in range(3)], [max(q[i] for q in pts) for i in range(3)]
        ex, ey, ez = hi_[0] - lo_[0], hi_[1] - lo_[1], hi_[2] - lo_[2]
        if min(ex, ey) <= 48 and max(ex, ey) >= 48 and ez >= 64:
            named_doors.append({"name": g["name"], "center": [(lo_[0] + hi_[0]) / 2, (lo_[1] + hi_[1]) / 2],
                                "lo_z": lo_[2], "along": "x" if ex >= ey else "y", "width": max(ex, ey)})
            groups.remove(g)
    if named_doors:
        log("door meshes: %d (%s)" % (len(named_doors), ", ".join(d["name"] for d in named_doors)[:200]))

    # structure vs props: small separate groups are props (BO7 props never block, so they get no walls)
    def bbox(tris):
        pts = [p for t in tris for p in t]
        return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]
    struct_g, prop_g = [], []
    for g in groups:
        lo, hi = bbox(g["tris"])
        g["lo"], g["hi"] = lo, hi
        (prop_g if len(groups) > 1 and max(hi[i] - lo[i] for i in range(3)) < prop_max else struct_g).append(g)
    mk_points = []        # marker props with no mesh: {"pos", "yaw", "bo7_model" and / or "kind" (perk|box|pap|wallbuy), ...}
    for _pi, mp in enumerate(mk.get("props", [])):
        if not isinstance(mp, dict):
            raise SystemExit("Invalid markers props[%d]: marker is not an object (got %s)" % (_pi, str(mp)[:80]))
        if not mp.get("mesh"):
            mk_points.append(mp)
            continue
        gs, _u = load_mesh(mp["mesh"])
        gs, _units, _d = to_game(gs, mp.get("up", up0), mp.get("units", units))
        tris = [t for g in gs for t in g["tris"]]
        lo, hi = bbox(tris)
        c = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]
        at = MIC.marker_pos(mconv, mp, MIC.marker_label(mp, "prop", _pi))
        yaw = float(mp.get("yaw", 0))
        moved = []
        for t in tris:
            moved.append(tuple(tuple(at[i] + v for i, v in enumerate(geo.rot_z((p[0] - c[0], p[1] - c[1], p[2] - c[2]), yaw)))
                               for p in t))
        nm = os.path.splitext(os.path.basename(mp["mesh"]))[0]
        g = {"name": nm, "tris": moved, "marker": True}
        g["lo"], g["hi"] = bbox(moved)
        prop_g.append(g)
    st = [p for g in struct_g for t in g["tris"] for p in t]
    if not st:
        raise SystemExit("All mesh groups were classified as small props; include a structural level mesh or raise the prop-size threshold.")
    lo = [min(p[i] for p in st) for i in range(3)]
    hi = [max(p[i] for p in st) for i in range(3)]
    floor_sign = infer_floor_sign(struct_g, floor_facing)
    log("floor winding: %s (override: %s)" % ("up" if floor_sign > 0 else "down", floor_facing))
    floors, occ = rasterize(struct_g, floor_sign)
    # ground = the lowest floor height that holds a real share of the floor area (foundations and backdrops often reach
    # far below the walkable ground, so the mesh's lowest point is not it); cells with no floor around the structure
    # stand on the host's own ground at this height
    hist = {}
    for zs in floors.values():
        for z in set(int(z // 16) for z in zs):
            hist[z] = hist.get(z, 0) + 1
    if hist:
        top = max(hist.values())
        ground = min(b for b, n in hist.items() if n >= 0.25 * top) * 16.0
        near = [z for zs in floors.values() for z in zs if ground - 8 <= z <= ground + 24]
        ground = sorted(near)[len(near) // 2] if near else ground
    else:
        ground = lo[2]
    log("ground height %.0f (mesh z %.0f .. %.0f)" % (ground, lo[2], hi[2]))
    box = (int(math.floor((lo[0] - margin) / C)), int(math.floor((lo[1] - margin) / C)),
           int(math.floor((hi[0] + margin) / C)), int(math.floor((hi[1] + margin) / C)))
    cover = len(floors) / float(max(1, (box[2] - box[0] + 1) * (box[3] - box[1] + 1)))
    use_ground = ground_plane == "on" or (ground_plane == "auto" and cover < 0.5)
    log("floor cover %.0f%% of the area -> %s" % (100 * cover, "host ground plane added around the structure" if use_ground
                                                   else "no ground plane (the level has its own floors)"))
    lv = walk_levels(floors, occ, ground if use_ground else None, box)
    # start: marker snapped to nearby walkable ground, else the ground cell nearest the structure centre.
    if not lv:
        raise SystemExit("No walkable floor cells found. Check the export, units/up axis, and floor-facing setting; use a separate marker file if needed.")
    marker_start = mk.get("player_start")
    if marker_start is not None:
        try:
            marker = mconv(marker_start)
            if len(marker) < 3 or not all(math.isfinite(float(v)) for v in marker[:3]):
                raise ValueError("expected three finite coordinates")
        except (KeyError, TypeError, ValueError, IndexError) as e:
            raise SystemExit("Invalid markers player_start: %s" % e)
        target = (int(math.floor(marker[0] / C)), int(math.floor(marker[1] / C)))
        sk = target if target in lv else min(lv, key=lambda k: (k[0] - target[0]) ** 2 + (k[1] - target[1]) ** 2)
        sz = min(lv[sk], key=lambda z: abs(z - marker[2]))
        snap = math.hypot((sk[0] + 0.5) * C - marker[0], (sk[1] + 0.5) * C - marker[1])
        if snap > 4 * C or abs(sz - marker[2]) > 4 * C:
            raise SystemExit("Markers player_start is too far from walkable geometry (%.0f units horizontal, %.0f vertical). Move it onto a floor surface or remove it to use automatic placement." % (snap, abs(sz - marker[2])))
        sp = [(sk[0] + 0.5) * C, (sk[1] + 0.5) * C, sz]
        log("player start marker snapped %.0f units to walkable floor" % snap)
    else:
        mid = ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0)
        cand = [k for k, zs in lv.items() if abs(zs[0] - ground) < 1 and all(
            (k[0] + dx, k[1] + dy) in lv for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2))]
        if not cand:
            cand = [k for k, zs in lv.items() if abs(zs[0] - ground) < 1]
        if not cand:
            raise SystemExit("No safe start cell found on the detected ground. Add a player_start marker on a walkable floor.")
        sk = min(cand, key=lambda k: (k[0] * C - mid[0]) ** 2 + (k[1] * C - mid[1]) ** 2)
        sp = [(sk[0] + 0.5) * C, (sk[1] + 0.5) * C, lv[sk][0]]
    sz0 = min(lv[sk], key=lambda z: abs(z - sp[2]))
    # BO3 gameplay markers (doors, machines): the levels holding them are kept (build_levels feats)
    feats = []
    # Fail fast on a bad marker pos (was: silently skipped here, then a raw KeyError / TypeError /
    # IndexError at the doors / props loops below, after the expensive room + wall build). Same clear
    # error as player_start, naming the marker.
    for _di, md in enumerate(mk.get("doors", [])):
        feats.append(MIC.marker_pos(mconv, md, MIC.marker_label(md, "door", _di)))
    for _fi, mp in enumerate(mk.get("props", [])):
        if (mp.get("kind") or "").lower().replace("-", "") in ("perk", "box", "pap", "wallbuy"):
            feats.append(MIC.marker_pos(mconv, mp, MIC.marker_label(mp, "prop", _fi)))
    levels, pads, nskip = build_levels(lv, occ, (sk, sz0), room, log, feats=feats)
    big = max(levels, key=lambda L: len(L["cells"]))
    if marker_start is None and len(levels[0]["cells"]) < 0.2 * len(big["cells"]):
        # the automatic start landed on a small floor (a lower deck / a pit): start in the middle of the BIGGEST level
        # instead (11-30 Tantive IV: start on a 579-cell lower floor, the ship's main deck (12 253 cells) behind a pad)
        cells = big["cells"]
        d = dist_inside(cells)
        mx = sum(k[0] for k in cells) / float(len(cells))
        my = sum(k[1] for k in cells) / float(len(cells))
        cand = [k for k in cells if d.get(k, 0) >= 3] or list(cells)
        sk = min(cand, key=lambda k: (k[0] - mx) ** 2 + (k[1] - my) ** 2)
        sz0 = cells[sk]
        sp = [(sk[0] + 0.5) * C, (sk[1] + 0.5) * C, sz0]
        log("start moved to the biggest level (%d cells) at %d %d" % (len(cells), sp[0], sp[1]))
        levels, pads, nskip = build_levels(lv, occ, (sk, sz0), room, log, feats=feats)
    main = levels[0]["cells"]
    key = name or key_of(path)
    proj = {"format": "blackwing_map_maker", "version": 1, "map": key, "title": title or key, "bo7map": "",
            "bo7_title": "", "builder": "import_pack", "base_plan": None, "made": M.now(), "saved": "",
            "import": {"source": path, "units": units, "up": up, "triangles": ntris, "groups": len(groups),
                       "structure_groups": len(struct_g), "prop_groups": len(prop_g), "markers": markers,
                       "floor_facing": floor_facing, "floor_winding": "up" if floor_sign > 0 else "down",
                       "margin": margin, "fence": fence, "room_cell": room, "grid": C,
                       "walkable_cells": sum(len(L["cells"]) for L in levels), "start_level_cells": len(main),
                       "levels": [{"cells": len(L["cells"]), "zones": L["nz"], "why": L["why"], "moved": L["moved"],
                                   "offset": [L["off"][0] * C, L["off"][1] * C, L["off"][2]]} for L in levels],
                       "skipped_levels": nskip, "named_doors": len(named_doors), "area": area,
                       "source_asset_manifest": asset_manifest},
            "anchor_bo3": [round(sp[0], 1), round(sp[1], 1), round(sp[2], 1)], "anchor_bo7": [0, 0, 0], "yaw": 0,
            "anchor_note": "", "budget": {"cap": 820, "base": 503, "visible": 0, "radius": 600, "layers": "props"},
            "rooms": [], "walls": [], "doors": [], "pads": [], "buys": [], "perks": [], "zombie_spawns": [],
            "player_spawns": [], "props": [], "asset_overrides": {}, "log": ["%s imported from %s" % (M.now(), path)]}
    # rooms: each level's zones (cut at narrow passages), cut again into streaming cells of `room`
    room_of = {}
    for li, L in enumerate(levels):
        chunks = {}
        for k, z in L["cells"].items():
            s = shift_cell(L, k)
            chunks.setdefault((L["zid"][k], int(math.floor(s[0] * C / room)), int(math.floor(s[1] * C / room))), {})[k] = z
        for (zi, _cx, _cy), cells in sorted(chunks.items()):
            sh = [shift_cell(L, k) for k in cells]
            zs = sorted(cells.values())
            rid = "r%02d" % len(proj["rooms"])
            proj["rooms"].append({"id": rid, "name": "Level %d zone %d" % (li, zi + 1), "zone": "zone_l%d_z%d" % (li, zi),
                                  "level": li, "bounds": {"x0": min(s[0] for s in sh) * C, "y0": min(s[1] for s in sh) * C,
                                                          "x1": (max(s[0] for s in sh) + 1) * C,
                                                          "y1": (max(s[1] for s in sh) + 1) * C,
                                                          "floor_z": zs[len(zs) // 2] + L["off"][2],
                                                          "ceiling_z": zs[-1] + L["off"][2] + 256}})
            for k in cells:
                room_of[(li, k)] = rid
    # walls: blocked neighbours of each level (geometry in the way), plus a fence where its floor just ends
    nwall, nblocked, nedge = 0, 0, 0
    for li, L in enumerate(levels):
        cells = L["cells"]
        blocked, edge = {}, {}
        for k, z in cells.items():
            for dx, dy in NEI4:
                n = (k[0] + dx, k[1] + dy)
                if n in cells:
                    continue
                if any(z + 10 < q < z + HEAD for q in occ.get(n, [])) or any(z + STEP < q for q in lv.get(n, []) if q < z + HEAD):
                    blocked.setdefault(n, []).append((z, room_of[(li, k)]))
                elif fence:
                    edge.setdefault(n, []).append((z, room_of[(li, k)]))
        nblocked += len(blocked)
        nedge += len(edge)
        by_room = {}
        for src, dct in (("imported", blocked), ("fence", edge)):
            for n, zr in dct.items():
                z, rid = max(zr)
                by_room.setdefault((rid, src), {})[n] = z
        for (rid, src), wc in by_room.items():
            for r_ in rects(set(wc)):
                tinfo = {}
                i0, j0, i1, j1 = thicken(r_, cells, wall_cells, tinfo)
                fz = max(wc[(i, j)] for i in range(i0, i1 + 1) for j in range(j0, j1 + 1) if (i, j) in wc)
                top = max([q for i in range(i0, i1 + 1) for j in range(j0, j1 + 1) for q in occ.get((i, j), []) if q > fz]
                          or [fz + 256])
                h = min(256.0, max(HEAD + 24, top - fz))
                ox, oy, oz = L["off"]
                cx, cy = (i0 + i1 + 1 + 2 * ox) * C / 2.0, (j0 + j1 + 1 + 2 * oy) * C / 2.0
                hx, hy = (i1 - i0 + 1) * C / 2.0, (j1 - j0 + 1) * C / 2.0
                fz += oz
                rfz = M.room_by_id(proj, rid)["bounds"]["floor_z"]
                z0 = min(fz, rfz) - 8.0
                z1 = fz + h
                nwall += 1
                # a box grown by thicken() stays a WALL (11-30: grown to 96 it became a "block" with tight
                # allowances); its floor side + free room behind go to the tiler (flush placement)
                thick_wall = min(hx, hy) <= C or (tinfo.get("grown") or tinfo.get("floor_side")) and min(hx, hy) <= C * max(3, wall_cells) / 2.0
                wrec = {"id": "iw%d" % nwall, "room": rid, "purpose": "wall" if thick_wall else "block",
                        "targetname": "", "center": [cx, cy, (z0 + z1) / 2], "half": [hx, hy, (z1 - z0) / 2],
                        "yaw": 0.0, "band": [z0, z1], "src": src, "kind": "imported"}
                if tinfo.get("floor_side"):
                    wrec["floor_side"] = tinfo["floor_side"]
                    wrec["back_free"] = tinfo["back_free"]
                proj["walls"].append(wrec)
    log("walls: %d boxes from %d blocked + %d edge cells" % (nwall, nblocked, nedge))

    def where(p, ztol=64.0):
        """level + cell of a source-space point (on a kept level), else None"""
        k = (int(math.floor(p[0] / C)), int(math.floor(p[1] / C)))
        best = None
        for li, L in enumerate(levels):
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    kk = (k[0] + dx, k[1] + dy)
                    z = L["cells"].get(kk)
                    if z is not None and abs(z - p[2]) <= ztol and (best is None or abs(z - p[2]) < best[0]):
                        best = (abs(z - p[2]), li, kk, z)
        return None if best is None else best[1:]

    # doors: named door meshes, markers, then narrow passages between zones (BO3-style prices by depth from the start)
    ndoor = 0
    door_spots = []
    for li, L in enumerate(levels):
        borders = zone_borders(L["cells"], L["zid"])
        narrow = {zz: pr for zz, pr in borders.items() if len(pr) <= DOOR_MAX}
        start_zone = L["zid"].get(sk, 0) if li == 0 else max(range(L["nz"]), key=lambda z: sum(1 for v in L["zid"].values() if v == z))
        depth = zone_prices(max(L["nz"], 1), borders, set(narrow), start_zone)
        cand = []

        def sides(cx, cy, along, z0, w):
            """the walkable spot on each side of a doorway (prefer two different zones, then two different rooms)
            -> (zone a, zone b, cell a, cell b)"""
            ux, uy = (0.0, 1.0) if along == "x" else (1.0, 0.0)
            sa = sb = None
            for dist in (64.0, 128.0, 192.0, 320.0):
                pa = where([cx - ux * dist, cy - uy * dist, z0], 160.0)
                pb = where([cx + ux * dist, cy + uy * dist, z0], 160.0)
                pa = pa if pa and pa[0] == li else None
                pb = pb if pb and pb[0] == li else None
                sa = sa or pa
                sb = sb or pb
                if pa and pb and L["zid"].get(pa[1]) != L["zid"].get(pb[1]):
                    sa, sb = pa, pb
                    break
            if sa and sb and L["zid"].get(sa[1]) == L["zid"].get(sb[1]) and room_of.get((li, sa[1])) == room_of.get((li, sb[1])):
                for dist in (192.0, 320.0, 448.0):      # same zone: at least two different rooms
                    pa = where([cx - ux * dist, cy - uy * dist, z0], 160.0)
                    pb = where([cx + ux * dist, cy + uy * dist, z0], 160.0)
                    if pa and pb and pa[0] == li and pb[0] == li and room_of.get((li, pa[1])) != room_of.get((li, pb[1])):
                        sa, sb = pa, pb
                        break
            ka = sa[1] if sa else w[1]
            kb = sb[1] if sb else w[1]
            return L["zid"].get(ka), L["zid"].get(kb), ka, kb

        for d in named_doors:
            w = where([d["center"][0], d["center"][1], d["lo_z"]], 160.0)
            if not w or w[0] != li:
                continue
            za, zb, ka, kb = sides(d["center"][0], d["center"][1], d["along"], d["lo_z"], w)
            cand.append(((d["center"][0], d["center"][1]), d["along"], d["width"], za, zb, "named " + d["name"], ka, kb,
                         None, {}))
        for _di, md in enumerate(mk.get("doors", [])):
            p = MIC.marker_pos(mconv, md, MIC.marker_label(md, "door", _di))
            w = where(p, 96.0)
            if not w or w[0] != li:
                continue
            za, zb, ka, kb = sides(p[0], p[1], md.get("along", "x"), p[2], w)
            cost = md.get("cost", md.get("price"))
            extra = {k: md[k] for k in ("name", "flag", "kind", "electric") if k in md}
            cand.append(((p[0], p[1]), md.get("along", "x"), float(md.get("width", 128)), za, zb,
                         "marker " + str(md.get("name", "")), ka, kb, int(cost) if cost is not None else None, extra))
        for (za, zb), pr in sorted(narrow.items()):
            (x, y), along, width = door_from_border(pr)
            if any(math.hypot(x - c[0][0], y - c[0][1]) < 192 for c in cand):
                continue
            cand.append(((x, y), along, width, za, zb, "auto: %d-cell passage" % len(pr), pr[0][0], pr[0][1], None, {}))
        for (x, y), along, width, za, zb, why, ka, kb, fixed, extra in cand:
            dep = max(depth.get(za, 1), depth.get(zb, 1), 1) + (1 if li > 0 else 0)
            price = fixed if fixed is not None else PRICES[min(dep - 1, len(PRICES) - 1)]
            ox, oy, _oz = L["off"]
            dd, _w = M.add_door(proj, x + ox * C, y + oy * C, along, max(64.0, float(width)), price)
            ra, rb = room_of.get((li, ka)), room_of.get((li, kb))
            dd["opens"] = [r for r in dict.fromkeys((ra, rb)) if r]
            dd["zone_a"] = "zone_l%d_z%s" % (li, za)
            dd["zone_b"] = "zone_l%d_z%s" % (li, zb)
            if za == zb and ra and rb and ra != rb:     # one open zone: the rooms on each side tell the sides apart
                dd["zone_a"], dd["zone_b"] = "zone_%s" % ra, "zone_%s" % rb
            dd["why"] = why
            if fixed is not None:
                dd["price_from"] = "marker cost"
            for k, v in extra.items():
                dd["marker_" + k] = v
            ndoor += 1
    log("doors: %d (named meshes %d, markers %d, the rest narrow passages)" % (ndoor, len(named_doors), len(mk.get("doors", []))))
    # teleport pads between levels (ramps / stairs that climb a floor, or assumed lifts)
    for i, p in enumerate(pads):
        La, Lb = levels[p["a"][0]], levels[p["b"][0]]
        proj["pads"].append({"id": "pad%d" % (i + 1), "a": cell_xyz(La, p["a"][1], p["a"][2]),
                             "b": cell_xyz(Lb, p["b"][1], p["b"][2]), "level_a": p["a"][0], "level_b": p["b"][0],
                             "why": p["why"]})
    log("teleport pads: %d (%d ramps / stairs, %d assumed)" % (len(pads), sum(1 for p in pads if p["why"].startswith("ramp")),
                                                               sum(1 for p in pads if p["why"].startswith("assumed"))))
    # spawns
    proj["player_spawns"].append({"id": "ps1", "pos": [round(v, 1) for v in sp[:2]] + [round(sp[2] + 8, 1)], "yaw": 0.0,
                                  "room": room_of.get((0, sk)) or M.nearest_room(proj["rooms"], sp[0], sp[1])})
    for i, z in enumerate(mk.get("zombie_spawns", [])):
        p = MIC.spawn_pos(mconv, z, "zombie spawn #%d" % (i + 1))
        w = where(p, 96.0)
        if not w:
            continue
        q = cell_xyz(levels[w[0]], w[1], w[2])
        proj["zombie_spawns"].append({"id": "zs%d" % (i + 1), "pos": q, "room": room_of[(w[0], w[1])], "kind": "marker"})
    if not mk.get("zombie_spawns"):
        n = 0
        cells_of = {}
        for (li, k), rid in room_of.items():
            cells_of.setdefault(rid, []).append((li, k))
        for r in proj["rooms"]:
            inner = [(li, k) for li, k in cells_of.get(r["id"], []) if all(
                (k[0] + dx, k[1] + dy) in levels[li]["cells"] for dx in (-1, 0, 1) for dy in (-1, 0, 1))]
            if len(inner) < 6:
                continue
            inner.sort(key=lambda lk: -((lk[1][0] + 0.5) * C - sp[0]) ** 2 - ((lk[1][1] + 0.5) * C - sp[1]) ** 2)
            for li, k in inner[:1] + inner[len(inner) // 2: len(inner) // 2 + 1]:
                n += 1
                proj["zombie_spawns"].append({"id": "zs%d" % n, "pos": cell_xyz(levels[li], k, levels[li]["cells"][k]),
                                              "room": r["id"], "kind": "auto"})
    pick_host(proj, host, log)
    # props -> BO7 stand-ins (after the host is known: only props loadable there)
    dropped = 0
    nmach = 0
    for i, g in enumerate(prop_g):
        c = [(g["lo"][0] + g["hi"][0]) / 2, (g["lo"][1] + g["hi"][1]) / 2, g["lo"][2]]
        w = where(c, 96.0)
        if not w:
            dropped += 1
            continue
        off = levels[w[0]]["off"]
        c = [c[0] + off[0] * C, c[1] + off[1] * C, c[2] + off[2]]
        mkind = machine_kind(g["name"])
        if mkind:       # a perk machine / box / Pack-a-Punch: a working use point, not a look-alike prop
            add_machine(proj, mkind, c, 0.0, name=g["name"])
            nmach += 1
            continue
        r = match_prop(g["tris"], g["name"], proj["bo7map"])
        proj["props"].append({"id": "prop%d" % (i + 1), "bo3_model": g["name"], "bo7_model": r.get("bo7_model") or "",
                              "match_score": r.get("score", 0), "pos": [round(v, 1) for v in c],
                              "yaw": float(r.get("yaw", 0)), "scale": float(r.get("scale", 1.0)),
                              "room": M.nearest_room(proj["rooms"], c[0], c[1]),
                              "src_size": [round(v, 1) for v in (r.get("size") or [])]})
    for j, mp in enumerate(mk_points):
        c = MIC.marker_pos(mconv, mp, MIC.marker_label(mp, "prop", j))
        w = where(c, 96.0)
        if not w:
            dropped += 1
            continue
        off = levels[w[0]]["off"]
        c = [c[0] + off[0] * C, c[1] + off[1] * C, (w[2] if len(w) > 2 else c[2]) + off[2]]
        kind = (mp.get("kind") or "").lower().replace("-", "")
        nm = mp.get("name") or mp.get("model") or kind or "marker"
        if kind in ("perk", "box", "pap", "wallbuy"):
            add_machine(proj, kind, c, mp.get("yaw", 0.0), what=mp.get("what") or mp.get("perk") or "",
                        price=mp.get("cost", mp.get("price")), bo7_model=mp.get("bo7_model", ""), name=nm)
            nmach += 1
        elif mp.get("bo7_model"):
            proj["props"].append({"id": "mprop%d" % (j + 1), "bo3_model": nm, "bo7_model": mp["bo7_model"],
                                  "match_score": 9.0, "pos": [round(v, 1) for v in c], "yaw": float(mp.get("yaw", 0)),
                                  "scale": float(mp.get("scale", 1.0)), "room": M.nearest_room(proj["rooms"], c[0], c[1]),
                                  "from": "marker bo7_model"})
    if nmach:
        log("machines: %d perks, %d buys (box / Pack-a-Punch / wall-buys) as working use points" % (
            len(proj["perks"]), len(proj["buys"])))
    proj["budget"]["visible"] = cap_props(proj, MAX_PROPS, log)
    proj["import"]["props_dropped_off_levels"] = dropped
    proj["import"]["ground_plane"] = ground_plane
    proj["import"]["wall_cells"] = wall_cells
    proj["import"]["seconds"] = round(time.time() - t0, 1)
    log("project: %d rooms, %d walls, %d props (%d with a stand-in), host %s, %.1fs" % (
        len(proj["rooms"]), len(proj["walls"]), len(proj["props"]), proj["budget"]["visible"], proj["bo7map"],
        time.time() - t0))
    return proj


HOST_TITLES = {"zm_sat_firefly": "Ashes of the Damned", "zm_sat_ruby": "Astra Malorum", "zm_sat_hornet": "Kowakujo",
               "zm_sat_mantis": "Paradox Junction", "zm_sat_locust": "Totenreich"}


def set_host(proj, h, res, log=print):
    """use host h with its auto anchor result res (best yaw 0) + the probe's entity count as the budget base"""
    proj["bo7map"] = h
    proj["bo7_title"] = HOST_TITLES.get(h, h)
    M.apply_auto_anchor(proj, res)
    vals = M.probe_values(h)
    try:
        ents = int(vals.get("entities"))
        # the probe counts every entity at its start; a probe run with other packs live (11-29 23:18 on Ashes: 743)
        # measures those packs too. The bare maps are ~450-530 (Ashes 503, Astra Malorum 449).
        if ents > 650:
            log("probe entity count %d looks inflated by other packs live during the probe: using 520" % ents)
            ents = 520
        proj["budget"]["base"] = ents
    except (TypeError, ValueError):
        pass


THICK_WALL = 90.0       # a host whose thinnest player-solid class is thicker than this seals narrow corridors (Totenreich 98 / 129; the rest 56-78)
THICK_PENALTY = 0.6     # (Totenreich: rr_3_clip 129): its fit counts this much in the host search


def host_wall_thickness(h):
    """the thinnest horizontal side of the host's player-solid tile classes (None without a catalog)"""
    try:
        cat, _n = geo.load_catalog(M.probe_path(h), False)
    except SystemExit:
        return None
    return min(min(c["full"][0], c["full"][1]) for c in cat) if cat else None


def host_rank(h, score):
    """host search score: navmesh fit, times THICK_PENALTY when the host's walls are all thicker than THICK_WALL"""
    t = host_wall_thickness(h)
    return score * (THICK_PENALTY if (t is not None and t > THICK_WALL) else 1.0), t


def pick_host(proj, host="auto", log=print):
    """host: every probed BO7 map, best navmesh fit of the whole layout (auto anchor; host dead zones avoided)"""
    hosts = probed_hosts() if host == "auto" else [host]
    best = None
    for h in hosts:
        proj["bo7map"] = h
        res = M.auto_anchor(proj, flat_tol=IMPORT_FLAT_TOL)
        if res is None:
            continue
        sc = res["best_yaw0"]["score"]
        rank, thick = host_rank(h, sc["total"])
        log("host %s: best navmesh fit %.1f%% (start area %.1f%%) at %s%s" % (
            h, 100 * sc["total"], 100 * sc["start"], res["best_yaw0"]["anchor_bo7"],
            "  [thinnest wall %d > %d: ranked as %.1f%%]" % (thick, THICK_WALL, 100 * rank) if rank < sc["total"] else ""))
        if best is None or rank > best[2]:
            best = (h, res, rank)
    if best is None:
        raise SystemExit("no geo-probed BO7 host map (kronos\\geo_port_probe\\*.json): run the geo probe first")
    set_host(proj, best[0], best[1], log)
    return best


def host_fit_table(proj, log=print, chunk=0):
    """every probed host: auto anchor, then the per-level fit (what build --level-fit would get there).
    -> [(after, host, auto_anchor result, level_fit report)] best first. proj is not changed."""
    import copy as _copy
    out = []
    for h in probed_hosts(log):
        q = _copy.deepcopy(proj)
        q["bo7map"] = h
        res = M.auto_anchor(q, flat_tol=IMPORT_FLAT_TOL)
        if res is None:
            continue
        set_host(q, h, res, lambda *a: None)
        if chunk:
            chunk_levels(q, chunk, log=lambda *a: None)
        rep = level_fit(q, log=lambda *a: None)
        lf = q["import"]["level_fit"]
        rank, thick = host_rank(h, rep["after"]["total"])
        out.append((rank, h, res, rep, q["anchor_bo7"]))
        log("host %-15s whole-map fit %5.1f%%  level fit %5.1f%%  rooms over half on %3d/%d  in dead zones %.1f%%  "
            "anchor %s%s%s" % (h, 100 * res["best_yaw0"]["score"]["total"], 100 * rep["after"]["total"],
                             rep["after"]["rooms_on"], rep["after"]["rooms"], 100 * (lf.get("dead_after") or 0),
                             " ".join("%d" % v for v in q["anchor_bo7"]),
                             " (re-anchored)" if lf.get("reanchor") else "",
                             "  thinnest wall %s%s" % (int(thick) if thick else "?",
                                                       " -> ranked %.1f%%" % (100 * rank) if rank < rep["after"]["total"] else "")))
    out.sort(key=lambda r: -r[0])
    return out


def markers_from_export(export_dir, markers_in=None, markers_out=None, log=print):
    """our BO3 map export (D:/zm_bo7_map_export/<map>: rooms/*/room.json) -> marker props with a "kind" for every
    perk machine, wall-buy, Mystery Box spot and Pack-a-Punch, added to a copy of a markers file (the whole-map OBJ has
    no machines: our scripts spawn them). z = the room floor, so the importer finds the level under it."""
    import glob as _glob
    mk = {}
    if markers_in:
        with open(markers_in, encoding="utf-8") as f:
            mk = json.load(f)
    mk.setdefault("units", "game")
    props = [p for p in mk.get("props", []) if p.get("mesh") or not p.get("from_export")]
    n = {}
    for rj in sorted(_glob.glob(os.path.join(export_dir, "rooms", "*", "room.json"))):
        if os.path.basename(os.path.dirname(rj)) == "_outside":
            continue
        with open(rj, encoding="utf-8") as f:
            r = json.load(f)
        fz = float((r.get("bounds") or {}).get("floor_z", 0) or 0)
        items = []
        for pm in r.get("perk_machines", []) or []:
            items.append(("perk", pm.get("name") or pm.get("perk", "perk"), pm["origin"], None))
        for w in r.get("wall_buys", []) or []:
            items.append(("wallbuy", w.get("zombie_weapon_upgrade") or w.get("weapon") or "", w["origin"], None))
        for m in r.get("mystery_box", []) or []:
            if str(m.get("classname", "")).startswith("zbarrier"):
                items.append(("box", "", m["origin"], None))
        for pf in r.get("prefabs", []) or []:
            if "weapon_upgrade" in str(pf.get("model", "")):
                items.append(("pap", "", pf["origin"], None))
        for kind, what, o, _x in items:
            n[kind] = n.get(kind, 0) + 1
            props.append({"pos": [float(o[0]), float(o[1]), fz], "kind": kind, "what": what,
                          "name": "%s_%s" % (kind, os.path.basename(os.path.dirname(rj))), "from_export": True})
    mk["props"] = props
    mk["_machines"] = "perks / wall-buys / box / Pack-a-Punch from %s (map_import.py markers-from-export): %s" % (
        export_dir, n)
    if markers_out:
        with open(markers_out, "w", encoding="utf-8", newline=chr(10)) as f:
            json.dump(mk, f, indent=1)
    log("markers: %s" % n)
    return mk


def from_project(src_path, name, title=None, log=print):
    """a Map Maker project built from our BO3 room data (data\\maps\\harvest.json: real .map brushes per room, sheet
    doors, spawns, props) -> a generic import project (no builder, no base plan: every wall is tiled with the host's
    own classes). Props get a BO7 stand-in by shape + size from the export's model OBJs. The source project and its
    own pack are not touched."""
    import copy as _copy
    src = M.load_project(src_path)
    proj = _copy.deepcopy(src)
    proj["map"] = key_of(name)
    proj["title"] = title or (src.get("title", name) + " (import)")
    proj["builder"] = None
    proj["base_plan"] = None
    proj.setdefault("pads", [])
    proj["asset_overrides"] = {}
    proj["log"] = []
    proj["import"] = {"source": src_path, "from_project": src.get("map"), "made": M.now(),
                      "note": "BO3-room path: walls / doors / spawns / props of %s, re-tiled for the import host" %
                              src.get("map")}
    for r in proj["rooms"]:
        r.setdefault("level", 0)
    pick_host(proj, "auto", log)
    return proj


MAX_PROPS = 80     # props spawn once for the whole match and share the ~820 entity cap with the streamed wall rooms


def cap_props(proj, max_props=MAX_PROPS, log=print):
    """keep the best-matching max_props stand-ins; the rest keep their match only as a note (bo7_model_spare)
    -> props with a stand-in now"""
    have = [pr for pr in proj.get("props", []) if pr.get("bo7_model")]
    if len(have) > max_props:
        have.sort(key=lambda q: -float(q.get("match_score") or 0))
        for pr in have[max_props:]:
            pr["bo7_model_spare"], pr["bo7_model"] = pr["bo7_model"], ""
        log("props: %d stand-ins, keeping the best %d (entity budget)" % (len(have), max_props))
        return max_props
    return len(have)


def match_project_props(proj, models_dir, log=print, max_props=MAX_PROPS):
    """BO7 stand-in for every BO3 prop of a project made from our room data: prop_match on the model's own OBJ
    (D:\\zm_bo7_map_export\\<map>\\models\\<xmodel>.obj, model space, Z up), scaled by the placement"""
    cache = {}
    got = 0
    for pr in proj.get("props", []):
        name = pr.get("bo3_model") or ""
        sc = float(pr.get("scale", 1.0) or 1.0)
        k = (name, round(sc, 3))
        if k not in cache:
            mp = os.path.join(models_dir, name + ".obj")
            if not name or not os.path.isfile(mp):
                cache[k] = {"bo7_model": "", "score": 0}
            else:
                tris = [tuple(tuple(v * sc for v in pt) for pt in t) for g in load_obj(mp) for t in g["tris"]]
                cache[k] = match_prop(tris, name, proj["bo7map"]) if tris else {"bo7_model": "", "score": 0}
        r = cache[k]
        pr["bo7_model"] = r.get("bo7_model") or ""
        pr["match_score"] = r.get("score", 0)
        pr["yaw"] = float(pr.get("yaw", 0)) + float(r.get("yaw", 0) or 0)
        pr["scale"] = float(r.get("scale", 1.0) or 1.0)
        pr["src_size"] = [round(v, 1) for v in (r.get("size") or [])]
        got += 1 if pr["bo7_model"] else 0
    # props are spawned once for the whole match and share the ~820 entity cap with the streamed wall rooms: keep the
    # best-matching max_props, the rest keep their match only as a note (bo7_model_spare)
    got = cap_props(proj, max_props, log)
    proj["budget"]["visible"] = got
    log("props: %d of %d have a BO7 stand-in on %s (%d different BO3 models)" % (got, len(proj.get("props", [])),
                                                                               proj["bo7map"], len(cache)))
    return got


WORK_MARGIN = 80 + 40   # the loader builds a room only under cap - 80 (work cap); 40 more for zombies / drops live
ROOM_MIN = 150          # the props give way until a room of this many tiles fits next to them
MACHINE_MODELS = 30     # machine models (perks, box, PaP) spawned for the whole match; wall-buys get no model


def machine_models(proj):
    return sum(1 for m in machine_rows(proj) if m.split(",")[7] != "-")


SURVIVAL_RADIUS = 300   # arena builds: Survival hosts keep ~515 entities busy, so stream only the rooms close by


def stream_radius(proj):
    """the loader's stream radius: the project's (600); arena (Survival) builds 300 when two rooms do not fit side
    by side (11-30 Giant in the Ashes Farm: 3 rooms near the player held 195 tiles, the 4th waited with 30 free)"""
    rad = int(proj.get("budget", {}).get("radius", 600) or 600)
    if proj.get("import", {}).get("arena") and rad > SURVIVAL_RADIUS:
        try:
            plan = M.derive_plan(proj)[0]
            biggest = max([len(r["tiles"]) for r in plan["rooms"]] or [0])
        except Exception:  # noqa: BLE001
            biggest = 0
        if room_free(proj) < 2 * biggest + 40:
            rad = SURVIVAL_RADIUS
    return rad


def plan_props(proj):
    """props that fit beside the machines and a ROOM_MIN room under the loader's work cap (11-30 Harvest on Kowakujo:
    455 host + 56 props + 50 machine models left 178 free, so the 235-tile start room never loaded)"""
    have = sum(1 for p in proj["props"] if p.get("bo7_model"))
    room = proj["budget"]["cap"] - WORK_MARGIN - host_base(proj) - machine_models(proj)
    return max(0, min(have, room - ROOM_MIN))


ROOM_SHARE = 3     # 11-30 entity budget: a third (was half). In game on Ashes 4 rooms stood side by side at
                   # 700-732 entities and the 5th (r22, 76 tiles) waited with 21-25 free: smaller rooms stream in
                   # finer steps, so the room the player walks into fits next to the ones he just left


def unit_cap(proj):
    """the biggest streamed room: room_free / ROOM_SHARE, so three rooms always fit side by side (11-30: Ashes Farm left
    about 225 entities; then every import build, which retires tools/half_rooms_split.py)"""
    return room_free(proj) // ROOM_SHARE


HOST_MEASURED_FILE = os.path.join(M.MAPS_DIR, "host_measured.json")


def host_base(proj):
    """host entities at match start: the MEASURED value (data/maps/host_measured.json, from in-game logs) when there is
    one and it is higher, else the probe's (11-30 Kowakujo: probe v1.1 355, measured in game 455)"""
    base = int(proj["budget"]["base"])
    try:
        with open(HOST_MEASURED_FILE, encoding="utf-8") as stream:
            meas = json.load(stream).get("hosts", {}).get(proj.get("bo7map"), {})
        if int(meas.get("base", 0) or 0) > base:
            return int(meas["base"])
    except (OSError, ValueError, TypeError):
        pass
    return base


def room_free(proj):
    """tiles one streamed room may have: work cap - host - props - machine models - zombie margin"""
    return proj["budget"]["cap"] - WORK_MARGIN - host_base(proj) - plan_props(proj) - machine_models(proj)


def fit_rooms(proj, log=print):
    """split rooms whose tiles exceed the free entities (rooms stream one at a time) - halves the room cell size"""
    for _round in range(10):
        plan, cf = M.derive_plan(proj)
        free = unit_cap(proj)
        over = [r for r in plan["rooms"] if len(r["tiles"]) > free]
        if not over:
            return plan
        if room_free(proj) < 100:      # splitting cannot help: the props (or the host) take the budget
            log("only %d entities free per room (cap %d - host %d - props %d): NOT splitting rooms; cut the props" % (
                free, proj["budget"]["cap"], proj["budget"]["base"], proj["budget"]["visible"]))
            return plan
        log("rooms over the %d free entities: %s -> splitting" % (free, ", ".join("%s %d" % (r["room"], len(r["tiles"])) for r in over)))
        for r in over:
            pr = M.room_by_id(proj, r["room"])
            # 11-30 Harvest Castle: a room's tiles can sit on one long wall box that a room split cannot divide (it
            # goes whole to the nearer half): halve this room's long wall / block boxes first (by position)
            for w in [w for w in proj["walls"] if w["room"] == r["room"] and w["purpose"] in ("wall", "block")
                      and not w.get("targetname")]:
                ax = 0 if w["half"][0] >= w["half"][1] else 1
                if w["half"][ax] < 160:
                    continue
                h = w["half"][ax] / 2.0
                w2 = json.loads(json.dumps(w))
                w2["id"] = w["id"] + "s"
                while any(x["id"] == w2["id"] for x in proj["walls"]):
                    w2["id"] += "s"
                w["half"][ax] = h
                w2["half"][ax] = h
                w["center"][ax] -= h
                w2["center"][ax] += h
                proj["walls"].append(w2)
            b = pr["bounds"]
            alongx = (b["x1"] - b["x0"]) >= (b["y1"] - b["y0"])
            mid = round(((b["x0"] + b["x1"]) if alongx else (b["y0"] + b["y1"])) / 2.0 / C) * C
            nb = dict(b)
            if alongx:
                b["x1"], nb["x0"] = mid, mid
            else:
                b["y1"], nb["y0"] = mid, mid
            nid = M.new_id(proj, r["room"] + "_")
            proj["rooms"].append({"id": nid, "name": pr["name"] + "b", "zone": "zone_" + nid, "bounds": nb,
                                  "level": pr.get("level", 0)})
            for w in proj["walls"]:
                if w["room"] == r["room"]:
                    w["room"] = M.nearest_room(proj["rooms"], w["center"][0], w["center"][1])
            for lay in ("zombie_spawns", "player_spawns", "props", "relic_spots"):
                for o in proj.get(lay, []):
                    o["room"] = M.nearest_room(proj["rooms"], o["pos"][0], o["pos"][1])
    return M.derive_plan(proj)[0]


# ===================================================================================================== pack (generic)
STAGING = os.path.join(__import__("bw_paths").staging(), "mods")  # PORTABLE TOOLS 11-30: Settings > Paths


def mod_name(proj):
    return "blackwing_import_" + proj["map"].replace("imp_", "", 1)


def mod_dir(proj):
    """packs are built into STAGING; Test in BO7 installs one into kronos/mods (Kronos links only 64 GSC scripts
    per match, so an idle pack must not sit in mods) and Test off parks it again"""
    return os.path.join(STAGING, mod_name(proj))


def live_dir(proj):
    return os.path.join(M.KRONOS, "mods", mod_name(proj))


def cfg_path(proj):
    return os.path.join(M.KRONOS, "geo_%s_cfg" % proj["map"], "settings.json")


GATE = r'''
// ---------------------------------------------------------------- IMPORT PACK gate (tools/map_import.py)
// On = dvar geo_@KEY@ 1, or kronos\geo_@KEY@_cfg\settings.json values.run = 1 (Map Maker "Test in BO7"; re-read every
// 10 s). Then: the layout anchors at @ANCHOR@ (best navmesh fit; dvar geo_@KEY@_anchor overrides), every player more
// than @TELER@ units from it is moved to the start, and the BO7 stand-in props spawn once.
gp_@KEY@_ip_gate()
{
    if (!isdefined(level.gp_@KEY@_ip_t))
    {
        // 11-30: front-end dvars do not survive the map load and Lua cannot create dvars, so the switch dvar is
        // created here; the Blackwing menu's in-match loop sets it to 1 for the map picked in Select Match (~250 ms)
        // created by NAME (the way zm_blackwing_qol.gsc creates bw_perk_scale, which the menu Lua can see and set;
        // 11-30 v4: the @-hash form alone was never seen by the menu's in-match push)
        if (getdvar("geo_@KEY@") == "")
        {
            setdvar("geo_@KEY@", "0");
            gp_@KEY@_log("switch_dvar", "geo_@KEY@ created (0); the Blackwing menu sets it to 1 when this map was picked");
        }
        // bw_import_live = the imported map the Select Match start switched on (front end: native modes hook). Made
        // here when missing, so it exists from the first match on and keeps the front end's value across map loads
        if (getdvar("bw_import_live") == "")
        {
            setdvar("bw_import_live", "-");
        }
        gp_@KEY@_log("switch_live", "bw_import_live '" + getdvar("bw_import_live") + "' at match start");
        // 11-30 LOBBY HANDOFF: kronos_bo6_var (Kronos registers it, so it exists in the lobby and survives the map load;
        // mp_bo6_store.gsc saves it) holds bwmap=<pack key> from the Select Match start. This pack takes it when the key
        // is ITS key and this is its host map, switches itself on through bw_import_live and CONSUMES it (bwmap=-),
        // so a later restart cannot replay it.
        level.gp_@KEY@_hv = getdvar("kronos_bo6_var", "");
        level.gp_@KEY@_hp = strtok(level.gp_@KEY@_hv, ";");
        level.gp_@KEY@_hmap = "";
        for (level.gp_@KEY@_hi = int("0"); level.gp_@KEY@_hi < level.gp_@KEY@_hp.size; level.gp_@KEY@_hi++)
        {
            level.gp_@KEY@_hkv = strtok(level.gp_@KEY@_hp[level.gp_@KEY@_hi], "=");
            if (level.gp_@KEY@_hkv.size == 2 && level.gp_@KEY@_hkv[int("0")] == "bwmap")
            {
                level.gp_@KEY@_hmap = level.gp_@KEY@_hkv[1];
            }
        }
        if (level.gp_@KEY@_hmap == "@KEY@")
        {
            gp_@KEY@_map_ok();
            if (level.gp_@KEY@_mapok == 1)
            {
                setdvar("bw_import_live", "@KEY@");
                level.gp_@KEY@_hnew = "";
                for (level.gp_@KEY@_hi = int("0"); level.gp_@KEY@_hi < level.gp_@KEY@_hp.size; level.gp_@KEY@_hi++)
                {
                    level.gp_@KEY@_hkv = strtok(level.gp_@KEY@_hp[level.gp_@KEY@_hi], "=");
                    if (level.gp_@KEY@_hkv.size == 2 && level.gp_@KEY@_hkv[int("0")] == "bwmap")
                    {
                        level.gp_@KEY@_hnew = level.gp_@KEY@_hnew + "bwmap=-;";
                    }
                    else
                    {
                        level.gp_@KEY@_hnew = level.gp_@KEY@_hnew + level.gp_@KEY@_hp[level.gp_@KEY@_hi] + ";";
                    }
                }
                setdvar("kronos_bo6_var", level.gp_@KEY@_hnew);
                gp_@KEY@_log("switch_handoff", "kronos_bo6_var bwmap=@KEY@ taken: bw_import_live set, entry consumed (bwmap=-)");
            }
            else
            {
                gp_@KEY@_log("switch_handoff", "kronos_bo6_var bwmap=@KEY@ but this is not this pack's host map (" + level.gp_@KEY@_mn + ")");
            }
        }
        level.gp_@KEY@_ip_t = int("0");
        level.gp_@KEY@_ip_file = int("0");
        level.gp_@KEY@_ip_pd = int("0");
        level.gp_@KEY@_ip_props = [];
        level.gp_@KEY@_ip_tt = int("0");
    }
    if (level.gp_@KEY@_ip_t % 10 == int("0"))
    {
        // switch files: the pack's own store (kronos\geo_@KEY@_cfg\settings.json) and the shared one
        // (kronos\geo_imp_cfg\settings.json, keys @KEY@_run / @KEY@_selftest; 11-30: the Naboo pack never saw its
        // own store's run = 1 in a long game session). Either one switches the pack on.
        level.gp_@KEY@_ip_file = int("0");
        level.gp_@KEY@_ip_stf = int("0");
        // 12-01: every pack whose host map this is registers its key (level.bw_imp_hosted, shared by all bundle parts),
        // so a pack can tell whether the F7 pick in bw_import_live is another pack on THIS map (see the step-aside)
        gp_@KEY@_map_ok();
        if (level.gp_@KEY@_mapok == 1)
        {
            if (!isdefined(level.bw_imp_hosted))
            {
                level.bw_imp_hosted = [];
            }
            level.bw_imp_hosted["@KEY@"] = int("1");
        }
        level.gp_@KEY@_ip_ld = nengine_store_load("geo_@KEY@_cfg", "settings");
        level.gp_@KEY@_ip_v = nengine_store_get("geo_@KEY@_cfg", "run");
        level.gp_@KEY@_ip_why = "own store load " + isdefined(level.gp_@KEY@_ip_ld) + "/";
        if (isdefined(level.gp_@KEY@_ip_ld) && level.gp_@KEY@_ip_ld)
        {
            level.gp_@KEY@_ip_why = level.gp_@KEY@_ip_why + "1";
        }
        else
        {
            level.gp_@KEY@_ip_why = level.gp_@KEY@_ip_why + "0";
        }
        if (isdefined(level.gp_@KEY@_ip_v))
        {
            level.gp_@KEY@_ip_why = level.gp_@KEY@_ip_why + " run '" + level.gp_@KEY@_ip_v + "'";
            if (("" + level.gp_@KEY@_ip_v) == "1")
            {
                level.gp_@KEY@_ip_file = int("1");
            }
        }
        level.gp_@KEY@_ip_v = nengine_store_get("geo_@KEY@_cfg", "selftest");
        if (isdefined(level.gp_@KEY@_ip_v) && ("" + level.gp_@KEY@_ip_v) == "1")
        {
            level.gp_@KEY@_ip_stf = int("1");
        }
        nengine_store_load("geo_imp_cfg", "settings");
        level.gp_@KEY@_ip_v = nengine_store_get("geo_imp_cfg", "@KEY@_run");
        if (isdefined(level.gp_@KEY@_ip_v))
        {
            level.gp_@KEY@_ip_why = level.gp_@KEY@_ip_why + "; shared run '" + level.gp_@KEY@_ip_v + "'";
            if (("" + level.gp_@KEY@_ip_v) == "1")
            {
                level.gp_@KEY@_ip_file = int("1");
            }
        }
        level.gp_@KEY@_ip_v = nengine_store_get("geo_imp_cfg", "@KEY@_selftest");
        if (isdefined(level.gp_@KEY@_ip_v) && ("" + level.gp_@KEY@_ip_v) == "1")
        {
            level.gp_@KEY@_ip_stf = int("1");
        }
        gp_@KEY@_log("switch", level.gp_@KEY@_ip_why + " -> on " + level.gp_@KEY@_ip_file + ", selftest " + level.gp_@KEY@_ip_stf);
    }
    level.gp_@KEY@_ip_t = level.gp_@KEY@_ip_t + 1;
    level.gp_@KEY@_want = getdvarint(@"geo_@KEY@", int("0"));
    if (level.gp_@KEY@_want != 1 && (getdvar("geo_@KEY@") == "1" || getdvar("bw_import_live") == "@KEY@"))
    {
        level.gp_@KEY@_want = int("1");
    }
    if (level.gp_@KEY@_want == 1 && !isdefined(level.gp_@KEY@_ip_wantlog))
    {
        level.gp_@KEY@_ip_wantlog = gettime();
        gp_@KEY@_log("switch_on", "geo_@KEY@ is 1 (" + int(gettime() / 1000) + " s into the match)");
    }    if (level.gp_@KEY@_want != 1 && level.gp_@KEY@_ip_file == 1)
    {
        level.gp_@KEY@_want = int("1");
    }
    // 12-01 F7 + PICKER CONFLICT: tools/map_pick.py switches packs on through store run flags; an F7 in-match pick
    // (blackwing_menu_post.lua: geo_<key> 1 for its pick, 0 for the rest, and bw_import_live = its key) of ANOTHER
    // map on the same host could leave two packs on. A pack steps aside while bw_import_live names a different key
    // that is registered on this host map (a stale bw_import_live of a pack hosted elsewhere changes nothing).
    level.gp_@KEY@_ipl = getdvar("bw_import_live");
    if (level.gp_@KEY@_want == 1 && level.gp_@KEY@_ipl != "" && level.gp_@KEY@_ipl != "-" && level.gp_@KEY@_ipl != "@KEY@" && isdefined(level.bw_imp_hosted) && isdefined(level.bw_imp_hosted[level.gp_@KEY@_ipl]))
    {
        level.gp_@KEY@_want = int("0");
        if (!isdefined(level.gp_@KEY@_ip_aside) || level.gp_@KEY@_ip_aside != level.gp_@KEY@_ipl)
        {
            level.gp_@KEY@_ip_aside = level.gp_@KEY@_ipl;
            gp_@KEY@_log("switch_aside", "bw_import_live names " + level.gp_@KEY@_ipl + " (F7 pick on this host map): this pack stays off although its run flag / dvar is on");
        }
    }
@MOODZS@    if (level.gp_@KEY@_want != 1)
    {
        if (level.gp_@KEY@_ip_pd == 1)
        {
            for (level.gp_@KEY@_ip_i = int("0"); level.gp_@KEY@_ip_i < level.gp_@KEY@_ip_props.size; level.gp_@KEY@_ip_i++)
            {
                if (isdefined(level.gp_@KEY@_ip_props[level.gp_@KEY@_ip_i]))
                {
                    level.gp_@KEY@_ip_props[level.gp_@KEY@_ip_i] delete();
                }
            }
            level.gp_@KEY@_ip_props = [];
            for (level.gp_@KEY@_ip_i = int("0"); isdefined(level.gp_@KEY@_ip_msc) && level.gp_@KEY@_ip_i < level.gp_@KEY@_ip_msc.size; level.gp_@KEY@_ip_i++)
            {
                if (isdefined(level.gp_@KEY@_ip_msc[level.gp_@KEY@_ip_i]))
                {
                    level.gp_@KEY@_ip_msc[level.gp_@KEY@_ip_i] freescriptable();
                }
            }
            level.gp_@KEY@_ip_msc = [];
            level.gp_@KEY@_ip_pd = int("0");
        }
        return;
    }
    if (!isdefined(level.gp_@KEY@_anchored) || level.gp_@KEY@_anchored != 1 || !isdefined(level.gp_@KEY@_base))
    {
        return;
    }
    if (!isdefined(level.gp_@KEY@_ip_th))
    {
        level.gp_@KEY@_ip_th = int("1");
        level thread gp_@KEY@_ip_use();
    }
    if (!isdefined(level.gp_@KEY@_jp_th))
    {
        level.gp_@KEY@_jp_th = int("1");
        level thread gp_@KEY@_ip_jump();
    }
    if (!isdefined(level.gp_@KEY@_mm_th))
    {
        level.gp_@KEY@_mm_th = int("1");
        level thread gp_@KEY@_mm();
    }
    if (!isdefined(level.gp_@KEY@_zs_th))
    {
        level.gp_@KEY@_zs_th = int("1");
        level thread gp_@KEY@_zs();
    }
    if (!isdefined(level.gp_@KEY@_zsp_th))
    {
        level.gp_@KEY@_zsp_th = int("1");
        level thread gp_@KEY@_zsp();
    }
    if (!isdefined(level.gp_@KEY@_st_th) && (getdvarint(@"geo_@KEY@_selftest", int("0")) == 1 || (isdefined(level.gp_@KEY@_ip_stf) && level.gp_@KEY@_ip_stf == 1)))
    {
        level.gp_@KEY@_st_th = int("1");
        level thread gp_@KEY@_ip_selftest();
    }
    // START ON MAP: every player (bots too) goes to the imported map's player spawns once per life (spawn / respawn).
    // 11-30 Harvest on Kowakujo: the host spawned within the radius, was never moved. 12-01 Starting Room on Paradox
    // Junction: the move ran 2 s into the match, the host's own spawn / intro code then put the player back at its
    // start (1600-2600 away, under the far radius) and he was never moved again. Now: the move waits ~2 s into the
    // life and for the start room's collision (max 10 s), uses the BO3 player spawns (spread, turned with the layout,
    // snapped to host navmesh), and watches it for 10 s (gp_@KEY@_ip_jump: only a sudden JUMP > 600 between two checks
    // <= 0.25 s apart = put back by the host -> placed again, max 3 times a life; 12-01 the old "far / > 700 since the
    // last gate check" test fired on a player sprinting away and kept teleporting him back to the start).
    // Afterwards: start rooms (@SOM@ 1) move a player again only after falling > 300 below the room floor; other packs
    // keep the old rule (further than the far radius from the anchor -> back to the start).
    level.gp_@KEY@_ip_tel = int("@TELER@");
    if (isdefined(level.players))
    {
        level.gp_@KEY@_ip_srok = int("0");
        if (isdefined(level.gp_@KEY@_sr) && isdefined(level.gp_@KEY@_spawned))
        {
            if (level.gp_@KEY@_sr < int("0") || level.gp_@KEY@_sr >= level.gp_@KEY@_spawned.size || level.gp_@KEY@_spawned[level.gp_@KEY@_sr] != int("0"))
            {
                level.gp_@KEY@_ip_srok = int("1");
            }
        }
        for (level.gp_@KEY@_ip_i = int("0"); level.gp_@KEY@_ip_i < level.players.size; level.gp_@KEY@_ip_i++)
        {
            level.gp_@KEY@_ip_p = level.players[level.gp_@KEY@_ip_i];
            if (!isdefined(level.gp_@KEY@_ip_p))
            {
                continue;
            }
            level.gp_@KEY@_ip_ss = "playing";
            if (isdefined(level.gp_@KEY@_ip_p.sessionstate))
            {
                level.gp_@KEY@_ip_ss = "" + level.gp_@KEY@_ip_p.sessionstate;
            }
            if (!isalive(level.gp_@KEY@_ip_p) || level.gp_@KEY@_ip_ss != "playing")
            {
                // dead / spectating (bled out, waiting for the round respawn): placed again in the next life
                level.gp_@KEY@_ip_p.gp_@KEY@_sm = int("0");
                level.gp_@KEY@_ip_p.gp_@KEY@_sma = undefined;
                continue;
            }
            if (!isdefined(level.gp_@KEY@_ip_p.gp_@KEY@_sm))
            {
                level.gp_@KEY@_ip_p.gp_@KEY@_sm = int("0");
            }
            if (!isdefined(level.gp_@KEY@_ip_p.gp_@KEY@_sma))
            {
                level.gp_@KEY@_ip_p.gp_@KEY@_sma = gettime();
                level.gp_@KEY@_ip_p.gp_@KEY@_smn = int("0");
                level.gp_@KEY@_ip_p.gp_@KEY@_sml = level.gp_@KEY@_ip_p.origin;
            }
            level.gp_@KEY@_ip_why = "";
            level.gp_@KEY@_ip_age = gettime() - level.gp_@KEY@_ip_p.gp_@KEY@_sma;
            level.gp_@KEY@_ip_far = int("0");
            if (distance2d(level.gp_@KEY@_ip_p.origin, level.gp_@KEY@_base) > level.gp_@KEY@_ip_tel)
            {
                level.gp_@KEY@_ip_far = int("1");
            }
            if (level.gp_@KEY@_ip_p.gp_@KEY@_sm == int("0"))
            {
                if (level.gp_@KEY@_ip_age >= 2000 && level.gp_@KEY@_ip_srok == 1)
                {
                    level.gp_@KEY@_ip_why = "spawn";
                }
                else if (level.gp_@KEY@_ip_age >= 10000)
                {
                    level.gp_@KEY@_ip_why = "spawn, start room not live after 10 s";
                }
                else if (level.gp_@KEY@_ip_srok != 1)
                {
                    // the stream builds the start room first only until it was built once: ask for it again
                    level.gp_@KEY@_srdone = undefined;
                }
            }
            else if (level.gp_@KEY@_ip_p.gp_@KEY@_sm == 1)
            {
                if (gettime() - level.gp_@KEY@_ip_p.gp_@KEY@_smm > 10000)
                {
                    level.gp_@KEY@_ip_p.gp_@KEY@_sm = int("2");
                    gp_@KEY@_log("start_ok_" + level.gp_@KEY@_ip_i, "player " + level.gp_@KEY@_ip_i + " stayed on the map 10 s after the move (" + int(distance2d(level.gp_@KEY@_ip_p.origin, level.gp_@KEY@_ip_p.gp_@KEY@_smt)) + " from the spawn)");
                }
                // within the 10 s window the put-back test is gp_@KEY@_ip_jump's (sudden jump only), never distance
            }
            else if (int("@SOM@") == 1)
            {
                if (isdefined(level.gp_@KEY@_ip_p.gp_@KEY@_smt) && level.gp_@KEY@_ip_p.origin[2] < level.gp_@KEY@_ip_p.gp_@KEY@_smt[2] - 300 && distance2d(level.gp_@KEY@_ip_p.origin, level.gp_@KEY@_base) < level.gp_@KEY@_ip_tel - 1500)
                {
                    level.gp_@KEY@_ip_why = "fell below the room floor";
                }
            }
            else if (level.gp_@KEY@_ip_far == 1)
            {
                level.gp_@KEY@_ip_why = "further than " + level.gp_@KEY@_ip_tel + " from the anchor";
            }
            if (level.gp_@KEY@_ip_why == "")
            {
                continue;
            }
            gp_@KEY@_ip_place();
        }
    }
    if (level.gp_@KEY@_ip_pd != 1)
    {
        level.gp_@KEY@_ip_pd = int("1");
        level.gp_@KEY@_ip_rows = gp_@KEY@_ip_proprows();
        level.gp_@KEY@_ip_nf = int("0");
        for (level.gp_@KEY@_ip_i = int("0"); level.gp_@KEY@_ip_i < level.gp_@KEY@_ip_rows.size; level.gp_@KEY@_ip_i++)
        {
            level.gp_@KEY@_ip_f = strtok(level.gp_@KEY@_ip_rows[level.gp_@KEY@_ip_i], ",");
            level.gp_@KEY@_dx = float(level.gp_@KEY@_ip_f[1]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_ip_f[2]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_ip_f[3]);
            gp_@KEY@_world();
            level.gp_@KEY@_ip_m = spawn("script_model", level.gp_@KEY@_w);
            if (!isdefined(level.gp_@KEY@_ip_m))
            {
                level.gp_@KEY@_ip_nf++;
                continue;
            }
            level.gp_@KEY@_ip_m setmodel(level.gp_@KEY@_ip_f[int("0")]);
            level.gp_@KEY@_ip_m.angles = (int("0"), float(level.gp_@KEY@_ip_f[4]), int("0"));
            if (float(level.gp_@KEY@_ip_f[5]) != 1)
            {
                level.gp_@KEY@_ip_m setscale(float(level.gp_@KEY@_ip_f[5]));
            }
            level.gp_@KEY@_ip_props[level.gp_@KEY@_ip_props.size] = level.gp_@KEY@_ip_m;
        }
        gp_@KEY@_log("props", "" + level.gp_@KEY@_ip_props.size + " stand-in props spawned, " + level.gp_@KEY@_ip_nf + " failed");
        // working machines: rows "kind,what,cost,dx,dy,dz,yaw,model,label" (perk / box / pap / wallbuy)
        level.gp_@KEY@_ip_rows = gp_@KEY@_ip_machrows();
        level.gp_@KEY@_ip_nm = int("0");
        // 12-01 BO3-style machines: every row's spot is snapped to the host ground like the tiles (ip_machz) and kept
        // in ip_mpos (the use points read it); models turn with the layout (+ geo_<key>_yaw, + live dvar
        // geo_<key>_machyaw); fields 9-11 = outline colour, fx keyword, room floor dz
        level.gp_@KEY@_ip_mpos = [];
        level.gp_@KEY@_ip_ment = [];
        level.gp_@KEY@_ip_mcol = [];
        level.gp_@KEY@_ip_mglo = [];
        for (level.gp_@KEY@_ip_i = int("0"); level.gp_@KEY@_ip_i < level.gp_@KEY@_ip_rows.size; level.gp_@KEY@_ip_i++)
        {
            level.gp_@KEY@_ip_f = strtok(level.gp_@KEY@_ip_rows[level.gp_@KEY@_ip_i], ",");
            if (level.gp_@KEY@_ip_f.size < 9)
            {
                continue;
            }
            level.gp_@KEY@_dx = float(level.gp_@KEY@_ip_f[3]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_ip_f[4]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_ip_f[5]);
            gp_@KEY@_world();
            gp_@KEY@_ip_machz();
            level.gp_@KEY@_ip_mpos[level.gp_@KEY@_ip_i] = level.gp_@KEY@_w;
            // 12-01 claude-mus-gameplay: fx wbglow = a model-less wall buy's looped yellow light (no entity)
            if (level.gp_@KEY@_ip_f.size > 10 && level.gp_@KEY@_ip_f[10] == "wbglow")
            {
                if (!isdefined(level.gp_@KEY@_fx_wb))
                {
                    level.gp_@KEY@_fx_wb = loadfxasset("vfx_t10_gameplay_zm_field_trap_light_yellow");
                }
                if (isdefined(level.gp_@KEY@_fx_wb))
                {
                    playfx(level.gp_@KEY@_fx_wb, level.gp_@KEY@_w, undefined, undefined, undefined, undefined, 1);
                }
            }
            if (level.gp_@KEY@_ip_f[7] == "-")
            {
                continue;
            }
            level.gp_@KEY@_ip_m = spawn("script_model", level.gp_@KEY@_w);
            if (!isdefined(level.gp_@KEY@_ip_m))
            {
                continue;
            }
            level.gp_@KEY@_ip_m.angles = (int("0"), float(level.gp_@KEY@_ip_f[6]) + level.gp_@KEY@_ry + float(getdvar(@"geo_@KEY@_machyaw", "0")), int("0"));
            gp_@KEY@_ip_mlook();
            level.gp_@KEY@_ip_props[level.gp_@KEY@_ip_props.size] = level.gp_@KEY@_ip_m;
            level.gp_@KEY@_ip_ment[level.gp_@KEY@_ip_i] = level.gp_@KEY@_ip_m;
            level.gp_@KEY@_ip_nm++;
            if (level.gp_@KEY@_ip_f.size > 9 && level.gp_@KEY@_ip_f[9] != "-")
            {
                level.gp_@KEY@_ip_mcol[level.gp_@KEY@_ip_i] = "outline_nodepth_" + level.gp_@KEY@_ip_f[9];
                level.gp_@KEY@_ip_mglo[level.gp_@KEY@_ip_i] = int("0");
            }
            if (level.gp_@KEY@_ip_f.size > 10 && level.gp_@KEY@_ip_f[10] == "paplight")
            {
                gp_@KEY@_ip_paplight();
            }
        }
        gp_@KEY@_log("machines", "" + level.gp_@KEY@_ip_rows.size + " machines (perks / box / Pack-a-Punch / wall-buys), " + level.gp_@KEY@_ip_nm + " models");
    }
}

gp_@KEY@_ip_proprows()
{
    r = [];
@PROPROWS@
    return r;
}

// player spawns (the BO3 map's info_player_start points inside the kept rooms): rows "dx,dy,dz,yaw" from the anchor
gp_@KEY@_ip_psrows()
{
    r = [];
@PSROWS@
    return r;
}

// 12-01 PUT-BACK WATCH: 10 checks a second. For 10 s after our last move (gp_sm 1, gp_smm), a position change > 600
// between two consecutive checks <= 0.25 s apart (no walking / sprinting can do that) = the host put the player back
// -> placed again, max 3 re-moves a life (gp_smn, reset each new life by the gate). Never compares against the spawn.
// The samples start 150 ms after a move (setorigin settled). Level / entity fields only (Kronos: locals die in waits).
gp_@KEY@_ip_jump()
{
    for (;;)
    {
        wait 0.1;
        if (!isdefined(level.gp_@KEY@_want) || level.gp_@KEY@_want != 1 || !isdefined(level.gp_@KEY@_anchored) || level.gp_@KEY@_anchored != 1 || !isdefined(level.players))
        {
            continue;
        }
        for (level.gp_@KEY@_jp_i = int("0"); level.gp_@KEY@_jp_i < level.players.size; level.gp_@KEY@_jp_i++)
        {
            level.gp_@KEY@_jp_p = level.players[level.gp_@KEY@_jp_i];
            if (!isdefined(level.gp_@KEY@_jp_p) || !isalive(level.gp_@KEY@_jp_p) || !isdefined(level.gp_@KEY@_jp_p.gp_@KEY@_sm) || level.gp_@KEY@_jp_p.gp_@KEY@_sm != 1 || !isdefined(level.gp_@KEY@_jp_p.gp_@KEY@_smm))
            {
                continue;
            }
            level.gp_@KEY@_jp_now = gettime();
            level.gp_@KEY@_jp_since = level.gp_@KEY@_jp_now - level.gp_@KEY@_jp_p.gp_@KEY@_smm;
            if (level.gp_@KEY@_jp_since < 150 || level.gp_@KEY@_jp_since > 10000)
            {
                level.gp_@KEY@_jp_p.gp_@KEY@_jt = undefined;
                continue;
            }
            level.gp_@KEY@_jp_jump = int("0");
            if (isdefined(level.gp_@KEY@_jp_p.gp_@KEY@_jt) && isdefined(level.gp_@KEY@_jp_p.gp_@KEY@_jl))
            {
                level.gp_@KEY@_jp_dt = level.gp_@KEY@_jp_now - level.gp_@KEY@_jp_p.gp_@KEY@_jt;
                level.gp_@KEY@_jp_d = distance(level.gp_@KEY@_jp_p.origin, level.gp_@KEY@_jp_p.gp_@KEY@_jl);
                if (level.gp_@KEY@_jp_dt <= 250 && level.gp_@KEY@_jp_d > 600)
                {
                    level.gp_@KEY@_jp_jump = int("1");
                }
            }
            level.gp_@KEY@_jp_p.gp_@KEY@_jl = level.gp_@KEY@_jp_p.origin;
            level.gp_@KEY@_jp_p.gp_@KEY@_jt = level.gp_@KEY@_jp_now;
            if (level.gp_@KEY@_jp_jump != 1)
            {
                continue;
            }
            if (!isdefined(level.gp_@KEY@_jp_p.gp_@KEY@_smn))
            {
                level.gp_@KEY@_jp_p.gp_@KEY@_smn = int("0");
            }
            level.gp_@KEY@_jp_p.gp_@KEY@_smn = level.gp_@KEY@_jp_p.gp_@KEY@_smn + 1;
            level.gp_@KEY@_ip_why = "put back by the host (jumped " + int(level.gp_@KEY@_jp_d) + " in " + level.gp_@KEY@_jp_dt + " ms, " + int(distance2d(level.gp_@KEY@_jp_p.origin, level.gp_@KEY@_jp_p.gp_@KEY@_smt)) + " from the spawn)";
            if (level.gp_@KEY@_jp_p.gp_@KEY@_smn > 3)
            {
                level.gp_@KEY@_jp_p.gp_@KEY@_sm = int("2");
                gp_@KEY@_log("start_move_" + level.gp_@KEY@_jp_i, "player " + level.gp_@KEY@_jp_i + ": gave up after 3 re-moves this life (" + level.gp_@KEY@_ip_why + ")");
                continue;
            }
            level.gp_@KEY@_ip_i = level.gp_@KEY@_jp_i;
            level.gp_@KEY@_ip_p = level.gp_@KEY@_jp_p;
            level.gp_@KEY@_ip_age = int("0");
            if (isdefined(level.gp_@KEY@_jp_p.gp_@KEY@_sma))
            {
                level.gp_@KEY@_ip_age = level.gp_@KEY@_jp_now - level.gp_@KEY@_jp_p.gp_@KEY@_sma;
            }
            gp_@KEY@_ip_place();
        }
    }
}

// START ON MAP: level.gp_@KEY@_ip_p (player number level.gp_@KEY@_ip_i) -> player spawn (ip_i % spawns; a second ring
// 48 to the side when there are more players than spawns), turned with the layout like the tiles, on host navmesh
// when it is within 128 XY / 96 Z (never below the room floor), facing the spawn's BO3 yaw + the layout turn.
// Level fields only (Kronos: locals die across calls).
gp_@KEY@_ip_place()
{
    level.gp_@KEY@_pl_rows = gp_@KEY@_ip_psrows();
    level.gp_@KEY@_pl_n = level.gp_@KEY@_pl_rows.size;
    level.gp_@KEY@_pl_k = int("-1");
    level.gp_@KEY@_pl_yaw = float(getdvar(@"geo_@KEY@_yaw", "0"));
    if (level.gp_@KEY@_pl_n > int("0"))
    {
        level.gp_@KEY@_pl_k = level.gp_@KEY@_ip_i % level.gp_@KEY@_pl_n;
        level.gp_@KEY@_pl_f = strtok(level.gp_@KEY@_pl_rows[level.gp_@KEY@_pl_k], ",");
        level.gp_@KEY@_dx = float(level.gp_@KEY@_pl_f[int("0")]) + int(level.gp_@KEY@_ip_i / level.gp_@KEY@_pl_n) * 48;
        level.gp_@KEY@_dy = float(level.gp_@KEY@_pl_f[1]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_pl_f[2]);
        level.gp_@KEY@_pl_yaw = level.gp_@KEY@_pl_yaw + float(level.gp_@KEY@_pl_f[3]);
    }
    else
    {
        level.gp_@KEY@_dx = float("@SPAWNX@") + level.gp_@KEY@_ip_i * 40;
        level.gp_@KEY@_dy = float("@SPAWNY@");
        level.gp_@KEY@_dz = float("8");
    }
    gp_@KEY@_world();
    level.gp_@KEY@_pl_t = level.gp_@KEY@_w + (float("0"), float("0"), float("12"));
    level.gp_@KEY@_pl_how = "room floor";
    level.gp_@KEY@_pl_np = getclosestpointonnavmesh(level.gp_@KEY@_w);
    if (isdefined(level.gp_@KEY@_pl_np) && distance2d(level.gp_@KEY@_pl_np, level.gp_@KEY@_w) < 128 && abs(level.gp_@KEY@_pl_np[2] - level.gp_@KEY@_w[2]) < 96)
    {
        level.gp_@KEY@_pl_x = level.gp_@KEY@_w[int("0")];
        level.gp_@KEY@_pl_y = level.gp_@KEY@_w[1];
        level.gp_@KEY@_pl_z = level.gp_@KEY@_w[2];
        if (distance2d(level.gp_@KEY@_pl_np, level.gp_@KEY@_w) > 48)
        {
            level.gp_@KEY@_pl_x = level.gp_@KEY@_pl_np[int("0")];
            level.gp_@KEY@_pl_y = level.gp_@KEY@_pl_np[1];
        }
        if (level.gp_@KEY@_pl_np[2] > level.gp_@KEY@_pl_z)
        {
            level.gp_@KEY@_pl_z = level.gp_@KEY@_pl_np[2];
        }
        level.gp_@KEY@_pl_t = (level.gp_@KEY@_pl_x, level.gp_@KEY@_pl_y, level.gp_@KEY@_pl_z + 12);
        level.gp_@KEY@_pl_how = "navmesh";
    }
    level.gp_@KEY@_ip_p setorigin(level.gp_@KEY@_pl_t);
    level.gp_@KEY@_ip_p setplayerangles((float("0"), level.gp_@KEY@_pl_yaw, float("0")));
    level.gp_@KEY@_ip_p.gp_@KEY@_sm = int("1");
    level.gp_@KEY@_ip_p.gp_@KEY@_smm = gettime();
    level.gp_@KEY@_ip_p.gp_@KEY@_smt = level.gp_@KEY@_pl_t;
    level.gp_@KEY@_ip_p.gp_@KEY@_sml = level.gp_@KEY@_pl_t;
    level.gp_@KEY@_ip_p.gp_@KEY@_jt = undefined;
    level.gp_@KEY@_pl_msg ="player " + level.gp_@KEY@_ip_i + " -> spawn " + level.gp_@KEY@_pl_k + " at " + int(level.gp_@KEY@_pl_t[int("0")]) + " " + int(level.gp_@KEY@_pl_t[1]) + " " + int(level.gp_@KEY@_pl_t[2]) + " (" + level.gp_@KEY@_pl_how + ", yaw " + int(level.gp_@KEY@_pl_yaw) + "; " + level.gp_@KEY@_ip_why + ", " + int(level.gp_@KEY@_ip_age / 1000) + " s into the life)";
    gp_@KEY@_log("start_move", level.gp_@KEY@_pl_msg);
    gp_@KEY@_log("start_move_" + level.gp_@KEY@_ip_i, level.gp_@KEY@_pl_msg);
}

// teleport pads (levels moved onto the host ground, joined where their stairs / ramps were) + buyable doors.
// 4 checks a second. A pad fires when a player steps ONTO it (not while standing on the one he arrived on).
gp_@KEY@_ip_use()
{
    level.gp_@KEY@_ip_pads = gp_@KEY@_ip_padrows();
    level.gp_@KEY@_ip_doors = gp_@KEY@_ip_doorrows();
    level.gp_@KEY@_ip_mach = gp_@KEY@_ip_machrows();
    level.gp_@KEY@_ip_onpad = [];
    level.gp_@KEY@_ip_hint = [];
    level.gp_@KEY@_ip_padok = [];
    level.gp_@KEY@_ip_padhint = [];
    level.gp_@KEY@_ip_bought = "";
    for (;;)
    {
        wait 0.25;
        if (!isdefined(level.gp_@KEY@_want) || level.gp_@KEY@_want != 1 || !isdefined(level.gp_@KEY@_anchored) || level.gp_@KEY@_anchored != 1 || !isdefined(level.players))
        {
            continue;
        }
        gp_@KEY@_ip_glow();
        for (level.gp_@KEY@_ui = int("0"); level.gp_@KEY@_ui < level.players.size; level.gp_@KEY@_ui++)
        {
            level.gp_@KEY@_up = level.players[level.gp_@KEY@_ui];
            if (!isdefined(level.gp_@KEY@_up) || !isalive(level.gp_@KEY@_up))
            {
                continue;
            }
            if (!isdefined(level.gp_@KEY@_ip_onpad[level.gp_@KEY@_ui]))
            {
                level.gp_@KEY@_ip_onpad[level.gp_@KEY@_ui] = int("-1");
                level.gp_@KEY@_ip_hint[level.gp_@KEY@_ui] = int("-1");
                level.gp_@KEY@_ip_padhint[level.gp_@KEY@_ui] = int("-1");
            }
            // pads: rows "ax,ay,az,bx,by,bz,door" (offsets from the anchor; door "-" or the door that must be bought first)
            level.gp_@KEY@_uon = int("-1");
            level.gp_@KEY@_uoff = int("-1");
            for (level.gp_@KEY@_uj = int("0"); level.gp_@KEY@_uj < level.gp_@KEY@_ip_pads.size; level.gp_@KEY@_uj++)
            {
                level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_pads[level.gp_@KEY@_uj], ",");
                // 12-01 SURVIVAL PADS: arena builds disable a pad with an end outside the arena (radius - 150); a
                // Survival match ENDS ~20 s after a player is moved 18,000+ out (Giant Farm pad B ends)
                if (int("@ARENA@") != int("0"))
                {
                    if (!isdefined(level.gp_@KEY@_ip_padok[level.gp_@KEY@_uj]))
                    {
                        gp_@KEY@_ip_padcheck();
                    }
                    if (level.gp_@KEY@_ip_padok[level.gp_@KEY@_uj] == int("0"))
                    {
                        for (level.gp_@KEY@_us = int("0"); level.gp_@KEY@_us < 2; level.gp_@KEY@_us++)
                        {
                            level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3]);
                            level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3 + 1]);
                            level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3 + 2]);
                            gp_@KEY@_world();
                            if (distance2d(level.gp_@KEY@_up.origin, level.gp_@KEY@_w) < 40 && (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) * (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) < 9216)
                            {
                                level.gp_@KEY@_uoff = level.gp_@KEY@_uj;
                            }
                        }
                        continue;
                    }
                }
                if (level.gp_@KEY@_uf.size > 6 && level.gp_@KEY@_uf[6] != "-" && !issubstr(level.gp_@KEY@_ip_bought + " ", " " + level.gp_@KEY@_uf[6] + " "))
                {
                    continue;
                }
                for (level.gp_@KEY@_us = int("0"); level.gp_@KEY@_us < 2; level.gp_@KEY@_us++)
                {
                    level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3]);
                    level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3 + 1]);
                    level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3 + 2]);
                    gp_@KEY@_world();
                    if (distance2d(level.gp_@KEY@_up.origin, level.gp_@KEY@_w) < 40 && (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) * (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) < 9216)
                    {
                        level.gp_@KEY@_uon = level.gp_@KEY@_uj * 2 + level.gp_@KEY@_us;
                    }
                }
            }
            if (level.gp_@KEY@_uon >= int("0") && level.gp_@KEY@_uon != level.gp_@KEY@_ip_onpad[level.gp_@KEY@_ui])
            {
                // stepped onto a pad end: go to the other end of the same pad
                level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_pads[int(level.gp_@KEY@_uon / 2)], ",");
                level.gp_@KEY@_us = 1 - (level.gp_@KEY@_uon % 2);
                level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3]);
                level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3 + 1]);
                level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[level.gp_@KEY@_us * 3 + 2]);
                gp_@KEY@_world();
                level.gp_@KEY@_up setorigin(level.gp_@KEY@_w + (int("0"), int("0"), 8));
                level.gp_@KEY@_ip_onpad[level.gp_@KEY@_ui] = int(level.gp_@KEY@_uon / 2) * 2 + level.gp_@KEY@_us;
                gp_@KEY@_log("pad", "player " + level.gp_@KEY@_ui + " pad " + int(level.gp_@KEY@_uon / 2));
                continue;
            }
            level.gp_@KEY@_ip_onpad[level.gp_@KEY@_ui] = level.gp_@KEY@_uon;
            // standing on a disabled (Survival) pad: say so once per pad visit
            if (level.gp_@KEY@_uoff >= int("0") && level.gp_@KEY@_uoff != level.gp_@KEY@_ip_padhint[level.gp_@KEY@_ui])
            {
                level.gp_@KEY@_up iprintlnbold("Pad out of the Survival area");
            }
            level.gp_@KEY@_ip_padhint[level.gp_@KEY@_ui] = level.gp_@KEY@_uoff;
            // doors: rows "name,dx,dy,dz,price"; hold USE within 96 to buy (Essence, like BO3 doors)
            level.gp_@KEY@_unear = int("-1");
            for (level.gp_@KEY@_uj = int("0"); level.gp_@KEY@_uj < level.gp_@KEY@_ip_doors.size; level.gp_@KEY@_uj++)
            {
                level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_doors[level.gp_@KEY@_uj], ",");
                if (issubstr(level.gp_@KEY@_ip_bought + " ", " " + level.gp_@KEY@_uf[int("0")] + " "))
                {
                    continue;
                }
                level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[1]);
                level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[2]);
                level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[3]);
                gp_@KEY@_world();
                if (distance2d(level.gp_@KEY@_up.origin, level.gp_@KEY@_w) < 96 && (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) * (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) < 14400)
                {
                    level.gp_@KEY@_unear = level.gp_@KEY@_uj;
                    break;
                }
            }
            if (level.gp_@KEY@_unear < int("0"))
            {
                // no door here: a machine (perk / box / Pack-a-Punch / wall-buy)?
                gp_@KEY@_ip_machnear();
                continue;
            }
            level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_doors[level.gp_@KEY@_unear], ",");
            level.gp_@KEY@_uc = int(level.gp_@KEY@_uf[4]);
            if (level.gp_@KEY@_ip_hint[level.gp_@KEY@_ui] != level.gp_@KEY@_unear)
            {
                level.gp_@KEY@_ip_hint[level.gp_@KEY@_ui] = level.gp_@KEY@_unear;
                level.gp_@KEY@_up iprintlnbold("Hold USE to open the door [" + level.gp_@KEY@_uc + " Essence]");
            }
            if (!level.gp_@KEY@_up usebuttonpressed())
            {
                continue;
            }
            level.gp_@KEY@_bp = level.gp_@KEY@_up;
            level.gp_@KEY@_bi = level.gp_@KEY@_unear;
            gp_@KEY@_ip_buy();
        }
    }
}

// connection rows "door|<id>|<room a>|<room b>|dx|dy|dz" / "gap|<n>|<room a>|<room b>|dx|dy|dz" (from the anchor)
gp_@KEY@_ip_connrows()
{
    r = [];
@CONNROWS@
    return r;
}

gp_@KEY@_ip_machrows()
{
    r = [];
@MACHROWS@
    return r;
}

// machine use points for player level.gp_@KEY@_up (index level.gp_@KEY@_ui): hint, then hold USE
gp_@KEY@_ip_machnear()
{
    level.gp_@KEY@_mnear = int("-1");
    // 12-01: bots never get machine hints or buy
    if (isbot(level.gp_@KEY@_up) || isdefined(level.gp_@KEY@_up.bw_is_bot))
    {
        return;
    }
    for (level.gp_@KEY@_uj = int("0"); level.gp_@KEY@_uj < level.gp_@KEY@_ip_mach.size; level.gp_@KEY@_uj++)
    {
        level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_mach[level.gp_@KEY@_uj], ",");
        level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[3]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[4]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[5]);
        gp_@KEY@_world();
        // the spot the machine was snapped to (same rows, same order)
        if (isdefined(level.gp_@KEY@_ip_mpos) && isdefined(level.gp_@KEY@_ip_mpos[level.gp_@KEY@_uj]))
        {
            level.gp_@KEY@_w = level.gp_@KEY@_ip_mpos[level.gp_@KEY@_uj];
        }
        if (distance2d(level.gp_@KEY@_up.origin, level.gp_@KEY@_w) < 80 && (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) * (level.gp_@KEY@_up.origin[2] - level.gp_@KEY@_w[2]) < 14400)
        {
            level.gp_@KEY@_mnear = level.gp_@KEY@_uj;
            break;
        }
    }
    if (level.gp_@KEY@_mnear < int("0"))
    {
        level.gp_@KEY@_ip_hint[level.gp_@KEY@_ui] = int("-1");
        level.gp_@KEY@_up.gp_@KEY@_mheld = undefined;
        return;
    }
    level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_mach[level.gp_@KEY@_mnear], ",");
    if (level.gp_@KEY@_ip_hint[level.gp_@KEY@_ui] != 1000 + level.gp_@KEY@_mnear)
    {
        level.gp_@KEY@_ip_hint[level.gp_@KEY@_ui] = 1000 + level.gp_@KEY@_mnear;
        // 12-01 BO3 hint: "Hold [Use] for <name> [Cost: N]" (perks: the BO3 price, a level-up costs like the shop's)
        if (level.gp_@KEY@_uf[int("0")] == "perk")
        {
            level.gp_@KEY@_up.gp_@KEY@_mf = level.gp_@KEY@_uf;
            level.gp_@KEY@_up gp_@KEY@_ip_perkprice();
            if (level.gp_@KEY@_up.gp_@KEY@_plv >= 1 && level.gp_@KEY@_uf[1] != "rnd")
            {
                level.gp_@KEY@_up iprintlnbold("Hold [Use] for " + level.gp_@KEY@_uf[8] + " Lv." + (level.gp_@KEY@_up.gp_@KEY@_plv + 1) + " [Cost: " + level.gp_@KEY@_up.gp_@KEY@_want + "]");
            }
            else
            {
                level.gp_@KEY@_up iprintlnbold("Hold [Use] for " + level.gp_@KEY@_uf[8] + " [Cost: " + level.gp_@KEY@_up.gp_@KEY@_want + "]");
            }
        }
        else if (level.gp_@KEY@_uf[int("0")] == "wallbuy")
        {
            // 12-01 BO3 wall-buy hint: gun + its ammo (half price, buying again when you hold it)
            level.gp_@KEY@_up iprintlnbold("Hold [Use] for " + level.gp_@KEY@_uf[8] + " [Cost: " + level.gp_@KEY@_uf[2] + "] Ammo [Cost: " + int(int(level.gp_@KEY@_uf[2]) / 2) + "]");
        }
        else
        {
            level.gp_@KEY@_up iprintlnbold("Hold [Use] for " + level.gp_@KEY@_uf[8] + " [Cost: " + level.gp_@KEY@_uf[2] + "]");
        }
    }
    if (!level.gp_@KEY@_up usebuttonpressed())
    {
        level.gp_@KEY@_up.gp_@KEY@_mheld = undefined;
        return;
    }
    if (isdefined(level.gp_@KEY@_up.gp_@KEY@_mheld) || isdefined(level.gp_@KEY@_up.gp_@KEY@_mbusy))
    {
        return;
    }
    level.gp_@KEY@_up.gp_@KEY@_mheld = int("1");
    level.gp_@KEY@_up.gp_@KEY@_mrow = level.gp_@KEY@_ip_mach[level.gp_@KEY@_mnear];
    level.gp_@KEY@_up thread gp_@KEY@_ip_muse();
}

// self = player. Every value lives on self / level: Kronos GSC loses locals across a wait.
gp_@KEY@_ip_muse()
{
    self.gp_@KEY@_mbusy = int("1");
    self.gp_@KEY@_mf = strtok(self.gp_@KEY@_mrow, ",");
    self.gp_@KEY@_mk = self.gp_@KEY@_mf[int("0")];
    self.gp_@KEY@_mc = int(self.gp_@KEY@_mf[2]);
    if (self.gp_@KEY@_mk == "perk")
    {
        // 12-01: THIS player only (the old "buy|" command bought it for every player)
        self gp_@KEY@_ip_perkbuy();
        wait 0.5;
        self.gp_@KEY@_mbusy = undefined;
        return;
    }
    // 12-01 claude-mus-gameplay: BO3 wall-buy AMMO - a primary of this gun already held = half price, max ammo
    self.gp_@KEY@_mam = undefined;
    if (self.gp_@KEY@_mk == "wallbuy")
    {
        self.gp_@KEY@_pr = self getweaponslistprimaries();
        for (self.gp_@KEY@_wt = int("0"); isdefined(self.gp_@KEY@_pr) && self.gp_@KEY@_wt < self.gp_@KEY@_pr.size; self.gp_@KEY@_wt++)
        {
            self.gp_@KEY@_wo = self.gp_@KEY@_pr[self.gp_@KEY@_wt];
            if (isdefined(self.gp_@KEY@_wo) && !isnullweapon(self.gp_@KEY@_wo) && isdefined(self.gp_@KEY@_wo.basename) && issubstr("" + self.gp_@KEY@_wo.basename, self.gp_@KEY@_mf[1]))
            {
                self.gp_@KEY@_mam = self.gp_@KEY@_wo;
                self.gp_@KEY@_mc = int(self.gp_@KEY@_mc / 2);
                break;
            }
        }
    }
    self.gp_@KEY@_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(self.gp_@KEY@_pts) || self.gp_@KEY@_pts < self.gp_@KEY@_mc)
    {
        self iprintlnbold("^1Need " + self.gp_@KEY@_mc + " Essence");
        self.gp_@KEY@_mbusy = undefined;
        return;
    }
    self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.gp_@KEY@_pts - self.gp_@KEY@_mc);
    if (self.gp_@KEY@_mk == "wallbuy" && isdefined(self.gp_@KEY@_mam))
    {
        self givemaxammo(self.gp_@KEY@_mam);
        self iprintlnbold(self.gp_@KEY@_mf[8] + " ammo");
    }
    else if (self.gp_@KEY@_mk == "wallbuy")
    {
        self.gp_@KEY@_wn = self.gp_@KEY@_mf[1];
        self gp_@KEY@_ip_give();
    }
    else if (self.gp_@KEY@_mk == "box")
    {
        self.gp_@KEY@_boxl = strtok("@BOXW@", " ");
        self.gp_@KEY@_wn = self.gp_@KEY@_boxl[randomint(self.gp_@KEY@_boxl.size)];
@BOXWW@        self iprintlnbold("Mystery Box: " + self.gp_@KEY@_wn);
        self gp_@KEY@_ip_give();
    }
    else if (self.gp_@KEY@_mk == "pap")
    {
        self gp_@KEY@_ip_pap();
    }
    gp_@KEY@_log("machine", self.gp_@KEY@_mk + " used for " + self.gp_@KEY@_mc);
    wait 0.5;
    self.gp_@KEY@_mbusy = undefined;
}

// 12-01 machine floor: level.gp_@KEY@_w (machine row level.gp_@KEY@_ip_f, from gp_world) -> z on the host ground by
// the TILE rule (geo_<key>_snap: highest of 5 navmesh samples, the low side when within 64) + the machine's height
// over its room floor (dz - field 11); + level.gp_@KEY@_floorlift when a floor raise defines one. No navmesh: unchanged.
gp_@KEY@_ip_machz()
{
    level.gp_@KEY@_mzr = float("0");
    if (level.gp_@KEY@_ip_f.size > 11)
    {
        level.gp_@KEY@_mzr = level.gp_@KEY@_dz - float(level.gp_@KEY@_ip_f[11]);
    }
    if (level.gp_@KEY@_mzr < float("0"))
    {
        level.gp_@KEY@_mzr = float("0");
    }
    if (isdefined(level.gp_@KEY@_floorlift))
    {
        level.gp_@KEY@_mzr = level.gp_@KEY@_mzr + level.gp_@KEY@_floorlift;
    }
    if (getdvar(@"geo_@KEY@_snap", "1") != "1")
    {
        return;
    }
    level.gp_@KEY@_mzh = undefined;
    level.gp_@KEY@_mzl = undefined;
    for (level.gp_@KEY@_mzk = int("0"); level.gp_@KEY@_mzk < 5; level.gp_@KEY@_mzk++)
    {
        level.gp_@KEY@_mzo = (float("0"), float("0"), float("0"));
        if (level.gp_@KEY@_mzk == 1)
        {
            level.gp_@KEY@_mzo = (float("48"), float("0"), float("0"));
        }
        else if (level.gp_@KEY@_mzk == 2)
        {
            level.gp_@KEY@_mzo = (float("-48"), float("0"), float("0"));
        }
        else if (level.gp_@KEY@_mzk == 3)
        {
            level.gp_@KEY@_mzo = (float("0"), float("48"), float("0"));
        }
        else if (level.gp_@KEY@_mzk == 4)
        {
            level.gp_@KEY@_mzo = (float("0"), float("-48"), float("0"));
        }
        level.gp_@KEY@_mzp = getclosestpointonnavmesh(level.gp_@KEY@_w + level.gp_@KEY@_mzo);
        if (isdefined(level.gp_@KEY@_mzp) && distance2d(level.gp_@KEY@_mzp, level.gp_@KEY@_w) < 200)
        {
            if (!isdefined(level.gp_@KEY@_mzh) || level.gp_@KEY@_mzp[2] > level.gp_@KEY@_mzh)
            {
                level.gp_@KEY@_mzh = level.gp_@KEY@_mzp[2];
            }
            if (!isdefined(level.gp_@KEY@_mzl) || level.gp_@KEY@_mzp[2] < level.gp_@KEY@_mzl)
            {
                level.gp_@KEY@_mzl = level.gp_@KEY@_mzp[2];
            }
        }
    }
    if (!isdefined(level.gp_@KEY@_mzh))
    {
        return;
    }
    if (level.gp_@KEY@_mzl > level.gp_@KEY@_mzh - 64)
    {
        level.gp_@KEY@_mzh = level.gp_@KEY@_mzl;
    }
    else
    {
        level.gp_@KEY@_mzh = level.gp_@KEY@_mzh - 64;
    }
    level.gp_@KEY@_w = (level.gp_@KEY@_w[int("0")], level.gp_@KEY@_w[1], level.gp_@KEY@_mzh + level.gp_@KEY@_mzr);
}

// 12-04 look of machine level.gp_@KEY@_ip_m (row level.gp_@KEY@_ip_f). A catalog name is not always in the live map
// (Ashes: juggernog_on, every staminup / speed_cola / deadshot / death_perception: invisible). Then BO7's own perk
// machine (spawnscriptable, lit; seen live on Ashes 12-03 23:39), else the first stock machine the map has.
gp_@KEY@_ip_mlook()
{
    level.gp_@KEY@_ml = level.gp_@KEY@_ip_f[7];
    if (modelexists(level.gp_@KEY@_ml))
    {
        level.gp_@KEY@_ip_m setmodel(level.gp_@KEY@_ml);
        return;
    }
    if (issubstr(level.gp_@KEY@_ml, "_zm_machine_") && !issubstr(level.gp_@KEY@_ml, "_mod"))
    {
        level.gp_@KEY@_mb = level.gp_@KEY@_ml;
        if (getsubstr(level.gp_@KEY@_mb, level.gp_@KEY@_mb.size - 3, level.gp_@KEY@_mb.size) == "_on")
        {
            level.gp_@KEY@_mb = getsubstr(level.gp_@KEY@_mb, int("0"), level.gp_@KEY@_mb.size - 3);
        }
        level.gp_@KEY@_ms = spawnscriptable(level.gp_@KEY@_mb, level.gp_@KEY@_ip_m.origin, level.gp_@KEY@_ip_m.angles);
        if (isdefined(level.gp_@KEY@_ms))
        {
            level.gp_@KEY@_ip_m setmodel("tag_origin");
            if (!isdefined(level.gp_@KEY@_ip_msc))
            {
                level.gp_@KEY@_ip_msc = [];
            }
            level.gp_@KEY@_ip_msc[level.gp_@KEY@_ip_msc.size] = level.gp_@KEY@_ms;
            if (level.gp_@KEY@_ms getscriptablehaspart("base") && level.gp_@KEY@_ms getscriptableparthasstate("base", "power_on"))
            {
                level.gp_@KEY@_ms setscriptablepartstate("base", "power_on");
            }
            return;
        }
    }
    level.gp_@KEY@_mk = strtok("t10_zm_machine_quick_revive_on t10_zm_machine_elemental_pop_on t10_zm_machine_juggernog sat_zm_mystery_box", " ");
    if (level.gp_@KEY@_ip_f[int("0")] == "pap")
    {
        level.gp_@KEY@_mk = strtok("t10_zm_pap_fxanim sat_zm_weapon_machine_fxanim", " ");
    }
    if (level.gp_@KEY@_ip_f[int("0")] == "box")
    {
        level.gp_@KEY@_mk = strtok("sat_zm_mystery_box sat_zm_mystery_box_fxanim", " ");
    }
    for (level.gp_@KEY@_mn = int("0"); level.gp_@KEY@_mn < level.gp_@KEY@_mk.size; level.gp_@KEY@_mn++)
    {
        if (modelexists(level.gp_@KEY@_mk[level.gp_@KEY@_mn]))
        {
            gp_@KEY@_log("props", "machine model " + level.gp_@KEY@_ml + " is not in this map, shows " + level.gp_@KEY@_mk[level.gp_@KEY@_mn]);
            level.gp_@KEY@_ip_m setmodel(level.gp_@KEY@_mk[level.gp_@KEY@_mn]);
            return;
        }
    }
}

// 12-01 Pack-a-Punch light on machine level.gp_@KEY@_ip_m: BO7 field-trap lights orange + green = yellow (the
// blackwater_lake PaP pair; both load on every zombies host)
gp_@KEY@_ip_paplight()
{
    if (!level.gp_@KEY@_ip_m tagexists("tag_origin"))
    {
        return;
    }
    if (!isdefined(level.gp_@KEY@_fx_papo))
    {
        level.gp_@KEY@_fx_papo = loadfxasset("vfx_t10_gameplay_zm_field_trap_light_yellow");
        level.gp_@KEY@_fx_papg = loadfxasset("vfx_t10_gameplay_zm_field_trap_light_green");
    }
    if (isdefined(level.gp_@KEY@_fx_papo))
    {
        playfxontag(level.gp_@KEY@_fx_papo, level.gp_@KEY@_ip_m, "tag_origin");
    }
    if (isdefined(level.gp_@KEY@_fx_papg))
    {
        playfxontag(level.gp_@KEY@_fx_papg, level.gp_@KEY@_ip_m, "tag_origin");
    }
}

// 12-01 perk colour glow: a machine with an outline colour lights up (hudoutline, the perk's colour) while a real
// player is within 600 of it, and turns off again when nobody is (outlines show through walls)
gp_@KEY@_ip_glow()
{
    if (!isdefined(level.gp_@KEY@_ip_mcol) || level.gp_@KEY@_ip_mcol.size < 1)
    {
        return;
    }
    level.gp_@KEY@_gk = getarraykeys(level.gp_@KEY@_ip_mcol);
    for (level.gp_@KEY@_gi = int("0"); level.gp_@KEY@_gi < level.gp_@KEY@_gk.size; level.gp_@KEY@_gi++)
    {
        level.gp_@KEY@_gn = level.gp_@KEY@_gk[level.gp_@KEY@_gi];
        level.gp_@KEY@_ge = level.gp_@KEY@_ip_ment[level.gp_@KEY@_gn];
        if (!isdefined(level.gp_@KEY@_ge))
        {
            continue;
        }
        level.gp_@KEY@_gon = int("0");
        for (level.gp_@KEY@_gj = int("0"); level.gp_@KEY@_gj < level.players.size; level.gp_@KEY@_gj++)
        {
            level.gp_@KEY@_gp = level.players[level.gp_@KEY@_gj];
            if (!isdefined(level.gp_@KEY@_gp) || !isalive(level.gp_@KEY@_gp) || isbot(level.gp_@KEY@_gp) || isdefined(level.gp_@KEY@_gp.bw_is_bot))
            {
                continue;
            }
            if (distance(level.gp_@KEY@_gp.origin, level.gp_@KEY@_ge.origin) < 600)
            {
                level.gp_@KEY@_gon = int("1");
                break;
            }
        }
        if (level.gp_@KEY@_gon != level.gp_@KEY@_ip_mglo[level.gp_@KEY@_gn])
        {
            level.gp_@KEY@_ip_mglo[level.gp_@KEY@_gn] = level.gp_@KEY@_gon;
            if (level.gp_@KEY@_gon == 1)
            {
                level.gp_@KEY@_ge hudoutlineenable(level.gp_@KEY@_ip_mcol[level.gp_@KEY@_gn]);
            }
            else
            {
                level.gp_@KEY@_ge hudoutlinedisable();
            }
        }
    }
}

// 12-01 self = player, self.gp_@KEY@_mf = perk row: self.gp_@KEY@_plv (Blackwing level), gp_@KEY@_want (our price:
// the BO3 cost, a level-up = cost * 0.5 * (level + 1) like the shop; cost 0 = the shop price) and gp_@KEY@_shop (what
// the Blackwing perk shop (zm_blackwing_perks bw_perk_price) charges for the same step)
gp_@KEY@_ip_perkprice()
{
    // 12-01 claude-perk-machines: what "rnd" = a random perk machine (Wunderfizz style): ip_perkrnd picks the perk
    if (self.gp_@KEY@_mf[1] == "rnd")
    {
        self gp_@KEY@_ip_perkrnd();
    }
    else
    {
        self.gp_@KEY@_pidx = int(self.gp_@KEY@_mf[1]);
    }
    self.gp_@KEY@_plv = int("0");
    if (isdefined(self.bw_p_lv) && isdefined(self.bw_p_lv[self.gp_@KEY@_pidx]))
    {
        self.gp_@KEY@_plv = self.bw_p_lv[self.gp_@KEY@_pidx];
    }
    self.gp_@KEY@_shop = 2000;
    if (isdefined(level.bw_p_cost) && isdefined(level.bw_p_cost[self.gp_@KEY@_pidx]))
    {
        self.gp_@KEY@_shop = level.bw_p_cost[self.gp_@KEY@_pidx];
    }
    self.gp_@KEY@_want = int(self.gp_@KEY@_mf[2]);
    if (self.gp_@KEY@_want < 1)
    {
        self.gp_@KEY@_want = self.gp_@KEY@_shop;
    }
    if (self.gp_@KEY@_plv >= 1)
    {
        self.gp_@KEY@_shop = int(self.gp_@KEY@_shop * 0.5 * (self.gp_@KEY@_plv + 1));
        // a random machine keeps its one flat price (the shop step is still settled)
        if (self.gp_@KEY@_mf[1] != "rnd")
        {
            self.gp_@KEY@_want = int(self.gp_@KEY@_want * 0.5 * (self.gp_@KEY@_plv + 1));
        }
    }
    if (getdvarint("bw_perk_free", int("0")))
    {
        self.gp_@KEY@_shop = int("0");
        self.gp_@KEY@_want = int("0");
    }
}

// 12-01 claude-perk-machines: self = player, self.gp_@KEY@_mf = a "rnd" perk row -> self.gp_@KEY@_pidx = a random
// shop perk from field 12 ("all" = every shop perk, else "3|17|42"), preferring one this player does not hold yet
// (24 tries). Self fields only (Kronos: locals die across waits; no literal zero).
gp_@KEY@_ip_perkrnd()
{
    self.gp_@KEY@_rpool = [];
    if (self.gp_@KEY@_mf.size > 12 && self.gp_@KEY@_mf[12] != "all" && self.gp_@KEY@_mf[12] != "-")
    {
        self.gp_@KEY@_rpool = strtok(self.gp_@KEY@_mf[12], "|");
    }
    self.gp_@KEY@_rcnt = 215;
    if (isdefined(level.bw_p_count) && level.bw_p_count >= 1)
    {
        self.gp_@KEY@_rcnt = level.bw_p_count;
    }
    self.gp_@KEY@_pidx = int("0");
    for (self.gp_@KEY@_ri = int("0"); self.gp_@KEY@_ri < 24; self.gp_@KEY@_ri++)
    {
        if (self.gp_@KEY@_rpool.size >= 1)
        {
            self.gp_@KEY@_pidx = int(self.gp_@KEY@_rpool[randomint(self.gp_@KEY@_rpool.size)]);
        }
        else
        {
            self.gp_@KEY@_pidx = randomint(self.gp_@KEY@_rcnt);
        }
        if (!isdefined(self.bw_p_lv) || !isdefined(self.bw_p_lv[self.gp_@KEY@_pidx]) || self.bw_p_lv[self.gp_@KEY@_pidx] < 1)
        {
            return;
        }
    }
}

// 12-01 self = player: buys Blackwing perk <row what> for THIS player only at our (BO3) price. The perk shop's
// one-player command is "fizzbuy|<idx>" for level.bw_fizz_shop_player at the shop price: the difference is settled
// first (Essence - our price + shop price), and undone when the level did not go up (cap, max, perks off).
gp_@KEY@_ip_perkbuy()
{
    self gp_@KEY@_ip_perkprice();
    if (!isdefined(level.bw_p_count))
    {
        self iprintlnbold("^1Blackwing perks are not running");
        return;
    }
    if (self.gp_@KEY@_plv >= 6)
    {
        self iprintlnbold(self.gp_@KEY@_mf[8] + " is already MAX Lv.6");
        return;
    }
    self.gp_@KEY@_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(self.gp_@KEY@_pts) || self.gp_@KEY@_pts < self.gp_@KEY@_want)
    {
        self iprintlnbold("^1Need " + self.gp_@KEY@_want + " Essence");
        return;
    }
    // one shop command at a time (another player's buy in flight: wait up to 3 s)
    for (self.gp_@KEY@_pw = int("0"); self.gp_@KEY@_pw < 30 && isdefined(level.gp_@KEY@_pbusy); self.gp_@KEY@_pw++)
    {
        wait 0.1;
    }
    level.gp_@KEY@_pbusy = int("1");
    self.gp_@KEY@_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(self.gp_@KEY@_pts) || self.gp_@KEY@_pts < self.gp_@KEY@_want)
    {
        level.gp_@KEY@_pbusy = undefined;
        self iprintlnbold("^1Need " + self.gp_@KEY@_want + " Essence");
        return;
    }
    self.gp_@KEY@_plv0 = self.gp_@KEY@_plv;
    self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.gp_@KEY@_pts - self.gp_@KEY@_want + self.gp_@KEY@_shop);
    level.bw_fizz_shop_player = self;
    level.bw_fizz_shop_until = gettime() + 5000;
    self.gp_@KEY@_pcmd = "fizzbuy|" + self.gp_@KEY@_pidx + "|sr" + gettime();
    setdvar("bw_perk_cmd", self.gp_@KEY@_pcmd);
    for (self.gp_@KEY@_pw = int("0"); self.gp_@KEY@_pw < 20; self.gp_@KEY@_pw++)
    {
        wait 0.1;
        if (isdefined(level.bw_perk_last_cmd) && level.bw_perk_last_cmd == self.gp_@KEY@_pcmd)
        {
            break;
        }
    }
    waitframe();
    self.gp_@KEY@_plv1 = int("0");
    if (isdefined(self.bw_p_lv) && isdefined(self.bw_p_lv[self.gp_@KEY@_pidx]))
    {
        self.gp_@KEY@_plv1 = self.bw_p_lv[self.gp_@KEY@_pidx];
    }
    if (self.gp_@KEY@_plv1 <= self.gp_@KEY@_plv0)
    {
        // not bought (perk limit, perks switched off, command not taken): the shop took nothing, undo the settle
        self.gp_@KEY@_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
        if (isdefined(self.gp_@KEY@_pts))
        {
            self.gp_@KEY@_pts = self.gp_@KEY@_pts + self.gp_@KEY@_want - self.gp_@KEY@_shop;
            if (self.gp_@KEY@_pts < int("0"))
            {
                self.gp_@KEY@_pts = int("0");
            }
            self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.gp_@KEY@_pts);
        }
        self iprintlnbold("^1" + self.gp_@KEY@_mf[8] + " not bought (refunded)");
        gp_@KEY@_log("machine", "perk " + self.gp_@KEY@_mf[8] + " (shop " + self.gp_@KEY@_pidx + ") NOT bought, level " + self.gp_@KEY@_plv0);
    }
    else
    {
        if (self.gp_@KEY@_mf[1] == "rnd" && isdefined(level.bw_p_name) && isdefined(level.bw_p_name[self.gp_@KEY@_pidx]))
        {
            self iprintlnbold(self.gp_@KEY@_mf[8] + ": " + level.bw_p_name[self.gp_@KEY@_pidx] + " Lv." + self.gp_@KEY@_plv1);
        }
        else
        {
            self iprintlnbold(self.gp_@KEY@_mf[8] + " Lv." + self.gp_@KEY@_plv1);
        }
        // 12-01 claude-perk-machines: field 13 = a BO7 sound alias played where the buyer stands (- = none)
        if (self.gp_@KEY@_mf.size > 13 && self.gp_@KEY@_mf[13] != "-")
        {
            playsoundatpos(self.origin, self.gp_@KEY@_mf[13]);
        }
        gp_@KEY@_log("machine", "perk " + self.gp_@KEY@_mf[8] + " (shop " + self.gp_@KEY@_pidx + ") Lv." + self.gp_@KEY@_plv1 + " for " + self.gp_@KEY@_want);
    }
    level.gp_@KEY@_pbusy = undefined;
}

gp_@KEY@_ip_refund()
{
    self.gp_@KEY@_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (isdefined(self.gp_@KEY@_pts))
    {
        self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.gp_@KEY@_pts + self.gp_@KEY@_mc);
    }
}

gp_@KEY@_ip_build()
{
    self.gp_@KEY@_wb = weapon::buildweapon(self.gp_@KEY@_wn, getweapondefaultattachments(self.gp_@KEY@_wn));
}

gp_@KEY@_ip_give()
{
    self.gp_@KEY@_wb = undefined;
    self thread gp_@KEY@_ip_build();
    waitframe();
    waitframe();
    if (!isdefined(self.gp_@KEY@_wb) || isnullweapon(self.gp_@KEY@_wb))
    {
        self iprintlnbold("^1could not build " + self.gp_@KEY@_wn + " (refunded)");
        self gp_@KEY@_ip_refund();
        return;
    }
    // built by append: an array literal [w] compiles its key as a literal 0
    self.gp_@KEY@_wl = [];
    self.gp_@KEY@_wl[self.gp_@KEY@_wl.size] = self.gp_@KEY@_wb;
    self loadweaponsforplayer(self.gp_@KEY@_wl, 1);
    for (self.gp_@KEY@_wt = int("0"); self.gp_@KEY@_wt < 30; self.gp_@KEY@_wt++)
    {
        if (self hasloadedviewweapons(self.gp_@KEY@_wl))
        {
            break;
        }
        wait 0.1;
    }
    self.gp_@KEY@_pr = self getweaponslistprimaries();
    if (isdefined(self.gp_@KEY@_pr) && self.gp_@KEY@_pr.size >= 3)
    {
        self.gp_@KEY@_wold = self getcurrentweapon();
        if (isdefined(self.gp_@KEY@_wold) && !isnullweapon(self.gp_@KEY@_wold))
        {
            self takeweapon(self.gp_@KEY@_wold);
            wait 0.1;
        }
    }
    self giveweapon(self.gp_@KEY@_wb, undefined, int("0"), -1, int("0"));
    self assignweaponprimaryslot(self.gp_@KEY@_wb);
    self switchtoweapon(self.gp_@KEY@_wb);
    self givemaxammo(self.gp_@KEY@_wb);
}

gp_@KEY@_ip_pap_call()
{
    self.gp_@KEY@_pnew = self utility::callsharedfunc(#"pack_a_punch", #"pap_weapon", self.gp_@KEY@_pg, self.gp_@KEY@_pl, int("0"), undefined, undefined, int("0"), int("0"), self.gp_@KEY@_pt);
}

gp_@KEY@_ip_pap()
{
    self.gp_@KEY@_pg = self getcurrentweapon();
    if (!isdefined(self.gp_@KEY@_pg) || isnullweapon(self.gp_@KEY@_pg))
    {
        self iprintlnbold("^1no gun to Pack-a-Punch (refunded)");
        self gp_@KEY@_ip_refund();
        return;
    }
    self.gp_@KEY@_pl = self utility::callsharedfunc(#"pack_a_punch", #"get_pap_level", self.gp_@KEY@_pg);
    if (!isdefined(self.gp_@KEY@_pl) || self.gp_@KEY@_pl < int("0"))
    {
        self.gp_@KEY@_pl = int("0");
    }
    if (self.gp_@KEY@_pl >= 3)
    {
        self iprintlnbold("already max Pack-a-Punch (refunded)");
        self gp_@KEY@_ip_refund();
        return;
    }
    self.gp_@KEY@_pt = self.gp_@KEY@_pl;
    self.gp_@KEY@_pt++;
    self.gp_@KEY@_pnew = undefined;
    self thread gp_@KEY@_ip_pap_call();
    waitframe();
    waitframe();
    if (!isdefined(self.gp_@KEY@_pnew) || isnullweapon(self.gp_@KEY@_pnew))
    {
        self iprintlnbold("^1Pack-a-Punch failed (refunded)");
        self gp_@KEY@_ip_refund();
        return;
    }
    self assignweaponprimaryslot(self.gp_@KEY@_pnew);
    self switchtoweapon(self.gp_@KEY@_pnew);
    self givemaxammo(self.gp_@KEY@_pnew);
    self iprintlnbold("Pack-a-Punch " + self.gp_@KEY@_pt);
}

// 12-01 SURVIVAL PADS (arena builds): pad row level.gp_@KEY@_uj (fields in level.gp_@KEY@_uf) -> level.gp_@KEY@_ip_padok[uj]
// 1 when both ends are within the arena radius - 150 of its centre, else 0 (logged once). Uses the real anchor base.
gp_@KEY@_ip_padcheck()
{
    level.gp_@KEY@_ip_padok[level.gp_@KEY@_uj] = int("1");
    for (level.gp_@KEY@_pcs = int("0"); level.gp_@KEY@_pcs < 2; level.gp_@KEY@_pcs++)
    {
        level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[level.gp_@KEY@_pcs * 3]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[level.gp_@KEY@_pcs * 3 + 1]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[level.gp_@KEY@_pcs * 3 + 2]);
        gp_@KEY@_world();
        level.gp_@KEY@_pcd = int(distance2d(level.gp_@KEY@_w, (float("@ARX@"), float("@ARY@"), level.gp_@KEY@_w[2])));
        if (int("@ARR@") > int("0") && level.gp_@KEY@_pcd > int("@ARR@") - 150 && level.gp_@KEY@_ip_padok[level.gp_@KEY@_uj] == int("1"))
        {
            level.gp_@KEY@_ip_padok[level.gp_@KEY@_uj] = int("0");
            level.gp_@KEY@_pce = "A";
            if (level.gp_@KEY@_pcs == 1)
            {
                level.gp_@KEY@_pce = "B";
            }
            gp_@KEY@_log("pad", "pad " + (level.gp_@KEY@_uj + 1) + " disabled on Survival: " + level.gp_@KEY@_pce + " end " + level.gp_@KEY@_pcd + " from centre (radius @ARR@ - 150)");
        }
    }
}

gp_@KEY@_ip_padrows()
{
    r = [];
@PADROWS@
    return r;
}

gp_@KEY@_ip_doorrows()
{
    r = [];
@DOORROWS@
    return r;
}

// one door purchase for player level.gp_@KEY@_bp, door row level.gp_@KEY@_bi (the USE path and the self-test share it).
// -> level.gp_@KEY@_bok 1 when bought
gp_@KEY@_ip_buy()
{
    level.gp_@KEY@_bok = int("0");
    level.gp_@KEY@_bf = strtok(level.gp_@KEY@_ip_doors[level.gp_@KEY@_bi], ",");
    level.gp_@KEY@_bc = int(level.gp_@KEY@_bf[4]);
    level.gp_@KEY@_bpts = level.gp_@KEY@_bp namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(level.gp_@KEY@_bpts) || level.gp_@KEY@_bpts < level.gp_@KEY@_bc)
    {
        level.gp_@KEY@_bp iprintlnbold("^1Need " + level.gp_@KEY@_bc + " Essence");
        return;
    }
    level.gp_@KEY@_bp namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.gp_@KEY@_bpts - level.gp_@KEY@_bc);
    level.gp_@KEY@_ip_bought = level.gp_@KEY@_ip_bought + " " + level.gp_@KEY@_bf[int("0")];
    setdvar(@"geo_@KEY@_doors", level.gp_@KEY@_ip_bought);
    iprintlnbold("Door opened");
    gp_@KEY@_log("door", "bought " + level.gp_@KEY@_bf[int("0")] + " for " + level.gp_@KEY@_bc);
    level.gp_@KEY@_bok = int("1");
}

// 12-01: arena (Survival) builds only. Is level.gp_@KEY@_w outside the Survival arena? -> level.gp_@KEY@_sout 1 / 0
// and level.gp_@KEY@_sard = its 2D distance to the arena centre. Standard builds: always inside. (Survival matches
// ENDED ~20 s after the self-test's pad test moved the host to a pad B end 18,000+ units from the arena.)
gp_@KEY@_st_arena()
{
    level.gp_@KEY@_sout = int("0");
    level.gp_@KEY@_sard = int("0");
    if (int("@ARENA@") == int("0"))
    {
        return;
    }
    level.gp_@KEY@_sard = int(distance2d(level.gp_@KEY@_w, (float("@ARX@"), float("@ARY@"), level.gp_@KEY@_w[2])));
    if (int("@ARR@") > int("0") && level.gp_@KEY@_sard > int("@ARR@"))
    {
        level.gp_@KEY@_sout = int("1");
    }
}

// census source preference for class level.gp_@KEY@_pc (12-01, called from the census once per class):
// level.gp_@KEY@_pv = the shared store's saved pick "x y z" (an earlier self-test's alternate-source winner or
// wall_piece_check apply) - it wins alone; else level.gp_@KEY@_pb = "x y;x y" the brushes wall_piece_check proved
// (baked by map_import.py). The matches become the class's source AND its whole round-robin list (geo_@KEY@_rr).
gp_@KEY@_src_pref()
{
    if (!isdefined(level.gp_@KEY@_clsall) || !isdefined(level.gp_@KEY@_clsall[level.gp_@KEY@_pc]))
    {
        return;
    }
    level.gp_@KEY@_pnew = [];
    level.gp_@KEY@_pwhy = "proven by the wall piece check";
    level.gp_@KEY@_pl = strtok(level.gp_@KEY@_pb, ";");
    if (isdefined(level.gp_@KEY@_pv) && ("" + level.gp_@KEY@_pv) != "")
    {
        level.gp_@KEY@_pl = [];
        level.gp_@KEY@_pl[level.gp_@KEY@_pl.size] = "" + level.gp_@KEY@_pv;
        level.gp_@KEY@_pwhy = "saved pick";
    }
    for (level.gp_@KEY@_ppi = int("0"); level.gp_@KEY@_ppi < level.gp_@KEY@_pl.size; level.gp_@KEY@_ppi++)
    {
        level.gp_@KEY@_spf = strtok(level.gp_@KEY@_pl[level.gp_@KEY@_ppi], " ");
        if (level.gp_@KEY@_spf.size < 2)
        {
            continue;
        }
        for (level.gp_@KEY@_spi = int("0"); level.gp_@KEY@_spi < level.gp_@KEY@_clsall[level.gp_@KEY@_pc].size; level.gp_@KEY@_spi++)
        {
            level.gp_@KEY@_spe = level.gp_@KEY@_clsall[level.gp_@KEY@_pc][level.gp_@KEY@_spi];
            if (isdefined(level.gp_@KEY@_spe) && distance2d(level.gp_@KEY@_spe.origin, (float(level.gp_@KEY@_spf[int("0")]), float(level.gp_@KEY@_spf[1]), float("0"))) < 4)
            {
                level.gp_@KEY@_pnew[level.gp_@KEY@_pnew.size] = level.gp_@KEY@_spe;
                break;
            }
        }
    }
    if (level.gp_@KEY@_pnew.size > int("0"))
    {
        level.gp_@KEY@_cls[level.gp_@KEY@_pc] = level.gp_@KEY@_pnew[int("0")];
        level.gp_@KEY@_clsall[level.gp_@KEY@_pc] = level.gp_@KEY@_pnew;
        gp_@KEY@_log("census_src_" + level.gp_@KEY@_pc, "class " + level.gp_@KEY@_pc + " cloned from " + level.gp_@KEY@_pnew.size + " brush(es) " + level.gp_@KEY@_pwhy + ", first at " + int(level.gp_@KEY@_pnew[int("0")].origin[int("0")]) + " " + int(level.gp_@KEY@_pnew[int("0")].origin[1]));
    }
}

// tile entity level.gp_@KEY@_te -> its planned centre level.gp_@KEY@_tc (the loader moved its bounds middle there)
gp_@KEY@_st_centre()
{
    level.gp_@KEY@_tm = level.gp_@KEY@_te getboundsmidpoint();
    level.gp_@KEY@_tc = level.gp_@KEY@_te.origin;
    if (isdefined(level.gp_@KEY@_tm))
    {
        if (distance(level.gp_@KEY@_tm, level.gp_@KEY@_te.origin) <= distance(level.gp_@KEY@_tm, (float("0"), float("0"), float("0"))))
        {
            level.gp_@KEY@_tc = level.gp_@KEY@_tm;
        }
        else
        {
            level.gp_@KEY@_tc = level.gp_@KEY@_te.origin + level.gp_@KEY@_tm;
        }
    }
}

// push the host along level.gp_@KEY@_sfw for 1.5 s (setvelocity 260, the geo probe's proven push) from
// level.gp_@KEY@_sg -> level.gp_@KEY@_spm = how far he got along it
gp_@KEY@_st_push()
{
    if (!isdefined(level.gp_@KEY@_sh) || !isalive(level.gp_@KEY@_sh))
    {
        level.gp_@KEY@_spm = float("0");
        level.gp_@KEY@_sp0 = level.gp_@KEY@_sg;
        level.gp_@KEY@_sp1 = level.gp_@KEY@_sg;
        return;
    }
    level.gp_@KEY@_sh setorigin(level.gp_@KEY@_sg);
    wait 0.3;
    level.gp_@KEY@_sp0 = level.gp_@KEY@_sh.origin;
    for (level.gp_@KEY@_swk = int("0"); level.gp_@KEY@_swk < 30; level.gp_@KEY@_swk++)
    {
        if (isdefined(level.gp_@KEY@_sh) && isalive(level.gp_@KEY@_sh))
        {
            level.gp_@KEY@_sh setvelocity(level.gp_@KEY@_sfw * 260);
        }
        wait 0.05;
    }
    if (!isdefined(level.gp_@KEY@_sh))
    {
        level.gp_@KEY@_spm = float("0");
        level.gp_@KEY@_sp1 = level.gp_@KEY@_sp0;
        return;
    }
    level.gp_@KEY@_sp1 = level.gp_@KEY@_sh.origin;
    level.gp_@KEY@_sdv = level.gp_@KEY@_sh.origin - level.gp_@KEY@_sp0;
    level.gp_@KEY@_spm = level.gp_@KEY@_sdv[int("0")] * level.gp_@KEY@_sfw[int("0")] + level.gp_@KEY@_sdv[1] * level.gp_@KEY@_sfw[1];
}

// SELF-TEST (dvar geo_@KEY@_selftest 1, or values.selftest = 1 in kronos\geo_@KEY@_cfg\settings.json). Runs once,
// after the first rooms stream in, with the host (about a minute). Summary in its own dvar geo_@KEY@_st:
// "selftest: walls B/N blocked, door OK/FAIL, pad OK/FAIL, nav rooms R/T" (+ geo_@KEY@_dbg and the store file
// kronos\geo_port_dbg\@KEY@.json, keys @KEY@.selftest*).
gp_@KEY@_ip_selftest()
{
    // 11-30: the self-test's own clones (reference + tile pushes, ~16) are reserved in the stream budget, and a
    // WATCHDOG starts the room tour after 6 minutes even if a stage hangs or this thread dies (Giant Farm: stuck at
    // "walls, stop 1 of 5, tested 0" for 5+ minutes while rooms were being evicted under it)
    level.gp_@KEY@_streserve = 16;
    level thread gp_@KEY@_st_watchdog();
    gp_@KEY@_log("selftest", "armed: waiting for rooms to stream in and settle (max 60 s)");
    setdvar(@"geo_@KEY@_st", "selftest: armed, waiting for rooms");
    // rooms in (20+ live tiles) and calm (no build / removal for 4 s); give up after 60 s
    level.gp_@KEY@_sw = int("0");
    level.gp_@KEY@_scalm = int("0");
    while (level.gp_@KEY@_sw < 60 && level.gp_@KEY@_scalm == int("0"))
    {
        wait 1;
        level.gp_@KEY@_sw++;
        if (isdefined(level.gp_@KEY@_live) && level.gp_@KEY@_live >= 20 && isdefined(level.gp_@KEY@_lastact) && gettime() - level.gp_@KEY@_lastact > 4000)
        {
            level.gp_@KEY@_scalm = int("1");
        }
    }
    if (level.gp_@KEY@_scalm != 1)
    {
        gp_@KEY@_log("selftest", "FAIL timeout (rooms never settled): live tiles " + level.gp_@KEY@_live + ", map entities " + getentarray().size);
        setdvar(@"geo_@KEY@_st", "selftest: FAIL timeout (rooms never settled)");
        return;
    }
    setdvar(@"geo_@KEY@_st", "selftest: running (walls)");
    level.gp_@KEY@_sh = level.players[int("0")];
    if (!isdefined(level.gp_@KEY@_sh) || !isalive(level.gp_@KEY@_sh))
    {
        gp_@KEY@_log("selftest", "FAIL: no live host");
        setdvar(@"geo_@KEY@_st", "selftest: FAIL no live host");
        return;
    }
    level.gp_@KEY@_shome = level.gp_@KEY@_sh.origin;
    level.gp_@KEY@_sabort = int("0");
    level.gp_@KEY@_sdone = int("1");
    gp_@KEY@_st_reference();
    // (a) walls: the geo probe's PLAYER push (traces do not see player collision in BO7). SAFE sampling (11-30: a
    // force-load sweep over every room crashed BO7): at most 5 stops (home + 4 rooms spread over the map), the host
    // waits there for calm rooms (no force), then up to 4 wall tiles of the rooms ALREADY loaded are tested. Stops after
    // 3 minutes, and not at all while the map has more than 760 entities. Per tile: =BLOCKS / =FAILS / =MISS.
    level.gp_@KEY@_sn = int("0");
    level.gp_@KEY@_sb = int("0");
    level.gp_@KEY@_ssk = int("0");
    level.gp_@KEY@_supper = int("0");
    level.gp_@KEY@_sfixed = "";
    level.gp_@KEY@_stx = "";
    level.gp_@KEY@_sbad = "";
    level.gp_@KEY@_sbadn = int("0");
    level.gp_@KEY@_sbadp = [];
    level.gp_@KEY@_snoload = int("0");
    // 12-01: wall box ids (tile gp_box): boxes tried (one tested tile per distinct box), fail count per box (+ order),
    // the named bad spots, the jump check and the doorway pass check
    level.gp_@KEY@_sbox = [];
    level.gp_@KEY@_sfb = [];
    level.gp_@KEY@_sfbk = [];
    level.gp_@KEY@_sbadx = "";
    level.gp_@KEY@_sjn = int("0");
    level.gp_@KEY@_sjp = int("0");
    level.gp_@KEY@_sjf = "";
    level.gp_@KEY@_sdp = "none";
    level.gp_@KEY@_swt0 = gettime();
    // stops: home, then rooms at 1/4, 2/4, 3/4 and the end of the list ordered by distance from home
    level.gp_@KEY@_sord = [];
    level.gp_@KEY@_sodd = [];
    for (level.gp_@KEY@_sri = int("0"); level.gp_@KEY@_sri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_sri++)
    {
        level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_sri], "|");
        if (int(level.gp_@KEY@_rf[5]) < 8)
        {
            continue;
        }
        level.gp_@KEY@_dx = float(level.gp_@KEY@_rf[1]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_rf[2]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_rf[3]);
        gp_@KEY@_world();
        level.gp_@KEY@_sod = distance2d(level.gp_@KEY@_w, level.gp_@KEY@_shome);
        // insertion by distance (nearest first)
        level.gp_@KEY@_sins = level.gp_@KEY@_sord.size;
        for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_sord.size; level.gp_@KEY@_sq++)
        {
            if (level.gp_@KEY@_sodd[level.gp_@KEY@_sq] > level.gp_@KEY@_sod)
            {
                level.gp_@KEY@_sins = level.gp_@KEY@_sq;
                break;
            }
        }
        for (level.gp_@KEY@_sq = level.gp_@KEY@_sord.size; level.gp_@KEY@_sq > level.gp_@KEY@_sins; level.gp_@KEY@_sq--)
        {
            level.gp_@KEY@_sord[level.gp_@KEY@_sq] = level.gp_@KEY@_sord[level.gp_@KEY@_sq - 1];
            level.gp_@KEY@_sodd[level.gp_@KEY@_sq] = level.gp_@KEY@_sodd[level.gp_@KEY@_sq - 1];
        }
        level.gp_@KEY@_sord[level.gp_@KEY@_sins] = level.gp_@KEY@_sri;
        level.gp_@KEY@_sodd[level.gp_@KEY@_sins] = level.gp_@KEY@_sod;
    }
    for (level.gp_@KEY@_sstop = int("0"); level.gp_@KEY@_sstop < 5; level.gp_@KEY@_sstop++)
    {
        if (gettime() - level.gp_@KEY@_swt0 > 180000)
        {
            level.gp_@KEY@_stx = level.gp_@KEY@_stx + " (3-minute cap reached)";
            break;
        }
        if (level.gp_@KEY@_sstop > int("0"))
        {
            if (level.gp_@KEY@_sord.size < 1)
            {
                break;
            }
            level.gp_@KEY@_sidx = int(level.gp_@KEY@_sstop * level.gp_@KEY@_sord.size / 4);
            if (level.gp_@KEY@_sidx >= level.gp_@KEY@_sord.size)
            {
                level.gp_@KEY@_sidx = level.gp_@KEY@_sord.size - 1;
            }
            level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_sord[level.gp_@KEY@_sidx]], "|");
            level.gp_@KEY@_dx = float(level.gp_@KEY@_rf[1]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_rf[2]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_rf[3]);
            gp_@KEY@_world();
            level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_w);
            if (!isdefined(level.gp_@KEY@_snp))
            {
                level.gp_@KEY@_smsg = "no host navmesh at room " + level.gp_@KEY@_rf[int("0")];
                gp_@KEY@_st_skip();
                continue;
            }
            // 12-01 SURVIVAL-SAFE: arena builds never stop outside the arena radius (room middle or its navmesh point)
            gp_@KEY@_st_arena();
            if (level.gp_@KEY@_sout != 1)
            {
                level.gp_@KEY@_w = level.gp_@KEY@_snp;
                gp_@KEY@_st_arena();
            }
            if (level.gp_@KEY@_sout == 1)
            {
                level.gp_@KEY@_smsg = "skipped on Survival: room " + level.gp_@KEY@_rf[int("0")] + " is " + level.gp_@KEY@_sard + " from the arena centre, radius @ARR@";
                gp_@KEY@_st_skip();
                continue;
            }
            level.gp_@KEY@_sh setorigin(level.gp_@KEY@_snp + (float("0"), float("0"), float("8")));
            wait 3;
        }
        // calm rooms (no build / removal for 4 s), up to 3 tries of 15 s, like the door test
        level.gp_@KEY@_scalm = int("0");
        for (level.gp_@KEY@_spt = int("0"); level.gp_@KEY@_spt < 3 && level.gp_@KEY@_scalm != 1; level.gp_@KEY@_spt++)
        {
            gp_@KEY@_st_calm();
        }
        // 11-30 entity budget: every skip says why in the status dvar + log (a silent skip left the status on
        // "stop 1 of 5, tested 0"); a stop with under 16 entities free under the work cap is not tested at all
        level.gp_@KEY@_sfree = level.gp_@KEY@_cap - 80 - getentarray().size;
        if (level.gp_@KEY@_scalm != 1)
        {
            level.gp_@KEY@_smsg = "rooms busy (" + level.gp_@KEY@_sfree + " free)";
            gp_@KEY@_st_skip();
            continue;
        }
        if (level.gp_@KEY@_sfree < 16)
        {
            level.gp_@KEY@_smsg = "no budget (" + level.gp_@KEY@_sfree + " free)";
            gp_@KEY@_st_skip();
            continue;
        }
        setdvar(@"geo_@KEY@_st", "selftest: walls, stop " + (level.gp_@KEY@_sstop + 1) + " of 5, tested " + level.gp_@KEY@_sn + ", " + level.gp_@KEY@_sfree + " free");
        level.gp_@KEY@_shere = level.gp_@KEY@_sh.origin;
        // the stop's tile tests run in their OWN thread; this one waits at most 60 s for it. A test thread that hangs
        // or dies (a tile streamed out under a push) can no longer stop the self-test (11-30 Giant Farm)
        level.gp_@KEY@_sdone = int("0");
        level.gp_@KEY@_sabort = int("0");
        level thread gp_@KEY@_st_stop();
        for (level.gp_@KEY@_swait = int("0"); level.gp_@KEY@_swait < 60 && level.gp_@KEY@_sdone != 1; level.gp_@KEY@_swait++)
        {
            wait 1;
        }
        if (level.gp_@KEY@_sdone != 1)
        {
            level.gp_@KEY@_sabort = int("1");
            level.gp_@KEY@_smsg = "no answer in 60 s, test thread stopped (" + (level.gp_@KEY@_cap - 80 - getentarray().size) + " free)";
            gp_@KEY@_st_skip();
            // a live test thread sees the abort within one push (~4 s); a dead one never answers: go on after 20 s
            for (level.gp_@KEY@_swait = int("0"); level.gp_@KEY@_swait < 20 && level.gp_@KEY@_sdone != 1; level.gp_@KEY@_swait++)
            {
                wait 1;
            }
        }
    }
    level.gp_@KEY@_sabort = int("1");
    level.gp_@KEY@_sh setorigin(level.gp_@KEY@_shome);
    gp_@KEY@_log("selftest_walls", "" + level.gp_@KEY@_sb + " of " + level.gp_@KEY@_sn + " wall tiles stop a player push, one per wall box (" + level.gp_@KEY@_snoload + " rooms did not load; " + level.gp_@KEY@_ssk + " tiles without a usable push spot; " + level.gp_@KEY@_supper + " upper-row tiles not judged; jump check " + level.gp_@KEY@_sjp + "/" + level.gp_@KEY@_sjn + " held" + level.gp_@KEY@_sjf + "):" + level.gp_@KEY@_stx);
    gp_@KEY@_log("selftest_badspots", "tiles that let the player through at:" + level.gp_@KEY@_sbadx);
    // the host entities within 400 of the first 3 failing tiles (not our own tiles / players)
    level.gp_@KEY@_snear = "";
    if (level.gp_@KEY@_sbadn > int("0"))
    {
        level.gp_@KEY@_sall = getentarray();
        for (level.gp_@KEY@_sbq = int("0"); level.gp_@KEY@_sbq < level.gp_@KEY@_sbadn; level.gp_@KEY@_sbq++)
        {
            level.gp_@KEY@_snear = level.gp_@KEY@_snear + " @" + int(level.gp_@KEY@_sbadp[level.gp_@KEY@_sbq][int("0")]) + " " + int(level.gp_@KEY@_sbadp[level.gp_@KEY@_sbq][1]) + ":";
            level.gp_@KEY@_snc = int("0");
            for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_sall.size && level.gp_@KEY@_snc < 20; level.gp_@KEY@_sq++)
            {
                level.gp_@KEY@_se = level.gp_@KEY@_sall[level.gp_@KEY@_sq];
                if (!isdefined(level.gp_@KEY@_se) || !isdefined(level.gp_@KEY@_se.origin) || isdefined(level.gp_@KEY@_se.gp_flag) || isplayer(level.gp_@KEY@_se))
                {
                    continue;
                }
                if (distance2d(level.gp_@KEY@_se.origin, level.gp_@KEY@_sbadp[level.gp_@KEY@_sbq]) > 400)
                {
                    continue;
                }
                level.gp_@KEY@_snc++;
                level.gp_@KEY@_snear = level.gp_@KEY@_snear + " [" + level.gp_@KEY@_se.classname;
                if (isdefined(level.gp_@KEY@_se.targetname))
                {
                    level.gp_@KEY@_snear = level.gp_@KEY@_snear + " " + level.gp_@KEY@_se.targetname;
                }
                if (isdefined(level.gp_@KEY@_se.spawnflags))
                {
                    level.gp_@KEY@_snear = level.gp_@KEY@_snear + " sf" + level.gp_@KEY@_se.spawnflags;
                }
                level.gp_@KEY@_snear = level.gp_@KEY@_snear + " " + int(distance2d(level.gp_@KEY@_se.origin, level.gp_@KEY@_sbadp[level.gp_@KEY@_sbq])) + " away, z " + int(level.gp_@KEY@_se.origin[2]) + "]";
            }
        }
        gp_@KEY@_log("selftest_near", level.gp_@KEY@_snear);
    }
    // heat map for the importer (level fit can avoid these spots later): shared store key <key>_badspots
    nengine_store_load("geo_imp_cfg", "settings");
    nengine_store_set("geo_imp_cfg", "@KEY@_badspots", level.gp_@KEY@_sbad);
    nengine_store_save("geo_imp_cfg", "settings");
    // (b) door: the door nearest the host; go there, wait (up to 20 s) until its slab tiles have streamed in, give the
    // price, buy it like the USE path, check the slab tiles are gone
    level.gp_@KEY@_sdoor = "none";
    level.gp_@KEY@_sskip = "";
    setdvar(@"geo_@KEY@_st", "selftest: running (door)");
    level.gp_@KEY@_scalm = int("0");
    for (level.gp_@KEY@_spt = int("0"); level.gp_@KEY@_spt < 3 && level.gp_@KEY@_scalm != 1; level.gp_@KEY@_spt++)
    {
        gp_@KEY@_st_calm();
        if (level.gp_@KEY@_scalm != 1)
        {
            setdvar(@"geo_@KEY@_st", "selftest: door waits for calm rooms, try " + (level.gp_@KEY@_spt + 1) + " of 3");
            wait 2;
        }
    }
    if (level.gp_@KEY@_scalm != 1)
    {
        level.gp_@KEY@_sdoor = "skipped (rooms busy)";
    }
    else if (level.gp_@KEY@_ip_doors.size > int("0"))
    {
        level.gp_@KEY@_sbd = int("-1");
        level.gp_@KEY@_sbdd = float("1000000");
        for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_ip_doors.size; level.gp_@KEY@_sq++)
        {
            level.gp_@KEY@_bf = strtok(level.gp_@KEY@_ip_doors[level.gp_@KEY@_sq], ",");
            level.gp_@KEY@_dx = float(level.gp_@KEY@_bf[1]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_bf[2]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_bf[3]);
            gp_@KEY@_world();
            if (distance2d(level.gp_@KEY@_w, level.gp_@KEY@_shome) < level.gp_@KEY@_sbdd)
            {
                level.gp_@KEY@_sbdd = distance2d(level.gp_@KEY@_w, level.gp_@KEY@_shome);
                level.gp_@KEY@_sbd = level.gp_@KEY@_sq;
            }
        }
        level.gp_@KEY@_bi = level.gp_@KEY@_sbd;
        for (level.gp_@KEY@_sdq = int("0"); level.gp_@KEY@_sdq < level.gp_@KEY@_ip_doors.size; level.gp_@KEY@_sdq++)
        {
            level.gp_@KEY@_bf = strtok(level.gp_@KEY@_ip_doors[level.gp_@KEY@_sdq], ",");
            if (int("@ARENA@") != int("0"))
            {
                // arena builds: a door outside the arena is never picked (12-01)
                level.gp_@KEY@_dx = float(level.gp_@KEY@_bf[1]);
                level.gp_@KEY@_dy = float(level.gp_@KEY@_bf[2]);
                level.gp_@KEY@_dz = float(level.gp_@KEY@_bf[3]);
                gp_@KEY@_world();
                gp_@KEY@_st_arena();
                if (level.gp_@KEY@_sout == 1)
                {
                    continue;
                }
            }
            level.gp_@KEY@_sflag = "d:" + level.gp_@KEY@_bf[int("0")];
            gp_@KEY@_st_count();
            if (level.gp_@KEY@_scount > int("0"))
            {
                level.gp_@KEY@_bi = level.gp_@KEY@_sdq;
                break;
            }
        }
        level.gp_@KEY@_bf = strtok(level.gp_@KEY@_ip_doors[level.gp_@KEY@_bi], ",");
        level.gp_@KEY@_dx = float(level.gp_@KEY@_bf[1]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_bf[2]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_bf[3]);
        gp_@KEY@_world();
        level.gp_@KEY@_sflag = "d:" + level.gp_@KEY@_bf[int("0")];
        gp_@KEY@_st_count();
        // 12-01 SURVIVAL-SAFE: dvar geo_<key>_st_door 0 skips the door test (any build); arena (Survival) builds move
        // the host only to a spot inside the arena radius AND on host navmesh (never the raw room middle)
        level.gp_@KEY@_sskip = "";
        if (getdvar(@"geo_@KEY@_st_door", "1") == "0")
        {
            level.gp_@KEY@_sskip = "dvar geo_@KEY@_st_door 0";
        }
        else if (int("@ARENA@") != int("0"))
        {
            gp_@KEY@_st_arena();
            if (level.gp_@KEY@_sout == 1)
            {
                level.gp_@KEY@_sskip = "door " + level.gp_@KEY@_bf[int("0")] + " is " + level.gp_@KEY@_sard + " from the arena centre, radius @ARR@";
            }
            else if (level.gp_@KEY@_scount == int("0"))
            {
                if (level.gp_@KEY@_bf.size > 5 && int(level.gp_@KEY@_bf[5]) >= int("0"))
                {
                    level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[int(level.gp_@KEY@_bf[5])], "|");
                    level.gp_@KEY@_dx = float(level.gp_@KEY@_rf[1]);
                    level.gp_@KEY@_dy = float(level.gp_@KEY@_rf[2]);
                    level.gp_@KEY@_dz = float(level.gp_@KEY@_rf[3]);
                    gp_@KEY@_world();
                }
                gp_@KEY@_st_arena();
                level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_w);
                if (level.gp_@KEY@_sout == 1)
                {
                    level.gp_@KEY@_sskip = "door " + level.gp_@KEY@_bf[int("0")] + " room is " + level.gp_@KEY@_sard + " from the arena centre, radius @ARR@";
                }
                else if (!isdefined(level.gp_@KEY@_snp) || distance2d(level.gp_@KEY@_snp, level.gp_@KEY@_w) >= 256 || (level.gp_@KEY@_snp[2] - level.gp_@KEY@_w[2]) * (level.gp_@KEY@_snp[2] - level.gp_@KEY@_w[2]) > 9216)
                {
                    level.gp_@KEY@_sskip = "door " + level.gp_@KEY@_bf[int("0")] + " room has no host navmesh within 256 / 96";
                }
            }
            // back to the door point for the normal path below
            level.gp_@KEY@_dx = float(level.gp_@KEY@_bf[1]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_bf[2]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_bf[3]);
            gp_@KEY@_world();
        }
    }
    if (level.gp_@KEY@_scalm == 1 && level.gp_@KEY@_ip_doors.size > int("0") && level.gp_@KEY@_sskip != "")
    {
        if (int("@ARENA@") != int("0"))
        {
            level.gp_@KEY@_sdoor = "skipped on Survival";
            gp_@KEY@_log("selftest_door", "door/pad test skipped on Survival (" + level.gp_@KEY@_sskip + ")");
        }
        else
        {
            level.gp_@KEY@_sdoor = "skipped";
            gp_@KEY@_log("selftest_door", "door test skipped (" + level.gp_@KEY@_sskip + ")");
        }
        setdvar(@"geo_@KEY@_st", "selftest: door test skipped (" + level.gp_@KEY@_sskip + ")");
    }
    else if (level.gp_@KEY@_scalm == 1 && level.gp_@KEY@_ip_doors.size > int("0"))
    {
        if (level.gp_@KEY@_scount == int("0"))
        {
            // the slab's room: stand in its middle, so it is the nearest room and streams in first
            if (level.gp_@KEY@_bf.size > 5 && int(level.gp_@KEY@_bf[5]) >= int("0"))
            {
                level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[int(level.gp_@KEY@_bf[5])], "|");
                level.gp_@KEY@_dx = float(level.gp_@KEY@_rf[1]);
                level.gp_@KEY@_dy = float(level.gp_@KEY@_rf[2]);
                level.gp_@KEY@_dz = float(level.gp_@KEY@_rf[3]);
                gp_@KEY@_world();
            }
            level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_w);
            if (isdefined(level.gp_@KEY@_snp))
            {
                level.gp_@KEY@_sh setorigin(level.gp_@KEY@_snp + (float("0"), float("0"), float("8")));
            }
            else
            {
                level.gp_@KEY@_sh setorigin(level.gp_@KEY@_w + (float("0"), float("0"), float("8")));
            }
        }
        // force-load the slab's room (the loader evicts any other room for it) and log every second why it waits
        if (level.gp_@KEY@_bf.size > 5)
        {
            level.gp_@KEY@_force = int(level.gp_@KEY@_bf[5]);
        }
        for (level.gp_@KEY@_swt = int("0"); level.gp_@KEY@_swt < 40 && level.gp_@KEY@_scount == int("0"); level.gp_@KEY@_swt++)
        {
            wait 1;
            gp_@KEY@_st_count();
            if (level.gp_@KEY@_force >= int("0"))
            {
                level.gp_@KEY@_sfr = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_force], "|");
                setdvar(@"geo_@KEY@_st", "selftest: door wait " + level.gp_@KEY@_swt + " s: room " + level.gp_@KEY@_sfr[int("0")] + " state " + level.gp_@KEY@_spawned[level.gp_@KEY@_force] + ", needs " + level.gp_@KEY@_sfr[5] + ", map entities " + getentarray().size + ", live tiles " + level.gp_@KEY@_live + ", slab tiles " + level.gp_@KEY@_scount);
                nengine_store_set("geo_port_dbg", "@KEY@.selftest_doorwait_" + level.gp_@KEY@_swt, getdvar(@"geo_@KEY@_st", ""));
            }
        }
        level.gp_@KEY@_force = int("-1");
        level.gp_@KEY@_sbefore = level.gp_@KEY@_scount;
        level.gp_@KEY@_bp = level.gp_@KEY@_sh;
        level.gp_@KEY@_spts = level.gp_@KEY@_sh namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
        if (!isdefined(level.gp_@KEY@_spts))
        {
            level.gp_@KEY@_spts = int("0");
        }
        level.gp_@KEY@_sh namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.gp_@KEY@_spts + int(level.gp_@KEY@_bf[4]));
        gp_@KEY@_ip_buy();
        wait 3;
        gp_@KEY@_st_count();
        if (level.gp_@KEY@_bok == 1 && level.gp_@KEY@_sbefore > int("0") && level.gp_@KEY@_scount == int("0"))
        {
            level.gp_@KEY@_sdoor = "OK";
        }
        else
        {
            level.gp_@KEY@_sdoor = "FAIL";
        }
        gp_@KEY@_log("selftest_door", level.gp_@KEY@_bf[int("0")] + " (" + int(level.gp_@KEY@_sbdd) + " from the start, streamed after " + level.gp_@KEY@_swt + " s): bought " + level.gp_@KEY@_bok + ", slab tiles before " + level.gp_@KEY@_sbefore + " after " + level.gp_@KEY@_scount);
        // 12-01 DOORWAY PASS: the bought door's opening must let the player through (our walls next to it must not
        // close it)
        if (level.gp_@KEY@_sdoor == "OK")
        {
            gp_@KEY@_st_doorpass();
            gp_@KEY@_log("selftest_doorway", level.gp_@KEY@_bf[int("0")] + ": " + level.gp_@KEY@_sdp);
        }
        else
        {
            level.gp_@KEY@_sdp = "n/a (door test " + level.gp_@KEY@_sdoor + ")";
        }
    }
    // (c) pad: the first pad whose A end is 120+ from every other pad end; host on its A end; the pad thread (4 checks
    // a second) must move him to ITS B end
    level.gp_@KEY@_spad = "none";
    level.gp_@KEY@_spk = int("-1");
    level.gp_@KEY@_sskip = "";
    setdvar(@"geo_@KEY@_st", "selftest: running (pad)");
    level.gp_@KEY@_scalm = int("0");
    for (level.gp_@KEY@_spt = int("0"); level.gp_@KEY@_spt < 3 && level.gp_@KEY@_scalm != 1; level.gp_@KEY@_spt++)
    {
        gp_@KEY@_st_calm();
        if (level.gp_@KEY@_scalm != 1)
        {
            setdvar(@"geo_@KEY@_st", "selftest: pad waits for calm rooms, try " + (level.gp_@KEY@_spt + 1) + " of 3");
            wait 2;
        }
    }
    if (level.gp_@KEY@_scalm != 1)
    {
        level.gp_@KEY@_spad = "skipped (rooms busy)";
    }
    else if (level.gp_@KEY@_ip_pads.size > int("0"))
    {
        level.gp_@KEY@_spk = int("-1");
        for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_ip_pads.size && level.gp_@KEY@_spk < int("0"); level.gp_@KEY@_sq++)
        {
            level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_pads[level.gp_@KEY@_sq], ",");
            level.gp_@KEY@_sok = int("1");
            for (level.gp_@KEY@_sqj = int("0"); level.gp_@KEY@_sqj < level.gp_@KEY@_ip_pads.size; level.gp_@KEY@_sqj++)
            {
                if (level.gp_@KEY@_sqj == level.gp_@KEY@_sq)
                {
                    continue;
                }
                level.gp_@KEY@_sof = strtok(level.gp_@KEY@_ip_pads[level.gp_@KEY@_sqj], ",");
                for (level.gp_@KEY@_ss2 = int("0"); level.gp_@KEY@_ss2 < 2; level.gp_@KEY@_ss2++)
                {
                    level.gp_@KEY@_sddx = float(level.gp_@KEY@_sof[level.gp_@KEY@_ss2 * 3]) - float(level.gp_@KEY@_uf[int("0")]);
                    level.gp_@KEY@_sddy = float(level.gp_@KEY@_sof[level.gp_@KEY@_ss2 * 3 + 1]) - float(level.gp_@KEY@_uf[1]);
                    if (level.gp_@KEY@_sddx * level.gp_@KEY@_sddx + level.gp_@KEY@_sddy * level.gp_@KEY@_sddy < 14400)
                    {
                        level.gp_@KEY@_sok = int("0");
                    }
                }
            }
            // 12-01 SURVIVAL-SAFE: arena builds only test a pad whose A AND B ends are inside the arena radius (the pad
            // thread moves the host to B; Giant Farm's B ends are 18,000+ away and the Survival match ended after it)
            if (level.gp_@KEY@_sok == 1 && int("@ARENA@") != int("0"))
            {
                for (level.gp_@KEY@_ss2 = int("0"); level.gp_@KEY@_ss2 < 2; level.gp_@KEY@_ss2++)
                {
                    level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[level.gp_@KEY@_ss2 * 3]);
                    level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[level.gp_@KEY@_ss2 * 3 + 1]);
                    level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[level.gp_@KEY@_ss2 * 3 + 2]);
                    gp_@KEY@_world();
                    gp_@KEY@_st_arena();
                    if (level.gp_@KEY@_sout == 1)
                    {
                        level.gp_@KEY@_sok = int("0");
                        level.gp_@KEY@_sskip = "pad " + (level.gp_@KEY@_sq + 1) + " end is " + level.gp_@KEY@_sard + " from the arena centre, radius @ARR@";
                    }
                }
            }
            if (level.gp_@KEY@_sok == 1)
            {
                level.gp_@KEY@_spk = level.gp_@KEY@_sq;
            }
        }
        if (level.gp_@KEY@_spk < int("0") && int("@ARENA@") == int("0"))
        {
            level.gp_@KEY@_spk = int("0");
        }
    }
    if (level.gp_@KEY@_scalm == 1 && level.gp_@KEY@_ip_pads.size > int("0") && level.gp_@KEY@_spk < int("0"))
    {
        level.gp_@KEY@_spad = "skipped on Survival";
        gp_@KEY@_log("selftest_pad", "door/pad test skipped on Survival (no pad with both ends inside the arena; last: " + level.gp_@KEY@_sskip + ")");
        setdvar(@"geo_@KEY@_st", "selftest: pad test skipped on Survival (" + level.gp_@KEY@_sskip + ")");
    }
    else if (level.gp_@KEY@_scalm == 1 && level.gp_@KEY@_ip_pads.size > int("0"))
    {
        level.gp_@KEY@_uf = strtok(level.gp_@KEY@_ip_pads[level.gp_@KEY@_spk], ",");
        level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[3]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[4]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[5]);
        gp_@KEY@_world();
        level.gp_@KEY@_spb = level.gp_@KEY@_w;
        level.gp_@KEY@_dx = float(level.gp_@KEY@_uf[int("0")]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_uf[1]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_uf[2]);
        gp_@KEY@_world();
        level.gp_@KEY@_ip_onpad[int("0")] = int("-1");
        level.gp_@KEY@_sh setorigin(level.gp_@KEY@_w + (float("0"), float("0"), float("8")));
        wait 1.5;
        level.gp_@KEY@_spd = distance2d(level.gp_@KEY@_sh.origin, level.gp_@KEY@_spb);
        if (level.gp_@KEY@_spd < 80)
        {
            level.gp_@KEY@_spad = "OK";
        }
        else
        {
            level.gp_@KEY@_spad = "FAIL";
        }
        gp_@KEY@_log("selftest_pad", "pad " + (level.gp_@KEY@_spk + 1) + ": host ended " + int(level.gp_@KEY@_spd) + " from its B end (" + int(distance2d(level.gp_@KEY@_sh.origin, level.gp_@KEY@_w)) + " from A)");
    }
    // (d) navmesh: 5 floor points per room (centre + 4 half-way to the corners) -> getclosestpointonnavmesh within
    // 64 sideways and 300 up / down (tiles follow the host ground); a room counts when one point is on the host navmesh
    level.gp_@KEY@_snr = int("0");
    for (level.gp_@KEY@_sri = int("0"); level.gp_@KEY@_sri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_sri++)
    {
        level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_sri], "|");
        level.gp_@KEY@_son = int("0");
        for (level.gp_@KEY@_sk = int("0"); level.gp_@KEY@_sk < 5 && level.gp_@KEY@_son == int("0"); level.gp_@KEY@_sk++)
        {
            level.gp_@KEY@_sfx = float("0");
            level.gp_@KEY@_sfy = float("0");
            if (level.gp_@KEY@_sk == 1 || level.gp_@KEY@_sk == 2)
            {
                level.gp_@KEY@_sfx = float("0.5");
            }
            if (level.gp_@KEY@_sk == 3 || level.gp_@KEY@_sk == 4)
            {
                level.gp_@KEY@_sfx = float("-0.5");
            }
            if (level.gp_@KEY@_sk == 1 || level.gp_@KEY@_sk == 3)
            {
                level.gp_@KEY@_sfy = float("0.5");
            }
            if (level.gp_@KEY@_sk == 2 || level.gp_@KEY@_sk == 4)
            {
                level.gp_@KEY@_sfy = float("-0.5");
            }
            level.gp_@KEY@_dx = float(level.gp_@KEY@_rf[1]) + level.gp_@KEY@_sfx * float(level.gp_@KEY@_rf[6]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_rf[2]) + level.gp_@KEY@_sfy * float(level.gp_@KEY@_rf[7]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_rf[3]);
            gp_@KEY@_world();
            level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_w);
            if (isdefined(level.gp_@KEY@_snp) && distance2d(level.gp_@KEY@_snp, level.gp_@KEY@_w) < 64 && (level.gp_@KEY@_snp[2] - level.gp_@KEY@_w[2]) * (level.gp_@KEY@_snp[2] - level.gp_@KEY@_w[2]) < 90000)
            {
                level.gp_@KEY@_son = int("1");
            }
        }
        level.gp_@KEY@_snr = level.gp_@KEY@_snr + level.gp_@KEY@_son;
    }
    level.gp_@KEY@_sh setorigin(level.gp_@KEY@_shome);
    level.gp_@KEY@_ssum = "walls " + level.gp_@KEY@_sb + "/" + level.gp_@KEY@_sn + " blocked";
    if (level.gp_@KEY@_sfixed != "")
    {
        level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + " (source brush switched: rerun the self-test)";
    }
    level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + ", door " + level.gp_@KEY@_sdoor + ", pad " + level.gp_@KEY@_spad + ", nav rooms " + level.gp_@KEY@_snr + "/" + level.gp_@KEY@_rooms.size;
    // 12-01 named walls + the optional checks go AFTER the fixed part (tour_report.py / bo7_test_runner.py parse
    // "walls B/N blocked, door .., pad .., nav rooms R/T" as one run): "; walls (fail: e0_b37 x3, iw12 x1); jump 2/3
    // held (over: e0_b4); doorway Pass"
    if (level.gp_@KEY@_sfbk.size > int("0"))
    {
        level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + "; walls " + level.gp_@KEY@_sb + "/" + level.gp_@KEY@_sn + " blocked (fail:";
        for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_sfbk.size && level.gp_@KEY@_sq < 8; level.gp_@KEY@_sq++)
        {
            if (level.gp_@KEY@_sq > int("0"))
            {
                level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + ",";
            }
            level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + " " + level.gp_@KEY@_sfbk[level.gp_@KEY@_sq] + " x" + level.gp_@KEY@_sfb[level.gp_@KEY@_sfbk[level.gp_@KEY@_sq]];
        }
        if (level.gp_@KEY@_sfbk.size > 8)
        {
            level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + ", +" + (level.gp_@KEY@_sfbk.size - 8) + " more";
        }
        level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + ")";
    }
    if (level.gp_@KEY@_sjn > int("0"))
    {
        level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + "; jump " + level.gp_@KEY@_sjp + "/" + level.gp_@KEY@_sjn + " held" + level.gp_@KEY@_sjf;
    }
    level.gp_@KEY@_ssum = level.gp_@KEY@_ssum + "; doorway " + level.gp_@KEY@_sdp;
    gp_@KEY@_log("selftest", level.gp_@KEY@_ssum);
    setdvar(@"geo_@KEY@_st", "selftest: " + level.gp_@KEY@_ssum);
    iprintlnbold("IMPORT SELFTEST: " + level.gp_@KEY@_ssum);
    // room TOUR (store key <key>_tour 1 or dvar geo_<key>_tour 1): every room in turn, through the normal streaming
    nengine_store_load("geo_imp_cfg", "settings");
    level.gp_@KEY@_stv = nengine_store_get("geo_imp_cfg", "@KEY@_tour");
    if (getdvar("geo_@KEY@_tour") == "1" || (isdefined(level.gp_@KEY@_stv) && ("" + level.gp_@KEY@_stv) == "1"))
    {
        gp_@KEY@_st_tour();
    }
}

gp_@KEY@_st_watchdog()
{
    level.gp_@KEY@_wdt = int("0");
    while (level.gp_@KEY@_wdt < 360 && !isdefined(level.gp_@KEY@_tour_started))
    {
        wait 1;
        level.gp_@KEY@_wdt++;
    }
    if (isdefined(level.gp_@KEY@_tour_started))
    {
        return;
    }
    gp_@KEY@_log("selftest_watchdog", "self-test did not reach the tour in 6 minutes (last status: " + getdvar(@"geo_@KEY@_st", "") + "): tour starts now");
    level.gp_@KEY@_streserve = undefined;
    nengine_store_load("geo_imp_cfg", "settings");
    level.gp_@KEY@_stv = nengine_store_get("geo_imp_cfg", "@KEY@_tour");
    if (getdvar("geo_@KEY@_tour") == "1" || (isdefined(level.gp_@KEY@_stv) && ("" + level.gp_@KEY@_stv) == "1"))
    {
        if (!isdefined(level.gp_@KEY@_shome) && isdefined(level.players) && level.players.size > int("0"))
        {
            level.gp_@KEY@_shome = level.players[int("0")].origin;
        }
        gp_@KEY@_st_tour();
    }
}

// TOUR: the host is taken to every room (nearest unvisited next) and waits there up to 20 s until the streamer has
// built it (the player stands IN it, so far rooms give way: the evict path). One line per room (tour_<room>): loaded
// after N s, tiles, map entities, navmesh at the room middle. Stops after 8 minutes or above 760 map entities.
gp_@KEY@_st_tour()
{
    if (isdefined(level.gp_@KEY@_tour_started))
    {
        return;
    }
    level.gp_@KEY@_tour_started = int("1");
    level.gp_@KEY@_streserve = undefined;
    level.gp_@KEY@_th = level.players[int("0")];
    if (!isdefined(level.gp_@KEY@_th) || !isalive(level.gp_@KEY@_th))
    {
        gp_@KEY@_log("tour", "FAIL: no live host");
        return;
    }
    level.gp_@KEY@_th.ignoreme = 1;
    level.gp_@KEY@_tt0 = gettime();
    level.gp_@KEY@_tvis = [];
    level.gp_@KEY@_tok = int("0");
    level.gp_@KEY@_tn = int("0");
    level.gp_@KEY@_tnav = int("0");
    level.gp_@KEY@_tstop = "";
    level.gp_@KEY@_tpos = level.gp_@KEY@_th.origin;
    for (;;)
    {
        if (gettime() - level.gp_@KEY@_tt0 > 480000)
        {
            level.gp_@KEY@_tstop = " (8-minute cap)";
            break;
        }
        if (getentarray().size > 760)
        {
            level.gp_@KEY@_tstop = " (stopped: " + getentarray().size + " map entities)";
            break;
        }
        // nearest unvisited room with tiles
        level.gp_@KEY@_tnext = int("-1");
        level.gp_@KEY@_tbd = 999999999;
        for (level.gp_@KEY@_tri = int("0"); level.gp_@KEY@_tri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_tri++)
        {
            if (isdefined(level.gp_@KEY@_tvis[level.gp_@KEY@_tri]))
            {
                continue;
            }
            level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_tri], "|");
            if (int(level.gp_@KEY@_rf[5]) < 1)
            {
                level.gp_@KEY@_tvis[level.gp_@KEY@_tri] = int("1");
                continue;
            }
            level.gp_@KEY@_dx = float(level.gp_@KEY@_rf[1]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_rf[2]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_rf[3]);
            gp_@KEY@_world();
            level.gp_@KEY@_td = distance2d(level.gp_@KEY@_w, level.gp_@KEY@_tpos);
            if (level.gp_@KEY@_td < level.gp_@KEY@_tbd)
            {
                level.gp_@KEY@_tbd = level.gp_@KEY@_td;
                level.gp_@KEY@_tnext = level.gp_@KEY@_tri;
            }
        }
        if (level.gp_@KEY@_tnext < int("0"))
        {
            break;
        }
        level.gp_@KEY@_tvis[level.gp_@KEY@_tnext] = int("1");
        level.gp_@KEY@_tn++;
        level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_tnext], "|");
        level.gp_@KEY@_tid = level.gp_@KEY@_rf[int("0")];
        level.gp_@KEY@_dx = float(level.gp_@KEY@_rf[1]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_rf[2]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_rf[3]);
        gp_@KEY@_world();
        level.gp_@KEY@_tpos = level.gp_@KEY@_w;
        // SAFE LANDING (11-30 J9: Giant Farm Survival dropped to the front end at tour room r28): land only on host
        // navmesh within 256 XY AND 96 Z of the room middle. Otherwise: arena (Survival) builds SKIP the room (never
        // the raw middle); Standard hosts keep the old raw middle +16 Z. The landing is logged BEFORE setorigin
        // (store key tour_land_<room> in geo_port_dbg, saved at once) so a crash still shows where the host went.
        level.gp_@KEY@_tnp = getclosestpointonnavmesh(level.gp_@KEY@_w);
        level.gp_@KEY@_tnv = "no";
        level.gp_@KEY@_txy = int("-1");
        level.gp_@KEY@_tdz = int("-1");
        level.gp_@KEY@_tgo = "skip";
        level.gp_@KEY@_twhy = "no host navmesh";
        if (isdefined(level.gp_@KEY@_tnp))
        {
            level.gp_@KEY@_txy = int(distance2d(level.gp_@KEY@_tnp, level.gp_@KEY@_w));
            level.gp_@KEY@_tdz = int(level.gp_@KEY@_tnp[2] - level.gp_@KEY@_w[2]);
            if (level.gp_@KEY@_txy >= 256)
            {
                level.gp_@KEY@_twhy = "navmesh " + level.gp_@KEY@_txy + " XY away (max 255)";
            }
            else if (level.gp_@KEY@_tdz > 96 || level.gp_@KEY@_tdz < int("-96"))
            {
                level.gp_@KEY@_twhy = "navmesh Z delta " + level.gp_@KEY@_tdz + " (max 96)";
            }
            else
            {
                level.gp_@KEY@_tnv = "yes";
                level.gp_@KEY@_tgo = "nav";
                level.gp_@KEY@_twhy = "";
            }
        }
        // 12-01 SURVIVAL-SAFE: arena builds never move the host outside the arena radius (the self-test's pad move
        // 18,000+ away ended the Survival match ~20 s later)
        gp_@KEY@_st_arena();
        if (level.gp_@KEY@_sout == 1)
        {
            level.gp_@KEY@_tgo = "skip";
            level.gp_@KEY@_twhy = "outside the Survival arena (" + level.gp_@KEY@_sard + " from the centre, radius @ARR@)";
        }
        if (level.gp_@KEY@_tgo == "nav")
        {
            level.gp_@KEY@_tland = level.gp_@KEY@_tnp + (float("0"), float("0"), float("8"));
        }
        else if (int("@ARENA@") != int("0"))
        {
            level.gp_@KEY@_tland = undefined;
        }
        else
        {
            level.gp_@KEY@_tgo = "raw";
            level.gp_@KEY@_tland = level.gp_@KEY@_w + (float("0"), float("0"), float("16"));
        }
        level.gp_@KEY@_tlm = "room " + level.gp_@KEY@_tn + " raw " + int(level.gp_@KEY@_w[int("0")]) + " " + int(level.gp_@KEY@_w[1]) + " " + int(level.gp_@KEY@_w[2]) + ", navmesh " + level.gp_@KEY@_tnv + ", XY delta " + level.gp_@KEY@_txy + ", Z delta " + level.gp_@KEY@_tdz;
        if (int("@ARENA@") != int("0"))
        {
            level.gp_@KEY@_tlm = level.gp_@KEY@_tlm + ", arena centre " + int(distance2d(level.gp_@KEY@_w, (float("@ARX@"), float("@ARY@"), level.gp_@KEY@_w[2]))) + " away (radius @ARR@)";
        }
        if (isdefined(level.gp_@KEY@_tland))
        {
            level.gp_@KEY@_tlm = level.gp_@KEY@_tlm + ", chosen " + int(level.gp_@KEY@_tland[int("0")]) + " " + int(level.gp_@KEY@_tland[1]) + " " + int(level.gp_@KEY@_tland[2]) + " (" + level.gp_@KEY@_tgo + ")";
            if (level.gp_@KEY@_twhy != "")
            {
                level.gp_@KEY@_tlm = level.gp_@KEY@_tlm + " [raw middle fallback: " + level.gp_@KEY@_twhy + "]";
            }
        }
        else
        {
            level.gp_@KEY@_tlm = level.gp_@KEY@_tlm + ", chosen none";
        }
        setdvar(@"geo_@KEY@_st", "selftest: tour landing " + level.gp_@KEY@_tid + ": " + level.gp_@KEY@_tlm);
        gp_@KEY@_log("tour_land_" + level.gp_@KEY@_tid, level.gp_@KEY@_tlm);
        if (!isdefined(level.gp_@KEY@_tland))
        {
            gp_@KEY@_log("tour_" + level.gp_@KEY@_tid, "skipped: no safe landing (" + level.gp_@KEY@_twhy + ")");
            wait 0.05;
            continue;
        }
        if (level.gp_@KEY@_tgo == "nav")
        {
            level.gp_@KEY@_tnav++;
        }
        level.gp_@KEY@_th setorigin(level.gp_@KEY@_tland);
        setdvar(@"geo_@KEY@_st", "selftest: tour room " + level.gp_@KEY@_tn + " (" + level.gp_@KEY@_tid + ")");
        // the first second after landing: host dead / gone or fell more than 256 -> log it and stop the tour
        level.gp_@KEY@_tz0 = level.gp_@KEY@_tland[2];
        level.gp_@KEY@_tchk = int("0");
        level.gp_@KEY@_tbad = "";
        while (level.gp_@KEY@_tchk < 4 && level.gp_@KEY@_tbad == "")
        {
            wait 0.25;
            level.gp_@KEY@_tchk++;
            if (!isdefined(level.gp_@KEY@_th) || !isalive(level.gp_@KEY@_th))
            {
                level.gp_@KEY@_tbad = "host not alive";
            }
            else if (level.gp_@KEY@_tz0 - level.gp_@KEY@_th.origin[2] > 256)
            {
                level.gp_@KEY@_tbad = "host fell " + int(level.gp_@KEY@_tz0 - level.gp_@KEY@_th.origin[2]);
            }
        }
        if (level.gp_@KEY@_tbad != "")
        {
            gp_@KEY@_log("tour_" + level.gp_@KEY@_tid, "BAD LANDING: " + level.gp_@KEY@_tbad + " within 1 s (" + level.gp_@KEY@_tlm + "): tour stopped");
            level.gp_@KEY@_tstop = " (stopped: bad landing in " + level.gp_@KEY@_tid + ", " + level.gp_@KEY@_tbad + ")";
            break;
        }
        level.gp_@KEY@_twt = int("0");
        while (level.gp_@KEY@_twt < 20 && level.gp_@KEY@_spawned[level.gp_@KEY@_tnext] == int("0"))
        {
            wait 1;
            level.gp_@KEY@_twt++;
        }
        if (level.gp_@KEY@_spawned[level.gp_@KEY@_tnext] != int("0"))
        {
            level.gp_@KEY@_tok++;
            gp_@KEY@_log("tour_" + level.gp_@KEY@_tid, "loaded after " + level.gp_@KEY@_twt + " s, " + level.gp_@KEY@_rf[5] + " tiles, map entities " + getentarray().size + ", live tiles " + level.gp_@KEY@_live + ", navmesh " + level.gp_@KEY@_tnv);
        }
        else
        {
            gp_@KEY@_log("tour_" + level.gp_@KEY@_tid, "NOT loaded in 20 s (needs " + level.gp_@KEY@_rf[5] + ", map entities " + getentarray().size + ", live tiles " + level.gp_@KEY@_live + "), navmesh " + level.gp_@KEY@_tnv);
        }
        wait 1;
    }
    // connections: every buyable door (trigger centre) and every open connection (touching rooms, middle of the
    // shared edge): is there host navmesh at the doorway (getclosestpointonnavmesh, < 256 like the room middles)?
    level.gp_@KEY@_crows = gp_@KEY@_ip_connrows();
    level.gp_@KEY@_cnav = int("0");
    for (level.gp_@KEY@_ci = int("0"); level.gp_@KEY@_ci < level.gp_@KEY@_crows.size; level.gp_@KEY@_ci++)
    {
        level.gp_@KEY@_cf = strtok(level.gp_@KEY@_crows[level.gp_@KEY@_ci], "|");
        level.gp_@KEY@_dx = float(level.gp_@KEY@_cf[4]);
        level.gp_@KEY@_dy = float(level.gp_@KEY@_cf[5]);
        level.gp_@KEY@_dz = float(level.gp_@KEY@_cf[6]);
        gp_@KEY@_world();
        level.gp_@KEY@_cnp = getclosestpointonnavmesh(level.gp_@KEY@_w);
        level.gp_@KEY@_cnv = "no";
        level.gp_@KEY@_cdd = int("-1");
        if (isdefined(level.gp_@KEY@_cnp))
        {
            level.gp_@KEY@_cdd = int(distance2d(level.gp_@KEY@_cnp, level.gp_@KEY@_w));
            if (level.gp_@KEY@_cdd < 256)
            {
                level.gp_@KEY@_cnv = "yes";
                level.gp_@KEY@_cnav++;
            }
        }
        gp_@KEY@_log("tour_" + level.gp_@KEY@_cf[int("0")] + "_" + level.gp_@KEY@_cf[1], level.gp_@KEY@_cf[2] + "-" + level.gp_@KEY@_cf[3] + " nav " + level.gp_@KEY@_cnv + " (navmesh " + level.gp_@KEY@_cdd + " from the doorway point " + int(level.gp_@KEY@_w[int("0")]) + " " + int(level.gp_@KEY@_w[1]) + " " + int(level.gp_@KEY@_w[2]) + ")");
        if (level.gp_@KEY@_ci % 20 == 19)
        {
            wait 0.05;
        }
    }
    gp_@KEY@_log("tour_connections", "" + level.gp_@KEY@_cnav + " of " + level.gp_@KEY@_crows.size + " doorways / open connections on host navmesh");
    if (isdefined(level.gp_@KEY@_th) && isalive(level.gp_@KEY@_th))
    {
        level.gp_@KEY@_th.ignoreme = int("0");
        level.gp_@KEY@_th setorigin(level.gp_@KEY@_shome);
    }
    gp_@KEY@_log("tour", "" + level.gp_@KEY@_tok + " of " + level.gp_@KEY@_tn + " rooms loaded when the host stood in them, navmesh at " + level.gp_@KEY@_tnav + ", " + int((gettime() - level.gp_@KEY@_tt0) / 1000) + " s" + level.gp_@KEY@_tstop);
    setdvar(@"geo_@KEY@_st", "selftest: tour " + level.gp_@KEY@_tok + "/" + level.gp_@KEY@_tn + " rooms loaded" + level.gp_@KEY@_tstop);
    iprintlnbold("IMPORT TOUR: " + level.gp_@KEY@_tok + "/" + level.gp_@KEY@_tn + " rooms loaded" + level.gp_@KEY@_tstop);
}

// one wall tile test (level.gp_@KEY@_te) -> level.gp_@KEY@_sres 1 when it was tested (blocked or not), 0 = no
// usable push spot / upper row / not a loader wall tile
gp_@KEY@_st_tile()
{
    level.gp_@KEY@_sres = int("0");
    if (!isdefined(level.gp_@KEY@_te) || !isdefined(level.gp_@KEY@_te.gp_flag) || level.gp_@KEY@_te.gp_flag != "w" || !isdefined(level.gp_@KEY@_te.gp_cls) || level.gp_@KEY@_sfixed != "")
    {
        return;
    }
    // 12-01: the tile's source wall box (plan box id, row field 9); "?" for packs built before box ids
    level.gp_@KEY@_sbid = "?";
    if (isdefined(level.gp_@KEY@_te.gp_box))
    {
        level.gp_@KEY@_sbid = level.gp_@KEY@_te.gp_box;
    }
    gp_@KEY@_st_centre();
    // 12 spots: 4 sides x 100 / 160 / 220 out; a spot needs the host navmesh within 32 and a free control push
    // (tile notsolid, 150+); at most 3 pushes per tile
    level.gp_@KEY@_sok = int("0");
    level.gp_@KEY@_spu = int("0");
    for (level.gp_@KEY@_sax = int("0"); level.gp_@KEY@_sax < 12 && level.gp_@KEY@_sok == int("0") && level.gp_@KEY@_spu < 3 && level.gp_@KEY@_sabort != 1; level.gp_@KEY@_sax++)
    {
        // 11-30: the tile can stream out during a push (rooms evicted at the entity cap): never touch a removed tile
        if (!isdefined(level.gp_@KEY@_te))
        {
            break;
        }
        level.gp_@KEY@_sdir = level.gp_@KEY@_sax % 4;
        if (level.gp_@KEY@_sdir == int("0"))
        {
            level.gp_@KEY@_sd = (float("1"), float("0"), float("0"));
        }
        else if (level.gp_@KEY@_sdir == 1)
        {
            level.gp_@KEY@_sd = (float("-1"), float("0"), float("0"));
        }
        else if (level.gp_@KEY@_sdir == 2)
        {
            level.gp_@KEY@_sd = (float("0"), float("1"), float("0"));
        }
        else
        {
            level.gp_@KEY@_sd = (float("0"), float("-1"), float("0"));
        }
        level.gp_@KEY@_sdist = 100 + 60 * int(level.gp_@KEY@_sax / 4);
        level.gp_@KEY@_ss = level.gp_@KEY@_tc + level.gp_@KEY@_sd * level.gp_@KEY@_sdist;
        level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_ss);
        if (!isdefined(level.gp_@KEY@_snp) || distance2d(level.gp_@KEY@_snp, level.gp_@KEY@_ss) >= 32)
        {
            continue;
        }
        level.gp_@KEY@_sg = level.gp_@KEY@_snp + (float("0"), float("0"), float("8"));
        // aim from the spot actually found at the tile's middle (the navmesh spot may sit up to 32 to the side)
        level.gp_@KEY@_sfw = level.gp_@KEY@_sd * -1;
        level.gp_@KEY@_sdd = distance2d(level.gp_@KEY@_sg, level.gp_@KEY@_tc);
        if (level.gp_@KEY@_sdd > 1)
        {
            level.gp_@KEY@_sfw = ((level.gp_@KEY@_tc[int("0")] - level.gp_@KEY@_sg[int("0")]) / level.gp_@KEY@_sdd, (level.gp_@KEY@_tc[1] - level.gp_@KEY@_sg[1]) / level.gp_@KEY@_sdd, float("0"));
            level.gp_@KEY@_sdist = level.gp_@KEY@_sdd;
        }
        level.gp_@KEY@_ssz = strtok(level.gp_@KEY@_te.gp_cls, "x");
        if (level.gp_@KEY@_ssz.size >= 3 && level.gp_@KEY@_tc[2] - float(level.gp_@KEY@_ssz[2]) / 2 > level.gp_@KEY@_sg[2] - 8 + 16)
        {
            // an upper-row tile (a ground-row tile stands under it): not a wall test
            level.gp_@KEY@_supper++;
            break;
        }
        level.gp_@KEY@_spu++;
        gp_@KEY@_st_push();
        level.gp_@KEY@_sm1 = level.gp_@KEY@_spm;
        level.gp_@KEY@_sa0 = level.gp_@KEY@_sp0;
        level.gp_@KEY@_sa1 = level.gp_@KEY@_sp1;
        if (!isdefined(level.gp_@KEY@_te))
        {
            break;
        }
        level.gp_@KEY@_te notsolid();
        wait 0.1;
        gp_@KEY@_st_push();
        level.gp_@KEY@_sm2 = level.gp_@KEY@_spm;
        if (!isdefined(level.gp_@KEY@_te))
        {
            break;
        }
        level.gp_@KEY@_te solid();
        // the CONTROL push (tile off) must travel well past the tile (150+ beyond its middle), else something
        // else is in the way and this spot says nothing (11-30 Paradox: 'unblocked' tiles at ~200/200)
        if (level.gp_@KEY@_sm2 >= level.gp_@KEY@_sdist + 150)
        {
            level.gp_@KEY@_sok = int("1");
        }
    }
    if (level.gp_@KEY@_sok != 1)
    {
        level.gp_@KEY@_ssk++;
        return;
    }
    level.gp_@KEY@_sn++;
    level.gp_@KEY@_sres = int("1");
    level.gp_@KEY@_stx = level.gp_@KEY@_stx + " [" + level.gp_@KEY@_sbid + " " + level.gp_@KEY@_te.gp_cls + " yaw " + int(level.gp_@KEY@_te.angles[1]) + " mid-ground " + int(level.gp_@KEY@_tc[2] - level.gp_@KEY@_sg[2]) + " push " + int(level.gp_@KEY@_sm1) + "/" + int(level.gp_@KEY@_sm2) + "]";
    level.gp_@KEY@_sbx = level.gp_@KEY@_sa1[int("0")] - level.gp_@KEY@_sa0[int("0")];
    level.gp_@KEY@_sby = level.gp_@KEY@_sa1[1] - level.gp_@KEY@_sa0[1];
    level.gp_@KEY@_sl2 = level.gp_@KEY@_sbx * level.gp_@KEY@_sbx + level.gp_@KEY@_sby * level.gp_@KEY@_sby;
    level.gp_@KEY@_stt = float("0");
    if (level.gp_@KEY@_sl2 > 1)
    {
        level.gp_@KEY@_stt = ((level.gp_@KEY@_tc[int("0")] - level.gp_@KEY@_sa0[int("0")]) * level.gp_@KEY@_sbx + (level.gp_@KEY@_tc[1] - level.gp_@KEY@_sa0[1]) * level.gp_@KEY@_sby) / level.gp_@KEY@_sl2;
    }
    if (level.gp_@KEY@_stt < float("0"))
    {
        level.gp_@KEY@_stt = float("0");
    }
    if (level.gp_@KEY@_stt > 1)
    {
        level.gp_@KEY@_stt = float("1");
    }
    level.gp_@KEY@_scl = distance2d(level.gp_@KEY@_tc, (level.gp_@KEY@_sa0[int("0")] + level.gp_@KEY@_stt * level.gp_@KEY@_sbx, level.gp_@KEY@_sa0[1] + level.gp_@KEY@_stt * level.gp_@KEY@_sby, level.gp_@KEY@_tc[2]));
    if (isdefined(level.gp_@KEY@_te.gp_ents))
    {
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "<built at " + level.gp_@KEY@_te.gp_ents + " map entities>";
    }
    level.gp_@KEY@_stx = level.gp_@KEY@_stx + "<start off " + int(distance2d(level.gp_@KEY@_sa0, level.gp_@KEY@_sg)) + ", path passes " + int(level.gp_@KEY@_scl) + " from the tile middle, tile at " + int(level.gp_@KEY@_tc[int("0")]) + " " + int(level.gp_@KEY@_tc[1]) + " " + int(level.gp_@KEY@_tc[2]) + ", feet z " + int(level.gp_@KEY@_sa0[2]) + ">";
    if (isdefined(level.gp_@KEY@_te.gp_src) && isdefined(level.gp_@KEY@_te.gp_src.origin))
    {
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "{src " + int(level.gp_@KEY@_te.gp_src.origin[int("0")]) + " " + int(level.gp_@KEY@_te.gp_src.origin[1]);
        if (isdefined(level.gp_@KEY@_te.gp_sidx))
        {
            level.gp_@KEY@_stx = level.gp_@KEY@_stx + " clone #" + level.gp_@KEY@_te.gp_sidx + ", " + level.gp_@KEY@_te.gp_slive + " live then, " + level.gp_@KEY@_slive[level.gp_@KEY@_te.gp_skey] + " live now";
        }
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "}";
    }
    // a miss = the path passed outside the tile: half its widest side + the player radius (16); 56x67 -> 49
    level.gp_@KEY@_smiss = float("45");
    level.gp_@KEY@_sgz = strtok("" + level.gp_@KEY@_te.gp_cls, "x");
    if (level.gp_@KEY@_sgz.size >= 2 && getsubstr("" + level.gp_@KEY@_te.gp_cls, int("0"), 2) != "m:")
    {
        level.gp_@KEY@_smiss = float(level.gp_@KEY@_sgz[int("0")]) / 2 + 16;
        if (float(level.gp_@KEY@_sgz[1]) / 2 + 16 > level.gp_@KEY@_smiss)
        {
            level.gp_@KEY@_smiss = float(level.gp_@KEY@_sgz[1]) / 2 + 16;
        }
    }
    if (level.gp_@KEY@_scl > level.gp_@KEY@_smiss)
    {
        // the push did not cross the tile (it started off its planned spot): not a result
        level.gp_@KEY@_sn = level.gp_@KEY@_sn - 1;
        level.gp_@KEY@_sres = int("0");
        level.gp_@KEY@_ssk++;
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "=MISS";
        return;
    }
    // blocked: the solid push stopped 40+ short of the open one, or went under 0.4 of it
    if (level.gp_@KEY@_sm1 + 40 < level.gp_@KEY@_sm2 || level.gp_@KEY@_sm1 < level.gp_@KEY@_sm2 * 0.4)
    {
        level.gp_@KEY@_sb++;
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "=BLOCKS";
        // 12-01 JUMP CHECK (at most 6 per self-test, blocked tiles only)
        if (level.gp_@KEY@_sjn < 6 && getdvar(@"geo_@KEY@_jumpchk", "1") != "0")
        {
            gp_@KEY@_st_jump();
        }
    }
    else
    {
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "=FAILS";
        // the store heat map keeps plain "x y;" (map_maker_core / level fit parse it); the log names the box
        level.gp_@KEY@_sbad = level.gp_@KEY@_sbad + " " + int(level.gp_@KEY@_tc[int("0")]) + " " + int(level.gp_@KEY@_tc[1]) + ";";
        level.gp_@KEY@_sbadx = level.gp_@KEY@_sbadx + " " + level.gp_@KEY@_sbid + " @ " + int(level.gp_@KEY@_tc[int("0")]) + " " + int(level.gp_@KEY@_tc[1]) + ";";
        if (!isdefined(level.gp_@KEY@_sfb[level.gp_@KEY@_sbid]))
        {
            level.gp_@KEY@_sfb[level.gp_@KEY@_sbid] = int("0");
            level.gp_@KEY@_sfbk[level.gp_@KEY@_sfbk.size] = level.gp_@KEY@_sbid;
        }
        level.gp_@KEY@_sfb[level.gp_@KEY@_sbid] = level.gp_@KEY@_sfb[level.gp_@KEY@_sbid] + 1;
        if (level.gp_@KEY@_sbadn < 3)
        {
            level.gp_@KEY@_sbadp[level.gp_@KEY@_sbadn] = level.gp_@KEY@_tc;
            level.gp_@KEY@_sbadn++;
        }
        // 12-01: the alternate-source search runs by DEFAULT in the self-test (it used to need geo_<key>_rr 0, and rr
        // is 1 on every import pack, so it never ran). Opt out: dvar geo_<key>_altsrc 0. Never in normal play: only
        // the self-test calls this.
        if (getdvar(@"geo_@KEY@_altsrc", "1") == "0")
        {
            return;
        }
        if (!isdefined(level.gp_@KEY@_te))
        {
            return;
        }
        level.gp_@KEY@_te solid();
        wait 0.1;
        gp_@KEY@_st_push();
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "(solid() again: " + int(level.gp_@KEY@_spm) + ")";
        if (level.gp_@KEY@_spm + 40 < level.gp_@KEY@_sm2)
        {
            gp_@KEY@_log("selftest_resolid", "a loader tile that let the player through blocks after solid() again");
        }
        gp_@KEY@_st_altsrc();
    }
}

// REFERENCE: every census brush of each tile class is cloned on open host ground near the host's home spot and the
// host is pushed into it (clone solid, then notsolid) - like the geo probe. If these block while tiles elsewhere do not,
// the tile spots are the problem (a host volume / area); if these fail too, the clones themselves have no collision
// in this game session. -> geo_<key>_dbg "selftest_ref" (+ the entity count at the time)
gp_@KEY@_st_reference()
{
    level.gp_@KEY@_srt = "";
    level.gp_@KEY@_sref = (float("0"), float("0"), float("0"));
    level.gp_@KEY@_sfw = (float("1"), float("0"), float("0"));
    level.gp_@KEY@_sg = undefined;
    for (level.gp_@KEY@_sax = int("0"); level.gp_@KEY@_sax < 8 && !isdefined(level.gp_@KEY@_sg); level.gp_@KEY@_sax++)
    {
        level.gp_@KEY@_sang = level.gp_@KEY@_sax * 45;
        level.gp_@KEY@_sfw = (cos(level.gp_@KEY@_sang), sin(level.gp_@KEY@_sang), float("0"));
        level.gp_@KEY@_sref = level.gp_@KEY@_shome + level.gp_@KEY@_sfw * 140;
        level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_sref);
        level.gp_@KEY@_snp2 = getclosestpointonnavmesh(level.gp_@KEY@_shome + level.gp_@KEY@_sfw * 300);
        if (isdefined(level.gp_@KEY@_snp) && isdefined(level.gp_@KEY@_snp2) && distance2d(level.gp_@KEY@_snp, level.gp_@KEY@_sref) < 24 && distance2d(level.gp_@KEY@_snp2, level.gp_@KEY@_shome + level.gp_@KEY@_sfw * 300) < 24)
        {
            level.gp_@KEY@_sg = level.gp_@KEY@_shome + (float("0"), float("0"), float("8"));
            level.gp_@KEY@_sref = level.gp_@KEY@_snp;
        }
    }
    if (!isdefined(level.gp_@KEY@_sg))
    {
        gp_@KEY@_log("selftest_ref", "no open navmesh line next to the host: reference skipped");
        return;
    }
    if (!isdefined(level.gp_@KEY@_clsall))
    {
        return;
    }
    level.gp_@KEY@_srefk = getarraykeys(level.gp_@KEY@_clsall);
    for (level.gp_@KEY@_srk = int("0"); level.gp_@KEY@_srk < level.gp_@KEY@_srefk.size && level.gp_@KEY@_srk < 3; level.gp_@KEY@_srk++)
    {
        level.gp_@KEY@_salts = level.gp_@KEY@_clsall[level.gp_@KEY@_srefk[level.gp_@KEY@_srk]];
        for (level.gp_@KEY@_sai = int("0"); level.gp_@KEY@_sai < level.gp_@KEY@_salts.size && level.gp_@KEY@_sai < 4; level.gp_@KEY@_sai++)
        {
            level.gp_@KEY@_salt = level.gp_@KEY@_salts[level.gp_@KEY@_sai];
            // 11-30 entity budget: no clone spawn with under 16 entities free under the work cap
            level.gp_@KEY@_sfree = level.gp_@KEY@_cap - 80 - getentarray().size;
            if (level.gp_@KEY@_sfree < 16)
            {
                level.gp_@KEY@_srt = level.gp_@KEY@_srt + " [skipped: no budget (" + level.gp_@KEY@_sfree + " free)]";
                break;
            }
            if (!isdefined(level.gp_@KEY@_salt))
            {
                continue;
            }
            // COLLABORATOR BREAKTHROUGH: Use proven spawn sequence
            level.gp_@KEY@_salt_h = level.gp_@KEY@_salt getboundshalfsize();
            level.gp_@KEY@_donor_mid = level.gp_@KEY@_salt getboundsmidpoint();
            level.gp_@KEY@_yaw = int("0");
            
            level.gp_@KEY@_fwd = anglestoforward((float("0"), level.gp_@KEY@_yaw, float("0")));
            level.gp_@KEY@_off = (level.gp_@KEY@_donor_mid[int("0")] * level.gp_@KEY@_fwd[int("0")] - level.gp_@KEY@_donor_mid[1] * level.gp_@KEY@_fwd[1],
                                  level.gp_@KEY@_donor_mid[int("0")] * level.gp_@KEY@_fwd[1] + level.gp_@KEY@_donor_mid[1] * level.gp_@KEY@_fwd[int("0")],
                                  level.gp_@KEY@_donor_mid[2]);
            
            level.gp_@KEY@_st2 = spawn("script_model", level.gp_@KEY@_sref - level.gp_@KEY@_off);
            if (!isdefined(level.gp_@KEY@_st2))
            {
                continue;
            }
            level.gp_@KEY@_st2 dontinterpolate();
            level.gp_@KEY@_st2.angles = level.gp_@KEY@_salt.angles + (float("0"), level.gp_@KEY@_yaw, float("0"));
            level.gp_@KEY@_st2 clonebrushmodeltoscriptmodel(level.gp_@KEY@_salt);
            level.gp_@KEY@_st2 solid();
            wait 0.1;
            gp_@KEY@_st_push();
            level.gp_@KEY@_sm1 = level.gp_@KEY@_spm;
            level.gp_@KEY@_st2 notsolid();
            wait 0.1;
            gp_@KEY@_st_push();
            level.gp_@KEY@_sm2 = level.gp_@KEY@_spm;
            level.gp_@KEY@_st2 delete();
            level.gp_@KEY@_srt = level.gp_@KEY@_srt + " [" + level.gp_@KEY@_srefk[level.gp_@KEY@_srk] + " src " + int(level.gp_@KEY@_salt.origin[int("0")]) + " " + int(level.gp_@KEY@_salt.origin[1]) + " " + level.gp_@KEY@_salt.targetname + ": " + int(level.gp_@KEY@_sm1) + "/" + int(level.gp_@KEY@_sm2) + "]";
        }
    }
    level.gp_@KEY@_sh setorigin(level.gp_@KEY@_shome);
    gp_@KEY@_log("selftest_ref", "clones on open ground 140 ahead of home (solid/open push), map entities " + getentarray().size + ":" + level.gp_@KEY@_srt);
}

// the tested tile (level.gp_@KEY@_te at level.gp_@KEY@_tc, pushed from level.gp_@KEY@_sg along _sfw) did not block:
// clone every OTHER census brush of its size class at the same spot, push again (tile off). The first one that stops the
// push becomes the class's source brush; the loaded rooms are then rebuilt with it (11-30 Tantive: 0/5 blocked while
// the same class blocked on Mustafar - the census may have picked a brush whose clones have no player collision).
gp_@KEY@_st_altsrc()
{
    if (!isdefined(level.gp_@KEY@_te) || !isdefined(level.gp_@KEY@_clsall) || !isdefined(level.gp_@KEY@_clsall[level.gp_@KEY@_te.gp_cls]))
    {
        return;
    }
    level.gp_@KEY@_salts = level.gp_@KEY@_clsall[level.gp_@KEY@_te.gp_cls];
    for (level.gp_@KEY@_sai = int("0"); level.gp_@KEY@_sai < level.gp_@KEY@_salts.size; level.gp_@KEY@_sai++)
    {
        level.gp_@KEY@_salt = level.gp_@KEY@_salts[level.gp_@KEY@_sai];
        if (!isdefined(level.gp_@KEY@_te) || level.gp_@KEY@_sabort == 1 || level.gp_@KEY@_cap - 80 - getentarray().size < 16)
        {
            return;
        }
        // 12-01: on by default now, so it keeps to the stop's 45 s cap
        if (isdefined(level.gp_@KEY@_sst0) && gettime() - level.gp_@KEY@_sst0 > 45000)
        {
            level.gp_@KEY@_stx = level.gp_@KEY@_stx + "(alt search cut: 45 s cap)";
            return;
        }
        if (!isdefined(level.gp_@KEY@_salt) || (isdefined(level.gp_@KEY@_te.gp_src) && level.gp_@KEY@_salt == level.gp_@KEY@_te.gp_src))
        {
            continue;
        }
        // COLLABORATOR BREAKTHROUGH: Use proven spawn sequence
        level.gp_@KEY@_salt_h = level.gp_@KEY@_salt getboundshalfsize();
        level.gp_@KEY@_donor_mid = level.gp_@KEY@_salt getboundsmidpoint();
        level.gp_@KEY@_yaw = int("0");
        
        level.gp_@KEY@_fwd = anglestoforward((float("0"), level.gp_@KEY@_yaw, float("0")));
        level.gp_@KEY@_off = (level.gp_@KEY@_donor_mid[int("0")] * level.gp_@KEY@_fwd[int("0")] - level.gp_@KEY@_donor_mid[1] * level.gp_@KEY@_fwd[1],
                              level.gp_@KEY@_donor_mid[int("0")] * level.gp_@KEY@_fwd[1] + level.gp_@KEY@_donor_mid[1] * level.gp_@KEY@_fwd[int("0")],
                              level.gp_@KEY@_donor_mid[2]);
        
        level.gp_@KEY@_st2 = spawn("script_model", level.gp_@KEY@_tc - level.gp_@KEY@_off);
        if (!isdefined(level.gp_@KEY@_st2))
        {
            return;
        }
        level.gp_@KEY@_st2 dontinterpolate();
        level.gp_@KEY@_st2.angles = level.gp_@KEY@_salt.angles + (float("0"), level.gp_@KEY@_yaw, float("0"));
        level.gp_@KEY@_st2 clonebrushmodeltoscriptmodel(level.gp_@KEY@_salt);
        level.gp_@KEY@_st2 solid();
        level.gp_@KEY@_te notsolid();
        wait 0.1;
        gp_@KEY@_st_push();
        level.gp_@KEY@_sm3 = level.gp_@KEY@_spm;
        if (isdefined(level.gp_@KEY@_te))
        {
            level.gp_@KEY@_te solid();
        }
        level.gp_@KEY@_st2 delete();
        if (!isdefined(level.gp_@KEY@_te))
        {
            return;
        }
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "(alt " + level.gp_@KEY@_sai + " at " + int(level.gp_@KEY@_salt.origin[int("0")]) + " " + int(level.gp_@KEY@_salt.origin[1]) + ": " + int(level.gp_@KEY@_sm3) + ")";
        if (level.gp_@KEY@_sm3 + 40 < level.gp_@KEY@_sm2)
        {
            level.gp_@KEY@_cls[level.gp_@KEY@_te.gp_cls] = level.gp_@KEY@_salt;
            // 12-01: round-robin packs (geo_<key>_rr 1) clone from clsall: the winner becomes the class's only source
            level.gp_@KEY@_clsall[level.gp_@KEY@_te.gp_cls] = [];
            level.gp_@KEY@_clsall[level.gp_@KEY@_te.gp_cls][level.gp_@KEY@_clsall[level.gp_@KEY@_te.gp_cls].size] = level.gp_@KEY@_salt;
            nengine_store_load("geo_imp_cfg", "settings");
            nengine_store_set("geo_imp_cfg", "@KEY@_src_" + level.gp_@KEY@_te.gp_cls, "" + int(level.gp_@KEY@_salt.origin[int("0")]) + " " + int(level.gp_@KEY@_salt.origin[1]) + " " + int(level.gp_@KEY@_salt.origin[2]));
            nengine_store_save("geo_imp_cfg", "settings");
            level.gp_@KEY@_sfixed = "class " + level.gp_@KEY@_te.gp_cls + " now cloned from the brush at " + int(level.gp_@KEY@_salt.origin[int("0")]) + " " + int(level.gp_@KEY@_salt.origin[1]) + " (" + level.gp_@KEY@_salt.targetname + ")";
            gp_@KEY@_log("selftest_source", level.gp_@KEY@_sfixed + "; loaded rooms are rebuilt with it");
            // rebuild: the loader removes the loaded rooms one by one (its own thread, rate-limited) and streams
            // them in again with the new source brush
            level.gp_@KEY@_rebuild = int("1");
            return;
        }
    }
}

// a walls stop that is not (fully) tested: level.gp_@KEY@_smsg says why -> summary text, status dvar, log line
gp_@KEY@_st_skip()
{
    level.gp_@KEY@_smsg = "stop " + (level.gp_@KEY@_sstop + 1) + " of 5 skipped: " + level.gp_@KEY@_smsg;
    level.gp_@KEY@_stx = level.gp_@KEY@_stx + " (" + level.gp_@KEY@_smsg + ")";
    setdvar(@"geo_@KEY@_st", "selftest: walls, " + level.gp_@KEY@_smsg + ", tested " + level.gp_@KEY@_sn);
    gp_@KEY@_log("selftest_stop", level.gp_@KEY@_smsg);
}

// the tile tests of ONE walls stop (own thread, see the stop loop): 12-01 ONE tile per distinct WALL BOX (tile
// gp_box) of the loaded rooms within 1500 of the host - up to 10 tested tiles and 16 tries a stop, a box gets at
// most 2 tries (no usable push spot on the first tile) and is never tested twice in one self-test; tiles without a
// box id (older packs) keep one per room. 45 s cap; stops early on level.gp_@KEY@_sabort or when under 16 entities
// are free. -> level.gp_@KEY@_sdone 1
gp_@KEY@_st_stop()
{
    level.gp_@KEY@_sat = int("0");
    level.gp_@KEY@_sst0 = gettime();
    level.gp_@KEY@_snobud = int("0");
    level.gp_@KEY@_stried = int("0");
    for (level.gp_@KEY@_sri = int("0"); level.gp_@KEY@_sri < level.gp_@KEY@_rooms.size && level.gp_@KEY@_sat < 10 && level.gp_@KEY@_stried < 16 && level.gp_@KEY@_sabort != 1 && level.gp_@KEY@_snobud != 1; level.gp_@KEY@_sri++)
    {
        if (level.gp_@KEY@_spawned[level.gp_@KEY@_sri] == int("0") || !isdefined(level.gp_@KEY@_ents[level.gp_@KEY@_sri]))
        {
            continue;
        }
        if (gettime() - level.gp_@KEY@_sst0 > 45000)
        {
            level.gp_@KEY@_stx = level.gp_@KEY@_stx + " (stop " + (level.gp_@KEY@_sstop + 1) + " ended: 45 s cap)";
            break;
        }
        level.gp_@KEY@_sl = level.gp_@KEY@_ents[level.gp_@KEY@_sri];
        level.gp_@KEY@_sroom = int("0");
        for (level.gp_@KEY@_sj = int("0"); level.gp_@KEY@_sj < level.gp_@KEY@_sl.size && level.gp_@KEY@_stried < 16 && level.gp_@KEY@_sat < 10; level.gp_@KEY@_sj++)
        {
            if (level.gp_@KEY@_sabort == 1 || gettime() - level.gp_@KEY@_swt0 > 180000 || gettime() - level.gp_@KEY@_sst0 > 45000)
            {
                break;
            }
            if (level.gp_@KEY@_sj % 64 == 63)
            {
                wait 0.05;
            }
            level.gp_@KEY@_te = level.gp_@KEY@_sl[level.gp_@KEY@_sj];
            if (!isdefined(level.gp_@KEY@_te) || !isdefined(level.gp_@KEY@_te.gp_flag) || level.gp_@KEY@_te.gp_flag != "w" || distance2d(level.gp_@KEY@_te.origin, level.gp_@KEY@_shere) > 1500)
            {
                continue;
            }
            if (isdefined(level.gp_@KEY@_te.gp_box))
            {
                if (isdefined(level.gp_@KEY@_sbox[level.gp_@KEY@_te.gp_box]) && level.gp_@KEY@_sbox[level.gp_@KEY@_te.gp_box] >= 2)
                {
                    continue;
                }
            }
            else if (level.gp_@KEY@_sroom == 1)
            {
                continue;
            }
            level.gp_@KEY@_sfree = level.gp_@KEY@_cap - 80 - getentarray().size;
            if (level.gp_@KEY@_sfree < 16)
            {
                level.gp_@KEY@_snobud = int("1");
                level.gp_@KEY@_smsg = "no budget (" + level.gp_@KEY@_sfree + " free) after " + level.gp_@KEY@_sat + " tiles";
                gp_@KEY@_st_skip();
                break;
            }
            level.gp_@KEY@_sbk = undefined;
            if (isdefined(level.gp_@KEY@_te.gp_box))
            {
                level.gp_@KEY@_sbk = level.gp_@KEY@_te.gp_box;
                if (!isdefined(level.gp_@KEY@_sbox[level.gp_@KEY@_sbk]))
                {
                    level.gp_@KEY@_sbox[level.gp_@KEY@_sbk] = int("0");
                }
                level.gp_@KEY@_sbox[level.gp_@KEY@_sbk] = level.gp_@KEY@_sbox[level.gp_@KEY@_sbk] + 1;
            }
            level.gp_@KEY@_stried++;
            gp_@KEY@_st_tile();
            if (level.gp_@KEY@_sres == 1)
            {
                level.gp_@KEY@_sat++;
                if (isdefined(level.gp_@KEY@_sbk))
                {
                    level.gp_@KEY@_sbox[level.gp_@KEY@_sbk] = int("9");
                }
                else
                {
                    level.gp_@KEY@_sroom = int("1");
                }
            }
        }
    }
    level.gp_@KEY@_sdone = int("1");
}

// 12-01 JUMP CHECK (a BLOCKED tile, level.gp_@KEY@_te at _tc, pushed from _sg along _sfw): the host stands on the
// navmesh 40 in front of the tile's near face (else at the push spot), gets a stock jump's take-off speed (up 250) plus
// the push speed, and is pushed on for 1.2 s (vertical speed carried from his own z change, so gravity still acts).
// Pass = he stays on the near side (the tile top is not jumpable); Fail = his feet end past the far face. The peak
// feet height over the tile top is logged. Reliable only for ground-row tiles (upper rows are never tested).
gp_@KEY@_st_jump()
{
    if (!isdefined(level.gp_@KEY@_sh) || !isalive(level.gp_@KEY@_sh) || !isdefined(level.gp_@KEY@_te))
    {
        return;
    }
    level.gp_@KEY@_sjh = level.gp_@KEY@_smiss - 16;
    level.gp_@KEY@_sjtop = level.gp_@KEY@_tc[2] + 72;
    if (level.gp_@KEY@_sgz.size >= 3 && getsubstr("" + level.gp_@KEY@_te.gp_cls, int("0"), 2) != "m:")
    {
        level.gp_@KEY@_sjtop = level.gp_@KEY@_tc[2] + float(level.gp_@KEY@_sgz[2]) / 2;
    }
    level.gp_@KEY@_sjs = level.gp_@KEY@_sg;
    level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_tc - level.gp_@KEY@_sfw * (level.gp_@KEY@_sjh + 40));
    if (isdefined(level.gp_@KEY@_snp) && distance2d(level.gp_@KEY@_snp, level.gp_@KEY@_tc - level.gp_@KEY@_sfw * (level.gp_@KEY@_sjh + 40)) < 24)
    {
        level.gp_@KEY@_sjs = level.gp_@KEY@_snp + (float("0"), float("0"), float("8"));
    }
    level.gp_@KEY@_sh setorigin(level.gp_@KEY@_sjs);
    wait 0.3;
    if (!isdefined(level.gp_@KEY@_sh) || !isalive(level.gp_@KEY@_sh))
    {
        return;
    }
    level.gp_@KEY@_sjpk = level.gp_@KEY@_sh.origin[2];
    level.gp_@KEY@_sjz = level.gp_@KEY@_sh.origin[2];
    level.gp_@KEY@_sjv = float("250");
    for (level.gp_@KEY@_sjk = int("0"); level.gp_@KEY@_sjk < 24; level.gp_@KEY@_sjk++)
    {
        if (!isdefined(level.gp_@KEY@_sh) || !isalive(level.gp_@KEY@_sh))
        {
            return;
        }
        level.gp_@KEY@_sh setvelocity(level.gp_@KEY@_sfw * 260 + (float("0"), float("0"), level.gp_@KEY@_sjv));
        wait 0.05;
        if (!isdefined(level.gp_@KEY@_sh))
        {
            return;
        }
        level.gp_@KEY@_sjv = (level.gp_@KEY@_sh.origin[2] - level.gp_@KEY@_sjz) / 0.05;
        level.gp_@KEY@_sjz = level.gp_@KEY@_sh.origin[2];
        if (level.gp_@KEY@_sjz > level.gp_@KEY@_sjpk)
        {
            level.gp_@KEY@_sjpk = level.gp_@KEY@_sjz;
        }
    }
    level.gp_@KEY@_sjd = level.gp_@KEY@_sh.origin - level.gp_@KEY@_tc;
    level.gp_@KEY@_sjx = level.gp_@KEY@_sjd[int("0")] * level.gp_@KEY@_sfw[int("0")] + level.gp_@KEY@_sjd[1] * level.gp_@KEY@_sfw[1];
    level.gp_@KEY@_sjn++;
    if (level.gp_@KEY@_sjx > level.gp_@KEY@_sjh + 8)
    {
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "(jump Fail: over, peak " + int(level.gp_@KEY@_sjpk - level.gp_@KEY@_sjtop) + " vs top)";
        if (!isdefined(level.gp_@KEY@_sjfl))
        {
            level.gp_@KEY@_sjfl = "";
        }
        level.gp_@KEY@_sjfl = level.gp_@KEY@_sjfl + " " + level.gp_@KEY@_sbid;
        level.gp_@KEY@_sjf = " (over:" + level.gp_@KEY@_sjfl + ")";
    }
    else
    {
        level.gp_@KEY@_sjp++;
        level.gp_@KEY@_stx = level.gp_@KEY@_stx + "(jump Pass: peak " + int(level.gp_@KEY@_sjpk - level.gp_@KEY@_sjtop) + " vs top, " + int(level.gp_@KEY@_sjx) + " from the middle)";
    }
}

// 12-01 DOORWAY PASS CHECK (after the door test bought door level.gp_@KEY@_bf): the host is pushed through the
// doorway along the door row's pass axis (field 6: the thin side of its trigger) from 110 before its middle (the other
// side when that has no navmesh). Pass = his feet get 60+ past the middle. Else the push is repeated with OUR wall
// tiles within 200 of the doorway notsolid: then passing = those tiles close the doorway (Fail + their box ids), still
// stuck = the host map itself is in the way (n/a). -> level.gp_@KEY@_sdp
gp_@KEY@_st_doorpass()
{
    level.gp_@KEY@_sdp = "n/a (door row has no pass axis: rebuild the pack)";
    if (level.gp_@KEY@_bf.size < 7)
    {
        return;
    }
    level.gp_@KEY@_dx = float(level.gp_@KEY@_bf[1]);
    level.gp_@KEY@_dy = float(level.gp_@KEY@_bf[2]);
    level.gp_@KEY@_dz = float(level.gp_@KEY@_bf[3]);
    gp_@KEY@_world();
    level.gp_@KEY@_sdw = level.gp_@KEY@_w;
    level.gp_@KEY@_sdn = (float("1"), float("0"), float("0"));
    if (int(level.gp_@KEY@_bf[6]) == 1)
    {
        level.gp_@KEY@_sdn = (float("0"), float("1"), float("0"));
    }
    level.gp_@KEY@_sdg = undefined;
    for (level.gp_@KEY@_sdk = int("0"); level.gp_@KEY@_sdk < 2 && !isdefined(level.gp_@KEY@_sdg); level.gp_@KEY@_sdk++)
    {
        level.gp_@KEY@_snp = getclosestpointonnavmesh(level.gp_@KEY@_sdw - level.gp_@KEY@_sdn * 110);
        if (isdefined(level.gp_@KEY@_snp) && distance2d(level.gp_@KEY@_snp, level.gp_@KEY@_sdw - level.gp_@KEY@_sdn * 110) < 40)
        {
            level.gp_@KEY@_sdg = level.gp_@KEY@_snp + (float("0"), float("0"), float("8"));
        }
        else
        {
            level.gp_@KEY@_sdn = level.gp_@KEY@_sdn * -1;
        }
    }
    if (!isdefined(level.gp_@KEY@_sdg))
    {
        level.gp_@KEY@_sdp = "n/a (no host navmesh on either side of the doorway)";
        return;
    }
    level.gp_@KEY@_sg = level.gp_@KEY@_sdg;
    level.gp_@KEY@_sfw = level.gp_@KEY@_sdn;
    gp_@KEY@_st_push();
    level.gp_@KEY@_sdd1 = level.gp_@KEY@_sp1 - level.gp_@KEY@_sdw;
    level.gp_@KEY@_sdx1 = level.gp_@KEY@_sdd1[int("0")] * level.gp_@KEY@_sdn[int("0")] + level.gp_@KEY@_sdd1[1] * level.gp_@KEY@_sdn[1];
    if (level.gp_@KEY@_sdx1 >= 60)
    {
        level.gp_@KEY@_sdp = "Pass (" + int(level.gp_@KEY@_sdx1) + " past the middle)";
        return;
    }
    // control: our wall tiles near the doorway off
    level.gp_@KEY@_sdpl = [];
    level.gp_@KEY@_sdpn = "";
    for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_rooms.size; level.gp_@KEY@_sq++)
    {
        level.gp_@KEY@_sql = level.gp_@KEY@_ents[level.gp_@KEY@_sq];
        for (level.gp_@KEY@_sqj = int("0"); level.gp_@KEY@_sqj < level.gp_@KEY@_sql.size; level.gp_@KEY@_sqj++)
        {
            level.gp_@KEY@_se = level.gp_@KEY@_sql[level.gp_@KEY@_sqj];
            if (!isdefined(level.gp_@KEY@_se) || !isdefined(level.gp_@KEY@_se.gp_flag) || level.gp_@KEY@_se.gp_flag != "w" || distance2d(level.gp_@KEY@_se.origin, level.gp_@KEY@_sdw) > 200)
            {
                continue;
            }
            level.gp_@KEY@_se notsolid();
            level.gp_@KEY@_sdpl[level.gp_@KEY@_sdpl.size] = level.gp_@KEY@_se;
            if (isdefined(level.gp_@KEY@_se.gp_box) && !issubstr(level.gp_@KEY@_sdpn, " " + level.gp_@KEY@_se.gp_box + " ") && level.gp_@KEY@_sdpl.size < 40)
            {
                level.gp_@KEY@_sdpn = level.gp_@KEY@_sdpn + " " + level.gp_@KEY@_se.gp_box + " ";
            }
        }
    }
    wait 0.1;
    gp_@KEY@_st_push();
    for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_sdpl.size; level.gp_@KEY@_sq++)
    {
        if (isdefined(level.gp_@KEY@_sdpl[level.gp_@KEY@_sq]))
        {
            level.gp_@KEY@_sdpl[level.gp_@KEY@_sq] solid();
        }
    }
    level.gp_@KEY@_sdd1 = level.gp_@KEY@_sp1 - level.gp_@KEY@_sdw;
    level.gp_@KEY@_sdx2 = level.gp_@KEY@_sdd1[int("0")] * level.gp_@KEY@_sdn[int("0")] + level.gp_@KEY@_sdd1[1] * level.gp_@KEY@_sdn[1];
    if (level.gp_@KEY@_sdx2 >= 60 && level.gp_@KEY@_sdpl.size > int("0"))
    {
        level.gp_@KEY@_sdp = "Fail (closed by our walls:" + level.gp_@KEY@_sdpn + "; " + int(level.gp_@KEY@_sdx1) + "/" + int(level.gp_@KEY@_sdx2) + ")";
    }
    else
    {
        level.gp_@KEY@_sdp = "n/a (host map blocks the doorway: " + int(level.gp_@KEY@_sdx1) + "/" + int(level.gp_@KEY@_sdx2) + ", " + level.gp_@KEY@_sdpl.size + " of our tiles near)";
    }
}

// wait up to 15 s for 4 s without a room build / removal -> level.gp_@KEY@_scalm 1 (0 = still busy)
gp_@KEY@_st_calm()
{
    level.gp_@KEY@_scalm = int("0");
    for (level.gp_@KEY@_scw = int("0"); level.gp_@KEY@_scw < 15 && level.gp_@KEY@_scalm == int("0"); level.gp_@KEY@_scw++)
    {
        if (!isdefined(level.gp_@KEY@_lastact) || gettime() - level.gp_@KEY@_lastact > 4000)
        {
            level.gp_@KEY@_scalm = int("1");
            return;
        }
        wait 1;
    }
}

// live tiles of all rooms whose gp_flag == level.gp_@KEY@_sflag -> level.gp_@KEY@_scount
gp_@KEY@_st_count()
{
    level.gp_@KEY@_scount = int("0");
    for (level.gp_@KEY@_sq = int("0"); level.gp_@KEY@_sq < level.gp_@KEY@_rooms.size; level.gp_@KEY@_sq++)
    {
        level.gp_@KEY@_sql = level.gp_@KEY@_ents[level.gp_@KEY@_sq];
        for (level.gp_@KEY@_sqj = int("0"); level.gp_@KEY@_sqj < level.gp_@KEY@_sql.size; level.gp_@KEY@_sqj++)
        {
            if (isdefined(level.gp_@KEY@_sql[level.gp_@KEY@_sqj]) && isdefined(level.gp_@KEY@_sql[level.gp_@KEY@_sqj].gp_flag) && level.gp_@KEY@_sql[level.gp_@KEY@_sqj].gp_flag == level.gp_@KEY@_sflag)
            {
                level.gp_@KEY@_scount++;
            }
        }
    }
}
'''

# 11-30 MINIMAP (tools/minimap_build.py + the blackwing_minimap UI mod, F10): started from gp_<key>_ip_gate() once the
# pack is live + anchored. Only while dvar bw_minimap is 1 it writes player 0's spot in the pack's OWN frame (offset
# from the anchor, map yaw dvar taken out, so anchor / yaw dvar overrides need no new pictures) to dvar bw_mm_pos.
MINIMAP_GSC = r'''
// MINIMAP: while dvar bw_minimap is 1, every 0.5 s dvar bw_mm_pos = "@KEY@ <dx> <dy> <dz> <view yaw> <ms>" (player 0,
// offsets from the anchor in the project frame). Lua cannot create dvars, so both are made here (tools/minimap_build.py)
gp_@KEY@_mm()
{
    if (getdvar("bw_minimap") == "")
    {
        setdvar("bw_minimap", "0");
    }
    if (getdvar("bw_mm_pos") == "")
    {
        setdvar("bw_mm_pos", "-");
    }
    for (;;)
    {
        wait 0.5;
        if (getdvar("bw_minimap") != "1" || !isdefined(level.gp_@KEY@_want) || level.gp_@KEY@_want != 1 || !isdefined(level.gp_@KEY@_anchored) || level.gp_@KEY@_anchored != 1 || !isdefined(level.gp_@KEY@_base))
        {
            continue;
        }
        if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[int("0")]))
        {
            continue;
        }
        level.gp_@KEY@_mm_p = level.players[int("0")];
        level.gp_@KEY@_mm_ry = float(getdvar(@"geo_@KEY@_yaw", "0"));
        level.gp_@KEY@_mm_c = cos(level.gp_@KEY@_mm_ry);
        level.gp_@KEY@_mm_s = sin(level.gp_@KEY@_mm_ry);
        level.gp_@KEY@_mm_d = level.gp_@KEY@_mm_p.origin - level.gp_@KEY@_base;
        level.gp_@KEY@_mm_x = level.gp_@KEY@_mm_d[int("0")] * level.gp_@KEY@_mm_c + level.gp_@KEY@_mm_d[1] * level.gp_@KEY@_mm_s;
        level.gp_@KEY@_mm_y = level.gp_@KEY@_mm_d[1] * level.gp_@KEY@_mm_c - level.gp_@KEY@_mm_d[int("0")] * level.gp_@KEY@_mm_s;
        level.gp_@KEY@_mm_a = level.gp_@KEY@_mm_p getplayerangles();
        setdvar("bw_mm_pos", "@KEY@ " + int(level.gp_@KEY@_mm_x) + " " + int(level.gp_@KEY@_mm_y) + " " + int(level.gp_@KEY@_mm_d[2]) + " " + int(level.gp_@KEY@_mm_a[1] - level.gp_@KEY@_mm_ry) + " " + gettime());
    }
}
'''
GATE = GATE + MINIMAP_GSC

# 12-01 STUCK ZOMBIES (replaces Kilo's tools/zombie_paths.gsc idea): BO7's own AI still does all the chasing on the
# host navmesh; this only rescues a zombie that has not moved 50 units in 8 s while no player is within 400 units
# (snagged on an imported wall) by moving it to a host-navmesh spot 350-700 units from its nearest living player, at
# about that player's height. Bosses (health > 20000) and the players' own team are left alone. Dvar
# bw_zombie_paths "0" turns it off. Every rescue is counted on geo_<key>_dbg ("unstuck N").
ZS_GSC = r'''
gp_@KEY@_zs()
{
    if (getdvar("bw_zombie_paths") == "")
    {
        setdvar("bw_zombie_paths", "1");
    }
    level.gp_@KEY@_zs_n = int("0");
    level.gp_@KEY@_zs_z = int("0");
    for (;;)
    {
        wait 2;
        if (getdvar("bw_zombie_paths") != "1" || !isdefined(level.gp_@KEY@_want) || level.gp_@KEY@_want != 1 || !isdefined(level.gp_@KEY@_anchored) || level.gp_@KEY@_anchored != 1)
        {
            continue;
        }
        if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[int("0")]))
        {
            continue;
        }
        level.gp_@KEY@_zs_team = level.players[int("0")].team;
        level.gp_@KEY@_zs_ai = getaiarray();
        level.gp_@KEY@_zs_tick = int("0");
        for (level.gp_@KEY@_zs_i = int("0"); level.gp_@KEY@_zs_i < level.gp_@KEY@_zs_ai.size; level.gp_@KEY@_zs_i++)
        {
            level.gp_@KEY@_zs_e = level.gp_@KEY@_zs_ai[level.gp_@KEY@_zs_i];
            if (!isdefined(level.gp_@KEY@_zs_e) || !isalive(level.gp_@KEY@_zs_e) || isplayer(level.gp_@KEY@_zs_e) || !isdefined(level.gp_@KEY@_zs_e.origin))
            {
                continue;
            }
            if (isdefined(level.gp_@KEY@_zs_e.team) && isdefined(level.gp_@KEY@_zs_team) && level.gp_@KEY@_zs_e.team == level.gp_@KEY@_zs_team)
            {
                continue;
            }
            if (isdefined(level.gp_@KEY@_zs_e.health) && level.gp_@KEY@_zs_e.health > 20000)
            {
                continue;
            }
            // nearest living, standing player
            level.gp_@KEY@_zs_np = undefined;
            level.gp_@KEY@_zs_nd = undefined;
            for (level.gp_@KEY@_zs_j = int("0"); level.gp_@KEY@_zs_j < level.players.size; level.gp_@KEY@_zs_j++)
            {
                level.gp_@KEY@_zs_q = level.players[level.gp_@KEY@_zs_j];
                if (!isdefined(level.gp_@KEY@_zs_q) || !isalive(level.gp_@KEY@_zs_q) || istrue(level.gp_@KEY@_zs_q.inlaststand))
                {
                    continue;
                }
                level.gp_@KEY@_zs_qd = distancesquared(level.gp_@KEY@_zs_q.origin, level.gp_@KEY@_zs_e.origin);
                if (!isdefined(level.gp_@KEY@_zs_nd) || level.gp_@KEY@_zs_qd < level.gp_@KEY@_zs_nd)
                {
                    level.gp_@KEY@_zs_nd = level.gp_@KEY@_zs_qd;
                    level.gp_@KEY@_zs_np = level.gp_@KEY@_zs_q;
                }
            }
            if (!isdefined(level.gp_@KEY@_zs_np))
            {
                continue;
            }
            if (!isdefined(level.gp_@KEY@_zs_e.gpzs_o))
            {
                level.gp_@KEY@_zs_e.gpzs_o = level.gp_@KEY@_zs_e.origin;
                level.gp_@KEY@_zs_e.gpzs_s = int("0");
                continue;
            }
            // 12-01: a zombie gp_@KEY@_zsp() moved to a room spawn in the last 8 s is left alone (no fight between them)
            if (isdefined(level.gp_@KEY@_zs_e.gpzsp_m) && gettime() - level.gp_@KEY@_zs_e.gpzsp_m < 8000)
            {
                level.gp_@KEY@_zs_e.gpzs_o = level.gp_@KEY@_zs_e.origin;
                level.gp_@KEY@_zs_e.gpzs_s = int("0");
                continue;
            }
            level.gp_@KEY@_zs_mv = distancesquared(level.gp_@KEY@_zs_e.origin, level.gp_@KEY@_zs_e.gpzs_o);
            level.gp_@KEY@_zs_e.gpzs_o = level.gp_@KEY@_zs_e.origin;
            if (level.gp_@KEY@_zs_mv > 2500 || level.gp_@KEY@_zs_nd < 160000)
            {
                level.gp_@KEY@_zs_e.gpzs_s = int("0");
                continue;
            }
            level.gp_@KEY@_zs_e.gpzs_s = level.gp_@KEY@_zs_e.gpzs_s + 1;
            if (level.gp_@KEY@_zs_e.gpzs_s < 4)
            {
                continue;
            }
            level.gp_@KEY@_zs_e.gpzs_s = int("0");
            // v2 (12-01 test: 223 rescues in 7 min, spots ~2400 away, same zombies again and again): at most 3 rescues
            // per zombie, at most 2 per 2 s tick, and only to a spot within 900 units of the player
            if (!isdefined(level.gp_@KEY@_zs_e.gpzs_n))
            {
                level.gp_@KEY@_zs_e.gpzs_n = int("0");
            }
            if (level.gp_@KEY@_zs_e.gpzs_n >= 3 || level.gp_@KEY@_zs_tick >= 2)
            {
                continue;
            }
            // a host-navmesh spot 350-700 units from the player, within 120 units of the player's height
            level.gp_@KEY@_zs_g = undefined;
            for (level.gp_@KEY@_zs_k = int("0"); level.gp_@KEY@_zs_k < 8 && !isdefined(level.gp_@KEY@_zs_g); level.gp_@KEY@_zs_k++)
            {
                level.gp_@KEY@_zs_p = level.gp_@KEY@_zs_np.origin + anglestoforward((level.gp_@KEY@_zs_z, randomint(360), level.gp_@KEY@_zs_z)) * (350 + randomint(350));
                level.gp_@KEY@_zs_c = getclosestpointonnavmesh(level.gp_@KEY@_zs_p);
                if (isdefined(level.gp_@KEY@_zs_c) && abs(level.gp_@KEY@_zs_c[2] - level.gp_@KEY@_zs_np.origin[2]) < 120 && distance2d(level.gp_@KEY@_zs_c, level.gp_@KEY@_zs_np.origin) < 900 && distance2d(level.gp_@KEY@_zs_c, level.gp_@KEY@_zs_np.origin) > 250)
                {
                    level.gp_@KEY@_zs_g = level.gp_@KEY@_zs_c;
                }
            }
            if (!isdefined(level.gp_@KEY@_zs_g))
            {
                continue;
            }
            level.gp_@KEY@_zs_e forceteleport(level.gp_@KEY@_zs_g + (level.gp_@KEY@_zs_z, level.gp_@KEY@_zs_z, 4), level.gp_@KEY@_zs_e.angles);
            level.gp_@KEY@_zs_e.gpzs_o = level.gp_@KEY@_zs_e.origin;
            level.gp_@KEY@_zs_n = level.gp_@KEY@_zs_n + 1;
            level.gp_@KEY@_zs_e.gpzs_n = level.gp_@KEY@_zs_e.gpzs_n + 1;
            level.gp_@KEY@_zs_tick = level.gp_@KEY@_zs_tick + 1;
            setdvar(@"geo_@KEY@_dbg", "unstuck " + level.gp_@KEY@_zs_n + ": zombie (rescue " + level.gp_@KEY@_zs_e.gpzs_n + " of 3) from " + int(sqrt(level.gp_@KEY@_zs_nd)) + " to " + int(distance2d(level.gp_@KEY@_zs_g, level.gp_@KEY@_zs_np.origin)) + " from the nearest player");
        }
    }
}
'''
GATE = GATE + ZS_GSC

# 12-01 ROOM SPAWNS: the packs have no spawners of their own (zombies come from the HOST map's stock spawners, often
# far outside the imported map). gp_<key>_zsp() moves each NEW enemy AI once (field gpzsp_d), 1 s after it is first
# seen, to a spawn of the imported map (table @ZSPROWS@ from zspawn_rows(): per room up to ZSP_PER_ROOM spawns on
# the host navmesh) in a room that is open (start area, or every door on the way bought), 400-1500 from the nearest
# living player, best behind his view and out of sight (sighttracepassed, at most 4 checks per pick). At most one
# move per 0.5 s (2 a second); bosses (health > 20000) and the players' team are skipped; a zombie first seen more
# than 15 s ago (a backlog) and a zombie with no valid spawn are left alone. A spot with no host navmesh within 96
# at run time is dropped for the match. Dvar bw_zombie_spawns "0" turns it off. Counted on geo_<key>_dbg
# ("zspawn N"); the stuck rescue gp_<key>_zs() skips a zombie moved here in the last 8 s.
ZSP_GSC = r'''
// rows "dx,dy,dz,v,doors": offsets from the anchor; v 1 = on the host navmesh at build time, 0 = unverified; doors
// "-" = start area, else "d1+d2" = the doors on the way from the start that must all be bought
gp_@KEY@_zsp_rowsf()
{
    r = [];
@ZSPROWS@
    return r;
}

gp_@KEY@_zsp()
{
    if (getdvar("bw_zombie_spawns") == "")
    {
        setdvar("bw_zombie_spawns", "1");
    }
    level.gp_@KEY@_zsp_rows = gp_@KEY@_zsp_rowsf();
    level.gp_@KEY@_zsp_n = int("0");
    level.gp_@KEY@_zsp_none = int("0");
    level.gp_@KEY@_zsp_z = int("0");
    level.gp_@KEY@_zsp_bad = [];
    level.gp_@KEY@_zsp_pos = [];
    level.gp_@KEY@_zsp_need = [];
    level.gp_@KEY@_zsp_bb = undefined;
    if (level.gp_@KEY@_zsp_rows.size < 1)
    {
        gp_@KEY@_log("zspawn", "no room spawns in this pack: zombies keep the host's own spawners");
        return;
    }
    for (;;)
    {
        wait 0.5;
        if (getdvar("bw_zombie_spawns") == "0" || !isdefined(level.gp_@KEY@_want) || level.gp_@KEY@_want != 1 || !isdefined(level.gp_@KEY@_anchored) || level.gp_@KEY@_anchored != 1 || !isdefined(level.gp_@KEY@_base))
        {
            continue;
        }
        if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[int("0")]))
        {
            continue;
        }
        // world spots (again whenever the anchor moves)
        if (!isdefined(level.gp_@KEY@_zsp_bb) || distancesquared(level.gp_@KEY@_zsp_bb, level.gp_@KEY@_base) > 1)
        {
            level.gp_@KEY@_zsp_bb = level.gp_@KEY@_base;
            for (level.gp_@KEY@_zsp_i = int("0"); level.gp_@KEY@_zsp_i < level.gp_@KEY@_zsp_rows.size; level.gp_@KEY@_zsp_i++)
            {
                level.gp_@KEY@_zsp_f = strtok(level.gp_@KEY@_zsp_rows[level.gp_@KEY@_zsp_i], ",");
                level.gp_@KEY@_dx = float(level.gp_@KEY@_zsp_f[int("0")]);
                level.gp_@KEY@_dy = float(level.gp_@KEY@_zsp_f[1]);
                level.gp_@KEY@_dz = float(level.gp_@KEY@_zsp_f[2]);
                gp_@KEY@_world();
                level.gp_@KEY@_zsp_pos[level.gp_@KEY@_zsp_i] = level.gp_@KEY@_w;
                level.gp_@KEY@_zsp_need[level.gp_@KEY@_zsp_i] = level.gp_@KEY@_zsp_f[4];
                level.gp_@KEY@_zsp_bad[level.gp_@KEY@_zsp_i] = int("0");
            }
            gp_@KEY@_log("zspawn", "" + level.gp_@KEY@_zsp_rows.size + " room spawns placed at the anchor " + int(level.gp_@KEY@_base[int("0")]) + " " + int(level.gp_@KEY@_base[1]) + " " + int(level.gp_@KEY@_base[2]));
        }
        // doors bought so far (gp_@KEY@_ip_buy keeps them in one string)
        level.gp_@KEY@_zsp_open = [];
        if (isdefined(level.gp_@KEY@_ip_bought))
        {
            level.gp_@KEY@_zsp_t = strtok(level.gp_@KEY@_ip_bought, " ");
            for (level.gp_@KEY@_zsp_j = int("0"); level.gp_@KEY@_zsp_j < level.gp_@KEY@_zsp_t.size; level.gp_@KEY@_zsp_j++)
            {
                level.gp_@KEY@_zsp_open[level.gp_@KEY@_zsp_t[level.gp_@KEY@_zsp_j]] = int("1");
            }
        }
        level.gp_@KEY@_zsp_team = level.players[int("0")].team;
        level.gp_@KEY@_zsp_ai = getaiarray();
        level.gp_@KEY@_zsp_did = int("0");
        for (level.gp_@KEY@_zsp_i = int("0"); level.gp_@KEY@_zsp_i < level.gp_@KEY@_zsp_ai.size && level.gp_@KEY@_zsp_did < 1; level.gp_@KEY@_zsp_i++)
        {
            level.gp_@KEY@_zsp_e = level.gp_@KEY@_zsp_ai[level.gp_@KEY@_zsp_i];
            if (!isdefined(level.gp_@KEY@_zsp_e) || !isalive(level.gp_@KEY@_zsp_e) || isplayer(level.gp_@KEY@_zsp_e) || !isdefined(level.gp_@KEY@_zsp_e.origin) || isdefined(level.gp_@KEY@_zsp_e.gpzsp_d))
            {
                continue;
            }
            if ((isdefined(level.gp_@KEY@_zsp_e.team) && isdefined(level.gp_@KEY@_zsp_team) && level.gp_@KEY@_zsp_e.team == level.gp_@KEY@_zsp_team) || (isdefined(level.gp_@KEY@_zsp_e.health) && level.gp_@KEY@_zsp_e.health > 20000))
            {
                level.gp_@KEY@_zsp_e.gpzsp_d = int("1");
                continue;
            }
            if (!isdefined(level.gp_@KEY@_zsp_e.gpzsp_s))
            {
                level.gp_@KEY@_zsp_e.gpzsp_s = gettime();
                continue;
            }
            if (gettime() - level.gp_@KEY@_zsp_e.gpzsp_s < 1000)
            {
                continue;
            }
            level.gp_@KEY@_zsp_e.gpzsp_d = int("1");
            if (gettime() - level.gp_@KEY@_zsp_e.gpzsp_s > 15000)
            {
                continue;
            }
            level.gp_@KEY@_zsp_did = level.gp_@KEY@_zsp_did + 1;
            level.gp_@KEY@_zsp_g = undefined;
            for (level.gp_@KEY@_zsp_try = int("0"); level.gp_@KEY@_zsp_try < 3 && !isdefined(level.gp_@KEY@_zsp_g); level.gp_@KEY@_zsp_try++)
            {
                gp_@KEY@_zsp_pick();
            }
            if (!isdefined(level.gp_@KEY@_zsp_g) || !isdefined(level.gp_@KEY@_zsp_e) || !isalive(level.gp_@KEY@_zsp_e))
            {
                level.gp_@KEY@_zsp_none = level.gp_@KEY@_zsp_none + 1;
                continue;
            }
            level.gp_@KEY@_zsp_e forceteleport(level.gp_@KEY@_zsp_g + (level.gp_@KEY@_zsp_z, level.gp_@KEY@_zsp_z, 4), level.gp_@KEY@_zsp_e.angles);
            level.gp_@KEY@_zsp_e.gpzsp_m = gettime();
            level.gp_@KEY@_zsp_e.gpzs_o = level.gp_@KEY@_zsp_e.origin;
            level.gp_@KEY@_zsp_e.gpzs_s = int("0");
            level.gp_@KEY@_zsp_n = level.gp_@KEY@_zsp_n + 1;
            setdvar(@"geo_@KEY@_dbg", "zspawn " + level.gp_@KEY@_zsp_n + ": room spawn " + level.gp_@KEY@_zsp_best + " (" + int(sqrt(level.gp_@KEY@_zsp_bd)) + " from the nearest player, quality " + level.gp_@KEY@_zsp_bq + " of 3), " + level.gp_@KEY@_zsp_none + " left alone");
        }
    }
}

// one pick for gp_@KEY@_zsp(): -> level.gp_@KEY@_zsp_g (host navmesh point) or undefined; quality
// level.gp_@KEY@_zsp_bq: +2 behind the nearest player's view, +1 out of his sight
gp_@KEY@_zsp_pick()
{
    level.gp_@KEY@_zsp_g = undefined;
    level.gp_@KEY@_zsp_bq = int("0") - 1;
    level.gp_@KEY@_zsp_best = int("0") - 1;
    level.gp_@KEY@_zsp_vis = int("0");
    level.gp_@KEY@_zsp_o = randomint(level.gp_@KEY@_zsp_rows.size);
    for (level.gp_@KEY@_zsp_c = int("0"); level.gp_@KEY@_zsp_c < level.gp_@KEY@_zsp_rows.size && level.gp_@KEY@_zsp_bq < 3; level.gp_@KEY@_zsp_c++)
    {
        level.gp_@KEY@_zsp_r = (level.gp_@KEY@_zsp_o + level.gp_@KEY@_zsp_c) % level.gp_@KEY@_zsp_rows.size;
        if (level.gp_@KEY@_zsp_bad[level.gp_@KEY@_zsp_r] != int("0"))
        {
            continue;
        }
        if (level.gp_@KEY@_zsp_need[level.gp_@KEY@_zsp_r] != "-")
        {
            level.gp_@KEY@_zsp_t = strtok(level.gp_@KEY@_zsp_need[level.gp_@KEY@_zsp_r], "+");
            level.gp_@KEY@_zsp_ok = int("1");
            for (level.gp_@KEY@_zsp_k = int("0"); level.gp_@KEY@_zsp_k < level.gp_@KEY@_zsp_t.size; level.gp_@KEY@_zsp_k++)
            {
                if (!isdefined(level.gp_@KEY@_zsp_open[level.gp_@KEY@_zsp_t[level.gp_@KEY@_zsp_k]]))
                {
                    level.gp_@KEY@_zsp_ok = int("0");
                }
            }
            if (level.gp_@KEY@_zsp_ok != 1)
            {
                continue;
            }
        }
        level.gp_@KEY@_zsp_p = level.gp_@KEY@_zsp_pos[level.gp_@KEY@_zsp_r];
        // nearest living, standing player
        level.gp_@KEY@_zsp_np = undefined;
        level.gp_@KEY@_zsp_nd = undefined;
        for (level.gp_@KEY@_zsp_j = int("0"); level.gp_@KEY@_zsp_j < level.players.size; level.gp_@KEY@_zsp_j++)
        {
            level.gp_@KEY@_zsp_q = level.players[level.gp_@KEY@_zsp_j];
            if (!isdefined(level.gp_@KEY@_zsp_q) || !isalive(level.gp_@KEY@_zsp_q) || istrue(level.gp_@KEY@_zsp_q.inlaststand))
            {
                continue;
            }
            level.gp_@KEY@_zsp_qd = distancesquared(level.gp_@KEY@_zsp_q.origin, level.gp_@KEY@_zsp_p);
            if (!isdefined(level.gp_@KEY@_zsp_nd) || level.gp_@KEY@_zsp_qd < level.gp_@KEY@_zsp_nd)
            {
                level.gp_@KEY@_zsp_nd = level.gp_@KEY@_zsp_qd;
                level.gp_@KEY@_zsp_np = level.gp_@KEY@_zsp_q;
            }
        }
        if (!isdefined(level.gp_@KEY@_zsp_np) || level.gp_@KEY@_zsp_nd < 160000 || level.gp_@KEY@_zsp_nd > 2250000)
        {
            continue;
        }
        level.gp_@KEY@_zsp_qq = int("0");
        level.gp_@KEY@_zsp_fw = anglestoforward(level.gp_@KEY@_zsp_np getplayerangles());
        level.gp_@KEY@_zsp_d2 = distance2d(level.gp_@KEY@_zsp_np.origin, level.gp_@KEY@_zsp_p);
        if (level.gp_@KEY@_zsp_d2 > 1 && (level.gp_@KEY@_zsp_fw[int("0")] * (level.gp_@KEY@_zsp_p[int("0")] - level.gp_@KEY@_zsp_np.origin[int("0")]) + level.gp_@KEY@_zsp_fw[1] * (level.gp_@KEY@_zsp_p[1] - level.gp_@KEY@_zsp_np.origin[1])) / level.gp_@KEY@_zsp_d2 < 0.2)
        {
            level.gp_@KEY@_zsp_qq = 2;
        }
        if (level.gp_@KEY@_zsp_vis < 4)
        {
            level.gp_@KEY@_zsp_vis = level.gp_@KEY@_zsp_vis + 1;
            if (!sighttracepassed(level.gp_@KEY@_zsp_np.origin + (level.gp_@KEY@_zsp_z, level.gp_@KEY@_zsp_z, 60), level.gp_@KEY@_zsp_p + (level.gp_@KEY@_zsp_z, level.gp_@KEY@_zsp_z, 48), int("0"), level.gp_@KEY@_zsp_np))
            {
                level.gp_@KEY@_zsp_qq = level.gp_@KEY@_zsp_qq + 1;
            }
        }
        if (level.gp_@KEY@_zsp_qq > level.gp_@KEY@_zsp_bq)
        {
            level.gp_@KEY@_zsp_bq = level.gp_@KEY@_zsp_qq;
            level.gp_@KEY@_zsp_best = level.gp_@KEY@_zsp_r;
            level.gp_@KEY@_zsp_bd = level.gp_@KEY@_zsp_nd;
        }
    }
    if (level.gp_@KEY@_zsp_best < int("0"))
    {
        return;
    }
    // host navmesh at the spot now; a spot without it is dropped for the rest of the match
    level.gp_@KEY@_zsp_p = level.gp_@KEY@_zsp_pos[level.gp_@KEY@_zsp_best];
    level.gp_@KEY@_zsp_cn = getclosestpointonnavmesh(level.gp_@KEY@_zsp_p);
    if (!isdefined(level.gp_@KEY@_zsp_cn) || distance2d(level.gp_@KEY@_zsp_cn, level.gp_@KEY@_zsp_p) > 96 || abs(level.gp_@KEY@_zsp_cn[2] - level.gp_@KEY@_zsp_p[2]) > 150)
    {
        level.gp_@KEY@_zsp_bad[level.gp_@KEY@_zsp_best] = int("1");
        gp_@KEY@_log("zspawn_off", "room spawn " + level.gp_@KEY@_zsp_best + " has no host navmesh within 96 / 150: dropped");
        return;
    }
    level.gp_@KEY@_zsp_g = level.gp_@KEY@_zsp_cn;
}
'''
GATE = GATE + ZSP_GSC
ZSP_PER_ROOM = 4        # room spawns kept per room (navmesh-checked ones first)
ZSP_MAX = 240           # rows per pack (~40 bytes each)
# the lines gp_<key>_ip_gate() uses to start it (minimap_build.py patch-bundle adds the same to an already built bundle)
MINIMAP_GATE_AFTER = '        level thread gp_@KEY@_ip_use();\n    }\n'
MINIMAP_GATE_START = ('    if (!isdefined(level.gp_@KEY@_mm_th))\n    {\n        level.gp_@KEY@_mm_th = int("1");\n'
                      '        level thread gp_@KEY@_mm();\n    }\n')


def wall_sources(bo7map):
    """12-01: tools/wall_piece_check.py results for a host (data/wall_sources/<bo7map>.json) -> {class: [ "x y", ...]}
    = the census brushes PROVEN to block the player when cloned, its 'best' first (empty when never checked)"""
    p = os.path.join(M.PROTO, "data", "wall_sources", bo7map + ".json")
    try:
        j = json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for cls, c in (j.get("classes") or {}).items():
        good = ["%d %d" % (s["origin"][0], s["origin"][1]) for s in c.get("sources", [])
                if s.get("blocks") and s.get("origin") and len(s["origin"]) >= 2]
        best = c.get("best")
        if best:
            b2 = " ".join(best.split()[:2])
            good = [b2] + [g for g in good if g != b2]
        if good:
            out[cls] = good
    return out


def _boxed_plan(plan):
    """12-01 self-test names the wall: a copy of the plan whose WALL tiles carry their source wall box id as a 10th row
    field (flag 'w' -> 'w|e0_b37'; the loader's strtok(row, '|') still reads the flag as f[8], the box is f[9])"""
    rooms = []
    for r in plan["rooms"]:
        tiles = []
        for t in r["tiles"]:
            if t.get("flag") == "w" and t.get("box"):
                t = dict(t, flag="w|" + re.sub(r"[^A-Za-z0-9_]", "_", str(t["box"])))
            tiles.append(t)
        rooms.append(dict(r, tiles=tiles))
    return dict(plan, rooms=rooms)


def _room_doors(proj):
    """12-01 room spawns: which doors must be bought to reach each room from the start -> {room id: [door ids]}
    ([] = start area; rooms missing = unreachable). 0-1 BFS (fewest doors) over: rooms of one level whose boxes touch
    along an edge no wall closes (free), door 'opens' pairs (that door), pads (free, or their door)."""
    import spawn_placer as SP
    rooms = proj["rooms"]
    walls = proj.get("walls", [])
    by_id = {r["id"]: r for r in rooms}
    edges = {r["id"]: [] for r in rooms}
    door_pair = {}
    door_ids = set(d["id"] for d in proj.get("doors", []))
    for d in proj.get("doors", []):
        o = [x for x in d.get("opens", []) if x in by_id]
        if len(o) >= 2 and o[0] != o[1]:
            door_pair.setdefault(frozenset(o[:2]), d["id"])
            edges[o[0]].append((o[1], d["id"]))
            edges[o[1]].append((o[0], d["id"]))
    for i, ra in enumerate(rooms):
        for rb in rooms[i + 1:]:
            if ra.get("level", 0) != rb.get("level", 0) or frozenset((ra["id"], rb["id"])) in door_pair:
                continue
            t = _touch(ra["bounds"], rb["bounds"], gap=8.0)
            if not t:
                continue
            ax, coord, lo, hi = t
            fz = float(ra["bounds"].get("floor_z", 0.0))
            near = SP._walls_near(walls, {"x0": min(ra["bounds"]["x0"], rb["bounds"]["x0"]),
                                          "x1": max(ra["bounds"]["x1"], rb["bounds"]["x1"]),
                                          "y0": min(ra["bounds"]["y0"], rb["bounds"]["y0"]),
                                          "y1": max(ra["bounds"]["y1"], rb["bounds"]["y1"])}, fz, 64.0)
            n = max(1, int((hi - lo) / 32.0))
            pts = [(coord, lo + (hi - lo) * k / n) if ax == 0 else (lo + (hi - lo) * k / n, coord) for k in range(n + 1)]
            # 12-01 Kino / Origins: a door's own slab (wall purpose 'door', targetname = door id) closes the border
            # only until that door is bought - the border is a door link, not a wall (Origins r190 sat behind
            # door_new32's slab while the door's 'opens' named its neighbours r191 / r203: never reachable)
            solid = [w for w in near if w.get("purpose") != "door"]
            slabs = [w for w in near if w.get("purpose") == "door" and w.get("targetname") in door_ids]
            via = None
            for x, y in pts:
                if any(SP._wall_dist(w, x, y) <= 24.0 for w in solid):
                    continue
                hit = [w["targetname"] for w in slabs if SP._wall_dist(w, x, y) <= 24.0]
                if not hit:
                    via = ""
                    break
                via = via or hit[0]
            if via is not None:
                edges[ra["id"]].append((rb["id"], via or None))
                edges[rb["id"]].append((ra["id"], via or None))
    for pd in proj.get("pads", []):
        ra = M.room_at(rooms, pd["a"][0], pd["a"][1])
        rb = M.room_at(rooms, pd["b"][0], pd["b"][1])
        if ra and rb and ra != rb:
            dr = pd.get("door") or None
            edges[ra].append((rb, dr))
            edges[rb].append((ra, dr))
    a3 = proj["anchor_bo3"]
    so = proj.get("import", {}).get("start_offset") or [0.0, 0.0]
    start = M.room_at(rooms, a3[0] + so[0], a3[1] + so[1]) or M.nearest_room(rooms, a3[0], a3[1])
    if not start:
        return {}
    best = {start: []}
    dq = [start]
    import collections
    dq = collections.deque(dq)
    while dq:
        u = dq.popleft()
        for v, dr in edges[u]:
            need = best[u] + ([dr] if dr and dr not in best[u] else [])
            if v not in best or len(need) < len(best[v]):
                best[v] = need
                if len(need) == len(best[u]):
                    dq.appendleft(v)
                else:
                    dq.append(v)
    return best


def start_on_map(proj):
    """12-01: import.start_on_map (project option). Default: on for start-room packs (import.startroom), off for the
    rest (they keep the old far rule after the start move)."""
    imp = proj.get("import", {})
    if "start_on_map" in imp:
        return bool(imp["start_on_map"])
    return "startroom" in imp


def _runtime_coordinate_transform(proj):
    """Return the project's canonical source -> host transform for generated import packs."""
    return M._project_coordinate_transform(proj)


def _runtime_local_point(proj, point):
    """Source point as a scaled local offset; generated GSC applies live yaw and host anchor once."""
    return _runtime_coordinate_transform(proj).transform_runtime_relative(point)


def _runtime_default_anchor(proj):
    """Host anchor plus configured offset. A geo_<key>_anchor dvar overrides this final world-space point."""
    transform = _runtime_coordinate_transform(proj)
    return transform.transform_point(transform.source_origin)


def _runtime_transform_contract(proj):
    """Serializable contract documenting build-time scale and runtime anchor/yaw behavior."""
    transform = _runtime_coordinate_transform(proj)
    contract = transform.to_dict()
    contract.update({
        "runtime_anchor_source": "geo_%s_anchor" % proj["map"],
        "runtime_yaw_source": "geo_%s_yaw" % proj["map"],
        "default_runtime_anchor": list(_runtime_default_anchor(proj)),
        "offset_encoding": "source_origin_relative_scaled; runtime yaw deferred",
        "runtime_anchor_override_is_final_world_point": True,
        "runtime_alignment_verified": False,
        "shared_by": ["visual collision tiles", "doors", "spawns", "navigation", "props", "gameplay entities"],
    })
    return contract


def player_spawn_rows(proj, max_rows=24):
    """12-01: proj["player_spawns"] -> rows "dx,dy,dz,yaw" from anchor_bo3 (the loader turns them with the layout like
    the tiles). Spawns outside every kept room are left out; none -> [] (the loader falls back to the old start)."""
    rooms = proj.get("rooms", [])
    out = []
    for p in proj.get("player_spawns", []):
        pos = p.get("pos") or []
        if len(pos) < 3:
            continue
        if rooms and not any(r["bounds"]["x0"] - 8 <= pos[0] <= r["bounds"]["x1"] + 8 and
                             r["bounds"]["y0"] - 8 <= pos[1] <= r["bounds"]["y1"] + 8 for r in rooms):
            continue
        rel = _runtime_local_point(proj, pos)
        out.append("%.1f,%.1f,%.1f,%g" % (*rel, float(p.get("yaw", 0) or 0)))
        if len(out) >= max_rows:
            break
    return out


def zspawn_rows(proj, per_room=ZSP_PER_ROOM, max_rows=ZSP_MAX, log=print):
    """12-01 room spawns for gp_<key>_zsp(): per reachable room up to per_room spawns -> (rows "dx,dy,dz,v,doors",
    report). Spawns checked against the host navmesh (spawn_placer / nav_survey data): on it -> kept at the navmesh
    height (v 1), surveyed and off it -> dropped; rooms short of per_room get spawn_placer's door-side spots; where
    no navmesh data exists the project spawns are kept unverified (v 0, checked again in game)."""
    import spawn_placer as SP
    import nav_survey as NS
    quiet = (lambda *a, **k: None)
    a3 = proj["anchor_bo3"]
    need = _room_doors(proj)
    try:
        nm = NS.load_navmap(proj["bo7map"], quiet)
    except Exception:  # noqa: BLE001
        nm = None
    have_nav = bool(nm and nm.nav)
    arena = proj.get("import", {}).get("arena") or {}
    arr = float(arena.get("radius", 0) or 0) - 150.0
    ac = arena.get("center") or [0.0, 0.0]
    per = {}
    st = {"on": 0, "off": 0, "unknown": 0, "placer": 0, "unreachable": 0, "arena": 0}

    def add(rid, x, y, z, v, sid):
        if rid not in need:
            st["unreachable"] += 1
            return
        if arena and arr > 0:
            p7 = M.to_bo7(proj, x, y, z)
            if math.hypot(p7[0] - ac[0], p7[1] - ac[1]) > arr:
                st["arena"] += 1
                return
        lst = per.setdefault(rid, [])
        if any(math.hypot(x - q[0], y - q[1]) < 96 for q in lst):
            return
        lst.append((x, y, z, v, sid))

    unver = []
    for z in proj.get("zombie_spawns", []):
        p = z["pos"]
        rid = z.get("room") or M.room_at(proj["rooms"], p[0], p[1])
        if not have_nav:
            unver.append((rid, p))
            continue
        p7 = M.to_bo7(proj, p[0], p[1], p[2] if len(p) > 2 else a3[2])
        n = SP._nearest_nav(nm, p7[0], p7[1], p7[2], 96.0, 300.0)
        if n:
            st["on"] += 1
            add(rid, p[0], p[1], M.from_bo7(proj, n[0], n[1], n[2])[2], 1, z.get("id"))
        elif SP._surveyed(nm, p7[0], p7[1], 96.0):
            st["off"] += 1
        else:
            st["unknown"] += 1
            unver.append((rid, p))
    if have_nav and any(len(per.get(r["id"], [])) < per_room for r in proj["rooms"] if r["id"] in need):
        try:
            res = SP.place(proj, per_room=per_room, dry_run=True, log=quiet, count_off_nav=False)
            for o in res.get("added", []):
                if len(per.get(o["room"], [])) >= per_room:
                    continue
                st["placer"] += 1
                add(o["room"], o["pos"][0], o["pos"][1], o["pos"][2], 1, o["id"])
        except Exception as ex:  # noqa: BLE001
            log("  zspawn: spawn_placer failed (%s) - project spawns only" % ex)
    for rid, p in unver:      # no navmesh data here: the project's own spawns, unverified (the game checks them)
        if len([q for q in per.get(rid, []) if q[3] == 1]) == 0 and len(per.get(rid, [])) < per_room:
            add(rid, p[0], p[1], p[2] if len(p) > 2 else a3[2], 0, None)
    rows = []
    # round-robin over rooms so the cap keeps every room's first spawns
    lists = [(rid, sorted(v, key=lambda q: -q[3])[:per_room]) for rid, v in sorted(per.items())]
    k = 0
    while len(rows) < max_rows and any(k < len(v) for _r, v in lists):
        for rid, v in lists:
            if k < len(v) and len(rows) < max_rows:
                x, y, z, vv, _sid = v[k]
                rel = _runtime_local_point(proj, (x, y, z))
                rows.append("%.0f,%.0f,%.0f,%d,%s" % (*rel, vv,
                                                     "+".join(re.sub(r"[,+ |\"]", "_", str(d)) for d in need[rid]) or "-"))
        k += 1
    rep = dict(st, rows=len(rows), rooms=len(per), rooms_total=len(proj["rooms"]),
               verified=sum(1 for r in rows if r.split(",")[3] == "1"), navdata=have_nav,
               start_rooms=sum(1 for rid in per if not need[rid]))
    log("  zspawn: %d room spawns in %d of %d rooms (%d on host navmesh, %d unverified; %d start-area rooms) - project "
        "spawns on navmesh %d, off %d, unknown %d, spawn_placer added %d, unreachable %d, outside arena %d%s" % (
            rep["rows"], rep["rooms"], rep["rooms_total"], rep["verified"], rep["rows"] - rep["verified"],
            rep["start_rooms"], st["on"], st["off"], st["unknown"], st["placer"], st["unreachable"], st["arena"],
            "" if have_nav else " (NO navmesh data for %s: all unverified)" % proj["bo7map"]))
    return rows, rep


def _clear_replace_gate(gate, key, proj, log=print):
    """clear/replace (tools/map_clear_replace.py, Muse 12-01, merge d2): when the project carries a "clear_replace"
    section (proj["import"]["clear_replace"], written by map_clear_replace.py apply-to-project), append the clear
    function and call it from the pack gate right after the machines log line (inside the props-spawn-once block).
    map_clear_replace stays a PLANNER: the in-game delete runs only with dvar bw_clear_replace "1" (default off),
    only on script_model entities, and refuses referenced (targetname / script_noteworthy) and stock-owned entities
    (gsc_block raises on them). No section, or the module missing -> the build is byte-identical."""
    sec = (proj.get("import") or {}).get("clear_replace") or proj.get("clear_replace")
    if not sec:
        return gate
    try:
        import map_clear_replace as _CR
    except Exception as e:  # noqa: BLE001
        log("  clear/replace skipped (module missing: %s)" % e)
        return gate
    plan = {"host": proj.get("bo7map"), "title": proj.get("bo7_title") or proj.get("bo7map"),
            "mode": sec.get("mode", "standard"), "key": key,
            "erase": sec.get("erase", []), "replace": sec.get("replace", [])}
    block = _CR.gsc_block(key, plan)
    call = _CR.clear_gate_call(key)
    anchor = ('        gp_%s_log("machines", "" + level.gp_%s_ip_rows.size + " machines (perks / box / '
              'Pack-a-Punch / wall-buys), " + level.gp_%s_ip_nm + " models");') % (key, key, key)
    if gate.count(anchor) != 1:
        raise SystemExit("loader template changed (machines log line) - update map_import.py _clear_replace_gate")
    log("  clear/replace: %d erase / %d replace row(s) (in game only with dvar bw_clear_replace 1)" % (
        len(plan["erase"]), len(plan["replace"])))
    return gate.replace(anchor, anchor + "\n" + call) + "\n" + block


def gen_import_gsc(proj, plan, max_props):
    key = proj["map"]
    a3 = proj["anchor_bo3"]
    project_transform = _runtime_coordinate_transform(proj)
    # The geo loader stores source-origin-relative, scaled offsets. Its GSC
    # applies the live yaw and host anchor, so those values must stay zero here
    # to prevent a second rotation or translation.
    plan["coordinate_transform"] = MapCoordinateTransform(
        source_origin=project_transform.source_origin,
        host_anchor=(0.0, 0.0, 0.0), position_offset=(0.0, 0.0, 0.0),
        yaw_degrees=0.0, unit_scale=project_transform.unit_scale,
        source_unit=project_transform.source_unit, target_unit=project_transform.target_unit,
        source_frame=project_transform.source_frame,
        target_frame="BO7_dynamic_host_anchor_relative_unverified",
    ).to_dict()
    s = geo.gen_loader_gsc(key, _boxed_plan(plan), proj["bo7map"], snap=True)
    # GSC owns the dynamic yaw; use the project's saved yaw as its default and
    # keep an explicit runtime dvar override available for host alignment.
    yaw_default = "%g" % float(project_transform.yaw_degrees)
    yaw_read = 'getdvar(@"geo_%s_yaw", "0")' % key
    yaw_replacement = 'getdvar(@"geo_%s_yaw", "%s")' % (key, yaw_default)
    if yaw_read not in s:
        raise SystemExit("loader template changed (yaw line) - update map_import.py")
    s = s.replace(yaw_read, yaw_replacement)
    # 12-01: the wall box id (row field 9) on every wall tile entity (gp_box), for the self-test texts
    fl = '    level.gp_%s_m.gp_flag = level.gp_%s_f[8];\n' % (key, key)
    if s.count(fl) != 1:
        raise SystemExit("loader template changed (gp_flag line) - update map_import.py")
    s = s.replace(fl, fl + '    if (level.gp_%s_f.size > 9)\n    {\n        level.gp_%s_m.gp_box = level.gp_%s_f[9];\n    }\n'
                  % (key, key, key))
    # stream radius: the project's (600 like the Harvest pack; the loader's 1500 kept every room near the start loaded
    # and left nothing to evict - 11-30 self-test v4: the door room waited forever)
    rad = stream_radius(proj)
    if rad != 1500:
        for old, new in (('getdvarint(@"geo_%s_radius", 1500);' % key, 'getdvarint(@"geo_%s_radius", %d);' % (key, rad)),
                         ('        level.gp_%s_rad = 1500;\n' % key, '        level.gp_%s_rad = %d;\n' % (key, rad))):
            if s.count(old) != 1:
                raise SystemExit("loader template changed (radius) - update map_import.py")
            s = s.replace(old, new)
    L = "level.gp_%s" % key
    old = '        %s_want = getdvarint(@"geo_%s", int("0"));\n' % (L, key)
    if s.count(old) != 1:
        raise SystemExit("loader template changed (want line) - update map_import.py")
    s = s.replace(old, "        gp_%s_ip_gate();\n" % key)
    a7 = " ".join("%d" % round(v) for v in _runtime_default_anchor(proj))
    olda = '    %s_a = getdvar(@"geo_%s_anchor", "");\n' % (L, key)
    if s.count(olda) != 1:
        raise SystemExit("loader template changed (anchor line) - update map_import.py")
    s = s.replace(olda, olda + '    if (!isdefined(%s_a) || %s_a == "")\n    {\n        %s_a = "%s";\n    }\n' % (L, L, L, a7))
    # census: a source brush an earlier self-test switched to (shared store key <key>_src_<class>) wins; else (12-01)
    # the census brushes tools/wall_piece_check.py PROVED to block on this host (data/wall_sources/<bo7map>.json),
    # baked in here. Either one also narrows the class's round-robin list (geo_<key>_rr) to the proven brush(es).
    cd = '    level.gp_%s_census_done = int("1");\n' % key
    if s.count(cd) != 1:
        raise SystemExit("loader template changed (census_done) - update map_import.py")
    ws = wall_sources(proj["bo7map"])
    pick = ['    nengine_store_load("geo_imp_cfg", "settings");\n']
    nbaked = 0
    for cls in sorted(set(t["cls"] for r in plan["rooms"] for t in r["tiles"] if not t["cls"].startswith("m:"))):
        baked = ";".join(ws.get(cls, [])[:8])
        nbaked += 1 if baked else 0
        pick.append('    %(L)s_pc = "%(c)s";\n    %(L)s_pv = nengine_store_get("geo_imp_cfg", "%(k)s_src_%(c)s");\n'
                    '    %(L)s_pb = "%(b)s";\n    gp_%(k)s_src_pref();\n' % {"L": L, "k": key, "c": cls, "b": baked})
    if nbaked:
        print("  wall sources: %d class(es) get a proven-blocking source baked in (data/wall_sources/%s.json)"
              % (nbaked, proj["bo7map"]))
    s = s.replace(cd, cd + "".join(pick))
    rows = []
    for p in proj["props"]:
        if not p.get("bo7_model") or len(rows) >= max_props:
            continue
        rel = _runtime_local_point(proj, p["pos"])
        rows.append('    r[r.size] = "%s,%.1f,%.1f,%.1f,%g,%g";' % (M.prop_stand_in(proj, p), *rel,
                                                                 p.get("yaw", 0), p.get("scale", 1.0)))
    ext = 0.0
    for r in proj["rooms"]:
        b = r["bounds"]
        for x in (b["x0"], b["x1"]):
            for y in (b["y0"], b["y1"]):
                rel = _runtime_local_point(proj, (x, y, b.get("floor_z", project_transform.source_origin[2])))
                ext = max(ext, math.hypot(rel[0], rel[1]))
    pads = []
    for pd in proj.get("pads", []):
        a_rel = _runtime_local_point(proj, pd["a"])
        b_rel = _runtime_local_point(proj, pd["b"])
        coords = (*a_rel, *b_rel)
        pads.append('    r[r.size] = "%s,%s";' % (",".join("%.1f" % v for v in coords), pd.get("door") or "-"))
    slab_room = {}
    for ri, r in enumerate(plan["rooms"]):
        for t in r["tiles"]:
            if t["flag"].startswith("d:"):
                slab_room.setdefault(t["flag"][2:], {}).setdefault(ri, 0)
                slab_room[t["flag"][2:]][ri] += 1
    # door rows: id, x, y, z, price, slab room, pass axis (12-01 doorway check: 1 = through it along y, i.e. the
    # trigger is thinner in y; 0 = along x)
    doors = []
    for d in proj.get("doors", []):
        rel = _runtime_local_point(proj, d["trigger"]["center"])
        doors.append('    r[r.size] = "%s,%.1f,%.1f,%.1f,%d,%d,%d";' % (
            d["id"], *rel, int(d["price"]),
            max(slab_room[d["id"]], key=slab_room[d["id"]].get) if d["id"] in slab_room else -1,
            1 if (d["trigger"].get("half") or [1, 1])[1] < (d["trigger"].get("half") or [1, 1])[0] else 0))
    nos = [d["id"] for d in proj.get("doors", []) if d["id"] not in slab_room]
    if nos:
        print("  WARNING doors without slab tiles (nothing blocks them before they are bought): " + ", ".join(nos))
    mach = ['    r[r.size] = "%s";' % m for m in machine_rows(proj)]
    conn_rows, _conn_rep = connection_rows(proj)   # (rows, report): overflow past max_gaps is logged there
    conn = ['    r[r.size] = "%s";' % c for c in conn_rows]
    gate = GATE.replace("@PADROWS@", "\n".join(pads)).replace("@DOORROWS@", "\n".join(doors))
    gate = gate.replace("@CONNROWS@", "\n".join(conn))
    zrows, _zrep = zspawn_rows(proj)
    gate = gate.replace("@ZSPROWS@", "\n".join('    r[r.size] = "%s";' % z for z in zrows))
    so = proj.get("import", {}).get("start_offset") or [0.0, 0.0]
    start_rel = _runtime_local_point(proj, [project_transform.source_origin[0] + float(so[0]),
                                           project_transform.source_origin[1] + float(so[1]),
                                           project_transform.source_origin[2]])
    gate = gate.replace("@SPAWNX@", "%.1f" % start_rel[0]).replace("@SPAWNY@", "%.1f" % start_rel[1])
    # 12-01 START ON MAP: the project's player spawns (BO3 info_player_start points) + option import.start_on_map
    # (default on for start-room packs: after the start move a player is only moved again on a new life or a fall)
    # (other packs keep the cleared start offset clear_start() picked away from prop clutter)
    gate = gate.replace("@PSROWS@", "\n".join('    r[r.size] = "%s";' % r for r in player_spawn_rows(proj))
                        if start_on_map(proj) else "")
    gate = gate.replace("@SOM@", "1" if start_on_map(proj) else "0")
    gate = gate.replace("@MACHROWS@", "\n".join(mach)).replace("@BOXW@", " ".join(box_weapons(key)))
    gate = gate.replace("@BOXWW@", box_ww_gsc(key))   # 12-01 BO6 wonder weapon roll (data/box_wonder_weapons.json)
    mz_calls, mz_blocks, mz_usings = mood_zs_gsc(key)      # 12-01 final wire: per-map mood + zombie settings
    gate = gate.replace("@MOODZS@", mz_calls) + mz_blocks
    gate = gate.replace("@PROPROWS@", "\n".join(rows)).replace("@KEY@", key).replace("@ANCHOR@", a7) \
        .replace("@TELER@", "%d" % int(ext + 1500))
    gate = _clear_replace_gate(gate, key, proj)
    # tour safe landing: arena (Survival) builds never fall back to the raw room middle; the arena centre is logged
    arena = proj.get("import", {}).get("arena") or {}
    ac = arena.get("center") or [0.0, 0.0]
    if arena and proj.get("pads"):
        rr = float(arena.get("radius", 0) or 0) - 150.0
        for i, pd in enumerate(proj["pads"]):
            host_points = [M.to_bo7(proj, *pd[e]) for e in ("a", "b")]
            ds = [math.hypot(point[0] - ac[0], point[1] - ac[1]) for point in host_points]
            print("  survival pad %d: A %d, B %d from the arena centre -> %s" % (
                i + 1, ds[0], ds[1], "DISABLED in game" if max(ds) > rr else "kept"))
    gate = gate.replace("@ARENA@", "1" if arena else "0").replace("@ARX@", "%.1f" % ac[0]) \
        .replace("@ARY@", "%.1f" % ac[1]).replace("@ARR@", "%d" % int(arena.get("radius", 0) or 0))
    head = ("// zm_blackwing_import_%s.gsc (GENERATED by blackwing_bo7_prototype/tools/map_import.py - do not hand edit)\n"
            "// IMPORTED MAP %s from %s on %s: invisible collision walls (BO7 brush clones) + %d BO7 stand-in props.\n"
            "// OFF unless dvar geo_%s 1 or kronos\\geo_%s_cfg\\settings.json values.run = 1.\n"
            % (key, proj["title"], os.path.basename(proj.get("import", {}).get("source", "?")), proj["bo7map"],
               len(rows), key, key))
    cut = s.index("\ngp_%s_rows_1()\n{" % key) + 1
    have = set(l.strip() for l in s.splitlines() if l.startswith("#using"))
    extra = list(dict.fromkeys(u for u in play_usings() + mz_usings if u not in have))
    if extra:
        first = s.index("#using")
        s = s[:first] + "\n".join(extra) + "\n" + s[first:]
        cut = s.index("\ngp_%s_rows_1()\n{" % key) + 1
    text = head + s[:cut] + gate.lstrip("\n") + "\n" + s[cut:]
    # 12-01 claude-remove-hide: the Map Maker's Remove / Hide panel (project "remove_hide"; off / missing = unchanged)
    import map_remove_hide as _RH
    text = _RH.import_gate(text, key, proj)
    # 12-03 relic portals + trial places (project "relic_spots"; none = unchanged)
    import map_relic_spots as _RS
    text = _RS.import_gate(text, key, proj)
    return text, len(rows)


def mood_zs_gsc(key, log=print):
    """12-01 final wire: the per-map MOOD (tools/map_mood.py) + ZOMBIE settings (tools/map_zombie_settings.py) GSC of a
    pack -> (tick calls, function blocks, ['#using ...;']). Called from the pack tick (gp_<key>_ip_gate) just BEFORE
    'if (level.gp_<key>_want != 1)', as the module docs describe. Zombie settings: proven ones only (proven_only=True;
    the spawn-delay hook + specials dvar are left out). Function names: gp_<key>_mood, gp_<key>_zset (gp_<key>_zs is
    the stuck-zombie rescue thread). A map with no preset / settings, or a key the modules would rename, gets nothing."""
    calls, blocks, us = "", "", []
    try:
        import map_mood
        import map_zombie_settings as MZS
    except Exception as e:  # noqa: BLE001
        log("  mood / zombie settings skipped (modules missing: %s)" % e)
        return calls, blocks, us
    if map_mood.safe_key(key) != key:
        log("  mood / zombie settings skipped: key %s is not GSC-safe" % key)
        return calls, blocks, us
    try:
        pre = map_mood.preset_for_map(key)
        if pre:
            blocks += "\n" + map_mood.gsc_for(pre, key)
            calls += "    gp_%s_mood(level.gp_%s_want);\n" % (key, key)
            us += ["#using %s;" % u for u in map_mood.gsc_usings(pre)]
    except Exception as e:  # noqa: BLE001
        log("  mood skipped: %s" % e)
    try:
        if MZS.settings_for(key) is not None:
            blocks += "\n" + MZS.gsc_for(key, proven_only=True)
            calls += "    gp_%s_zset(level.gp_%s_want);\n" % (key, key)
            us += ["#using %s;" % u for u in MZS.gsc_usings(key)]
    except Exception as e:  # noqa: BLE001
        log("  zombie settings skipped: %s" % e)
    return calls, blocks, us


def _play_mod():
    try:
        import bo3_map_to_bo7 as B
        return B
    except Exception:  # noqa: BLE001
        return None


def box_weapons(key=None):
    B = _play_mod()
    if B and key and hasattr(B, "box_weapons_for"):   # 12-01: per map (no Dead Ops wonder guns where the BO6 roll runs)
        return B.box_weapons_for(key)
    return list(B.BOX_WEAPONS) if B else ["sat_ar_eagle", "sat_sm_otter", "sat_sh_husky", "sat_pi_timir"]


def box_ww_gsc(key):
    """12-01 box branch GSC: the map's rare BO6 wonder weapon (data/box_wonder_weapons.json, matched in game against
    the pack key + the start-room variant), '' when bo3_map_to_bo7 is not importable"""
    B = _play_mod()
    return B.box_ww_gsc_runtime("gp_" + key, key) if B and hasattr(B, "box_ww_gsc_runtime") else ""


_MACH_WARNED = {}
_PAP_CACHE = {}


def build_pap(proj, warn=print):
    """BUYFIX 12-01: a project without a Pack-a-Punch gets one at BUILD time (the project file is not changed):
    map_buyables.auto_place(project, ['pap'], dry_run=True) picks the spot. -> [buy record] (empty when the project
    has its own PaP or no spot was found). Cached per project so every machine_rows() call agrees."""
    if any(str(b.get("kind", "")).lower() == "pap" for b in proj.get("buys", [])):
        return []
    key = (proj.get("map") or proj.get("title") or "?", len(proj.get("buys", [])), len(proj.get("perks", [])),
           len(proj.get("rooms", [])))
    if key not in _PAP_CACHE:
        rec = None
        try:
            import map_buyables as MB
            res = MB.auto_place(proj, ["pap"], dry_run=True)
            pr = [p for p in res["proposals"] if p.get("key") == "pap"]
            if pr:
                rec = {k: v for k, v in pr[0].items() if k != "key"}
                rec["id"] = "build_pap"
                warn("  BUILD PaP: %s had no Pack-a-Punch; added one at %s (room %s, yaw %g; %d rooms - after the room "
                     "fit the spot is chosen again, the LAST line is the one built) - %s" % (
                    key[0], rec["pos"], rec.get("room"), float(rec.get("yaw", 0)), key[3], rec.get("why", "")))
            else:
                warn("  WARNING BUILD PaP: %s has no Pack-a-Punch and auto_place found no spot (%s)" % (
                    key[0], res["skipped"]))
        except Exception as ex:  # noqa: BLE001
            warn("  WARNING BUILD PaP: %s has no Pack-a-Punch; auto_place failed: %s" % (key[0], ex))
        _PAP_CACHE[key] = rec
    return [_PAP_CACHE[key]] if _PAP_CACHE[key] else []


def machine_rows(proj):
    """project perks + buys -> "kind,what,cost,dx,dy,dz,yaw,model,label" rows (offsets from the BO3 anchor), the
    same use points the Harvest play layer makes (bo3_map_to_bo7.py): perk = Blackwing perk shop number, wall-buy =
    BO7 gun for the BO3 name, box = random BO7 gun, pap = BO7 Pack-a-Punch"""
    B = _play_mod()
    pn = B.perk_names() if B else {}
    a3 = proj["anchor_bo3"]
    out = []

    def clean(t):
        return re.sub(r"[,|\"]", " ", str(t or "")).strip() or "-"

    def off(p):
        return "%.1f,%.1f,%.1f" % _runtime_local_point(proj, p)
    warned = _MACH_WARNED.setdefault(proj.get("map") or proj.get("title") or "?", set())

    def warn(t):
        if t not in warned:      # machine_rows runs several times per build: say each thing once
            warned.add(t)
            print(t)
    truth = _bo3_machines(proj)
    for pk in proj.get("perks", []):
        pk = dict(pk, **{k: v for k, v in truth.get(re.sub(r"[^a-z]", "_", str(pk.get("perk") or "").lower()), {}).items()
                         if k in ("price", "facing", "glow", "fx", "bo7_model", "hint", "sound", "random", "pool")})
        nm = pk.get("name") or pk.get("perk") or "perk"
        # 12-01 claude-perk-machines (tools\perk_machine_maker.pyw): a RANDOM perk machine (Wunderfizz style) sells
        # "rnd" + a shop-number pool (field 12: "all" or "3|17|42"); "hint" = the machine's hint name; "sound" = a BO7
        # alias played at the machine after a buy (field 13). Rows without these keep the 12-field form.
        rnd = bool(pk.get("random")) or str(pk.get("perk") or "").lower() in ("random", "wunderfizz", "random_perk")
        if rnd:
            pool = []
            for pid in (pk.get("pool") if isinstance(pk.get("pool"), list) else []):
                i = None
                if B and hasattr(B, "resolve_perk"):
                    i, how = B.resolve_perk(str(pid), str(pid), pn, warn=warn)
                    i = None if how == "FALLBACK" else i
                if i is None:
                    warn("  WARNING random machine %s: pool perk %r unknown - left out" % (pk.get("id"), pid))
                elif i not in pool:
                    pool.append(i)
            tail = "%s,%s" % ("|".join(str(i) for i in pool[:60]) if pool else "all",
                              re.sub(r"[^A-Za-z0-9_]", "", str(pk.get("sound") or "")) or "-")
            model = pk.get("bo7_model") or MACHINE_LOOK.get("random", "t10_zm_machine_a_mod")
            if len([o for o in out if o.split(",")[7] != "-"]) >= MACHINE_MODELS:
                model = "-"
            out.append("perk,rnd,%d,%s,%g,%s,%s,%s,%s" % (int(pk.get("price") or 0), off(pk["pos"]), _mach_yaw(pk, model),
                                                         clean(model), clean(pk.get("hint") or nm),
                                                         _mach_extra(pk, model, proj, a3), tail))
            continue
        if B and hasattr(B, "resolve_perk"):
            # BUYFIX 12-01: shop name, else perks.json id, else Thanksgiving/village name, else explicit fallback
            idx, how = B.resolve_perk(nm, pk.get("perk"), pn, warn=warn)
            if how in ("id", "village"):
                warn("  perk %s %r -> shop #%d (by %s)" % (pk.get("id"), nm, idx, how))
        else:
            n = re.sub(r"[^a-z]", "", nm.lower())
            idx = pn.get(n, zlib.crc32(n.encode()) % 215)
            warn("  WARNING bo3_map_to_bo7 not importable: perk %r -> crc shop #%d (may be wrong)" % (nm, idx))
        model = pk.get("bo7_model") or _perk_look(pk.get("perk") or nm) or MACHINE_LOOK["perk"]
        if len([o for o in out if o.split(",")[7] != "-"]) >= MACHINE_MODELS:
            model = "-"
        # 12-01: cost = BO3 price (0 = the Blackwing shop price); + outline colour, fx, room floor dz (fields 9-11)
        snd = re.sub(r"[^A-Za-z0-9_]", "", str(pk.get("sound") or ""))
        out.append("perk,%d,%d,%s,%g,%s,%s,%s%s" % (idx, int(pk.get("price") or 0), off(pk["pos"]), _mach_yaw(pk, model),
                                                     clean(model), clean(pk.get("hint") or nm),
                                                     _mach_extra(pk, model, proj, a3), (",-," + snd) if snd else ""))
    for b in list(proj.get("buys", [])) + build_pap(proj, warn):
        k = {"mystery box": "box", "wall-buy": "wallbuy", "pap": "pap", "box": "box", "wallbuy": "wallbuy"}.get(b.get("kind"))
        if not k:
            continue
        if k in ("box", "pap"):
            b = dict(b, **{kk: v for kk, v in (truth.get(b.get("kind")) or truth.get(k) or {}).items()
                           if kk in ("price", "facing", "glow", "fx", "bo7_model")})
        if k == "wallbuy":
            w, c = (B.weapon_for(str(b.get("what", ""))) if B else ("sat_ar_eagle", 1200))
            # 12-01 claude-mus-gameplay: an explicit BO7 gun (weapon pack mapping) + menu name win over the regex table
            w = b.get("bo7_weapon") or w
            what, cost = w, int(b.get("price") or c)
            label = b.get("label") or "%s (%s)" % (w, b.get("what", ""))
        elif k == "box":
            what, cost, label = "random", int(b.get("price") or MACHINE_COST["box"]), "Mystery Box"
        else:
            what, cost, label = "pap", int(b.get("price") or MACHINE_COST["pap"]), "Pack-a-Punch"
        model = b.get("bo7_model") or MACHINE_LOOK.get(k) or MACHINE_MARK[k]
        if k == "wallbuy" or len([o for o in out if o.split(",")[7] != "-"]) >= MACHINE_MODELS:
            model = "-"     # a use point needs no entity; wall-buys show their hint when you walk up
        out.append("%s,%s,%d,%s,%g,%s,%s,%s" % (k, clean(what), cost, off(b["pos"]), _mach_yaw(b, model), clean(model),
                                                clean(label), _mach_extra(b, model, proj, a3, k)))
    return out


_PERK_LOOKS = None


def _bo3_machines(proj):
    """12-01: the "machines" table of the start room's BO3 truth file (proj import.startroom.bo3.file, written by
    tools\\startroom\\make_startroom.py apply_bo3): perk id / "mystery box" / "pap" -> price, facing, glow, bo7_model"""
    fp = (((proj.get("import") or {}).get("startroom") or {}).get("bo3") or {}).get("file")
    if not fp or not os.path.isfile(fp):
        return {}
    try:
        with open(fp, encoding="utf-8") as f:
            t = json.load(f).get("machines") or {}
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in t.items() if isinstance(v, dict)}


def _perk_look(perk_id):
    """BO6 machine model for a perk id from data\\prop_match\\lookalike_gameplay.json (the '_on' = lit model), or None"""
    global _PERK_LOOKS
    if _PERK_LOOKS is None:
        _PERK_LOOKS = {}
        try:
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "prop_match",
                                   "lookalike_gameplay.json"), encoding="utf-8") as f:
                pm = json.load(f)["gameplay_landmarks"]["perk_machine"]["perks"]
            _PERK_LOOKS = {k: v.get("bo7_model_on") or v.get("bo7_model") for k, v in pm.items()}
        except Exception:  # noqa: BLE001
            pass
    return _PERK_LOOKS.get(re.sub(r"[^a-z]", "_", str(perk_id or "").lower()))


def _mach_yaw(rec, model):
    """model yaw in the layout frame (the loader adds the layout turn geo_<key>_yaw): facing - the model's front"""
    if rec.get("facing") is not None:
        facing = float(rec["facing"])
    else:
        facing = float(rec.get("yaw", 0) or 0) + 90.0
    return round((facing - MACHINE_FRONT.get(model, 0.0)) % 360.0, 1)


def _mach_extra(rec, model, proj, a3, kind="perk"):
    """fields 9-11: outline colour (- = none), fx (- = none), room floor dz from the anchor (the machine snaps to the
    host ground like the tiles: ground + (dz - room floor dz))"""
    col = str(rec.get("glow") or "-").lower()
    if col not in OUTLINE_COLOURS:
        col = "-"
    # fx: keyword the loader knows ("paplight" = BO7 field-trap lights orange + green = yellow, as blackwater_lake's PaP)
    fx = rec.get("fx") or ("paplight" if kind == "pap" and model != "-" else "-")
    rfz = rec["pos"][2]
    for r in proj.get("rooms", []):
        if r.get("id") == rec.get("room"):
            rfz = float((r.get("bounds") or {}).get("floor_z", rfz))
            break
    floor_offset = _runtime_local_point(proj, (proj["anchor_bo3"][0], proj["anchor_bo3"][1], rfz))[2]
    return "%s,%s,%.1f" % (col, re.sub(r"[^a-z0-9_]", "", str(fx).lower()) or "-", floor_offset)


def connection_rows(proj, max_gaps=300, log=print):
    """tour doorway checks: every buyable door (trigger centre, the rooms it opens) and every open connection (two
    rooms of one level whose boxes touch: middle of the shared edge, at room a's floor) -> (rows for @CONNROWS@,
    report). The GSC tour table keeps at most max_gaps gap rows (a generated-GSC size cap); open connections
    beyond that are NOT silently dropped: they are counted and listed in the report (and in proj["import"] when
    the project dict has one) and logged, so a map with > max_gaps open connections says so at build time."""
    out = []

    def clean(t):
        return re.sub(r"[^A-Za-z0-9_]", "_", str(t or "")) or "x"
    for d in proj.get("doors", []):
        c = d["trigger"]["center"]
        o = [x for x in d.get("opens", []) if x] + ["none", "none"]
        rel = _runtime_local_point(proj, c)
        out.append("door|%s|%s|%s|%.1f|%.1f|%.1f" % (clean(d["id"]), clean(o[0]), clean(o[1]), *rel))
    rooms = proj["rooms"]
    gaps = []
    for i, ra in enumerate(rooms):
        for rb in rooms[i + 1:]:
            if ra.get("level", 0) != rb.get("level", 0):
                continue
            t = _touch(ra["bounds"], rb["bounds"], gap=1.0)
            if not t:
                continue
            ax, coord, lo, hi = t
            mid = (lo + hi) / 2.0
            x, y = (coord, mid) if ax == 0 else (mid, coord)
            z = ra["bounds"]["floor_z"] + 8
            rel = _runtime_local_point(proj, (x, y, z))
            gaps.append((ra["id"], rb["id"],
                         "gap|%d|%s|%s|%.1f|%.1f|%.1f" % (len(gaps) + 1, clean(ra["id"]), clean(rb["id"]), *rel)))
    kept, rep = MIC.cap_connection_gaps(gaps, max_gaps)
    out.extend(kept)
    if rep["dropped"]:
        proj.setdefault("import", {})["connection_overflow"] = rep
        log("  " + MIC.overflow_log_line(rep))
    return out, rep


def play_usings():
    """#using lines of the visible play layer (it buys doors with BO7's points functions; read only)"""
    p = os.path.join(M.KRONOS, "mods", "blackwing_rooms", "scripts", "zm_blackwing_harvest_feast.gsc")
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return [l.strip() for l in f.read(20000).splitlines() if l.startswith("#using")]
    except OSError:
        return []


def pads_off_tiles(proj, plan, catfull, clear=40.0, log=print):
    """move every pad end that stands in or next to a wall tile to the nearest open spot of its room (11-30 chunked
    Blackwing: pads by the cut border stood in tiles and whole chunks were unreachable)"""
    rects = M._tile_rects(plan, catfull)
    moved = 0
    for pd in proj.get("pads", []):
        for end in ("a", "b"):
            pt = pd[end]
            rid = M.room_at(proj["rooms"], pt[0], pt[1]) or M.nearest_room(proj["rooms"], pt[0], pt[1])
            r = M.room_by_id(proj, rid) if rid else None
            if r is None:
                continue
            bb = r["bounds"]
            fz = bb["floor_z"]
            near = [q for q in rects if q[4] <= fz + 56 and q[5] >= fz + 30
                    and abs(q[0] - pt[0]) < q[2] + 1200 and abs(q[1] - pt[1]) < q[3] + 1200]

            def ok(x, y):
                return all(abs(x - q[0]) > q[2] + clear or abs(y - q[1]) > q[3] + clear for q in near)
            if ok(pt[0], pt[1]):
                continue
            best = None
            x = bb["x0"] + 16.0
            while x < bb["x1"]:
                y = bb["y0"] + 16.0
                while y < bb["y1"]:
                    d = (x - pt[0]) ** 2 + (y - pt[1]) ** 2
                    if (best is None or d < best[0]) and ok(x, y):
                        best = (d, x, y)
                    y += 32.0
                x += 32.0
            if best:
                pd[end] = [best[1], best[2], pt[2]]
                moved += 1
    if moved:
        log("pads: %d pad ends moved off wall tiles" % moved)
    return moved


def clear_start(proj, log=print, clutter=40.0, near=160.0):
    """11-30 (real-Giant builds: the player start sat next to a wall tile every time): small clutter boxes (both
    half sides under `clutter`) within `near` of the start are dropped, then the start spot is moved to the nearest
    point of the start room that is 24+ clear of every tile footprint. -> (dx, dy) from the BO3 anchor"""
    a3 = proj["anchor_bo3"]
    drop = [w for w in proj["walls"] if w["purpose"] in ("block", "wall") and not w.get("targetname")
            and w["half"][0] < clutter and w["half"][1] < clutter
            and math.hypot(w["center"][0] - a3[0], w["center"][1] - a3[1]) < near]
    if drop:
        ids = set(w["id"] for w in drop)
        proj["walls"] = [w for w in proj["walls"] if w["id"] not in ids]
        log("start: %d small clutter boxes near the start dropped" % len(drop))
    plan, cf = M.derive_plan(proj)
    rects = M._tile_rects(plan, cf)
    fz = a3[2]
    near_r = [q for q in rects if q[4] <= fz + 56 and q[5] >= fz + 30
              and abs(q[0] - a3[0]) < q[2] + 600 and abs(q[1] - a3[1]) < q[3] + 600]

    def ok(x, y):
        return all(abs(x - q[0]) > q[2] + 24 or abs(y - q[1]) > q[3] + 24 for q in near_r)
    if ok(a3[0], a3[1]) and ok(a3[0] + 40, a3[1]):
        return (0.0, 0.0)
    rid = M.room_at(proj["rooms"], a3[0], a3[1]) or M.nearest_room(proj["rooms"], a3[0], a3[1])
    bb = M.room_by_id(proj, rid)["bounds"]
    best = None
    x = bb["x0"] + 16.0
    while x < bb["x1"]:
        y = bb["y0"] + 16.0
        while y < bb["y1"]:
            d = (x - a3[0]) ** 2 + (y - a3[1]) ** 2
            if (best is None or d < best[0]) and ok(x, y) and ok(x + 40, y):
                best = (d, x, y)
            y += 16.0
        x += 16.0
    if best is None:
        return (0.0, 0.0)
    off = (round(best[1] - a3[0], 1), round(best[2] - a3[1], 1))
    log("start: spot moved %d units off the wall tiles (offset %s)" % (int(best[0] ** 0.5), off))
    return off


BUILD_REPORTS = os.path.join(os.path.dirname(STAGING), "build_reports")   # merge d2: never inside a mod folder


def _preflight_pack(proj, project_path):
    """FAIL-FAST PREFLIGHT (tools/map_build_preflight.py, Muse 12-01, merge d2): refuse to generate any GSC when a
    check FAILs; WARNs only print. Script size: gsc_pool_check rules (4,194,304-byte pool, one pack at a time).
    -> True when the build may go on."""
    try:
        import map_build_preflight as _PF
    except ImportError:
        return True
    pre = _PF.preflight_project(proj, project_path)
    for c in pre:
        if c["status"] != "PASS" or c["id"] in ("gsc_pool", "script_cap"):
            print("  preflight %s %s: %s" % (c["status"], c["id"], c["message"]))
    if _PF.any_fail(pre):
        print("BUILD FAILED (preflight)")
        return False
    return True


@timed("map_import.build_pack")
def build_pack(proj, no_compile=False, mod=None, project_path=None, preflight=True, report=True):
    if preflight:
        with timed("map_import.preflight"):
            if not _preflight_pack(proj, project_path):
                return False
    # Build from a private copy. Room fitting, start clearance, and pad repair
    # are build-time transformations; they must not alter the open Map Maker
    # project or overwrite its original data/maps JSON.
    proj = copy.deepcopy(proj)
    mod = mod or mod_dir(proj)
    proj.setdefault("import", {})["start_offset"] = list(clear_start(proj))
    with timed("map_import.fit_rooms"):
        plan = fit_rooms(proj)
    _pl, _cf = M.derive_plan(proj)
    if pads_off_tiles(proj, plan, _cf):
        adjusted_copy = os.path.join(mod, "build_adjusted_project.json")
        M.save_project(proj, adjusted_copy)
        print("pads: build-only repairs saved to %s; source project was not changed" % adjusted_copy)
    free = proj["budget"]["cap"] - proj["budget"]["base"]
    biggest = max([len(r["tiles"]) for r in plan["rooms"]] or [0])
    nmach = machine_models(proj)
    max_props = plan_props(proj)
    if biggest > room_free(proj):
        print("  WARNING room of %d tiles > %d free under the work cap: it will never stream in" % (biggest, room_free(proj)))
    elif biggest > unit_cap(proj):
        print("  WARNING room of %d tiles > %d (free budget / ROOM_SHARE): rooms will not stream in fine steps" % (
            biggest, unit_cap(proj)))
    os.makedirs(os.path.join(mod, "scripts"), exist_ok=True)
    with timed("map_import.gen_import_gsc"):
        gsc, nprops = gen_import_gsc(proj, plan, max_props)
    plan["map_coordinate_transform"] = _runtime_transform_contract(proj)
    gp = os.path.join(mod, "scripts", "zm_blackwing_import_%s.gsc" % proj["map"])
    with open(gp, "w", encoding="utf-8", newline="\n") as f:
        f.write(gsc)
    with open(os.path.join(mod, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Imported Map: %s" % proj["title"], "author": "Blackwing Station", "version": "0.1",
                   "type": "script", "description": "Imported with the Map Maker (tools/map_import.py) onto %s. OFF unless "
                   "Test in BO7 (kronos/geo_%s_cfg/settings.json run = 1) or dvar geo_%s 1." % (proj["bo7map"], proj["map"],
                                                                                              proj["map"])}, f, indent=4)
    pp = os.path.join(M.MAPS_DIR, proj["map"] + "_plan.json")
    with open(pp, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1)
    print("plan  %s: %d tiles in %d rooms (largest %d), free per room %d (cap %d - %d work/zombie margin - host %d - "
          "props %d - machine models %d)" % (pp, plan["total_tiles"], len(plan["rooms"]), biggest, room_free(proj),
                                             proj["budget"]["cap"], WORK_MARGIN, host_base(proj), nprops, nmach))
    print("mod   %s\n  gsc %s (%d bytes, %d props)" % (mod, gp, os.path.getsize(gp), nprops))
    ok = True
    if not no_compile:
        with timed("map_import.compile_check"):
            ok = geo.compile_check(gp) is not False
    print("switch: %s (build never changes it)" % switch_state(proj))
    print("BUILD %s" % ("OK" if ok else "FAILED"))
    if report:
        try:  # timing must never break a build
            os.makedirs(BUILD_REPORTS, exist_ok=True)
            write_build_report(os.path.join(BUILD_REPORTS, "pack_%s.json" % proj["map"]),
                               counts={"tiles": plan["total_tiles"], "rooms": len(plan["rooms"]),
                                        "props": nprops, "gsc_bytes": os.path.getsize(gp),
                                        "coordinate_transform": plan["map_coordinate_transform"]})
            reset_timings()
        except Exception:  # noqa: BLE001
            pass
    return ok


def switch_state(proj):
    p = cfg_path(proj)
    try:
        on = json.load(open(p, encoding="utf-8")).get("values", {}).get("run") == 1
    except (OSError, ValueError):
        on = False
    inst = os.path.isdir(live_dir(proj))
    if on and inst:
        return "ON"
    return "OFF (%s)" % ("installed in mods" if inst else "parked in staging" if os.path.isdir(mod_dir(proj)) else "not built")


def switch(proj, cmd, selftest=False):
    p = cfg_path(proj)
    import shutil
    if cmd in ("on", "off"):
        if cmd == "on":
            if not os.path.isdir(mod_dir(proj)):
                print("build the pack first")
                return 1
            if os.path.isdir(live_dir(proj)):
                shutil.rmtree(live_dir(proj))
            shutil.copytree(mod_dir(proj), live_dir(proj))
            print("installed %s (+1 GSC script: Kronos links 64 per match - check the gsc: link count after launch)"
                  % live_dir(proj))
        elif os.path.isdir(live_dir(proj)):
            shutil.rmtree(live_dir(proj))          # the built copy stays in staging
            print("parked: removed %s (staging copy kept)" % live_dir(proj))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        sp = os.path.join(M.KRONOS, "geo_imp_cfg", "settings.json")
        try:
            shared = json.load(open(sp, encoding="utf-8"))
        except (OSError, ValueError):
            shared = {"dvars": {}, "values": {}, "version": 1}
        shared.setdefault("values", {})
        shared["values"][proj["map"] + "_run"] = 1 if cmd == "on" else 0
        shared["values"][proj["map"] + "_selftest"] = 1 if (cmd == "on" and selftest) else 0
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        with open(sp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(shared, f, indent=4)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"dvars": {}, "values": {"run": 1 if cmd == "on" else 0,
                                              "selftest": 1 if (cmd == "on" and selftest) else 0}, "version": 1}, f, indent=4)
    print("%s test: %s (start a solo match on %s)" % (proj["map"], switch_state(proj), proj.get("bo7_title") or proj["bo7map"]))
    return 0


# ===================================================================================================== per-level host fit
# imports: tiles follow the host ground (loader ground snap), so a room only needs host navmesh under it within this
# height of the anchor patch, not a flat match (11-30: Ashes fit 15% at 40 -> 36% at 300 with level fit)
IMPORT_FLAT_TOL = 300.0
LF_MAX_CANDS = 15000    # level fit: spots tried per level (full-map probes have far more navmesh cells)


@timed("map_import.level_fit")
def level_fit(proj, flat_tol=IMPORT_FLAT_TOL, gap_cells=2, log=print, place_start=None, region=None):
    """Every level of an imported map is joined to the others only by teleport pads, so each one may sit on its OWN
    patch of the host navmesh. Level 0 keeps the project's anchor; every other level (largest first) is moved to the
    navmesh spot that covers most of its floor at one height, away from the levels already placed.
    Changes proj in place (rooms, walls, doors, pads, spawns, props of each moved level) -> report dict."""
    bg = M.host_background(proj["bo7map"])
    if bg is None or not bg["zmap"]:
        raise SystemExit("no probe navmesh for %s" % proj["bo7map"])
    step = bg["step"]
    zmap = bg["zmap"]
    a3, a7 = proj["anchor_bo3"], proj["anchor_bo7"]
    before = M.fit_score(proj, a7, 0, flat_tol)

    def to_cell(x, y):          # project (BO3 frame) -> host grid cell, yaw 0
        return M.nav_cell(bg, a7[0] + x - a3[0], a7[1] + y - a3[1])

    levels = {}
    for r in proj["rooms"]:
        levels.setdefault(r.get("level", 0), []).append(r)
    samples = {}
    for li, rooms in levels.items():
        pts = []
        for r in rooms:
            b = r["bounds"]
            x = b["x0"] + step / 2
            while x < b["x1"]:
                y = b["y0"] + step / 2
                while y < b["y1"]:
                    pts.append((x, y, b["floor_z"]))
                    y += step
                x += step
        samples[li] = pts
    occupied = set()

    def mark(li, dxy):
        for x, y, _z in samples[li]:
            c = to_cell(x + dxy[0], y + dxy[1])
            for gx in range(-gap_cells, gap_cells + 1):
                for gy in range(-gap_cells, gap_cells + 1):
                    occupied.add((c[0] + gx, c[1] + gy))

    # forbidden host cells, for EVERY level (the start level too):
    # - host dead zones (data\maps\host_deadzones.json, seeded from every pack's self-test bad spots), where the
    #   host lets the player through imported wall tiles whatever we do (11-30: Paradox Cul-de-sac);
    # - spots where this pack's own earlier self-test saw tiles fail (shared store <key>[_lf]_badspots), 400 round.
    M.seed_deadzones(log=log)
    dz = M.host_deadzones(proj["bo7map"])
    forbidden = set()
    for ci, cj in M.dead_cells(bg, proj["bo7map"], dz):    # +1 cell: room edges reach half a cell past the samples
        for gx in (-1, 0, 1):
            for gy in (-1, 0, 1):
                forbidden.add((ci + gx, cj + gy))
    if dz:
        log("level fit: %d host dead zone box(es) on %s (%d grid cells) kept free of every level" % (
            len(dz), proj["bo7map"], len(forbidden)))
    nbad = 0
    try:
        sv = json.load(open(os.path.join(M.KRONOS, "geo_imp_cfg", "settings.json"), encoding="utf-8")).get("values", {})
    except (OSError, ValueError):
        sv = {}
    for k in (proj["map"] + "_badspots", proj["map"] + "_lf_badspots"):
        for part in str(sv.get(k, "")).split(";"):
            xy = part.split()
            if len(xy) != 2:
                continue
            c = M.nav_cell(bg, float(xy[0]), float(xy[1]))
            r = int(400 / step) + 1
            for gx in range(-r, r + 1):
                for gy in range(-r, r + 1):
                    forbidden.add((c[0] + gx, c[1] + gy))
            nbad += 1
    if nbad:
        log("level fit: avoiding %d spots where the self-test saw tiles fail" % nbad)
    # the start level (level 0) carries the anchor: if any of its floor lands on a forbidden cell, move the ANCHOR
    # (whole map) to the navmesh spot where level 0 is clear, its start room best covered (10% steps, 90%+ = full),
    # then most level-0 floor
    reanchor = None
    # v1.0 full-map probes give ~10-100k navmesh cells: try at most LF_MAX_CANDS spots per level (every k-th cell)
    lf_cands = list(zmap.items())
    if len(lf_cands) > LF_MAX_CANDS:
        lf_cands = lf_cands[::int(math.ceil(len(lf_cands) / float(LF_MAX_CANDS)))]
        log("level fit: %d host navmesh cells, trying every %d-th as a spot" % (len(zmap), int(math.ceil(len(zmap) / float(LF_MAX_CANDS)))))
    s0 = samples.get(0, [])
    if place_start is None:      # chunked maps: the start chunk also looks for its own best patch
        place_start = bool(proj.get("import", {}).get("chunks", {}).get("chunks"))
    if region:                   # survival arena: the start level goes inside it
        place_start = True
    if s0 and (place_start or (forbidden and any(to_cell(x, y) in forbidden for x, y, _z in s0))):
        start_id = M.room_at(proj["rooms"], a3[0], a3[1])
        rel0, relst = {}, {}
        for r in levels.get(0, []):
            b = r["bounds"]
            x = b["x0"] + step / 2
            while x < b["x1"]:
                y = b["y0"] + step / 2
                while y < b["y1"]:
                    k = (int(round((x - a3[0]) / step)), int(round((y - a3[1]) / step)))
                    rel0[k] = rel0.get(k, 0) + 1
                    if r["id"] == start_id:
                        relst[k] = relst.get(k, 0) + 1
                    y += step
                x += step
        n0 = float(max(1, sum(rel0.values())))
        nst = float(max(1, sum(relst.values())))
        fb = (min(c[0] for c in forbidden), min(c[1] for c in forbidden),
              max(c[0] for c in forbidden), max(c[1] for c in forbidden)) if forbidden else (1, 1, -1, -1)
        ob = (min(k[0] for k in rel0), min(k[1] for k in rel0), max(k[0] for k in rel0), max(k[1] for k in rel0))
        best0 = None
        cands0 = lf_cands
        if region:
            rx, ry, rr = region
            cands0 = [((i, j), z) for (i, j), z in zmap.items()
                      if math.hypot(bg["corner"][0] + i * step - rx, bg["corner"][1] + j * step - ry) <= rr]
        # level_fit speed (Muse map_build_timing 12-01, merge d2): ONE merged pass over rel0 (start-room weight
        # carried alongside: relst is filled in the same loop as rel0 above, so its keys are a subset of rel0's and
        # the merged sums equal the old two passes), heaviest first, plus an upper-bound prune: (bucket(hs + rem_st),
        # h0 + rem_0) bounds the final key from above, a candidate wins only when its key is STRICTLY greater than
        # the best, so a candidate whose bound is <= the best can never win. Ties keep the earliest candidate.
        # Proof + equivalence tests: map_build_timing.scan_start_candidates, tools/tests/test_map_build_timing.py.
        _lf0_merged = sorted(
            ((dx, dy, w, relst.get((dx, dy), 0)) for (dx, dy), w in rel0.items()),
            key=lambda t: -t[2])
        _lf0_tot0 = sum(rel0.values())
        _lf0_totst = sum(relst.values())
        _lf0_max_key = (min(int(_lf0_totst / nst * 10 + 1e-9), 9), _lf0_tot0)
        _lf0_zget = zmap.get
        for (ci, cj), cz in cands0:
            if not (ci + ob[2] < fb[0] or ci + ob[0] > fb[2] or cj + ob[3] < fb[1] or cj + ob[1] > fb[3]):
                if any((ci + dx, cj + dy) in forbidden for dx, dy in rel0):
                    continue
            hs = 0
            h0 = 0
            _lf0_rem_st = _lf0_totst
            _lf0_rem_0 = _lf0_tot0
            _lf0_best_key = best0[0] if best0 is not None else None
            _lf0_pruned = False
            for dx, dy, w, wst in _lf0_merged:
                z = _lf0_zget((ci + dx, cj + dy))
                if z is not None and abs(z - cz) <= flat_tol:
                    h0 += w
                    hs += wst
                _lf0_rem_st -= wst
                _lf0_rem_0 -= w
                if _lf0_best_key is not None:
                    _lf0_bk = min(int((hs + _lf0_rem_st) / nst * 10 + 1e-9), 9)
                    if (_lf0_bk, h0 + _lf0_rem_0) <= _lf0_best_key:
                        _lf0_pruned = True
                        break
            if _lf0_pruned:
                continue
            key = (min(int(hs / nst * 10 + 1e-9), 9), h0)     # start room in 10% steps, 90%+ counts as full
            if best0 is None or key > best0[0]:
                best0 = (key, ci, cj, cz)
                if best0[0] == _lf0_max_key:
                    break
        if best0 is None:
            log("level fit: WARNING no clear spot for the start level; anchor kept")
        else:
            (bs, h0), ci, cj, cz = best0
            new7 = [bg["corner"][0] + ci * step, bg["corner"][1] + cj * step, round(cz, 1)]
            reanchor = {"before": list(a7), "after": new7, "level0": round(h0 / n0, 3), "start_room_bucket": bs / 10.0}
            log("level fit: start level placed on its own patch: anchor %s -> %s "
                "(level 0 floor on navmesh %.0f%%, start room %d%%+)" % (
                    " ".join("%d" % v for v in a7), " ".join("%d" % v for v in new7), 100 * h0 / n0, 10 * bs))
            a7 = proj["anchor_bo7"] = new7
            proj["yaw"] = 0
            proj["anchor_note"] = "level fit %s: re-anchored out of the host dead zones (was %s)" % (
                M.now(), reanchor["before"])
    occupied |= forbidden
    mark(0, (0.0, 0.0))
    moves = {0: (0.0, 0.0, 0.0)}
    rep = []
    cands = lf_cands
    for li in sorted((l for l in levels if l != 0), key=lambda l: -len(samples[l])):
        pts = samples[li]
        if not pts:
            continue
        rx, ry, rz = pts[0]
        c0 = to_cell(rx, ry)
        rel = {}
        for x, y, _z in pts:
            c = to_cell(x, y)
            k = (c[0] - c0[0], c[1] - c0[1])
            rel[k] = rel.get(k, 0) + 1
        n = float(sum(rel.values()))
        # where it is now (its current spot after the importer packed it)
        cur = sum(w for (dx, dy), w in rel.items()
                  if (c0[0] + dx, c0[1] + dy) in zmap) / n
        # its current spot does not count when it touches a dead zone / bad spot / a placed level
        if any((c0[0] + dx, c0[1] + dy) in occupied for dx, dy in rel):
            cur = -1.0
        # level_fit speed (merge d2): rel as a list once, heaviest first, plus the upper-bound prune: hit + rem
        # bounds the final hit, a candidate wins only when STRICTLY greater, so hit + rem <= best can never win (a
        # pruned candidate loses either way, clash or not). Ties keep the earliest. map_build_timing.scan_level_candidates.
        _lf_rel_list = sorted(rel.items(), key=lambda kv: -kv[1])
        _lf_rel_total = sum(rel.values())
        _lf_zget = zmap.get
        best = None
        for (ci, cj), cz in cands:
            if (ci, cj) in occupied:
                continue
            hit = 0
            clash = False
            _lf_rem = _lf_rel_total
            _lf_best_hit = best[0] if best is not None else -1
            for (dx, dy), w in _lf_rel_list:
                k = (ci + dx, cj + dy)
                if k in occupied:
                    clash = True
                    break
                z = _lf_zget(k)
                if z is not None and abs(z - cz) <= flat_tol:
                    hit += w
                _lf_rem -= w
                if hit + _lf_rem <= _lf_best_hit:
                    break
            if clash:
                continue
            if _lf_rem and hit + _lf_rem <= _lf_best_hit:
                continue  # pruned above: this candidate cannot beat best
            if best is None or hit > best[0]:
                best = (hit, ci, cj, cz)
                if best[0] == _lf_rel_total:
                    break
        if best is None and cur < 0:
            # no clear spot on the host navmesh and the current one touches a dead zone / bad spot / placed level:
            # move it off the navmesh to the nearest clear spot (it is reached by its pad anyway; no zombies there)
            off = None
            for rad in range(1, 400):
                for di in range(-rad, rad + 1):
                    for dj in ((-rad, rad) if abs(di) != rad else range(-rad, rad + 1)):
                        if not any((c0[0] + di + dx, c0[1] + dj + dy) in occupied for dx, dy in rel):
                            off = (di, dj)
                            break
                    if off:
                        break
                if off:
                    break
            if off:
                dxy = (off[0] * step, off[1] * step)
                moves[li] = (dxy[0], dxy[1], 0.0)
                mark(li, dxy)
                rep.append((li, len(pts), 0.0, 0.0, "moved %d %d 0 (off navmesh: no clear navmesh spot left)" % dxy))
                continue
        if best is None or best[0] / n <= cur:
            moves[li] = (0.0, 0.0, 0.0)
            mark(li, (0.0, 0.0))
            rep.append((li, len(pts), round(max(cur, 0.0), 3), round(max(cur, 0.0), 3),
                        "kept" if cur >= 0 else "kept (NO clear spot: touches a dead zone / bad spot / other level)"))
            continue
        hit, ci, cj, cz = best
        dxy = ((ci - c0[0]) * step, (cj - c0[1]) * step)
        # height: the level floor lands on that navmesh height
        dz = (cz - a7[2]) - (rz - a3[2])
        moves[li] = (dxy[0], dxy[1], dz)
        mark(li, dxy)
        rep.append((li, len(pts), round(max(cur, 0.0), 3), round(hit / n, 3), "moved %d %d %d" % (dxy[0], dxy[1], dz)))
    # apply
    lv_of_room = {r["id"]: r.get("level", 0) for r in proj["rooms"]}

    def mv(p, li):
        m = moves.get(li, (0.0, 0.0, 0.0))
        p[0] += m[0]
        p[1] += m[1]
        if len(p) > 2:
            p[2] += m[2]

    for r in proj["rooms"]:
        m = moves.get(r.get("level", 0), (0.0, 0.0, 0.0))
        b = r["bounds"]
        b["x0"] += m[0]
        b["x1"] += m[0]
        b["y0"] += m[1]
        b["y1"] += m[1]
        b["floor_z"] += m[2]
        b["ceiling_z"] += m[2]
    for w in proj["walls"]:
        li = lv_of_room.get(w["room"], 0)
        mv(w["center"], li)
        m = moves.get(li, (0.0, 0.0, 0.0))
        w["band"] = [w["band"][0] + m[2], w["band"][1] + m[2]]
    for d in proj["doors"]:
        li = lv_of_room.get((d.get("opens") or [None])[0], 0)
        mv(d["trigger"]["center"], li)
    for pd in proj.get("pads", []):
        mv(pd["a"], pd.get("level_a", 0))
        mv(pd["b"], pd.get("level_b", 0))
    for lay in ("zombie_spawns", "player_spawns", "props", "buys", "perks", "relic_spots"):
        for o in proj.get(lay, []):
            mv(o["pos"], lv_of_room.get(o.get("room"), 0))
    after = M.fit_score(proj, a7, 0, flat_tol)
    proj.setdefault("import", {})["level_fit"] = {"before": before["total"], "after": after["total"],
                                                  "dead_before": before.get("dead"), "dead_after": after.get("dead"),
                                                  "reanchor": reanchor, "levels": [list(x) for x in rep]}
    log("level fit: room floor inside host dead zones %.1f%% -> %.1f%%" % (
        100 * (before.get("dead") or 0), 100 * (after.get("dead") or 0)))
    log("level fit on %s: room floor on host navmesh %.1f%% -> %.1f%% (rooms over half on: %d -> %d)" % (
        proj["bo7map"], 100 * before["total"], 100 * after["total"], before["rooms_on"], after["rooms_on"]))
    for li, n, cur, new, what in rep:
        log("  level %d (%d samples): %.0f%% -> %.0f%%  %s" % (li, n, 100 * cur, 100 * new, what))
    return {"before": before, "after": after, "levels": rep}



# ===================================================================================================== multi-map bundle
# 11-30: several import packs in ONE script (Kronos links only 64 per match), for the in-game map selector. Every pack
# keeps its own gp_<key>_ names and its own host-map check; the switch is the dvar geo_<key> (1 = on), which the
# Blackwing menu sets before it launches the host map. The bundle switch writes run = 0 to every pack's stores, so only
# the dvar decides.
BUNDLE_NAME = "maps"


def bundle_dir(name=BUNDLE_NAME):
    return os.path.join(STAGING, "blackwing_import_" + name)


BUNDLE_PART_MAX = 2400000   # bytes of GSC source per bundle script: Kronos compiles each script from source at load
                            # and silently dropped a 3.75 MB one (11-30 maps_v2); 2.83 MB loaded


def build_cache_dir(name=BUNDLE_NAME):
    """pack cache of bundle <name> (merge d2): OUTSIDE the bundle folder, which bundle-switch copies into kronos."""
    return os.path.join(os.path.dirname(STAGING), "build_cache", "bundle_" + name)


def _cached_pack_text(pp, proj, name, use_cache, log):
    """build one pack for a bundle -> GSC text. With the cache (map_build_cache.py; off with use_cache False or env
    BW_BUILD_CACHE=0) a pack is reused ONLY when its project bytes, every tools code / template file (code_version)
    and every data file / folder the build process read or probed are unchanged AND the cached GSC re-hashes OK.
    Any miss, error or missing module -> a full build_pack."""
    import tempfile
    import shutil
    cache = None
    if use_cache and _MBC is not None and _MBC.cache_enabled():
        try:
            cdir = build_cache_dir(name)
            os.makedirs(cdir, exist_ok=True)
            cache = _MBC.CacheManifest(_MBC.manifest_path_for(cdir))
            pkey = proj["map"]
            fp = _MBC.pack_fingerprint(pp, {"builder": "build_bundle", "no_compile": True}, HERE)
            hit, why, ent = _MBC.check_pack_full(cache, pkey, fp)
            if hit:
                log("pack %s SKIPPED (cache: project, tools code and %d recorded inputs unchanged, cached GSC verified)"
                    % (pkey, len(ent.get("inputs") or {})))
                return open(ent["gsc_path"], encoding="utf-8").read()
            log("pack %s REBUILT (cache: %s)" % (pkey, why))
        except Exception as e:  # noqa: BLE001 - the cache must never break a build
            log("pack cache disabled (%s)" % e)
            cache = None
    tmp = tempfile.mkdtemp(prefix="bwimp_")
    try:
        if cache is not None:
            with _MBC.track_stats():
                ok = build_pack(proj, True, tmp, project_path=pp, preflight=False, report=False)
        else:
            ok = build_pack(proj, True, tmp, project_path=pp, preflight=False, report=False)
        if not ok:
            raise SystemExit("build failed: %s" % pp)
        gp = os.path.join(tmp, "scripts", "zm_blackwing_import_%s.gsc" % proj["map"])
        text = open(gp, encoding="utf-8").read()
        if cache is not None:
            try:
                cgp = os.path.join(build_cache_dir(name), "zm_blackwing_import_%s.gsc" % proj["map"])
                with open(cgp, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
                # fingerprint AFTER the build: build_pack may save the project (pads off tiles)
                fp = _MBC.pack_fingerprint(pp, {"builder": "build_bundle", "no_compile": True}, HERE)
                ins = _MBC.snapshot_inputs(exclude=(tmp, build_cache_dir(name), bundle_dir(name),
                                                    tempfile.gettempdir(), BUILD_REPORTS))
                cache.record_pack(proj["map"], fp, cgp, inputs=ins)
                cache.save()
            except Exception as e:  # noqa: BLE001
                log("pack cache not written (%s)" % e)
        return text
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@timed("map_import.build_bundle")
def build_bundle(project_paths, name=BUNDLE_NAME, no_compile=False, log=print, part_max=BUNDLE_PART_MAX,
                 use_cache=True):
    """several packs -> as FEW scripts as fit under part_max bytes each (zm_blackwing_import_<name>.gsc, or
    _<name>_1.gsc, _2.gsc ... when it must split). Each script carries its own #using lines.
    merge d2: fail-fast preflight of every pack first (map_build_preflight.preflight_bundle); unchanged packs come
    from the stale-proof pack cache (use_cache False / --no-cache / BW_BUILD_CACHE=0 = always rebuild)."""
    try:
        import map_build_preflight as _PF
    except ImportError:
        _PF = None
    if _PF is not None:
        with timed("map_import.preflight", log=log):
            _rep = _PF.preflight_bundle(project_paths, part_max=part_max)
        for _c in _rep["checks"]:
            if _c["status"] == "WARN" or _c["id"] in ("gsc_pool", "script_cap", "bundle_part_budget"):
                log("  preflight %s %s: %s" % (_c["status"], _c["id"], _c["message"]))
        _bad = [c for c in _rep["checks"] if c["status"] == "FAIL"]
        if _bad:
            for _c in _bad:
                log("  preflight FAIL %s: %s" % (_c["id"], _c["message"]))
            log("BUNDLE FAILED (preflight)")
            return False
    usings, bodies, keys = [], [], []
    pack_usings = []
    for pp in project_paths:
        proj = M.load_project(pp)
        with timed("map_import.bundle_pack", log=log):
            text = _cached_pack_text(pp, proj, name, use_cache, log)
        pu = [line for line in text.splitlines() if line.startswith("#using")]
        pack_usings.append(pu)
        for line in pu:
            if line not in usings:
                usings.append(line)
        bodies.append("\n".join(l for l in text.splitlines() if not l.startswith("#using")))
        keys.append({"key": proj["map"], "title": proj.get("title", proj["map"]), "bo7map": proj["bo7map"],
                     "bo7_title": proj.get("bo7_title") or HOST_TITLES.get(proj["bo7map"], proj["bo7map"]),
                     "project": os.path.abspath(pp)})
    d = bundle_dir(name)
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
    for old in os.listdir(os.path.join(d, "scripts")):
        if old.endswith(".gsc"):
            os.remove(os.path.join(d, "scripts", old))
    # parts: biggest packs first into the first part with room (first-fit decreasing), at most part_max BYTES each
    # (12-01: sizes are UTF-8 bytes, and the part's own #using lines + header are reserved, so 3, 4 ... parts come out
    # clean; Kino / Origins need 3+). A pack is never split across scripts (its functions call each other), so one
    # pack over the limit fails the bundle.
    sizes = [len(b.encode("utf-8")) + 2 for b in bodies]
    head_res = len(("\n".join(usings) + "\n").encode("utf-8")) + 600 + 64 * len(keys)
    budget = part_max - head_res
    big = [keys[i]["key"] for i in range(len(bodies)) if sizes[i] > budget]
    if big:
        log("BUNDLE FAILED: pack(s) %s alone exceed %d bytes per script (--part-max %d minus %d header); a pack cannot "
            "be split across scripts - shrink it (fewer props / tiles) or raise --part-max" % (", ".join(big), budget,
                                                                                               part_max, head_res))
        reset_timings()
        return False
    order = sorted(range(len(bodies)), key=lambda i: -sizes[i])
    parts = []
    for i in order:
        for pt in parts:
            if pt["size"] + sizes[i] <= budget:
                pt["idx"].append(i)
                pt["size"] += sizes[i]
                break
        else:
            parts.append({"idx": [i], "size": sizes[i]})
    for pt in parts:
        pt["idx"].sort()
    # MAP AUDIO (main pc helper 11-30): tools/map_audio.py's music + ambience block goes into the SMALLEST part (no new
    # script slot) - 12-01: only when it fits there, else it gets a part of its own. Needs its built audio
    # (map_audio.py build); without map_audio.py the bundle is unchanged.
    audio, audio_part = "", -1
    try:
        import map_audio
        audio = map_audio.gsc_block([k["key"] for k in keys])
    except ImportError:
        pass
    if audio:
        asz = len(audio.encode("utf-8"))
        audio_part = min(range(len(parts)), key=lambda n: parts[n]["size"])
        if parts[audio_part]["size"] + asz > budget:
            parts.append({"idx": [], "size": 0})
            audio_part = len(parts) - 1
        parts[audio_part]["size"] += asz
        log("map audio block (%d bytes) -> part %d" % (asz, audio_part + 1))
    gps = []
    for n, pt in enumerate(parts):
        fn = ("zm_blackwing_import_%s.gsc" % name) if len(parts) == 1 else ("zm_blackwing_import_%s_%d.gsc" % (name, n + 1))
        gp = os.path.join(d, "scripts", fn)
        us = []
        for i in pt["idx"]:
            for line in pack_usings[i]:
                if line not in us:
                    us.append(line)
            keys[i]["script"] = fn
        if not pt["idx"]:
            us = list(usings)      # an audio-only part
        with open(gp, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(us) + "\n// import bundle (tools/map_import.py bundle) part %d of %d: " % (n + 1, len(parts)) +
                    ", ".join("%s on %s" % (keys[i]["key"], keys[i]["bo7map"]) for i in pt["idx"]) + "\n" +
                    "\n\n".join(bodies[i] for i in pt["idx"]) + "\n" + (audio if n == audio_part else ""))
        gps.append(gp)
    with open(os.path.join(d, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Imported Maps", "author": "Blackwing Station", "version": "0.1", "type": "script",
                   "description": "Our imported maps in one script: " + ", ".join(k["title"] for k in keys) +
                   ". Each one is OFF unless dvar geo_<key> is 1 (the Blackwing menu's Our Maps sets it)."}, f, indent=4)
    with open(os.path.join(d, "bundle.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"made": M.now(), "packs": keys}, f, indent=1)
    # 12-01: the F7 Our Maps list shows only installed keys (BLACKWING_IMPORT_INSTALLED, see one_map_install)
    os.makedirs(os.path.join(d, "lua"), exist_ok=True)
    with open(os.path.join(d, "lua", "blackwing_import_installed_post.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(_installed_lua([k["key"] for k in keys], "", ""))
    ok = True
    for gp in gps:
        log("bundle %s: %d bytes" % (gp, os.path.getsize(gp)))
        if os.path.getsize(gp) > part_max:
            log("  ERROR: %s is over --part-max %d" % (os.path.basename(gp), part_max))
            ok = False
    log("bundle %s: %d packs in %d script(s) (max %d bytes each)" % (d, len(keys), len(gps), part_max))
    # Kronos links only 64 GSC scripts per match: every part is one separate script. Count the scripts of the mods
    # installed now (read only) + this bundle's parts, minus an installed copy of this same bundle.
    # The slot count is gsc_bundle.py's own (load order: custom_scripts, then enabled mods, *.gscc / *.gsc of each
    # scripts folder); other import packs / bundles are counted apart (installing this bundle replaces them).
    try:
        import gsc_bundle
        rows = gsc_bundle.load_order()
        live = sum(1 for src, _f, _p in rows if not src.startswith("blackwing_import_"))
        imp = sorted(set(src for src, _f, _p in rows if src.startswith("blackwing_import_")))
        log("Kronos script cap: %d part(s) + %d scripts of the other enabled mods = %d of 64%s%s" % (
            len(gps), live, len(gps) + live, "  ** OVER THE CAP: park a mod before installing **" if len(gps) + live > 64
            else "", ("  (installed import packs, replace them with this bundle: %s)" % ", ".join(imp)) if imp else ""))
    except Exception:
        log("Kronos script cap: %d part(s) of the 64 scripts a match links" % len(gps))
    if not no_compile:
        with timed("map_import.bundle_compile", log=log):
            for gp in gps:
                ok = (geo.compile_check(gp) is not False) and ok
    log("BUNDLE %s" % ("OK" if ok else "FAILED"))
    try:  # timing must never break a build (report outside the bundle folder: bundle-switch copies that folder)
        os.makedirs(BUILD_REPORTS, exist_ok=True)
        write_build_report(os.path.join(BUILD_REPORTS, "bundle_%s.json" % name),
                           counts={"packs": len(keys), "scripts": len(gps), "part_max": part_max})
    except Exception:  # noqa: BLE001
        pass
    reset_timings()
    return ok


def bundle_stores(keys, on_key=None, selftest=False, tour=None, kronos=None, dry_run=False, log=None):
    """THE store writer for bundle packs (12-01; shared by bundle_switch, bundle_selftest and tools/map_pick.py).
    Pack on_key gets run 1 (None = every pack off), every other key run 0, in BOTH stores the pack gate reads at match
    start and every 10 s: kronos/geo_<key>_cfg/settings.json values run/selftest, and kronos/geo_imp_cfg/settings.json
    values <key>_run / <key>_selftest (/ <key>_tour). selftest: the on pack also gets selftest 1. tour: None = leave
    <key>_tour alone, else the on pack 1 if tour, the rest 0. Every other shared-store value is kept.
    kronos: another root (tests). dry_run: nothing is written, log() gets what would be. Returns [(path, data)]."""
    root = kronos or M.KRONOS
    sp = os.path.join(root, "geo_imp_cfg", "settings.json")
    try:
        shared = json.load(open(sp, encoding="utf-8"))
    except (OSError, ValueError):
        shared = {"dvars": {}, "values": {}, "version": 1}
    shared.setdefault("values", {})
    writes = []
    for k in keys:
        on = 1 if k == on_key else 0
        st = 1 if (on and selftest) else 0
        shared["values"][k + "_run"] = on
        shared["values"][k + "_selftest"] = st
        if tour is not None:
            shared["values"][k + "_tour"] = 1 if (on and tour) else 0
        writes.append((os.path.join(root, "geo_%s_cfg" % k, "settings.json"),
                       {"dvars": {}, "values": {"run": on, "selftest": st}, "version": 1}))
    writes.append((sp, shared))
    for path, data in writes:
        if dry_run:
            if log:
                vals = data["values"]
                if path == sp:   # only the values this call sets (the shared store holds badspots etc. too)
                    vals = dict((n, v) for n, v in vals.items()
                                if any(n in (k + "_run", k + "_selftest", k + "_tour") for k in keys))
                log("DRY RUN would write %s: %s" % (path, json.dumps(vals, sort_keys=True)))
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=4)
    return writes


def bundle_selftest(key, tour=True, name=BUNDLE_NAME, log=print):
    """one pack of the installed bundle switches ITSELF on at match start (its stores: run 1, selftest 1, tour 1) - no
    F7 pick needed; it still only builds on its own host map. Every other bundle pack: run 0. Undo: bundle-switch on."""
    d = bundle_dir(name)
    info = json.load(open(os.path.join(d, "bundle.json"), encoding="utf-8"))
    keys = [k["key"] for k in info["packs"]]
    if key not in keys:
        raise SystemExit("%s is not in the bundle (%s)" % (key, ", ".join(keys)))
    bundle_stores(keys, on_key=key, selftest=True, tour=tour)
    host = next(k for k in info["packs"] if k["key"] == key)
    log("%s will switch itself on with the self-test%s at the next match on %s (%s). Undo: bundle-switch on" % (
        key, " + room tour" if tour else "", host["bo7_title"], host["bo7map"]))
    return 0


def bundle_switch(cmd, name=BUNDLE_NAME, log=print):
    """on: copy the bundle into mods, take the single packs of the same keys out of mods, set every key's stores to
    run 0 (only the dvar switches a pack on). off: take the bundle out of mods."""
    import shutil
    d = bundle_dir(name)
    live = os.path.join(M.KRONOS, "mods", os.path.basename(d))
    info = json.load(open(os.path.join(d, "bundle.json"), encoding="utf-8"))
    if cmd == "on":
        if os.path.isdir(live):
            shutil.rmtree(live)
        shutil.copytree(d, live)
        log("installed %s (1 GSC script for %d maps)" % (live, len(info["packs"])))
        for k in info["packs"]:
            single = os.path.join(M.KRONOS, "mods", "blackwing_import_" + k["key"].replace("imp_", "", 1))
            if os.path.isdir(single):
                shutil.rmtree(single)
                log("  single pack %s taken out of mods (the bundle has it)" % os.path.basename(single))
        bundle_stores([k["key"] for k in info["packs"]], on_key=None, selftest=False, tour=None)
    elif os.path.isdir(live):
        shutil.rmtree(live)
        log("parked: removed %s" % live)
    return 0


# ===================================================================================================== one map at a time
# 12-01 GSC BYTE POOL: Kronos places every custom script into ONE 4 MB region per match (tools/gsc_pool_check.py,
# data/gsc_pool_report.md). The whole bundle (11 packs, 3.6+ MB compiled) starved the menu / perk / forge / rex mods:
# 16-29 scripts "does not fit" in every 12-01 match. Kronos cannot load a mod on some maps only, so the imported maps
# are installed ONE AT A TIME: only the picked pack goes into kronos\mods as its own mod ONE_MOD (its own #using lines,
# its own pack gate, the bundle's audio block for that key), every other blackwing_import_* mod is backed up and
# taken out. The compiled size is measured (acts.exe, the Kronos compile line) and kept in the mod's pack.json and in
# the bundle's bundle.json (packs[].compiled_bytes); the Kronos-style .gscc goes into scripts\compiled\ (no compile
# at load). lua\blackwing_import_installed_post.lua tells the F7 menu which map is installed (BLACKWING_IMPORT_INSTALLED).
ONE_MOD = "blackwing_import_pick"
_PACK_HEAD = re.compile(r"^// zm_blackwing_import_(\S+)\.gsc \(GENERATED")
_AUDIO_HEAD = "MAP AUDIO (tools/map_audio.py"


def bundle_pack_texts(d):
    """{key: full .gsc text of that one pack (its part's #using lines + its body)}, audio block text ('' if none),
    split out of an existing bundle folder's parts (the bodies are the packs' own scripts, see build_bundle)."""
    packs, audio = {}, ""
    sd = os.path.join(d, "scripts")
    for fn in sorted(os.listdir(sd)):
        if not fn.endswith(".gsc"):
            continue
        lines = open(os.path.join(sd, fn), encoding="utf-8").read().split("\n")
        us = [l for l in lines if l.startswith("#using")]
        starts = [(i, _PACK_HEAD.match(l).group(1)) for i, l in enumerate(lines) if _PACK_HEAD.match(l)]
        aud = [i for i, l in enumerate(lines) if _AUDIO_HEAD in l and l.startswith("//")]
        ends = [s for s, _k in starts[1:]] + [aud[0] if aud else len(lines)]
        for (s, k), e in zip(starts, ends):
            packs[k] = "\n".join(us) + "\n" + "\n".join(lines[s:e]).rstrip("\n") + "\n"
        if aud:
            audio = "\n".join(lines[aud[0]:]).rstrip("\n") + "\n"
    return packs, audio


def _installed_lua(key, title, bo7map):
    """key: one pack key (one-map install) or a list of keys (a whole bundle). Merges into an existing table, so
    several import mods add up."""
    keys = list(key) if isinstance(key, (list, tuple)) else [key]
    return ("-- blackwing_import_installed_post.lua (GENERATED by tools/map_import.py - do not hand edit)\n"
            "-- 12-01 one map at a time (Kronos 4 MB GSC pool): the F7 Our Maps list (blackwing_menu_post.lua) shows only\n"
            "-- the keys in BLACKWING_IMPORT_INSTALLED.by. Only global: that table.\n"
            "do\n"
            "  local P = rawget(_G, \"BLACKWING_IMPORT_INSTALLED\")\n"
            "  if type(P) ~= \"table\" then P = { keys = {}, by = {} } end\n"
            "  for _, k in ipairs({ %s }) do\n"
            "    if not P.by[k] then P.keys[#P.keys + 1] = k end\n"
            "    P.by[k] = true\n"
            "  end\n"
            "  if %s ~= \"\" then P.title = %s; P.host = %s end\n"
            "  rawset(_G, \"BLACKWING_IMPORT_INSTALLED\", P)\n"
            "end\n") % (", ".join(json.dumps(k) for k in keys), json.dumps(title), json.dumps(title), json.dumps(bo7map))


def one_map_stage(key, name=BUNDLE_NAME, log=print, compile_size=True):
    """build the one-map mod for pack key from bundle <name> into STAGING\\ONE_MOD. Returns (dir, pack_info) or
    (None, reason). compile_size: compile with acts.exe (Kronos line) -> scripts\\compiled\\*.gscc + compiled_bytes."""
    import hashlib
    import shutil
    d = bundle_dir(name)
    bj = os.path.join(d, "bundle.json")
    try:
        info = json.load(open(bj, encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, "bundle %s unreadable: %s" % (bj, e)
    pk = next((p for p in info.get("packs", []) if p.get("key") == key), None)
    if pk is None:
        return None, "%s is not in bundle %s (%s)" % (key, name, ", ".join(p.get("key", "?") for p in info.get("packs", [])))
    texts, audio = bundle_pack_texts(d)
    if key not in texts:
        return None, "pack %s not found in the scripts of %s" % (key, d)
    try:
        import map_audio
        audio = map_audio.gsc_block([key]) or ""
    except Exception:  # noqa: BLE001 - keep the bundle's own audio block (its isdefined guards skip absent packs)
        pass
    text = texts[key] + (("\n" + audio) if audio else "")
    out = os.path.join(STAGING, ONE_MOD)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "scripts"))
    os.makedirs(os.path.join(out, "lua"))
    fn = "zm_blackwing_import_%s.gsc" % key
    gp = os.path.join(out, "scripts", fn)
    with open(gp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    title = pk.get("title", key)
    with open(os.path.join(out, "lua", "blackwing_import_installed_post.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(_installed_lua(key, title, HOST_TITLES.get(pk.get("bo7map", ""), pk.get("bo7_title") or "")))
    with open(os.path.join(out, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Imported Map: " + title, "author": "Blackwing Station", "version": "0.1",
                   "type": "script", "description": "ONE imported map (%s on %s). Kronos has one 4 MB GSC pool per match, so "
                   "only the picked map is installed (tools/map_pick.py install <key>)." % (title, pk.get("bo7_title", ""))},
                  f, indent=4)
    sha = hashlib.sha1(open(gp, "rb").read()).hexdigest()
    compiled = None
    if compile_size:
        import gsc_pool_check
        cdir = os.path.join(out, "scripts", "compiled")
        os.makedirs(cdir, exist_ok=True)
        compiled = gsc_pool_check.acts_compile(gp, keep=os.path.join(cdir, fn[:-4] + ".gscc"))
        if not compiled:
            shutil.rmtree(cdir, ignore_errors=True)
            return None, "acts.exe could not compile %s (pack not staged as installable)" % gp
        gsc_pool_check._db_put(sha, compiled, fn)
    pj = {"key": key, "title": title, "bo7map": pk.get("bo7map"), "bo7_title": pk.get("bo7_title"), "bundle": name,
          "script": fn, "source_bytes": os.path.getsize(gp), "source_sha1": sha, "compiled_bytes": compiled,
          "made": M.now()}
    with open(os.path.join(out, "pack.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(pj, f, indent=1)
    if compiled:   # per-pack compiled size in the bundle info too
        pk["compiled_bytes"] = compiled
        pk["compiled_sha1"] = sha
        with open(bj, "w", encoding="utf-8", newline="\n") as f:
            json.dump(info, f, indent=1)
    log("staged %s: %s (%s source bytes, %s compiled)" % (out, fn, "{:,}".format(pj["source_bytes"]),
                                                         "{:,}".format(compiled) if compiled else "not measured"))
    return out, pj


def bundle_sizes(name=BUNDLE_NAME, log=print, workers=4):
    """compiled size of EVERY pack of bundle <name> as its own one-map script (acts.exe, Kronos compile line), written
    into bundle.json packs[].compiled_bytes / source_bytes. Nothing under kronos. Returns {key: bytes}."""
    import concurrent.futures
    import hashlib
    import shutil
    import tempfile
    import gsc_pool_check
    d = bundle_dir(name)
    bj = os.path.join(d, "bundle.json")
    info = json.load(open(bj, encoding="utf-8"))
    texts, audio = bundle_pack_texts(d)
    work = tempfile.mkdtemp(prefix="bw_bsizes_")
    jobs = {}
    try:
        for p in info["packs"]:
            k = p["key"]
            if k not in texts:
                continue
            a = audio
            try:
                import map_audio
                a = map_audio.gsc_block([k]) or ""
            except Exception:  # noqa: BLE001
                pass
            gp = os.path.join(work, "zm_blackwing_import_%s.gsc" % k)
            with open(gp, "w", encoding="utf-8", newline="\n") as f:
                f.write(texts[k] + (("\n" + a) if a else ""))
            jobs[k] = gp
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            res = dict(zip(jobs, ex.map(gsc_pool_check.acts_compile, jobs.values())))
        out = {}
        for p in info["packs"]:
            k = p["key"]
            if res.get(k):
                sha = hashlib.sha1(open(jobs[k], "rb").read()).hexdigest()
                p["compiled_bytes"], p["compiled_sha1"], p["source_bytes"] = res[k], sha, os.path.getsize(jobs[k])
                gsc_pool_check._db_put(sha, res[k], os.path.basename(jobs[k]))
                out[k] = res[k]
            log("  %-28s %10s compiled bytes" % (k, "{:,}".format(res[k]) if res.get(k) else "COMPILE FAILED"))
        with open(bj, "w", encoding="utf-8", newline="\n") as f:
            json.dump(info, f, indent=1)
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def one_map_install(key, name=BUNDLE_NAME, kronos=None, dry_run=False, force=False, log=print):
    """install ONLY pack key (or None / 'none' = no imported map) into kronos\\mods as ONE_MOD; every other
    blackwing_import_* mod is backed up (tools/bw_backup.py, label map_pick) and removed. The pool check runs first:
    a predicted 'does not fit' stops the install unless force. Stores: key run 1, every other bundle key run 0.
    dry_run: stage + check + print, nothing under kronos changes. Returns 0 ok / 1 refused."""
    import shutil
    root = kronos or M.KRONOS
    mods = os.path.join(root, "mods")
    keys = []
    try:
        keys = [p["key"] for p in json.load(open(os.path.join(bundle_dir(name), "bundle.json"), encoding="utf-8"))["packs"]]
    except (OSError, ValueError, KeyError):
        pass
    if key in (None, "", "none", "-"):
        key, staged = None, None
    else:
        staged, pj = one_map_stage(key, name, log)
        if staged is None:
            log("ONE MAP INSTALL FAILED: " + pj)
            return 1
    import gsc_pool_check
    old = sorted(m for m in (os.listdir(mods) if os.path.isdir(mods) else []) if m.startswith("blackwing_import_"))
    cands = [staged] if staged else []
    r = gsc_pool_check.predict(root, cands, park=[] if staged else old)
    log(gsc_pool_check.format_report(r, verbose=False).split("\n")[0])
    for w in gsc_pool_check.warnings(root, cands, park=[] if staged else old):
        log(w)
    if r["refused"] and not force:
        log("NOT INSTALLED: the GSC pool would refuse %d script(s) (--force to install anyway)" % len(r["refused"]))
        return 1
    if dry_run:
        log("DRY RUN: would remove %s and install %s" % (", ".join("mods\\" + m for m in old) or "nothing",
                                                         staged or "nothing"))
        return 0
    if old:
        files = [os.path.join(dp, f) for m in old for dp, _dn, fs in os.walk(os.path.join(mods, m)) for f in fs]
        try:
            import bw_backup
            bid = bw_backup.backup(files, "map_pick", tool="map_import one_map_install")
            log("backed up %d files of %s (bw_backup %s)" % (len(files), ", ".join(old), bid))
        except Exception as e:  # noqa: BLE001 - never remove without a backup
            log("NOT INSTALLED: backup failed (%s)" % e)
            return 1
        for m in old:
            shutil.rmtree(os.path.join(mods, m))
            log("  removed mods\\%s" % m)
    if staged:
        shutil.copytree(staged, os.path.join(mods, ONE_MOD))
        log("installed mods\\%s = %s" % (ONE_MOD, key))
    if keys:
        bundle_stores(keys, on_key=key, selftest=False, tour=False, kronos=root)
    return 0


# ===================================================================================================== chunked level fit
# 11-30: a host's navmesh can be several patches far apart (Ashes: 3), while our maps are one big level. Chunking cuts a
# big level into connected groups of rooms (whole importer zones, merged up to a size), each its own "level" that the
# level fit places on its own patch. Neighbouring chunks are joined by a teleport pad at the cut (at a door when one
# crosses it: the pad then works only once that door is bought), and the cut border gets a fence on both sides.
CHUNK_CELLS = 800       # default chunk size in 128-unit cells (about 13M square units; Blackwing on Ashes: 1200 70%, 800 73%, 500 78%)


def _touch(a, b, gap=96.0):
    """shared border of two room boxes, also across a wall gap up to `gap` -> (axis of the border normal, coordinate of
    the middle of the gap, lo, hi) or None"""
    for ax, (lo_k, hi_k, olo, ohi) in enumerate((("x0", "x1", "y0", "y1"), ("y0", "y1", "x0", "x1"))):
        for c_a, c_b in ((a[hi_k], b[lo_k]), (b[hi_k], a[lo_k])):
            if -1.0 <= c_b - c_a <= gap:
                lo = max(a[olo], b[olo])
                hi = min(a[ohi], b[ohi])
                if hi - lo >= 32.0:
                    return ax, (c_a + c_b) / 2.0, lo, hi
    return None


def _free_spot(bb, walls, pt, clear=48.0, step=32.0):
    """the point of room box bb nearest pt that is `clear` away from every wall box (pad ends need open floor)"""
    def ok(x, y):
        for w in walls:
            if abs(x - w["center"][0]) < w["half"][0] + clear and abs(y - w["center"][1]) < w["half"][1] + clear:
                return False
        return True
    best = None
    nx = int((bb["x1"] - bb["x0"]) / step)
    ny = int((bb["y1"] - bb["y0"]) / step)
    for i in range(nx + 1):
        x = bb["x0"] + min(bb["x1"] - bb["x0"], i * step + step / 2.0)
        for j in range(ny + 1):
            y = bb["y0"] + min(bb["y1"] - bb["y0"], j * step + step / 2.0)
            d = (x - pt[0]) ** 2 + (y - pt[1]) ** 2
            if (best is None or d < best[0]) and ok(x, y):
                best = (d, x, y)
    if best is None:
        return pt
    return [best[1], best[2], pt[2]]


def _box_gap(a, b):
    dx = max(a["x0"] - b["x1"], b["x0"] - a["x1"], 0.0)
    dy = max(a["y0"] - b["y1"], b["y0"] - a["y1"], 0.0)
    return math.hypot(dx, dy)


def chunk_levels(proj, max_cells=CHUNK_CELLS, log=print, step=128.0):
    """split every level bigger than max_cells into chunks (new level numbers; the start chunk keeps level 0), add pads +
    fences at the cuts. Changes proj in place -> report dict"""
    rooms = proj["rooms"]
    by_id = {r["id"]: r for r in rooms}
    cells = {r["id"]: max(1, int(round((r["bounds"]["x1"] - r["bounds"]["x0"]) * (r["bounds"]["y1"] - r["bounds"]["y0"]) / step / step)))
             for r in rooms}
    lv_rooms = {}
    for r in rooms:
        lv_rooms.setdefault(r.get("level", 0), []).append(r)
    start = M.room_at(rooms, proj["anchor_bo3"][0], proj["anchor_bo3"][1])
    door_of = {}
    for d in proj["doors"]:
        o = [x for x in d.get("opens", []) if x in by_id]
        if len(o) >= 2:
            door_of[frozenset(o[:2])] = d
    next_level = max(lv_rooms) + 1
    rep = {"levels_split": [], "chunks": 0, "pads": 0, "fences": 0}
    # free 32-unit cells at player height with the doors open (the wall tiles of the current plan), so two touching
    # rooms only count as neighbours where a player can really step across their border
    plan0, cf0 = M.derive_plan(proj)
    blocked = set()
    cstep = 32.0
    for cx, cy, ex, ey, zlo, zhi, is_door, _r in M._tile_rects(plan0, cf0):
        if is_door:
            continue
        for ix in range(int(math.floor((cx - ex - 12) / cstep)), int(math.floor((cx + ex + 12) / cstep)) + 1):
            for iy in range(int(math.floor((cy - ey - 12) / cstep)), int(math.floor((cy + ey + 12) / cstep)) + 1):
                blocked.add((ix, iy, int(zlo // 64), int(zhi // 64)))
    bl2 = {}
    for ix, iy, zl, zh in blocked:
        bl2.setdefault((ix, iy), []).append((zl * 64, zh * 64 + 64))

    def free(x, y, fz):
        return not any(zl <= fz + 56 and zh >= fz + 30 for zl, zh in bl2.get((int(math.floor(x / cstep)), int(math.floor(y / cstep))), []))

    def walkable(a, b, t):
        ax, coord, lo, hi = t
        fa, fb = a["bounds"]["floor_z"], b["bounds"]["floor_z"]
        v = lo + cstep / 2.0
        while v < hi:
            if ax == 0:
                p1, p2 = (coord - 16.0, v), (coord + 16.0, v)
            else:
                p1, p2 = (v, coord - 16.0), (v, coord + 16.0)
            if free(p1[0], p1[1], fa) and free(p2[0], p2[1], fb) or free(p1[0], p1[1], fb) and free(p2[0], p2[1], fa):
                return True
            v += cstep
        return False
    new_pads = []
    for li, rl in sorted(lv_rooms.items()):
        total = sum(cells[r["id"]] for r in rl)
        if total <= max_cells:
            continue
        # room graph (touching boxes, floors within 96)
        adj = {r["id"]: [] for r in rl}
        edge = {}
        for i, a in enumerate(rl):
            for b in rl[i + 1:]:
                if abs(a["bounds"]["floor_z"] - b["bounds"]["floor_z"]) > 96:
                    continue
                # walkable neighbours only: boxes that touch (rooms across a wall gap are NOT joined: 11-30 chunks
                # built over walls were cut off inside), or a door between them
                t = _touch(a["bounds"], b["bounds"], gap=1.0)
                if t and not walkable(a, b, t):
                    t = None
                if not t and frozenset((a["id"], b["id"])) in door_of:
                    t = _touch(a["bounds"], b["bounds"], gap=160.0)
                if t:
                    adj[a["id"]].append(b["id"])
                    adj[b["id"]].append(a["id"])
                    edge[frozenset((a["id"], b["id"]))] = t
        # zones first: rooms of one importer zone stay together when they fit
        zone_rooms = {}
        for r in rl:
            zone_rooms.setdefault(r.get("zone", r["id"]), []).append(r["id"])
        assigned = {}
        chunks = []
        order = sorted(rl, key=lambda r: (r["id"] != start, -cells[r["id"]]))
        for seed in order:
            if seed["id"] in assigned:
                continue
            cid = len(chunks)
            members, size = [], 0
            frontier = [seed["id"]]
            while frontier:
                # prefer a neighbour of the same zone, then one NOT across a door, then the biggest
                frontier.sort(key=lambda x: (by_id[x].get("zone") != seed.get("zone"),
                                             any(frozenset((x, m)) in door_of for m in members), -cells[x]))
                rid = frontier.pop(0)
                if rid in assigned:
                    continue
                if members and size + cells[rid] > max_cells:
                    continue
                assigned[rid] = cid
                members.append(rid)
                size += cells[rid]
                for n in adj[rid]:
                    if n not in assigned and n not in frontier:
                        frontier.append(n)
            chunks.append(members)
        # tiny chunks (under a tenth) join a touching neighbour chunk when the sum fits
        for cid, mem in enumerate(chunks):
            sz = sum(cells[x] for x in mem)
            if not mem or sz >= max_cells / 10.0:
                continue
            nb = {}
            for x in mem:
                for n in adj[x]:
                    if assigned.get(n, cid) != cid:
                        nb[assigned[n]] = nb.get(assigned[n], 0) + 1
            for oc in sorted(nb, key=lambda c: -nb[c]):
                if sum(cells[x] for x in chunks[oc]) + sz <= max_cells * 1.2:
                    for x in mem:
                        assigned[x] = oc
                    chunks[oc].extend(mem)
                    chunks[cid] = []
                    break
        chunks = [c for c in chunks if c]
        if len(chunks) < 2:
            continue
        # level numbers: the chunk holding the start room keeps li
        lvl_of_chunk = {}
        for cid, mem in enumerate(chunks):
            if li == 0 and start in mem or (li != 0 and cid == 0):
                lvl_of_chunk[cid] = li
        for cid in range(len(chunks)):
            if cid not in lvl_of_chunk:
                lvl_of_chunk[cid] = next_level
                next_level += 1
        for cid, mem in enumerate(chunks):
            for x in mem:
                by_id[x]["level"] = lvl_of_chunk[cid]
                assigned[x] = cid
        rep["levels_split"].append([li, total, len(chunks)])
        rep["chunks"] += len(chunks)
        # cuts: one pad per chunk pair (at a door when one crosses, else the longest shared border); fences on every
        # cut border
        pair_edges = {}
        for key, t in edge.items():
            a, b = sorted(key)
            ca, cb = assigned[a], assigned[b]
            if ca == cb:
                continue
            pair_edges.setdefault(tuple(sorted((ca, cb))), []).append((a, b, t))
        # every chunk must reach the start chunk: join a cut-off group to the nearest room of the connected part
        links = {c: set() for c in range(len(chunks))}
        for (ca, cb) in pair_edges:
            links[ca].add(cb)
            links[cb].add(ca)
        root = assigned.get(start, 0) if li == 0 else 0
        while True:
            seen, todo = {root}, [root]
            while todo:
                c = todo.pop()
                for n in links[c]:
                    if n not in seen:
                        seen.add(n)
                        todo.append(n)
            rest = [c for c in range(len(chunks)) if c not in seen]
            if not rest:
                break
            best = None
            for c in rest:
                for x in chunks[c]:
                    for c2 in seen:
                        for y in chunks[c2]:
                            g = _box_gap(by_id[x]["bounds"], by_id[y]["bounds"])
                            if best is None or g < best[0]:
                                best = (g, x, y, c, c2)
            g, x, y, c, c2 = best
            bx, by_ = by_id[x]["bounds"], by_id[y]["bounds"]
            # a synthetic border between the two nearest rooms (pad only: no fence, they do not touch)
            if max(bx["x0"] - by_["x1"], by_["x0"] - bx["x1"]) >= max(bx["y0"] - by_["y1"], by_["y0"] - bx["y1"]):
                coord = (bx["x1"] + by_["x0"]) / 2.0 if bx["x1"] <= by_["x0"] else (by_["x1"] + bx["x0"]) / 2.0
                lo, hi = max(bx["y0"], by_["y0"]), min(bx["y1"], by_["y1"])
                if hi < lo:
                    lo = hi = (bx["y0"] + bx["y1"]) / 2.0
                t = (0, coord, lo, hi)
            else:
                coord = (bx["y1"] + by_["y0"]) / 2.0 if bx["y1"] <= by_["y0"] else (by_["y1"] + bx["y0"]) / 2.0
                lo, hi = max(bx["x0"], by_["x0"]), min(bx["x1"], by_["x1"])
                if hi < lo:
                    lo = hi = (bx["x0"] + bx["x1"]) / 2.0
                t = (1, coord, lo, hi)
            key = tuple(sorted((c, c2)))
            pair_edges.setdefault(key, []).append((x, y, t) if c < c2 else (y, x, t))
            links[c].add(c2)
            links[c2].add(c)
            rep["joined_far"] = rep.get("joined_far", 0) + 1
        for (ca, cb), lst in sorted(pair_edges.items()):
            pick = None
            for a, b, t in lst:
                d = door_of.get(frozenset((a, b)))
                if d is not None:
                    pick = (a, b, t, d)
                    break
            if pick is None:
                a, b, t = max(lst, key=lambda e: e[2][3] - e[2][2])
                pick = (a, b, t, None)
            a, b, t, d = pick
            ax, coord, lo, hi = t
            if assigned[a] != ca:
                a, b = b, a
            ra, rb = by_id[a]["bounds"], by_id[b]["bounds"]
            mid = (lo + hi) / 2.0
            if d is not None and hi - lo >= 96.0:
                c = d["trigger"]["center"]
                mid = c[1] if ax == 0 else c[0]
                mid = min(max(mid, lo + 48), hi - 48)
            # which way from a to b along the normal axis; each pad 96 inside its own room (clamped into the room)
            ca_c = (ra["x0"] + ra["x1"]) / 2.0 if ax == 0 else (ra["y0"] + ra["y1"]) / 2.0
            sgn = 1.0 if coord >= ca_c else -1.0

            def inside(pt, bb):
                return [min(max(pt[0], bb["x0"] + 24), bb["x1"] - 24), min(max(pt[1], bb["y0"] + 24), bb["y1"] - 24), pt[2]]
            ea = (ra["x1"] if sgn > 0 else ra["x0"]) if ax == 0 else (ra["y1"] if sgn > 0 else ra["y0"])
            eb = (rb["x0"] if sgn > 0 else rb["x1"]) if ax == 0 else (rb["y0"] if sgn > 0 else rb["y1"])
            if ax == 0:
                pa = inside([ea - sgn * 96.0, mid, ra["floor_z"] + 8], ra)
                pb = inside([eb + sgn * 96.0, mid, rb["floor_z"] + 8], rb)
            else:
                pa = inside([mid, ea - sgn * 96.0, ra["floor_z"] + 8], ra)
                pb = inside([mid, eb + sgn * 96.0, rb["floor_z"] + 8], rb)
            # pad ends are moved onto open floor after the fences exist (_free_spot)
            new_pads.append({"id": "cpad%d" % (len(new_pads) + 1), "a": pa, "b": pb, "room_a": a, "room_b": b,
                             "level_a": by_id[a]["level"], "level_b": by_id[b]["level"],
                             "why": "chunk cut" + (" at " + d["id"] if d else ""), "door": d["id"] if d else ""})
            rep["pads"] += 1
        for (ca, cb), lst in pair_edges.items():
            for a, b, t in lst:
                ax, coord, lo, hi = t
                if frozenset((a, b)) in door_of or hi - lo < 32.0 or frozenset((a, b)) not in edge:
                    continue            # the door's own slab closes it / a far link (pad only)
                # no fence over a doorway (a door trigger within 160 of the border segment)
                if any(abs((d["trigger"]["center"][0] if ax == 0 else d["trigger"]["center"][1]) - coord) < 160
                       and lo - 160 < (d["trigger"]["center"][1] if ax == 0 else d["trigger"]["center"][0]) < hi + 160
                       for d in proj["doors"]):
                    continue
                for rid in (a, b):
                    rb_ = by_id[rid]["bounds"]
                    inner = 1.0 if ((rb_["x0"] + rb_["x1"]) / 2.0 if ax == 0 else (rb_["y0"] + rb_["y1"]) / 2.0) > coord else -1.0
                    c0 = coord + inner * 16.0
                    z0, z1 = rb_["floor_z"] - 8.0, rb_["floor_z"] + 256.0
                    if ax == 0:
                        cen, half, fs = [c0, (lo + hi) / 2.0, (z0 + z1) / 2.0], [16.0, (hi - lo) / 2.0, (z1 - z0) / 2.0], [0, int(inner)]
                    else:
                        cen, half, fs = [(lo + hi) / 2.0, c0, (z0 + z1) / 2.0], [(hi - lo) / 2.0, 16.0, (z1 - z0) / 2.0], [1, int(inner)]
                    proj["walls"].append({"id": "cf%d" % (rep["fences"] + 1), "room": rid, "purpose": "wall",
                                          "targetname": "", "center": cen, "half": half, "yaw": 0.0, "band": [z0, z1],
                                          "src": "chunk fence", "kind": "imported", "floor_side": fs, "back_free": 96.0})
                    rep["fences"] += 1
        # every pad end on open floor of its room: the nearest spot 48+ clear of every wall box of that room
        wall_by_room = {}
        for w in proj["walls"]:
            wall_by_room.setdefault(w["room"], []).append(w)
        for pd in new_pads:
            for end, rk in (("a", "room_a"), ("b", "room_b")):
                if pd.get(end + "_ok"):
                    continue
                bb = by_id[pd[rk]]["bounds"]
                near = [w for w in proj["walls"]
                        if abs(w["center"][0] - (bb["x0"] + bb["x1"]) / 2.0) < w["half"][0] + (bb["x1"] - bb["x0"]) / 2.0 + 64
                        and abs(w["center"][1] - (bb["y0"] + bb["y1"]) / 2.0) < w["half"][1] + (bb["y1"] - bb["y0"]) / 2.0 + 64
                        and w["band"][0] <= bb["floor_z"] + 56 and w["band"][1] >= bb["floor_z"] + 30]
                pd[end] = _free_spot(bb, near, pd[end])
                pd[end + "_ok"] = True
        log("chunks: level %d (%d cells) -> %d chunks of at most %d cells, %d pads, fences so far %d" % (
            li, total, len(chunks), max_cells, rep["pads"], rep["fences"]))
    # pads that existed before: their ends follow the chunk of the room they stand in
    for pd in proj.get("pads", []):
        for end, lk in (("a", "level_a"), ("b", "level_b")):
            rid = M.room_at(rooms, pd[end][0], pd[end][1]) or M.nearest_room(rooms, pd[end][0], pd[end][1])
            if rid in by_id:
                pd[lk] = by_id[rid].get("level", pd[lk])
    proj.setdefault("pads", []).extend(new_pads)
    proj.setdefault("import", {})["chunks"] = rep
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    i = sp.add_parser("import")
    i.add_argument("mesh")
    i.add_argument("--name")
    i.add_argument("--title")
    i.add_argument("--units", default="auto", choices=["auto", "m", "cm", "in"])
    i.add_argument("--up", default="auto", choices=["auto", "y", "z"])
    i.add_argument("--floor-facing", default="auto", choices=["auto", "up", "down", "area"],
                   help="floor triangle winding; auto picks the dominant horizontal-face direction")
    i.add_argument("--markers")
    i.add_argument("--host", default="auto")
    i.add_argument("--margin", type=float, default=384.0)
    i.add_argument("--room", type=float, default=1024.0)
    i.add_argument("--no-fence", action="store_true")
    i.add_argument("--ground-plane", default="auto", choices=["auto", "on", "off"],
                   help="walkable host ground around the structure (auto: only when the mesh covers under half the area)")
    i.add_argument("--area", nargs=4, type=float, default=None, metavar=("X0", "Y0", "X1", "Y1"),
                   help="play area in game units (cuts big backdrops / terrain away)")
    i.add_argument("--out")
    i.add_argument("--wall-cells", type=int, default=3, help="thin walls grow to this many 32-unit cells away from the "
                   "floor (the host's thinnest tile / 32: Paradox / Ashes 3, Totenreich 5)")
    b = sp.add_parser("build")
    b.add_argument("project")
    b.add_argument("--no-compile", action="store_true")
    b.add_argument("--mod-dir")
    b.add_argument("--level-fit", action="store_true", help="place every level on its own best host navmesh patch "
                   "(separate pack <name>_lf, project data/maps/<map>_lf.json; staging only)")
    b.add_argument("--chunk", type=int, nargs="?", const=CHUNK_CELLS, default=0, metavar="CELLS",
                   help="with --level-fit: cut levels bigger than CELLS 128-unit cells (default %d) into chunks joined "
                   "by pads, each fitted on its own host patch" % CHUNK_CELLS)
    b.add_argument("--host", help="build on this host map (auto anchor there first)")
    b.add_argument("--arena", help="survival arena (data/maps/host_arenas.json: farm, castle, ...): the start goes there")
    b.add_argument("--out-name", help="project / pack key of the level-fit result (default <map>_lf)")
    b.add_argument("--anchor", help='BO7 "x y z" where the BO3 start lands (after --host)')
    s = sp.add_parser("switch")
    s.add_argument("project")
    s.add_argument("what", choices=["on", "off", "status"])
    s.add_argument("--selftest", action="store_true", help="with on: the pack tests itself once (walls, door, pad, "
                   "navmesh) and writes one summary line to dvar geo_<name>_dbg")
    fp = sp.add_parser("from-project", help="generic import project from a Map Maker project of our BO3 room data")
    fp.add_argument("project")
    fp.add_argument("--name", required=True)
    fp.add_argument("--title")
    fp.add_argument("--models", help="folder of the export's model OBJs (props get BO7 stand-ins by shape + size)")
    fp.add_argument("--host", default="levelfit", help="levelfit (best host after the per-level fit) | auto (whole-map "
                    "fit) | <bo7 map>")
    me = sp.add_parser("markers-from-export", help="add our BO3 export's perks / wall-buys / box / PaP to a markers file")
    me.add_argument("export_dir")
    me.add_argument("--markers", help="markers file to start from")
    me.add_argument("--out", required=True)
    bu = sp.add_parser("bundle", help="several built import projects (their _lf json) in ONE script for the map selector")
    bu.add_argument("projects", nargs="+")
    bu.add_argument("--name", default=BUNDLE_NAME)
    bu.add_argument("--no-compile", action="store_true")
    bu.add_argument("--part-max", type=int, default=BUNDLE_PART_MAX, help="bytes of GSC per script (split above)")
    bu.add_argument("--no-cache", action="store_true", help="rebuild every pack (ignore the stale-proof pack cache)")
    bs = sp.add_parser("bundle-switch", help="install / park the bundle (stores run 0: the menu's dvar switches a map on)")
    bs.add_argument("what", choices=["on", "off", "selftest", "one", "sizes"],
                    help="one = install ONLY --key as its own mod (GSC pool, 12-01); --key none = no imported map. "
                         "sizes = compiled bytes of every pack -> bundle.json")
    bs.add_argument("--key", help="with selftest / one: the pack (e.g. imp_giant_farm)")
    bs.add_argument("--dry-run", action="store_true", help="with one: stage + pool check only")
    bs.add_argument("--force", action="store_true", help="with one: install even if the pool check refuses")
    bs.add_argument("--no-tour", action="store_true")
    bs.add_argument("--name", default=BUNDLE_NAME)
    hf = sp.add_parser("hostfit", help="per-host table: whole-map fit and per-level fit (dead zones avoided)")
    hf.add_argument("project")
    hf.add_argument("--apply", action="store_true", help="switch the project to the best host (level fit) and save")
    hf.add_argument("--chunk", type=int, nargs="?", const=CHUNK_CELLS, default=0, metavar="CELLS",
                    help="chunk big levels first (as build --chunk)")
    a = ap.parse_args()
    if a.cmd == "from-project":
        proj = from_project(a.project, a.name, a.title)
        if a.host == "levelfit":
            t = host_fit_table(proj)
            if t:
                set_host(proj, t[0][1], t[0][2])
                print("best host after the per-level fit: %s" % t[0][1])
        elif a.host != "auto":
            pick_host(proj, a.host)
        if a.models:
            match_project_props(proj, a.models)
        fit_rooms(proj)
        print(M.save_project(proj, os.path.join(M.MAPS_DIR, proj["map"] + ".json")))
        return 0
    if a.cmd == "bundle":
        return 0 if build_bundle(a.projects, a.name, a.no_compile, part_max=a.part_max, use_cache=not a.no_cache) else 1
    if a.cmd == "bundle-switch":
        if a.what == "selftest":
            if not a.key:
                raise SystemExit("bundle-switch selftest --key <pack key>")
            return bundle_selftest(a.key, not a.no_tour, a.name)
        if a.what == "sizes":
            return 0 if bundle_sizes(a.name) else 1
        if a.what == "one":
            if not a.key:
                raise SystemExit("bundle-switch one --key <pack key | none>")
            return one_map_install(a.key, a.name, dry_run=a.dry_run, force=a.force)
        if a.what == "on":
            print("NOTE 12-01: the whole bundle overfills the Kronos 4 MB GSC pool (menu / perks / forge refused). "
                  "Prefer: bundle-switch one --key <pack>  (tools\\gsc_pool_check.py shows the prediction)")
        return bundle_switch(a.what, a.name)
    if a.cmd == "markers-from-export":
        markers_from_export(a.export_dir, a.markers, a.out)
        print(a.out)
        return 0
    if a.cmd == "hostfit":
        proj = M.load_project(a.project)
        t = host_fit_table(proj, chunk=a.chunk)
        if a.apply and t and t[0][1] != proj["bo7map"]:
            set_host(proj, t[0][1], t[0][2])
            print("host switched to %s; props keep their old stand-ins (re-import for new ones)" % t[0][1])
            print(M.save_project(proj, a.project))
        return 0
    if a.cmd == "import":
        proj = import_mesh(a.mesh, a.name, a.title, a.units, a.up, a.markers, a.host, a.margin, not a.no_fence,
                           a.room, floor_facing=a.floor_facing, area=a.area, ground_plane=a.ground_plane,
                           wall_cells=a.wall_cells)
        fit_rooms(proj)
        print(M.save_project(proj, a.out))
        return 0
    proj = M.load_project(a.project)
    if a.cmd == "build":
        region = None
        if a.arena:
            ahost, ar = M.arena_info(a.arena, a.host)
            if not ar or not ar.get("center"):
                raise SystemExit("arena %s: no centre yet (run the v1.1 geo probe in that Survival match, or set it in "
                                 "data/maps/host_arenas.json)" % a.arena)
            a.host = a.host or ahost
            region = (ar["center"][0], ar["center"][1], float(ar.get("radius", 2000)))
            print("arena %s on %s: centre %s, radius %d (%s)" % (a.arena, ahost, [int(v) for v in ar["center"]],
                                                                 region[2], ar.get("center_from", "file")))
        if a.host and (a.host != proj.get("bo7map") or region):
            proj["bo7map"] = a.host
            res = M.auto_anchor(proj, flat_tol=IMPORT_FLAT_TOL, region=region)
            if res is None:
                raise SystemExit("no probe navmesh for %s" % a.host)
            set_host(proj, a.host, res)
            print("host %s, auto anchor %s" % (a.host, proj["anchor_bo7"]))
            # stand-ins were matched for the old host: keep only props loadable on this one (re-import to re-match)
            try:
                ok_models = geo.forge_loadable(a.host)
            except Exception:  # noqa: BLE001
                ok_models = None
            if ok_models:
                gone = 0
                for pr in proj.get("props", []):
                    if pr.get("bo7_model") and pr["bo7_model"] not in ok_models:
                        pr["bo7_model_spare"], pr["bo7_model"] = pr["bo7_model"], ""
                        gone += 1
                print("props: %d stand-ins not loadable on %s dropped (re-import to match new ones)" % (gone, a.host))
        if a.anchor:
            proj["anchor_bo7"] = [float(v) for v in a.anchor.replace(",", " ").split()][:3]
            print("anchor set to %s" % proj["anchor_bo7"])
        if getattr(a, "level_fit", False):
            import copy as _copy
            proj = _copy.deepcopy(proj)
            if a.chunk:
                chunk_levels(proj, a.chunk)
            level_fit(proj, region=region)
            if region:
                proj.setdefault("import", {})["arena"] = {"name": a.arena, "center": list(region[:2]), "radius": region[2]}
            proj["map"] = key_of(a.out_name) if a.out_name else proj["map"] + "_lf"
            proj["title"] = proj["title"] + " (per-level host fit)"
            a.project = M.save_project(proj, os.path.join(M.MAPS_DIR, proj["map"] + ".json"))
            print(a.project)
        return 0 if build_pack(proj, a.no_compile, a.mod_dir, project_path=a.project) else 1
    return switch(proj, a.what, getattr(a, "selftest", False))


if __name__ == "__main__":
    sys.exit(main())
