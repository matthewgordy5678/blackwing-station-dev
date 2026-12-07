r"""bo3_room_to_bo7_geo.py - OUR OWN BO3 -> BO7 map port tool, phase 1 + 1b (geometry + collision layer).

Built from scratch for Blackwing Station / Mustafar / Harvest Feast (no community port tool, nothing downloaded).
See docs\own_map_port_tool.md for the research behind every choice.

What it does
  geo     Reads the REAL BO3 brushes of one or more rooms (Radiant .map source, convex brush planes), turns every
          structural / clip / door brush into an oriented collision box, and covers each box with BO7 "brush clones":
          invisible script_models that get the collision of one of the host map's own script_brushmodels through
          clonebrushmodeltoscriptmodel() (the call Forge / Phantom use; BO7 props have no collision of their own).
          Writes a JSON plan, a top-down PNG fit check and a self-contained Kronos GSC loader (room streaming,
          entity cap, doors by dvar or by the visible layer's play mode). Every brush is tiled once and whole;
          a whole-plan check samples every BO3 collision box against all tiles. Anchor = the visible layer's.
  probe   Writes the in-game half: a GSC that measures what the host map really offers (every script_brushmodel and
          its size = the tile catalog, clone / scale / rotation / navmesh-carve tests, which Forge props block,
          and a navmesh height grid). Results land in kronos\geo_port_probe\<map>.json via nengine_store_save.
          Phase 1b: one variant per host map + a ready Kronos test mod (--mod-dir), automatic tour with
          dvar geo_probe auto (teleports the host to 2 more open spots), Settings row BLACKWING_GEOPROBE.rows.
  survey  Reads that probe JSON (all spots merged): navmesh coverage, the largest flat walkable rectangle, and the best anchor +
          rotation for a BO3 map's footprint. Writes JSON + PNG.
  selftest  Offline checks (rotation convention, tiler coverage, survey analyzer on a synthetic grid).

Usage (Python 3.12 has Pillow on this PC; Python 3.15 does not - the PNG step is skipped without Pillow):
  py -3.12 -I tools\bo3_room_to_bo7_geo.py geo --map blackwing --rooms spawn_bay [--catalog <probe json>|assumed]
        [--props] [--scale-ok] [--picket 16] [--sink 8] [--cap 256] [--gsc-out <dir>] [--anchor-bo3 "x y z"]
  py -3.12 -I tools\bo3_room_to_bo7_geo.py probe --bo7map zm_sat_ruby,zm_sat_firefly,zm_sat_hornet [--mod-dir <mod>]
  py -3.12 -I tools\bo3_room_to_bo7_geo.py survey <kronos\geo_port_probe\zm_sat_ruby.json> --map harvest
  py -3.12 -I tools\bo3_room_to_bo7_geo.py selftest

Read only: the BO3 .map sources, D:\zm_bo7_map_export, Forge's model list. Writes only under blackwing_bo7_prototype
(data\geo_port\, scripts\geo_port\), --gsc-out / --mod-dir when given, and the compile scratch dir
(BO3BO7_COMPILE_DIR or %TEMP%\bo3_room_to_bo7_geo). The compile check also audits builtins against Forge / Phantom.

Kronos GSC rules baked into the generated scripts: no literal 0 anywhere (int("0")), arrays built by append,
state on level fields (locals do not survive a script call), no cross-file calls, #using lines, no physicstrace /
vectortoangles / getdvarstring.

FIXES (bo3_room_geo_fixes, 2026-12-01 -- see patches/bo3_room_to_bo7_geo_fixes.patch, for Claude to merge):
  MAPS/hosts are configurable (--maps-config) and every host is labelled PROVISIONAL until the probe/survey
  verifies it; fit_footprint() falls back to a pure-stdlib path without numpy; builtin_audit() is SKIPPED
  (never a failure) when Forge/Phantom are not installed; forge_loadable() raises the named
  ForgePoolMissingError (never a raw traceback) and probe has --no-forge. (Muse's FIX 5, a spec for a "missing"
  prepare_hina_input.py, was not merged: tools\prepare_hina_input.py exists on the main PC.)
"""
import argparse, glob, itertools, json, math, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
OUT_DATA = os.path.join(PROTO, "data", "geo_port")
OUT_GSC = os.path.join(PROTO, "scripts", "geo_port")
sys.path.insert(0, HERE) if HERE not in sys.path else None  # PORTABLE TOOLS 11-30: folders from tools\bw_paths.py
import bw_paths  # noqa: E402
from bo7_native.modular_room_adapter import (MapCoordinateTransform, resolve_map_source_anchor)  # noqa: E402
EXPORT = bw_paths.map_export()
MAP_DIRS = [d for d in (os.path.join(bw_paths.bo3_project(), "map_source", "zm"),
                        os.path.join(bw_paths.bo3_tools_root(), "map_source", "zm") if bw_paths.bo3_tools_root() else "") if d]
KRONOS = bw_paths.kronos()
ACTS = os.path.join(KRONOS, "tools", "acts.exe")
try:  # bw_paths (tools exe): workbench / Kronos folders from the shared settings; unchanged when run as .py
    sys.path.insert(0, HERE) if HERE not in sys.path else None
    import bw_paths
    PROTO = bw_paths.workbench()
    KRONOS = bw_paths.kronos()
    OUT_DATA = os.path.join(PROTO, "data", "geo_port")
    OUT_GSC = os.path.join(PROTO, "scripts", "geo_port")
    ACTS = bw_paths.acts() or os.path.join(KRONOS, "tools", "acts.exe")
except ImportError:
    pass
POOL_LUA = os.path.join(KRONOS, "mods", "forge_tool", "lua", "zm_builder_models_post.lua")

MAPS = {  # key -> (.map file, export folder, provisional BO7 host map; the probe/survey decides for real)
    "blackwing": ("zm_battlefront_outbreak.map", "blackwing", "zm_sat_ruby"),
    "mustafar": ("zm_battlefront_mustafar.map", "mustafar", "zm_sat_hornet"),
    "harvest": ("zm_harvest_feast.map", "harvest", "zm_sat_firefly"),
}
MAP_ALIASES = {"harvest_feast": "harvest", "outbreak": "blackwing", "zm_battlefront_outbreak": "blackwing",
               "zm_battlefront_mustafar": "mustafar", "zm_harvest_feast": "harvest"}

# FIX 1 (bo3_room_geo_fixes): the map/host list is configurable and hosts are labelled provisional.
# The 3 entries above stay as the defaults; a JSON config (--maps-config, see maps.example.json) can add
# maps (e.g. kino, origins) or change a host without editing this file. A host is "provisional" until the
# probe/survey verifies it -- never present a provisional host as verified in plans, GSC or console output.
DEFAULT_MAPS = dict(MAPS)
DEFAULT_MAP_ALIASES = dict(MAP_ALIASES)
MAP_HOST_STATUS = {k: "provisional" for k in MAPS}
PROVISIONAL_HOST_NOTE = "PROVISIONAL host -- not probe-verified; the probe/survey decides for real"


def host_label(host, status="provisional"):
    return "%s (verified by probe/survey)" % host if status == "verified" else "%s (%s)" % (host, PROVISIONAL_HOST_NOTE)


def load_maps_config(path):
    """Load a JSON maps config into MAPS / MAP_ALIASES / MAP_HOST_STATUS (in place, so resolve_map(),
    map_source(), load_room() and run_geo() all see it). Shape: {"maps": {"kino": {"map_file": ...,
    "export_dir": ..., "host": ..., "host_status": "provisional"|"verified", "aliases": [...]}, ...},
    "aliases": {...}} -- or the original 3-item list form ["map_file", "export_dir", "host"]."""
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError("maps config must be a JSON object")
    for key, entry in (raw.get("maps") or {}).items():
        if isinstance(entry, (list, tuple)):
            if len(entry) != 3 or not all(isinstance(x, str) and x for x in entry):
                raise ValueError("map %r: list form must be [map_file, export_dir, host] strings" % key)
            MAPS[key] = tuple(entry)
            MAP_HOST_STATUS[key] = "provisional"
        elif isinstance(entry, dict):
            for field in ("map_file", "export_dir", "host"):
                if not isinstance(entry.get(field), str) or not entry.get(field):
                    raise ValueError("map %r: missing/non-string %r" % (key, field))
            status = entry.get("host_status", "provisional")
            if status not in ("provisional", "verified"):
                raise ValueError("map %r: host_status must be 'provisional' or 'verified', got %r" % (key, status))
            MAPS[key] = (entry["map_file"], entry["export_dir"], entry["host"])
            MAP_HOST_STATUS[key] = status
            for alias in entry.get("aliases") or []:
                MAP_ALIASES[alias] = key
        else:
            raise ValueError("map %r: entry must be an object or a 3-item list" % key)
    for alias, target in (raw.get("aliases") or {}).items():
        if target not in MAPS:
            raise ValueError("alias %r points at unknown map %r" % (alias, target))
        MAP_ALIASES[alias] = target

# ---------------------------------------------------------------- materials
# BO3 clip variants that do NOT block players: not ported.
CLIP_NONBLOCK = ("clip_missile", "clip_bullet", "clip_vehicle", "clip_foliage", "clip_water", "clip_nosight",
                 "clip_ai_only_nosight", "clip_sight")
# BO3 tool volumes: no geometry at all.
NONSOLID = ("volume", "trigger", "portal", "sky", "hint", "origin", "umbra", "sun_volume", "exposure", "fog",
            "lightgrid", "probe", "traverse", "mantle", "reflection", "water", "decal", "shadow")


def mat_kind(m):
    """vis = visible structural face, caulk = invisible structural, clip = invisible player/zombie collision,
    none = not geometry (tool volume or a clip that does not block players)."""
    m = m.lower()
    if m.startswith(CLIP_NONBLOCK):
        return "none"
    if m.startswith("clip") or m in ("playerclip", "monsterclip"):
        return "clip"
    if m.startswith(NONSOLID):
        return "none"
    if m.startswith(("caulk", "nodraw")):
        return "caulk"
    return "vis"


# ---------------------------------------------------------------- vector helpers
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def norm(a):
    l = math.sqrt(dot(a, a))
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-12 else (0.0, 0.0, 0.0)


def det3(m):
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))


def solve3(n1, d1, n2, d2, n3, d3):
    m = (n1, n2, n3)
    D = det3(m)
    if abs(D) < 1e-9:
        return None
    c23, c31, c12 = cross(n2, n3), cross(n3, n1), cross(n1, n2)
    return mul(add(add(mul(c23, d1), mul(c31, d2)), mul(c12, d3)), 1.0 / D)


# IW / Quake angle convention used by GSC: angles = (pitch, yaw, roll), R = Rz(yaw) * Ry(pitch) * Rx(roll),
# forward = R * (1,0,0) (pitch > 0 = nose down), left = R * (0,1,0) (right = -left), up = R * (0,0,1).
def angles_matrix(p, y, r):
    cp, sp = math.cos(math.radians(p)), math.sin(math.radians(p))
    cy, sy = math.cos(math.radians(y)), math.sin(math.radians(y))
    cr, sr = math.cos(math.radians(r)), math.sin(math.radians(r))
    rz = ((cy, -sy, 0.0), (sy, cy, 0.0), (0.0, 0.0, 1.0))
    ry = ((cp, 0.0, sp), (0.0, 1.0, 0.0), (-sp, 0.0, cp))   # +pitch tips forward (x) down (-z)
    rx = ((1.0, 0.0, 0.0), (0.0, cr, -sr), (0.0, sr, cr))
    def mm(a, b):
        return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))
    return mm(mm(rz, ry), rx)


def mvec(m, v):
    return (dot(m[0], v), dot(m[1], v), dot(m[2], v))


def rot_z(v, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


# The 6 ways a box primitive can be laid on a box (axis permutations), each as one angle triple.
def perm_angles():
    out = {}
    for p, y, r in itertools.product((0, 90), (0, 90), (0, 90)):
        m = angles_matrix(p, y, r)
        # column j of m = where primitive axis j goes. perm[i] = primitive axis that ends up along world axis i
        perm = tuple(max(range(3), key=lambda j: abs(m[i][j])) for i in range(3))
        if perm not in out:
            out[perm] = (p, y, r)
    return out


PERMS = perm_angles()


# ---------------------------------------------------------------- .map parsing
PLANE_RE = re.compile(r"\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)\s*"
                      r"\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)\s*"
                      r"\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)\s*(\S+)")
KV_RE = re.compile(r'^\s*"([^"]*)"\s+"([^"]*)"\s*$')


def parse_map(path):
    """-> list of entities {keys:{}, brushes:[[(p1,p2,p3,material), ...], ...], index}"""
    ents, depth, cur, brush, skip = [], 0, None, None, False
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            if s == "{":
                depth += 1
                if depth == 1:
                    cur = {"keys": {}, "brushes": [], "index": len(ents)}
                elif depth == 2:
                    brush, skip = [], False
                continue
            if s == "}":
                if depth == 2 and brush is not None and not skip and len(brush) >= 4:
                    cur["brushes"].append(brush)
                if depth == 1 and cur is not None:
                    ents.append(cur)
                    cur = None
                depth -= 1
                brush = None if depth < 2 else brush
                continue
            if depth == 1:
                m = KV_RE.match(s)
                if m:
                    cur["keys"][m.group(1)] = m.group(2)
            elif depth == 2:
                if s.startswith(("curve", "mesh", "patch")):
                    skip = True
                    continue
                m = PLANE_RE.match(s)
                if m and not skip:
                    v = [float(x) for x in m.groups()[:9]]
                    brush.append(((v[0], v[1], v[2]), (v[3], v[4], v[5]), (v[6], v[7], v[8]), m.group(10)))
    return ents


def brush_solid(faces):
    """Convex brush from its planes -> dict with verts, planes, aabb (or None if degenerate)."""
    def planes_for(sign):
        out = []
        for p1, p2, p3, mat in faces:
            n = norm(cross(sub(p3, p1), sub(p2, p1)))
            if sign < 0:
                n = mul(n, -1.0)
            if n == (0.0, 0.0, 0.0):
                continue
            out.append((n, dot(n, p1), mat))
        return out
    for sign in (1, -1):
        pl = planes_for(sign)
        verts = []
        for a, b, c in itertools.combinations(range(len(pl)), 3):
            x = solve3(pl[a][0], pl[a][1], pl[b][0], pl[b][1], pl[c][0], pl[c][1])
            if x is None:
                continue
            if all(dot(n, x) <= d + 0.05 for n, d, _m in pl):
                key = tuple(round(t, 2) for t in x)
                if key not in verts:
                    verts.append(key)
        if len(verts) >= 4:
            lo = tuple(min(v[i] for v in verts) for i in range(3))
            hi = tuple(max(v[i] for v in verts) for i in range(3))
            if min(hi[i] - lo[i] for i in range(3)) > 0.01:
                return {"planes": pl, "verts": verts, "lo": lo, "hi": hi}
    return None


def face_area(n, d, verts):
    on = [v for v in verts if abs(dot(n, v) - d) < 0.1]
    if len(on) < 3:
        return 0.0, on
    c = tuple(sum(v[i] for v in on) / len(on) for i in range(3))
    u = norm(sub(on[0], c))
    w = cross(n, u)
    on.sort(key=lambda v: math.atan2(dot(sub(v, c), w), dot(sub(v, c), u)))
    a = (0.0, 0.0, 0.0)
    for i in range(len(on)):
        a = add(a, cross(on[i], on[(i + 1) % len(on)]))
    return abs(dot(a, n)) / 2.0, on


def fit_box(solid):
    """Oriented (yaw only) box around a convex brush + fill ratio + slope info."""
    verts, pl = solid["verts"], solid["planes"]
    areas = [(face_area(n, d, verts)[0], n) for n, d, _m in pl]
    vert_faces = [(a, n) for a, n in areas if abs(n[2]) < 0.1 and a > 1.0]
    yaw = 0.0
    if vert_faces:
        a, n = max(vert_faces, key=lambda t: t[0])
        yaw = math.degrees(math.atan2(n[1], n[0])) % 90.0
        if yaw > 89.9 or yaw < 0.1:
            yaw = 0.0
    loc = [rot_z(v, -yaw) for v in verts]
    lo = [min(v[i] for v in loc) for i in range(3)]
    hi = [max(v[i] for v in loc) for i in range(3)]
    hs = [(hi[i] - lo[i]) / 2.0 for i in range(3)]
    cl = [(hi[i] + lo[i]) / 2.0 for i in range(3)]
    center = rot_z(tuple(cl), yaw)
    interior = tuple(sum(v[i] for v in verts) / len(verts) for i in range(3))
    vol = sum(a * abs(d - dot(n, interior)) / 3.0 for (a, n), (_n, d, _m) in zip(areas, pl))
    box_vol = 8.0 * hs[0] * hs[1] * hs[2]
    slope = max([math.degrees(math.acos(min(1.0, n[2]))) for a, n in areas if 0.17 < n[2] < 0.985 and a > 1.0] or [0.0])
    return {"center": center, "half": hs, "yaw": yaw, "fill": (vol / box_vol) if box_vol > 0 else 0.0,
            "slope": slope}


# ---------------------------------------------------------------- room selection + classification
def resolve_map(key):
    key = MAP_ALIASES.get(key, key)
    if key not in MAPS:
        sys.exit("unknown map %r (known: %s)" % (key, ", ".join(MAPS)))
    return key


def map_source(key):
    fn = MAPS[key][0]
    for d in MAP_DIRS:
        p = os.path.join(d, fn)
        if os.path.isfile(p):
            return p
    sys.exit("no BO3 map source %s in %s" % (fn, MAP_DIRS))


def load_room(key, room):
    p = os.path.join(EXPORT, MAPS[key][1], "rooms", room, "room.json")
    if not os.path.isfile(p):
        sys.exit("no room export %s" % p)
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def all_rooms(key):
    out = []
    for p in sorted(glob.glob(os.path.join(EXPORT, MAPS[key][1], "rooms", "*", "room.json"))):
        r = os.path.basename(os.path.dirname(p))
        if r != "_outside":
            out.append(r)
    return out


def map_brushes(path):
    """Every solid brush of the map: worldspawn + brush entities (doors = script_brushmodel)."""
    out = []
    for e in parse_map(path):
        cls = e["keys"].get("classname", "")
        if cls not in ("worldspawn", "script_brushmodel", "func_group", "script_model") and not cls.startswith("func_"):
            continue
        for bi, faces in enumerate(e["brushes"]):
            kinds = [mat_kind(f[3]) for f in faces]
            if all(k == "none" for k in kinds):
                continue
            if all(k in ("clip", "none") for k in kinds):
                kind = "clip"
            elif any(k == "vis" for k in kinds):
                kind = "vis"
            else:
                kind = "caulk"
            if cls == "script_brushmodel":
                kind = "door"
            mats = sorted(set(f[3] for f in faces if mat_kind(f[3]) == "vis")) or sorted(set(f[3] for f in faces))
            out.append({"ent": e["index"], "brush": bi, "classname": cls, "kind": kind, "faces": faces,
                        "targetname": e["keys"].get("targetname", ""), "materials": mats[:4]})
    return out


def classify(box, kind, bounds):
    """-> purpose: host_floor | ceiling | platform | wall | block | door (+ needs_collision)."""
    hx, hy, hz = box["half"]
    cz = box["center"][2]
    top, bot = cz + hz, cz - hz
    floor_z, ceil_z = bounds["floor_z"], bounds["ceiling_z"]
    if kind == "door":
        return "door"
    if hz * 2 <= 48 and hz < 0.5 * min(hx, hy):
        if top <= floor_z + 8:
            return "host_floor"
        if bot >= ceil_z - 8:
            return "ceiling"
        return "platform"
    if top <= floor_z + 8:
        return "host_floor"
    if bot >= ceil_z - 8:
        return "ceiling"
    if min(hx, hy) * 2 <= 48 and max(hx, hy) >= 2 * min(hx, hy):
        return "wall"
    return "block"


def select_room_boxes(brushes, bounds, margin=24.0, clip_to=None):
    """brushes touching the room. Axis-aligned boxes are clipped to the room (or to clip_to = the joint area of all
    selected rooms, so a wall that runs on into the next room keeps its whole length)."""
    x0, y0, x1, y1 = bounds["x0"] - margin, bounds["y0"] - margin, bounds["x1"] + margin, bounds["y1"] + margin
    z0, z1 = bounds["floor_z"] - 64, bounds["ceiling_z"] + 64
    cb = clip_to or bounds
    cx0, cy0, cx1, cy1 = cb["x0"] - margin, cb["y0"] - margin, cb["x1"] + margin, cb["y1"] + margin
    cz0, cz1 = cb["floor_z"] - 64, cb["ceiling_z"] + 64
    out = []
    for b in brushes:
        s = b.get("_solid")
        if s is None:
            s = brush_solid(b["faces"])
            b["_solid"] = s or False
        if not s:
            continue
        lo, hi = s["lo"], s["hi"]
        if hi[0] <= x0 or lo[0] >= x1 or hi[1] <= y0 or lo[1] >= y1 or hi[2] <= z0 or lo[2] >= z1:
            continue
        box = fit_box(s)
        if box["yaw"] == 0.0:
            # axis aligned: clip big slabs to the room region so a 30 000-unit floor does not dominate
            clo = [max(lo[0], cx0), max(lo[1], cy0), max(lo[2], cz0)]
            chi = [min(hi[0], cx1), min(hi[1], cy1), min(hi[2], cz1)]
            box["center"] = tuple((clo[i] + chi[i]) / 2.0 for i in range(3))
            box["half"] = [(chi[i] - clo[i]) / 2.0 for i in range(3)]
        out.append(dict(b, box=box))
    return out


def brush_owner(box, rooms, rb):
    """the room that tiles a brush: holds its centre in x/y, at that height (Mustafar's rooms overlap in x/y on
    different levels); else the nearest room."""
    cx, cy, cz = box["center"]
    best, bestk = None, None
    for r in rooms:
        b = rb[r]
        dx = max(b["x0"] - cx, 0.0, cx - b["x1"])
        dy = max(b["y0"] - cy, 0.0, cy - b["y1"])
        dz = 0.0 if b["floor_z"] - 64 <= cz <= b["ceiling_z"] + 64 else min(abs(cz - b["floor_z"]), abs(cz - b["ceiling_z"]))
        k = (math.hypot(dx, dy) + dz, abs(cz - b["floor_z"]))
        if bestk is None or k < bestk:
            best, bestk = r, k
    return best


def merge_boxes(sel, tol=1.0):
    """BO3 walls are often cut into several brushes (pieces around a door, header strips). Two axis-aligned boxes
    of the same kind that match on two axes and touch on the third become one box -> fewer, longer tiles."""
    items = [dict(b) for b in sel]
    changed = True
    while changed:
        changed = False
        for i in range(len(items)):
            a = items[i]
            ba = a["box"]
            if a["kind"] == "door" or ba["yaw"] != 0.0 or ba["fill"] < 0.85:
                continue
            for j in range(i + 1, len(items)):
                b = items[j]
                bb = b["box"]
                if b["kind"] != a["kind"] or bb["yaw"] != 0.0 or bb["fill"] < 0.85:
                    continue
                lo_a = [ba["center"][k] - ba["half"][k] for k in range(3)]
                hi_a = [ba["center"][k] + ba["half"][k] for k in range(3)]
                lo_b = [bb["center"][k] - bb["half"][k] for k in range(3)]
                hi_b = [bb["center"][k] + bb["half"][k] for k in range(3)]
                same = [abs(lo_a[k] - lo_b[k]) <= tol and abs(hi_a[k] - hi_b[k]) <= tol for k in range(3)]
                if sum(same) != 2:
                    continue
                k = same.index(False)
                if lo_b[k] > hi_a[k] + tol or lo_a[k] > hi_b[k] + tol:
                    continue
                lo = [min(lo_a[m], lo_b[m]) for m in range(3)]
                hi = [max(hi_a[m], hi_b[m]) for m in range(3)]
                nb = dict(ba, center=tuple((lo[m] + hi[m]) / 2.0 for m in range(3)),
                          half=[(hi[m] - lo[m]) / 2.0 for m in range(3)], fill=1.0, slope=max(ba["slope"], bb["slope"]))
                items[i] = dict(a, box=nb, brush="%s+%s" % (a["brush"], b["brush"]) if b["ent"] == a["ent"]
                                else "%s+e%s_b%s" % (a["brush"], b["ent"], b["brush"]),
                                materials=sorted(set(a["materials"]) | set(b["materials"]))[:4])
                del items[j]
                changed = True
                break
            if changed:
                break
    return items


MERGE_Z_TOL = 4.0       # bottoms / tops within this after the height cap
MERGE_SLOT = 24.0       # a slot narrower than a player (capsule ~30) between two wall pieces is closed by the merge
MERGE_THICK = 8.0       # a merged wall may get this much thicker than its thickest piece (never over 48)


def _lohi(r):
    return ([r["_c"][k] - r["_h"][k] for k in range(3)], [r["_c"][k] + r["_h"][k] for k in range(3)])


def _merge_ok(a, b):
    if a["purpose"] != b["purpose"] or a["purpose"] not in ("wall", "block"):
        return False
    if a["yaw"] != 0.0 or b["yaw"] != 0.0 or a["fill"] < 0.85 or b["fill"] < 0.85:
        return False
    la, ha = _lohi(a)
    lb, hb = _lohi(b)
    if abs(la[2] - lb[2]) > MERGE_Z_TOL or abs(ha[2] - hb[2]) > MERGE_Z_TOL:
        return False
    if a["purpose"] == "wall":
        ta = 0 if a["_h"][0] < a["_h"][1] else 1
        tb = 0 if b["_h"][0] < b["_h"][1] else 1
        if ta != tb:
            return False
        L = 1 - ta
        thick = max(ha[ta], hb[ta]) - min(la[ta], lb[ta])
        if thick > min(48.0, max(ha[ta] - la[ta], hb[ta] - lb[ta]) + MERGE_THICK):
            return False
        return max(lb[L] - ha[L], la[L] - hb[L]) <= MERGE_SLOT
    # blocks: same footprint on one horizontal axis, touching on the other
    for k in (0, 1):
        o = 1 - k
        if abs(la[k] - lb[k]) <= MERGE_Z_TOL and abs(ha[k] - hb[k]) <= MERGE_Z_TOL:
            if max(lb[o] - ha[o], la[o] - hb[o]) <= MERGE_Z_TOL:
                return True
    return False


def merge_collision(items):
    """second merge, on the CAPPED collision boxes of one room (see run_geo). Returns the new list; a merged box has
    '_parts' (the records it replaces) and id 'm:<first id>+<n>'."""
    out = list(items)          # unmerged records stay the SAME objects (run_geo writes their tiling)
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if not _merge_ok(a, b):
                    continue
                la, ha = _lohi(a)
                lb, hb = _lohi(b)
                lo = [min(la[k], lb[k]) for k in range(3)]
                hi = [max(ha[k], hb[k]) for k in range(3)]
                parts = (a.get("_parts") or [a]) + (b.get("_parts") or [b])
                c = [(lo[k] + hi[k]) / 2.0 for k in range(3)]
                h = [(hi[k] - lo[k]) / 2.0 for k in range(3)]
                first = parts[0]
                out[i] = dict(first, _parts=[p for p in parts], id="m:%s+%d" % (first["id"], len(parts) - 1),
                              _c=c, _h=h, center=[round(v, 2) for v in c], half=[round(v, 2) for v in h],
                              band=[round(lo[2], 2), round(hi[2], 2)], fill=1.0, merged=[p["id"] for p in parts],
                              kind="vis" if any(p["kind"] == "vis" for p in parts) else first["kind"],
                              materials=sorted(set(m for p in parts for m in p.get("materials", [])))[:4])
                out[i].pop("note", None)
                del out[j]
                changed = True
                break
            if changed:
                break
    return out


# ---------------------------------------------------------------- tile catalog
# ASSUMED until the probe runs: sizes in the spirit of what Forge accepts as machine clips (half <= 32 x 32 x 80),
# so the plan shows the realistic worst case. Replace with --catalog <probe json> (real sizes from the host map).
ASSUMED_CATALOG = [
    {"key": "64x48x112", "full": [64.0, 48.0, 112.0], "targetname": "perk_machine_choice_clip", "source": "assumed"},
    {"key": "48x48x96", "full": [48.0, 48.0, 96.0], "targetname": "interactable_clip", "source": "assumed"},
]
# Best case to compare against: a door-slab sized brush (like BO3's own 128x16x160 door halves).
IDEAL_CATALOG = ASSUMED_CATALOG + [
    {"key": "128x16x160", "full": [128.0, 16.0, 160.0], "targetname": "door slab (hypothetical)", "source": "ideal"},
]


# census brushes that are helpers, not walls (no player collision expected): never tiles
NOT_SOLID_NAME = re.compile(r"(mantle|mount\d|conceal|heli_height|shadow|trigger|volume|hint)", re.I)


def load_catalog(spec, props=False):
    if spec in (None, "", "assumed"):
        return ASSUMED_CATALOG, "assumed"
    if spec == "ideal":
        return IDEAL_CATALOG, "ideal"
    with open(spec, encoding="utf-8") as f:
        j = json.load(f)
    vals = j.get("values", j)
    cat = {}
    if props:
        # m<N> = "model|fx fy fz|hits of 18|hits of 18 when hidden|mid offset": a Forge prop whose collision fills its
        # bounds (18/18 traces) AND stays when hidden is an invisible tile with no brush needed: key "m:<model>".
        # setscale is not proven for prop collision, so these are never scaled.
        for k, v in vals.items():
            if not re.fullmatch(r"m\d+", k) or not isinstance(v, str):
                continue
            parts = v.split("|")
            if len(parts) < 4 or "?" in parts[1]:
                continue
            try:
                full = [float(t) for t in parts[1].split()]
                hits, hid = int(parts[2]), int(parts[3])
            except ValueError:
                continue
            if hits >= 18 and hid >= 18 and min(full) >= 2.0:
                key = "m:" + parts[0]
                cat[key] = {"key": key, "full": full, "targetname": parts[0], "source": "prop " + os.path.basename(spec),
                            "model": parts[0], "noscale": True}
    for k, v in vals.items():
        if not re.fullmatch(r"b\d+", k) or not isinstance(v, str):
            continue
        # "targetname|ox oy oz|ax ay az|fx fy fz|mx my mz"
        parts = v.split("|")
        if len(parts) < 4:
            continue
        ang = [float(t) for t in parts[2].split()]
        full = [float(t) for t in parts[3].split()]
        if any(abs(a) > 0.5 for a in ang) or min(full) < 2.0:
            continue
        # 11-29 probe: getboundsmidpoint() is origin-relative; only brushes whose bounds middle IS their origin are
        # safe tiles (rotated tiles would need the offset turned too)
        if len(parts) >= 5:
            try:
                mid = [float(t) for t in parts[4].split()]
            except ValueError:
                mid = [0.0, 0.0, 0.0]
            if sum(abs(m) for m in mid) > 4.0:
                continue
        if NOT_SOLID_NAME.search(parts[0] or ""):
            continue
        key = "x".join(str(int(round(t))) for t in full)
        cat.setdefault(key, {"key": key, "full": full, "targetname": parts[0], "source": os.path.basename(spec)})
    # v0.6 probe: PLAYER push rows decide when present (traces and player collision are independent in BO7:
    # 11-29 the trace-blocking classes let the player through, task_col / perk_machine_choice_clip stop him)
    ptest = {}
    pnames = set()
    for k, v in vals.items():
        if re.fullmatch(r"p\d+", k) and isinstance(v, str):
            parts = v.split("|")
            if len(parts) >= 6 and parts[0] == "brush":
                key = "x".join(parts[2].split())
                try:
                    # firm block only: stopped within ~10 of the face (face 64 ahead, capsule ~15 -> ~50); 11-29
                    # task_col 83x108x122 let him 36 units in (moved 100): not used. 11-30 thin-walls research:
                    # depth-relative too (moved < 49 + hf / 2, under 90; hf = the push depth into the brush), which
                    # adds Totenreich robot_head_antenna_clip (80, hf 64) and keeps out interactable_clip (83, hf 53)
                    mv = int(parts[4])
                    hf = float(parts[7]) if len(parts) > 7 and parts[7] not in ("", "?") else 0.0
                    firm = mv < 75 or (mv < 49 + 0.5 * hf and mv < 90)
                    ptest[key] = max(ptest.get(key, 0), 1 if (int(parts[5]) == 1 and firm) else 0)
                    pnames.add((parts[1], key))
                except ValueError:
                    pass
    # v0.7: q<N> = "brush90|targetname|size|moved|blocked|..." = the same blocking class turned 90 degrees
    # 11-30: per class, and only q rows of this file's OWN p classes (the shared store carries stale q rows of
    # other maps from the same session: hornet / locust had Ashes / Totenreich / Astra rows)
    q_n = q_ok = 0
    q_cls = {}
    for k, v in vals.items():
        if re.fullmatch(r"q\d+", k) and isinstance(v, str):
            parts = v.split("|")
            if len(parts) >= 5 and parts[0] == "brush90":
                qkey = "x".join(parts[2].split())
                if pnames and (parts[1], qkey) not in pnames:
                    continue
                ok = 1 if (parts[4] == "1" and int(parts[3] or 999) < 75) else 0
                q_n += 1
                q_ok += ok
                q_cls[qkey] = max(q_cls.get(qkey, 0), ok)
    if ptest:
        for key in list(cat):
            if ptest.get(key, 0) < 1:
                del cat[key]
            else:
                cat[key]["player_tested"] = True
                if q_n and q_cls.get(key, 0) < 1:
                    cat[key]["no_turn"] = True
        if not cat:
            sys.exit("catalog %s: no brush class stopped the player in the push test" % spec)
        return list(cat.values()), os.path.basename(spec) + " (player-tested classes)"
    # v0.5 probe: per-class trace test k<N> = "targetname|fx fy fz|hit x|hit y" -> keep only classes that block
    ktest = {}
    for k, v in vals.items():
        if re.fullmatch(r"k\d+", k) and isinstance(v, str):
            parts = v.split("|")
            if len(parts) >= 4:
                key = "x".join(parts[1].split())
                ktest[key] = ktest.get(key, 0) + int(parts[2] or 0) + int(parts[3] or 0)
    if ktest:
        for key in list(cat):
            if ktest.get(key, 0) < 1:
                del cat[key]
    if not cat:
        sys.exit("catalog %s has no usable brushes (zero angles, middle at the origin%s)" %
                 (spec, ", blocking in the k<N> class test" if ktest else ""))
    return list(cat.values()), os.path.basename(spec) + ("" if ktest else " (classes not trace-tested)")


# ---------------------------------------------------------------- tiler
GAP = 6.0           # a hole smaller than this is fine (player capsule radius is ~15)
YAW_ONLY = False    # True: only the yaw 0 / 90 permutations (pitch / roll of a clone's collision is not proven)
NO_TURN = False     # True: no permutation at all (probe v0.7 on Ashes, 11-29: a clone turned 90 deg lost its player
                    # collision, 0 of 5) - every tile keeps its brush's native orientation
WALL_OVERHANG = 20.0  # relaxed: how far a wall tile may stick out of each wall face (player-solid BO7 classes are ~70
                      # thick, a BO3 wall 16: 32 lets them sit on the wall instead of falling to "forced")
PICKET = 0.0        # run_geo --picket: walls / door slabs may leave slots up to this wide BETWEEN tiles along their
                    # length (a player / zombie capsule is ~30 wide, so a 16 slot still blocks) -> fewer tiles
SCALES_OK = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0)
THIN_WALLS = False  # 11-30 thin-walls fixes (imports only; the Harvest pack keeps False): a wall box with a floor_side
                    # gets its tile FLUSH with the floor-side face (extra thickness goes behind the wall, up to
                    # back_free), tall invisible tiles may stick out upward, and the thinnest fit wins before waste
