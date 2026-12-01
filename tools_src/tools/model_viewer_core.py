r"""model_viewer_core.py - OFFLINE loader / checker / software renderer for our converted models (Model Viewer).

Reads, never writes model data:
  * bw_model folders made by model_convert.py (mesh.json + lod<N>.bin + material.json + collision.json + textures)
  * "blackwing.model-folder/1" folders (model.json + .glb + colour PNGs, e.g. AbacusAI's staged bw_barrel)
  * plain .obj files (source rooms of a visual bundle, used for the side-by-side view)

It never touches BO7, Kronos, fastfiles or the Workshop; it only reads files and renders PIL images in memory.
Screenshots are written only where the caller asks.

Module:
  find_models(path)              -> [model folder, ...]      (a model folder, a bw_models dir, a bundle or any parent)
  load_model(folder)             -> Model
  load_obj(path, pivot=None)     -> Model (one LOD)
  source_obj_for(model)          -> path or None             (visual bundle rooms\<room>\<room>.obj)
  run_checks(model)              -> {"result": bool, "ok": [...], "bad": [...], "warn": [...], "info": [...]}
                                    (model_bundle_check.check_model + decoded geometry + LOD totals vs surface
                                     sums + view byte sizes + UV collapse, same rule as check_model_lod_uv.py)
  verdict(rep)                   -> (passed, "PASS - ..." / "FAIL - ...")
  lod_drop(model, lod)           -> (percent of LOD0 tris, tris dropped) or None
  Camera / render(model, cam, W, H, ...) -> PIL.Image
CLI:
  py -3.12 model_viewer_core.py check <path> [<path> ...] [--quiet]   headless checks
      exit 0 = PASS (no bad problems; warnings allowed), 1 = FAIL (a model is bad), 2 = no model found
"""
import hashlib
import io
import json
import math
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

GLB_TO_INCH = 1.0 / 0.0254


# ------------------------------------------------------------------------------------------------ model data
class Surface:
    __slots__ = ("material", "pos", "uv", "idx", "uv_flip", "has_uv")

    def __init__(self, material, pos, uv, idx, uv_flip=True):
        self.material = material
        self.has_uv = uv is not None
        self.pos = np.asarray(pos, dtype=np.float64).reshape(-1, 3)
        self.uv = np.asarray(uv, dtype=np.float64).reshape(-1, 2) if uv is not None else np.zeros((len(self.pos), 2))
        self.idx = np.asarray(idx, dtype=np.int64).reshape(-1, 3)
        self.uv_flip = uv_flip          # True: OBJ convention (v = 0 at the bottom of the image)


class Model:
    def __init__(self, kind, folder, name):
        self.kind = kind                # "bw_model" | "model_folder" | "obj"
        self.folder = folder
        self.name = name
        self.room = None
        self.lods = []                  # [[Surface, ...], ...]
        self.lod_info = []              # [{"tris": n, "verts": n}, ...]
        self.materials = {}             # name -> {"png": path or None}
        self.boxes = []                 # [[x0 y0 z0 x1 y1 z1], ...]
        self.pivot = [0.0, 0.0, 0.0]
        self.errors = []                # load problems (shown in the checks)
        self.meta = {}

    def bounds(self, lod=0):
        ps = [s.pos for s in (self.lods[lod] if lod < len(self.lods) else []) if len(s.pos)]
        if not ps:
            return None
        P = np.vstack(ps)
        return P.min(axis=0).tolist(), P.max(axis=0).tolist()

    def tris(self, lod=0):
        return sum(len(s.idx) for s in self.lods[lod]) if lod < len(self.lods) else 0


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------------------------------------ discovery
def is_model_folder(p):
    return os.path.isdir(p) and (os.path.isfile(os.path.join(p, "mesh.json")) or os.path.isfile(os.path.join(p, "model.json")))


def find_models(path, depth=4):
    """-> sorted list of model folders under path (path itself if it is one)"""
    path = os.path.abspath(path)
    if os.path.isfile(path):
        path = os.path.dirname(path)
    if is_model_folder(path):
        return [path]
    out = []
    # a bundle with bw_models: list in index.json order
    for cand in (path, os.path.join(path, "bw_models")):
        ip = os.path.join(cand, "index.json")
        if os.path.isfile(ip):
            try:
                rows = _load_json(ip).get("models") or []
                for r in rows:
                    d = os.path.join(cand, str(r.get("room")))
                    if is_model_folder(d):
                        out.append(d)
            except (OSError, ValueError):
                pass
            if out:
                return out

    def walk(d, lvl):
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        for n in names:
            sub = os.path.join(d, n)
            if not os.path.isdir(sub) or n in ("textures", "node_modules", ".git"):
                continue
            if is_model_folder(sub):
                out.append(sub)
            elif lvl < depth:
                walk(sub, lvl + 1)
    walk(path, 1)
    return out


