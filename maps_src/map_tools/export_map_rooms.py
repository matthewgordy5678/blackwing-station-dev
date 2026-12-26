#!/usr/bin/env python3
"""Export our BO3 Radiant maps as tool-neutral source files (OBJ + MTL + PNG + JSON), room by room.

For a port into another engine (the BO7 port works room by room). Reads, never writes, the map sources:
  map_source/zm/<map>.map      brushes (worldspawn + script_brushmodel doors), misc_model placements, entities
  <sheets>/map_rooms.json      room boxes and zones;  <sheets>/map_doors.json  door zones;  <sheets>/perks.json
  source_data/*.gdt            material -> colorMap image -> PNG;  xmodel -> model_export file
  texture_assets/, model_export/  (taken from --assets-root, default: this checkout, else the main checkout)

Output (default D:/zm_bo7_map_export):
  <map>/rooms/<room>/<room>.obj .mtl, textures/*.png, room.json, (spawn_bay: preview_top.png, preview_persp.png)
  <map>/whole_map/<map>.obj .mtl textures/   <map>/models/<xmodel>.obj (model space)   <map>/map_summary.json
Units: BO3 units (1 unit = 1 inch), Z up, right-handed, same coordinates as Radiant (no recentring).

Usage:  python tools/export_map_rooms.py [--out D:/zm_bo7_map_export] [--maps blackwing,mustafar,harvest]
        [--rooms spawn_bay,...] [--assets-root PATH] [--no-textures]
"""
import argparse, glob, json, math, os, re, shutil, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_CHECKOUT = r"C:\Users\Matth\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak"
BO3_TOOLS = r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130"

MAPS = {
    "blackwing": {"map": "map_source/zm/zm_battlefront_outbreak.map", "sheets": "sheets", "title": "Blackwing Station"},
    # MUSTAFAR-PLAYED-231 (Claude 1 decision after MUSTAFAR-REEXPORT-230): the .map is the PLAYED one (Mod Tools copy the
    # played ff was linked from, 11-28), pinned by sha256; the branch copy (7a7d8cd9, 11-23) is an older state of it.
    # --mustafar-map branch reads the branch copy again (control run). Sheets still come from --source-root.
    "mustafar": {"map": "map_source/zm/zm_battlefront_mustafar.map", "sheets": "map2/sheets", "title": "Mustafar",
                 "played_map": os.path.join(BO3_TOOLS, "map_source", "zm", "zm_battlefront_mustafar.map"),
                 "played_sha256": "5e3a153fc054d54e00eced5d86f3f89380cf6b1979a4cf21374ee68eee2984f5"},
    "harvest": {"map": "map_source/zm/zm_harvest_feast.map", "sheets": "map3/sheets", "title": "Thanksgiving (Harvest Feast)"},
}
TOOL_MATS = re.compile(r"^(clip.*|trigger.*|volume.*|traverse.*|caulk.*|nodraw.*|hint.*|skip.*|portal.*|sky.*|fog.*|"
                       r"sun_volume|umbra_volume|exposure_volume|volume_fpstool|lightgrid.*|mantle.*|ladder.*|"
                       r"origin|shadowcaster.*|collision.*|ai_.*|monster_clip.*|player_clip.*)$", re.I)
SKIP_BRUSH_CLASSES = re.compile(r"^(trigger_.*|info_volume|volume_.*|umbra_volume|reflection_probe|script_origin|"
                                r"actor_.*|node_.*|misc_prefab)$")
BIG_MODEL = 1536.0  # a placed model wider than this is split by triangle among the rooms (Mustafar's refinery shell)
EPS = 1e-4


# ---------------------------------------------------------------- vector helpers
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def norm(a):
    l = math.sqrt(dot(a, a)) or 1.0
    return (a[0] / l, a[1] / l, a[2] / l)


# ---------------------------------------------------------------- .map parsing
PT = r"\(\s*([-\d.e+]+)\s+([-\d.e+]+)\s+([-\d.e+]+)\s*\)"
FACE_RE = re.compile(r"^\s*" + PT + r"\s*" + PT + r"\s*" + PT + r"\s+(\S+)\s+([-\d.e+]+)\s+([-\d.e+]+)\s+([-\d.e+]+)"
                     r"\s+([-\d.e+]+)\s+([-\d.e+]+)")
KV_RE = re.compile(r'^\s*"([^"]*)"\s+"([^"]*)"\s*$')


def parse_map(path):
    """-> list of entities {keys: {}, brushes: [[face,...]], patches: int}; face = (p0,p1,p2,mat,w,h,xoff,yoff,rot)"""
    ents, cur, brush, depth = [], None, None, 0
    patch, pdepth, pseen = False, 0, False
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            if patch:  # inside a patch (curve/mesh) block: skip to its closing brace
                pdepth += s.count("{") - s.count("}")
                pseen = pseen or "{" in s
                if pseen and pdepth <= 0:
                    patch = False
                continue
            if s == "{":
                depth += 1
                if depth == 1:
                    cur = {"keys": {}, "brushes": [], "patches": 0}
                elif depth == 2:
                    brush = []
                continue
            if s == "}":
                if depth == 2:
                    if brush:
                        cur["brushes"].append(brush)
                    brush = None
                elif depth == 1:
                    ents.append(cur)
                    cur = None
                depth -= 1
                continue
            if depth == 2:
                if s.split()[0] in ("curve", "mesh"):
                    cur["patches"] += 1
                    brush, patch, pdepth, pseen = None, True, 0, False
                    continue
                if brush is None:
                    continue
                m = FACE_RE.match(line)
                if m:
                    g = m.groups()
                    pts = [(float(g[i]), float(g[i + 1]), float(g[i + 2])) for i in (0, 3, 6)]
                    brush.append((pts[0], pts[1], pts[2], g[9], float(g[10]), float(g[11]), float(g[12]),
                                  float(g[13]), float(g[14])))
                continue
            if depth == 1:
                m = KV_RE.match(line)
                if m:
                    cur["keys"].setdefault(m.group(1), m.group(2))
    return ents