TALL_MAX = 1800.0   # THIN_WALLS: how far a wall / door / block tile may stick out above its box


def perms_now():
    if NO_TURN:
        return {k: v for k, v in PERMS.items() if v == (0, 0, 0)}
    if YAW_ONLY:
        return {k: v for k, v in PERMS.items() if v[0] == 0 and v[2] == 0}
    return PERMS


def allowances(purpose, half, relaxed=False):
    if relaxed == "forced":
        return [[GAP, 9999.0], [GAP, 9999.0], [GAP, 9999.0]]
    """per box axis: (cover inset allowed, overhang allowed). Axis 0/1 horizontal, 2 vertical.
    strict: tiles stay within a few units of the BO3 surface. relaxed (only when strict finds nothing): a tile may
    stick out up to 20 units from a wall face / 12 from a block, so thin BO3 walls can take thick BO7 brushes."""
    hx, hy, hz = half
    side = 12.0 if relaxed else 4.0
    if purpose == "wall" or purpose == "door":
        thin = 0 if hx < hy else 1
        out = [[GAP, side], [GAP, side], [GAP, 64.0]]
        out[thin] = [max(GAP, half[thin] - 2.0), WALL_OVERHANG if relaxed else 8.0]   # any plate inside the wall blocks
        return out
    if purpose == "platform":
        return [[GAP, side], [GAP, side], [max(GAP, hz - 2.0), 12.0 if relaxed else 2.0]]
    return [[GAP, 12.0 if relaxed else 6.0], [GAP, 12.0 if relaxed else 6.0], [GAP, 64.0]]


def _thin_rules(purpose, floor_side):
    """THIN_WALLS: (flush axis, floor sign) for a wall with a floor side, and whether tall tiles are allowed"""
    if not THIN_WALLS:
        return None, False
    fs = tuple(floor_side) if (floor_side and purpose in ("wall", "block")) else None
    return fs, purpose in ("wall", "door", "block")


def tile_box(center, half, yaw, purpose, catalog, scale_ok=False, max_tiles=96, relaxed=None, floor_side=None,
             back_free=0.0):
    if relaxed is None:
        return (tile_box(center, half, yaw, purpose, catalog, scale_ok, max_tiles, False, floor_side, back_free)
                or tile_box(center, half, yaw, purpose, catalog, scale_ok, max_tiles, True, floor_side, back_free))
    if relaxed == "forced":
        # last resort: the smallest catalog brush, centred, whatever it sticks out (reported as protrusion)
        e = min(catalog, key=lambda c: c["full"][0] * c["full"][1] * c["full"][2])
        D = [2.0 * h for h in half]
        perm, ang = min(perms_now().items(), key=lambda kv: sum(max(0.0, e["full"][kv[0][i]] - D[i]) for i in range(3)))
        T = [e["full"][perm[i]] for i in range(3)]
        n = [max(1, int(math.ceil((D[i] - 2.0 * GAP) / T[i] - 1e-9))) if T[i] < D[i] - 2.0 * GAP else 1 for i in range(3)]
        tiles = []
        for ix in range(n[0]):
            for iy in range(n[1]):
                for iz in range(n[2]):
                    l = [0.0 if n[i] == 1 else (-min(D[i], n[i] * T[i]) / 2.0 + T[i] / 2.0 +
                                                (min(D[i], n[i] * T[i]) - T[i]) * k / (n[i] - 1))
                         for i, k in ((0, ix), (1, iy), (2, iz))]
                    w = add(center, rot_z(tuple(l), yaw))
                    tiles.append({"cls": e["key"], "pos": [round(w[0], 2), round(w[1], 2), round(w[2], 2)],
                                  "ang": [ang[0], round((ang[1] + yaw) % 360.0, 3), ang[2]], "scale": 1.0,
                                  "half": [t / 2.0 for t in T]})
        return {"tiles": tiles, "count": len(tiles), "cls": e["key"], "perm": list(perm), "scale": 1.0,
                "over_limit": False, "relaxed": "forced"}
    D = [2.0 * h for h in half]
    allow = allowances(purpose, half, relaxed)
    long_ax = (0 if half[0] >= half[1] else 1) if purpose in ("wall", "door") else -1
    fs, tall_ok = _thin_rules(purpose, floor_side)
    thin_ax = (0 if half[0] < half[1] else 1) if THIN_WALLS and purpose in ("wall", "door", "block") else -1
    best = None
    for e in catalog:
        perms = perms_now()
        if e.get("no_turn"):
            perms = {k: v for k, v in perms.items() if v == (0, 0, 0)}
        for perm, (pp, py, pr) in perms.items():
            for s in (SCALES_OK if scale_ok and not e.get("noscale") else (1.0,)):
                T = [s * e["full"][perm[i]] for i in range(3)]
                n = []
                for i in range(3):
                    inset, ov = allow[i]
                    if fs and i == fs[0]:
                        # flush with the floor-side face: nothing into the corridor, the rest behind (back_free)
                        if T[i] > D[i] + max(2.0 * ov, float(back_free) + 8.0) + 1e-6:
                            break
                    elif tall_ok and i == 2 and T[i] > D[i] + 2.0 * ov + 1e-6:
                        if T[i] > D[i] + TALL_MAX:          # invisible: may stick out UPWARD (bottom on the box's)
                            break
                    elif T[i] > D[i] + 2.0 * ov + 1e-6:      # sticks out too far on this axis
                        break
                    C = max(1.0, D[i] - 2.0 * inset)        # the span that must be covered
                    g = PICKET if (i == long_ax and PICKET > 0) else 0.0
                    n.append(1 if T[i] >= C - 1e-6 else int(math.ceil((C + g) / (T[i] + g) - 1e-9)))
                if len(n) < 3:
                    continue
                cnt = n[0] * n[1] * n[2]
                waste = abs(n[0] * T[0] * n[1] * T[1] * n[2] * T[2] - D[0] * D[1] * D[2])
                # THIN_WALLS: the least intrusion into the corridor first (flush walls: none), then waste
                intr = 0.0
                if thin_ax >= 0 and not (fs and fs[0] == thin_ax):
                    intr = round(max(0.0, T[thin_ax] - D[thin_ax]) / 2.0)
                cand = (cnt, intr, waste, e, perm, (pp, py, pr), s, T, n)
                if best is None or cand[:3] < best[:3]:
                    best = cand
    if best is None:
        return None
    cnt, _intr, waste, e, perm, (pp, py, pr), s, T, n = best
    tiles = []
    axes_pos = []
    for i in range(3):
        inset, _ov = allow[i]
        if n[i] == 1:
            off = 0.0
            if fs and i == fs[0] and T[i] > D[i]:
                off = -fs[1] * (T[i] - D[i]) / 2.0      # floor on side fs[1]: inner face flush, extra goes behind
            elif tall_ok and i == 2 and T[i] > D[i] + 2.0 * allow[i][1]:
                off = (T[i] - D[i]) / 2.0               # tall tile: bottom on the box bottom, sticks out upward
            axes_pos.append([off])
            continue
        U = min(D[i], n[i] * T[i])
        U = max(U, D[i] - 2.0 * inset)
        if i == long_ax and PICKET > 0:
            U = max(T[i], D[i] - 2.0 * inset)     # slots between the tiles, each <= PICKET
        a0, a1 = -U / 2.0 + T[i] / 2.0, U / 2.0 - T[i] / 2.0
        axes_pos.append([a0 + (a1 - a0) * k / (n[i] - 1) for k in range(n[i])])
    for lx in axes_pos[0]:
        for ly in axes_pos[1]:
            for lz in axes_pos[2]:
                w = add(center, rot_z((lx, ly, lz), yaw))
                tiles.append({"cls": e["key"], "pos": [round(w[0], 2), round(w[1], 2), round(w[2], 2)],
                              "ang": [pp, round((py + yaw) % 360.0, 3), pr], "scale": s,
                              "half": [t / 2.0 for t in T]})
    return {"tiles": tiles, "count": cnt, "cls": e["key"], "perm": list(perm), "scale": s,
            "over_limit": cnt > max_tiles, "relaxed": relaxed}


def tile_obb(t, cat_full):
    """world OBB of a tile from its angles (independent of the tiler's own frame): center, axes, half sizes."""
    m = angles_matrix(*t["ang"])
    hs = [t["scale"] * f / 2.0 for f in cat_full]
    axes = [(m[0][j], m[1][j], m[2][j]) for j in range(3)]
    return t["pos"], axes, hs


def inside_obb(p, obb, pad=0.01):
    c, axes, hs = obb
    d = sub(p, c)
    return all(abs(dot(d, axes[j])) <= hs[j] + pad for j in range(3))


def _global_collision_sample_rows(plan, step=16.0):
    """Return the exact per-box sample set used by global_check()."""
    owner_rec = {}
    for room in plan["rooms"]:
        for box in room["boxes"]:
            if box.get("collision") and not box.get("shared_with"):
                owner_rec.setdefault(box["id"], box)
    seen, rows = set(), []
    for room in plan["rooms"]:
        for box in room["boxes"]:
            if not box.get("collision") or "band" not in box or (room["room"], box["id"]) in seen:
                continue
            if box.get("shared_with") and min(box["half"][0], box["half"][1]) < GAP:
                continue
            if box.get("tiling", {}).get("error"):
                continue
            seen.add((room["room"], box["id"]))
            source = owner_rec.get(box["id"], box)
            center, half, yaw = source["center"], source["half"], source.get("yaw", 0.0)
            zlo, zhi = source["band"]
            wallish = source["purpose"] in ("wall", "door")
            long_axis = 0 if source["half"][0] >= source["half"][1] else 1
            long_direction = rot_z((1.0, 0.0, 0.0) if long_axis == 0 else (0.0, 1.0, 0.0), yaw)
            axis_points = []
            for i in range(2):
                limit = half[i] - GAP
                if limit <= 0 or (wallish and i != long_axis and half[i] <= 24.0):
                    axis_points.append([0.0])
                    continue
                count = max(1, int(2 * limit / step))
                axis_points.append([-limit + 2 * limit * j / count for j in range(count + 1)])
            z_points = ([(zlo + zhi) / 2.0] if (zhi - zlo <= 16 or source["purpose"] == "platform") else
                        [zlo + 8 + (zhi - zlo - 16) * j / max(1, int((zhi - zlo - 16) / 24.0))
                         for j in range(int((zhi - zlo - 16) / 24.0) + 1)])
            for lx in axis_points[0]:
                for ly in axis_points[1]:
                    xy = add((center[0], center[1], 0.0), rot_z((lx, ly, 0.0), yaw))
                    for z in z_points:
                        rows.append(((xy[0], xy[1], z), wallish, long_direction))
    return rows


def prune_redundant_collision_tiles(plan, cat_full, step=16.0):
    """Remove only collision tiles redundant for every global coverage sample.

    The test mirrors global_check's coverage band, wall-picket tolerance and
    sample grid. It makes no in-game collision claim. A failed post-check rolls
    back to the original tile set.
    """
    entries = [(room_index, tile) for room_index, room in enumerate(plan["rooms"])
               for tile in room.get("tiles", [])]
    before = len(entries)
    before_by_room = [len(room.get("tiles", [])) for room in plan["rooms"]]
    samples = _global_collision_sample_rows(plan, step=step)
    if before < 2 or not samples:
        return {"before": before, "after": before, "pruned": 0, "samples": len(samples),
                "status": "not_applicable", "runtime_verified": False}
    obbs = [tile_obb(tile, cat_full[tile["cls"]]) for _room_index, tile in entries]
    cell_size = 256.0
    grid = {}
    for tile_index, (center, _axes, half) in enumerate(obbs):
        radius = math.sqrt(sum(value * value for value in half)) + PICKET / 2.0
        for gx in range(int(math.floor((center[0] - radius) / cell_size)),
                        int(math.floor((center[0] + radius) / cell_size)) + 1):
            for gy in range(int(math.floor((center[1] - radius) / cell_size)),
                            int(math.floor((center[1] + radius) / cell_size)) + 1):
                grid.setdefault((gx, gy), []).append(tile_index)
    tile_samples = [[] for _ in entries]
    counts = [0] * len(samples)
    for sample_index, (point, wallish, long_direction) in enumerate(samples):
        candidates = grid.get((int(math.floor(point[0] / cell_size)), int(math.floor(point[1] / cell_size))), [])
        for tile_index in candidates:
            obb = obbs[tile_index]
            covered = inside_obb(point, obb, 0.05)
            if not covered and wallish and PICKET > 0:
                center, axes, half = obb
                axis_index = max(range(3), key=lambda axis: abs(dot(axes[axis], long_direction)))
                if abs(dot(axes[axis_index], long_direction)) > 0.99:
                    grown = list(half)
                    grown[axis_index] += PICKET / 2.0
                    covered = inside_obb(point, (center, axes, grown), 0.05)
            if covered:
                tile_samples[tile_index].append(sample_index)
                counts[sample_index] += 1
        if counts[sample_index] == 0:
            return {"before": before, "after": before, "pruned": 0, "samples": len(samples),
                    "status": "baseline_coverage_incomplete_no_pruning", "runtime_verified": False}
    remove = set()
    for tile_index in sorted(range(len(entries)), key=lambda index: (len(tile_samples[index]), index)):
        covered_samples = tile_samples[tile_index]
        if covered_samples and all(counts[sample_index] > 1 for sample_index in covered_samples):
            remove.add(tile_index)
            for sample_index in covered_samples:
                counts[sample_index] -= 1
    if not remove:
        return {"before": before, "after": before, "pruned": 0, "samples": len(samples),
                "status": "no_sample_redundant_tiles", "runtime_verified": False}
    keep_ids = {id(tile) for index, (_room_index, tile) in enumerate(entries) if index not in remove}
    original = [list(room.get("tiles", [])) for room in plan["rooms"]]
    for room in plan["rooms"]:
        room["tiles"] = [tile for tile in room.get("tiles", []) if id(tile) in keep_ids]
    verification = global_check(plan, cat_full, step=step)
    if verification["coverage"] < 1.0 or verification["n_below_95"]:
        for room, rows in zip(plan["rooms"], original):
            room["tiles"] = rows
        return {"before": before, "after": before, "pruned": 0, "samples": len(samples),
                "status": "postcheck_failed_rolled_back", "postcheck": verification,
                "runtime_verified": False}
    after = before - len(remove)
    for room_index, room in enumerate(plan["rooms"]):
        room_stats = room.setdefault("stats", {})
        old_count = before_by_room[room_index]
        new_count = len(room.get("tiles", []))
        room_stats["tiles_before_redundancy_prune"] = old_count
        room_stats["tiles"] = new_count
        room_stats["tiles_pruned_as_redundant"] = old_count - new_count
    return {"before": before, "after": after, "pruned": len(remove), "samples": len(samples),
            "status": "offline_sampled_coverage_preserved", "postcheck": verification,
            "runtime_verified": False}


def alignment_validation_from_plan(plan):
    """Run the shared Antigravity-derived alignment diagnostics on an offline geo plan."""
    from bo7_native import modular_room_adapter as MRA

    rooms, brushes, collisions, player_spawns, zombie_spawns, blocked_doors = [], [], [], [], [], []
    bounds_rows = []
    room_by_zone = {}
    for room in plan.get("rooms", []):
        bounds = room.get("bounds", {})
        rooms.append({"id": room.get("room"), "bounds": bounds})
        if room.get("zone"):
            room_by_zone[str(room["zone"])] = str(room.get("room"))
        bounds_rows.append(bounds)
        for row in room.get("player_start_points", []):
            player_spawns.append({**row, "room_id": room.get("room")})
        for row in room.get("zombie_spawns", []):
            zombie_spawns.append({**row, "room_id": room.get("room")})
        blocked_doors.extend(room.get("stats", {}).get("doorways_blocked", []))
        for box in room.get("boxes", []):
            if not box.get("collision"):
                continue
            cx, cy, cz = box["center"]
            hx, hy, hz = box["half"]
            angle = math.radians(float(box.get("yaw", 0.0)))
            ex = abs(math.cos(angle)) * hx + abs(math.sin(angle)) * hy
            ey = abs(math.sin(angle)) * hx + abs(math.cos(angle)) * hy
            box_bounds = [cx - ex, cy - ey, cz - hz, cx + ex, cy + ey, cz + hz]
            rec = {"id": box["id"], "brush_id": box["id"], "purpose": box.get("purpose"),
                   "bounds": box_bounds, "center": box["center"], "half": box["half"]}
            brushes.append(rec)
            collisions.append(dict(rec))
    room_connections, source_doors, boundary_doors = [], [], []
    for room in plan.get("rooms", []):
        for door in room.get("doors", []):
            left = room_by_zone.get(str(door.get("zone_a", "")))
            right = room_by_zone.get(str(door.get("zone_b", "")))
            target = door.get("target") or door.get("targetname") or door.get("sheet_door_id")
            bbox = door.get("bbox")
            bounds = ([*bbox[0], *bbox[1]] if isinstance(bbox, (list, tuple)) and len(bbox) == 2
                      and all(isinstance(v, (list, tuple)) and len(v) == 3 for v in bbox) else None)
            blocked = [row for row in room.get("stats", {}).get("doorways_blocked", [])
                       if str(row.get("door", "")) == str(target)]
            clearance = ("offline_tile_clearance_clear" if target is not None and not blocked
                         and "doorways_blocked" in room.get("stats", {}) else "unknown")
            source_doors.append({"door_id": target, "from_room": room.get("room"), "zone_a": door.get("zone_a"),
                                 "zone_b": door.get("zone_b"), "bounds": bounds, "clearance": clearance,
                                 "blocked_proxy_tiles": blocked, "runtime_verified": False})
            if left and right and left != right:
                room_connections.append({"id": target,
                                         "from_room": left, "to_room": right, "route_type": "buyable_door"})
            elif left or right:
                boundary_doors.append({"door_id": target, "selected_room": left or right,
                                       "outside_zone": door.get("zone_b") if left else door.get("zone_a"),
                                       "note": "connected room is outside this selected-room package"})
    world = {"rooms": rooms, "brushes": brushes, "collision_brushes": collisions,
             "player_spawns": player_spawns, "zombie_spawns": zombie_spawns,
             "room_connections": room_connections}
    if bounds_rows:
        world["bounds"] = {
            "min": [min(b["x0"] for b in bounds_rows), min(b["y0"] for b in bounds_rows),
                    min(b["floor_z"] for b in bounds_rows)],
            "max": [max(b["x1"] for b in bounds_rows), max(b["y1"] for b in bounds_rows),
                    max(b["ceiling_z"] for b in bounds_rows)],
        }
    audit = MRA.audit_map_alignment(world)
    if source_doors:
        audit["doorways"] = {
            "count": len(source_doors),
            "checks": [{"door_id": row["door_id"], "bounds_available": row["bounds"] is not None,
                        "blocked_proxy_tiles": row["blocked_proxy_tiles"],
                        "status": row["clearance"], "runtime_verified": False} for row in source_doors],
            "status": "offline_tile_clearance_check; dynamic door traversal unverified",
            "runtime_verified": False,
        }
    return {
        "source": "bo7_native.modular_room_adapter.audit_map_alignment",
        "method": "Antigravity review categories applied as offline AABB/source alignment diagnostics",
        "audit": audit,
        "doorway_tile_clearance": {
            "blocked_count": len(blocked_doors), "blocked": blocked_doors,
            "source_door_count": len(source_doors), "doors": source_doors,
            "status": "offline_tile_clearance_check", "runtime_verified": False,
        },
        "door_aware_room_routing": {
            "source": "explicit source door zones plus shared room-bound graph",
            "door_edges": len(room_connections),
            "boundary_door_links": boundary_doors,
            "source_door_count": len(source_doors),
            "audit": audit.get("room_reachability"),
            "status": ("offline_source_door_boundary; adjacent zone not included in selected package"
                       if boundary_doors and not room_connections else
                       audit.get("room_reachability", {}).get("status", "unknown")),
            "runtime_verified": False,
        },
        "collision_proxy_coverage": plan.get("global_check", {}),
        "runtime_verified": False,
    }


def check_box(center, half, yaw, purpose, tiles, catfull, relaxed=False, floor_side=None, back_free=0.0):
    """Independent coverage test: points inside the box (shrunk by the allowed inset) must be inside a tile."""
    allow = allowances(purpose, half, relaxed)
    fs, tall_ok = _thin_rules(purpose, floor_side)
    obbs = raw_obbs = [tile_obb(t, catfull[t["cls"]]) for t in tiles]
    if PICKET > 0 and purpose in ("wall", "door"):
        # a slot up to PICKET between two tiles along the wall counts as closed (nobody fits through)
        ld = rot_z((1.0, 0.0, 0.0) if half[0] >= half[1] else (0.0, 1.0, 0.0), yaw)
        grown = []
        for c, axes, hs in obbs:
            j = max(range(3), key=lambda q: abs(dot(axes[q], ld)))
            hs2 = list(hs)
            if abs(dot(axes[j], ld)) > 0.99:
                hs2[j] += PICKET / 2.0
            grown.append((c, axes, hs2))
        obbs = grown
    rng = []
    for i in range(3):
        lim = max(0.0, half[i] - allow[i][0])
        k = max(2, min(24, int(2 * lim / 8.0) + 1))
        rng.append([-lim + 2 * lim * j / (k - 1) for j in range(k)] if lim > 0 else [0.0])
    tot = cov = 0
    miss = []
    for lx in rng[0]:
        for ly in rng[1]:
            for lz in rng[2]:
                p = add(center, rot_z((lx, ly, lz), yaw))
                tot += 1
                if any(inside_obb(p, o, 0.05) for o in obbs):
                    cov += 1
                elif len(miss) < 50:
                    miss.append([round(p[0], 1), round(p[1], 1), round(p[2], 1)])
    # protrusion: tile corners beyond the box + allowed overhang
    prot = raw = 0.0
    for o in raw_obbs:
        c, axes, hs = o
        for sx, sy, sz in itertools.product((-1, 1), repeat=3):
            p = add(add(add(c, mul(axes[0], sx * hs[0])), mul(axes[1], sy * hs[1])), mul(axes[2], sz * hs[2]))
            l = rot_z(sub(p, center), -yaw)
            for i in range(3):
                if fs and i == fs[0]:
                    front = fs[1] * l[i] - half[i]                      # into the floor side (the corridor)
                    back = -fs[1] * l[i] - half[i]
                    prot = max(prot, front - allow[i][1], back - max(allow[i][1], float(back_free) + 8.0))
                    raw = max(raw, front)
                    continue
                if tall_ok and i == 2:
                    prot = max(prot, -l[2] - half[2] - allow[2][1], l[2] - half[2] - TALL_MAX)
                    continue
                prot = max(prot, abs(l[i]) - half[i] - allow[i][1])
                if i < 2:
                    raw = max(raw, abs(l[i]) - half[i])
    return {"samples": tot, "covered": cov, "missed": miss, "protrusion": round(max(0.0, prot), 2),
            "sticks_out": round(max(0.0, raw), 2)}


VISIBLE_GSC = {"blackwing": "zm_blackwing_blackwing.gsc", "harvest": "zm_blackwing_harvest_feast.gsc",
               "mustafar": "zm_blackwing_mustafar.gsc"}
# MUSTAFAR-ANCHOR-220c: maps whose visible layer is built in the export room.json frame. The geo port reads the same
# room.json, and its anchor must be the visible layer's, so the saved Map Maker anchor (data/maps/imp_mustafar.json, OBJ
# frame, -944,-3504,118) must not win here: it moved every tile by (-16,-16,+10). Equal to bo3_map_to_bo7 PRESETS
# ["mustafar"]["anchor_bo3"] and mustafar_to_kronos.ORIGIN (MUSTAFAR-ANCHOR-220b; a test keeps the three equal).
ROOM_JSON_FRAME = {"mustafar": (-960.0, -3520.0, 128.0)}