# ------------------------------------------------------------------------------------------------ bw_model
_DT = {"f32": np.float32, "u16": np.uint16, "u32": np.uint32}


def _decode_lod(mdir, lod, errors, li):
    bn = lod.get("buffer") or "lod%d.bin" % li
    bp = os.path.join(mdir, bn)
    try:
        with open(bp, "rb") as f:
            buf = f.read()
    except OSError as e:
        errors.append("LOD%d: cannot read %s (%s)" % (li, bn, e))
        return []
    surf_rows = lod.get("surfaces") or []
    attrs = {}
    for v in lod.get("views") or []:
        attrs.setdefault(v.get("surface"), {})[v.get("attr")] = v
    out = []
    for si, srow in enumerate(surf_rows):
        a = attrs.get(si) or {}
        try:
            def get(name, comps):
                v = a[name]
                dt = _DT[v.get("type", "f32")]
                end = v["offset"] + v["bytes"]
                if end > len(buf):
                    raise ValueError("view %s runs past the end of %s" % (name, bn))
                arr = np.frombuffer(buf, dtype=dt, count=v["bytes"] // np.dtype(dt).itemsize, offset=v["offset"])
                return arr.reshape(-1, comps) if comps > 1 else arr
            if a:
                pos = get("position", 3)
                uv = get("uv0", 2)
                idx = get("index", 1)
            else:      # no view table: walk the layout model_convert writes
                raise KeyError("no views")
        except (KeyError, ValueError) as e:
            errors.append("LOD%d surface %d: cannot decode (%s)" % (li, si, e))
            continue
        if len(idx) % 3:
            errors.append("LOD%d surface %d: index count %d is not a multiple of 3" % (li, si, len(idx)))
            idx = idx[:len(idx) - len(idx) % 3]
        out.append(Surface(srow.get("material"), pos.astype(np.float64), uv.astype(np.float64),
                           idx.astype(np.int64).reshape(-1, 3), uv_flip=True))
    return out


def _load_bw_model(mdir):
    mesh = _load_json(os.path.join(mdir, "mesh.json"))
    m = Model("bw_model", mdir, mesh.get("name") or os.path.basename(mdir))
    m.room = mesh.get("room") or os.path.basename(mdir)
    m.meta["mesh"] = mesh
    m.pivot = list(mesh.get("pivot_world_bo7") or [0, 0, 0])
    root = os.path.dirname(mdir)          # bw_models dir; material png paths are relative to it
    try:
        mat = _load_json(os.path.join(mdir, "material.json"))
        for r in mat.get("materials") or []:
            col = ((r.get("textures") or {}).get("colour") or {}).get("png")
            m.materials[r.get("name")] = {"png": os.path.normpath(os.path.join(root, col)) if col else None}
    except (OSError, ValueError) as e:
        m.errors.append("material.json: %s" % e)
    try:
        col = _load_json(os.path.join(mdir, "collision.json"))
        m.boxes = [b for b in (col.get("data") or []) if isinstance(b, list) and len(b) == 6]
    except (OSError, ValueError) as e:
        m.errors.append("collision.json: %s" % e)
    for li, lod in enumerate(mesh.get("lods") or []):
        surfs = _decode_lod(mdir, lod, m.errors, li)
        m.lods.append(surfs)
        m.lod_info.append({"tris": int(lod.get("tris") or sum(len(s.idx) for s in surfs)),
                           "verts": int(lod.get("verts") or sum(len(s.pos) for s in surfs))})
        for s in surfs:
            m.materials.setdefault(s.material, {"png": None})
    return m


# ------------------------------------------------------------------------------------------------ glb / model folder
_GL_DT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_GL_N = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(data):
    """-> (gltf json, bin chunk bytes)"""
    if data[:4] != b"glTF":
        raise ValueError("not a GLB file")
    off, js, binc = 12, None, b""
    while off + 8 <= len(data):
        ln, typ = struct.unpack_from("<II", data, off)
        chunk = data[off + 8:off + 8 + ln]
        if typ == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif typ == 0x004E4942:
            binc = chunk
        off += 8 + ln
    if js is None:
        raise ValueError("GLB has no JSON chunk")
    return js, binc


def _accessor(g, binc, ai):
    a = g["accessors"][ai]
    dt = np.dtype(_GL_DT[a["componentType"]])
    n = _GL_N[a["type"]]
    cnt = a["count"]
    if "bufferView" not in a:
        return np.zeros((cnt, n), dtype=dt)
    bv = g["bufferViews"][a["bufferView"]]
    base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride") or dt.itemsize * n
    if stride == dt.itemsize * n:
        arr = np.frombuffer(binc, dtype=dt, count=cnt * n, offset=base).reshape(cnt, n)
    else:
        rows = [np.frombuffer(binc, dtype=dt, count=n, offset=base + i * stride) for i in range(cnt)]
        arr = np.array(rows).reshape(cnt, n)
    return arr


def _node_matrix(nd):
    if "matrix" in nd:
        return np.array(nd["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4)
    s = nd.get("scale", [1, 1, 1])
    x, y, z, w = nd.get("rotation", [0, 0, 0, 1])
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M[:3, :3] = R * np.array(s)[None, :]
    M[:3, 3] = nd.get("translation", [0, 0, 0])
    return M


def glb_surfaces(path, errors=None):
    """-> [(material index, pos inches z-up, uv (glTF, v=0 top), idx)], gltf, bin"""
    with open(path, "rb") as f:
        data = f.read()
    g, binc = read_glb(data)
    nodes = g.get("nodes") or []
    mesh_mats = {}
    for nd in nodes:          # top-level transforms only (our exports have flat node lists)
        if "mesh" in nd:
            mesh_mats.setdefault(nd["mesh"], _node_matrix(nd))
    out = []
    for mi, mesh in enumerate(g.get("meshes") or []):
        M = mesh_mats.get(mi, np.eye(4))
        for prim in mesh.get("primitives") or []:
            if prim.get("mode", 4) != 4:
                continue
            at = prim.get("attributes") or {}
            if "POSITION" not in at:
                continue
            p = _accessor(g, binc, at["POSITION"]).astype(np.float64)
            p = p @ M[:3, :3].T + M[:3, 3]
            uv = _accessor(g, binc, at["TEXCOORD_0"]).astype(np.float64) if "TEXCOORD_0" in at else None
            if "indices" in prim:
                idx = _accessor(g, binc, prim["indices"]).reshape(-1).astype(np.int64)
            else:
                idx = np.arange(len(p), dtype=np.int64)
            if len(idx) % 3 and errors is not None:
                errors.append("primitive index count %d not a multiple of 3" % len(idx))
            idx = idx[:len(idx) - len(idx) % 3].reshape(-1, 3)
            # glTF y-up metres -> BO inches z-up: (x, -z, y) / 0.0254
            pz = np.stack([p[:, 0], -p[:, 2], p[:, 1]], axis=1) * GLB_TO_INCH
            out.append((prim.get("material"), pz, uv, idx))
    return out, g, binc


def _load_model_folder(mdir):
    man = _load_json(os.path.join(mdir, "model.json"))
    m = Model("model_folder", mdir, man.get("name") or os.path.basename(mdir))
    m.room = m.name
    m.meta["model"] = man
    mats = man.get("materials") or {}
    for name, md in mats.items():
        f = ((md or {}).get("colour") or {}).get("file")
        m.materials[name] = {"png": os.path.join(mdir, f) if f else None}
    binds = man.get("surface_materials") or {}
    for li, lod in enumerate(man.get("lods") or []):
        fp = os.path.join(mdir, lod.get("file") or "")
        surfs = []
        try:
            prims, g, binc = glb_surfaces(fp, m.errors)
            gmats = g.get("materials") or []
            for pi, (gm, pos, uv, idx) in enumerate(prims):
                name = binds.get("primitive_%d" % pi)
                if not name:
                    name = gmats[gm].get("name") if gm is not None and gm < len(gmats) else "primitive_%d" % pi
                if name not in m.materials:
                    m.materials[name] = {"png": None}
                    # embedded base colour as a fallback
                    try:
                        mt = gmats[gm]
                        ti = mt["pbrMetallicRoughness"]["baseColorTexture"]["index"]
                        img = g["images"][g["textures"][ti]["source"]]
                        bv = g["bufferViews"][img["bufferView"]]
                        o = bv.get("byteOffset", 0)
                        m.materials[name]["image"] = Image.open(io.BytesIO(binc[o:o + bv["byteLength"]])).convert("RGB")
                    except (KeyError, IndexError, TypeError, OSError):
                        pass
                surfs.append(Surface(name, pos, uv, idx, uv_flip=False))
        except (OSError, ValueError, KeyError) as e:
            m.errors.append("LOD%d %s: %s" % (li, lod.get("file"), e))
        m.lods.append(surfs)
        m.lod_info.append({"tris": sum(len(s.idx) for s in surfs), "verts": sum(len(s.pos) for s in surfs)})
    return m


def load_obj(path, pivot=None, name=None):
    """an OBJ (e.g. the visual bundle source room) as a one-LOD Model; pivot is subtracted from positions"""
    from model_convert import read_room_obj
    V, T, _N, surf = read_room_obj(path)
    m = Model("obj", os.path.dirname(path), name or os.path.splitext(os.path.basename(path))[0])
    piv = np.array(pivot if pivot is not None else [0, 0, 0], dtype=np.float64)
    surfs = []
    for mname, tris in surf.items():
        c = np.array(tris, dtype=np.int64).reshape(-1, 3)
        pos = V[c[:, 0]] - piv
        uv = T[np.clip(c[:, 1], 0, None)] if len(T) else np.zeros((len(c), 2))
        if len(T):
            uv = np.where((c[:, 1] >= 0)[:, None], uv, 0.0)
        surfs.append(Surface(mname, pos, uv, np.arange(len(c)).reshape(-1, 3)))
        m.materials.setdefault(mname, {"png": None})
    m.lods = [surfs]
    m.lod_info = [{"tris": sum(len(s.idx) for s in surfs), "verts": len(V)}]
    return m


def load_model(folder):
    folder = os.path.abspath(folder)
    if os.path.isfile(os.path.join(folder, "mesh.json")):
        return _load_bw_model(folder)
    if os.path.isfile(os.path.join(folder, "model.json")):
        return _load_model_folder(folder)
    if folder.lower().endswith(".obj") and os.path.isfile(folder):
        return load_obj(folder)
    raise ValueError("not a model folder (no mesh.json / model.json): %s" % folder)


def source_obj_for(model):
    """visual bundle source OBJ of a bw_model room (bundle\\rooms\\<room>\\<room>.obj via manifest.json)"""
    if model.kind != "bw_model":
        return None
    bundle = os.path.dirname(os.path.dirname(model.folder))
    man = os.path.join(bundle, "manifest.json")
    if os.path.isfile(man):
        try:
            for r in _load_json(man).get("rooms") or []:
                if r.get("room") == model.room:
                    p = os.path.join(bundle, (r.get("mesh") or {}).get("file") or "")
                    if os.path.isfile(p):
                        return p
        except (OSError, ValueError):
            pass
    p = os.path.join(bundle, "rooms", model.room, model.room + ".obj")
    return p if os.path.isfile(p) else None


# ------------------------------------------------------------------------------------------------ checks
def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _geometry_checks(model, rep):
    for li, surfs in enumerate(model.lods):
        degen = 0
        for si, s in enumerate(surfs):
            if len(s.idx) and (s.idx.min() < 0 or s.idx.max() >= len(s.pos)):
                rep["bad"].append("LOD%d surface %d (%s): index out of range (max %d, %d verts)" % (
                    li, si, s.material, int(s.idx.max()), len(s.pos)))
                continue
            if not np.isfinite(s.pos).all():
                rep["bad"].append("LOD%d surface %d (%s): non-finite positions" % (li, si, s.material))
                continue
            if len(s.idx):
                t = s.pos[s.idx]
                a = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
                degen += int((a < 1e-6).sum())
        if degen:
            rep["warn"].append("LOD%d: %d zero-area triangle(s)" % (li, degen))
        info = model.lod_info[li] if li < len(model.lod_info) else {}
        got = sum(len(s.idx) for s in surfs)
        if info.get("tris") not in (None, got):
            rep["bad"].append("LOD%d: mesh.json says %s tris, decoded %d" % (li, info.get("tris"), got))
    if len(model.lods) > 1:
        t = [model.tris(i) for i in range(len(model.lods))]
        if any(t[i + 1] > t[i] for i in range(len(t) - 1)):
            rep["warn"].append("LOD triangle counts do not go down: %s" % t)


# UV collapse: the same rule as check_model_lod_uv.py (3D area > 1e-6 sq in with UV area < 1e-10, or non-finite UVs)
UV_AREA3_MIN = 1e-6
UV_AREA2_MAX = 1e-10


def uv_collapse_counts(s):
    """-> (collapsed UV triangles, non-finite UV vertices) of one Surface; (0, 0) when it has no UVs"""
    if not s.has_uv or not len(s.uv):
        return 0, 0
    bad = int(np.count_nonzero(~np.isfinite(s.uv).all(axis=1)))
    if not len(s.idx) or s.idx.min() < 0 or s.idx.max() >= min(len(s.pos), len(s.uv)):
        return 0, bad                   # out-of-range indices are reported by the geometry check
    xyz, tex = s.pos[s.idx], s.uv[s.idx]
    area3 = np.linalg.norm(np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]), axis=1) / 2
    ab, ac = tex[:, 1] - tex[:, 0], tex[:, 2] - tex[:, 0]
    with np.errstate(invalid="ignore", over="ignore"):
        area2 = np.abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]) / 2
        flat = int(np.count_nonzero((area3 > UV_AREA3_MIN) & (area2 < UV_AREA2_MAX)))
    return flat, bad