# ---------------------------------------------------------------- brush -> polygons
def brush_polys(faces):
    planes = []
    for p0, p1, p2, mat, w, h, xo, yo, rot in faces:
        n = cross(sub(p2, p0), sub(p1, p0))
        if dot(n, n) < 1e-9:
            continue
        n = norm(n)
        planes.append((n, dot(n, p0), mat, w, h, xo, yo, rot))
    out = []
    for i, (n, d, mat, w, h, xo, yo, rot) in enumerate(planes):
        # a big quad on the plane
        a = (0, 0, 1) if abs(n[2]) < 0.9 else (1, 0, 0)
        u = norm(cross(a, n)); v = cross(n, u)
        c = (n[0] * d, n[1] * d, n[2] * d); S = 131072.0
        poly = [tuple(c[k] + S * (su * u[k] + sv * v[k]) for k in range(3)) for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for j, (n2, d2, *_r) in enumerate(planes):
            if j == i or not poly:
                continue
            poly = clip(poly, n2, d2)
        if len(poly) >= 3:
            out.append((poly, n, mat, w, h, xo, yo, rot))
    return out


def clip(poly, n, d):
    res = []
    for k in range(len(poly)):
        a, b = poly[k], poly[(k + 1) % len(poly)]
        da, db = dot(n, a) - d, dot(n, b) - d
        if da <= EPS:
            res.append(a)
        if (da < -EPS and db > EPS) or (da > EPS and db < -EPS):
            t = da / (da - db)
            res.append(tuple(a[q] + t * (b[q] - a[q]) for q in range(3)))
    return res


def face_uv(p, n, w, h, xo, yo, rot):
    """Radiant-style axial projection: world size w x h per texture repeat, shift in texture units, rotation in degrees."""
    ax = max(range(3), key=lambda k: abs(n[k]))
    if ax == 2:
        s, t = p[0], -p[1]
    elif ax == 0:
        s, t = p[1], -p[2]
    else:
        s, t = p[0], -p[2]
    if rot:
        r = math.radians(rot); cr, sr = math.cos(r), math.sin(r)
        s, t = s * cr - t * sr, s * sr + t * cr
    w = w or 256.0; h = h or 256.0
    return (s / w + xo / w, -(t / h + yo / h))


# ---------------------------------------------------------------- GDT + assets
GDT_ENTRY = re.compile(r'"([^"]+)"\s*\(\s*"(\w+)\.gdf"\s*\)\s*\{(.*?)\n\s*\}', re.S)
GDT_KV = re.compile(r'"([^"]+)"\s+"([^"]*)"')


def load_gdts(src_dir):
    mats, imgs, xmodels = {}, {}, {}
    for g in sorted(glob.glob(os.path.join(src_dir, "*.gdt"))):
        txt = open(g, encoding="utf-8", errors="replace").read()
        for m in GDT_ENTRY.finditer(txt):
            name, kind, body = m.groups()
            kv = dict(GDT_KV.findall(body))
            if kind == "material":
                mats[name.lower()] = {k: kv[k] for k in ("colorMap", "normalMap") if kv.get(k)}
            elif kind == "image":
                imgs[name.lower()] = kv.get("baseImage", "")
            elif kind == "xmodel":
                fn = kv.get("filename") or kv.get("lod0") or ""
                xmodels[name.lower()] = fn
    return mats, imgs, xmodels


class Assets:
    def __init__(self, roots, tools_roots=(), cache_dir=None):
        """roots: our checkouts (GDTs read, asset folders walked). tools_roots: the BO3 mod tools install (GDTs read
        once and cached; files found by the paths the GDTs give, its huge folders are not walked)."""
        self.roots = list(roots) + list(tools_roots)
        self.mats, self.imgs, self.xmodels = {}, {}, {}
        for r in list(tools_roots)[::-1] + list(roots)[::-1]:   # ours override the tools' on a name clash
            sd = os.path.join(r, "source_data")
            if not os.path.isdir(sd):
                continue
            cache = os.path.join(cache_dir, "gdt_index_%s.json" % safe(os.path.basename(r.rstrip("/\\")))) \
                if (r in tools_roots and cache_dir) else None
            if cache and os.path.isfile(cache):
                with open(cache, encoding="utf-8") as f:
                    m, i, x = json.load(f)
            else:
                m, i, x = load_gdts(sd)
                if cache:
                    os.makedirs(cache_dir, exist_ok=True)
                    with open(cache, "w", encoding="utf-8") as f:
                        json.dump([m, i, x], f)
            self.mats.update(m); self.imgs.update(i); self.xmodels.update(x)
        self.png, self.xexp = {}, {}
        for r in list(roots)[::-1]:
            for sub_ in ("texture_assets", "model_export"):
                for dp, _dn, fns in os.walk(os.path.join(r, sub_)):
                    for fn in fns:
                        low = fn.lower()
                        if low.endswith((".png", ".tga", ".dds", ".jpg", ".tif", ".tiff")):
                            self.png.setdefault(os.path.splitext(low)[0], os.path.join(dp, fn))
                        elif low.endswith(".xmodel_export"):
                            self.xexp.setdefault(low[:-len(".xmodel_export")], os.path.join(dp, fn))

    def find_image(self, ref):
        if not ref:
            return None
        ref = ref.replace("\\", "/")
        for r in self.roots:
            p = os.path.join(r, ref)
            if os.path.isfile(p):
                return p
        return self.png.get(os.path.splitext(os.path.basename(ref).lower())[0])

    def material_maps(self, mat):
        """-> (color_png or None, normal_png or None) for a GDT material name"""
        kv = self.mats.get(mat.lower())
        if not kv:
            p = self.png.get(mat.lower() + "_c") or self.png.get(mat.lower())
            return p, self.png.get(mat.lower() + "_n")
        def img(key):
            v = kv.get(key, "")
            if not v:
                return None
            return self.find_image(self.imgs.get(v.lower(), "")) or self.find_image(v)
        return img("colorMap"), img("normalMap")

    def model_file(self, name):
        low = name.lower()
        if low in self.xexp:
            return self.xexp[low]
        fn = self.xmodels.get(low, "")
        if fn:
            base = os.path.splitext(os.path.basename(fn.replace("\\", "/")))[0].lower()
            if base in self.xexp:
                return self.xexp[base]
            rel = fn.replace("\\", "/")
            stem = os.path.splitext(rel)[0]
            for r in self.roots:      # the text export first, then the binary one the game was built from
                for ext in (".xmodel_export", ".XMODEL_EXPORT", ".XMODEL_BIN", ".xmodel_bin"):
                    p = os.path.join(r, "model_export", stem + ext)
                    if os.path.isfile(p):
                        return p
        return None


# ---------------------------------------------------------------- xmodel_export -> triangles
_model_cache = {}


def load_xmodel(path, assets):
    """-> {'verts': [(x,y,z)], 'tris': [(mat, (vi,vi,vi), ((u,v),)*3)], 'mats': {name: png}} in model space"""
    if path in _model_cache:
        return _model_cache[path]
    if path.lower().endswith(".xmodel_bin"):
        try:
            _model_cache[path] = load_xmodel_bin(path, assets)
        except (ValueError, IndexError, OSError) as ex:
            print("  cannot read", path, ex)
            _model_cache[path] = None
        return _model_cache[path]
    verts, tris, matnames, matpng = [], [], {}, {}
    cur_vi, cur_tri, cur_corner = None, None, None
    with open(path, encoding="utf-8", errors="replace") as f:
        mode = None
        for line in f:
            t = line.split()
            if not t:
                continue
            k = t[0]
            if k == "VERT" and mode == "verts" and len(t) == 2:
                cur_vi = int(t[1])
            elif k == "OFFSET" and mode == "verts" and cur_vi is not None:
                xyz = [float(x.strip(",")) for x in t[1:4]]
                while len(verts) <= cur_vi:
                    verts.append((0.0, 0.0, 0.0))
                verts[cur_vi] = tuple(xyz)
            elif k == "NUMVERTS":
                mode = "verts"
            elif k == "NUMFACES":
                mode = "faces"
            elif k == "TRI" and mode == "faces":
                cur_tri = [int(t[2]), [], []]
                tris.append(cur_tri)
            elif k == "VERT" and mode == "faces" and cur_tri is not None:
                cur_tri[1].append(int(t[1]))
            elif k == "UV" and mode == "faces" and cur_tri is not None:
                cur_tri[2].append((float(t[2]), float(t[3])))
            elif k == "MATERIAL":
                q = re.findall(r'"([^"]*)"', line)
                idx = int(t[1])
                matnames[idx] = q[0] if q else "mat%d" % idx
                png = None
                if len(q) >= 3:
                    png = assets.find_image(q[2])
                if not png and q:
                    png = assets.material_maps(q[0])[0]
                matpng[idx] = png
    good = [(m, tuple(v), tuple(uv) if len(uv) == 3 else ((0, 0),) * 3) for m, v, uv in tris if len(v) == 3]
    res = {"verts": verts, "tris": good, "mats": {i: (matnames.get(i, "mat%d" % i), matpng.get(i)) for i in set(m for m, _, _ in good)}}
    xs = [v for v in verts] or [(0, 0, 0)]
    res["extent"] = max(max(p[k] for p in xs) - min(p[k] for p in xs) for k in range(3))
    _model_cache[path] = res
    return res


def lz4_block(src):
    dst = bytearray(); i = 0; n = len(src)
    while i < n:
        tok = src[i]; i += 1
        l = tok >> 4
        if l == 15:
            while True:
                b = src[i]; i += 1; l += b
                if b != 255:
                    break
        dst += src[i:i + l]; i += l
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8); i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1; ml += b
                if b != 255:
                    break
        ml += 4
        st = len(dst) - off
        if off >= ml:
            dst += dst[st:st + ml]
        else:
            for k in range(ml):
                dst.append(dst[st + k])
    return bytes(dst)