def bo3_anchor(key, override=None, *, project_root=None):
    """Resolve the same Map Maker map anchor used by the other exporters.

    Explicit input wins, then a map's pinned room.json frame (ROOM_JSON_FRAME), then the saved Map Maker anchor, then a generated
    visible-layer header from older projects, and finally a source start/room
    fallback. All fallbacks are labeled so a guessed origin is not hidden.
    """
    if override:
        v = [float(t) for t in override.replace(",", " ").split()]
        if len(v) != 3 or not all(math.isfinite(value) for value in v):
            raise ValueError("--anchor-bo3 must contain three finite coordinates")
        return v, "--anchor-bo3"
    if key in ROOM_JSON_FRAME:
        return list(ROOM_JSON_FRAME[key]), "room_json_start_frame"
    saved, basis = resolve_map_source_anchor(key, project_root=project_root)
    if saved is not None:
        return saved, basis
    p = os.path.join(KRONOS, "mods", "blackwing_rooms", "scripts", VISIBLE_GSC.get(key, "-"))
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as f:
            head = f.read(20000)
        m = re.search(r"offset from the BO3 start point \(([-\d.]+),\s*([-\d.]+),\s*([-\d.]+)\)", head)
        if m:
            return [float(m.group(i)) for i in (1, 2, 3)], "legacy visible layer " + os.path.basename(p)
    for r in all_rooms(key):
        rj = load_room(key, r)
        ps = rj.get("player_start_points") or []
        if ps:
            o = ps[0]["origin"]
            return [float(o[0]), float(o[1]), float(rj["bounds"]["floor_z"])], "source_start_fallback:" + r
    rj = load_room(key, all_rooms(key)[0])
    b = rj["bounds"]
    return [(b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0, float(b["floor_z"])], "room_center_fallback:" + rj["room"]


def global_check(plan, catfull, step=16.0):
    """Independent whole-plan check, after every room is tiled: each BO3 collision box (also the ones merged into a
    bigger box and the ones another room owns) is sampled inside its collision band and every sample must sit in a
    tile of ANY room (wall / door slots up to PICKET between tiles count as closed). -> per-box coverage."""
    tiles = [t for r in plan["rooms"] for t in r["tiles"]]
    obbs = [tile_obb(t, catfull[t["cls"]]) for t in tiles]
    B = 256.0
    grid = {}
    for k, (c, axes, hs) in enumerate(obbs):
        rad = math.sqrt(sum(h * h for h in hs)) + PICKET / 2.0
        for gx in range(int(math.floor((c[0] - rad) / B)), int(math.floor((c[0] + rad) / B)) + 1):
            for gy in range(int(math.floor((c[1] - rad) / B)), int(math.floor((c[1] + rad) / B)) + 1):
                grid.setdefault((gx, gy), []).append(k)
    # the room that tiles a box decides how it is sampled (a neighbour's clipped piece of a wall can look like a block)
    owner_rec = {}
    for r in plan["rooms"]:
        for b in r["boxes"]:
            if b.get("collision") and not b.get("shared_with"):
                owner_rec.setdefault(b["id"], b)
    seen, worst, low, total, covered = set(), 1.0, [], 0, 0
    for r in plan["rooms"]:
        for b in r["boxes"]:
            if not b.get("collision") or "band" not in b or (r["room"], b["id"]) in seen:
                continue
            if b.get("shared_with") and min(b["half"][0], b["half"][1]) < GAP:
                # a sliver left by clipping a neighbour's box to this room's edge: the owner's box is checked whole
                continue
            if b.get("tiling", {}).get("error"):
                continue
            seen.add((r["room"], b["id"]))
            ob = owner_rec.get(b["id"], b)
            c, h, yaw = b["center"], b["half"], b.get("yaw", 0.0)
            zlo, zhi = b["band"]
            wallish = ob["purpose"] in ("wall", "door")
            long_ax = 0 if ob["half"][0] >= ob["half"][1] else 1
            ld = rot_z((1.0, 0.0, 0.0) if long_ax == 0 else (0.0, 1.0, 0.0), yaw)
            axis_pts = []
            for i in range(2):
                lim = h[i] - GAP
                if lim <= 0 or (wallish and i != long_ax and h[i] <= 24.0):
                    axis_pts.append([0.0])
                    continue
                n = max(1, int(2 * lim / step))
                axis_pts.append([-lim + 2 * lim * j / n for j in range(n + 1)])
            # a platform only has to be solid at its middle plane (its tiles are slabs: see allowances)
            zs = [(zlo + zhi) / 2.0] if (zhi - zlo <= 16 or ob["purpose"] == "platform") else \
                [zlo + 8 + (zhi - zlo - 16) * j / max(1, int((zhi - zlo - 16) / 24.0)) for j in range(int((zhi - zlo - 16) / 24.0) + 1)]
            n_s = n_c = 0
            for lx in axis_pts[0]:
                for ly in axis_pts[1]:
                    w = add((c[0], c[1], 0.0), rot_z((lx, ly, 0.0), yaw))
                    cand = grid.get((int(math.floor(w[0] / B)), int(math.floor(w[1] / B))), [])
                    for z in zs:
                        p = (w[0], w[1], z)
                        n_s += 1
                        ok = False
                        for k in cand:
                            o = obbs[k]
                            if inside_obb(p, o, 0.05):
                                ok = True
                                break
                            if wallish and PICKET > 0:
                                oc, axes, hs = o
                                j = max(range(3), key=lambda q: abs(dot(axes[q], ld)))
                                if abs(dot(axes[j], ld)) > 0.99:
                                    hs2 = list(hs)
                                    hs2[j] += PICKET / 2.0
                                    if inside_obb(p, (oc, axes, hs2), 0.05):
                                        ok = True
                                        break
                        n_c += ok
            total += n_s
            covered += n_c
            cov = n_c / float(max(1, n_s))
            worst = min(worst, cov)
            if cov < 0.95:
                low.append({"room": r["room"], "box": b["id"], "purpose": b["purpose"], "coverage": round(cov, 3)})
    return {"boxes": len(seen), "samples": total, "coverage": round(covered / float(max(1, total)), 4),
            "worst_box": round(worst, 3), "boxes_below_95": low[:40], "n_below_95": len(low)}


# ---------------------------------------------------------------- geo command
def _geo_loader_coordinate_transform(anchor, *, unit_scale=1.0):
    """Build the canonical source-to-anchor-relative transform used by geo GSC.

    The generated script still supplies the live host anchor and dvar yaw. This
    transform only converts source positions into that anchor-relative frame;
    it does not assert that BO3 and BO7 axes/units are runtime-verified.
    """
    return MapCoordinateTransform(
        source_origin=tuple(anchor),
        host_anchor=(0.0, 0.0, 0.0),
        position_offset=(0.0, 0.0, 0.0),
        yaw_degrees=0.0,
        unit_scale=float(unit_scale),
        source_unit="BO3_Radiant_unit",
        target_unit="BO7_script_unit",
        target_frame="BO7_dynamic_host_anchor_relative_unverified",
    )


def _geo_plan_coordinate_transform(plan):
    """Return the loader-frame transform, rejecting double-applied host/yaw data."""
    anchor = plan["anchor_bo3"]
    raw = plan.get("coordinate_transform")
    transform = (MapCoordinateTransform.from_dict(raw) if isinstance(raw, dict)
                 else _geo_loader_coordinate_transform(anchor))
    if any(abs(transform.source_origin[i] - float(anchor[i])) > 1e-6 for i in range(3)):
        raise ValueError("geo loader transform source_origin must match anchor_bo3")
    if any(abs(value) > 1e-9 for value in (*transform.host_anchor, *transform.position_offset)):
        raise ValueError("geo loader transform must remain host-anchor-relative; GSC applies the live anchor")
    if abs(float(transform.yaw_degrees)) > 1e-9:
        raise ValueError("geo loader transform yaw must be zero; GSC applies the configured runtime yaw")
    return transform


def _geo_loader_records(plan, transform=None):
    """Build the tile and room rows using the shared coordinate transform."""
    transform = transform or _geo_plan_coordinate_transform(plan)
    rows, rooms = [], []
    for room in plan["rooms"]:
        bounds = room["bounds"]
        center = ((bounds["x0"] + bounds["x1"]) / 2.0,
                  (bounds["y0"] + bounds["y1"]) / 2.0,
                  bounds["floor_z"])
        center_rel = transform.transform_point(center)
        first = len(rows)
        for tile in room["tiles"]:
            pos = transform.transform_point(tile["pos"])
            ang = transform.transform_angles(tile["ang"])
            tile_scale = float(tile["scale"]) * float(transform.unit_scale)
            rows.append("|".join([tile["cls"], "%.1f" % pos[0], "%.1f" % pos[1], "%.1f" % pos[2],
                                  "%g" % ang[0], "%g" % ang[1], "%g" % ang[2],
                                  "%g" % tile_scale, tile["flag"]]))
        half_x = (bounds["x1"] - bounds["x0"]) / 2.0 * float(transform.unit_scale)
        half_y = (bounds["y1"] - bounds["y0"]) / 2.0 * float(transform.unit_scale)
        rooms.append("%s|%.1f|%.1f|%.1f|%d|%d|%.1f|%.1f" % (
            room["room"], center_rel[0], center_rel[1], center_rel[2], first,
            len(rows) - first, half_x, half_y))
    return rows, rooms


def run_geo(a):
    key = resolve_map(a.map)
    src = map_source(key)
    rooms = all_rooms(key) if a.rooms == "all" else [r.strip() for r in a.rooms.split(",") if r.strip()]
    global PICKET, YAW_ONLY, WALL_OVERHANG
    PICKET = max(0.0, min(24.0, a.picket))
    catalog, cat_name = load_catalog(a.catalog, a.props)
    # player-tested classes were pushed at zero angles only: yaw 0 / 90 tiles only, and they are ~70 thick
    global NO_TURN
    YAW_ONLY = any(c.get("player_tested") for c in catalog) or bool(getattr(a, "yaw_only", False))
    NO_TURN = any(c.get("no_turn") for c in catalog)
    # player-solid classes are ~70 thick and 86-151 long; unturned on a wall along the "wrong" axis they stick out
    # (86 - 16) / 2 = 35 per side
    WALL_OVERHANG = (40.0 if NO_TURN else 32.0) if any(c.get("player_tested") for c in catalog) else 20.0
    if YAW_ONLY:
        print("  player-tested catalog: %s tiles, wall overhang %g" % ("UNTURNED (native orientation only)" if NO_TURN
                                                                      else "yaw 0 / 90", WALL_OVERHANG))
    catfull = {c["key"]: c["full"] for c in catalog}
    print("map %s source %s" % (key, src))
    brushes = map_brushes(src)
    print("  %d solid / clip / door brushes in the map" % len(brushes))
    plan = {"tool": "tools/bo3_room_to_bo7_geo.py", "version": 1, "map": key, "source": src, "catalog": cat_name,
            "catalog_entries": catalog, "scale_ok": bool(a.scale_ok), "cap": a.cap, "rooms": [],
            "host_map": MAPS[key][2], "host_status": MAP_HOST_STATUS.get(key, "provisional"),
            "host_label": host_label(MAPS[key][2], MAP_HOST_STATUS.get(key, "provisional")),
            "host_note": PROVISIONAL_HOST_NOTE if MAP_HOST_STATUS.get(key, "provisional") != "verified"
                         else "host verified by probe/survey"}
    print("  host %s" % plan["host_label"])
    anchor, anchor_src = bo3_anchor(key, a.anchor_bo3)
    print("  BO3 anchor %s (%s)" % (" ".join("%g" % v for v in anchor), anchor_src))
    plan["anchor_source"] = anchor_src
    # 11-29 phase 1b: every BO3 brush is tiled ONCE and WHOLE (clipped only to the joint area of the selected rooms),
    # in the room that holds its centre (at that height). Phase 1 clipped each brush to each room and let only the
    # owner tile its own piece, so a wall running on into a connector (way_*) had no tiles there: the whole-plan
    # check found 22% of Blackwing's and 3% of Harvest's collision samples uncovered.
    room_json = {r: load_room(key, r) for r in rooms}
    room_bounds = {r: room_json[r]["bounds"] for r in rooms}
    union = {"x0": min(b["x0"] for b in room_bounds.values()), "y0": min(b["y0"] for b in room_bounds.values()),
             "x1": max(b["x1"] for b in room_bounds.values()), "y1": max(b["y1"] for b in room_bounds.values()),
             "floor_z": min(b["floor_z"] for b in room_bounds.values()),
             "ceiling_z": max(b["ceiling_z"] for b in room_bounds.values())}
    picked, seen_count = {}, {}
    for room in rooms:
        rs = select_room_boxes(brushes, room_bounds[room], clip_to=union)
        seen_count[room] = len(rs)
        for b in rs:
            picked.setdefault((b["ent"], b["brush"]), b)
    owned = {r: [] for r in rooms}
    for b in picked.values():
        owned[brush_owner(b["box"], rooms, room_bounds)].append(b)
    for room in rooms:
        rj = room_json[room]
        bounds = rj["bounds"]
        sel = owned[room]
        n_raw = seen_count[room]
        if not a.no_merge:
            sel = merge_boxes(sel)
        rr = {"room": room, "display_name": rj.get("display_name", ""), "zone": rj.get("zone", ""), "bounds": bounds,
              "boxes": [], "tiles": [], "doors": rj.get("doors", []), "door_brushes": rj.get("door_brushes", []),
              "player_start_points": rj.get("player_start_points", []), "zombie_spawns": rj.get("zombie_spawns", [])}
        pending = []
        for b in sel:
            box = b["box"]
            purpose = classify(box, b["kind"], bounds)
            need = purpose in ("wall", "block", "platform", "door")
            c = list(box["center"])
            h = list(box["half"])
            if b["kind"] == "vis" and min(h) * 2 < 6.0 and purpose != "door":
                purpose, need = "trim", False          # chalk, posters, banners: decals on a wall that has collision
            elif need and c[2] - h[2] >= bounds["floor_z"] + 112.0:
                purpose, need = "overhead", False      # door headers / beams above jump + mantle reach
            # 11-29 map maker: BO7's player-solid classes are 69-151 wide and 147-204 tall, so a small BO3 prop clip
            # (a crate post, a 17-tall kerb) became a full-height block standing on the start spots. Opt-in
            # (harvest_pack defaults): blocks under min_clip in BOTH x and y, and anything whose top a player steps
            # over (floor + step_over), get no collision. getattr: other callers keep the old behaviour.
            _mc = float(getattr(a, "min_clip", 0) or 0)
            _so = float(getattr(a, "step_over", 0) or 0)
            if need and _mc > 0 and purpose == "block" and 2 * h[0] < _mc and 2 * h[1] < _mc:
                purpose, need = "small_clip", False
            elif need and _so > 0 and purpose not in ("door", "platform") and c[2] + h[2] <= bounds["floor_z"] + _so:
                purpose, need = "step", False
            if need and purpose != "platform":
                # collision only where a player can touch it: floor-16 .. floor+cap
                zlo = max(c[2] - h[2], bounds["floor_z"] - a.sink)
                zhi = min(c[2] + h[2], bounds["floor_z"] + a.cap)
                if zhi - zlo < 8.0:
                    need = False
                else:
                    c[2], h[2] = (zlo + zhi) / 2.0, (zhi - zlo) / 2.0
            rec = {"id": "e%s_b%s" % (b["ent"], b["brush"]), "kind": b["kind"], "purpose": purpose,
                   "targetname": b["targetname"], "materials": b["materials"],
                   "center": [round(v, 2) for v in box["center"]], "half": [round(v, 2) for v in box["half"]],
                   "yaw": round(box["yaw"], 3), "fill": round(box["fill"], 3), "slope": round(box["slope"], 1),
                   "collision": need}
            if box["fill"] < 0.85:
                rec["note"] = "not a box (fill %.2f): covered by its bounding box" % box["fill"]
            if box["slope"] > 0:
                rec["note"] = "ramp / slope %.0f deg: covered as a box (steps); no navmesh on it" % box["slope"]
            rec["_c"], rec["_h"] = c, h
            if need:
                rec["band"] = [round(c[2] - h[2], 2), round(c[2] + h[2], 2)]
                pending.append(rec)
            rr["boxes"].append(rec)
        # phase 1b (tile reduction): walls / blocks that line up AFTER the height cap (a 336 and a 400 tall wall are
        # both floor-16 .. floor+cap now) and walls split by a slot narrower than a player become one box
        if not a.no_merge and not a.no_merge2:
            merged = merge_collision(pending)
            for m in merged:
                if m.get("_parts"):
                    for part in m["_parts"]:
                        part["merged_into"] = m["id"]
                        part["tiling"] = {"count": 0, "cls": "-", "coverage": 1.0, "merged_into": m["id"],
                                          "protrusion": 0.0, "sticks_out": 0.0, "missed": [], "relaxed": False}
                    m.pop("_parts")
                    rr["boxes"].append(m)
            pending = merged
        for rec in pending:
            c, h = rec["_c"], rec["_h"]
            purpose = rec["purpose"]
            t = tile_box(c, h, rec["yaw"], purpose, catalog, a.scale_ok)
            if t is None:
                rec["tiling"] = {"error": "no catalog brush fits (all too big for this box)"}
            else:
                chk = check_box(c, h, rec["yaw"], purpose, t["tiles"], catfull, t["relaxed"])
                rec["tiling"] = {"count": t["count"], "cls": t["cls"], "scale": t["scale"],
                                 "coverage": round(chk["covered"] / max(1, chk["samples"]), 4),
                                 "protrusion": chk["protrusion"], "sticks_out": chk["sticks_out"],
                                 "missed": chk["missed"][:8],
                                 "over_limit": t["over_limit"], "relaxed": t["relaxed"]}
                for tt in t["tiles"]:
                    tt["box"] = rec["id"]
                    tt["flag"] = ("d:" + rec["targetname"]) if purpose == "door" else purpose[0]
                    rr["tiles"].append(tt)
        # second pass: a box no brush fits (door posts, thin clips) is often already inside its neighbours' tiles
        for rec in rr["boxes"]:
            t = rec.get("tiling", {})
            if not rec["collision"] or "error" not in t or rec.get("shared_with"):
                continue
            c, h = rec["_c"], rec["_h"]
            chk = check_box(c, h, rec["yaw"], rec["purpose"], rr["tiles"], catfull, True)
            covn = chk["covered"] / float(max(1, chk["samples"]))
            if covn >= 0.95:
                rec["tiling"] = {"count": 0, "cls": "-", "coverage": round(covn, 4), "by_neighbours": True,
                                 "protrusion": 0.0, "sticks_out": 0.0, "missed": chk["missed"][:8], "relaxed": False}
                continue
            ft = tile_box(c, h, rec["yaw"], rec["purpose"], catalog, a.scale_ok, 96, "forced")
            chk = check_box(c, h, rec["yaw"], rec["purpose"], rr["tiles"] + ft["tiles"], catfull, "forced")
            own = check_box(c, h, rec["yaw"], rec["purpose"], ft["tiles"], catfull, "forced")
            rec["tiling"] = {"count": ft["count"], "cls": ft["cls"], "scale": 1.0,
                             "coverage": round(chk["covered"] / float(max(1, chk["samples"])), 4),
                             "protrusion": own["sticks_out"], "sticks_out": own["sticks_out"],
                             "missed": chk["missed"][:8], "relaxed": "forced", "over_limit": False}
            for tt in ft["tiles"]:
                tt["box"] = rec["id"]
                tt["flag"] = ("d:" + rec["targetname"]) if rec["purpose"] == "door" else rec["purpose"][0]
                rr["tiles"].append(tt)
        for rec in rr["boxes"]:
            rec.pop("_c", None)
            rec.pop("_h", None)
        # doorway check: a non-door tile must not sit in a door trigger's opening
        blocked = []
        for d in rr["doors"]:
            (lx, ly, lz), (hx2, hy2, hz2) = d["bbox"]
            core = ((lx + hx2) / 2.0, (ly + hy2) / 2.0, lz + 40.0)
            boxes_by_id = {b["id"]: b for b in rr["boxes"]}
            for tt in rr["tiles"]:
                if tt["flag"].startswith("d:"):
                    continue
                bx = boxes_by_id.get(tt["box"])
                if bx and bx["center"][2] + bx["half"][2] <= lz + 72.0:
                    continue        # a step / low ledge in the doorway (stairs): walkable, not a blocker
                if inside_obb(core, tile_obb(tt, catfull[tt["cls"]])):
                    blocked.append({"door": d.get("target", ""), "tile_box": tt["box"]})
        coll = [b for b in rr["boxes"] if b["collision"] and "count" in b.get("tiling", {}) and not b.get("merged_into")]
        for b in rr["boxes"]:
            b.pop("_c", None)
            b.pop("_h", None)
        rr["stats"] = {
            "brushes": n_raw,
            "boxes_after_merge": len(rr["boxes"]),
            "by_purpose": {p: sum(1 for b in rr["boxes"] if b["purpose"] == p) for p in
                           ("wall", "block", "platform", "door", "host_floor", "ceiling", "trim", "overhead")},
            "relaxed_boxes": sum(1 for b in rr["boxes"] if b.get("tiling", {}).get("relaxed")),
            "collision_boxes": len(coll),
            "untiled": [b["id"] for b in rr["boxes"] if b["collision"] and "error" in b.get("tiling", {})],
            "shared": sum(1 for b in rr["boxes"] if b.get("shared_with")),
            "merged_away": sum(1 for b in rr["boxes"] if b.get("merged_into")),
            "tiles": len(rr["tiles"]),
            "min_coverage": min([b["tiling"]["coverage"] for b in coll] or [1.0]),
            "max_protrusion": max([b["tiling"]["protrusion"] for b in coll] or [0.0]),
            "max_sticks_out": max([b["tiling"].get("sticks_out", 0.0) for b in coll] or [0.0]),
            "forced_boxes": sum(1 for b in coll if b["tiling"].get("relaxed") == "forced"),
            "by_neighbours": sum(1 for b in coll if b["tiling"].get("by_neighbours")),
            "doorways_blocked": blocked,
        }
        plan["rooms"].append(rr)
        print("  %-26s brushes %3d  coll.boxes %3d  tiles %4d  coverage>=%.3f  sticks out<=%.0f  relaxed %d forced %d"
              " neighbour %d  doors blocked %d%s"
              % (room, rr["stats"]["brushes"], len(coll), len(rr["tiles"]), rr["stats"]["min_coverage"],
                 rr["stats"]["max_sticks_out"], rr["stats"]["relaxed_boxes"], rr["stats"]["forced_boxes"],
                 rr["stats"]["by_neighbours"], len(blocked),
                 ("  UNTILED %d" % len(rr["stats"]["untiled"])) if rr["stats"]["untiled"] else ""))
    tiles_before_prune = sum(len(room.get("tiles", [])) for room in plan["rooms"])
    tile_optimization = prune_redundant_collision_tiles(plan, catfull)
    plan["collision_tile_optimization"] = tile_optimization
    if tile_optimization.get("pruned"):
        print("  redundant collision proxy removal: %d -> %d tiles; sampled coverage preserved (%d samples); %s"
              % (tile_optimization["before"], tile_optimization["after"], tile_optimization["samples"],
                 tile_optimization["status"]))
    blocked_doorways = sum(len(room.get("stats", {}).get("doorways_blocked", [])) for room in plan["rooms"])
    plan["carrier_budget"] = {
        "schema": "blackwing.map-carrier-budget/1",
        "collision_proxy_carriers": sum(len(room.get("tiles", [])) for room in plan["rooms"]),
        "visual_texture_carriers": 0,
        "collision_proxy_entities_are_stock_brush_clones": True,
        "visual_and_collision_budgets_are_separate": True,
        "collision_budget_before_optimization": tiles_before_prune,
        "doorway_blockers_detected_offline": blocked_doorways,
        "collision_coverage_status": "offline_sampled_only",
        "catalog_evidence": "host_probe_dimensions; not a room runtime test",
        "runtime_verified": False,
    }
    gc = global_check(plan, catfull)
    plan["global_check"] = gc
    plan["alignment_validation"] = alignment_validation_from_plan(plan)
    print("  global check: %d BO3 collision boxes, %d samples, coverage %.4f, worst box %.3f, %d boxes under 95%%"
          % (gc["boxes"], gc["samples"], gc["coverage"], gc["worst_box"], gc["n_below_95"]))
    for lb in gc["boxes_below_95"][:6]:
        print("    under 95%%: %s %s %s %.3f" % (lb["room"], lb["box"], lb["purpose"], lb["coverage"]))
    plan["anchor_bo3"] = anchor
    plan["source_room_dimensions"] = [{
        "room": room["room"],
        "dimensions": [round(room["bounds"]["x1"] - room["bounds"]["x0"], 3),
                       round(room["bounds"]["y1"] - room["bounds"]["y0"], 3),
                       round(room["bounds"]["ceiling_z"] - room["bounds"]["floor_z"], 3)],
        "units": "BO3_Radiant_unit",
        "source_bounds_preserved": True,
    } for room in plan["rooms"]]
    plan["room_dimension_policy"] = "source bounds retained; runtime unit scale is applied once by shared transform"
    plan["total_tiles"] = sum(len(r["tiles"]) for r in plan["rooms"])
    name = a.name or ("%s_%s" % (key, rooms[0] if len(rooms) == 1 else "%drooms" % len(rooms)))
    safe_name = re.sub(r"[^a-z0-9_]", "_", name.lower())
    coordinate_transform = _geo_loader_coordinate_transform(anchor)
    plan["coordinate_transform"] = {
        **coordinate_transform.to_dict(),
        "runtime_anchor_source": "level.gp_%s_base" % safe_name,
        "runtime_yaw_source": "geo_%s_yaw" % safe_name,
        "offline_plan_frame": "BO3_Radiant_Z_up",
        "loader_output_frame": "BO7_dynamic_host_anchor_relative_unverified",
        "runtime_alignment_verified": False,
        "transform_applied_to": ["tile_positions", "room_centers", "floor_heights"],
        "runtime_yaw_applied_by_generated_gsc": True,
    }
    os.makedirs(OUT_DATA, exist_ok=True)
    jp = os.path.join(OUT_DATA, name + "_geo.json")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1)
    print("  plan  %s  (%d tiles total, catalog %s)" % (jp, plan["total_tiles"], cat_name))
    png = os.path.join(OUT_DATA, name + "_fit.png")
    if render_fit(plan, catfull, png):
        print("  png   %s" % png)
    if not a.no_gsc:
        gdir = a.gsc_out or OUT_GSC
        os.makedirs(gdir, exist_ok=True)
        gp = os.path.join(gdir, "zm_geo_%s.gsc" % name)
        with open(gp, "w", encoding="utf-8", newline="\n") as f:
            f.write(gen_loader_gsc(name, plan, MAPS[key][2]))
        print("  gsc   %s" % gp)
        if not a.no_compile:
            compile_check(gp)
    return plan


# ---------------------------------------------------------------- PNG fit check
def render_fit(plan, catfull, path):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("  png   skipped (no Pillow in this Python; use py -3.12)")
        return False
    xs, ys = [], []
    for r in plan["rooms"]:
        b = r["bounds"]
        xs += [b["x0"], b["x1"]]
        ys += [b["y0"], b["y1"]]
    pad = 96
    x0, x1, y0, y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
    W = 1000
    sc = W / float(max(x1 - x0, y1 - y0))
    H = int((y1 - y0) * sc) + 70
    Wp = int((x1 - x0) * sc)
    img = Image.new("RGB", (Wp, H), (250, 250, 247))
    dr = ImageDraw.Draw(img, "RGBA")
    def P(x, y):
        return ((x - x0) * sc, (y1 - y) * sc)
    def poly_of(center, half, yaw):
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            w = add(tuple(center), rot_z((sx * half[0], sy * half[1], 0.0), yaw))
            pts.append(P(w[0], w[1]))
        return pts
    for r in plan["rooms"]:
        b = r["bounds"]
        dr.rectangle([P(b["x0"], b["y1"]), P(b["x1"], b["y0"])], outline=(60, 60, 60), width=2)
        for bx in r["boxes"]:
            col = {"host_floor": (226, 226, 220, 255), "ceiling": None, "wall": (120, 120, 120, 255),
                   "block": (95, 95, 95, 255), "platform": (170, 150, 110, 255), "door": (230, 140, 30, 255)}.get(bx["purpose"])
            if col is None:
                continue
            if bx["kind"] == "clip" and bx["purpose"] != "host_floor":
                dr.polygon(poly_of(bx["center"], bx["half"], bx["yaw"]), outline=(40, 90, 220, 255))
                continue
            dr.polygon(poly_of(bx["center"], bx["half"], bx["yaw"]), fill=col)
        for t in r["tiles"]:
            c, axes, hs = tile_obb(t, catfull[t["cls"]])
            pts = []
            for sx, sy, sz in itertools.product((-1, 1), repeat=3):
                p = add(add(add(tuple(c), mul(axes[0], sx * hs[0])), mul(axes[1], sy * hs[1])), mul(axes[2], sz * hs[2]))
                pts.append((p[0], p[1]))
            hull = convex_hull(pts)
            fill = (230, 140, 30, 70) if t["flag"].startswith("d:") else (40, 170, 80, 60)
            dr.polygon([P(x, y) for x, y in hull], fill=fill, outline=(20, 110, 50, 200))
        global_coverage = (plan.get("global_check") or {}).get("coverage")
        show_missed_samples = global_coverage is None or float(global_coverage) < 0.999999
        if show_missed_samples:
            for bx in r["boxes"]:
                for m in bx.get("tiling", {}).get("missed", []):
                    x, y = P(m[0], m[1])
                    dr.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(220, 30, 30, 255))
        for d in r["doors"]:
            (lx, ly, _lz), (hx, hy, _hz) = d["bbox"]
            dr.rectangle([P(lx, hy), P(hx, ly)], outline=(230, 190, 0, 255), width=2)
        for s in r["player_start_points"]:
            x, y = P(s["origin"][0], s["origin"][1])
            dr.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(30, 80, 230, 255))
        for z in r["zombie_spawns"]:
            o = z.get("origin")
            if o:
                x, y = P(o[0], o[1])
                dr.line([x - 4, y - 4, x + 4, y + 4], fill=(200, 0, 0, 255), width=2)
                dr.line([x - 4, y + 4, x + 4, y - 4], fill=(200, 0, 0, 255), width=2)
    tiles = sum(len(r["tiles"]) for r in plan["rooms"])
    cov = min([r["stats"]["min_coverage"] for r in plan["rooms"]] or [1.0])
    txt = ("%s  %s  catalog=%s  tiles=%d  min coverage=%.1f%%  scale_ok=%s" %
           (plan["map"], ",".join(r["room"] for r in plan["rooms"])[:60], plan["catalog"], tiles, 100 * cov, plan["scale_ok"]))
    dr.rectangle([0, H - 70, Wp, H], fill=(255, 255, 255, 255))
    dr.text((8, H - 64), txt, fill=(0, 0, 0))
    dr.text((8, H - 46), "grey = BO3 wall/block brush, blue outline = BO3 clip brush, orange = door slab, "
                         "green = BO7 collision tile (brush clone)", fill=(40, 40, 40))
    dr.text((8, H - 28), "red dot = globally uncovered sample when global coverage is incomplete; yellow box = door trigger, blue dot = player start, "
                         "red x = zombie spawn; 1 px = %.1f units" % (1.0 / sc), fill=(40, 40, 40))
    img.save(path)
    return True