def uv_collapse_problems(model):
    """-> warning strings, one per surface with collapsed or non-finite UVs (every LOD)"""
    out = []
    for li, surfs in enumerate(model.lods):
        for si, s in enumerate(surfs):
            flat, bad = uv_collapse_counts(s)
            if flat or bad:
                out.append("LOD%d surface %d (%s): %d collapsed UV triangle(s), %d non-finite UV vertex(es) "
                           "(UV-collapse check)" % (li, si, s.material, flat, bad))
    return out


_VIEW_BYTES = {"position": 12, "normal": 12, "tangent": 16, "uv0": 8}


def mesh_json_problems(mesh):
    """bw_model mesh.json cross-checks model_bundle_check does not do -> bad strings:
    each LOD's tris / verts must equal the sum of its surfaces, and every view's byte length must match its
    surface (position/normal 12, tangent 16, uv0 8 bytes per vertex; index 3 x 2 or 4 bytes per triangle)."""
    out = []
    for li, lod in enumerate(mesh.get("lods") or []):
        surfs = lod.get("surfaces") or []
        for key in ("tris", "verts"):
            total = sum(int(s.get(key) or 0) for s in surfs)
            if int(lod.get(key) or 0) != total:
                out.append("LOD%d %s in mesh.json is %s, sum of its surfaces is %d" % (li, key, lod.get(key), total))
        views = {}
        for v in lod.get("views") or []:
            if isinstance(v, dict) and isinstance(v.get("surface"), int):
                views.setdefault(v["surface"], {})[v.get("attr")] = v
        for si, s in enumerate(surfs):
            nv, nt = int(s.get("verts") or 0), int(s.get("tris") or 0)
            want = {a: nv * b for a, b in _VIEW_BYTES.items()}
            want["index"] = nt * 3 * (4 if s.get("index_type") == "u32" else 2)
            for attr, nbytes in want.items():
                v = views.get(si, {}).get(attr)
                if v is not None and int(v.get("bytes") or 0) != nbytes:
                    out.append("LOD%d surface %d (%s): %s view is %s bytes, expected %d" % (
                        li, si, s.get("material"), attr, v.get("bytes"), nbytes))
    return out