def load_xmodel_bin(path, assets):
    """XMODEL_BIN = '*LZ4*' + size + an LZ4 block of the binary xmodel_export (each line: a 16-bit record hash + data)."""
    import struct
    raw = open(path, "rb").read()
    if raw[:5] != b"*LZ4*":
        raise ValueError("not an LZ4 XMODEL_BIN")
    d = lz4_block(raw[9:])
    U16, I32, F32 = struct.Struct("<H"), struct.Struct("<I"), struct.Struct("<f")
    def cstr(o):
        e = d.index(b"\x00", o)
        return d[o:e].decode("latin1"), o + ((e + 1 - o + 3) & ~3)
    verts, tris, mats = [], [], {}
    cur, nv, mode, i, L = None, -1, "head", 0, len(d)
    while i < L:
        h = U16.unpack_from(d, i)[0]
        if h == 0xC355:                      # comment
            _s, i = cstr(i + 4)
        elif h in (0x46C8, 0x24D1, 0x76BA, 0xDD9A, 0x62AF):  # MODEL VERSION NUMBONES BONE# NUMOBJECTS
            i += 4
        elif h == 0xF099:                    # BONE index parent "name"
            _s, i = cstr(i + 12)
        elif h in (0x9383, 0x1C56) and mode != "faces":   # OFFSET / SCALE
            if h == 0x9383 and mode == "verts" and cur is not None:
                verts[cur] = struct.unpack_from("<3f", d, i + 4)
            i += 16
        elif h in (0xDCFD, 0xCCDC, 0xFCBF):  # bone X Y Z
            i += 8
        elif h == 0x950D:                    # NUMVERTS (16-bit)
            verts = [(0.0, 0.0, 0.0)] * U16.unpack_from(d, i + 2)[0]; mode = "verts"; i += 4
        elif h == 0x2AEC:                    # NUMVERTS32
            verts = [(0.0, 0.0, 0.0)] * I32.unpack_from(d, i + 4)[0]; mode = "verts"; i += 8
        elif h == 0x8F03:                    # VERT (16-bit)
            v = U16.unpack_from(d, i + 2)[0]; i += 4
            if mode == "verts":
                cur = v
            else:
                tris[-1][1].append(v)
        elif h == 0xB097:                    # VERT32
            v = I32.unpack_from(d, i + 4)[0]; i += 8
            if mode == "verts":
                cur = v
            else:
                tris[-1][1].append(v)
        elif h == 0xEA46:                    # BONES n
            i += 4
        elif h == 0xF1AB:                    # BONE weight
            i += 8
        elif h == 0xBE92:                    # NUMFACES
            mode = "faces"; i += 8
        elif h == 0x562F:                    # TRI obj(u8) mat(u8)
            tris.append([d[i + 3], [], []]); i += 4
        elif h == 0x6711:                    # TRI16 obj(u16) mat(u16)
            tris.append([U16.unpack_from(d, i + 6)[0], [], []]); i += 8
        elif h == 0x89EC:                    # NORMAL 3 x int16
            i += 8
        elif h == 0x6DD8:                    # COLOR
            i += 8
        elif h == 0x1AD4:                    # UV layers u v
            n = U16.unpack_from(d, i + 2)[0]
            if mode == "faces" and n:
                tris[-1][2].append(struct.unpack_from("<2f", d, i + 4))
            i += 4 + 8 * n
        elif h == 0x87D4:                    # OBJECT idx "name"
            _s, i = cstr(i + 4)
        elif h == 0xA1B2:                    # NUMMATERIALS
            i += 4
        elif h == 0xA700:                    # MATERIAL idx "name" "type" "image" + properties we skip
            idx = U16.unpack_from(d, i + 2)[0]
            name, j = cstr(i + 4)
            mats[idx] = name
            nxt = d.find(b"\x00\xa7" + U16.pack(idx + 1), j)
            if nxt < 0:
                break
            i = nxt
        else:
            raise ValueError("unknown XMODEL_BIN record 0x%04X at %d in %s" % (h, i, path))
    good = [(m, tuple(v), tuple(uv) if len(uv) == 3 else ((0, 0),) * 3) for m, v, uv in tris if len(v) == 3]
    res = {"verts": verts, "tris": good,
           "mats": {m: (mats.get(m, "mat%d" % m), assets.material_maps(mats.get(m, ""))[0]) for m in set(t[0] for t in good)}}
    res["extent"] = max(max(p[k] for p in verts) - min(p[k] for p in verts) for k in range(3)) if verts else 0
    return res