def convex_hull(pts):
    pts = sorted(set((round(x, 3), round(y, 3)) for x, y in pts))
    if len(pts) <= 2:
        return pts
    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cr(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


# ---------------------------------------------------------------- GSC generation
USINGS = """#using scripts\\common\\utility;
#using scripts\\common\\trace;
#using script_4c770a9a4ad7659c;
#using script_3f8889c16399185c;
"""


def gstr_rows(rows, fname, per=150):
    """rows -> chunked functions returning arrays built by append (no array literal, no 0 index)."""
    out, names = [], []
    for k in range(0, max(1, len(rows)), per):
        n = "%s_%d" % (fname, k // per + 1)
        names.append(n)
        out.append("%s()\n{\n    r = [];\n" % n)
        for row in rows[k:k + per]:
            out.append('    r[r.size] = "%s";\n' % row)
        out.append("    return r;\n}\n\n")
    return names, "".join(out)


LOADER_TMPL = r'''// zm_geo_@KEY@.gsc  (GENERATED by blackwing_bo7_prototype/tools/bo3_room_to_bo7_geo.py - do not hand edit)
// OWN MAP PORT TOOL: the REAL BO3 brushes of @ROOMLIST@ (@MAP@) as BO7 collision on @BO7MAP@.
// Every tile is an invisible script_model that gets the collision of one of this map's own script_brushmodels
// (clonebrushmodeltoscriptmodel), placed and turned to cover one BO3 wall / block / platform / door slab. Classes
// "m:<model>" are Forge props whose collision the probe proved stays when hidden (setmodel + hide, no brush needed).
// Self-contained: no calls into other mod files (it only READS two level fields of the visible layer, see below).
// Kronos rules: no literal 0, append-built arrays, level fields only.
// Only runs on @BO7MAP@ (set geo_@KEY@_anymap 1 to allow any map). Dvars (all default 0 / empty):
//   set geo_@KEY@ 1             build: rooms near a player stream in (nearest first), far rooms stream out
//   set geo_@KEY@_anchor "x y z"  where the BO3 point @ANCHOR@ lands. Default: the visible layer's own anchor
//                               (level.@PLAY@_base once it has anchored, so props + collision line up), else the host
//                               position once alive 5 s.
//   set geo_@KEY@_yaw 90        turn the whole layout around the anchor (0 / 90 / 180 / 270, from the survey). The
//                               visible layer has no yaw, so keep 0 while it is on.
//   set geo_@KEY@_carve 1       also disconnectpaths() on every tile (zombies path around the walls) [default 1]
//   set geo_@KEY@_radius 1500   a room streams in when a player is this close to its floor rectangle [default 1500];
//                               it streams out beyond radius + 800
//   set geo_@KEY@_cap 820       stop spawning when the map has this many entities [default 820; match max ~900]; a
//                               room cut short is retried later, and when capped the farthest live room is evicted
//   set geo_@KEY@_doors "door_a door_b"  bought doors (BO3 door targetnames): their slab tiles go. Doors bought in the
//                               visible layer's PLAY mode (level.@PLAY@_ents door models deleted) open by themselves.
// Debug: kronos\geo_port_dbg\@KEY@.json (census, classes found / missing, per-room spawned counts, live tiles).
// Row: cls|dx|dy|dz|pitch|yaw|roll|scale|flag   (offset from the BO3 anchor, inches; flag w/b/p wall/block/platform,
//      d:<door targetname> door slab). Rooms: name|cx|cy|cz|first_row|row_count|half_x|half_y.
//      Doors: targetname|zone_a|zone_b.
// Tile catalog used by the plan: @CATALOG@ (classes = brush full size "XxYxZ" at zero angles).
@USINGS@
autoexec gp_@KEY@_autoexec()
{
    level thread gp_@KEY@_main();
}

gp_@KEY@_log(gate, msg)
{
    level.gp_@KEY@_lgg = gate;
    level.gp_@KEY@_lgm = msg;
    if (!isdefined(level.gp_@KEY@_lg))
    {
        level.gp_@KEY@_lg = [];
    }
    if (isdefined(level.gp_@KEY@_lg[level.gp_@KEY@_lgg]) && level.gp_@KEY@_lg[level.gp_@KEY@_lgg] == level.gp_@KEY@_lgm)
    {
        return;
    }
    level.gp_@KEY@_lg[level.gp_@KEY@_lgg] = level.gp_@KEY@_lgm;
    setdvar(@"geo_@KEY@_dbg", "geo @KEY@ " + level.gp_@KEY@_lgg + ": " + level.gp_@KEY@_lgm);
    nengine_store_set("geo_port_dbg", "@KEY@." + level.gp_@KEY@_lgg, level.gp_@KEY@_lgm);
    nengine_store_set("geo_port_dbg", "@KEY@.last", level.gp_@KEY@_lgg + ": " + level.gp_@KEY@_lgm);
    nengine_store_save("geo_port_dbg", "@KEY@");
}

gp_@KEY@_init()
{
    level.gp_@KEY@_rows = [];
    level.gp_@KEY@_rooms = [];
    level.gp_@KEY@_drows = [];
@ROWCALLS@
    level.gp_@KEY@_spawned = [];
    level.gp_@KEY@_ents = [];
    for (level.gp_@KEY@_i = int("0"); level.gp_@KEY@_i < level.gp_@KEY@_rooms.size; level.gp_@KEY@_i++)
    {
        level.gp_@KEY@_spawned[level.gp_@KEY@_i] = int("0");
        level.gp_@KEY@_ents[level.gp_@KEY@_i] = [];
    }
    level.gp_@KEY@_anchored = int("0");
    level.gp_@KEY@_census_done = int("0");
    level.gp_@KEY@_live = int("0");
    level.gp_@KEY@_pd_n = int("-1");
    level.gp_@KEY@_open = "";
    level.gp_@KEY@_ok = int("1");
}

gp_@KEY@_append(src)
{
    level.gp_@KEY@_src = src;
    for (level.gp_@KEY@_k = int("0"); level.gp_@KEY@_k < level.gp_@KEY@_src.size; level.gp_@KEY@_k++)
    {
        level.gp_@KEY@_rows[level.gp_@KEY@_rows.size] = level.gp_@KEY@_src[level.gp_@KEY@_k];
    }
}

gp_@KEY@_append_rooms(src)
{
    level.gp_@KEY@_src = src;
    for (level.gp_@KEY@_k = int("0"); level.gp_@KEY@_k < level.gp_@KEY@_src.size; level.gp_@KEY@_k++)
    {
        level.gp_@KEY@_rooms[level.gp_@KEY@_rooms.size] = level.gp_@KEY@_src[level.gp_@KEY@_k];
    }
}

gp_@KEY@_append_doors(src)
{
    level.gp_@KEY@_src = src;
    for (level.gp_@KEY@_k = int("0"); level.gp_@KEY@_k < level.gp_@KEY@_src.size; level.gp_@KEY@_k++)
    {
        level.gp_@KEY@_drows[level.gp_@KEY@_drows.size] = level.gp_@KEY@_src[level.gp_@KEY@_k];
    }
}

gp_@KEY@_map_ok()
{
    level.gp_@KEY@_mn = getdvar(@"mapname", "");
    if (!isdefined(level.gp_@KEY@_mn))
    {
        level.gp_@KEY@_mn = "";
    }
    level.gp_@KEY@_ls = "";
    if (isdefined(level.script))
    {
        level.gp_@KEY@_ls = "" + level.script;
    }
    level.gp_@KEY@_mapok = int("0");
    if (level.gp_@KEY@_mn == "@BO7MAP@" || level.gp_@KEY@_ls == "@BO7MAP@" || getdvarint(@"geo_@KEY@_anymap", int("0")) == 1)
    {
        level.gp_@KEY@_mapok = int("1");
    }
}

gp_@KEY@_main()
{
    gp_@KEY@_log("start", "waiting for level.gamemodebundle (max 20 s)");
    level.gp_@KEY@_wt = int("0");
    while (!isdefined(level.gamemodebundle))
    {
        if (!isdefined(level.gp_@KEY@_wt))
        {
            level.gp_@KEY@_wt = int("0");
        }
        if (level.gp_@KEY@_wt >= 400)
        {
            break;
        }
        wait 0.05;
        if (isdefined(level.gp_@KEY@_wt))
        {
            level.gp_@KEY@_wt = level.gp_@KEY@_wt + 1;
        }
    }
    gp_@KEY@_init();
    gp_@KEY@_log("init", "" + level.gp_@KEY@_rows.size + " tile rows in " + level.gp_@KEY@_rooms.size + " rooms, " + level.gp_@KEY@_drows.size + " doors");
    for (;;)
    {
        wait 1;
        if (!isdefined(level.gp_@KEY@_ok) || !isdefined(level.gp_@KEY@_rows) || !isdefined(level.gp_@KEY@_spawned))
        {
            gp_@KEY@_init();
            gp_@KEY@_log("state", "level fields were wiped - re-made");
        }
        level.gp_@KEY@_want = getdvarint(@"geo_@KEY@", int("0"));
        if (level.gp_@KEY@_want != 1)
        {
            gp_@KEY@_clear_all();
            level.gp_@KEY@_anchored = int("0");
            gp_@KEY@_log("dvar", "geo_@KEY@ is off");
            continue;
        }
        gp_@KEY@_map_ok();
        if (level.gp_@KEY@_mapok != 1)
        {
            gp_@KEY@_log("dvar", "geo_@KEY@ is on, but this is not @BO7MAP@ (" + level.gp_@KEY@_mn + "); set geo_@KEY@_anymap 1 to build anyway");
            continue;
        }
        gp_@KEY@_log("dvar", "geo_@KEY@ is on");
        if (level.gp_@KEY@_census_done != 1)
        {
            gp_@KEY@_census();
        }
        if (level.gp_@KEY@_anchored != 1)
        {
            gp_@KEY@_set_anchor();
            continue;
        }
        gp_@KEY@_play_doors();
        gp_@KEY@_doors();
        gp_@KEY@_stream();
    }
}

// Every script_brushmodel of the map with zero angles, keyed by its full size "XxYxZ" (rounded).
gp_@KEY@_census()
{
    level.gp_@KEY@_cls = [];
    level.gp_@KEY@_clsall = [];
    level.gp_@KEY@_cls_n = int("0");
    level.gp_@KEY@_b = getentarray("script_brushmodel", "classname");
    if (!isdefined(level.gp_@KEY@_b))
    {
        level.gp_@KEY@_b = [];
    }
    for (level.gp_@KEY@_ci = int("0"); level.gp_@KEY@_ci < level.gp_@KEY@_b.size; level.gp_@KEY@_ci++)
    {
        level.gp_@KEY@_e = level.gp_@KEY@_b[level.gp_@KEY@_ci];
        if (!isdefined(level.gp_@KEY@_e) || !isdefined(level.gp_@KEY@_e.angles))
        {
            continue;
        }
        level.gp_@KEY@_ea = level.gp_@KEY@_e.angles;
        if (abs(level.gp_@KEY@_ea[int("0")]) > 0.5 || abs(level.gp_@KEY@_ea[1]) > 0.5 || abs(level.gp_@KEY@_ea[2]) > 0.5)
        {
            continue;
        }
        level.gp_@KEY@_hs = level.gp_@KEY@_e getboundshalfsize();
        if (!isdefined(level.gp_@KEY@_hs))
        {
            continue;
        }
        level.gp_@KEY@_ck = "" + int(level.gp_@KEY@_hs[int("0")] * 2 + 0.5) + "x" + int(level.gp_@KEY@_hs[1] * 2 + 0.5) + "x" + int(level.gp_@KEY@_hs[2] * 2 + 0.5);
        if (!isdefined(level.gp_@KEY@_cls[level.gp_@KEY@_ck]))
        {
            level.gp_@KEY@_cls[level.gp_@KEY@_ck] = level.gp_@KEY@_e;
            level.gp_@KEY@_cls_n = level.gp_@KEY@_cls_n + 1;
            level.gp_@KEY@_clsall[level.gp_@KEY@_ck] = [];
        }
        level.gp_@KEY@_clsall[level.gp_@KEY@_ck][level.gp_@KEY@_clsall[level.gp_@KEY@_ck].size] = level.gp_@KEY@_e;
    }
    level.gp_@KEY@_census_done = int("1");
    level.gp_@KEY@_missing = "";
@CLSCHECK@
    gp_@KEY@_log("census", "" + level.gp_@KEY@_b.size + " script_brushmodels, " + level.gp_@KEY@_cls_n + " size classes; plan classes missing:" + level.gp_@KEY@_missing);
}

gp_@KEY@_set_anchor()
{
    level.gp_@KEY@_a = getdvar(@"geo_@KEY@_anchor", "");
    if (isdefined(level.gp_@KEY@_a) && level.gp_@KEY@_a != "")
    {
        level.gp_@KEY@_af = strtok(level.gp_@KEY@_a, " ");
        if (level.gp_@KEY@_af.size >= 3)
        {
            level.gp_@KEY@_base = (float(level.gp_@KEY@_af[int("0")]), float(level.gp_@KEY@_af[1]), float(level.gp_@KEY@_af[2]));
            level.gp_@KEY@_anchored = int("1");
            gp_@KEY@_log("anchor", "dvar anchor " + level.gp_@KEY@_a);
            return;
        }
    }
    // the visible prop layer (blackwing_rooms) anchored first: use its point, so walls sit under its props
    if (isdefined(level.@PLAY@_anchored) && level.@PLAY@_anchored == 1 && isdefined(level.@PLAY@_base))
    {
        level.gp_@KEY@_base = level.@PLAY@_base;
        level.gp_@KEY@_anchored = int("1");
        gp_@KEY@_log("anchor", "visible layer anchor " + int(level.gp_@KEY@_base[int("0")]) + " " + int(level.gp_@KEY@_base[1]) + " " + int(level.gp_@KEY@_base[2]));
        return;
    }
    if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[int("0")]))
    {
        gp_@KEY@_log("anchor", "waiting for a player");
        return;
    }
    level.gp_@KEY@_host = level.players[int("0")];
    if (!isalive(level.gp_@KEY@_host))
    {
        level.gp_@KEY@_alive = int("0");
        gp_@KEY@_log("anchor", "waiting: host not alive");
        return;
    }
    if (!isdefined(level.gp_@KEY@_alive))
    {
        level.gp_@KEY@_alive = int("0");
    }
    level.gp_@KEY@_alive = level.gp_@KEY@_alive + 1;
    if (level.gp_@KEY@_alive < 5)
    {
        gp_@KEY@_log("anchor", "waiting: host alive " + level.gp_@KEY@_alive + " s of 5");
        return;
    }
    // a visible layer is switched on but has not anchored yet (it waits for "playing" + 5 s): give it 60 s
    if ((getdvarint(@"@PLAY@", int("0")) == 1 || getdvarint(@"@PLAY@_props", int("0")) == 1 || getdvarint(@"@PLAY@_play", int("0")) == 1) && level.gp_@KEY@_alive < 60)
    {
        gp_@KEY@_log("anchor", "waiting for the visible layer (@PLAY@) to anchor, " + level.gp_@KEY@_alive + " s of 60");
        return;
    }
    level.gp_@KEY@_base = level.gp_@KEY@_host.origin;
    level.gp_@KEY@_anchored = int("1");
    gp_@KEY@_log("anchor", "host position " + int(level.gp_@KEY@_base[int("0")]) + " " + int(level.gp_@KEY@_base[1]) + " " + int(level.gp_@KEY@_base[2]));
}

// level.gp_@KEY@_dx/dy/dz -> level.gp_@KEY@_w (world point), layout yaw applied around the anchor.
gp_@KEY@_world()
{
    level.gp_@KEY@_ry = float(getdvar(@"geo_@KEY@_yaw", "0"));
    level.gp_@KEY@_rc = cos(level.gp_@KEY@_ry);
    level.gp_@KEY@_rs = sin(level.gp_@KEY@_ry);
    level.gp_@KEY@_w = level.gp_@KEY@_base + (level.gp_@KEY@_dx * level.gp_@KEY@_rc - level.gp_@KEY@_dy * level.gp_@KEY@_rs, level.gp_@KEY@_dx * level.gp_@KEY@_rs + level.gp_@KEY@_dy * level.gp_@KEY@_rc, level.gp_@KEY@_dz);
}

// level.gp_@KEY@_near = 2D distance from the nearest living player to room level.gp_@KEY@_ri's floor rectangle
gp_@KEY@_room_near()
{
    level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_ri], "|");
    level.gp_@KEY@_rcx = float(level.gp_@KEY@_rf[1]);
    level.gp_@KEY@_rcy = float(level.gp_@KEY@_rf[2]);
    level.gp_@KEY@_rhx = float(level.gp_@KEY@_rf[6]);
    level.gp_@KEY@_rhy = float(level.gp_@KEY@_rf[7]);
    level.gp_@KEY@_ry = float(getdvar(@"geo_@KEY@_yaw", "0"));
    level.gp_@KEY@_rc = cos(level.gp_@KEY@_ry);
    level.gp_@KEY@_rs = sin(level.gp_@KEY@_ry);
    level.gp_@KEY@_near = 999999999;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.gp_@KEY@_pi = int("0"); level.gp_@KEY@_pi < level.players.size; level.gp_@KEY@_pi++)
    {
        if (!isdefined(level.players[level.gp_@KEY@_pi]) || !isalive(level.players[level.gp_@KEY@_pi]))
        {
            continue;
        }
        // player position in the BO3 layout frame (undo the anchor and the layout yaw)
        level.gp_@KEY@_pv = level.players[level.gp_@KEY@_pi].origin - level.gp_@KEY@_base;
        level.gp_@KEY@_lx = level.gp_@KEY@_pv[int("0")] * level.gp_@KEY@_rc + level.gp_@KEY@_pv[1] * level.gp_@KEY@_rs;
        level.gp_@KEY@_ly = level.gp_@KEY@_pv[1] * level.gp_@KEY@_rc - level.gp_@KEY@_pv[int("0")] * level.gp_@KEY@_rs;
        level.gp_@KEY@_ex = abs(level.gp_@KEY@_lx - level.gp_@KEY@_rcx) - level.gp_@KEY@_rhx;
        level.gp_@KEY@_ey = abs(level.gp_@KEY@_ly - level.gp_@KEY@_rcy) - level.gp_@KEY@_rhy;
        if (level.gp_@KEY@_ex < int("0"))
        {
            level.gp_@KEY@_ex = int("0");
        }
        if (level.gp_@KEY@_ey < int("0"))
        {
            level.gp_@KEY@_ey = int("0");
        }
        level.gp_@KEY@_d = distance2d((float("0"), float("0"), float("0")), (level.gp_@KEY@_ex, level.gp_@KEY@_ey, float("0")));
        if (level.gp_@KEY@_d < level.gp_@KEY@_near)
        {
            level.gp_@KEY@_near = level.gp_@KEY@_d;
        }
    }
}

// one step per second, AT MOST ONE ACTION per step and 1.5 s between actions (11-29 23:40: a pack that kept spawning and
// deleting partial rooms at the 820 entity limit crashed the game):
//  * work cap = geo_@KEY@_cap (820) - 80 = 740: a room is only built when ALL its tiles fit under it (no partial rooms);
//  * a room stays at least 10 s once built and streams out only when every player is radius + 800 away;
//  * to make space, only a room OUTSIDE the stream radius may be evicted (no ping-pong between two near rooms);
//  * a room whose build hit the cap anyway is removed again and rests 20 s.
// level.gp_@KEY@_lastact = gettime() of the last build / removal (the self-test waits for 4 s of calm).
gp_@KEY@_stream()
{
    level.gp_@KEY@_rad = getdvarint(@"geo_@KEY@_radius", 1500);
    if (level.gp_@KEY@_rad < 128)
    {
        level.gp_@KEY@_rad = 1500;
    }
    level.gp_@KEY@_cap = getdvarint(@"geo_@KEY@_cap", 820);
    if (level.gp_@KEY@_cap < 100)
    {
        level.gp_@KEY@_cap = 820;
    }
    level.gp_@KEY@_wcap = level.gp_@KEY@_cap - 80;
    if (!isdefined(level.gp_@KEY@_tload))
    {
        level.gp_@KEY@_tload = [];
        level.gp_@KEY@_trest = [];
        level.gp_@KEY@_lastact = int("0");
    }
    if (gettime() - level.gp_@KEY@_lastact < 1500)
    {
        return;
    }
    if (!isdefined(level.gp_@KEY@_streamlog))
    {
        level.gp_@KEY@_streamlog = gettime();
        gp_@KEY@_log("start", "stream loop running: radius " + level.gp_@KEY@_rad + ", work cap " + level.gp_@KEY@_wcap + ", start room " + int("@STARTROOM@") + ", map entities " + getentarray().size);
    }
    level.gp_@KEY@_mind = 999999999;
    level.gp_@KEY@_minr = int("-1");
    level.gp_@KEY@_best = int("-1");
    level.gp_@KEY@_bestd = 999999999;
    level.gp_@KEY@_far = int("-1");
    level.gp_@KEY@_fard = int("-1");
    level.gp_@KEY@_out = int("-1");
    level.gp_@KEY@_anyfar = int("-1");
    level.gp_@KEY@_anyfard = int("-1");
    level.gp_@KEY@_ofar = int("-1");
    level.gp_@KEY@_ofard = int("-1");
    if (!isdefined(level.gp_@KEY@_force))
    {
        level.gp_@KEY@_force = int("-1");
    }
    for (level.gp_@KEY@_ri = int("0"); level.gp_@KEY@_ri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_ri++)
    {
        gp_@KEY@_room_near();
        if (level.gp_@KEY@_near < level.gp_@KEY@_mind)
        {
            level.gp_@KEY@_mind = level.gp_@KEY@_near;
            level.gp_@KEY@_minr = level.gp_@KEY@_ri;
        }
        level.gp_@KEY@_st = level.gp_@KEY@_spawned[level.gp_@KEY@_ri];
        if (level.gp_@KEY@_st != int("0"))
        {
            if (!isdefined(level.gp_@KEY@_tload[level.gp_@KEY@_ri]))
            {
                level.gp_@KEY@_tload[level.gp_@KEY@_ri] = gettime();
            }
            level.gp_@KEY@_held = gettime() - level.gp_@KEY@_tload[level.gp_@KEY@_ri];
            if (level.gp_@KEY@_near > level.gp_@KEY@_rad + 800 && level.gp_@KEY@_held >= 10000 && level.gp_@KEY@_out < int("0"))
            {
                level.gp_@KEY@_out = level.gp_@KEY@_ri;
            }
            if (level.gp_@KEY@_ri != level.gp_@KEY@_force && level.gp_@KEY@_near > level.gp_@KEY@_anyfard)
            {
                level.gp_@KEY@_anyfar = level.gp_@KEY@_ri;
                level.gp_@KEY@_anyfard = level.gp_@KEY@_near;
            }
            // import packs: a loaded room the players are NOT in (held 10 s+) may give way to the room they ARE in
            if (level.gp_@KEY@_near > 64 && level.gp_@KEY@_held >= 10000 && level.gp_@KEY@_near > level.gp_@KEY@_ofard)
            {
                level.gp_@KEY@_ofar = level.gp_@KEY@_ri;
                level.gp_@KEY@_ofard = level.gp_@KEY@_near;
            }
            if (level.gp_@KEY@_near > level.gp_@KEY@_rad && level.gp_@KEY@_held >= 10000 && level.gp_@KEY@_near > level.gp_@KEY@_fard)
            {
                level.gp_@KEY@_far = level.gp_@KEY@_ri;
                level.gp_@KEY@_fard = level.gp_@KEY@_near;
            }
            continue;
        }
        if (isdefined(level.gp_@KEY@_trest[level.gp_@KEY@_ri]) && gettime() < level.gp_@KEY@_trest[level.gp_@KEY@_ri])
        {
            continue;
        }
        if (level.gp_@KEY@_near < level.gp_@KEY@_rad && level.gp_@KEY@_near < level.gp_@KEY@_bestd)
        {
            level.gp_@KEY@_best = level.gp_@KEY@_ri;
            level.gp_@KEY@_bestd = level.gp_@KEY@_near;
        }
    }
    // rebuild request (the self-test switched a class's source brush): remove the loaded rooms one per step
    if (isdefined(level.gp_@KEY@_rebuild) && level.gp_@KEY@_rebuild == 1)
    {
        for (level.gp_@KEY@_ri = int("0"); level.gp_@KEY@_ri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_ri++)
        {
            if (level.gp_@KEY@_spawned[level.gp_@KEY@_ri] != int("0"))
            {
                gp_@KEY@_clear_room();
                level.gp_@KEY@_lastact = gettime();
                return;
            }
        }
        level.gp_@KEY@_rebuild = int("0");
    }
    // the START room loads first, whatever the radius (import packs: @STARTROOM@ >= 0), until it has been built once
    level.gp_@KEY@_sr = int("@STARTROOM@");
    if (level.gp_@KEY@_sr >= int("0") && level.gp_@KEY@_sr < level.gp_@KEY@_rooms.size && !isdefined(level.gp_@KEY@_srdone))
    {
        if (level.gp_@KEY@_spawned[level.gp_@KEY@_sr] != int("0"))
        {
            level.gp_@KEY@_srdone = int("1");
        }
        else if (level.gp_@KEY@_force < int("0"))
        {
            level.gp_@KEY@_best = level.gp_@KEY@_sr;
            level.gp_@KEY@_bestd = int("0");
        }
    }
    // a FORCED room (level.gp_@KEY@_force, the self-test's door room) comes first; any other room may go for it
    if (level.gp_@KEY@_force >= int("0") && level.gp_@KEY@_force < level.gp_@KEY@_rooms.size && level.gp_@KEY@_spawned[level.gp_@KEY@_force] == int("0"))
    {
        level.gp_@KEY@_best = level.gp_@KEY@_force;
        level.gp_@KEY@_bestd = int("0");
        level.gp_@KEY@_far = level.gp_@KEY@_anyfar;
        level.gp_@KEY@_out = int("-1");
    }
    // 1. a far room streams out (players left it)
    if (level.gp_@KEY@_out >= int("0"))
    {
        level.gp_@KEY@_ri = level.gp_@KEY@_out;
        gp_@KEY@_clear_room();
        level.gp_@KEY@_lastact = gettime();
        return;
    }
    if (level.gp_@KEY@_best < int("0"))
    {
        // nothing to build: say why every 10 s (no player near any room -> was the host moved to the start?)
        if (!isdefined(level.gp_@KEY@_idlelog) || gettime() - level.gp_@KEY@_idlelog > 10000)
        {
            level.gp_@KEY@_idlelog = gettime();
            level.gp_@KEY@_lsp = int("0");
            for (level.gp_@KEY@_ri = int("0"); level.gp_@KEY@_ri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_ri++)
            {
                if (level.gp_@KEY@_spawned[level.gp_@KEY@_ri] != int("0"))
                {
                    level.gp_@KEY@_lsp++;
                }
            }
            level.gp_@KEY@_ptxt = "no player";
            if (isdefined(level.players) && level.players.size > int("0") && isdefined(level.players[int("0")]))
            {
                level.gp_@KEY@_ptxt = "player 0 at " + int(level.players[int("0")].origin[int("0")]) + " " + int(level.players[int("0")].origin[1]) + " (" + int(distance2d(level.players[int("0")].origin, level.gp_@KEY@_base)) + " from the anchor)";
            }
            if (level.gp_@KEY@_minr >= int("0"))
            {
                level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_minr], "|");
                gp_@KEY@_log("idle", "no room to build: " + level.gp_@KEY@_lsp + " loaded, nearest room " + level.gp_@KEY@_rf[int("0")] + " " + int(level.gp_@KEY@_mind) + " away (radius " + level.gp_@KEY@_rad + "), " + level.gp_@KEY@_ptxt);
            }
        }
        return;
    }
    // 2. the nearest missing room: built only when all its tiles fit under the work cap
    level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_best], "|");
    level.gp_@KEY@_need = int(level.gp_@KEY@_rf[5]);
    level.gp_@KEY@_free = level.gp_@KEY@_wcap - getentarray().size;
    // import packs: a running self-test keeps room for its own clones (level.gp_@KEY@_streserve)
    if (isdefined(level.gp_@KEY@_streserve))
    {
        level.gp_@KEY@_free = level.gp_@KEY@_free - level.gp_@KEY@_streserve;
    }
    if (level.gp_@KEY@_need > level.gp_@KEY@_free)
    {
        // 3. make space: only a room outside the stream radius (held 10 s+) may go; import packs (start room set):
        // when a player stands IN the missing room, the farthest loaded room he is not in may go too (11-30 Giant in
        // the Ashes Farm stalled with 3 near rooms loaded and the 4th, 112 away, waiting with 30 free)
        // and (11-30 retest: a room 112 away waited forever behind 3 nearer ones) the farthest loaded room no player
        // is in gives way whenever it is farther than the waiting room, so loading follows the nearest rooms
        if (level.gp_@KEY@_far < int("0") && int("@STARTROOM@") >= int("0") && level.gp_@KEY@_ofar >= int("0") && (level.gp_@KEY@_bestd < 32 || level.gp_@KEY@_ofard > level.gp_@KEY@_bestd + 32))
        {
            level.gp_@KEY@_far = level.gp_@KEY@_ofar;
        }
        if (level.gp_@KEY@_far >= int("0"))
        {
            level.gp_@KEY@_ri = level.gp_@KEY@_far;
            gp_@KEY@_clear_room();
            level.gp_@KEY@_lastact = gettime();
            gp_@KEY@_log("evict", "room " + level.gp_@KEY@_far + " (outside the radius) streamed out to make space for room " + level.gp_@KEY@_rf[int("0")]);
            return;
        }
        gp_@KEY@_log("wait", "room " + level.gp_@KEY@_rf[int("0")] + " (" + int(level.gp_@KEY@_bestd) + " away, radius " + level.gp_@KEY@_rad + ") needs " + level.gp_@KEY@_need + " entities, " + level.gp_@KEY@_free + " free under the work cap " + level.gp_@KEY@_wcap + " (waiting: every loaded room is inside the radius or held under 10 s)");
        return;
    }
    level.gp_@KEY@_ri = level.gp_@KEY@_best;
    gp_@KEY@_spawn_room();
    level.gp_@KEY@_lastact = gettime();
}

// spawns every row of room level.gp_@KEY@_ri (16 per frame). If the map still reaches the work cap on the way (zombies
// spawn meanwhile), the room is removed again and rests 20 s: never a half-built room.
gp_@KEY@_spawn_room()
{
    level.gp_@KEY@_rf = strtok(level.gp_@KEY@_rooms[level.gp_@KEY@_ri], "|");
    level.gp_@KEY@_r0 = int(level.gp_@KEY@_rf[4]);
    level.gp_@KEY@_rn = int(level.gp_@KEY@_rf[5]);
    level.gp_@KEY@_sfz = float(level.gp_@KEY@_rf[3]);
    level.gp_@KEY@_ents[level.gp_@KEY@_ri] = [];
    level.gp_@KEY@_made = int("0");
    level.gp_@KEY@_rbents = getentarray().size;
    level.gp_@KEY@_miss = int("0");
    level.gp_@KEY@_capped = int("0");
    level.gp_@KEY@_wcap = level.gp_@KEY@_cap - 80;
    level.gp_@KEY@_spawned[level.gp_@KEY@_ri] = int("1");
    for (level.gp_@KEY@_j = int("0"); level.gp_@KEY@_j < level.gp_@KEY@_rn; level.gp_@KEY@_j++)
    {
        if (getentarray().size >= level.gp_@KEY@_wcap + 40)
        {
            level.gp_@KEY@_capped = int("1");
            break;
        }
        level.gp_@KEY@_row = level.gp_@KEY@_rows[level.gp_@KEY@_r0 + level.gp_@KEY@_j];
        gp_@KEY@_spawn_row();
        if (level.gp_@KEY@_j % 16 == 15)
        {
            wait 0.05;
        }
    }
    level.gp_@KEY@_live = level.gp_@KEY@_live + level.gp_@KEY@_made;
    if (!isdefined(level.gp_@KEY@_tload))
    {
        level.gp_@KEY@_tload = [];
        level.gp_@KEY@_trest = [];
    }
    level.gp_@KEY@_tload[level.gp_@KEY@_ri] = gettime();
    if (level.gp_@KEY@_capped == 1)
    {
        gp_@KEY@_clear_room();
        level.gp_@KEY@_trest[level.gp_@KEY@_ri] = gettime() + 20000;
        gp_@KEY@_log("room." + level.gp_@KEY@_rf[int("0")], "hit the entity limit while building (" + level.gp_@KEY@_made + " of " + level.gp_@KEY@_rn + "): removed again, rests 20 s; map entities " + getentarray().size);
        return;
    }
    gp_@KEY@_log("room." + level.gp_@KEY@_rf[int("0")], "spawned " + level.gp_@KEY@_made + " of " + level.gp_@KEY@_rn + " tiles, " + level.gp_@KEY@_miss + " without a brush class; live tiles " + level.gp_@KEY@_live + ", map entities " + getentarray().size);
}

gp_@KEY@_spawn_row()
{
    level.gp_@KEY@_f = strtok(level.gp_@KEY@_row, "|");
    if (level.gp_@KEY@_f.size < 9)
    {
        return;
    }
    level.gp_@KEY@_flag = level.gp_@KEY@_f[8];
    gp_@KEY@_door_open();
    if (level.gp_@KEY@_isopen == 1)
    {
        return;
    }
    level.gp_@KEY@_isprop = int("0");
    if (getsubstr(level.gp_@KEY@_f[int("0")], int("0"), 2) == "m:")
    {
        level.gp_@KEY@_isprop = int("1");
    }
    else
    {
        level.gp_@KEY@_src_b = level.gp_@KEY@_cls[level.gp_@KEY@_f[int("0")]];
        if (!isdefined(level.gp_@KEY@_src_b))
        {
            level.gp_@KEY@_miss = level.gp_@KEY@_miss + 1;
            return;
        }
        // 11-30 Tantive: tiles cloned from the class's ONE source brush lost player collision while a fresh clone
        // of another brush of the same class blocked -> suspected per-source clone limit: share the class's tiles
        // round-robin over every census brush of that size (dvar geo_@KEY@_rr, default @RR@)
        if (getdvar(@"geo_@KEY@_rr", "@RR@") == "1" && isdefined(level.gp_@KEY@_clsall) && isdefined(level.gp_@KEY@_clsall[level.gp_@KEY@_f[int("0")]]))
        {
            if (!isdefined(level.gp_@KEY@_rrn))
            {
                level.gp_@KEY@_rrn = [];
            }
            if (!isdefined(level.gp_@KEY@_rrn[level.gp_@KEY@_f[int("0")]]))
            {
                level.gp_@KEY@_rrn[level.gp_@KEY@_f[int("0")]] = int("0");
            }
            level.gp_@KEY@_rrl = level.gp_@KEY@_clsall[level.gp_@KEY@_f[int("0")]];
            level.gp_@KEY@_src_b = level.gp_@KEY@_rrl[level.gp_@KEY@_rrn[level.gp_@KEY@_f[int("0")]] % level.gp_@KEY@_rrl.size];
            level.gp_@KEY@_rrn[level.gp_@KEY@_f[int("0")]] = level.gp_@KEY@_rrn[level.gp_@KEY@_f[int("0")]] + 1;
        }
    }
    level.gp_@KEY@_dx = float(level.gp_@KEY@_f[1]);
    level.gp_@KEY@_dy = float(level.gp_@KEY@_f[2]);
    level.gp_@KEY@_dz = float(level.gp_@KEY@_f[3]);
    gp_@KEY@_world();
    // ground snap (dvar geo_@KEY@_snap, default @SNAP@): tile height above its room floor, measured from the host
    // navmesh next to the tile (the host ground is not flat; 11-30 self-test: tiles pushed through = floating)
    if (getdvar(@"geo_@KEY@_snap", "@SNAP@") == "1" && isdefined(level.gp_@KEY@_sfz))
    {
        // ground = the HIGHEST of 5 navmesh samples (the tile spot and 48 out on each side): under slopes / stairs a
        // single sample can be far down. 11-30 Paradox self-test: tiles with their middle under ~70 above the ground
        // were sunk and let the player through, so a tile's bottom never goes more than 8 under that ground.
        level.gp_@KEY@_gz = undefined;
        level.gp_@KEY@_gzl = undefined;
        for (level.gp_@KEY@_gk = int("0"); level.gp_@KEY@_gk < 5; level.gp_@KEY@_gk++)
        {
            level.gp_@KEY@_go = (float("0"), float("0"), float("0"));
            if (level.gp_@KEY@_gk == 1)
            {
                level.gp_@KEY@_go = (float("48"), float("0"), float("0"));
            }
            else if (level.gp_@KEY@_gk == 2)
            {
                level.gp_@KEY@_go = (float("-48"), float("0"), float("0"));
            }
            else if (level.gp_@KEY@_gk == 3)
            {
                level.gp_@KEY@_go = (float("0"), float("48"), float("0"));
            }
            else if (level.gp_@KEY@_gk == 4)
            {
                level.gp_@KEY@_go = (float("0"), float("-48"), float("0"));
            }
            level.gp_@KEY@_gnp = getclosestpointonnavmesh(level.gp_@KEY@_w + level.gp_@KEY@_go);
            if (isdefined(level.gp_@KEY@_gnp) && distance2d(level.gp_@KEY@_gnp, level.gp_@KEY@_w) < 200)
            {
                if (!isdefined(level.gp_@KEY@_gz) || level.gp_@KEY@_gnp[2] > level.gp_@KEY@_gz)
                {
                    level.gp_@KEY@_gz = level.gp_@KEY@_gnp[2];
                }
                if (!isdefined(level.gp_@KEY@_gzl) || level.gp_@KEY@_gnp[2] < level.gp_@KEY@_gzl)
                {
                    level.gp_@KEY@_gzl = level.gp_@KEY@_gnp[2];
                }
            }
        }
        if (isdefined(level.gp_@KEY@_gz))
        {
            // on a slope the wall stands on the LOW side, but never more than 64 under the highest sample (stairs /
            // a navmesh point far below); 11-30 Naboo: a tile lifted to the high side left a 52-unit gap under it
            if (isdefined(level.gp_@KEY@_gzl) && level.gp_@KEY@_gzl > level.gp_@KEY@_gz - 64)
            {
                level.gp_@KEY@_gz = level.gp_@KEY@_gzl;
            }
            else
            {
                level.gp_@KEY@_gz = level.gp_@KEY@_gz - 64;
            }
            // height above the room floor; the lowest tile row is lifted so its bottom sits at most 8 under the ground
            level.gp_@KEY@_grel = float(level.gp_@KEY@_f[3]) - level.gp_@KEY@_sfz;
            level.gp_@KEY@_gsz = strtok(level.gp_@KEY@_f[int("0")], "x");
            if (level.gp_@KEY@_gsz.size >= 3)
            {
                level.gp_@KEY@_ghalf = float(level.gp_@KEY@_gsz[2]) / 2;
                if (level.gp_@KEY@_grel < level.gp_@KEY@_ghalf - 8)
                {
                    level.gp_@KEY@_grel = level.gp_@KEY@_ghalf - 8;
                }
            }
            level.gp_@KEY@_w = (level.gp_@KEY@_w[int("0")], level.gp_@KEY@_w[1], level.gp_@KEY@_gz + level.gp_@KEY@_grel);
        }
    }
    level.gp_@KEY@_ang = (float(level.gp_@KEY@_f[4]), float(level.gp_@KEY@_f[5]) + level.gp_@KEY@_ry, float(level.gp_@KEY@_f[6]));
    
    // COLLABORATOR BREAKTHROUGH: Forge zs_clip_make + playerphysicstrace + midpoint fix
    // Proven spawn sequence (One Window Challenge, zm_sat_scarab):
    // 1. Select validated donor -> 2. Calc final pos -> 3. Spawn at FINAL pos
    // 4. dontinterpolate() -> 5. Angles BEFORE clone -> 6. clonebrushmodeltoscriptmodel
    // 7. solid() or createnavobstaclebybounds -> 8. disconnectpaths() where needed
    // 9. NEVER move/scale after clone
    // CRITICAL FIX: getboundsmidpoint() is origin-relative. DO NOT subtract donor.origin again.
    
    // Validate donor (unrotated, no portal/trigger/volume, thin 4-24, long 24-200, height 24-200)
    level.gp_@KEY@_src_ang = level.gp_@KEY@_src_b.angles;
    level.gp_@KEY@_src_h = level.gp_@KEY@_src_b getboundshalfsize();
    level.gp_@KEY@_valid = 1;
    if (isdefined(level.gp_@KEY@_src_ang))
    {
        if (abs(level.gp_@KEY@_src_ang[int("0")]) > 0.5 || abs(level.gp_@KEY@_src_ang[1]) > 0.5 || abs(level.gp_@KEY@_src_ang[2]) > 0.5)
        {
            level.gp_@KEY@_valid = int("0");
        }
    }
    level.gp_@KEY@_tn = "";
    if (isdefined(level.gp_@KEY@_src_b.targetname))
    {
        level.gp_@KEY@_tn = tolower(level.gp_@KEY@_src_b.targetname);
        level.gp_@KEY@_tp = strtok(level.gp_@KEY@_tn, "_ -.");
        for (level.gp_@KEY@_ti = int("0"); level.gp_@KEY@_ti < level.gp_@KEY@_tp.size; level.gp_@KEY@_ti++)
        {
            if (level.gp_@KEY@_tp[level.gp_@KEY@_ti] == "portal" || level.gp_@KEY@_tp[level.gp_@KEY@_ti] == "trigger" || level.gp_@KEY@_tp[level.gp_@KEY@_ti] == "volume")
            {
                level.gp_@KEY@_valid = int("0");
            }
        }
    }
    if (isdefined(level.gp_@KEY@_src_h))
    {
        level.gp_@KEY@_thin = min(level.gp_@KEY@_src_h[int("0")], level.gp_@KEY@_src_h[1]);
        level.gp_@KEY@_long = max(level.gp_@KEY@_src_h[int("0")], level.gp_@KEY@_src_h[1]);
        level.gp_@KEY@_ht = level.gp_@KEY@_src_h[2];
        if (level.gp_@KEY@_thin < 4 || level.gp_@KEY@_thin > 24 || level.gp_@KEY@_long < 24 || level.gp_@KEY@_long > 200 || level.gp_@KEY@_ht < 24 || level.gp_@KEY@_ht > 200)
        {
            level.gp_@KEY@_valid = int("0");
        }
    }
    else
    {
        level.gp_@KEY@_valid = int("0");
    }
    
    if (level.gp_@KEY@_valid == int("0"))
    {
        return;
    }
    
    // Calculate final spawn position using donor's midpoint (origin-relative!)
    level.gp_@KEY@_donor_mid = level.gp_@KEY@_src_b getboundsmidpoint();
    level.gp_@KEY@_entity_h = (level.gp_@KEY@_f[int("0")], level.gp_@KEY@_f[1], level.gp_@KEY@_f[2]);
    level.gp_@KEY@_entity_mid = (level.gp_@KEY@_entity_h[int("0")]/2, level.gp_@KEY@_entity_h[1]/2, level.gp_@KEY@_entity_h[2]/2);
    
    level.gp_@KEY@_yaw = level.gp_@KEY@_ang[1] - level.gp_@KEY@_src_ang[1];
    
    // Handle axis swap
    if ((level.gp_@KEY@_entity_h[int("0")] >= level.gp_@KEY@_entity_h[1]) != (level.gp_@KEY@_src_h[int("0")] >= level.gp_@KEY@_src_h[1]))
    {
        level.gp_@KEY@_yaw = level.gp_@KEY@_yaw + 90;
    }
    
    // Rotate donor midpoint by yaw difference
    level.gp_@KEY@_fwd = anglestoforward((float("0"), level.gp_@KEY@_yaw, float("0")));
    level.gp_@KEY@_off = (level.gp_@KEY@_donor_mid[int("0")] * level.gp_@KEY@_fwd[int("0")] - level.gp_@KEY@_donor_mid[1] * level.gp_@KEY@_fwd[1],
                          level.gp_@KEY@_donor_mid[int("0")] * level.gp_@KEY@_fwd[1] + level.gp_@KEY@_donor_mid[1] * level.gp_@KEY@_fwd[int("0")],
                          level.gp_@KEY@_donor_mid[2]);
    
    // Spawn at FINAL position (planned center minus rotated donor pivot offset)
    level.gp_@KEY@_m = spawn("script_model", level.gp_@KEY@_w - level.gp_@KEY@_off);
    if (!isdefined(level.gp_@KEY@_m))
    {
        return;
    }
    level.gp_@KEY@_m dontinterpolate();
    level.gp_@KEY@_m.angles = level.gp_@KEY@_src_ang + (float("0"), level.gp_@KEY@_yaw, float("0"));
    level.gp_@KEY@_m clonebrushmodeltoscriptmodel(level.gp_@KEY@_src_b);
    
    // Apply scale BEFORE solid if needed (but prefer 1:1 donor matching)
    if (float(level.gp_@KEY@_f[7]) != 1)
    {
        level.gp_@KEY@_m setscale(float(level.gp_@KEY@_f[7]));
    }
    
    // Determine if thin wall (use nav obstacle for thin walls per BO7 tactical_cover pattern)
    level.gp_@KEY@_thin_wall = int("0");
    if (level.gp_@KEY@_thin < 16 && level.gp_@KEY@_long > 64)
    {
        level.gp_@KEY@_thin_wall = 1;
    }
    
    if (level.gp_@KEY@_thin_wall == 1)
    {
        level.gp_@KEY@_m.bw_nav_id = createnavobstaclebybounds(level.gp_@KEY@_m.origin, (level.gp_@KEY@_src_h[int("0")], level.gp_@KEY@_src_h[1], level.gp_@KEY@_src_h[2]), level.gp_@KEY@_m.angles);
    }
    else
    {
        level.gp_@KEY@_m solid();
        // Zombie path blocking where required
        if (getdvar(@"geo_@KEY@_carve", "1") != "0")
        {
            level.gp_@KEY@_m disconnectpaths();
        }
    }
    level.gp_@KEY@_m.gp_flag = level.gp_@KEY@_f[8];
    level.gp_@KEY@_m.gp_cls = level.gp_@KEY@_f[int("0")];
    level.gp_@KEY@_m.gp_src = level.gp_@KEY@_src_b;
    if (level.gp_@KEY@_isprop != 1)
    {
        if (!isdefined(level.gp_@KEY@_slive))
        {
            level.gp_@KEY@_slive = [];
            level.gp_@KEY@_sspawn = [];
        }
        level.gp_@KEY@_skey = "" + int(level.gp_@KEY@_src_b.origin[int("0")]) + " " + int(level.gp_@KEY@_src_b.origin[1]);
        if (!isdefined(level.gp_@KEY@_slive[level.gp_@KEY@_skey]))
        {
            level.gp_@KEY@_slive[level.gp_@KEY@_skey] = int("0");
            level.gp_@KEY@_sspawn[level.gp_@KEY@_skey] = int("0");
        }
        level.gp_@KEY@_slive[level.gp_@KEY@_skey] = level.gp_@KEY@_slive[level.gp_@KEY@_skey] + 1;
        level.gp_@KEY@_sspawn[level.gp_@KEY@_skey] = level.gp_@KEY@_sspawn[level.gp_@KEY@_skey] + 1;
        level.gp_@KEY@_m.gp_skey = level.gp_@KEY@_skey;
        level.gp_@KEY@_m.gp_sidx = level.gp_@KEY@_sspawn[level.gp_@KEY@_skey];
        level.gp_@KEY@_m.gp_slive = level.gp_@KEY@_slive[level.gp_@KEY@_skey];
    }
    level.gp_@KEY@_m.gp_ents = level.gp_@KEY@_rbents + level.gp_@KEY@_made;
    level.gp_@KEY@_ents[level.gp_@KEY@_ri][level.gp_@KEY@_ents[level.gp_@KEY@_ri].size] = level.gp_@KEY@_m;
    level.gp_@KEY@_made = level.gp_@KEY@_made + 1;
}

gp_@KEY@_clear_room()
{
    level.gp_@KEY@_list = level.gp_@KEY@_ents[level.gp_@KEY@_ri];
    for (level.gp_@KEY@_j = int("0"); level.gp_@KEY@_j < level.gp_@KEY@_list.size; level.gp_@KEY@_j++)
    {
        if (isdefined(level.gp_@KEY@_list[level.gp_@KEY@_j]))
        {
            if (isdefined(level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey) && isdefined(level.gp_@KEY@_slive[level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey]))
            {
                level.gp_@KEY@_slive[level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey] = level.gp_@KEY@_slive[level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey] - 1;
            }
            level.gp_@KEY@_list[level.gp_@KEY@_j] connectpaths();
            level.gp_@KEY@_list[level.gp_@KEY@_j] delete();
            level.gp_@KEY@_live = level.gp_@KEY@_live - 1;
        }
        if (level.gp_@KEY@_j % 16 == 15)
        {
            wait 0.05;
        }
    }
    level.gp_@KEY@_ents[level.gp_@KEY@_ri] = [];
    level.gp_@KEY@_spawned[level.gp_@KEY@_ri] = int("0");
}

gp_@KEY@_clear_all()
{
    if (!isdefined(level.gp_@KEY@_rooms) || !isdefined(level.gp_@KEY@_spawned))
    {
        return;
    }
    for (level.gp_@KEY@_ri = int("0"); level.gp_@KEY@_ri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_ri++)
    {
        if (level.gp_@KEY@_spawned[level.gp_@KEY@_ri] != int("0"))
        {
            gp_@KEY@_clear_room();
        }
    }
    level.gp_@KEY@_live = int("0");
}

// level.gp_@KEY@_flag "d:<door>" -> level.gp_@KEY@_isopen 1 when <door> is in dvar geo_@KEY@_doors or was bought in
// the visible layer's play mode (level.gp_@KEY@_open)
gp_@KEY@_door_open()
{
    level.gp_@KEY@_isopen = int("0");
    if (getsubstr(level.gp_@KEY@_flag, int("0"), 2) != "d:")
    {
        return;
    }
    level.gp_@KEY@_dn = " " + getsubstr(level.gp_@KEY@_flag, 2) + " ";
    level.gp_@KEY@_dl = " " + getdvar(@"geo_@KEY@_doors", "") + " " + level.gp_@KEY@_open + " ";
    if (issubstr(level.gp_@KEY@_dl, level.gp_@KEY@_dn))
    {
        level.gp_@KEY@_isopen = int("1");
    }
}

// The visible layer's PLAY mode keeps its door models in level.@PLAY@_ents (field @PLAY@_kind == "door", zones in
// @PLAY@_za / @PLAY@_zb) and deletes one when it is bought. Snapshot the doors once, then a door model that is gone
// = that door was bought -> the BO3 door with the same two zones opens here too. Play mode off (list emptied) = all
// doors closed again. Only level fields are read; nothing in that script is called.
gp_@KEY@_play_doors()
{
    if (!isdefined(level.@PLAY@_ents) || level.@PLAY@_ents.size < 1)
    {
        if (level.gp_@KEY@_pd_n >= int("0"))
        {
            level.gp_@KEY@_pd_n = int("-1");
            level.gp_@KEY@_open = "";
            gp_@KEY@_log("playdoors", "visible layer play mode off: its doors count as closed");
        }
        return;
    }
    if (level.gp_@KEY@_pd_n < int("0"))
    {
        level.gp_@KEY@_pd_ent = [];
        level.gp_@KEY@_pd_za = [];
        level.gp_@KEY@_pd_zb = [];
        level.gp_@KEY@_pd_done = [];
        for (level.gp_@KEY@_k = int("0"); level.gp_@KEY@_k < level.@PLAY@_ents.size; level.gp_@KEY@_k++)
        {
            level.gp_@KEY@_e = level.@PLAY@_ents[level.gp_@KEY@_k];
            if (!isdefined(level.gp_@KEY@_e) || !isdefined(level.gp_@KEY@_e.@PLAY@_kind) || level.gp_@KEY@_e.@PLAY@_kind != "door")
            {
                continue;
            }
            level.gp_@KEY@_pd_ent[level.gp_@KEY@_pd_ent.size] = level.gp_@KEY@_e;
            level.gp_@KEY@_pd_za[level.gp_@KEY@_pd_za.size] = "" + level.gp_@KEY@_e.@PLAY@_za;
            level.gp_@KEY@_pd_zb[level.gp_@KEY@_pd_zb.size] = "" + level.gp_@KEY@_e.@PLAY@_zb;
            level.gp_@KEY@_pd_done[level.gp_@KEY@_pd_done.size] = int("0");
        }
        level.gp_@KEY@_pd_n = level.gp_@KEY@_pd_ent.size;
        level.gp_@KEY@_open = "";
        gp_@KEY@_log("playdoors", "watching " + level.gp_@KEY@_pd_n + " visible-layer doors");
    }
    for (level.gp_@KEY@_k = int("0"); level.gp_@KEY@_k < level.gp_@KEY@_pd_n; level.gp_@KEY@_k++)
    {
        if (level.gp_@KEY@_pd_done[level.gp_@KEY@_k] == 1 || isdefined(level.gp_@KEY@_pd_ent[level.gp_@KEY@_k]))
        {
            continue;
        }
        level.gp_@KEY@_pd_done[level.gp_@KEY@_k] = int("1");
        for (level.gp_@KEY@_q = int("0"); level.gp_@KEY@_q < level.gp_@KEY@_drows.size; level.gp_@KEY@_q++)
        {
            level.gp_@KEY@_df = strtok(level.gp_@KEY@_drows[level.gp_@KEY@_q], "|");
            if (level.gp_@KEY@_df.size < 3)
            {
                continue;
            }
            if ((level.gp_@KEY@_df[1] == level.gp_@KEY@_pd_za[level.gp_@KEY@_k] && level.gp_@KEY@_df[2] == level.gp_@KEY@_pd_zb[level.gp_@KEY@_k]) || (level.gp_@KEY@_df[1] == level.gp_@KEY@_pd_zb[level.gp_@KEY@_k] && level.gp_@KEY@_df[2] == level.gp_@KEY@_pd_za[level.gp_@KEY@_k]))
            {
                level.gp_@KEY@_open = level.gp_@KEY@_open + " " + level.gp_@KEY@_df[int("0")];
                gp_@KEY@_log("playdoors", "bought in the visible layer: " + level.gp_@KEY@_df[int("0")] + " (" + level.gp_@KEY@_df[1] + " / " + level.gp_@KEY@_df[2] + ")");
            }
        }
    }
}

// a bought door (geo_@KEY@_doors dvar or visible-layer purchase) loses its slab tiles
gp_@KEY@_doors()
{
    for (level.gp_@KEY@_ri = int("0"); level.gp_@KEY@_ri < level.gp_@KEY@_rooms.size; level.gp_@KEY@_ri++)
    {
        if (level.gp_@KEY@_spawned[level.gp_@KEY@_ri] == int("0"))
        {
            continue;
        }
        level.gp_@KEY@_list = level.gp_@KEY@_ents[level.gp_@KEY@_ri];
        for (level.gp_@KEY@_j = int("0"); level.gp_@KEY@_j < level.gp_@KEY@_list.size; level.gp_@KEY@_j++)
        {
            level.gp_@KEY@_e = level.gp_@KEY@_list[level.gp_@KEY@_j];
            if (!isdefined(level.gp_@KEY@_e) || !isdefined(level.gp_@KEY@_e.gp_flag))
            {
                continue;
            }
            level.gp_@KEY@_flag = level.gp_@KEY@_e.gp_flag;
            gp_@KEY@_door_open();
            if (level.gp_@KEY@_isopen == 1)
            {
                if (isdefined(level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey) && isdefined(level.gp_@KEY@_slive[level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey]))
                {
                    level.gp_@KEY@_slive[level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey] = level.gp_@KEY@_slive[level.gp_@KEY@_list[level.gp_@KEY@_j].gp_skey] - 1;
                }
                level.gp_@KEY@_list[level.gp_@KEY@_j] connectpaths();
                level.gp_@KEY@_list[level.gp_@KEY@_j] delete();
                level.gp_@KEY@_live = level.gp_@KEY@_live - 1;
            }
        }
    }
}

'''


PLAY_PREFIX = {"blackwing": "bw_blackwing", "harvest": "bw_harvest_feast", "mustafar": "bw_mustafar"}


def gen_loader_gsc(key, plan, bo7map, snap=False, rr=None):
    key = re.sub(r"[^a-z0-9_]", "_", key.lower())
    anc = plan["anchor_bo3"]
    transform = _geo_plan_coordinate_transform(plan)
    # import packs (snap): the room holding the BO3 anchor (the player start) loads first, whatever the radius
    start_room = -1
    if snap:
        best = None
        for i, r in enumerate(plan["rooms"]):
            b = r["bounds"]
            relative_bounds = transform.transform_bounds([
                b["x0"], b["y0"], b["floor_z"], b["x1"], b["y1"], b["ceiling_z"]])
            dx = max(relative_bounds[0], 0.0, -relative_bounds[3])
            dy = max(relative_bounds[1], 0.0, -relative_bounds[4])
            d = (dx * dx + dy * dy, -len(r["tiles"]))
            if best is None or d < best[0]:
                best = (d, i)
        start_room = best[1] if best else -1
    rows, rooms = _geo_loader_records(plan, transform)
    doors = {}
    for r in plan["rooms"]:
        for d in r.get("doors", []):
            tg = d.get("target") or d.get("sheet_door_id")
            if tg and tg not in doors:
                doors[tg] = "%s|%s|%s" % (tg, d.get("zone_a", ""), d.get("zone_b", ""))
    n1, body_rows = gstr_rows(rows, "gp_%s_rows" % key)
    n2, body_rooms = gstr_rows(rooms, "gp_%s_roomrows" % key)
    n3, body_doors = gstr_rows(sorted(doors.values()), "gp_%s_doorrows" % key)
    calls = "".join("    gp_%s_append(%s());\n" % (key, n) for n in n1) + \
            "".join("    gp_%s_append_rooms(%s());\n" % (key, n) for n in n2) + \
            ("".join("    gp_%s_append_doors(%s());\n" % (key, n) for n in n3) if doors else "")
    classes = sorted(set(t["cls"] for r in plan["rooms"] for t in r["tiles"]))
    clscheck = "".join('    if (!isdefined(level.gp_%s_cls["%s"]))\n    {\n        level.gp_%s_missing = level.gp_%s_missing + " %s";\n    }\n'
                       % (key, c, key, key, c) for c in classes if not c.startswith("m:"))
    play = PLAY_PREFIX.get(plan["map"], "bw_" + re.sub(r"[^a-z0-9_]", "_", plan["map"].lower()))
    s = LOADER_TMPL
    for k, v in (("@USINGS@", USINGS), ("@ROWCALLS@", calls.rstrip("\n")), ("@CLSCHECK@", clscheck.rstrip("\n")),
                 ("@ROOMLIST@", ", ".join(r["room"] for r in plan["rooms"])[:200]), ("@MAP@", plan["map"]),
                 ("@ANCHOR@", "%g %g %g" % tuple(anc)), ("@CATALOG@", plan["catalog"] + " " + ",".join(classes)),
                 ("@BO7MAP@", bo7map), ("@PLAY@", play), ("@KEY@", key), ("@SNAP@", "1" if snap else "0"),
                 ("@RR@", "1" if (snap if rr is None else rr) else "0"),
                 ("@NOMOVE@", "1" if snap else "0"), ("@STARTROOM@", str(start_room))):
        s = s.replace(k, v)
    return s + body_rows + body_rooms + (body_doors if doors else "")


# ---------------------------------------------------------------- probe GSC
PROBE_TMPL = r'''// zm_geo_port_probe_@SHORT@.gsc  (GENERATED by blackwing_bo7_prototype/tools/bo3_room_to_bo7_geo.py probe - do not hand edit)
// OWN MAP PORT TOOL - in-game measurements the offline tool cannot make, for @BO7MAP@ only (other maps: returns at once).
// OFF unless dvar geo_probe is set (harmless to keep installed):
//   geo_probe auto (or 1)  AUTO TOUR, no input needed (also: kronos\geo_port_probe_cfg\settings.json values.run = 1,
//                          tools\geoprobe_switch.py on). God mode + ignoreme from arming to the end; markers armed /
//                          waiting_selftest / started / spot2 / spot3 / done are saved at once (key marker).
//                          ~6 s after the host spawns it measures, then TELEPORTS the host
//                          to 2 more open navmesh spots (far apart) and measures there too, then puts the host back.
//                          God mode + ignoreme during the tour. Once per map per game session (geo_probe force = again).
//                          BO7 Settings > BLACKWING STATION: GEO PROBE > Map Port Probe ON sets it (blackwing_geoprobe_post.lua).
//   geo_probe census       every script_brushmodel: targetname, origin, angles, full size, bounds middle (= tile catalog)
//   geo_probe clone        clone / scale / rotate / navmesh-carve / walk-into tests on one brush class, in front of the host
//   geo_probe models       which of @NMODELS@ candidate Forge props (loadable on @BO7MAP@) block traces, also when hidden
//   geo_probe nav          navmesh height grid around the host (geo_probe_r radius, geo_probe_s step; 4096 / 128)
//   geo_probe all          those four, in that order (manual commands clear the dvar when done)
// Results: kronos\geo_port_probe\@BO7MAP@.json (nengine_store_save). Spot 1 keys are unprefixed (nav_*, n<row>, clone_*),
// spots 2 / 3 use s2_ / s3_. Status for scripts / the self-test: dvars geo_probe_state (waiting.. / running / done),
// geo_probe_result ("PASS ..." / "FAIL ..."), geo_probe_done_@BO7MAP@ = 1, progress in geo_probe_dbg.
// Read them with: tools\bo3_room_to_bo7_geo.py survey <json> --map <bo3 map>   and   geo --catalog <json>
// Kronos rules: no literal 0, append-built arrays, level fields only (locals die over script calls), no cross-file calls.
@USINGS@
autoexec gpp_autoexec()
{
    level thread gpp_main();
}

gpp_say(k, v)
{
    level.gpp_sk = k;
    level.gpp_sv = v;
    nengine_store_set("geo_port_probe_@SHORT@", level.gpp_sk, level.gpp_sv);
    setdvar("geo_probe_dbg", level.gpp_sk + " = " + level.gpp_sv);
}

gpp_state(s)
{
    level.gpp_stt = s;
    if (isdefined(level.gpp_stl) && level.gpp_stl == level.gpp_stt)
    {
        return;
    }
    level.gpp_stl = level.gpp_stt;
    setdvar("geo_probe_state", level.gpp_stt);
}

// milestone marker (armed / waiting_selftest / started / spot2 / spot3 / done): written to the result file AT ONCE,
// so kronos\geo_port_probe\<map>.json exists as soon as the probe is armed and shows how far it got
gpp_mark(k)
{
    level.gpp_mk = k;
    nengine_store_set("geo_port_probe_@SHORT@", "marker", level.gpp_mk);
    nengine_store_set("geo_port_probe_@SHORT@", "marker_" + level.gpp_mk, gettime());
    if (isdefined(level.gpp_stt))
    {
        nengine_store_set("geo_port_probe_@SHORT@", "state", level.gpp_stt);
    }
    if (isdefined(level.gpp_by))
    {
        nengine_store_set("geo_port_probe_@SHORT@", "armed_by", level.gpp_by);
    }
    gpp_save();
    setdvar("geo_probe_marker", level.gpp_mk);
}

// god mode + ignoreme from the moment the probe is armed until its tour ends (the host must not die while it waits
// for the self-test or between the self-test's end and the tour: nobody is at the keyboard)
gpp_guard()
{
    if (isdefined(level.gpp_god) && level.gpp_god == 1)
    {
        return;
    }
    if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[int("0")]) || !isalive(level.players[int("0")]))
    {
        return;
    }
    level.gpp_host = level.players[int("0")];
    level.gpp_god = int("1");
    level thread gpp_god_loop();
}

gpp_save()
{
    nengine_store_set("geo_port_probe_@SHORT@", "mapname", level.gpp_mn);
    nengine_store_set("geo_port_probe_@SHORT@", "time", gettime());
    nengine_store_save("geo_port_probe_@SHORT@", level.gpp_mn);
}

gpp_vs(v)
{
    level.gpp_vt = "" + int(v[int("0")]) + " " + int(v[1]) + " " + int(v[2]);
}

gpp_main()
{
    // 11-29 14:10 ruby run: this used to check the map FIRST, at autoexec time, before level.script is set (mapname
    // is empty in this build), so all three variants returned at once. Now the startup is the one the working
    // zm_blackwing_testmode.gsc / zm_blackwing_selftest.gsc use: wait for the game mode, wait 1.5 s, zombies only,
    // THEN look at level.script (retried for 30 s).
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1.5;
    if (!utility::iszm())
    {
        return;
    }
    level.gpp_z = int("0");
    level.gpp_mt = level.gpp_z;
    level.gpp_ls = "";
    while (level.gpp_ls == "" && level.gpp_mt < 30)
    {
        if (isdefined(level.script))
        {
            level.gpp_ls = "" + level.script;
        }
        if (level.gpp_ls == "")
        {
            wait 1;
            level.gpp_mt = level.gpp_mt + 1;
        }
    }
    level.gpp_mn = getdvar("mapname");
    if (!isdefined(level.gpp_mn))
    {
        level.gpp_mn = "";
    }
    if (level.gpp_mn == "" && isdefined(level.mapname))
    {
        level.gpp_mn = "" + level.mapname;
    }
    // per-variant status dvar (the Lua relays it to poi_reg.log): proves the script runs, also on the other maps
    if (level.gpp_ls != "@BO7MAP@" && level.gpp_mn != "@BO7MAP@")
    {
        setdvar("geo_probe_gsc_@SHORT@", "idle: level.script '" + level.gpp_ls + "', mapname '" + level.gpp_mn + "' (not @BO7MAP@)");
        return;
    }
    setdvar("geo_probe_gsc_@SHORT@", "running on @BO7MAP@ (level.script '" + level.gpp_ls + "')");
    level.gpp_mn = "@BO7MAP@";
    level.gpp_empty = [];
    level.gpp_ran = int("0");
    level.gpp_alive = int("0");
    level.gpp_play = int("0");
    level.gpp_pre = "";
    level.gpp_full = int("1");
    // the dvar must EXIST before the menu Lua can set it (Lua cannot create a new dvar: "now nil" in the log)
    level.gpp_cmd = getdvar("geo_probe");
    if (!isdefined(level.gpp_cmd) || level.gpp_cmd == "")
    {
        setdvar("geo_probe", "0");
    }
    // no-click switch (tools\geoprobe_switch.py on): kronos\geo_port_probe_cfg\settings.json values.run = 1 acts as
    // geo_probe auto whenever the dvar is empty / 0. Same store pattern as the test mode / self-test scripts.
    level.gpp_file_on = int("0");
    level.gpp_fs = nengine_store_load("geo_port_probe_cfg", "settings");
    if (isdefined(level.gpp_fs) && level.gpp_fs)
    {
        level.gpp_fv = nengine_store_get("geo_port_probe_cfg", "run");
        if (isdefined(level.gpp_fv) && ("" + level.gpp_fv) == "1")
        {
            level.gpp_file_on = int("1");
        }
    }
    // one status line at load (the Lua mirrors it to poi_reg.log): proves this script runs and what it read
    level.gpp_cmd = getdvar("geo_probe");
    if (!isdefined(level.gpp_cmd))
    {
        level.gpp_cmd = "";
    }
    gpp_state("loaded on @BO7MAP@, switch file " + level.gpp_file_on + ", dvar geo_probe '" + level.gpp_cmd + "'");
    for (;;)
    {
        wait 1;
        level.gpp_cmd = getdvar("geo_probe");
        level.gpp_by = "dvar geo_probe";
        if ((!isdefined(level.gpp_cmd) || level.gpp_cmd == "" || level.gpp_cmd == "0") && level.gpp_file_on == 1)
        {
            level.gpp_cmd = "auto";
            level.gpp_by = "file kronos/geo_port_probe_cfg/settings.json";
        }
        if (!isdefined(level.gpp_cmd) || level.gpp_cmd == "" || level.gpp_cmd == "0")
        {
            continue;
        }
        if (level.gpp_cmd == "auto" || level.gpp_cmd == "1" || level.gpp_cmd == "force")
        {
            if (!isdefined(level.gpp_ran))
            {
                level.gpp_ran = int("0");
            }
            if (level.gpp_ran == 1)
            {
                continue;
            }
            if (level.gpp_cmd != "force" && getdvar("geo_probe_done_@BO7MAP@") == "1")
            {
                level.gpp_ran = int("1");
                gpp_state("done (earlier this session; geo_probe force = run again)");
                continue;
            }
            if (!isdefined(level.gpp_armed))
            {
                level.gpp_armed = int("1");
                gpp_state("armed (" + level.gpp_by + ")");
                gpp_mark("armed");
            }
            gpp_guard();
            gpp_ready();
            if (level.gpp_ready != 1)
            {
                continue;
            }
            level.gpp_ran = int("1");
            gpp_tour();
            continue;
        }
        setdvar("geo_probe", "");
        if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[int("0")]) || !isalive(level.players[int("0")]))
        {
            gpp_say("error", "host not alive - spawn in first");
            gpp_save();
            continue;
        }
        level.gpp_host = level.players[int("0")];
        level.gpp_pre = "";
        level.gpp_full = int("1");
        level.gpp_all = level.gpp_cmd == "all";
        if (level.gpp_all || level.gpp_cmd == "census")
        {
            gpp_census();
            gpp_save();
        }
        if (level.gpp_all || level.gpp_cmd == "clone")
        {
            gpp_clone_tests();
            gpp_save();
        }
        if (level.gpp_all || level.gpp_cmd == "models")
        {
            gpp_models();
            gpp_save();
        }
        if (level.gpp_all || level.gpp_cmd == "nav")
        {
            gpp_nav();
            gpp_save();
        }
        if (level.gpp_cmd == "zones")
        {
            gpp_vs(level.gpp_host.origin);
            gpp_say("spawn_" + getdvar("g_gametype"), level.gpp_vt);
            gpp_zones();
            gpp_save();
        }
        if (level.gpp_cmd == "fullmap")
        {
            level.gpp_spots = [];
            level.gpp_spots[level.gpp_spots.size] = level.gpp_host.origin;
            gpp_fullmap();
            gpp_save();
        }
        gpp_say("done", level.gpp_cmd);
        gpp_save();
    }
}

// level.gpp_ready = 1 once the host has been alive and "playing" for 6 s (not during the intro); called once a second
gpp_ready()
{
    level.gpp_ready = int("0");
    if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[int("0")]) || !isalive(level.players[int("0")]))
    {
        level.gpp_alive = int("0");
        level.gpp_play = int("0");
        gpp_state("waiting: host not spawned yet");
        return;
    }
    level.gpp_host = level.players[int("0")];
    if (!isdefined(level.gpp_alive))
    {
        level.gpp_alive = int("0");
    }
    if (!isdefined(level.gpp_play))
    {
        level.gpp_play = int("0");
    }
    level.gpp_alive = level.gpp_alive + 1;
    level.gpp_ss = "";
    if (isdefined(level.gpp_host.sessionstate))
    {
        level.gpp_ss = "" + level.gpp_host.sessionstate;
    }
    if (level.gpp_ss != "" && level.gpp_ss != "playing" && level.gpp_alive < 45)
    {
        level.gpp_play = int("0");
        gpp_state("waiting: host sessionstate " + level.gpp_ss);
        return;
    }
    // the Blackwing self-test (blackwing_menu zm_blackwing_selftest.gsc) also tours the host with god mode: if it is
    // switched on and not finished (it sets level.bwst_secs at DONE), go after it (max 10 min). Level fields only.
    level.gpp_stw_on = int("0");
    if (getdvar("bw_selftest") == "1" || (isdefined(level.bwst_file_on) && level.bwst_file_on == 1))
    {
        level.gpp_stw_on = int("1");
    }
    if (level.gpp_stw_on == 1 && !isdefined(level.bwst_secs) && level.gpp_alive < 420)
    {
        level.gpp_play = int("0");
        gpp_state("waiting: the Blackwing self-test runs first (" + level.gpp_alive + " s of 420; god mode on)");
        if (!isdefined(level.gpp_mk_st))
        {
            level.gpp_mk_st = int("1");
            gpp_mark("waiting_selftest");
        }
        return;
    }
    level.gpp_play = level.gpp_play + 1;
    if (level.gpp_play < 6)
    {
        gpp_state("waiting: tour starts in " + (6 - level.gpp_play) + " s");
        return;
    }
    level.gpp_ready = int("1");
}

// god mode the way Phantom does it (takedamage only when the game's damage flag is on) + zombies ignore the host
gpp_god_loop()
{
    level.gpp_gp = level.gpp_host;
    while (isdefined(level.gpp_god) && level.gpp_god == 1)
    {
        if ((!isdefined(level.gpp_gp) || !isalive(level.gpp_gp)) && isdefined(level.players) && level.players.size > int("0") && isdefined(level.players[int("0")]))
        {
            level.gpp_gp = level.players[int("0")];
        }
        if (isdefined(level.gpp_gp) && isalive(level.gpp_gp))
        {
            level.gpp_gp.ignoreme = 1;
            if (isdefined(level.var_c998633bab11f3f8) && level.var_c998633bab11f3f8)
            {
                level.gpp_gp.takedamage = int("0");
            }
            if (isdefined(level.gpp_gp.maxhealth) && isdefined(level.gpp_gp.health) && level.gpp_gp.health < level.gpp_gp.maxhealth)
            {
                level.gpp_gp.health = level.gpp_gp.maxhealth;
            }
        }
        wait 0.1;
    }
    if (isdefined(level.gpp_gp))
    {
        level.gpp_gp.ignoreme = int("0");
        if (isdefined(level.var_c998633bab11f3f8) && level.var_c998633bab11f3f8)
        {
            level.gpp_gp.takedamage = int("1");
        }
    }
}

gpp_tour()
{
    level.gpp_t0 = gettime();
    gpp_state("running");
    iprintlnbold("GEO PROBE: measuring @BO7MAP@ - hands off for about 2 minutes");
    gpp_say("mode", "auto tour");
    gpp_mark("started");
    level.gpp_home = level.gpp_host.origin;
    level.gpp_home_a = level.gpp_host.angles;
    gpp_guard();
    level.gpp_r_blocks = "?";
    level.gpp_r_player = "?";
    level.gpp_r_scale = "?";
    level.gpp_r_roll = "?";
    level.gpp_r_carve = "?";
    level.gpp_r_models = "?";
    level.gpp_r_classes = "?";
    level.gpp_r_push = "?";
    level.gpp_r_nav = int("0");
    // spot 1 = where the host spawned: everything, unprefixed keys
    level.gpp_pre = "";
    level.gpp_full = int("1");
    gpp_vs(level.gpp_host.origin);
    gpp_say("s1_origin", level.gpp_vt);
    // v1.1: where THIS mode spawns the host (a Survival match spawns in its arena) + the map's zone volumes
    gpp_say("spawn_" + getdvar("g_gametype"), level.gpp_vt);
    gpp_zones();
    gpp_save();
    gpp_census();
    gpp_save();
    gpp_clone_tests();
    gpp_save();
    gpp_models();
    gpp_save();
    gpp_push_tests();
    gpp_save();
    gpp_nav();
    gpp_save();
    level.gpp_spots = [];
    level.gpp_spots[level.gpp_spots.size] = level.gpp_host.origin;
    gpp_find_spots();
    gpp_save();
    // spots 2 .. geo_probe_spots (default 5): the most open navmesh points at least 3000 (else 1500) units from the
    // spots before (v0.4's 2 spots all fell in the spawn courtyard of firefly: too small for a whole BO3 map)
    level.gpp_full = int("0");
    level.gpp_nsp = getdvarint("geo_probe_spots", 5);
    if (level.gpp_nsp < 1 || level.gpp_nsp > 9)
    {
        level.gpp_nsp = 5;
    }
    for (level.gpp_si = 2; level.gpp_si <= level.gpp_nsp; level.gpp_si++)
    {
        gpp_pick_spot();
        if (!isdefined(level.gpp_next))
        {
            gpp_say("s" + level.gpp_si + "_skip", "no open navmesh spot far enough from the others");
            break;
        }
        level.gpp_spots[level.gpp_spots.size] = level.gpp_next;
        level.gpp_pre = "s" + level.gpp_si + "_";
        gpp_state("running: teleport to spot " + level.gpp_si);
        gpp_mark("spot" + level.gpp_si);
        level.gpp_host setorigin(level.gpp_next + (float("0"), float("0"), 8));
        level.gpp_host setplayerangles((float("0"), level.gpp_next_yaw, float("0")));
        wait 2;
        gpp_vs(level.gpp_host.origin);
        gpp_say(level.gpp_pre + "origin", level.gpp_vt);
        gpp_say(level.gpp_pre + "open", level.gpp_next_open);
        gpp_clone_tests();
        gpp_nav();
        gpp_save();
    }
    level.gpp_pre = "";
    level.gpp_full = int("1");
    gpp_say("spots", level.gpp_spots.size);
    // v1.0: the WHOLE host navmesh (dvar geo_probe_full, default 1)
    if (getdvar("geo_probe_full") != "0")
    {
        gpp_mark("fullmap");
        gpp_fullmap();
        gpp_save();
    }
    level.gpp_host setorigin(level.gpp_home);
    level.gpp_host setplayerangles(level.gpp_home_a);
    wait 0.5;
    level.gpp_god = int("0");
    level.gpp_secs = int((gettime() - level.gpp_t0) / 1000);
    level.gpp_sum = "spots=" + level.gpp_spots.size + " clone_blocks=" + level.gpp_r_blocks + " player_blocked=" + level.gpp_r_player + " scale2=" + level.gpp_r_scale + " roll90=" + level.gpp_r_roll + " carve=" + level.gpp_r_carve + " classes=" + level.gpp_r_classes + " models=" + level.gpp_r_models + " push=" + level.gpp_r_push + " nav_cells=" + level.gpp_r_nav + " seconds=" + level.gpp_secs;
    if (isdefined(level.gpp_b) && level.gpp_b.size > int("0") && level.gpp_r_nav > int("0"))
    {
        level.gpp_res = "PASS " + level.gpp_sum;
    }
    else
    {
        level.gpp_res = "FAIL (no brushes or no navmesh found) " + level.gpp_sum;
    }
    gpp_say("result", level.gpp_res);
    setdvar("geo_probe_result", level.gpp_res);
    setdvar("geo_probe_done_@BO7MAP@", "1");
    gpp_say("done", "auto");
    gpp_state("done");
    gpp_mark("done");
    iprintlnbold("GEO PROBE DONE: kronos/geo_port_probe/@BO7MAP@.json written - you can quit");
}

gpp_census()
{
    level.gpp_b = getentarray("script_brushmodel", "classname");
    if (!isdefined(level.gpp_b))
    {
        level.gpp_b = [];
    }
    level.gpp_best = undefined;
    level.gpp_best_s = int("0");
    for (level.gpp_i = int("0"); level.gpp_i < level.gpp_b.size; level.gpp_i++)
    {
        level.gpp_e = level.gpp_b[level.gpp_i];
        if (!isdefined(level.gpp_e))
        {
            continue;
        }
        level.gpp_hs = level.gpp_e getboundshalfsize();
        level.gpp_md = level.gpp_e getboundsmidpoint();
        if (!isdefined(level.gpp_hs) || !isdefined(level.gpp_md))
        {
            continue;
        }
        level.gpp_tn = "";
        if (isdefined(level.gpp_e.targetname))
        {
            level.gpp_tn = "" + level.gpp_e.targetname;
        }
        gpp_vs(level.gpp_e.origin);
        level.gpp_s1 = level.gpp_vt;
        gpp_vs(level.gpp_e.angles);
        level.gpp_s2 = level.gpp_vt;
        level.gpp_s3 = "" + int(level.gpp_hs[int("0")] * 2 + 0.5) + " " + int(level.gpp_hs[1] * 2 + 0.5) + " " + int(level.gpp_hs[2] * 2 + 0.5);
        gpp_vs(level.gpp_md);
        nengine_store_set("geo_port_probe_@SHORT@", "b" + level.gpp_i, level.gpp_tn + "|" + level.gpp_s1 + "|" + level.gpp_s2 + "|" + level.gpp_s3 + "|" + level.gpp_vt);
        // the clone tests use the biggest brush with zero angles, middle at its origin, 32-320 wide and 64-200 tall
        level.gpp_vol = level.gpp_hs[int("0")] * level.gpp_hs[1] * level.gpp_hs[2];
        if (level.gpp_hs[2] >= 32 && level.gpp_hs[2] <= 100 && level.gpp_hs[int("0")] >= 16 && level.gpp_hs[int("0")] <= 160 && level.gpp_hs[1] >= 16 && level.gpp_hs[1] <= 160 && abs(level.gpp_md[int("0")]) + abs(level.gpp_md[1]) + abs(level.gpp_md[2]) < 4 && level.gpp_vol > level.gpp_best_s && abs(level.gpp_e.angles[int("0")]) + abs(level.gpp_e.angles[1]) + abs(level.gpp_e.angles[2]) < 0.5)
        {
            level.gpp_best = level.gpp_e;
            level.gpp_best_s = level.gpp_vol;
        }
    }
    gpp_say("brush_count", level.gpp_b.size);
    gpp_say("entities", getentarray().size);
}

// trace from level.gpp_ta to level.gpp_tb; level.gpp_hit = 1 if it stops on entity level.gpp_t
gpp_trace()
{
    level.gpp_hit = int("0");
    level.gpp_tr = trace::ray_trace(level.gpp_ta, level.gpp_tb, level.gpp_empty, undefined, int("0"), int("0"), int("1"));
    if (isdefined(level.gpp_tr) && isdefined(level.gpp_tr["entity"]) && isdefined(level.gpp_t) && level.gpp_tr["entity"] == level.gpp_t)
    {
        level.gpp_hit = int("1");
    }
}

// v0.5 (11-29 14:24 firefly run): getboundsmidpoint() is the bounds middle RELATIVE TO THE ORIGIN in this build
// (every brush reported 0 0 0); v0.4 read it as a world point, so every test clone landed at ~2x its spot (~25000
// units away) and T1-T4 measured empty air. level.gpp_t's world bounds middle -> level.gpp_wm (both readings).
gpp_wmid()
{
    level.gpp_lm = level.gpp_t getboundsmidpoint();
    level.gpp_wm = level.gpp_t.origin;
    if (!isdefined(level.gpp_lm))
    {
        return;
    }
    if (distance(level.gpp_lm, level.gpp_t.origin) <= distance(level.gpp_lm, (float("0"), float("0"), float("0"))))
    {
        level.gpp_wm = level.gpp_lm;
        return;
    }
    level.gpp_wm = level.gpp_t.origin + level.gpp_lm;
}

// move level.gpp_t so its bounds middle lands on level.gpp_tg
gpp_align()
{
    gpp_wmid();
    level.gpp_t.origin = level.gpp_t.origin + (level.gpp_tg - level.gpp_wm);
}

// push the host along level.gpp_fw for 1.5 s (setvelocity 260) -> level.gpp_pm = how far he got along it
gpp_push()
{
    level.gpp_ps0 = level.gpp_host.origin;
    level.gpp_host setplayerangles((float("0"), level.gpp_spot_yaw, float("0")));
    wait 0.2;
    for (level.gpp_wk = int("0"); level.gpp_wk < 30; level.gpp_wk++)
    {
        if (isdefined(level.gpp_host) && isalive(level.gpp_host))
        {
            level.gpp_host setvelocity(level.gpp_fw * 260);
        }
        wait 0.05;
    }
    level.gpp_dv = level.gpp_host.origin - level.gpp_ps0;
    level.gpp_pm = level.gpp_dv[int("0")] * level.gpp_fw[int("0")] + level.gpp_dv[1] * level.gpp_fw[1];
}

// a test spot 240 units in front of the host at chest height, with nothing in the way (else try other yaws)
gpp_spot()
{
    level.gpp_spot = undefined;
    for (level.gpp_yi = int("0"); level.gpp_yi < 8; level.gpp_yi++)
    {
        level.gpp_spot_yaw = level.gpp_host.angles[1] + level.gpp_yi * 45;
        level.gpp_fw = anglestoforward((float("0"), level.gpp_spot_yaw, float("0")));
        level.gpp_ta = level.gpp_host.origin + (float("0"), float("0"), 48);
        level.gpp_tb = level.gpp_ta + level.gpp_fw * 400;
        level.gpp_t = undefined;
        gpp_trace();
        if (isdefined(level.gpp_tr) && isdefined(level.gpp_tr["fraction"]) && level.gpp_tr["fraction"] > 0.99)
        {
            level.gpp_spot = level.gpp_ta + level.gpp_fw * 240;
            return;
        }
    }
}

// v0.5: EVERY usable brush class (zero angles, middle at the origin, 8-1200 wide, 8-600 tall; max 48) is cloned at
// the test spot and traced through along x and y: k<N> = "targetname|full size|hit x|hit y". The catalog only uses
// classes that block (some brushes are mantle / conceal / helicopter helpers with no player collision).
gpp_class_tests()
{
    level.gpp_kn = int("0");
    level.gpp_kb = int("0");
    level.gpp_kblk = [];
    for (level.gpp_ki = int("0"); level.gpp_ki < level.gpp_b.size && level.gpp_kn < 48; level.gpp_ki++)
    {
        level.gpp_e = level.gpp_b[level.gpp_ki];
        if (!isdefined(level.gpp_e) || !isdefined(level.gpp_e.angles))
        {
            continue;
        }
        if (abs(level.gpp_e.angles[int("0")]) + abs(level.gpp_e.angles[1]) + abs(level.gpp_e.angles[2]) > 0.5)
        {
            continue;
        }
        level.gpp_khs = level.gpp_e getboundshalfsize();
        level.gpp_kmd = level.gpp_e getboundsmidpoint();
        if (!isdefined(level.gpp_khs) || !isdefined(level.gpp_kmd))
        {
            continue;
        }
        if (abs(level.gpp_kmd[int("0")]) + abs(level.gpp_kmd[1]) + abs(level.gpp_kmd[2]) > 4)
        {
            continue;
        }
        if (level.gpp_khs[int("0")] < 4 || level.gpp_khs[1] < 4 || level.gpp_khs[2] < 4 || level.gpp_khs[int("0")] > 600 || level.gpp_khs[1] > 600 || level.gpp_khs[2] > 300)
        {
            continue;
        }
        level.gpp_t = spawn("script_model", level.gpp_spot);
        if (!isdefined(level.gpp_t))
        {
            continue;
        }
        level.gpp_t.angles = (float("0"), float("0"), float("0"));
        level.gpp_t clonebrushmodeltoscriptmodel(level.gpp_e);
        level.gpp_tg = level.gpp_spot;
        gpp_align();
        level.gpp_t solid();
        wait 0.1;
        level.gpp_ta = level.gpp_spot - level.gpp_x * (level.gpp_khs[int("0")] + 60);
        level.gpp_tb = level.gpp_spot + level.gpp_x * (level.gpp_khs[int("0")] + 60);
        gpp_trace();
        level.gpp_kx = level.gpp_hit;
        level.gpp_ta = level.gpp_spot - level.gpp_y * (level.gpp_khs[1] + 60);
        level.gpp_tb = level.gpp_spot + level.gpp_y * (level.gpp_khs[1] + 60);
        gpp_trace();
        level.gpp_ky = level.gpp_hit;
        level.gpp_ktn = "";
        if (isdefined(level.gpp_e.targetname))
        {
            level.gpp_ktn = "" + level.gpp_e.targetname;
        }
        nengine_store_set("geo_port_probe_@SHORT@", "k" + level.gpp_kn, level.gpp_ktn + "|" + int(level.gpp_khs[int("0")] * 2 + 0.5) + " " + int(level.gpp_khs[1] * 2 + 0.5) + " " + int(level.gpp_khs[2] * 2 + 0.5) + "|" + level.gpp_kx + "|" + level.gpp_ky);
        level.gpp_kblk[level.gpp_ki] = level.gpp_kx + level.gpp_ky;
        if (level.gpp_kx + level.gpp_ky > int("0"))
        {
            level.gpp_kb = level.gpp_kb + 1;
        }
        level.gpp_kn = level.gpp_kn + 1;
        level.gpp_t delete();
    }
    level.gpp_r_classes = "" + level.gpp_kb + "/" + level.gpp_kn;
    gpp_say("classes_blocking", "" + level.gpp_kb + " of " + level.gpp_kn);
}

// v0.6: the test brush = the smallest brush that stopped a trace in the class test and fits (16-320 wide, 24-400 tall)
gpp_pick_best()
{
    level.gpp_pbv = int("0");
    level.gpp_pbe = undefined;
    for (level.gpp_ki = int("0"); level.gpp_ki < level.gpp_b.size; level.gpp_ki++)
    {
        if (!isdefined(level.gpp_kblk[level.gpp_ki]) || level.gpp_kblk[level.gpp_ki] < 1 || !isdefined(level.gpp_b[level.gpp_ki]))
        {
            continue;
        }
        level.gpp_khs = level.gpp_b[level.gpp_ki] getboundshalfsize();
        if (!isdefined(level.gpp_khs) || level.gpp_khs[int("0")] < 8 || level.gpp_khs[int("0")] > 160 || level.gpp_khs[1] < 8 || level.gpp_khs[1] > 160 || level.gpp_khs[2] < 12 || level.gpp_khs[2] > 200)
        {
            continue;
        }
        level.gpp_kv = level.gpp_khs[int("0")] * level.gpp_khs[1] * level.gpp_khs[2];
        if (!isdefined(level.gpp_pbe) || level.gpp_kv < level.gpp_pbv)
        {
            level.gpp_pbe = level.gpp_b[level.gpp_ki];
            level.gpp_pbv = level.gpp_kv;
        }
    }
    if (isdefined(level.gpp_pbe))
    {
        level.gpp_best = level.gpp_pbe;
        gpp_say("test_brush", "smallest trace-blocking class");
    }
    else
    {
        gpp_say("test_brush", "no small trace-blocking class: census pick (results may say nothing)");
    }
}

// level.gpp_t is placed with its near face 64 ahead of level.gpp_here (axis-aligned box half sizes level.gpp_phs) and the
// host is pushed into it -> level.gpp_pmv (how far he got) and level.gpp_pblk (1 = stopped before ~110), then the
// navmesh under its middle is checked with disconnectpaths (level.gpp_pcv = how far the nearest navmesh point moved)
gpp_push_one()
{
    level.gpp_hf = abs(level.gpp_fw[int("0")]) * level.gpp_phs[int("0")] + abs(level.gpp_fw[1]) * level.gpp_phs[1];
    level.gpp_c = (level.gpp_here[int("0")], level.gpp_here[1], level.gpp_gz) + level.gpp_fw * (level.gpp_hf + 64);
    level.gpp_tg = level.gpp_c + level.gpp_z * level.gpp_phs[2];
    gpp_align();
    level.gpp_t solid();
    wait 0.1;
    level.gpp_host setorigin(level.gpp_here);
    wait 0.2;
    gpp_push();
    level.gpp_pmv = level.gpp_pm;
    level.gpp_pblk = int("0");
    if (level.gpp_pmv < 110)
    {
        level.gpp_pblk = int("1");
    }
    level.gpp_host setorigin(level.gpp_here);
    level.gpp_pcv = int("0") - 1;
    level.gpp_pg = getclosestpointonnavmesh(level.gpp_c);
    if (isdefined(level.gpp_pg))
    {
        level.gpp_t disconnectpaths();
        wait 0.3;
        level.gpp_pg2 = getclosestpointonnavmesh(level.gpp_c);
        level.gpp_pcv = 9999;
        if (isdefined(level.gpp_pg2))
        {
            level.gpp_pcv = int(distance2d(level.gpp_pg, level.gpp_pg2));
        }
        level.gpp_t connectpaths();
    }
    level.gpp_t delete();
    wait 0.2;
}

// v0.6: PLAYER push against (a) every brush class that stopped a trace, (b) up to 8 clip / col / door-blocker brushes
// that did not (player clip can be invisible to traces), (c) every Forge prop that stopped a trace, at 2 yaws.
// p<N> = "brush|targetname|size|trace hits|moved|blocked|carve|half depth"  or  "prop|model|yaw|trace hits|moved|blocked|carve|-"
gpp_push_tests()
{
    if (!isdefined(level.gpp_here) || !isdefined(level.gpp_spot_yaw) || !isdefined(level.gpp_b))
    {
        gpp_say("push_tests", "skipped (no clone test spot)");
        return;
    }
    if (!isdefined(level.gpp_kblk))
    {
        level.gpp_kblk = [];
    }
    level.gpp_fw = anglestoforward((float("0"), level.gpp_spot_yaw, float("0")));
    level.gpp_gz = level.gpp_host.origin[2];
    level.gpp_host setorigin(level.gpp_here);
    wait 0.2;
    gpp_push();
    level.gpp_ctl2 = level.gpp_pm;
    level.gpp_host setorigin(level.gpp_here);
    wait 0.2;
    gpp_say("push_control", int(level.gpp_ctl2));
    if (level.gpp_ctl2 < 150)
    {
        level.gpp_r_push = "untested(control_" + int(level.gpp_ctl2) + ")";
        gpp_say("push_tests", level.gpp_r_push);
        return;
    }
    level.gpp_pn = int("0");
    level.gpp_pb = int("0");
    level.gpp_pnt = int("0");
    level.gpp_pcarve = "";
    level.gpp_q90 = int("0");
    level.gpp_q90n = int("0");
    for (level.gpp_ki = int("0"); level.gpp_ki < level.gpp_b.size && level.gpp_pn < 30; level.gpp_ki++)
    {
        level.gpp_e = level.gpp_b[level.gpp_ki];
        if (!isdefined(level.gpp_e) || !isdefined(level.gpp_e.angles))
        {
            continue;
        }
        // v0.8: every census brush with zero angles and its middle at the origin is a candidate (v0.6/0.7 only took
        // the 48 class-tested ones); trace-blocking classes always, others: clip / col / _db names OR long along x
        // (11-29 v0.7: a turned clone loses its player collision, so walls along x need natively x-long classes)
        if (abs(level.gpp_e.angles[int("0")]) + abs(level.gpp_e.angles[1]) + abs(level.gpp_e.angles[2]) > 0.5)
        {
            continue;
        }
        level.gpp_pmd = level.gpp_e getboundsmidpoint();
        if (!isdefined(level.gpp_pmd) || abs(level.gpp_pmd[int("0")]) + abs(level.gpp_pmd[1]) + abs(level.gpp_pmd[2]) > 4)
        {
            continue;
        }
        level.gpp_pk = int("0");
        if (isdefined(level.gpp_kblk[level.gpp_ki]))
        {
            level.gpp_pk = level.gpp_kblk[level.gpp_ki];
        }
        level.gpp_ptn = "";
        if (isdefined(level.gpp_e.targetname))
        {
            level.gpp_ptn = "" + level.gpp_e.targetname;
        }
        level.gpp_phs = level.gpp_e getboundshalfsize();
        if (!isdefined(level.gpp_phs) || level.gpp_phs[2] < 20 || level.gpp_phs[int("0")] < 8 || level.gpp_phs[1] < 8)
        {
            continue;
        }
        if (level.gpp_pk < 1)
        {
            if (level.gpp_pnt >= 20)
            {
                continue;
            }
            if (!(issubstr(level.gpp_ptn, "clip") || issubstr(level.gpp_ptn, "_db") || issubstr(level.gpp_ptn, "col") || level.gpp_phs[int("0")] > level.gpp_phs[1] + 4))
            {
                continue;
            }
            level.gpp_pnt = level.gpp_pnt + 1;
        }
        level.gpp_phs = level.gpp_e getboundshalfsize();
        if (!isdefined(level.gpp_phs) || level.gpp_phs[int("0")] > 400 || level.gpp_phs[1] > 400)
        {
            continue;
        }
        level.gpp_t = spawn("script_model", level.gpp_here + (float("0"), float("0"), 2000));
        if (!isdefined(level.gpp_t))
        {
            continue;
        }
        level.gpp_t.angles = (float("0"), float("0"), float("0"));
        level.gpp_t clonebrushmodeltoscriptmodel(level.gpp_e);
        gpp_push_one();
        nengine_store_set("geo_port_probe_@SHORT@", "p" + level.gpp_pn, "brush|" + level.gpp_ptn + "|" + int(level.gpp_phs[int("0")] * 2 + 0.5) + " " + int(level.gpp_phs[1] * 2 + 0.5) + " " + int(level.gpp_phs[2] * 2 + 0.5) + "|" + level.gpp_pk + "|" + int(level.gpp_pmv) + "|" + level.gpp_pblk + "|" + level.gpp_pcv + "|" + int(level.gpp_hf));
        if (level.gpp_pblk == 1)
        {
            level.gpp_pb = level.gpp_pb + 1;
            level.gpp_pcarve = level.gpp_pcarve + " " + level.gpp_pcv + "/" + int(level.gpp_hf);
            // v0.7: does the collision turn with the entity? the same class at yaw 90 (its x / y sizes swap); the pack
            // uses yaw-90 tiles for every wall along x. q<N> = "brush90|targetname|size|moved|blocked|carve|half depth"
            level.gpp_t = undefined;
            if (level.gpp_q90n < 1)
            {
                level.gpp_t = spawn("script_model", level.gpp_here + (float("0"), float("0"), 2000));
            }
            if (isdefined(level.gpp_t))
            {
                level.gpp_t.angles = (float("0"), 90, float("0"));
                level.gpp_t clonebrushmodeltoscriptmodel(level.gpp_e);
                level.gpp_phs = (level.gpp_phs[1], level.gpp_phs[int("0")], level.gpp_phs[2]);
                gpp_push_one();
                nengine_store_set("geo_port_probe_@SHORT@", "q" + level.gpp_pn, "brush90|" + level.gpp_ptn + "|" + int(level.gpp_phs[1] * 2 + 0.5) + " " + int(level.gpp_phs[int("0")] * 2 + 0.5) + " " + int(level.gpp_phs[2] * 2 + 0.5) + "|" + int(level.gpp_pmv) + "|" + level.gpp_pblk + "|" + level.gpp_pcv + "|" + int(level.gpp_hf));
                level.gpp_q90 = level.gpp_q90 + level.gpp_pblk;
                level.gpp_q90n = level.gpp_q90n + 1;
            }
        }
        level.gpp_pn = level.gpp_pn + 1;
    }
    level.gpp_pbb = level.gpp_pb;
    level.gpp_pnb = level.gpp_pn;
    if (isdefined(level.gpp_ml) && isdefined(level.gpp_mhit))
    {
        for (level.gpp_mi = int("0"); level.gpp_mi < level.gpp_ml.size && level.gpp_pn < 40; level.gpp_mi++)
        {
            if (!isdefined(level.gpp_mhit[level.gpp_mi]) || level.gpp_mhit[level.gpp_mi] < 1)
            {
                continue;
            }
            for (level.gpp_my = int("0"); level.gpp_my < 2; level.gpp_my++)
            {
                level.gpp_t = spawn("script_model", level.gpp_here + (float("0"), float("0"), 2000));
                if (!isdefined(level.gpp_t))
                {
                    continue;
                }
                level.gpp_t.angles = (float("0"), level.gpp_spot_yaw + level.gpp_my * 90, float("0"));
                level.gpp_t setmodel(level.gpp_ml[level.gpp_mi]);
                level.gpp_phs = (32, 32, 48);
                // a prop's origin is at its base: put the origin 96 ahead on the ground
                level.gpp_hf = 32;
                level.gpp_t.origin = (level.gpp_here[int("0")], level.gpp_here[1], level.gpp_gz) + level.gpp_fw * 96;
                level.gpp_t solid();
                wait 0.1;
                level.gpp_host setorigin(level.gpp_here);
                wait 0.2;
                gpp_push();
                level.gpp_pmv = level.gpp_pm;
                level.gpp_pblk = int("0");
                if (level.gpp_pmv < 140)
                {
                    level.gpp_pblk = int("1");
                    level.gpp_pb = level.gpp_pb + 1;
                }
                level.gpp_host setorigin(level.gpp_here);
                nengine_store_set("geo_port_probe_@SHORT@", "p" + level.gpp_pn, "prop|" + level.gpp_ml[level.gpp_mi] + "|" + (level.gpp_my * 90) + "|" + level.gpp_mhit[level.gpp_mi] + "|" + int(level.gpp_pmv) + "|" + level.gpp_pblk + "|-|-");
                level.gpp_pn = level.gpp_pn + 1;
                level.gpp_t delete();
                wait 0.2;
            }
        }
    }
    level.gpp_r_push = "brushes " + level.gpp_pbb + "/" + level.gpp_pnb + " yaw90 " + level.gpp_q90 + "/" + level.gpp_q90n + " props " + (level.gpp_pb - level.gpp_pbb) + "/" + (level.gpp_pn - level.gpp_pnb);
    gpp_say("push_tests", level.gpp_r_push);
    gpp_say("push_carve_of_blockers", level.gpp_pcarve);
}

gpp_clone_tests()
{
    if (!isdefined(level.gpp_best))
    {
        gpp_census();
    }
    if (!isdefined(level.gpp_best))
    {
        gpp_say(level.gpp_pre + "clone", "no usable script_brushmodel on this map");
        return;
    }
    gpp_spot();
    if (!isdefined(level.gpp_spot))
    {
        gpp_say(level.gpp_pre + "clone", "no clear spot in front of the host (stand in the open)");
        return;
    }
    level.gpp_here = level.gpp_host.origin;
    level.gpp_here_a = level.gpp_host.angles;
    level.gpp_x = (1, float("0"), float("0"));
    level.gpp_y = (float("0"), 1, float("0"));
    level.gpp_z = (float("0"), float("0"), 1);
    if (level.gpp_full == 1)
    {
        gpp_class_tests();
        gpp_pick_best();
    }
    level.gpp_hs = level.gpp_best getboundshalfsize();
    gpp_vs(level.gpp_hs * 2);
    gpp_say(level.gpp_pre + "clone_src", "brush full size " + level.gpp_vt);
    // T1: a plain clone blocks a trace through its middle
    level.gpp_t = spawn("script_model", level.gpp_spot);
    level.gpp_t.angles = (float("0"), float("0"), float("0"));
    level.gpp_t clonebrushmodeltoscriptmodel(level.gpp_best);
    level.gpp_tg = level.gpp_spot;
    gpp_align();
    level.gpp_t solid();
    wait 0.1;
    gpp_wmid();
    gpp_vs(level.gpp_wm - level.gpp_spot);
    gpp_say(level.gpp_pre + "clone_mid_error", level.gpp_vt);
    gpp_vs(level.gpp_lm);
    gpp_say(level.gpp_pre + "clone_mid_raw", level.gpp_vt);
    level.gpp_ta = level.gpp_spot - level.gpp_x * 200;
    level.gpp_tb = level.gpp_spot + level.gpp_x * 200;
    gpp_trace();
    gpp_say(level.gpp_pre + "clone_blocks", level.gpp_hit);
    if (level.gpp_pre == "")
    {
        level.gpp_r_blocks = "" + level.gpp_hit;
    }
    if (level.gpp_full == 1)
    {
        // T1p (v0.5): CONTROL push first (nothing ahead: the 400-unit line to the spot was traced clear), then the clone
        // stands on the ground with its near face 64 ahead of the host and the host is pushed into it again.
        // Not blocked = he gets about as far as the control push; blocked = he stops at the face (~50).
        level.gpp_fw = anglestoforward((float("0"), level.gpp_spot_yaw, float("0")));
        level.gpp_gz = level.gpp_host.origin[2];
        level.gpp_hf = abs(level.gpp_fw[int("0")]) * level.gpp_hs[int("0")] + abs(level.gpp_fw[1]) * level.gpp_hs[1];
        level.gpp_t.origin = level.gpp_t.origin + (float("0"), float("0"), 4000);
        wait 0.1;
        gpp_push();
        level.gpp_ctl = level.gpp_pm;
        level.gpp_host setorigin(level.gpp_here);
        wait 0.2;
        level.gpp_c = (level.gpp_here[int("0")], level.gpp_here[1], level.gpp_gz) + level.gpp_fw * (level.gpp_hf + 64);
        level.gpp_tg = level.gpp_c + level.gpp_z * level.gpp_hs[2];
        gpp_align();
        wait 0.1;
        gpp_push();
        level.gpp_moved = level.gpp_pm;
        if (level.gpp_ctl < 150)
        {
            level.gpp_r_player = "untested(control_moved_" + int(level.gpp_ctl) + ")";
        }
        else if (level.gpp_moved < 64 + level.gpp_hf)
        {
            level.gpp_r_player = "1";
        }
        else
        {
            level.gpp_r_player = "0";
        }
        gpp_say("clone_blocks_player", level.gpp_r_player);
        gpp_say("clone_player_control", int(level.gpp_ctl));
        gpp_say("clone_player_moved", int(level.gpp_moved));
        gpp_say("clone_player_face_at", 64);
        gpp_say("clone_height", int(level.gpp_hs[2] * 2));
        level.gpp_host setorigin(level.gpp_here);
        level.gpp_host setplayerangles(level.gpp_here_a);
        wait 0.2;
        level.gpp_tg = level.gpp_spot;
        gpp_align();
        wait 0.05;
        // T2: setscale 2 - does the collision grow? trace a line that only the doubled box reaches
        level.gpp_t setscale(2);
        wait 0.1;
        level.gpp_hs2 = level.gpp_t getboundshalfsize();
        gpp_vs(level.gpp_hs2 * 2);
        gpp_say("scale2_bounds", level.gpp_vt);
        level.gpp_off = level.gpp_y * (level.gpp_hs[1] * 1.5);
        level.gpp_ta = level.gpp_spot + level.gpp_off - level.gpp_x * 300;
        level.gpp_tb = level.gpp_spot + level.gpp_off + level.gpp_x * 300;
        gpp_trace();
        gpp_say("scale2_blocks_outside_1x", level.gpp_hit);
        level.gpp_r_scale = "" + level.gpp_hit;
        level.gpp_t setscale(1);
        // T3: roll 90 - y and z extents swap? trace at a height only the turned box reaches
        level.gpp_t.angles = (float("0"), float("0"), 90);
        wait 0.1;
        level.gpp_tg = level.gpp_spot;
        gpp_align();
        wait 0.05;
        level.gpp_hs3 = level.gpp_t getboundshalfsize();
        gpp_vs(level.gpp_hs3 * 2);
        gpp_say("roll90_bounds", level.gpp_vt);
        level.gpp_ta = level.gpp_spot + level.gpp_z * ((level.gpp_hs[1] + level.gpp_hs[2]) * 0.5) - level.gpp_x * 300;
        level.gpp_tb = level.gpp_ta + level.gpp_x * 600;
        gpp_trace();
        gpp_say("roll90_blocks_turned_band", level.gpp_hit);
        level.gpp_r_roll = "" + level.gpp_hit;
    }
    level.gpp_t delete();
    // T4: navmesh carve - a solid + disconnectpaths clone on the ground: does the nearest navmesh point move out?
    level.gpp_g = getclosestpointonnavmesh(level.gpp_spot);
    if (!isdefined(level.gpp_g))
    {
        gpp_say(level.gpp_pre + "carve", "no navmesh near the test spot");
        return;
    }
    level.gpp_t = spawn("script_model", level.gpp_g);
    level.gpp_t.angles = (float("0"), float("0"), float("0"));
    level.gpp_t clonebrushmodeltoscriptmodel(level.gpp_best);
    level.gpp_tg = level.gpp_g + level.gpp_z * level.gpp_hs[2];
    gpp_align();
    level.gpp_t solid();
    level.gpp_t disconnectpaths();
    wait 0.5;
    level.gpp_g2 = getclosestpointonnavmesh(level.gpp_g);
    if (!isdefined(level.gpp_g2))
    {
        gpp_say(level.gpp_pre + "carve", "navmesh point gone (carved)");
        level.gpp_cv = "gone";
    }
    else
    {
        level.gpp_cv = "" + int(distance2d(level.gpp_g, level.gpp_g2));
        gpp_say(level.gpp_pre + "carve_moved", level.gpp_cv);
    }
    if (level.gpp_pre == "")
    {
        level.gpp_r_carve = level.gpp_cv;
    }
    level.gpp_t connectpaths();
    level.gpp_t delete();
}

// 18 traces through a model's bounds (3 heights x 3 side offsets x 2 directions) -> level.gpp_any = how many it stopped
gpp_model_traces()
{
    level.gpp_any = int("0");
    for (level.gpp_hz = int("0") - 1; level.gpp_hz <= 1; level.gpp_hz++)
    {
        for (level.gpp_ho = int("0") - 1; level.gpp_ho <= 1; level.gpp_ho++)
        {
            level.gpp_ta = level.gpp_md + level.gpp_z * (level.gpp_hs[2] * 0.6 * level.gpp_hz) + level.gpp_y * (level.gpp_hs[1] * 0.6 * level.gpp_ho) - level.gpp_x * (level.gpp_hs[int("0")] + 40);
            level.gpp_tb = level.gpp_ta + level.gpp_x * (level.gpp_hs[int("0")] * 2 + 80);
            gpp_trace();
            level.gpp_any = level.gpp_any + level.gpp_hit;
            level.gpp_ta = level.gpp_md + level.gpp_z * (level.gpp_hs[2] * 0.6 * level.gpp_hz) + level.gpp_x * (level.gpp_hs[int("0")] * 0.6 * level.gpp_ho) - level.gpp_y * (level.gpp_hs[1] + 40);
            level.gpp_tb = level.gpp_ta + level.gpp_y * (level.gpp_hs[1] * 2 + 80);
            gpp_trace();
            level.gpp_any = level.gpp_any + level.gpp_hit;
        }
    }
}

gpp_models()
{
    level.gpp_ml = gpp_model_list();
    gpp_spot();
    if (!isdefined(level.gpp_spot))
    {
        gpp_say("models", "no clear spot in front of the host");
        return;
    }
    level.gpp_x = (1, float("0"), float("0"));
    level.gpp_y = (float("0"), 1, float("0"));
    level.gpp_z = (float("0"), float("0"), 1);
    level.gpp_nb = int("0");
    level.gpp_nh = int("0");
    level.gpp_mhit = [];
    for (level.gpp_mi = int("0"); level.gpp_mi < level.gpp_ml.size; level.gpp_mi++)
    {
        level.gpp_t = spawn("script_model", level.gpp_spot - level.gpp_z * 40);
        if (!isdefined(level.gpp_t))
        {
            continue;
        }
        level.gpp_t.angles = (float("0"), float("0"), float("0"));
        level.gpp_t setmodel(level.gpp_ml[level.gpp_mi]);
        level.gpp_t solid();
        wait 0.1;
        level.gpp_hs = level.gpp_t getboundshalfsize();
        gpp_wmid();
        level.gpp_md = level.gpp_wm;
        if (isdefined(level.gpp_hs) && level.gpp_hs[int("0")] + level.gpp_hs[1] + level.gpp_hs[2] < 1)
        {
            level.gpp_hs = (32, 32, 48);
            level.gpp_md = level.gpp_t.origin + (float("0"), float("0"), 48);
        }
        level.gpp_any = int("0");
        level.gpp_hid = int("0");
        level.gpp_sz = "?";
        level.gpp_mo = "?";
        if (isdefined(level.gpp_hs) && isdefined(level.gpp_md))
        {
            gpp_vs(level.gpp_hs * 2);
            level.gpp_sz = level.gpp_vt;
            gpp_vs(level.gpp_lm);
            level.gpp_mo = level.gpp_vt;
            gpp_model_traces();
            if (level.gpp_any >= 18)
            {
                // box-like collision: does it stay when the model is hidden (= an invisible tile with no brush)?
                level.gpp_full_hits = level.gpp_any;
                level.gpp_t hide();
                wait 0.1;
                gpp_model_traces();
                level.gpp_hid = level.gpp_any;
                level.gpp_any = level.gpp_full_hits;
            }
        }
        if (level.gpp_any > int("0"))
        {
            level.gpp_nb = level.gpp_nb + 1;
        }
        if (level.gpp_hid >= 18)
        {
            level.gpp_nh = level.gpp_nh + 1;
        }
        // m<N> = model|full size|hits of 18|hits of 18 when hidden|bounds middle - origin
        level.gpp_mhit[level.gpp_mi] = level.gpp_any;
        nengine_store_set("geo_port_probe_@SHORT@", "m" + level.gpp_mi, level.gpp_ml[level.gpp_mi] + "|" + level.gpp_sz + "|" + level.gpp_any + "|" + level.gpp_hid + "|" + level.gpp_mo);
        level.gpp_t delete();
    }
    level.gpp_r_models = "" + level.gpp_nb + "/" + level.gpp_ml.size + "(hidden_ok " + level.gpp_nh + ")";
    gpp_say("models_blocking", "" + level.gpp_nb + " of " + level.gpp_ml.size);
    gpp_say("models_hidden_block", "" + level.gpp_nh + " of " + level.gpp_ml.size);
}

// navmesh query that also looks 256 up and down (the host's z is not the ground everywhere)
gpp_navpt(p)
{
    level.gpp_np = p;
    level.gpp_nr = getclosestpointonnavmesh(level.gpp_np);
    if (!isdefined(level.gpp_nr))
    {
        level.gpp_nr = getclosestpointonnavmesh(level.gpp_np + (float("0"), float("0"), 256));
    }
    if (!isdefined(level.gpp_nr))
    {
        level.gpp_nr = getclosestpointonnavmesh(level.gpp_np - (float("0"), float("0"), 256));
    }
}

// level.gpp_c -> level.gpp_open (0..100 = how far 8 chest-height traces of 400 get) + level.gpp_open_y (most open yaw);
// level.gpp_open = -1 when something is less than 96 units overhead
gpp_openness()
{
    level.gpp_ta = level.gpp_c + (float("0"), float("0"), 16);
    level.gpp_tb = level.gpp_c + (float("0"), float("0"), 96);
    level.gpp_t = undefined;
    gpp_trace();
    if (isdefined(level.gpp_tr) && isdefined(level.gpp_tr["fraction"]) && level.gpp_tr["fraction"] < 0.99)
    {
        level.gpp_open = int("0") - 1;
        return;
    }
    level.gpp_osum = float("0");
    level.gpp_obest = float("0") - 1;
    level.gpp_open_y = float("0");
    for (level.gpp_oi = int("0"); level.gpp_oi < 8; level.gpp_oi++)
    {
        level.gpp_fw = anglestoforward((float("0"), level.gpp_oi * 45, float("0")));
        level.gpp_ta = level.gpp_c + (float("0"), float("0"), 40);
        level.gpp_tb = level.gpp_ta + level.gpp_fw * 400;
        gpp_trace();
        level.gpp_of = float("0");
        if (isdefined(level.gpp_tr) && isdefined(level.gpp_tr["fraction"]))
        {
            level.gpp_of = level.gpp_tr["fraction"];
        }
        level.gpp_osum = level.gpp_osum + level.gpp_of;
        if (level.gpp_of > level.gpp_obest)
        {
            level.gpp_obest = level.gpp_of;
            level.gpp_open_y = level.gpp_oi * 45;
        }
    }
    level.gpp_open = int(level.gpp_osum * 100 / 8);
}

// candidate spots: navmesh points on 12 rings (1000 .. 12000 units) x 12 directions around spot 1 + every census
// brush origin, open ones kept
gpp_find_spots()
{
    level.gpp_cand = [];
    level.gpp_cand_o = [];
    level.gpp_cand_y = [];
    level.gpp_c0 = level.gpp_host.origin;
    level.gpp_q = int("0");
    for (level.gpp_ri = 1; level.gpp_ri <= 12; level.gpp_ri++)
    {
        for (level.gpp_ai = int("0"); level.gpp_ai < 12; level.gpp_ai++)
        {
            level.gpp_q = level.gpp_q + 1;
            if (level.gpp_q % 3 == int("0"))
            {
                wait 0.05;
            }
            level.gpp_fw = anglestoforward((float("0"), level.gpp_ai * 30 + level.gpp_ri * 15, float("0")));
            level.gpp_p = level.gpp_c0 + level.gpp_fw * (level.gpp_ri * 1000);
            gpp_navpt(level.gpp_p);
            if (!isdefined(level.gpp_nr) || distance2d(level.gpp_nr, level.gpp_p) > 600)
            {
                continue;
            }
            level.gpp_c = level.gpp_nr;
            gpp_openness();
            if (level.gpp_open < 70)
            {
                continue;
            }
            level.gpp_cand[level.gpp_cand.size] = level.gpp_c;
            level.gpp_cand_o[level.gpp_cand_o.size] = level.gpp_open;
            level.gpp_cand_y[level.gpp_cand_y.size] = level.gpp_open_y;
        }
    }
    // also every census brush (doors, clips, task volumes sit in played areas: farm, lake, launchpad ...)
    if (isdefined(level.gpp_b))
    {
        for (level.gpp_bi = int("0"); level.gpp_bi < level.gpp_b.size; level.gpp_bi++)
        {
            if (!isdefined(level.gpp_b[level.gpp_bi]))
            {
                continue;
            }
            level.gpp_q = level.gpp_q + 1;
            if (level.gpp_q % 3 == int("0"))
            {
                wait 0.05;
            }
            level.gpp_p = level.gpp_b[level.gpp_bi].origin;
            gpp_navpt(level.gpp_p);
            if (!isdefined(level.gpp_nr) || distance2d(level.gpp_nr, level.gpp_p) > 600)
            {
                continue;
            }
            level.gpp_c = level.gpp_nr;
            gpp_openness();
            if (level.gpp_open < 70)
            {
                continue;
            }
            level.gpp_cand[level.gpp_cand.size] = level.gpp_c;
            level.gpp_cand_o[level.gpp_cand_o.size] = level.gpp_open;
            level.gpp_cand_y[level.gpp_cand_y.size] = level.gpp_open_y;
        }
    }
    gpp_say("spot_candidates", level.gpp_cand.size);
}

// level.gpp_next = the most open candidate at least 2000 (2nd pass 1200) units from every spot so far, else undefined
gpp_pick_spot()
{
    level.gpp_next = undefined;
    for (level.gpp_pass = int("0"); level.gpp_pass < 2; level.gpp_pass++)
    {
        if (isdefined(level.gpp_next))
        {
            return;
        }
        level.gpp_need = 3000;
        if (level.gpp_pass == 1)
        {
            level.gpp_need = 1500;
        }
        level.gpp_bo = int("0") - 1;
        for (level.gpp_ci = int("0"); level.gpp_ci < level.gpp_cand.size; level.gpp_ci++)
        {
            level.gpp_md2 = 999999;
            for (level.gpp_sj = int("0"); level.gpp_sj < level.gpp_spots.size; level.gpp_sj++)
            {
                level.gpp_dd = distance2d(level.gpp_cand[level.gpp_ci], level.gpp_spots[level.gpp_sj]);
                if (level.gpp_dd < level.gpp_md2)
                {
                    level.gpp_md2 = level.gpp_dd;
                }
            }
            if (level.gpp_md2 < level.gpp_need || level.gpp_cand_o[level.gpp_ci] <= level.gpp_bo)
            {
                continue;
            }
            level.gpp_bo = level.gpp_cand_o[level.gpp_ci];
            level.gpp_next = level.gpp_cand[level.gpp_ci];
            level.gpp_next_yaw = level.gpp_cand_y[level.gpp_ci];
            level.gpp_next_open = level.gpp_cand_o[level.gpp_ci];
        }
    }
}

gpp_nav()
{
    level.gpp_r = getdvarint("geo_probe_r", 4096);
    level.gpp_s = getdvarint("geo_probe_s", 128);
    if (level.gpp_s < 32)
    {
        level.gpp_s = 128;
    }
    level.gpp_o = level.gpp_host.origin;
    level.gpp_n = int(level.gpp_r / level.gpp_s);
    gpp_vs(level.gpp_o);
    gpp_say(level.gpp_pre + "nav_origin", level.gpp_vt);
    gpp_say(level.gpp_pre + "nav_step", level.gpp_s);
    gpp_say(level.gpp_pre + "nav_half_cells", level.gpp_n);
    // one character per cell: "." = no navmesh within half a cell, else height (z - spot z) / 16 + 32 as a
    // base-64 digit (0-9 a-z A-Z - _) clamped to -512 .. +496
    level.gpp_dig = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_";
    level.gpp_q = int("0");
    level.gpp_cov = int("0");
    for (level.gpp_yi = int("0") - level.gpp_n; level.gpp_yi <= level.gpp_n; level.gpp_yi++)
    {
        level.gpp_line = "";
        for (level.gpp_xi = int("0") - level.gpp_n; level.gpp_xi <= level.gpp_n; level.gpp_xi++)
        {
            level.gpp_p = level.gpp_o + (level.gpp_xi * level.gpp_s, level.gpp_yi * level.gpp_s, float("0"));
            level.gpp_c = getclosestpointonnavmesh(level.gpp_p);
            level.gpp_ch = ".";
            if (isdefined(level.gpp_c) && distance2d(level.gpp_c, level.gpp_p) <= level.gpp_s * 0.5)
            {
                level.gpp_h = int((level.gpp_c[2] - level.gpp_o[2]) / 16 + 32.5);
                if (level.gpp_h < int("0"))
                {
                    level.gpp_h = int("0");
                }
                if (level.gpp_h > 63)
                {
                    level.gpp_h = 63;
                }
                level.gpp_ch = getsubstr(level.gpp_dig, level.gpp_h, level.gpp_h + 1);
                level.gpp_cov = level.gpp_cov + 1;
            }
            level.gpp_line = level.gpp_line + level.gpp_ch;
            level.gpp_q = level.gpp_q + 1;
            if (level.gpp_q % 48 == int("0"))
            {
                wait 0.05;
            }
        }
        nengine_store_set("geo_port_probe_@SHORT@", level.gpp_pre + "n" + (level.gpp_yi + level.gpp_n), level.gpp_line);
        setdvar("geo_probe_dbg", level.gpp_pre + "nav row " + (level.gpp_yi + level.gpp_n) + " of " + (level.gpp_n * 2));
    }
    gpp_say(level.gpp_pre + "nav_cells", "" + level.gpp_cov + " of " + level.gpp_q + " on navmesh");
    if (!isdefined(level.gpp_r_nav))
    {
        level.gpp_r_nav = int("0");
    }
    level.gpp_r_nav = level.gpp_r_nav + level.gpp_cov;
}

// v1.1 ZONES: every info_volume / trigger_multiple / script_origin with a name (zone volumes, survival arenas):
// rows z<N> = "classname|targetname|script_noteworthy|x y z" (at most 400), count in zones. Entities only read.
gpp_zones()
{
    level.gpp_zall = getentarray();
    level.gpp_zn = int("0");
    for (level.gpp_zi = int("0"); level.gpp_zi < level.gpp_zall.size && level.gpp_zn < 400; level.gpp_zi++)
    {
        level.gpp_ze = level.gpp_zall[level.gpp_zi];
        if (!isdefined(level.gpp_ze) || !isdefined(level.gpp_ze.origin) || !isdefined(level.gpp_ze.classname) || isplayer(level.gpp_ze))
        {
            continue;
        }
        if (level.gpp_ze.classname != "info_volume" && level.gpp_ze.classname != "trigger_multiple" && level.gpp_ze.classname != "script_origin")
        {
            continue;
        }
        level.gpp_ztn = "";
        if (isdefined(level.gpp_ze.targetname))
        {
            level.gpp_ztn = "" + level.gpp_ze.targetname;
        }
        level.gpp_zsn = "";
        if (isdefined(level.gpp_ze.script_noteworthy))
        {
            level.gpp_zsn = "" + level.gpp_ze.script_noteworthy;
        }
        if (level.gpp_ztn == "" && level.gpp_zsn == "" && level.gpp_ze.classname != "info_volume")
        {
            continue;
        }
        gpp_vs(level.gpp_ze.origin);
        nengine_store_set("geo_port_probe_@SHORT@", "z" + level.gpp_zn, level.gpp_ze.classname + "|" + level.gpp_ztn + "|" + level.gpp_zsn + "|" + level.gpp_vt);
        level.gpp_zn++;
        if (level.gpp_zn % 40 == int("0"))
        {
            wait 0.05;
        }
    }
    gpp_say("zones", level.gpp_zn);
}

// v1.0 FULL MAP: the host navmesh over a big square around each seed (the host's spawn, then tour spots farther than
// 3/4 of the radius from every earlier seed), no entities spawned, the host does not move. Radius geo_probe_fr
// (16384), step geo_probe_s (128), time cap geo_probe_fcap seconds (360). Keys f<k>_nav_origin / _nav_step /
// _nav_half_cells / _nav_enc (2) and rows f<k>_n<j>: TWO base-64 digits per cell ("..": none) = (z - seed z) / 8 + 2048,
// so +-16000 units fit (v0.9's one digit clamped at +-512). A cell missed at the seed's height is asked again at the
// height of the last navmesh cell found in its row (hills, stairs).
gpp_fullmap()
{
    level.gpp_fr = getdvarint("geo_probe_fr", 16384);
    if (level.gpp_fr < 2048)
    {
        level.gpp_fr = 16384;
    }
    level.gpp_fs = getdvarint("geo_probe_s", 128);
    if (level.gpp_fs < 64)
    {
        level.gpp_fs = 128;
    }
    level.gpp_fcap = getdvarint("geo_probe_fcap", 360);
    if (level.gpp_fcap < 30)
    {
        level.gpp_fcap = 360;
    }
    level.gpp_ft0 = gettime();
    level.gpp_fn = int(level.gpp_fr / level.gpp_fs);
    level.gpp_dig = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_";
    level.gpp_fseeds = [];
    level.gpp_fk = int("0");
    level.gpp_fcov_all = int("0");
    level.gpp_fstop = "";
    for (level.gpp_fsi = int("0"); level.gpp_fsi < level.gpp_spots.size; level.gpp_fsi++)
    {
        level.gpp_fo = level.gpp_spots[level.gpp_fsi];
        level.gpp_ffar = int("1");
        for (level.gpp_fsj = int("0"); level.gpp_fsj < level.gpp_fseeds.size; level.gpp_fsj++)
        {
            if (distance2d(level.gpp_fo, level.gpp_fseeds[level.gpp_fsj]) < level.gpp_fr * 0.75)
            {
                level.gpp_ffar = int("0");
            }
        }
        if (level.gpp_ffar != 1)
        {
            continue;
        }
        if ((gettime() - level.gpp_ft0) / 1000 > level.gpp_fcap)
        {
            level.gpp_fstop = "time cap " + level.gpp_fcap + " s";
            break;
        }
        level.gpp_fseeds[level.gpp_fseeds.size] = level.gpp_fo;
        level.gpp_fk++;
        level.gpp_fpre = "f" + level.gpp_fk + "_";
        gpp_vs(level.gpp_fo);
        gpp_say(level.gpp_fpre + "nav_origin", level.gpp_vt);
        gpp_say(level.gpp_fpre + "nav_step", level.gpp_fs);
        gpp_say(level.gpp_fpre + "nav_half_cells", level.gpp_fn);
        gpp_say(level.gpp_fpre + "nav_enc", 2);
        level.gpp_fq = int("0");
        level.gpp_fcov = int("0");
        for (level.gpp_yi = int("0") - level.gpp_fn; level.gpp_yi <= level.gpp_fn; level.gpp_yi++)
        {
            level.gpp_line = "";
            level.gpp_flz = undefined;
            for (level.gpp_xi = int("0") - level.gpp_fn; level.gpp_xi <= level.gpp_fn; level.gpp_xi++)
            {
                level.gpp_p = level.gpp_fo + (level.gpp_xi * level.gpp_fs, level.gpp_yi * level.gpp_fs, float("0"));
                level.gpp_c = getclosestpointonnavmesh(level.gpp_p);
                level.gpp_fq++;
                if ((!isdefined(level.gpp_c) || distance2d(level.gpp_c, level.gpp_p) > level.gpp_fs * 0.5) && isdefined(level.gpp_flz))
                {
                    level.gpp_c = getclosestpointonnavmesh((level.gpp_p[int("0")], level.gpp_p[1], level.gpp_flz));
                    level.gpp_fq++;
                }
                level.gpp_ch = "..";
                if (isdefined(level.gpp_c) && distance2d(level.gpp_c, level.gpp_p) <= level.gpp_fs * 0.5)
                {
                    level.gpp_flz = level.gpp_c[2];
                    level.gpp_h = int((level.gpp_c[2] - level.gpp_fo[2]) / 8 + 2048.5);
                    if (level.gpp_h < int("0"))
                    {
                        level.gpp_h = int("0");
                    }
                    if (level.gpp_h > 4095)
                    {
                        level.gpp_h = 4095;
                    }
                    level.gpp_hh = int(level.gpp_h / 64);
                    level.gpp_hl = level.gpp_h - level.gpp_hh * 64;
                    level.gpp_ch = getsubstr(level.gpp_dig, level.gpp_hh, level.gpp_hh + 1) + getsubstr(level.gpp_dig, level.gpp_hl, level.gpp_hl + 1);
                    level.gpp_fcov++;
                }
                level.gpp_line = level.gpp_line + level.gpp_ch;
                if (level.gpp_fq % 64 == int("0"))
                {
                    wait 0.05;
                }
            }
            nengine_store_set("geo_port_probe_@SHORT@", level.gpp_fpre + "n" + (level.gpp_yi + level.gpp_fn), level.gpp_line);
            setdvar("geo_probe_dbg", level.gpp_fpre + "full map row " + (level.gpp_yi + level.gpp_fn) + " of " + (level.gpp_fn * 2) + ", " + level.gpp_fcov + " navmesh cells");
            gpp_state("running: full map seed " + level.gpp_fk + " row " + (level.gpp_yi + level.gpp_fn) + " of " + (level.gpp_fn * 2));
            if ((gettime() - level.gpp_ft0) / 1000 > level.gpp_fcap)
            {
                level.gpp_fstop = "time cap " + level.gpp_fcap + " s in seed " + level.gpp_fk + " row " + (level.gpp_yi + level.gpp_fn);
                break;
            }
        }
        gpp_say(level.gpp_fpre + "nav_cells", "" + level.gpp_fcov + " of " + level.gpp_fq + " queries on navmesh");
        level.gpp_fcov_all = level.gpp_fcov_all + level.gpp_fcov;
        gpp_save();
        if (level.gpp_fstop != "")
        {
            break;
        }
    }
    gpp_say("fullmap", "seeds " + level.gpp_fk + ", navmesh cells " + level.gpp_fcov_all + ", radius " + level.gpp_fr + ", step " + level.gpp_fs + ", " + int((gettime() - level.gpp_ft0) / 1000) + " s" + level.gpp_fstop);
    gpp_say("probe_version", "1.1");
}

'''


class ForgePoolMissingError(FileNotFoundError):
    """FIX 4 (bo3_room_geo_fixes): raised instead of a raw FileNotFoundError traceback when Forge's pool
    Lua is absent. The message names the missing file; fix by installing the Forge mod, or re-run the
    probe with --no-forge to skip the Forge-dependent step."""


def forge_loadable(bo7map):
    if not os.path.isfile(POOL_LUA):
        raise ForgePoolMissingError(
            "Forge pool Lua not found: %s\n"
            "The probe's Forge model list comes from that file (Forge mod install). Fix one of: install the "
            "Forge mod under kronos/mods/forge_tool, or re-run with --no-forge to skip the Forge-dependent "
            "step (model rows 0; navmesh/clone sections are still generated)." % POOL_LUA)
    t = open(POOL_LUA, encoding="utf-8").read()
    try:
        pool = t.split("pool=[==[", 1)[1].split("]==]", 1)[0].strip("\n").split("\n")
    except IndexError:
        raise ValueError("Forge pool Lua %s has no pool=[==[ ... ]==] block; not a Forge model list" % POOL_LUA)
    a = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    b = {c: i for i, c in enumerate(a)}
    s, maps = set(), set()
    for name, _k, _n, c in re.findall(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9A-Za-z]*)"', t):
        if name.startswith("Zombies: zm"):
            maps.add(name[9:])
        if name in ("Every mode", "Zombies: all maps", "Zombies: " + bo7map):
            s.update(pool[b[c[j]] * 3844 + b[c[j + 1]] * 62 + b[c[j + 2]]] for j in range(0, len(c) - 2, 3))
    if bo7map not in maps:
        sys.exit("unknown BO7 zombies map %r; Forge knows: %s" % (bo7map, ", ".join(sorted(maps))))
    return s


WALLISH = re.compile(r"(wall|floor|panel|plank|board|concrete|slab|barrier|fence|plate|platform|block|container|"
                     r"hatch|pillar|beam|sheet|metal4x8|corrugated|plywood|brick|cinder|jersey|hesco|crate_large)")


GEOPROBE_LUA = r'''-- blackwing_geoprobe_post.lua  (GENERATED by blackwing_bo7_prototype/tools/bo3_room_to_bo7_geo.py probe --mod-dir)
-- Blackwing map port probe (BO7 Kronos, 11-29):
--  * ONE settings row for BO7's own Settings pages: blackwing_menu/lua/blackwing_native_pages_post.lua reads
--    BLACKWING_GEOPROBE.rows lazily ({ name, dvar, desc, opts = { { label, value } } }, first option = default).
--  * the no-click switch: when tools/geoprobe_switch.py wrote lua/blackwing_geoprobe_on_post.lua
--    (BLACKWING_GEOPROBE_ON = true) a 0.5 s timer keeps dvar geo_probe = "auto" (at load the Dvar API cannot create
--    a new dvar yet: the 10:53 run logged geo_probe = nil; the GSC also reads kronos/geo_port_probe_cfg/settings.json).
--  * a log mirror: the probe GSC's dvars geo_probe_state / geo_probe_marker / geo_probe_result are copied to
--    poi_reg.log ("k1 mod: blackwing geoprobe: gsc ...") when they change (GSC cannot write the log itself).
-- The GSC side is scripts/zm_geo_port_probe_<map>.gsc in this mod. Only global: BLACKWING_GEOPROBE (rawset).
do
  local G = _G
  local old = rawget(G, "BLACKWING_GEOPROBE")
  if type(old) == "table" then old.alive = false end
  local P = { alive = true, seen = {}, setTries = 0 }
  P.rows = {
    { name = "MAP PORT PROBE", dvar = "geo_probe",
      desc = "Test tool for our BO3 map port. ON: start Astra Malorum, Ashes of the Damned or Kowakujo and, after you spawn, "
        .. "touch nothing until GEO PROBE DONE shows (about 2 min; after the self-test if that is on). It moves you around "
        .. "by itself (god mode) and writes kronos/geo_port_probe/<map>.json. Once per map per game session. Turn OFF when done.",
      opts = { { "OFF", "0" }, { "ON", "auto" } } },
  }
  rawset(G, "BLACKWING_GEOPROBE", P)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing geoprobe: " .. tostring(s)) end
  end
  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" and type(k) == "string" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end
  local function dkey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function getDvar(name)
    local D = rawget(G, "Dvar")
    local f = field(D, "GetDvarString") or field(D, "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
      ok, v = pcall(f, name)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return nil
  end
  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then
      pcall(f, dkey(name), s)
      if getDvar(name) ~= s then pcall(f, name, s) end
    end
    if getDvar(name) ~= s then
      local ex = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
      if type(ex) == "function" then pcall(ex, "set " .. name .. " \"" .. s .. "\"", 0) end
    end
    return getDvar(name) == s
  end
  P.setDvar, P.getDvar = setDvar, getDvar

  local function tick()
    if rawget(G, "BLACKWING_GEOPROBE_ON") == true then
      local cur = getDvar("geo_probe")
      if cur ~= "auto" and cur ~= "force" and P.setTries < 600 then
        P.setTries = P.setTries + 1
        local ok = setDvar("geo_probe", "auto")
        if ok then
          log("switch file: geo_probe set to auto (try " .. P.setTries .. ")")
        elseif P.setTries == 1 or P.setTries % 60 == 0 then
          log("switch file: could not set geo_probe yet (try " .. P.setTries .. ", now " .. tostring(cur) .. "); the GSC store file starts it anyway")
        end
      end
    end
    for _, k in ipairs({ "geo_probe_gsc_ruby", "geo_probe_gsc_firefly", "geo_probe_gsc_hornet", "geo_probe_state", "geo_probe_marker", "geo_probe_result" }) do
      local v = getDvar(k)
      if v ~= nil and v ~= P.seen[k] then
        P.seen[k] = v
        log("gsc " .. k .. ": " .. v)
      end
    end
  end

  local function getScreen()
    local L = rawget(G, "LUI")
    local gr = field(L, "GetRoot")
    if type(gr) == "function" then
      local ok, r = pcall(gr)
      if ok and r ~= nil then return r end
    end
    return field(L, "primaryRoot")
  end
  local function startTimer()
    if not P.alive then return end
    local scr = getScreen()
    if not scr then return end
    if P.timer then
      local ok, par = pcall(function() return P.timer:getParent() end)
      if ok and par == scr then return end
      pcall(function() P.timer:closeTree() end)
      P.timer = nil
    end
    pcall(function()
      local cls = field(rawget(G, "LUI"), "UIElement")
      local t = cls.new()
      pcall(function() t:SetHandleMouse(false) end)
      pcall(function() t:setFocusable(false) end)
      scr:addElement(t)
      P.timer = t
      local lastErr
      local function loop()
        if not P.alive or P.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(500) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else P.timer = nil end
      end
      loop()
    end)
  end
  P.tick = tick

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if P.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("rows published (geo_probe)" .. (rawget(G, "BLACKWING_GEOPROBE_ON") == true and "; switch file present" or ""))
end
'''

GEOPROBE_MODJSON = {
    "name": "Blackwing Map Port Probe (test)",
    "author": "Blackwing Station",
    "version": "1.1",
    "type": "script",
    "description": "Measures Astra Malorum / Ashes of the Damned / Kowakujo for our BO3 map port (brush sizes, clone "
                   "collision, navmesh). OFF unless Settings > BLACKWING STATION: GEO PROBE > Map Port Probe is ON (dvar geo_probe auto). "
                   "Writes kronos/geo_port_probe/<map>.json.",
}


def probe_short(bo7map):
    return re.sub(r"[^a-z0-9]", "", bo7map.lower().replace("zm_sat_", "").replace("zm_", "")) or "map"


def gen_probe_gsc(bo7map, nmodels, no_forge=False):
    # FIX 4 (bo3_room_geo_fixes): --no-forge skips the Forge-dependent step (candidate prop models) and
    # reports it, instead of crashing on the missing pool Lua. gstr_rows() emits one empty chunk function
    # for an empty list, so the generated GSC stays structurally valid; navmesh/clone sections do not
    # need Forge props. Model rows 0 in that case.
    names = [] if no_forge else sorted(n for n in forge_loadable(bo7map)
                                       if WALLISH.search(n) and "_dst" not in n and "_dmg" not in n)
    rows = names[:nmodels]
    short = probe_short(bo7map)
    nfun, body = gstr_rows(rows, "gpp_model_rows", per=150)
    s = (PROBE_TMPL.replace("@USINGS@", USINGS).replace("@NMODELS@", str(len(rows))).replace("@BO7MAP@", bo7map)
         .replace("@SHORT@", short))
    lst = "gpp_model_list()\n{\n    level.gpp_mlist = [];\n" + "".join(
        "    level.gpp_src = %s();\n    for (level.gpp_k = int(\"0\"); level.gpp_k < level.gpp_src.size; level.gpp_k++)\n"
        "    {\n        level.gpp_mlist[level.gpp_mlist.size] = level.gpp_src[level.gpp_k];\n    }\n" % n for n in nfun) + \
        "    return level.gpp_mlist;\n}\n\n"
    # one prefix per map: the three variants live in one mod; only the one for the running map gets past its guard,
    # and the level fields / function names of the others can never collide with it
    head = ("// NOTE --no-forge: Forge candidate-prop models SKIPPED (Forge pool Lua not installed); "
            "model rows 0, navmesh/clone sections still generated.\n" if no_forge else "")
    return (head + s + lst + body).replace("gpp_", "gpb_%s_" % short), len(rows)


def run_probe(a):
    maps = [m.strip() for m in a.bo7map.split(",") if m.strip()]
    if a.out and len(maps) > 1:
        sys.exit("--out takes one map; use --mod-dir for several")
    out_dir = os.path.join(a.mod_dir, "scripts") if a.mod_dir else OUT_GSC
    os.makedirs(out_dir, exist_ok=True)
    ok = True
    if getattr(a, "bundle", False) and a.mod_dir:
        # 11-29 map maker: one file, #using lines once; every map keeps its own gpb_<map>_ prefix and its map guard
        usings, bodies, counts = [], [], []
        for m in maps:
            text, n = gen_probe_gsc(m, a.models, no_forge=getattr(a, "no_forge", False))
            counts.append("%s %d" % (m, n))
            for line in text.splitlines():
                if line.startswith("#using") and line not in usings:
                    usings.append(line)
            bodies.append("\n".join(l for l in text.splitlines() if not l.startswith("#using")))
        p = os.path.join(out_dir, "zm_geo_port_probe_all.gsc")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(usings) + "\n// geo probe bundle: " + ", ".join(counts) + "\n" + "\n\n".join(bodies) + "\n")
        print("probe bundle %s (%s)" % (p, ", ".join(counts)))
        if not a.no_compile:
            ok = compile_check(p) is not False
        maps_done = maps
        maps = []
    for m in maps:
        text, n = gen_probe_gsc(m, a.models, no_forge=getattr(a, "no_forge", False))
        if getattr(a, "no_forge", False):
            print("probe %s: Forge step SKIPPED (--no-forge; %s not present) -- model rows 0" % (m, POOL_LUA))
        p = a.out or os.path.join(out_dir, "zm_geo_port_probe_%s.gsc" % probe_short(m))
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("probe %s (%s: %d candidate models from Forge's load list)" % (p, m, n))
        if not a.no_compile:
            ok = (compile_check(p) is not False) and ok
    if a.mod_dir:
        os.makedirs(os.path.join(a.mod_dir, "lua"), exist_ok=True)
        with open(os.path.join(a.mod_dir, "lua", "blackwing_geoprobe_post.lua"), "w", encoding="utf-8", newline="\n") as f:
            f.write(GEOPROBE_LUA)
        with open(os.path.join(a.mod_dir, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(GEOPROBE_MODJSON, f, indent=4)
            f.write("\n")
        print("mod   %s (mod.json, lua/blackwing_geoprobe_post.lua, %s)" % (
            a.mod_dir, "1 bundled script" if getattr(a, "bundle", False) else "%d scripts" % len(maps)))
    return ok


# ---------------------------------------------------------------- builtin audit
PROVEN_DIRS = [os.path.join(KRONOS, "mods", "forge_tool", "scripts"), os.path.join(KRONOS, "mods", "phantom_menu", "scripts")]
PROVEN_EXTRA = {"playerphysicstrace": "rex_arena (zm_rex_arena.gsc, linked 11-29)",
                "dontinterpolate": "collaborator-proven spawn sequence, live One Window Challenge (zm_sat_scarab)",
                "modelexists": "house Kino test, linked and used live 12-03 (camotest_20261203_233932)",
                "spawnscriptable": "house Kino test, linked and used live 12-03 (camotest_20261203_233932)",
                "freescriptable": "house Kino test, linked and used live 12-03 (camotest_20261203_233932)",
                "getscriptablehaspart": "house Kino test, linked and used live 12-03 (camotest_20261203_233932)",
                "getscriptableparthasstate": "house Kino test, linked and used live 12-03 (camotest_20261203_233932)",
                "setscriptablepartstate": "house Kino test, linked and used live 12-03 (camotest_20261203_233932)"}
_PROVEN = None
_PROVEN_FILES = 0


def builtin_audit(gsc):
    """every bare call in the file that it does not define itself must appear in Forge / Phantom (working BO7 mods):
    an unknown builtin makes Kronos refuse the whole script.
    FIX 3 (bo3_room_geo_fixes): returns (unknown, banned, audit) where audit = {"status": "ok" | "skipped",
    "reason": ..., "proven_files": n}. When NO Forge/Phantom .gsc is found (those mods are not installed),
    the audit is SKIPPED with a reason naming the missing dirs -- unknown is [] and a valid script is never
    failed for that. Banned builtins are still reported even when skipped."""
    global _PROVEN, _PROVEN_FILES
    if _PROVEN is None:
        ref = ""
        _PROVEN_FILES = 0
        for d in PROVEN_DIRS:
            for p in glob.glob(os.path.join(d, "*.gsc")):
                _PROVEN_FILES += 1
                with open(p, encoding="utf-8", errors="replace") as f:
                    ref += f.read()
        _PROVEN = set(re.findall(r"(?<![\w:.])([A-Za-z_]\w*)\s*\(", ref))
        # builtins proven by other linked BO7 mods (name: where): rex_arena links "-> 0" in
        # D:\zm_bo7_logs\poi_1129_import_mustafar.log and calls it (zm_rex_arena.gsc ra_ped_pprobe)
        _PROVEN |= set(PROVEN_EXTRA)
    with open(gsc, encoding="utf-8") as f:
        code = f.read()
    code = re.sub(r'"[^"\n]*"', '""', re.sub(r"//[^\n]*", "", code))
    banned = [w for w in ("physicstrace", "vectortoangles", "getdvarstring") if re.search(r"\b%s\b" % w, code)]
    if _PROVEN_FILES == 0:
        return [], banned, {"status": "skipped",
                            "reason": ("Forge/Phantom reference scripts not found: no .gsc in %s "
                                       "(Forge/Phantom mods are not installed here); builtin audit "
                                       "SKIPPED, not failed" % ", ".join(PROVEN_DIRS)),
                            "proven_files": 0}
    defs = set(re.findall(r"^(?:autoexec\s+)?([A-Za-z_]\w*)\s*\([^)]*\)\s*$", code, re.M))
    calls = set(re.findall(r"(?<![\w:.])([A-Za-z_]\w*)\s*\(", code))
    unknown = sorted(c for c in calls - defs - {"if", "for", "while", "return", "switch", "foreach", "int", "float"}
                     if c not in _PROVEN)
    return unknown, banned, {"status": "fail" if (unknown or banned) else "ok", "reason": "",
                             "proven_files": _PROVEN_FILES}


# ---------------------------------------------------------------- compile check
def compile_check(gsc):
    if not os.path.isfile(ACTS):
        print("  compile skipped (no %s)" % ACTS)
        return None
    d = os.environ.get("BO3BO7_COMPILE_DIR", os.path.join(os.environ.get("TEMP", "."), "bo3_room_to_bo7_geo"))
    os.makedirs(d, exist_ok=True)
    base = os.path.join(d, os.path.splitext(os.path.basename(gsc))[0])
    r = subprocess.run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, gsc], capture_output=True,
                       text=True, cwd=os.path.dirname(ACTS))
    out = (r.stdout + r.stderr)
    gscc = base + ".gscc"
    if r.returncode != 0 or not os.path.isfile(gscc):
        print("  compile FAILED (exit %d)\n%s" % (r.returncode, out[-3000:]))
        return False
    asm_dir = base + "_asm"
    os.makedirs(asm_dir, exist_ok=True)
    r2 = subprocess.run([ACTS, "-t", "gscd", "-a", "-o", asm_dir, gscc], capture_output=True, text=True,
                        cwd=os.path.dirname(ACTS))
    zero = 0
    for root, _d, files in os.walk(asm_dir):
        for fn in files:
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as f:
                zero += len(re.findall(r"\bGetZero\b", f.read()))
    unknown, banned, audit = builtin_audit(gsc)
    if audit["status"] == "skipped":
        print("  compile OK  %s (%d bytes)  disassembly GetZero=%d%s  builtins audit SKIPPED (%s)%s"
              % (gscc, os.path.getsize(gscc), zero, "" if r2.returncode == 0 else " (gscd exit %d)" % r2.returncode,
                 audit["reason"], ("  BANNED: " + ", ".join(banned)) if banned else ""))
    else:
        print("  compile OK  %s (%d bytes)  disassembly GetZero=%d%s  builtins not seen in Forge/Phantom: %s%s"
              % (gscc, os.path.getsize(gscc), zero, "" if r2.returncode == 0 else " (gscd exit %d)" % r2.returncode,
                 ", ".join(unknown) or "none", ("  BANNED: " + ", ".join(banned)) if banned else ""))
    # FIX 3: a skipped audit never fails the compile; banned builtins still fail it.
    return zero == 0 and not banned and (audit["status"] == "skipped" or not unknown)