def lod_drop(model, lod):
    """-> (percent of LOD0 triangles kept, triangles dropped) for lod > 0, else None"""
    if lod <= 0 or lod >= len(model.lod_info) or not model.lod_info:
        return None
    t0, t = model.lod_info[0].get("tris") or 0, model.lod_info[lod].get("tris") or 0
    if not t0:
        return None
    return 100.0 * t / t0, t0 - t


def verdict(rep):
    """-> (passed, one-line summary). PASS = no bad problems (warnings are allowed, like model_bundle_check)."""
    if not rep:
        return False, "FAIL - no check report"
    nb, nw = len(rep.get("bad") or []), len(rep.get("warn") or [])
    if nb:
        return False, "FAIL - %d bad problem(s), %d warning(s)" % (nb, nw)
    return True, "PASS - 0 bad, %d warning(s)" % nw


def run_checks(model):
    """-> {"result": bool, "ok": [...], "bad": [...], "warn": [...], "info": [...]}"""
    rep = {"ok": [], "warn": [], "bad": [], "info": []}
    for e in model.errors:
        rep["bad"].append("load: " + e)
    if model.kind == "bw_model":
        import model_bundle_check as mbc
        root = os.path.dirname(model.folder)
        room = os.path.basename(model.folder)
        row = None
        ip = os.path.join(root, "index.json")
        if os.path.isfile(ip):
            try:
                for r in _load_json(ip).get("models") or []:
                    if r.get("room") == room:
                        row = r
                        break
            except (OSError, ValueError) as e:
                rep["warn"].append("index.json unreadable: %s" % e)
            if row is None:
                rep["warn"].append("model not listed in %s" % ip)
        else:
            rep["info"].append("no index.json next to the model; checked against mesh.json only")
        if row is None:
            mesh = model.meta.get("mesh") or {}
            row = {"model": mesh.get("name") or model.name, "room": room, "collision_boxes": len(model.boxes),
                   "lods": [(l.get("tris"), l.get("verts")) for l in mesh.get("lods") or []]}
        sub = {"ok": [], "warn": [], "bad": [], "info": []}
        mbc.check_model(row.get("model") or model.name, room, model.folder, root, row, sub)
        for k in ("warn", "bad", "info"):
            rep[k].extend(sub[k])
        rep["ok"].extend(sub["ok"])
        rep["bad"].extend(mesh_json_problems(model.meta.get("mesh") or {}))
    elif model.kind == "model_folder":
        man = model.meta.get("model") or {}
        if man.get("schema") != "blackwing.model-folder/1":
            rep["bad"].append("model.json schema %r, expected 'blackwing.model-folder/1'" % man.get("schema"))
        lods = man.get("lods") or []
        if not lods:
            rep["bad"].append("model.json has no lods")
        for li, lod in enumerate(lods):
            fp = os.path.join(model.folder, lod.get("file") or "")
            if not os.path.isfile(fp):
                rep["bad"].append("LOD%d file missing: %s" % (li, lod.get("file")))
            elif lod.get("sha256") and _sha(fp) != lod["sha256"]:
                rep["bad"].append("LOD%d %s sha256 does not match model.json" % (li, lod.get("file")))
        for name, md in (man.get("materials") or {}).items():
            c = (md or {}).get("colour") or {}
            fp = os.path.join(model.folder, c.get("file") or "")
            if not c.get("file"):
                rep["warn"].append("material %s has no colour texture" % name)
            elif not os.path.isfile(fp):
                rep["bad"].append("material %s colour missing: %s" % (name, c.get("file")))
            elif c.get("sha256") and _sha(fp) != c["sha256"]:
                rep["bad"].append("material %s colour sha256 does not match" % name)
            for ch in ("normal", "roughness", "nog"):
                if ch not in (md or {}):
                    rep["info"].append("material %s: no %s channel" % (name, ch))
        binds = man.get("surface_materials") or {}
        used = set(binds.values())
        for name in man.get("materials") or {}:
            if name not in used:
                rep["warn"].append("material %s is not bound to a surface" % name)
        for k, v in binds.items():
            if v not in (man.get("materials") or {}):
                rep["bad"].append("%s bound to unknown material %s" % (k, v))
        if model.lods and len(model.lods[0]) != len(binds):
            rep["warn"].append("GLB has %d primitive(s), model.json binds %d" % (len(model.lods[0]), len(binds)))
        rep["info"].append("collision: none in this format")
    _geometry_checks(model, rep)
    if model.kind in ("bw_model", "model_folder"):
        rep["warn"].extend(uv_collapse_problems(model))
        if any(not s.has_uv for surfs in model.lods for s in surfs):
            rep["info"].append("some surfaces have no UVs; UV-collapse check skipped for them")
    rep["info"].insert(0, "%s (%s): %d LOD(s), tris %s, %d material(s), %d collision box(es)" % (
        model.name, model.kind, len(model.lods), "/".join(str(model.tris(i)) for i in range(len(model.lods))),
        len(model.materials), len(model.boxes)))
    rep["result"] = not rep["bad"]
    return rep