def angles_matrix(ang):
    p, y, r = (math.radians(a) for a in ang)
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    # R = Rz(yaw) * Ry(pitch) * Rx(roll); columns = forward, left, up (BO3 / Quake convention)
    return ((cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
            (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
            (-sp, cp * sr, cp * cr))


def xform(m, o, s, v):
    return (o[0] + s * (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2]),
            o[1] + s * (m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2]),
            o[2] + s * (m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2]))


def vec(s, default=(0.0, 0.0, 0.0)):
    try:
        v = [float(x) for x in s.split()]
        return tuple(v[:3]) if len(v) >= 3 else default
    except (AttributeError, ValueError):
        return default


# ---------------------------------------------------------------- OBJ writer
def safe(s):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s)


class ObjWriter:
    """Collects triangles grouped by object and material; writes OBJ + MTL and copies textures."""
    def __init__(self):
        self.groups = {}      # group -> list of (mat, [(xyz, uv, n)] * 3)
        self.materials = {}   # mtl name -> (color_png, normal_png)

    def add_poly(self, group, mat, pts, uvs, n):
        g = self.groups.setdefault(group, [])
        for k in range(1, len(pts) - 1):
            g.append((mat, ((pts[0], uvs[0]), (pts[k], uvs[k]), (pts[k + 1], uvs[k + 1])), n))

    def tri_count(self):
        return sum(len(v) for v in self.groups.values())

    def write(self, obj_path, tex_dir_name="textures", copy_textures=True, note=""):
        base = os.path.splitext(os.path.basename(obj_path))[0]
        odir = os.path.dirname(obj_path)
        tdir = os.path.join(odir, tex_dir_name)
        used = set()
        with open(obj_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("# %s\n# exported by tools/export_map_rooms.py from the BO3 Radiant source\n"
                    "# units: BO3 units, 1 unit = 1 inch; Z up; coordinates = Radiant world coordinates\n" % note)
            f.write("mtllib %s.mtl\n" % base)
            vi = 1
            for group in sorted(self.groups):
                f.write("o %s\n" % safe(group))
                last = None
                buf = []
                for mat, tri, n in sorted(self.groups[group], key=lambda t: t[0]):
                    if mat != last:
                        buf.append("usemtl %s\n" % safe(mat)); last = mat; used.add(mat)
                    for (p, uv) in tri:
                        buf.append("v %.4f %.4f %.4f\nvt %.5f %.5f\n" % (p[0], p[1], p[2], uv[0], uv[1]))
                    buf.append("vn %.4f %.4f %.4f\nf %d/%d/%d %d/%d/%d %d/%d/%d\n" % (
                        n[0], n[1], n[2], vi, vi, (vi + 2) // 3, vi + 1, vi + 1, (vi + 2) // 3, vi + 2, vi + 2, (vi + 2) // 3))
                    vi += 3
                f.write("".join(buf))
        copied = {}
        with open(os.path.join(odir, base + ".mtl"), "w", encoding="utf-8", newline="\n") as f:
            for mat in sorted(used):
                col, nrm = self.materials.get(mat, (None, None))
                f.write("newmtl %s\nKd 1.0 1.0 1.0\nKa 0 0 0\nKs 0.1 0.1 0.1\nd 1.0\nillum 2\n" % safe(mat))
                for key, png in (("map_Kd", col), ("map_Bump", nrm)):
                    if png:
                        name = os.path.splitext(os.path.basename(png))[0] + ".png"
                        f.write("%s %s/%s\n" % (key, tex_dir_name, name))
                        copied[name] = png
                if not col:
                    f.write("# no colour texture source for this material (stock BO3 or tool material)\n")
                f.write("\n")
        if copy_textures and copied:
            os.makedirs(tdir, exist_ok=True)
            for name, src in copied.items():
                dst = os.path.join(tdir, name)
                if os.path.exists(dst) and os.path.getsize(dst) > 0:
                    continue
                if src.lower().endswith(".png"):
                    shutil.copyfile(src, dst)
                else:
                    try:
                        from PIL import Image
                        Image.open(src).save(dst)
                    except Exception:
                        shutil.copyfile(src, os.path.join(tdir, os.path.basename(src)))
        return used, copied


# ---------------------------------------------------------------- rooms
def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default if default is not None else []


class Rooms:
    def __init__(self, rows, upper_z):
        self.rooms = []
        for r in rows:
            if not isinstance(r, dict) or "x0" not in r:
                continue
            lv = r.get("levels") or [r.get("level", 0)]
            base = (upper_z if min(lv) else 0) + r.get("floor_z", 0)
            top = (upper_z if max(lv) else 0) + r.get("floor_z", 0) + r.get("ceiling", 256)
            self.rooms.append(dict(r, z0=base, z1=top))

    def containing(self, p, pad=0.0, zpad=48.0):
        hits = [r for r in self.rooms if r["x0"] - pad <= p[0] <= r["x1"] + pad and r["y0"] - pad <= p[1] <= r["y1"] + pad]
        if len(hits) <= 1:
            return hits
        zh = [r for r in hits if r["z0"] - zpad <= p[2] <= r["z1"] + zpad]
        if zh:
            return zh
        return [min(hits, key=lambda r: min(abs(p[2] - r["z0"]), abs(p[2] - r["z1"])))]

    def best(self, p):
        h = self.containing(p)
        if h:
            # smallest box wins (a corridor inside a big hall)
            return min(h, key=lambda r: (r["x1"] - r["x0"]) * (r["y1"] - r["y0"]))
        return None


# ---------------------------------------------------------------- export one map
def played_map(cfg):
    """MUSTAFAR-PLAYED-231: the pinned played .map; fails closed if it is missing or changed."""
    import hashlib
    p = cfg["played_map"]
    if not os.path.isfile(p):
        raise SystemExit("played map missing: %s (backup: F:/Blackwing_Backups/holding/mustafar_played_map_230_20261207; or --mustafar-map branch)" % p)
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() != cfg["played_sha256"]:
        raise SystemExit("played map changed: %s is %s, pinned %s. Re-check it against the played ff before re-pinning."
                         % (p, h.hexdigest()[:8], cfg["played_sha256"][:8]))
    return p


def export_map(key, cfg, args, assets):
    t0 = time.time()
    src_root = args.source_root
    map_path = os.path.join(src_root, cfg["map"])
    if cfg.get("played_map") and getattr(args, "mustafar_map", "played") == "played":
        map_path = played_map(cfg)
    sheets = os.path.join(src_root, cfg["sheets"])
    out = os.path.join(args.out, key)
    os.makedirs(out, exist_ok=True)
    print("[%s] parsing %s" % (key, map_path), flush=True)
    ents = parse_map(map_path)
    settings = {r.get("id"): r.get("value") for r in load_json(os.path.join(sheets, "map_settings.json")) if isinstance(r, dict)}
    rooms = Rooms(load_json(os.path.join(sheets, "map_rooms.json")), settings.get("upper_floor_z", 512) or 512)
    doors_sheet = {d.get("open_flag"): d for d in load_json(os.path.join(sheets, "map_doors.json")) if isinstance(d, dict)}
    perks_sheet = load_json(os.path.join(sheets, "perks.json"))
    room_ids = [r["id"] for r in rooms.rooms]
    if args.rooms:
        wanted = [r for r in args.rooms if r in room_ids or r == "_outside"]
    else:
        wanted = room_ids + ["_outside"]
    # spawn_bay first, always
    wanted.sort(key=lambda r: (r != "spawn_bay", room_ids.index(r) if r in room_ids else 1e9))

    writers = {r: ObjWriter() for r in wanted}
    whole = ObjWriter()
    info = {r: {"entities": [], "models": [], "missing_models": set(), "brushes": 0} for r in wanted}
    stats = {"brushes": 0, "faces_kept": 0, "faces_tool": 0, "patches": 0, "models_placed": 0, "models_with_source": 0,
             "prefabs": [], "missing_models": {}}

    def rooms_for_bbox(lo, hi):
        c = tuple((lo[k] + hi[k]) / 2 for k in range(3))
        res = []
        for r in rooms.rooms:
            if r["id"] not in writers:
                continue
            # the brush centre inside the room box grown by 40 (walls are 16 thick on the room's edge)
            if r["x0"] - 40 <= c[0] <= r["x1"] + 40 and r["y0"] - 40 <= c[1] <= r["y1"] + 40 and \
               r["z0"] - 64 <= c[2] <= r["z1"] + 64:
                # and the brush really overlaps the room box in xy
                if lo[0] <= r["x1"] + 1 and hi[0] >= r["x0"] - 1 and lo[1] <= r["y1"] + 1 and hi[1] >= r["y0"] - 1:
                    res.append(r["id"])
        if not res:
            b = rooms.best(c)
            if b and b["id"] in writers:
                res = [b["id"]]
        return res or (["_outside"] if "_outside" in writers else [])

    def mat_name(m):
        if m not in whole.materials:
            whole.materials[m] = assets.material_maps(m)
        return m

    # ---- brushes
    for ei, e in enumerate(ents):
        cls = e["keys"].get("classname", "")
        stats["patches"] += e["patches"]
        if not e["brushes"] or SKIP_BRUSH_CLASSES.match(cls):
            continue
        tn = e["keys"].get("targetname", "")
        group = "world" if cls == "worldspawn" else "%s_%s_%d" % (cls, tn or "e", ei)
        for bi, b in enumerate(e["brushes"]):
            if all(TOOL_MATS.match(f[3]) for f in b):
                continue
            polys = brush_polys(b)
            if not polys:
                continue
            stats["brushes"] += 1
            allp = [p for poly in polys for p in poly[0]]
            lo = tuple(min(p[k] for p in allp) for k in range(3)); hi = tuple(max(p[k] for p in allp) for k in range(3))
            targets = rooms_for_bbox(lo, hi)
            for poly, n, mat, w, h, xo, yo, rot in polys:
                if TOOL_MATS.match(mat):
                    stats["faces_tool"] += 1
                    continue
                stats["faces_kept"] += 1
                m = mat_name(mat)
                uvs = [face_uv(p, n, w, h, xo, yo, rot) for p in poly]
                whole.add_poly(group, m, poly, uvs, n)
                for rid in targets:
                    writers[rid].add_poly(group, m, poly, uvs, n)
            for rid in targets:
                info[rid]["brushes"] += 1

    # ---- placed models
    models_dir = os.path.join(out, "models")
    exported_models = {}
    for ei, e in enumerate(ents):
        k = e["keys"]
        cls = k.get("classname", "")
        if cls != "misc_model" or "model" not in k:
            continue
        name = k["model"]
        org, ang = vec(k.get("origin", "")), vec(k.get("angles", ""))
        sc = float(k.get("modelscale", "1") or 1)
        stats["models_placed"] += 1
        path = assets.model_file(name)
        mdl = load_xmodel(path, assets) if path else None
        rec = {"model": name, "origin": org, "angles_pyr": ang, "scale": sc, "has_source": bool(mdl),
               "source_file": os.path.basename(path) if mdl else None}
        homes = [r["id"] for r in rooms.containing(org, pad=8)] or (["_outside"])
        homes = [h for h in homes if h in writers]
        if not mdl:
            stats["missing_models"][name] = stats["missing_models"].get(name, 0) + 1
            for h in homes:
                info[h]["models"].append(rec); info[h]["missing_models"].add(name)
            continue
        stats["models_with_source"] += 1
        if name not in exported_models:
            exported_models[name] = export_model_obj(name, mdl, models_dir, args)
        rec["model_obj"] = "../../models/%s.obj" % safe(name)
        mtx = angles_matrix(ang)
        big = mdl["extent"] * sc > BIG_MODEL
        group = "model_%s_%d" % (name, ei)
        for mi, (mname, png) in mdl["mats"].items():
            whole.materials.setdefault("mdl_" + mname, (png, None))
        wv = [xform(mtx, org, sc, v) for v in mdl["verts"]]
        for mi, vids, uvs in mdl["tris"]:
            try:
                pts = [wv[v] for v in vids]
            except IndexError:
                continue
            n = norm(cross(sub(pts[1], pts[0]), sub(pts[2], pts[0])))
            muv = [(u, 1.0 - v) for u, v in uvs]
            m = "mdl_" + mdl["mats"][mi][0]
            whole.add_poly(group, m, pts, muv, n)
            if big:
                c = tuple(sum(p[q] for p in pts) / 3 for q in range(3))
                r = rooms.best(c)
                tgt = [r["id"]] if r and r["id"] in writers else (["_outside"] if "_outside" in writers else [])
            else:
                tgt = homes
            for rid in tgt:
                writers[rid].add_poly(group, m, pts, muv, n)
        if big:
            rec["split_among_rooms"] = True
            for rid in writers:
                if writers[rid].groups.get(group):
                    info[rid]["models"].append(rec)
        else:
            for h in homes:
                info[h]["models"].append(rec)

    # ---- gameplay entities
    perk_lights = {}
    for e in ents:
        k = e["keys"]
        nm = k.get("name", "")
        if k.get("classname") == "light" and nm.startswith("perk_spot_light_"):
            perk_lights[nm[len("perk_spot_light_"):]] = vec(k.get("origin"))
    for ei, e in enumerate(ents):
        k = e["keys"]
        cls = k.get("classname", "")
        if cls in ("worldspawn", "misc_model") or cls.startswith("node_") or cls == "reflection_probe":
            continue
        org = vec(k.get("origin", ""), None) if "origin" in k else None
        bbox = None
        if org is None and e["brushes"]:
            pts = [f[i] for b in e["brushes"] for f in b for i in range(3)]
            lo = [min(p[q] for p in pts) for q in range(3)]; hi = [max(p[q] for p in pts) for q in range(3)]
            # the face points only bound the planes loosely; trust them for axis-aligned triggers (ours all are)
            bbox = (lo, hi); org = tuple((lo[q] + hi[q]) / 2 for q in range(3))
        if org is None:
            continue
        rec = {"classname": cls, "origin": [round(x, 2) for x in org]}
        if bbox:
            rec["bbox"] = [[round(x, 2) for x in bbox[0]], [round(x, 2) for x in bbox[1]]]
        for kk in ("targetname", "target", "script_noteworthy", "script_string", "script_flag", "zombie_weapon_upgrade",
                   "zombie_cost", "angles", "model", "name", "_color", "radius", "intensity", "def", "script_int",
                   "fov_outer", "fov_inner"):
            if kk in k:
                rec[kk] = k[kk]
        tn = k.get("targetname", "")
        if cls == "light":
            cat = "lights"
        elif tn in ("initial_spawn_points",):
            cat = "player_start_points"
        elif tn == "player_respawn_point" or cls == "info_player_start":
            cat = "player_respawn_points"
        elif tn.endswith("_spawners") or cls.startswith("actor_spawner") or tn == "exterior_goal":
            cat = "zombie_spawns"
        elif tn == "zombie_door" or tn == "zombie_debris":
            cat = "doors"
            d = doors_sheet.get(k.get("script_flag"))
            if d:
                rec["zone_a"], rec["zone_b"], rec["sheet_door_id"] = d.get("zone_a"), d.get("zone_b"), d.get("id")
        elif tn == "weapon_upgrade":
            cat = "wall_buys"
        elif tn == "treasure_chest_use" or "MagicBox" in cls:
            cat = "mystery_box"
        elif cls == "misc_prefab":
            cat = "prefabs"
            stats["prefabs"].append(k.get("model"))
        elif cls.startswith("zbarrier"):
            cat = "barricades"
        elif tn == "outbreak_ammo_crate":
            cat = "ammo_crates"
        elif cls.startswith("info_volume") or cls.startswith("volume_") or cls == "umbra_volume":
            cat = "volumes"
        elif cls == "script_brushmodel":
            cat = "door_brushes"
        else:
            cat = "other"
        rec["_cat"] = cat
        hs = [r["id"] for r in rooms.containing(org, pad=24)] if cat in ("doors", "door_brushes") else []
        if not hs:
            b = rooms.best(org)
            hs = [b["id"]] if b else ["_outside"]
        for h in hs:
            if h in info:
                info[h]["entities"].append(rec)
    # perks: the machine stands 36 units in front of (north of) its spot light; the sheet names the room
    perk_rows = {p.get("id"): p for p in perks_sheet if isinstance(p, dict)}
    for pid, lp in perk_lights.items():
        p = perk_rows.get(pid, {})
        pos = (p.get("machine_x", lp[0]), p.get("machine_y", lp[1] + 36), 0 if lp[2] < 300 else lp[2] - 104)
        b = rooms.best((pos[0], pos[1], lp[2] - 60))
        rid = b["id"] if b else "_outside"
        if rid in info:
            info[rid]["entities"].append({"_cat": "perk_machines", "perk": pid, "name": p.get("name", pid),
                                          "script_name": p.get("script_name"), "machine_model": p.get("machine_model"),
                                          "origin": [pos[0], pos[1], round(lp[2] - 104, 2)],
                                          "note": "machine position from perks.json machine_x/y, else the perk spot light + 36 y"})

    # ---- write rooms
    summary = {"map": cfg["title"], "source": cfg["map"], "units": "BO3 units, 1 unit = 1 inch", "up_axis": "Z",
               "rooms": {}, "stats": None}
    room_by_id = {r["id"]: r for r in rooms.rooms}
    for rid in wanted:
        w = writers[rid]
        rdir = os.path.join(out, "rooms", rid)
        if not w.groups and not info[rid]["entities"]:
            continue
        os.makedirs(rdir, exist_ok=True)
        w.materials = whole.materials
        w.write(os.path.join(rdir, rid + ".obj"), copy_textures=not args.no_textures, note="%s - room %s" % (cfg["title"], rid))
        r = room_by_id.get(rid, {})
        cats = {}
        for ent in info[rid]["entities"]:
            ent = dict(ent); c = ent.pop("_cat"); cats.setdefault(c, []).append(ent)
        doors = cats.get("doors", [])
        rj = {
            "room": rid, "map": cfg["title"], "display_name": r.get("display_name"), "zone": r.get("zone"),
            "sector": r.get("sector"),
            "bounds": {"x0": r.get("x0"), "y0": r.get("y0"), "x1": r.get("x1"), "y1": r.get("y1"),
                       "floor_z": r.get("z0"), "ceiling_z": r.get("z1")} if r else None,
            "open_sky": r.get("open_sky"), "sheet_row": r or None,
            "units": "BO3 units (1 unit = 1 inch), Z up, Radiant world coordinates",
            "connections": sorted({z for d in doors for z in (d.get("zone_a"), d.get("zone_b")) if z and z != r.get("zone")}),
            "brush_count": info[rid]["brushes"], "triangles": w.tri_count(),
            "models": info[rid]["models"], "models_without_source": sorted(info[rid]["missing_models"]),
        }
        for c in ("doors", "door_brushes", "player_start_points", "player_respawn_points", "zombie_spawns", "perk_machines",
                  "wall_buys", "mystery_box", "barricades", "ammo_crates", "prefabs", "lights", "volumes", "other"):
            rj[c] = cats.get(c, [])
        with open(os.path.join(rdir, "room.json"), "w", encoding="utf-8") as f:
            json.dump(rj, f, indent=1, default=list)
        size = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _d, fns in os.walk(rdir) for fn in fns)
        summary["rooms"][rid] = {"triangles": w.tri_count(), "bytes": size, "zone": r.get("zone"),
                                 "display_name": r.get("display_name")}
        if rid == "spawn_bay" or rid in (args.preview or []):
            try:
                render_previews(w, rdir, rid)
            except Exception as ex:  # a preview is a convenience
                print("  preview failed:", ex)
        print("  [%s] room %-28s %7d tris %8.1f MB  (%.0fs)" % (key, rid, w.tri_count(), size / 1e6, time.time() - t0), flush=True)
        writers[rid] = None  # free

    if not args.rooms:
        wdir = os.path.join(out, "whole_map")
        os.makedirs(wdir, exist_ok=True)
        whole.write(os.path.join(wdir, key + ".obj"), copy_textures=not args.no_textures, note="%s - whole map" % cfg["title"])
        try:
            render_previews(whole, wdir, key, size=1400)
        except Exception as ex:
            print("  whole preview failed:", ex)
    stats["prefabs"] = sorted(set(p for p in stats["prefabs"] if p))
    summary["stats"] = stats
    summary["models_exported"] = sorted(exported_models)
    with open(os.path.join(out, "map_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    print("[%s] done in %.0fs: %s" % (key, time.time() - t0, {k: v for k, v in stats.items() if not isinstance(v, (list, dict))}))
    return summary


def export_model_obj(name, mdl, models_dir, args):
    os.makedirs(models_dir, exist_ok=True)
    w = ObjWriter()
    for mi, (mname, png) in mdl["mats"].items():
        w.materials["mdl_" + mname] = (png, None)
    v = mdl["verts"]
    for mi, vids, uvs in mdl["tris"]:
        try:
            pts = [v[i] for i in vids]
        except IndexError:
            continue
        w.add_poly("model", "mdl_" + mdl["mats"][mi][0], pts, [(a, 1.0 - b) for a, b in uvs],
                   norm(cross(sub(pts[1], pts[0]), sub(pts[2], pts[0]))))
    w.write(os.path.join(models_dir, safe(name) + ".obj"), copy_textures=not args.no_textures,
            note="xmodel %s in model space (X forward, Y left, Z up)" % name)
    return True


# ---------------------------------------------------------------- previews (PIL, painter's algorithm)
_tex_colour = {}


def tex_colour(png):
    if png in _tex_colour:
        return _tex_colour[png]
    c = (150, 150, 160)
    if png:
        try:
            from PIL import Image
            im = Image.open(png).convert("RGB"); im.thumbnail((16, 16))
            px = list(im.getdata()); c = tuple(sum(p[i] for p in px) // len(px) for i in range(3))
        except Exception:
            pass
    _tex_colour[png] = c
    return c


def render_previews(w, odir, name, size=1000):
    from PIL import Image, ImageDraw
    tris = [(mat, [p for p, _uv in tri], n) for g in w.groups.values() for mat, tri, n in g]
    if not tris:
        return
    xs = [p[0] for _m, t, _n in tris for p in t]; ys = [p[1] for _m, t, _n in tris for p in t]; zs = [p[2] for _m, t, _n in tris for p in t]
    light = norm((0.4, -0.3, 0.85))
    def shade(mat, n):
        c = tex_colour(w.materials.get(mat, (None, None))[0])
        k = 0.35 + 0.65 * abs(dot(n, light))
        return tuple(int(min(255, (45 + 0.85 * ch) * k)) for ch in c)   # lifted so dark materials still read
    # top-down, ceilings removed (faces pointing down drawn first, then lowest-to-highest)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    sc = (size - 40) / max(x1 - x0, y1 - y0, 1)
    zcut = sorted(zs)[int(len(zs) * 0.98)] - 24
    im = Image.new("RGB", (size, size), (20, 22, 28)); dr = ImageDraw.Draw(im)
    for mat, t, n in sorted(tris, key=lambda q: max(p[2] for p in q[1])):
        if min(p[2] for p in t) > zcut or n[2] < -0.5:
            continue
        dr.polygon([(20 + (p[0] - x0) * sc, size - 20 - (p[1] - y0) * sc) for p in t], fill=shade(mat, n))
    dr.text((10, 10), "%s top-down, ceiling cut at z>%.0f, %.0f x %.0f units" % (name, zcut, x1 - x0, y1 - y0), fill=(255, 255, 255))
    im.save(os.path.join(odir, "preview_top.png"))
    # perspective from the south-west, above, looking at the centre
    c = ((x0 + x1) / 2, (y0 + y1) / 2, (min(zs) + max(zs)) / 2)
    R = max(x1 - x0, y1 - y0, 256)
    eye = (c[0] - 0.75 * R, c[1] - 1.0 * R, c[2] + 0.85 * R)
    ex, ey = norm((eye[0] - c[0], eye[1] - c[1], 0))[:2]
    fwd = norm(sub(c, eye)); right = norm(cross(fwd, (0, 0, 1))); up = cross(right, fwd)
    f = size * 0.9
    im = Image.new("RGB", (size, size), (20, 22, 28)); dr = ImageDraw.Draw(im)
    proj = []
    for mat, t, n in tris:
        if min(p[2] for p in t) > zcut:
            continue
        if abs(n[2]) < 0.5:   # drop the near walls so we look into the room
            cc = tuple(sum(p[q] for p in t) / 3 for q in range(3))
            if (cc[0] - c[0]) * ex + (cc[1] - c[1]) * ey > 0.3 * R and cc[2] > min(zs) + 8:
                continue
        pts, depth = [], 0
        for p in t:
            d = sub(p, eye); zc = dot(d, fwd)
            if zc < 1:
                break
            pts.append((size / 2 + f * dot(d, right) / zc, size / 2 - f * dot(d, up) / zc)); depth += zc
        else:
            proj.append((depth, pts, shade(mat, n)))
    for _d, pts, col in sorted(proj, key=lambda q: -q[0]):
        dr.polygon(pts, fill=col)
    dr.text((10, 10), "%s perspective from SW, ceiling removed" % name, fill=(255, 255, 255))
    im.save(os.path.join(odir, "preview_persp.png"))


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=r"D:\zm_bo7_map_export")
    ap.add_argument("--maps", default="blackwing,mustafar,harvest")
    ap.add_argument("--rooms", default="", help="comma list; default all rooms (+ _outside) and the whole-map OBJ")
    ap.add_argument("--preview", default="", help="extra rooms to render previews for")
    ap.add_argument("--source-root", default=ROOT, help="where map_source/ and the sheets are (default: this checkout)")
    ap.add_argument("--assets-root", action="append", default=None,
                    help="where texture_assets/, model_export/, source_data/ are; repeatable (default: this checkout + main)")
    ap.add_argument("--bo3-tools", default=BO3_TOOLS,
                    help="the BO3 mod tools install, read only, for the community/stock models (XMODEL_BIN) and their "
                         "textures; '' to skip")
    ap.add_argument("--no-textures", action="store_true")
    ap.add_argument("--mustafar-map", choices=("played", "branch"), default="played",
                    help="MUSTAFAR-PLAYED-231: played = the pinned Mod Tools .map (default); branch = this checkout's copy")
    args = ap.parse_args()
    args.rooms = [r for r in args.rooms.split(",") if r]
    args.preview = [r for r in args.preview.split(",") if r]
    roots = args.assets_root or [ROOT, MAIN_CHECKOUT]
    roots = [r for r in dict.fromkeys(roots) if os.path.isdir(r)]
    tools = [args.bo3_tools] if args.bo3_tools and os.path.isdir(args.bo3_tools) else []
    print("indexing assets in", roots, tools, flush=True)
    assets = Assets(roots, tools, cache_dir=os.path.join(args.out, "_cache"))
    print("  %d materials, %d xmodels in GDTs, %d images, %d xmodel_export files" % (
        len(assets.mats), len(assets.xmodels), len(assets.png), len(assets.xexp)), flush=True)
    for key in args.maps.split(","):
        export_map(key, MAPS[key], args, assets)


if __name__ == "__main__":
    main()