# ---------------------------------------------------------------- survey (navmesh grid analysis)
DIG = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"


def survey_spots(vals):
    """the probe's navmesh grids: spot 1 unprefixed (nav_*, n<row>), auto-tour spots 2 / 3 as s2_ / s3_."""
    out = []
    # v1.0 full-map grids (f1_ ..) first: they win where spots overlap
    for pre in ["f%d_" % k for k in range(1, 10)] + ["", "s2_", "s3_", "s4_", "s5_", "s6_", "s7_", "s8_", "s9_"]:
        if pre + "nav_step" not in vals:
            continue
        step = float(vals[pre + "nav_step"])
        n = int(vals[pre + "nav_half_cells"])
        org = [float(t) for t in str(vals[pre + "nav_origin"]).split()]
        enc = int(vals.get(pre + "nav_enc", 1) or 1)
        rows = [vals.get("%sn%d" % (pre, j), "." * (enc * (2 * n + 1))) for j in range(2 * n + 1)]
        out.append({"pre": pre, "step": step, "n": n, "origin": org, "rows": rows, "enc": enc})
    if not out:
        sys.exit("probe json has no navmesh grid (nav_step / nav_origin): run the probe's nav step first")
    return out


def survey_grid(vals):
    """all spots merged into one world grid -> {corner (x, y of cell [0][0]), zref, step, W, H, grid[j][i] = height
    above zref or None, spots}. Cells seen by several spots keep the first spot's value."""
    sp = survey_spots(vals)
    step = sp[0]["step"]
    zref = sp[0]["origin"][2]
    x0 = min(s["origin"][0] - s["n"] * s["step"] for s in sp)
    y0 = min(s["origin"][1] - s["n"] * s["step"] for s in sp)
    x1 = max(s["origin"][0] + s["n"] * s["step"] for s in sp)
    y1 = max(s["origin"][1] + s["n"] * s["step"] for s in sp)
    W, H = int(round((x1 - x0) / step)) + 1, int(round((y1 - y0) / step)) + 1
    grid = [[None] * W for _ in range(H)]
    for s in sp:
        ox, oy, oz = s["origin"]
        for j, line in enumerate(s["rows"]):
            wy = oy + (j - s["n"]) * s["step"]
            gj = int(round((wy - y0) / step))
            if not 0 <= gj < H:
                continue
            enc = s.get("enc", 1)
            for i in range(len(line) // enc):
                ch = line[i * enc:(i + 1) * enc]
                if "." in ch or any(c not in DIG for c in ch):
                    continue
                if enc == 2:
                    dz = (DIG.index(ch[0]) * 64 + DIG.index(ch[1]) - 2048) * 8.0
                else:
                    dz = (DIG.index(ch) - 32) * 16.0
                wx = ox + (i - s["n"]) * s["step"]
                gi = int(round((wx - x0) / step))
                if 0 <= gi < W and grid[gj][gi] is None:
                    grid[gj][gi] = oz + dz - zref
    return {"corner": (x0, y0), "zref": zref, "step": step, "W": W, "H": H, "grid": grid,
            "spots": [{"pre": s["pre"] or "s1_", "origin": s["origin"]} for s in sp]}


def max_rect(mask):
    """largest all-True axis-aligned rectangle -> (area, x0, y0, w, h) in cells."""
    H = len(mask)
    W = len(mask[0]) if H else 0
    hist = [0] * W
    best = (0, 0, 0, 0, 0)
    for y in range(H):
        for x in range(W):
            hist[x] = hist[x] + 1 if mask[y][x] else 0
        st = []
        for x in range(W + 1):
            h = hist[x] if x < W else 0
            start = x
            while st and st[-1][1] >= h:
                sx, sh = st.pop()
                area = sh * (x - sx)
                if area > best[0]:
                    best = (area, sx, y - sh + 1, x - sx, sh)
                start = sx
            st.append((start, h))
    return best


def survey_analyze(vals, footprint=None, flat_tol=24.0):
    sg = survey_grid(vals)
    grid, step, (cx0, cy0), zref = sg["grid"], sg["step"], sg["corner"], sg["zref"]
    H, W = sg["H"], sg["W"]
    cells = sum(1 for row in grid for v in row if v is not None)
    levels = sorted(set(v for row in grid for v in row if v is not None))
    best = None
    for lv in levels:
        mask = [[(v is not None and abs(v - lv) <= flat_tol) for v in row] for row in grid]
        r = max_rect(mask)
        if best is None or r[0] > best[0][0]:
            best = (r, lv)
    res = {"origin": sg["spots"][0]["origin"], "spots": sg["spots"], "step": step, "cells": W * H,
           "grid_size_units": [W * step, H * step], "navmesh_cells": cells, "coverage": round(cells / float(W * H), 4)}
    if best and best[0][0] > 0:
        (area, x0, y0, w, h), lv = best
        res["flat_rect"] = {"cells": area, "size_units": [w * step, h * step], "height": lv,
                            "min_corner": [cx0 + x0 * step, cy0 + y0 * step, zref + lv],
                            "center": [cx0 + (x0 + (w - 1) / 2.0) * step, cy0 + (y0 + (h - 1) / 2.0) * step, zref + lv]}
    if footprint:
        res["fit"] = fit_footprint(sg, footprint, flat_tol)
    return res


def _fit_footprint_numpy(sg, rooms, flat_tol):
    """The original fit_footprint() body (numpy), unchanged -- see fit_footprint() for the fallback."""
    import importlib
    np = importlib.import_module("numpy")   # survey only; kept out of the tools-exe import scan (numpy is not bundled)
    grid, step, (cx0, cy0), zref = sg["grid"], sg["step"], sg["corner"], sg["zref"]
    pts = []
    for (x0, y0, x1, y1) in rooms:
        x = x0 + step / 2.0
        while x < x1:
            y = y0 + step / 2.0
            while y < y1:
                pts.append((x, y))
                y += step
            x += step
    if not pts:
        return None
    G = np.array([[np.nan if v is None else v for v in row] for row in grid], dtype=float)
    H, W = G.shape
    valid = ~np.isnan(G)
    best = None
    for yaw in (0, 90, 180, 270):
        offs = {}
        for px, py in pts:
            rx, ry, _ = rot_z((px, py, 0.0), yaw)
            k = (int(round(rx / step)), int(round(ry / step)))
            offs[k] = offs.get(k, 0) + 1
        score = np.zeros((H, W))
        for (dx, dy), wgt in offs.items():
            sh = np.full((H, W), np.nan)
            ys0, ys1 = max(0, -dy), min(H, H - dy)
            xs0, xs1 = max(0, -dx), min(W, W - dx)
            if ys0 >= ys1 or xs0 >= xs1:
                continue
            sh[ys0:ys1, xs0:xs1] = G[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx]
            with np.errstate(invalid="ignore"):
                score += wgt * (np.abs(sh - G) <= flat_tol)
        score[~valid] = -1
        j, i = np.unravel_index(int(np.argmax(score)), score.shape)
        if best is None or score[j, i] > best[0]:
            best = (float(score[j, i]), yaw, i, j, float(G[j, i]))
    hit, yaw, ci, cj, base = best
    ax, ay, az = cx0 + ci * step, cy0 + cj * step, zref + base
    return {"samples": len(pts), "on_flat_navmesh": int(hit), "fraction": round(hit / float(len(pts)), 4), "yaw": yaw,
            "anchor": [ax, ay, az], "dvars": 'set geo_<key>_anchor "%d %d %d"; set geo_<key>_yaw %d' % (ax, ay, az, yaw)}


def fit_footprint_stdlib(sg, rooms, flat_tol):
    """FIX 2 (bo3_room_geo_fixes): pure-stdlib fit_footprint(), same sampling, same 4 yaws, same scoring
    (footprint samples landing on navmesh within flat_tol of the anchor cell's height), same return dict.
    Tie-breaking matches numpy: np.argmax returns the FIRST maximum in row-major order, so this keeps the
    first (row, col) with a strictly greater score. Slower than numpy on huge grids; same result."""
    grid, step, (cx0, cy0), zref = sg["grid"], sg["step"], sg["corner"], sg["zref"]
    pts = []
    for (x0, y0, x1, y1) in rooms:
        x = x0 + step / 2.0
        while x < x1:
            y = y0 + step / 2.0
            while y < y1:
                pts.append((x, y))
                y += step
            x += step
    if not pts:
        return None
    H = len(grid)
    W = len(grid[0]) if H else 0
    best = None
    for yaw in (0, 90, 180, 270):
        offs = {}
        for px, py in pts:
            rx, ry, _ = rot_z((px, py, 0.0), yaw)
            k = (int(round(rx / step)), int(round(ry / step)))
            offs[k] = offs.get(k, 0) + 1
        score = [[0.0] * W for _ in range(H)]
        for (dx, dy), wgt in offs.items():
            for j in range(H):
                sj = j + dy
                if not 0 <= sj < H:
                    continue
                for i in range(W):
                    si = i + dx
                    if not 0 <= si < W:
                        continue
                    base_v, shifted = grid[j][i], grid[sj][si]
                    if base_v is None or shifted is None:
                        continue
                    if abs(shifted - base_v) <= flat_tol:
                        score[j][i] += wgt
        for j in range(H):
            for i in range(W):
                if grid[j][i] is None:
                    score[j][i] = -1.0
        bj, bi, bscore = 0, 0, score[0][0]
        for j in range(H):
            for i in range(W):
                if score[j][i] > bscore:
                    bj, bi, bscore = j, i, score[j][i]
        if best is None or bscore > best[0]:
            best = (bscore, yaw, bi, bj, float(grid[bj][bi]))
    hit, yaw, ci, cj, base = best
    ax, ay, az = cx0 + ci * step, cy0 + cj * step, zref + base
    return {"samples": len(pts), "on_flat_navmesh": int(hit), "fraction": round(hit / float(len(pts)), 4), "yaw": yaw,
            "anchor": [ax, ay, az], "dvars": 'set geo_<key>_anchor "%d %d %d"; set geo_<key>_yaw %d' % (ax, ay, az, yaw)}


def fit_footprint(sg, rooms, flat_tol):
    """rooms: list of (x0,y0,x1,y1) in BO3 units relative to the BO3 anchor. Try 4 yaws x every navmesh cell as the
    anchor; score = footprint samples that land on navmesh within flat_tol of the anchor cell's height.
    FIX 2: numpy first; on ImportError the stdlib path above runs instead (same result)."""
    try:
        return _fit_footprint_numpy(sg, rooms, flat_tol)
    except ImportError:
        print("fit: numpy unavailable -- stdlib fallback (same result, slower on huge grids)")
        return fit_footprint_stdlib(sg, rooms, flat_tol)


def bo3_footprint(key):
    anchor, _src = bo3_anchor(key)
    rooms = []
    for r in all_rooms(key):
        b = load_room(key, r)["bounds"]
        rooms.append((b["x0"], b["y0"], b["x1"], b["y1"]))
    return [(x0 - anchor[0], y0 - anchor[1], x1 - anchor[0], y1 - anchor[1]) for x0, y0, x1, y1 in rooms]


def run_survey(a):
    with open(a.json, encoding="utf-8") as f:
        j = json.load(f)
    vals = j.get("values", j)
    fp = bo3_footprint(resolve_map(a.map)) if a.map else None
    res = survey_analyze(vals, fp)
    res["probe"] = a.json
    res["mapname"] = vals.get("mapname", "")
    res["probe_result"] = vals.get("result", "")
    os.makedirs(OUT_DATA, exist_ok=True)
    out = a.out or os.path.join(OUT_DATA, "survey_%s%s.json" % (res["mapname"] or "probe", ("_" + a.map) if a.map else ""))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "probe"}, indent=1))
    render_survey(vals, res, fp, os.path.splitext(out)[0] + ".png")
    print("survey %s" % out)
    return res