# ------------------------------------------------------------------------------------------------ textures / colours
_TEX_CACHE = {}


def _texture(mat):
    """material dict -> small RGB numpy image or None"""
    if mat.get("image") is not None:
        key = id(mat["image"])
        if key not in _TEX_CACHE:
            im = mat["image"].copy()
            im.thumbnail((256, 256))
            _TEX_CACHE[key] = np.asarray(im.convert("RGB"), dtype=np.float32)
        return _TEX_CACHE[key]
    p = mat.get("png")
    if not p:
        return None
    if p not in _TEX_CACHE:
        try:
            with Image.open(p) as im:
                im = im.convert("RGB")
                im.thumbnail((256, 256))
                _TEX_CACHE[p] = np.asarray(im, dtype=np.float32)
        except OSError:
            _TEX_CACHE[p] = None
    return _TEX_CACHE[p]


def material_colour(name):
    h = int(hashlib.md5(str(name).encode()).hexdigest()[:6], 16)
    return np.array([90 + (h & 0x7F), 90 + ((h >> 8) & 0x7F), 90 + ((h >> 16) & 0x7F)], dtype=np.float32)


def surface_colours(model, s, textured=True):
    """per-triangle base colour (n,3) float: texture sampled at the 3 corners + centroid, averaged"""
    n = len(s.idx)
    base = material_colour(s.material)
    if not textured or n == 0:
        return np.tile(base, (n, 1))
    tex = _texture(model.materials.get(s.material) or {})
    if tex is None or not len(s.uv):
        return np.tile(base, (n, 1))
    h, w = tex.shape[:2]
    uv = s.uv[s.idx]                                  # (n,3,2)
    pts = np.concatenate([uv, uv.mean(axis=1, keepdims=True)], axis=1)
    u = np.mod(pts[..., 0], 1.0)
    v = np.mod(pts[..., 1], 1.0)
    if s.uv_flip:
        v = 1.0 - v
    x = np.clip((u * w).astype(np.int64), 0, w - 1)
    y = np.clip((v * h).astype(np.int64), 0, h - 1)
    return tex[y, x].mean(axis=1)


# ------------------------------------------------------------------------------------------------ renderer
class Camera:
    def __init__(self):
        self.target = [0.0, 0.0, 0.0]
        self.yaw, self.pitch, self.dist, self.fov = -55.0, 28.0, 600.0, 55.0

    def frame(self, bbox):
        if not bbox:
            return
        lo, hi = bbox
        self.target = [(lo[i] + hi[i]) / 2 for i in range(3)]
        r = max(math.dist(lo, hi) / 2.0, 8.0)
        self.dist = r / math.tan(math.radians(self.fov / 2)) * 1.05

    def basis(self):
        cp, sp = math.cos(math.radians(self.pitch)), math.sin(math.radians(self.pitch))
        cy, sy = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        t = np.array(self.target, dtype=np.float64)
        eye = t + self.dist * np.array([cp * cy, cp * sy, sp])
        f = t - eye
        f /= np.linalg.norm(f)
        r = np.array([f[1], -f[0], 0.0])
        nr = np.linalg.norm(r)
        r = r / nr if nr > 1e-9 else np.array([1.0, 0.0, 0.0])
        u = np.cross(r, f)
        return eye, r, u, f

    def pan(self, dx, dy, H):
        _e, r, u, _f = self.basis()
        k = 2 * self.dist * math.tan(math.radians(self.fov / 2)) / max(H, 1)
        t = np.array(self.target) - r * dx * k + u * dy * k
        self.target = t.tolist()