def render_survey(vals, res, fp, path):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return False
    sg = survey_grid(vals)
    grid, step, (cx0, cy0) = sg["grid"], sg["step"], sg["corner"]
    H, W = sg["H"], sg["W"]
    c = max(2, min(8, 800 // max(W, H)))
    img = Image.new("RGB", (W * c, H * c + 30), (30, 30, 30))
    dr = ImageDraw.Draw(img, "RGBA")
    for y in range(H):
        for x in range(W):
            v = grid[y][x]
            if v is None:
                continue
            t = max(0.0, min(1.0, (v + 256.0) / 512.0))
            dr.rectangle([x * c, (H - 1 - y) * c, x * c + c - 1, (H - 1 - y) * c + c - 1],
                         fill=(int(60 + 150 * t), int(120 + 100 * t), int(200 - 120 * t)))
    for s in sg["spots"]:
        sx, sy = (s["origin"][0] - cx0) / step, (s["origin"][1] - cy0) / step
        dr.ellipse([sx * c - 5, (H - 1 - sy) * c - 5, sx * c + 5, (H - 1 - sy) * c + 5], outline=(255, 255, 255), width=2)
    fr = res.get("flat_rect")
    if fr:
        x0 = (fr["min_corner"][0] - cx0) / step
        y0 = (fr["min_corner"][1] - cy0) / step
        w, h = fr["size_units"][0] / step, fr["size_units"][1] / step
        dr.rectangle([x0 * c, (H - y0 - h) * c, (x0 + w) * c, (H - y0) * c], outline=(255, 230, 0), width=2)
    ft = res.get("fit")
    if ft and fp:
        ax = (ft["anchor"][0] - cx0) / step
        ay = (ft["anchor"][1] - cy0) / step
        for (x0, y0, x1, y1) in fp:
            pts = [rot_z((x, y, 0.0), ft["yaw"]) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            dr.polygon([((ax + p[0] / step) * c, (H - 1 - (ay + p[1] / step)) * c) for p in pts], outline=(255, 80, 80))
    dr.text((6, H * c + 8), "navmesh %.0f%%  %d spots (white)  yellow = largest flat rect  red = BO3 rooms at best fit (%s)" %
            (100 * res["coverage"], len(sg["spots"]),
             ("%.0f%% on flat navmesh" % (100 * ft["fraction"])) if ft else "no map"), fill=(255, 255, 255))
    img.save(path)
    return True


# ---------------------------------------------------------------- selftest
def run_selftest(_a):
    ok = True
    # 1. angle convention: forward/left/up of known angles
    m = angles_matrix(0, 90, 0)
    f = (m[0][0], m[1][0], m[2][0])
    ok &= abs(f[1] - 1) < 1e-9
    m = angles_matrix(90, 0, 0)
    f = (m[0][0], m[1][0], m[2][0])
    ok &= abs(f[2] + 1) < 1e-9   # pitch 90 = looking straight down
    print("angles convention (yaw 90 -> +y forward, pitch 90 -> down): %s" % ok)
    ok &= len(PERMS) == 6
    print("6 axis permutations from 0/90 angle triples: %s %s" % (len(PERMS) == 6, sorted(PERMS.items())))
    # 2. tiler: walls of many sizes and yaws, every sample covered, protrusion within allowance
    cat = IDEAL_CATALOG
    catfull = {c["key"]: c["full"] for c in cat}
    worst = 1.0
    for L, T, Hh, yaw, purpose in [(1024, 16, 192, 0, "wall"), (300, 24, 160, 0, "wall"), (777, 8, 250, 33.7, "wall"),
                                    (64, 64, 128, 0, "block"), (200, 120, 90, 15, "block"), (512, 256, 16, 0, "platform"),
                                    (128, 16, 160, 0, "door")]:
        half = [L / 2.0, T / 2.0, Hh / 2.0]
        t = tile_box((100.0, -50.0, Hh / 2.0), half, yaw, purpose, cat)
        chk = check_box((100.0, -50.0, Hh / 2.0), half, yaw, purpose, t["tiles"], catfull)
        cov = chk["covered"] / float(chk["samples"])
        worst = min(worst, cov)
        print("  %-8s %4dx%3dx%3d yaw %5.1f -> %3d tiles of %-10s coverage %.3f protrusion %.1f" %
              (purpose, L, T, Hh, yaw, t["count"], t["cls"], cov, chk["protrusion"]))
        ok &= cov >= 0.999 and chk["protrusion"] <= 0.01
    print("tiler coverage worst %.4f: %s" % (worst, worst >= 0.999))
    # 3. survey analyzer on a synthetic grid: 21x21 cells, a 9x7 flat patch at +0, a raised block, holes
    n = 10
    rows = []
    for j in range(2 * n + 1):
        line = ""
        for i in range(2 * n + 1):
            if 3 <= i <= 11 and 4 <= j <= 10:
                line += DIG[32]
            elif i > 15 and j < 6:
                line += DIG[40]
            elif (i + j) % 7 == 0:
                line += "."
            else:
                line += DIG[36 + 3 * ((i * 3 + j * 5) % 3)]   # bumpy ground: 64 / 112 / 160 units
        rows.append(line)
    vals = {"nav_step": 128, "nav_half_cells": n, "nav_origin": "1000 2000 50"}
    vals.update({"n%d" % j: rows[j] for j in range(len(rows))})
    res = survey_analyze(vals, [(-200, -200, 200, 200)], flat_tol=8.0)
    fr = res["flat_rect"]
    good = fr["size_units"] == [9 * 128.0, 7 * 128.0] and fr["height"] == 0.0
    print("survey: flat rect %s at %s (want 1152 x 896 at height 0): %s; fit %.2f yaw %d" %
          (fr["size_units"], fr["min_corner"], good, res["fit"]["fraction"], res["fit"]["yaw"]))
    ok &= good and res["fit"]["fraction"] == 1.0
    # 3b. auto-tour spots merge into one grid: a 2nd spot 2560 east (same rows, ground 64 higher) widens it
    vals2 = dict(vals)
    vals2.update({"s2_nav_step": 128, "s2_nav_half_cells": n, "s2_nav_origin": "3560 2000 114"})
    vals2.update({"s2_n%d" % j: rows[j] for j in range(len(rows))})
    sg = survey_grid(vals2)
    res2 = survey_analyze(vals2, [(-200, -200, 200, 200)], flat_tol=8.0)
    good2 = sg["W"] == 41 and sg["H"] == 21 and len(sg["spots"]) == 2 and res2["fit"]["fraction"] == 1.0
    print("survey: 2 spots merged -> %d x %d cells (want 41 x 21), fit %.2f: %s" % (sg["W"], sg["H"],
                                                                                  res2["fit"]["fraction"], good2))
    ok &= good2
    print("SELFTEST %s" % ("OK" if ok else "FAILED"))
    return 0 if ok else 1


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    g = sp.add_parser("geo", help="BO3 room brushes -> BO7 collision tiles (JSON + PNG + GSC)")
    g.add_argument("--map", required=True)
    g.add_argument("--rooms", default="spawn_bay", help="comma list, or 'all'")
    g.add_argument("--catalog", default="assumed", help="assumed | ideal | <geo_port_probe json>")
    g.add_argument("--anchor-bo3", default=None, help="BO3 point 'x y z' that lands on the anchor (default: the visible layer's)")
    g.add_argument("--gsc-out", default=None, help="write the loader GSC here instead of scripts/geo_port")
    g.add_argument("--props", action="store_true", help="also use the probe's hidden-collision props (m<N> rows) as tiles")
    g.add_argument("--scale-ok", action="store_true", help="plan with setscale() (only if the probe says collision scales)")
    g.add_argument("--cap", type=float, default=256.0, help="collision height above the room floor (default 256)")
    g.add_argument("--name", default=None)
    g.add_argument("--no-gsc", action="store_true")
    g.add_argument("--no-merge", action="store_true", help="keep every BO3 brush as its own box")
    g.add_argument("--picket", type=float, default=16.0, help="slot allowed between wall tiles (default 16; 0 = solid)")
    g.add_argument("--sink", type=float, default=8.0, help="collision starts this far below the BO3 floor (default 8)")
    g.add_argument("--no-merge2", action="store_true", help="skip the 2nd merge (capped walls / slots, tile reduction)")
    g.add_argument("--no-compile", action="store_true")
    g.add_argument("--maps-config", default=None, help="JSON maps/host config (adds maps, overrides hosts)")
    p = sp.add_parser("probe", help="write the in-game measuring GSC")
    p.add_argument("--bo7map", default="zm_sat_ruby", help="one map or a comma list")
    p.add_argument("--models", type=int, default=60)
    p.add_argument("--out", default=None)
    p.add_argument("--mod-dir", default=None, help="write a ready Kronos test mod here (scripts + lua row + mod.json)")
    p.add_argument("--no-compile", action="store_true")
    p.add_argument("--bundle", action="store_true", help="with --mod-dir: ONE script for all maps (Kronos links only 64 "
                   "GSC scripts per match; each map's part still only runs on its own map)")
    p.add_argument("--no-forge", action="store_true", help="skip the Forge-dependent step (candidate prop models); "
                   "use when Forge is not installed -- reports what was skipped")
    p.add_argument("--maps-config", default=None, help="JSON maps/host config (adds maps, overrides hosts)")
    s = sp.add_parser("survey", help="analyze a probe JSON (navmesh grid)")
    s.add_argument("json")
    s.add_argument("--map", default=None, help="BO3 map whose footprint to fit")
    s.add_argument("--out", default=None)
    s.add_argument("--maps-config", default=None, help="JSON maps/host config (adds maps, overrides hosts)")
    sp.add_parser("selftest")
    a = ap.parse_args(argv)
    if getattr(a, "maps_config", None):
        load_maps_config(a.maps_config)
    if a.cmd == "geo":
        run_geo(a)
    elif a.cmd == "probe":
        run_probe(a)
    elif a.cmd == "survey":
        run_survey(a)
    else:
        sys.exit(run_selftest(a))


if __name__ == "__main__":
    main()