class Scene:
    """packed triangles of one model/LOD for fast repeated rendering"""

    def __init__(self, model, lod=0, hidden=(), textured=True):
        P, C = [], []
        for s in (model.lods[lod] if lod < len(model.lods) else []):
            if s.material in hidden or not len(s.idx):
                continue
            ok = (s.idx >= 0).all(axis=1) & (s.idx < len(s.pos)).all(axis=1)
            idx = s.idx[ok]
            P.append(s.pos[idx])
            C.append(surface_colours(model, s, textured)[ok])
        self.T = np.concatenate(P) if P else np.zeros((0, 3, 3))
        self.C = np.concatenate(C) if C else np.zeros((0, 3))
        if len(self.T):
            n = np.cross(self.T[:, 1] - self.T[:, 0], self.T[:, 2] - self.T[:, 0])
            ln = np.linalg.norm(n, axis=1)
            self.N = n / np.where(ln > 0, ln, 1.0)[:, None]
            self.N[ln <= 0] = 0.0
        else:
            self.N = np.zeros((0, 3))
        self.boxes = np.array(model.boxes, dtype=np.float64).reshape(-1, 6)


BG = (32, 34, 40)
_BOX_EDGES = ((0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7))


def render(scene, cam, W, H, cap=20000, boxes=False, wire=False, label=None, img=None, ox=0):
    """painter's algorithm into a PIL image; returns (image, drawn triangle count)"""
    if img is None:
        img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    drawn = 0
    eye, r, u, f = cam.basis()
    foc = (min(W, H) / 2) / math.tan(math.radians(cam.fov / 2))
    near = max(cam.dist * 0.002, 0.5)
    R = np.stack([r, u, f])
    if len(scene.T):
        Cc = (scene.T - eye) @ R.T                     # (n,3,3)
        z = Cc[:, :, 2]
        ok = (z > near).all(axis=1)
        zs = np.where(z > near, z, near)
        sx = W / 2 + foc * Cc[:, :, 0] / zs
        sy = H / 2 - foc * Cc[:, :, 1] / zs
        ok &= ~((sx < 0).all(1) | (sx > W).all(1) | (sy < 0).all(1) | (sy > H).all(1))
        area = np.abs((sx[:, 1] - sx[:, 0]) * (sy[:, 2] - sy[:, 0]) - (sx[:, 2] - sx[:, 0]) * (sy[:, 1] - sy[:, 0])) * 0.5
        ok &= area > 0.05
        idx = np.nonzero(ok)[0]
        if len(idx) > cap:
            idx = idx[np.argpartition(-area[idx], cap)[:cap]]
        depth = z[idx].mean(axis=1)
        idx = idx[np.argsort(-depth)]
        # two-sided lambert: key light from the camera's upper left + ambient
        L = -f + 0.6 * u - 0.4 * r
        L /= np.linalg.norm(L)
        lam = np.abs(scene.N[idx] @ L)
        shade = 0.35 + 0.65 * lam
        col = np.clip(scene.C[idx] * shade[:, None], 0, 255).astype(np.uint8)
        xs = sx[idx] + ox
        ys = sy[idx]
        pts = np.stack([xs, ys], axis=2).round(1).tolist()
        cols = [tuple(c) for c in col.tolist()]
        outline_all = (0, 0, 0) if wire else None
        poly = dr.polygon
        for p, c in zip(pts, cols):
            poly([tuple(p[0]), tuple(p[1]), tuple(p[2])], fill=c, outline=outline_all if wire else c)
        drawn = len(idx)
    if boxes and len(scene.boxes):
        b = scene.boxes
        corners = np.stack([np.stack([b[:, 0 if (k & 1) == 0 else 3], b[:, 1 if (k & 2) == 0 else 4],
                                      b[:, 2 if (k & 4) == 0 else 5]], axis=1) for k in range(8)], axis=1)  # (n,8,3)
        Cb = (corners - eye) @ R.T
        zb = Cb[:, :, 2]
        good = (zb > near).all(axis=1)
        zbs = np.where(zb > near, zb, near)
        bx = W / 2 + foc * Cb[:, :, 0] / zbs + ox
        by = H / 2 - foc * Cb[:, :, 1] / zbs
        for i in np.nonzero(good)[0][:4000].tolist():
            for a, c in _BOX_EDGES:
                dr.line([(bx[i, a], by[i, a]), (bx[i, c], by[i, c])], fill=(80, 255, 120), width=1)
    if label:
        dr.rectangle([ox + 6, 6, ox + 8 + 7 * len(label), 24], fill=(0, 0, 0))
        dr.text((ox + 10, 9), label, fill=(255, 230, 120))
    return img, drawn


# ------------------------------------------------------------------------------------------------ CLI
def format_report(rep):
    lines = []
    for k, tag in (("bad", "X  "), ("warn", "!  "), ("info", "i  "), ("ok", "OK ")):
        lines += [tag + x for x in rep.get(k) or []]
    return lines


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Model Viewer core (offline checks)")
    ap.add_argument("cmd", choices=["check", "list"])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--max", type=int, default=0, help="check at most N models per path")
    ap.add_argument("--quiet", action="store_true", help="print only the PASS/FAIL line per model and the summary")
    a = ap.parse_args(argv)
    bad = found = warns = 0
    for p in a.paths:
        ms = find_models(p)
        if a.max:
            ms = ms[:a.max]
        found += len(ms)
        if not ms:
            print("X  no model folders (mesh.json / model.json) under %s" % p)
        for d in ms:
            if a.cmd == "list":
                print(d)
                continue
            try:
                m = load_model(d)
                rep = run_checks(m)
            except Exception as e:      # report and continue with the next model
                print("X  %s: %s" % (d, e))
                bad += 1
                continue
            ok, summary = verdict(rep)
            print("== %s  %s" % (summary, d))
            if not a.quiet:
                for ln in format_report(rep):
                    print("   " + ln)
            bad += 0 if ok else 1
            warns += len(rep["warn"])
    if a.cmd == "list":
        return 0 if found else 2
    if not found:
        print("model_viewer: FAIL - no model found")
        return 2
    print("model_viewer: %s - %d model(s), %d bad, %d warning(s)" % ("FAIL" if bad else "PASS", found, bad, warns))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
