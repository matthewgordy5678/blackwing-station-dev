r"""import_sources.py - Map Maker: read what the public game-asset tools export, and hand the importer ONE mesh.

main pc helper SOURCE TOOLS, 11-30. Our own code: no tool is bundled, run or linked from here (except Blender,
headless, for the closed formats, and our own swbf_level_to_obj.py). The format notes come from each tool's public
README / source (see docs\SOURCE_TOOLS.md for links and licences).

  any tool's export (file or folder)
    -> detect()   which tool wrote it (folder layout, file headers)
    -> convert()  every mesh placed in GAME units (inches, Z up) -> <out>\<name>.obj  (header says "z-up", units in)
                  + <out>\<name>_markers.json (player start, zombie spots, perks / box / PaP / wall-buys, doors, area)
                  + <out>\<name>_source.json  (what was read, counts, warnings)
    -> map_import.py import <name>.obj --units in --up z --markers <name>_markers.json   (the Map Maker does this)

Readers (no third-party Python packages):
  glTF / GLB      node transforms, EXT_mesh_gpu_instancing; GrayWolf map .glb ("cod_to_gltf" root, prop_N nodes are
                  named after their model so vending / door / box names still work)
  Cast (.cast)    Model / Mesh nodes and Instance nodes (scene files referencing other .cast files)
  SEModel         dtzxporter's SEModel (Greyhound / Saluki / GrayWolf / atlas)
  xmodel_export   CoD text export (GrayWolf, Greyhound, Blender-CoD)
  OBJ             passthrough (Husky / C2M geometry, Z up)
  PSK / PSKX      ActorX meshes (FModel, UE Viewer)
  Radiant .map    BO3 convex world brushes or paired export geometry, plus entities and placements
  .map_ents       CoD entity string (GrayWolf) -> markers (best effort; numbered keys guessed by their values)
  FModel .json    umap Properties dump: StaticMeshComponent / InstancedStaticMeshComponent placements (EXPERIMENTAL)
  Blender bridge  .fbx .usd .usda .usdc .usdz .abc .ply .stl .dae (+ .uemodel / .cast / .psk when their add-on is on)
                  -> .glb with `blender -b` (Blender's own importers; no game is touched)

Commands (E:\bw_tools_build\venv\Scripts\python.exe -I or py -3.12):
  import_sources.py tools [--json]
  import_sources.py detect <file or folder> [--json]
  import_sources.py convert <file or folder> [--source auto|<key>] [--name N] [--out DIR] [--models DIR ...]
                    [--units auto|m|cm|in] [--up auto|y|z] [--scale S] [--keep-sky] [--min-prop 8]
                    [--no-markers] [--no-crop] [--mirror-y] [--blender EXE]
  Prints RESULT_OBJ=..., RESULT_MARKERS=..., RESULT_UNITS=in, RESULT_UP=z for the Map Maker.
"""
import argparse
import base64
import json
import math
import mmap
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

TO_INCH = {"m": 39.3701, "cm": 0.393701, "mm": 0.0393701, "in": 1.0}
MESH_EXTS = (".obj", ".glb", ".gltf", ".cast", ".semodel", ".xmodel_export", ".psk", ".pskx")
BLENDER_EXTS = (".fbx", ".usd", ".usda", ".usdc", ".usdz", ".abc", ".ply", ".stl", ".dae", ".uemodel", ".3ds")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class SourceError(Exception):
    pass


# ===================================================================================================== tool catalogue
# key -> (label in the picker, engine, what to do in the tool, what to pick in the Map Maker)
SOURCES = {
    "auto": ("Auto-detect (pick a file or folder)", "-",
             "Pick the file or the folder the tool wrote. The Map Maker looks at the folder layout and file headers "
             "and says which tool it was.", "file or folder"),
    "graywolf_map": (
        "GrayWolf map (Call of Duty 1 .. Black Ops 7, offline)", "IW / CoD",
        "GrayWolf (github.com/Kenshin9977/GrayWolf, GPL-3.0) reads the game's own files; no game runs.\n"
        "1. GrayWolf > Load Game > pick the game folder.\n2. Maps tab: tick the map, export (format: the default "
        ".glb; Images optional).\n   Command line: GrayWolf.exe disk-export --game bo7 --install <game dir> --out "
        "<dir> --type map\n3. Here: pick the exported map FOLDER (it holds <map>.glb, <map>_import.py and "
        "<map>.map_ents).\nBO6 / BO7 / MWIII / MW2019 maps carry no collision: walls come from the visible geometry.",
        "folder with <map>.glb"),
    "cod_radiant": (
        "BO3 Radiant .map / Husky / C2M (CoD)", "IW / CoD",
        "Choose the native BO3 Radiant .map to reconstruct convex world brushes and read gameplay markers.\n"
        "For C2M, Husky or GrayWolf, a paired OBJ/GLB supplies geometry and the .map supplies placements.\n"
        "Optional Models folder resolves placed meshes. Curved patches, prefabs and original materials need separate exports.",
        "Radiant .map or paired .obj/.map folder"),
    "cast": (
        "Cast / SEModel / xmodel_export model or scene (GrayWolf, Saluki, Greyhound, atlas)", "IW / CoD",
        "One model or a Cast scene (GrayWolf --map-cast writes the map as a Cast scene with Instance nodes).\n"
        "Cast is written in centimetres by GrayWolf (Settings: unit). Leave Units on auto (= cm for Cast / SEModel).",
        ".cast / .semodel / .xmodel_export"),
    "fmodel_world": (
        "FModel world export (.usda) - Unreal Engine", "Unreal",
        "FModel (github.com/4sval/FModel, GPL-3.0; release nov-2026). It reads the game's .pak files; set the AES "
        "key for encrypted games (Jedi: Fallen Order / Survivor).\n1. Open the game, find the level (.umap).\n"
        "2. Views > Export Session > World, format USD (.usda).\n3. Here: pick the exported .usda. Blender (headless) "
        "turns it into .glb; nothing else is needed.",
        ".usda / .usd"),
    "fmodel_umap": (
        "FModel umap JSON + meshes (.psk / .glb) - Unreal (EXPERIMENTAL)", "Unreal",
        "Older route if World export is missing: right-click the .umap > Save Properties (.json), and export its "
        "static meshes (Save Models, format ActorX .psk or glTF). Pick the .json; give the export root as "
        "'Models folder'. Placements are read from StaticMeshComponent / InstancedStaticMeshComponent.",
        ".json + models folder"),
    "umodel": (
        "UE Viewer / UModel (.psk / .pskx / .gltf meshes)", "Unreal",
        "UE Viewer (gildor.org, last Windows build 2023-07) exports single meshes (no level placements). Use it for "
        "one building; for whole levels use FModel World export.",
        ".psk / .pskx / .gltf"),
    "frosty": (
        "Frosty Editor (.fbx meshes) - Frostbite (Battlefront II 2017, Kyber)", "Frostbite",
        "Frosty Editor 1.0.6.3 (github.com/CadeEvs/FrostyToolsuite): right-click a mesh asset > Export > FBX. "
        "Frosty has no level-placement export, so this gives one building / piece at a time.\nFBX is read through "
        "Blender (headless). A Frosty FBX often comes in at 1/100 scale: auto fixes a map smaller than 3 m.",
        ".fbx"),
    "unity": (
        "AssetRipper / AssetStudio (Unity)", "Unity",
        "AssetRipper 2.0.0 (github.com/AssetRipper/AssetRipper): Export > Primary content writes scenes as .glb - "
        "pick that .glb. AssetStudio(Mod) writes .fbx (read through Blender).",
        ".glb / .fbx"),
    "swbf": (
        "Star Wars Battlefront 2004/2005 (swbf_tools unmunge)", "Zero",
        "Unmunge the level with swbf_tools, then pick the level folder (with the .wld). Our "
        "tools\\swbf_level_to_obj.py places every object. Use Units m, Up y, Ground plane off.",
        "level folder (.wld)"),
    "mesh": (
        "Any mesh file (.obj .glb .gltf .fbx .usd .ply .stl .dae)", "-",
        "OBJ / glTF are read directly. FBX / USD / PLY / STL / DAE / ABC go through Blender (headless). "
        "Export the whole placed level when the tool can.",
        "mesh file"),
}


# ===================================================================================================== small maths
IDENT = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))


def mm(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)) for i in range(4))


def trs(t=(0, 0, 0), q=(0, 0, 0, 1), s=(1, 1, 1)):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    r = ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
         (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
         (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))
    return tuple(tuple(r[i][j] * s[j] for j in range(3)) + (t[i],) for i in range(3)) + ((0.0, 0.0, 0.0, 1.0),)


def axes_matrix(fwd, left, up, origin, scale=1.0):
    """columns = the model's X / Y / Z axes in the world"""
    return ((fwd[0] * scale, left[0] * scale, up[0] * scale, origin[0]),
            (fwd[1] * scale, left[1] * scale, up[1] * scale, origin[1]),
            (fwd[2] * scale, left[2] * scale, up[2] * scale, origin[2]), (0.0, 0.0, 0.0, 1.0))


def cod_angles(pitch, yaw, roll):
    """CoD AnglesToAxis: forward, left, up (degrees)"""
    p, y, r = math.radians(pitch), math.radians(yaw), math.radians(roll)
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    fwd = (cp * cy, cp * sy, -sp)
    left = (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, sr * cp)
    up = (cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp)
    return fwd, left, up


def ue_rotator(pitch, yaw, roll):
    """Unreal FRotationMatrix: X / Y / Z axes (left-handed UE space, degrees)"""
    p, y, r = math.radians(pitch), math.radians(yaw), math.radians(roll)
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    ax = (cp * cy, cp * sy, sp)
    ay = (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp)
    az = (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)
    return ax, ay, az


class Mesh:
    __slots__ = ("name", "v", "f", "kind")

    def __init__(self, name, v, f, kind="world"):
        self.name, self.v, self.f, self.kind = name, v, f, kind

    def placed(self, m, name=None, kind=None):
        a = m
        v = [(a[0][0] * x + a[0][1] * y + a[0][2] * z + a[0][3],
              a[1][0] * x + a[1][1] * y + a[1][2] * z + a[1][3],
              a[2][0] * x + a[2][1] * y + a[2][2] * z + a[2][3]) for x, y, z in self.v]
        return Mesh(name or self.name, v, self.f, kind or self.kind)

    def bbox(self):
        if not self.v:
            return (0, 0, 0), (0, 0, 0)
        xs, ys, zs = zip(*self.v)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


# ===================================================================================================== glTF / GLB
UNSUPPORTED_GLTF = ("KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_meshopt_compression")


def _gltf_load(path):
    base = os.path.dirname(path)
    fh = open(path, "rb")
    try:     # a map .glb with embedded textures can be gigabytes: map it instead of reading it in
        raw = memoryview(mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ))
    except (ValueError, OSError):
        raw = memoryview(fh.read())
    if bytes(raw[:4]) == b"glTF":
        off, js, binc = 12, None, b""
        while off + 8 <= len(raw):
            ln, typ = struct.unpack_from("<I4s", raw, off)
            chunk = raw[off + 8: off + 8 + ln]
            if typ == b"JSON":
                js = json.loads(bytes(chunk).decode("utf-8"))
            elif typ == b"BIN\x00":
                binc = chunk
            off += 8 + ln
        if js is None:
            raise SourceError("%s: no JSON chunk" % path)
        bufs = []
        for i, b in enumerate(js.get("buffers", [])):
            bufs.append(binc if "uri" not in b and i == 0 else _uri_bytes(b.get("uri", ""), base))
        return js, bufs or [binc]
    js = json.loads(bytes(raw).decode("utf-8-sig"))
    return js, [_uri_bytes(b.get("uri", ""), base) for b in js.get("buffers", [])]


def _uri_bytes(uri, base):
    if uri.startswith("data:"):
        return base64.b64decode(uri.split(",", 1)[1])
    return open(os.path.join(base, unquote(uri)), "rb").read()


def read_gltf(path, log=print, skip_sky=True):
    """-> [Mesh] in glTF space (Y up, metres), every node transform applied; instance nodes named after their model"""
    js, bufs = _gltf_load(path)
    bad = [e for e in js.get("extensionsRequired", []) if e in UNSUPPORTED_GLTF]
    if bad:
        raise SourceError("%s uses %s (compressed glTF): run it through Blender (Source: Any mesh file) or export "
                          "it uncompressed" % (os.path.basename(path), ", ".join(bad)))
    CT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
    NORM = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}
    cache = {}

    def acc(i):
        if i in cache:
            return cache[i]
        a = js["accessors"][i]
        fmt, sz = CT[a["componentType"]]
        nc = NC[a["type"]]
        cnt = a["count"]
        if "bufferView" not in a:
            out = [(0,) * nc] * cnt
        else:
            bv = js["bufferViews"][a["bufferView"]]
            buf = bufs[bv.get("buffer", 0)]
            base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
            stride = bv.get("byteStride") or sz * nc
            if stride == sz * nc:
                flat = struct.unpack_from("<%d%s" % (cnt * nc, fmt), buf, base)
                out = [flat[k:k + nc] for k in range(0, cnt * nc, nc)] if nc > 1 else list(flat)
            else:
                out = [struct.unpack_from("<%d%s" % (nc, fmt), buf, base + k * stride) for k in range(cnt)]
                if nc == 1:
                    out = [t[0] for t in out]
            if a.get("normalized") and a["componentType"] in NORM:
                d = NORM[a["componentType"]]
                out = [tuple(max(-1.0, c / d) for c in t) for t in out] if nc > 1 else [max(-1.0, c / d) for c in out]
        cache[i] = out
        return out

    meshes = {}

    def mesh_of(mi):
        if mi in meshes:
            return meshes[mi]
        m = js["meshes"][mi]
        v, f = [], []
        for pr in m.get("primitives", []):
            if pr.get("mode", 4) != 4 or "POSITION" not in pr.get("attributes", {}):
                continue
            pos = acc(pr["attributes"]["POSITION"])
            idx = acc(pr["indices"]) if "indices" in pr else list(range(len(pos)))
            o = len(v)
            v.extend(tuple(float(c) for c in p) for p in pos)
            f.extend((o + idx[k], o + idx[k + 1], o + idx[k + 2]) for k in range(0, len(idx) - 2, 3))
        meshes[mi] = Mesh(m.get("name") or "mesh%d" % mi, v, f)
        return meshes[mi]

    def node_mat(n):
        if "matrix" in n:
            c = n["matrix"]   # column major
            return ((c[0], c[4], c[8], c[12]), (c[1], c[5], c[9], c[13]), (c[2], c[6], c[10], c[14]), (0, 0, 0, 1))
        return trs(n.get("translation", (0, 0, 0)), n.get("rotation", (0, 0, 0, 1)), n.get("scale", (1, 1, 1)))

    out, skipped = [], {"sky": 0, "empty": 0}
    generic = re.compile(r"^(prop|node|instance|inst|object|mesh)?[_ ]?\d*$", re.I)

    def walk(ni, parent, depth=0):
        n = js["nodes"][ni]
        m = mm(parent, node_mat(n))
        if "mesh" in n:
            me = mesh_of(n["mesh"])
            nm = n.get("name") or ""
            name = me.name if (not nm or generic.match(nm)) else nm
            if skip_sky and re.search(r"(^|[_/])sky(box|dome|_\d+|$)|^sky_", name, re.I):
                skipped["sky"] += 1
            elif me.f:
                inst = n.get("extensions", {}).get("EXT_mesh_gpu_instancing")
                if inst:
                    at = inst.get("attributes", {})
                    cnt = js["accessors"][next(iter(at.values()))]["count"] if at else 0
                    T = acc(at["TRANSLATION"]) if "TRANSLATION" in at else [(0, 0, 0)] * cnt
                    R = acc(at["ROTATION"]) if "ROTATION" in at else [(0, 0, 0, 1)] * cnt
                    S = acc(at["SCALE"]) if "SCALE" in at else [(1, 1, 1)] * cnt
                    for k in range(cnt):
                        out.append(me.placed(mm(m, trs(T[k], R[k], S[k])), name, "prop"))
                else:
                    out.append(me.placed(m, name, "prop" if name == me.name and nm != me.name else "world"))
            else:
                skipped["empty"] += 1
        for c in n.get("children", []):
            walk(c, m, depth + 1)

    scenes = js.get("scenes") or []
    roots = scenes[js.get("scene", 0)].get("nodes", []) if scenes else list(range(len(js.get("nodes", []))))
    for ni in roots:
        walk(ni, IDENT)
    if skipped["sky"]:
        log("glTF: %d sky meshes left out (--keep-sky keeps them)" % skipped["sky"])
    return out


# ===================================================================================================== Cast
CAST_ROOT, CAST_MODEL, CAST_MESH, CAST_FILE, CAST_INSTANCE, CAST_META = (
    0x746F6F72, 0x6C646F6D, 0x6873656D, 0x656C6966, 0x74736E69, 0x6174656D)
CAST_ELEM = {b"b": (1, "B"), b"h": (2, "H"), b"i": (4, "I"), b"l": (8, "Q"), b"f": (4, "f"),
             b"d": (8, "d"), b"v2": (8, "2f"), b"v3": (12, "3f"), b"v4": (16, "4f")}


def _cast_node(b, pos):
    nid, size, nhash, nprops, nchild = struct.unpack_from("<IIQII", b, pos)
    p = pos + 24
    props = {}
    for _ in range(nprops):
        ptype, nlen, count = struct.unpack_from("<HHI", b, p)
        p += 8
        name = b[p:p + nlen].decode("utf-8", "replace")
        p += nlen
        tcode = struct.pack(">H", ptype).lstrip(b"\0") if ptype > 0xFF else bytes([ptype])
        if tcode == b"s":
            z = b.index(b"\0", p)
            props[name] = ("s", b[p:z].decode("utf-8", "replace"))
            p = z + 1
            continue
        if tcode not in CAST_ELEM:
            raise SourceError("unknown Cast property type %r" % tcode)
        esize, fmt = CAST_ELEM[tcode]
        props[name] = (tcode.decode(), (p, count, fmt, esize))
        p += esize * count
    kids = []
    for _ in range(nchild):
        c, p = _cast_node(b, p)
        kids.append(c)
    return {"id": nid, "hash": nhash, "props": props, "kids": kids}, pos + size


def _cast_val(b, prop, flat=False):
    if prop is None:
        return None
    t, d = prop
    if t == "s":
        return d
    p, count, fmt, esize = d
    n = len(fmt) == 2 and int(fmt[0]) or 1
    vals = struct.unpack_from("<%d%s" % (count * n, fmt[-1]), b, p)
    if flat or n == 1:
        return list(vals)
    return [vals[k:k + n] for k in range(0, len(vals), n)]


def read_cast(path, log=print, _cache=None, depth=0):
    """-> ([Mesh] in the file's own units, up axis or None). Instances resolve their File paths (scene root, the
    file's folder) and are read once each."""
    _cache = {} if _cache is None else _cache
    b = open(path, "rb").read()
    if b[:4] != b"cast":
        raise SourceError("%s is not a Cast file" % path)
    nroots = struct.unpack_from("<I", b, 8)[0]     # header: magic, version, root count, flags
    pos, roots = 16, []
    while pos < len(b) and len(roots) < max(1, nroots):
        n, pos = _cast_node(b, pos)
        roots.append(n)
    out, up, scene_root = [], None, os.path.dirname(path)
    for r in roots:
        for meta in (k for k in r["kids"] if k["id"] == CAST_META):
            up = (_cast_val(b, meta["props"].get("up")) or up)
            sr = _cast_val(b, meta["props"].get("sr"))
            if sr:
                scene_root = sr if os.path.isabs(sr) else os.path.join(os.path.dirname(path), sr)
    for r in roots:
        for mdl in (k for k in r["kids"] if k["id"] == CAST_MODEL):
            mname = _cast_val(b, mdl["props"].get("n")) or os.path.splitext(os.path.basename(path))[0]
            pp = _cast_val(b, mdl["props"].get("p")) or [(0, 0, 0)]
            rr = _cast_val(b, mdl["props"].get("r")) or [(0, 0, 0, 1)]
            ss = _cast_val(b, mdl["props"].get("s")) or [(1, 1, 1)]
            m = trs(pp[0], rr[0], ss[0])
            for me in (k for k in mdl["kids"] if k["id"] == CAST_MESH):
                vp = _cast_val(b, me["props"].get("vp"))
                fb = _cast_val(b, me["props"].get("f"), flat=True)
                if not vp or not fb:
                    continue
                f = [(fb[k], fb[k + 1], fb[k + 2]) for k in range(0, len(fb) - 2, 3)
                     if fb[k] != fb[k + 1] and fb[k + 1] != fb[k + 2] and fb[k] != fb[k + 2]]
                out.append(Mesh(mname, [tuple(v) for v in vp], f).placed(m) if m != IDENT else Mesh(mname, [tuple(v) for v in vp], f))
        for ins in (k for k in r["kids"] if k["id"] == CAST_INSTANCE):
            files = {k["hash"]: _cast_val(b, k["props"].get("p")) for k in ins["kids"] if k["id"] == CAST_FILE}
            ref = _cast_val(b, ins["props"].get("rf"))
            fp = files.get(ref[0]) if ref else None
            fp = fp or next(iter(files.values()), None)
            if not fp:
                continue
            full = fp if os.path.isabs(fp) else os.path.join(scene_root, fp)
            if not os.path.isfile(full):
                full = os.path.join(os.path.dirname(path), fp)
            if not os.path.isfile(full):
                log("cast: instance file missing: %s" % fp)
                continue
            if full not in _cache:
                _cache[full] = read_cast(full, log, _cache, depth + 1)[0] if depth < 4 else []
            pp = (_cast_val(b, ins["props"].get("p")) or [(0, 0, 0)])[0]
            rr = (_cast_val(b, ins["props"].get("r")) or [(0, 0, 0, 1)])[0]
            ss = (_cast_val(b, ins["props"].get("s")) or [(1, 1, 1)])[0]
            nm = _cast_val(b, ins["props"].get("n"))
            m = trs(pp, rr, ss)
            for me in _cache[full]:
                out.append(me.placed(m, me.name if not nm or re.match(r"^\w*?\d+$", nm) else nm, "prop"))
    return out, (up.lower() if isinstance(up, str) else None)


# ===================================================================================================== SEModel
def read_semodel(path, log=print):
    b = open(path, "rb").read()
    if b[:7] != b"SEModel":
        raise SourceError("%s is not an SEModel" % path)
    p = 9
    hsize = struct.unpack_from("<h", b, p)[0]
    dflags, bflags, mflags, nbones, nmesh, nmat = struct.unpack_from("<3BIII", b, p + 2)
    p += hsize
    bone_sz = 1 if nbones <= 0xFF else 2 if nbones <= 0xFFFF else 4
    if dflags & 1:
        for _ in range(nbones):
            p = b.index(b"\0", p) + 1
        per = 5 + (28 if bflags & 1 else 0) + (28 if bflags & 2 else 0) + (12 if bflags & 4 else 0)
        p += per * nbones
    out = []
    name = os.path.splitext(os.path.basename(path))[0]
    if dflags & 2:
        for mi in range(nmesh):
            _fl, nuv, maxinf, nv, nf = struct.unpack_from("<3BII", b, p)
            p += 11
            if not mflags & 1:
                nuv = 0
            if not mflags & 8:
                maxinf = 0
            flat = struct.unpack_from("<%df" % (nv * 3), b, p)
            p += 12 * nv
            p += 8 * nuv * nv
            if mflags & 2:
                p += 12 * nv
            if mflags & 4:
                p += 4 * nv
            p += (4 + bone_sz) * maxinf * nv
            fc, fs = ("B", 1) if nv <= 0xFF else ("H", 2) if nv <= 0xFFFF else ("I", 4)
            fi = struct.unpack_from("<%d%s" % (nf * 3, fc), b, p)
            p += fs * 3 * nf
            p += 4 * nuv
            out.append(Mesh(name if nmesh == 1 else "%s_%d" % (name, mi),
                            [flat[k:k + 3] for k in range(0, len(flat), 3)],
                            # SEModel stores triangles CLOCKWISE against its own vertex normals (Claude 2, 2026-12-06:
                            # signed volume of the BO3 Ray Gun -2158 cm^3 in file order); OBJ/glTF fronts are CCW
                            [(fi[k], fi[k + 2], fi[k + 1]) for k in range(0, len(fi) - 2, 3)]))
    return out


# ===================================================================================================== xmodel_export
def read_xmodel_export(path, log=print):
    """CoD text model export (versions 6 / 7): OFFSET under VERT/VERT32, TRI/TRI16 followed by 3 VERT lines"""
    verts, faces, objects = [], {}, {}
    in_faces, cur_obj, tri = False, 0, []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            t = line.strip()
            if not t:
                continue
            k = t.split(None, 1)[0].upper()
            if k in ("NUMFACES",):
                in_faces = True
            elif k == "OFFSET" and not in_faces:
                xyz = [float(c) for c in re.split(r"[,\s]+", t.split(None, 1)[1].strip()) if c][:3]
                verts.append(tuple(xyz))
            elif k in ("TRI", "TRI16") and in_faces:
                parts = t.split()
                cur_obj = int(parts[1])
                tri = []
            elif k in ("VERT", "VERT32") and in_faces:
                tri.append(int(t.split()[1]))
                if len(tri) == 3:
                    faces.setdefault(cur_obj, []).append(tuple(tri))
                    tri = []
            elif k == "OBJECT":
                m = re.match(r'OBJECT\s+(\d+)\s+"([^"]*)"', t, re.I)
                if m:
                    objects[int(m.group(1))] = m.group(2)
            elif k == "NUMOBJECTS":
                in_faces = False
    name = os.path.splitext(os.path.basename(path))[0]
    return [Mesh(objects.get(o, name) if len(faces) > 1 else name, verts, f) for o, f in faces.items()]


# ===================================================================================================== OBJ
def read_obj(path, log=print):
    verts, groups, cur = [], {}, "mesh"
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith(("o ", "g ")):
                cur = line[2:].strip() or "mesh"
            elif line.startswith("f "):
                idx = []
                for tk in line.split()[1:]:
                    i = int(tk.split("/")[0])
                    idx.append(i - 1 if i > 0 else len(verts) + i)
                g = groups.setdefault(cur, [])
                for k in range(1, len(idx) - 1):
                    g.append((idx[0], idx[k], idx[k + 1]))
    out = []
    for n, fs in groups.items():   # re-index per group so each mesh is self-contained
        remap, v, f = {}, [], []
        for tr in fs:
            t2 = []
            for i in tr:
                if i not in remap:
                    remap[i] = len(v)
                    v.append(verts[i])
                t2.append(remap[i])
            f.append(tuple(t2))
        out.append(Mesh(n, v, f))
    return out


def is_husky(path):
    """Husky writes no name into its .obj, but always these header lines. Its vertices are inches x 2.54 (= cm) while the
    models in its .map stay in inches (WavefrontOBJ.cs, Games\\*.cs)"""
    if not path.lower().endswith(".obj"):
        return False
    with open(path, encoding="utf-8", errors="replace") as fh:
        head = "".join(fh.readline() for _ in range(12))
    return "# Export Path" in head and "# Vertex Count" in head and "# UV Count" in head


def find_entities(main, name):
    """Husky writes no entity list. Look for <map>_map_ents.txt / _mapEnts.txt / .map_ents next to the export, and in an
    `entities` folder up to six folders above it"""
    d = os.path.dirname(os.path.abspath(main))
    for _i in range(7):
        for sub in ("", "entities"):
            for e in ("_map_ents.txt", "_mapEnts.txt", ".map_ents"):
                f = os.path.join(d, sub, name + e)
                if os.path.isfile(f):
                    return f
        d = os.path.dirname(d)
    return None


def obj_up(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        head = "".join(fh.readline() for _ in range(12)).lower()
    return "z" if re.search(r"z[ -]?up|up[_ ]axis[: ]+z|husky|c2m", head) else None


# ===================================================================================================== PSK / PSKX
def read_psk(path, log=print):
    b = open(path, "rb").read()
    p, pts, wedges, faces = 0, [], [], []
    while p + 32 <= len(b):
        cid = b[p:p + 20].split(b"\0")[0].decode("ascii", "replace")
        _flag, dsize, dcount = struct.unpack_from("<iii", b, p + 20)
        p += 32
        data = p
        p += dsize * dcount
        if cid == "PNTS0000":
            flat = struct.unpack_from("<%df" % (dcount * 3), b, data)
            pts = [flat[k:k + 3] for k in range(0, len(flat), 3)]
        elif cid == "VTXW0000":
            big = dcount > 65536
            for k in range(dcount):
                o = data + k * dsize
                wedges.append(struct.unpack_from("<I", b, o)[0] if big else struct.unpack_from("<H", b, o)[0])
        elif cid == "FACE0000":
            for k in range(dcount):
                a, c, d = struct.unpack_from("<3H", b, data + k * dsize)
                faces.append((wedges[a], wedges[c], wedges[d]))
        elif cid == "FACE3200":
            for k in range(dcount):
                a, c, d = struct.unpack_from("<3I", b, data + k * dsize)
                faces.append((wedges[a], wedges[c], wedges[d]))
    if not pts or not faces:
        raise SourceError("%s: no PNTS / FACE chunks" % path)
    return [Mesh(os.path.splitext(os.path.basename(path))[0], pts, faces)]


# ===================================================================================================== Radiant .map / entity strings
def parse_entities(text):
    """{ "key" "value" ... } blocks; nested brush / patch blocks are skipped. -> [dict]"""
    ents, i, n = [], 0, len(text)
    tok = re.compile(r'"((?:[^"\\]|\\.)*)"|(\{)|(\})|(//[^\n]*)|(\S+)')
    depth, cur, key = 0, None, None
    for m in tok.finditer(text):
        s, ob, cb, cm, other = m.groups()
        if cm is not None:
            continue
        if ob:
            depth += 1
            if depth == 1:
                cur, key = {}, None
            continue
        if cb:
            if depth == 1 and cur is not None:
                ents.append(cur)
                cur = None
            depth = max(0, depth - 1)
            continue
        if depth == 1 and s is None and key is None and other and other.isdigit():
            key = other                # Ghosts (IW6) writes its numbered keys without quotes: 97 "worldspawn"
            continue
        if depth == 1 and s is not None:
            if key is None:
                key = s
            else:
                cur[key] = s
                key = None
    return ents


def read_radiant_world(path, log):
    """Convert static IW map brushes to outward-wound mesh faces and collect entity keys."""
    from bo3_room_to_bo7_geo import brush_solid, face_area, mat_kind, parse_map

    entities = parse_map(path)
    meshes, invalid = [], 0
    for entity in entities:
        if entity["keys"].get("classname") not in ("worldspawn", "func_group"):
            continue
        for brush_index, faces in enumerate(entity["brushes"]):
            kinds = {mat_kind(face[3].strip('"')) for face in faces}
            if not kinds.intersection(("vis", "caulk")):
                continue
            solid = brush_solid(faces)
            if solid is None:
                invalid += 1
                continue
            verts = solid["verts"]
            vertex_index = {v: i for i, v in enumerate(verts)}
            triangles, seen = [], set()
            for normal, distance, _material in solid["planes"]:
                area, points = face_area(normal, distance, verts)
                indices = [vertex_index[point] for point in points]
                key = frozenset(indices)
                if area <= 0 or key in seen:
                    continue
                seen.add(key)
                triangles.extend((indices[0], indices[i], indices[i + 1]) for i in range(1, len(indices) - 1))
            if len(seen) >= 4:
                meshes.append(Mesh(f"radiant_brush_{entity['index']}_{brush_index}", verts, triangles))
            else:
                invalid += 1
    log(f"Radiant source: {len(meshes)} solid world brushes, {invalid} degenerate brushes skipped")
    mark_radiant_doors(entities)
    return meshes, [entity["keys"] for entity in entities]


def mark_radiant_doors(entities):
    """Use closed door brush bounds for buy triggers whose .map entity has no origin."""
    from bo3_room_to_bo7_geo import brush_solid

    def bounds(solids):
        if not solids:
            return None
        return (tuple(min(s["lo"][i] for s in solids) for i in range(3)),
                tuple(max(s["hi"][i] for s in solids) for i in range(3)))

    linked = {}
    for entity in entities:
        keys = entity["keys"]
        name = keys.get("targetname")
        if keys.get("classname") == "script_brushmodel" and name:
            for faces in entity["brushes"]:
                solid = brush_solid(faces)
                if solid:
                    linked.setdefault(name, []).append(solid)

    for entity in entities:
        keys = entity["keys"]
        if not (keys.get("classname", "").startswith("trigger") and DOOR_RX.search(keys.get("targetname", ""))):
            continue
        trigger = bounds([solid for faces in entity["brushes"] if (solid := brush_solid(faces))])
        targets = linked.get(keys.get("target"), ())
        if trigger:
            a, b = trigger
            targets = [solid for solid in targets if all(
                solid["hi"][i] >= a[i] - 32 and solid["lo"][i] <= b[i] + 32 for i in range(3))]
        door = bounds(targets) or trigger
        if not door:
            continue
        low, high = door
        width_x, width_y = high[0] - low[0], high[1] - low[1]
        marker = {"pos": [(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]],
                  "along": "x" if width_x >= width_y else "y",
                  "width": max(width_x, width_y),
                  "name": keys.get("target") or keys["targetname"]}
        price = keys.get("zombie_cost", "")
        if price.isdecimal():
            marker["cost"] = int(price)
        keys["_radiant_door"] = marker


def nums(s, n=3):
    try:
        v = [float(c) for c in str(s).replace(",", " ").split()]
    except ValueError:
        return None
    return v if len(v) == n else None


# Ghosts numbers. Checked on the entity lists of all five Extinction maps (12-22): 640 names a 642 in 99 - 100 % of the rows
IW6_KEYS = {"97": "classname", "430": "origin", "392": "model", "642": "targetname", "640": "target", "47": "angles",
            "506": "script_noteworthy", "52": "animscript"}


def resolve_numbered_keys(ents):
    """entity strings with numbered keys (newer CoD): Ghosts by its known numbers, else guess classname / origin /
    angles / model by the values"""
    if not ents or any(k in ("classname", "origin") for e in ents[:50] for k in e):
        return ents
    if ents[0].get("97") == "worldspawn" or sum("97" in e and "430" in e for e in ents) > 0.8 * len(ents):
        return [dict({IW6_KEYS.get(k, k): v for k, v in e.items()}, _iw6=True) for e in ents]
    stats = {}
    for e in ents:
        for k, v in e.items():
            st = stats.setdefault(k, {"n": 0, "v3": 0, "mag": 0.0, "small": 0, "word": 0, "model": 0})
            st["n"] += 1
            t = nums(v)
            if t:
                st["v3"] += 1
                st["mag"] += sum(abs(c) for c in t)
                st["small"] += all(abs(c) <= 360 for c in t)
            elif re.match(r"^[a-z][a-z0-9_]*$", v):
                st["word"] += 1
            if re.search(r"^(p\d|p7|p8|p9|veh|mil|ind|com|zm_)\w+", v or ""):
                st["model"] += 1
    v3 = sorted((k for k, s in stats.items() if s["v3"] >= 0.5 * s["n"]), key=lambda k: -stats[k]["mag"] / max(1, stats[k]["v3"]))
    names = {}
    if v3:
        names[v3[0]] = "origin"
        ang = [k for k in v3[1:] if stats[k]["small"] >= 0.9 * stats[k]["v3"]]
        if ang:
            names[ang[0]] = "angles"
    words = sorted((k for k, s in stats.items() if s["word"] >= 0.8 * s["n"] and k not in names), key=lambda k: -stats[k]["n"])
    if words:
        names[words[0]] = "classname"
    mdl = sorted((k for k, s in stats.items() if s["model"] and k not in names), key=lambda k: -stats[k]["model"])
    if mdl:
        names[mdl[0]] = "model"
    return [{names.get(k, k): v for k, v in e.items()} for e in ents]


START_RX = re.compile(r"initial_spawn|player_start|info_player|playerspawn|player_spawn|zm_player_start", re.I)
ZSPAWN_RX = re.compile(r"zombie_spawn|spawn_location|riser_location|zm_spawner|zombie_location|zombie_riser", re.I)
PERK_RX = re.compile(r"vending|perk_machine|zm_perk|perk_random|wunderfizz", re.I)
BOX_RX = re.compile(r"magic_box|mystery_box|treasure_chest|magicbox", re.I)
PAP_RX = re.compile(r"packapunch|pack_a_punch|pap_machine", re.I)
DOOR_RX = re.compile(r"^zombie_(door|debris|airlock)", re.I)
# the mesh-group names map_import.MACHINE_KINDS turns into machines (kept in step by hand)
MACHINE_MESH_RX = re.compile(r"pack_?a_?punch|packapunch|weapon_upgrade|magic_?box|mystery_?box|treasure_chest|"
                             r"vending|perk_?machine|perkacola", re.I)


def markers_from_entities(ents, log=print, crop=True):
    """CoD entity dicts (game units) -> Map Maker markers dict"""
    mk = {"units": "game"}
    starts, zs, props, doors = [], [], [], []
    seen_radiant_doors = set()
    for e in ents:
        radiant_door = e.get("_radiant_door")
        if radiant_door:
            key = (radiant_door["name"], *radiant_door["pos"])
            if key not in seen_radiant_doors:
                doors.append(radiant_door)
                seen_radiant_doors.add(key)
            continue
        o = nums(e.get("origin"))
        if not o:
            continue
        vals = " ".join(str(v) for v in e.values())
        ang = nums(e.get("angles")) or [0, 0, 0]
        tn = (e.get("targetname") or "")
        if START_RX.search(vals):
            starts.append(o)
        elif ZSPAWN_RX.search(vals):
            zs.append(o)
        elif DOOR_RX.search(tn):
            cost = e.get("zombie_cost")
            d = {"pos": o, "along": "x" if abs(math.cos(math.radians(ang[1]))) < 0.5 else "y", "name": tn}
            if cost and cost.isdigit():
                d["cost"] = int(cost)
            doors.append(d)
        elif tn == "weapon_upgrade" or re.search(r"wallbuy|weapon_wall", vals, re.I):
            props.append({"pos": o, "yaw": ang[1], "kind": "wallbuy", "what": e.get("zombie_weapon_upgrade", "")})
        elif PAP_RX.search(vals):
            props.append({"pos": o, "yaw": ang[1], "kind": "pap"})
        elif BOX_RX.search(vals):
            props.append({"pos": o, "yaw": ang[1], "kind": "box"})
        elif PERK_RX.search(vals) and (e.get("model") or e.get("script_noteworthy")):
            props.append({"pos": o, "yaw": ang[1], "kind": "perk",
                          "what": e.get("script_noteworthy") or e.get("model") or "perk"})
    seen = set()   # the same machine is often several entities (trigger + model + struct): one per 64 units
    uniq = []
    for p in props:
        k = (p["kind"], round(p["pos"][0] / 64), round(p["pos"][1] / 64))
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    if starts:
        mk["player_start"] = starts[0]
    if zs:
        mk["zombie_spawns"] = zs
    if uniq:
        mk["props"] = uniq[:30]
    if doors:
        mk["doors"] = doors
    pts = starts + zs + [p["pos"] for p in uniq]
    if crop and len(pts) >= 8:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        pad = 2048.0
        mk["area"] = [round(min(xs) - pad), round(min(ys) - pad), round(max(xs) + pad), round(max(ys) + pad)]
    log("entities: %d -> start %s, %d zombie spots, %d machines / wall-buys, %d doors%s" % (
        len(ents), "yes" if starts else "no", len(zs), len(uniq), len(doors),
        ", play area cropped to the spawns + 2048" if "area" in mk else ""))
    return mk


# ===================================================================================================== model index (placements)
def model_index(dirs):
    """name (lower, no _LOD0 / extension) -> best file. Cast > SEModel > xmodel_export > OBJ > glTF > PSK"""
    rank = {".cast": 0, ".semodel": 1, ".xmodel_export": 2, ".obj": 3, ".glb": 4, ".gltf": 5, ".psk": 6, ".pskx": 6}
    idx = {}
    for d in dirs or []:
        for root, _ds, fs in os.walk(d):
            for f in fs:
                stem, ext = os.path.splitext(f)
                ext = ext.lower()
                if ext not in rank:
                    continue
                lod = re.search(r"_lod(\d+)$", stem, re.I)
                if lod and lod.group(1) != "0":
                    continue
                key = re.sub(r"_lod0$", "", stem, flags=re.I).lower()
                cur = idx.get(key)
                if cur is None or rank[ext] < rank[os.path.splitext(cur)[1].lower()]:
                    idx[key] = os.path.join(root, f)
    return idx


def load_model_game(path, model_units="auto", log=print):
    """one model file -> [Mesh] in game inches, Z up (model space)"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".cast":
        ms, up = read_cast(path, log)
        units, up = ("cm" if model_units == "auto" else model_units), (up or "z")
    elif ext == ".semodel":
        ms, units, up = read_semodel(path, log), ("cm" if model_units == "auto" else model_units), "z"
    elif ext == ".xmodel_export":
        ms, units, up = read_xmodel_export(path, log), ("in" if model_units == "auto" else model_units), "z"
    elif ext == ".obj":
        ms, units, up = read_obj(path, log), ("in" if model_units == "auto" else model_units), "z"
    elif ext in (".glb", ".gltf"):
        ms, units, up = read_gltf(path, log, skip_sky=False), ("m" if model_units == "auto" else model_units), "y"
    else:
        ms, units, up = read_psk(path, log), ("cm" if model_units == "auto" else model_units), "ue"
    return to_game(ms, up, units)


# ===================================================================================================== unit / axis conversion
def to_game(meshes, up, units, mirror_y=False, scale=1.0):
    s = TO_INCH[units] * scale
    if up == "y":
        conv = (lambda x, y, z: (x * s, -z * s, y * s))
    elif up == "ue":          # Unreal: Z up, left-handed (Y right) -> CoD Y left
        conv = (lambda x, y, z: (x * s, -y * s, z * s))
    else:
        conv = (lambda x, y, z: (x * s, y * s, z * s))
    rewind = bool(mirror_y) != (up == "ue")     # each mirror turns the winding round once
    out = []
    for m in meshes:
        v = [conv(*p) for p in m.v]
        if mirror_y:
            v = [(x, -y, z) for x, y, z in v]
        f = [(a, c, b) for a, b, c in m.f] if rewind else m.f
        out.append(Mesh(m.name, v, f, m.kind))
    return out


def diag_of(meshes):
    lo, hi = [math.inf] * 3, [-math.inf] * 3
    for m in meshes:
        for p in m.v:
            for i in range(3):
                if p[i] < lo[i]:
                    lo[i] = p[i]
                if p[i] > hi[i]:
                    hi[i] = p[i]
    return math.sqrt(sum((hi[i] - lo[i]) ** 2 for i in range(3))) if lo[0] != math.inf else 0.0


# ===================================================================================================== Blender bridge
BRIDGE = r'''
import bpy, sys, os
a = sys.argv[sys.argv.index("--") + 1:]
src, dst = a[0], a[1]
ext = os.path.splitext(src)[1].lower()
try:
    bpy.ops.wm.read_homefile(use_empty=True)
except Exception:
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
def op(path):
    m, n = path.split(".")
    return getattr(getattr(bpy.ops, m), n, None)
CANDS = {".fbx": ["import_scene.fbx"], ".usd": ["wm.usd_import"], ".usda": ["wm.usd_import"], ".usdc": ["wm.usd_import"],
         ".usdz": ["wm.usd_import"], ".abc": ["wm.alembic_import"], ".ply": ["wm.ply_import", "import_mesh.ply"],
         ".stl": ["wm.stl_import", "import_mesh.stl"], ".dae": ["wm.collada_import"], ".3ds": ["import_scene.max3ds"],
         ".cast": ["import_scene.cast"], ".psk": ["import_scene.psk", "psk.import_file"], ".pskx": ["import_scene.psk", "psk.import_file"],
         ".uemodel": ["uf.import_uemodel", "import_scene.uemodel", "uf.import_ueformat"], ".obj": ["wm.obj_import"]}
done = False
for c in CANDS.get(ext, []):
    f = op(c)
    if f is None:
        continue
    try:
        f(filepath=src)
        done = True
        break
    except Exception as e:
        print("BRIDGE_TRY %s: %s" % (c, e))
if not done:
    print("BRIDGE_FAIL no importer for %s in this Blender (add-on missing or disabled)" % ext)
    sys.exit(3)
n = len([o for o in bpy.data.objects if o.type == "MESH"])
kw = dict(filepath=dst, export_format="GLB", export_apply=True, export_animations=False, export_materials="NONE",
          export_texcoords=False, export_normals=False, export_skins=False, export_morph=False)
if "keep" in a[2:]:      # weapons and characters: bones, pictures and moves stay in the file (bw_port)
    kw = dict(filepath=dst, export_format="GLB", export_animations=True, export_skins=True, export_morph=False, export_yup=True)
try:
    bpy.ops.export_scene.gltf(**kw)
except TypeError:
    bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB")
print("BRIDGE_OK %d mesh objects" % n)
'''


def find_blender(explicit=""):
    if explicit and os.path.isfile(explicit):
        return explicit
    env = os.environ.get("BLENDER")
    if env and os.path.isfile(env):
        return env
    root = r"C:\Program Files\Blender Foundation"
    if os.path.isdir(root):
        vers = sorted(os.listdir(root), key=lambda s: [int(x) if x.isdigit() else 0 for x in re.findall(r"\d+", s)], reverse=True)
        for v in vers:
            p = os.path.join(root, v, "blender.exe")
            if os.path.isfile(p):
                return p
    w = shutil.which("blender")
    return w or ""


def blender_to_glb(src, work, blender="", log=print, keep=False):
    """keep = with bones, materials and moves (weapons, characters); without it only the shapes (maps)"""
    exe = find_blender(blender)
    if not exe:
        raise SourceError("Blender not found (needed for %s). Install Blender or set BLENDER=<blender.exe>."
                          % os.path.splitext(src)[1])
    os.makedirs(work, exist_ok=True)
    script = os.path.join(work, "_bridge_to_glb.py")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(BRIDGE)
    dst = os.path.join(work, os.path.splitext(os.path.basename(src))[0] + "_bridge.glb")
    log("Blender bridge: %s -> %s" % (os.path.basename(src), dst))
    r = subprocess.run([exe, "-b", "--python", script, "--", src, dst] + ["keep"] * bool(keep), capture_output=True, text=True,
                       errors="replace", timeout=3600, creationflags=NOWIN)
    lines = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.startswith("BRIDGE_")]
    for ln in lines:
        log("  " + ln)
    if r.returncode != 0 or not os.path.isfile(dst):
        raise SourceError("Blender could not convert %s (exit %d). %s" % (os.path.basename(src), r.returncode,
                          (lines[-1] if lines else (r.stderr or r.stdout)[-400:])))
    return dst


# ===================================================================================================== FModel umap JSON (experimental)
def read_umap_json(path, models_dirs, log=print, model_units="auto"):
    data = json.load(open(path, encoding="utf-8-sig"))
    exports = data if isinstance(data, list) else data.get("Exports") or data.get("exports") or []
    idx = model_index(models_dirs or [os.path.dirname(path)])
    by_name = {}
    for e in exports:
        if isinstance(e, dict) and e.get("Name"):
            by_name[e["Name"]] = e
            if e.get("Outer"):
                by_name["%s.%s" % (e["Outer"], e["Name"])] = e

    def ref_name(r):
        if not isinstance(r, dict):
            return None
        s = r.get("ObjectName") or r.get("ObjectPath") or ""
        s = s.split("'")[-2] if "'" in s else s
        s = re.split(r"[:]", s)[-1]
        parts = s.split(".")
        for k in (".".join(parts[-2:]), parts[-1]):
            if k in by_name:
                return k
        return None

    def vec(d, keys=("X", "Y", "Z"), dflt=0.0):
        return tuple(float((d or {}).get(k, dflt)) for k in keys)

    def local(e):
        pr = e.get("Properties", {})
        t = vec(pr.get("RelativeLocation"))
        r = pr.get("RelativeRotation") or {}
        s = vec(pr.get("RelativeScale3D"), dflt=1.0) if pr.get("RelativeScale3D") else (1.0, 1.0, 1.0)
        ax, ay, az = ue_rotator(float(r.get("Pitch", 0)), float(r.get("Yaw", 0)), float(r.get("Roll", 0)))
        return ((ax[0] * s[0], ay[0] * s[1], az[0] * s[2], t[0]), (ax[1] * s[0], ay[1] * s[1], az[1] * s[2], t[1]),
                (ax[2] * s[0], ay[2] * s[1], az[2] * s[2], t[2]), (0, 0, 0, 1))

    def world(e, depth=0):
        m = local(e)
        par = ref_name(e.get("Properties", {}).get("AttachParent"))
        if par and depth < 32 and by_name.get(par) is not e:
            m = mm(world(by_name[par], depth + 1), m)
        return m

    cache, out, missing = {}, [], {}
    for e in exports:
        if not isinstance(e, dict) or "StaticMeshComponent" not in str(e.get("Type", "")):
            continue
        sm = e.get("Properties", {}).get("StaticMesh")
        if not isinstance(sm, dict):
            continue
        mname = asset_name(sm.get("ObjectPath") or sm.get("ObjectName") or "")
        f = idx.get(mname.lower())
        if not f:
            missing[mname] = missing.get(mname, 0) + 1
            continue
        if f not in cache:
            cache[f] = read_psk(f, log) if f.lower().endswith((".psk", ".pskx")) else \
                to_ue(read_gltf(f, log, skip_sky=False)) if f.lower().endswith((".glb", ".gltf")) else []
        base = world(e)
        inst = e.get("PerInstanceSMData") or e.get("Properties", {}).get("PerInstanceSMData")
        mats = [base]
        if isinstance(inst, list) and inst:
            mats = []
            for it in inst:
                td = it.get("TransformData", it)
                q = td.get("Rotation", {})
                mats.append(mm(base, trs(vec(td.get("Translation")), (float(q.get("X", 0)), float(q.get("Y", 0)),
                                                                       float(q.get("Z", 0)), float(q.get("W", 1))),
                                         vec(td.get("Scale3D"), dflt=1.0))))
        for m in mats:
            for me in cache[f]:
                out.append(me.placed(m, mname, "prop"))
    if missing:
        log("umap: %d meshes not found in the models folder (first: %s)" % (
            len(missing), ", ".join(sorted(missing, key=lambda k: -missing[k])[:8])))
    return out


def asset_name(ref):
    """'StaticMesh'/Game/Art/SM_Rock.SM_Rock'' / 'Game/Art/SM_Rock.0' -> 'SM_Rock'"""
    r = ref.split("'")[1] if ref.count("'") >= 2 else ref
    r = r.replace("\\", "/").split("/")[-1]
    return r.split(".")[0].split(":")[0]


def to_ue(meshes):
    """glTF (Y up, metres, right-handed) model -> UE space (cm, Z up, Y right): the inverse of a CUE4Parse glTF export"""
    return [Mesh(m.name, [(x * 100.0, z * 100.0, y * 100.0) for x, y, z in m.v], [(a, c, b) for a, b, c in m.f], m.kind)
            for m in meshes]


# ===================================================================================================== detection
def _files(folder, depth=2):
    out = []
    base = folder.rstrip("\\/").count(os.sep)
    for root, ds, fs in os.walk(folder):
        if root.count(os.sep) - base >= depth:
            ds[:] = []
        out.extend(os.path.join(root, f) for f in fs)
    return out


def detect(path):
    """-> dict(source, main, extra, notes)"""
    path = os.path.abspath(path)
    r = {"source": None, "main": None, "geometry": None, "placements": None, "entities": None, "notes": []}
    if os.path.isfile(path):
        ext = os.path.splitext(path)[1].lower()
        folder = os.path.dirname(path)
        stem = os.path.splitext(os.path.basename(path))[0]
        sib = lambda e: os.path.join(folder, stem + e)
        if ext in (".glb", ".gltf"):
            gw = os.path.isfile(sib("_import.py")) or os.path.isfile(sib(".map_ents"))
            r.update(source="graywolf_map" if gw else ("unity" if "assetripper" in path.lower() else "mesh"),
                     main=path, entities=sib(".map_ents") if os.path.isfile(sib(".map_ents")) else None)
        elif ext == ".map":
            geo = next((sib(e) for e in (".obj", ".glb") if os.path.isfile(sib(e))), None)
            r.update(source="cod_radiant", main=path, geometry=geo, placements=path)
        elif ext == ".obj":
            mp = sib(".map") if os.path.isfile(sib(".map")) else None
            r.update(source="cod_radiant" if mp else "mesh", main=path, geometry=path, placements=mp)
        elif ext in (".cast", ".semodel", ".xmodel_export"):
            r.update(source="cast", main=path)
        elif ext in (".psk", ".pskx"):
            r.update(source="umodel", main=path)
        elif ext in (".usda", ".usd", ".usdc", ".usdz"):
            r.update(source="fmodel_world", main=path)
        elif ext == ".json":
            try:
                head = open(path, encoding="utf-8-sig").read(200000)
            except OSError:
                head = ""
            r.update(source="fmodel_umap" if "StaticMeshComponent" in head else None, main=path)
            if not r["source"]:
                r["notes"].append("JSON without StaticMeshComponent entries: not a umap Properties dump")
        elif ext == ".fbx":
            r.update(source="frosty" if "frosty" in path.lower() or "_mesh" in stem.lower() else "mesh", main=path)
        elif ext == ".wld":
            r.update(source="swbf", main=os.path.dirname(folder) if os.path.basename(folder).lower() == "world" else folder)
        elif ext in BLENDER_EXTS:
            r.update(source="mesh", main=path)
        if ext in (".map", ".obj") and os.path.isfile(sib("_mapEnts.txt")):
            r["entities"] = sib("_mapEnts.txt")
        for e in ("_mapEnts.txt", "_map_ents.txt", ".map_ents"):
            if ext in (".map", ".obj") and not r["entities"] and os.path.isfile(sib(e)):
                r["entities"] = sib(e)
        return r
    if not os.path.isdir(path):
        r["notes"].append("not found")
        return r
    fs = _files(path, 6)
    low = {os.path.basename(f).lower(): f for f in fs}
    glbs = [f for f in fs if f.lower().endswith(".glb")]
    for g in glbs:
        stem = os.path.splitext(g)[0]
        if os.path.isfile(stem + "_import.py") or os.path.isfile(stem + ".map_ents"):
            r.update(source="graywolf_map", main=g, entities=stem + ".map_ents" if os.path.isfile(stem + ".map_ents") else None)
            return r
    maps = [f for f in fs if f.lower().endswith(".map")]
    for mp in maps:
        stem = os.path.splitext(mp)[0]
        geo = next((stem + e for e in (".obj", ".glb") if os.path.isfile(stem + e)), None)
        if geo:
            r.update(source="cod_radiant", main=mp, geometry=geo, placements=mp)
            r["entities"] = next((stem + e for e in ("_mapEnts.txt", "_map_ents.txt", ".map_ents") if os.path.isfile(stem + e)), None)
            if any(f.lower().endswith(".c2m") for f in fs):
                r["notes"].append("C2M export (the .c2m file itself is not read; its .obj + .map are)")
            return r
    if any(n.endswith(".wld") for n in low):
        r.update(source="swbf", main=path)     # swbf_level_to_obj.py takes the level folder (the .wld sits in world\)
        return r
    usd = [f for f in fs if f.lower().endswith((".usda", ".usd", ".usdc"))]
    if usd:
        r.update(source="fmodel_world", main=max(usd, key=os.path.getsize))
        r["notes"].append("largest USD file picked: %s" % os.path.basename(r["main"]))
        return r
    if os.path.isdir(os.path.join(path, "ExportedProject")) or "assetripper" in path.lower():
        g = max(glbs, key=os.path.getsize) if glbs else None
        r.update(source="unity", main=g)
        if not g:
            r["notes"].append("AssetRipper project without .glb: use Export > Primary content")
        return r
    if glbs:
        r.update(source="mesh", main=max(glbs, key=os.path.getsize))
        r["notes"].append("largest .glb picked")
        return r
    casts = [f for f in fs if f.lower().endswith((".cast", ".semodel", ".xmodel_export"))]
    if casts:
        r.update(source="cast", main=max(casts, key=os.path.getsize))
        r["notes"].append("a model folder: largest model picked; for a whole map use a GrayWolf map export")
        return r
    psk = [f for f in fs if f.lower().endswith((".psk", ".pskx"))]
    if psk:
        r.update(source="umodel", main=max(psk, key=os.path.getsize))
        return r
    objs = [f for f in fs if f.lower().endswith(".obj")]
    if objs:
        r.update(source="mesh", main=max(objs, key=os.path.getsize))
        return r
    fbx = [f for f in fs if f.lower().endswith(".fbx")]
    if fbx:
        r.update(source="frosty", main=max(fbx, key=os.path.getsize))
        return r
    r["notes"].append("no known export found in this folder")
    return r


# ===================================================================================================== convert
def write_obj(meshes, path, header, mtl=None, look=None):
    """mtl = the materials file beside it, look(mesh) = which of its materials the mesh has"""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for ln in header:
            fh.write("# %s\n" % ln)
        if mtl:
            fh.write("mtllib %s\n" % mtl)
        base, seen = 1, {}
        for m in meshes:
            nm = re.sub(r"\s+", "_", m.name or "mesh")
            seen[nm] = seen.get(nm, 0) + 1     # one OBJ group per placement: the importer groups by name
            fh.write("o %s\n" % (nm if seen[nm] == 1 else "%s__%d" % (nm, seen[nm])))
            fh.write("".join("v %.3f %.3f %.3f\n" % p for p in m.v))
            if mtl:
                fh.write("usemtl %s\n" % look(m))
            fh.write("".join("f %d %d %d\n" % (a + base, b + base, c + base) for a, b, c in m.f))
            base += len(m.v)


def convert(path, source="auto", name=None, out=None, models=None, units="auto", up="auto", scale=1.0,
            keep_sky=False, min_prop=8.0, markers=True, crop=True, mirror_y=False, blender="", model_units="auto",
            log=print, mode="copy", entities=None, zones=0, extinction="preserve"):
    """mode "zm": a Multiplayer / Extinction map becomes a Zombies map on the way (mp_to_zm.py)"""
    t0 = time.time()
    det = detect(path)
    if entities:
        if not os.path.isfile(entities):
            raise SourceError("the entity file is not there: %s" % entities)
        det["entities"] = os.path.abspath(entities)
    src = det["source"] if source == "auto" else source
    if not src:
        raise SourceError("Could not tell which tool wrote %s. Pick the Source game by hand. %s" % (
            path, " ".join(det["notes"])))
    main = det["main"] or path
    if source != "auto" and det["source"] != source:
        main = path if os.path.isfile(path) else (det["main"] or path)
    for n in det["notes"]:
        log("detect: " + n)
    log("source: %s (%s) - %s" % (src, SOURCES.get(src, ("?",))[0], main))
    name = re.sub(r"[^A-Za-z0-9_]+", "_", name or os.path.splitext(os.path.basename(main.rstrip("\\/")))[0]).strip("_").lower() or "map"
    if not out:
        try:
            import bw_paths
            out = os.path.join(bw_paths.map_export(), "_sources", name)
        except Exception:   # noqa: BLE001
            out = os.path.join(tempfile.gettempdir(), "bw_sources", name)
    os.makedirs(out, exist_ok=True)
    warn, ents, meshes = [], [], []
    s_units, s_up = units, up
    visual_scene = None

    if src == "swbf":
        folder = main if os.path.isdir(main) else os.path.dirname(main)
        obj = os.path.join(out, name + ".obj")
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "swbf_level_to_obj.py"), folder, obj],
                           capture_output=True, text=True, errors="replace", creationflags=NOWIN)
        log(r.stdout.strip()[-800:])
        if r.returncode != 0 or not os.path.isfile(obj):
            raise SourceError("swbf_level_to_obj.py failed: %s" % (r.stderr or r.stdout)[-400:])
        res = {"obj": obj, "markers": None, "units": "m", "up": "y", "ground_plane": "off", "source": src}
        _save_summary(out, name, res, det, warn, t0)
        return res

    ext = os.path.splitext(main)[1].lower()
    if src == "fmodel_umap":
        mu = "cm" if model_units == "auto" else model_units
        meshes = to_game(read_umap_json(main, models, log, model_units), "ue", mu, mirror_y, scale)
        s_units, s_up = mu, "ue"
    elif src == "cod_radiant":
        geo = det.get("geometry")
        if geo:
            gu = obj_up(geo) or "z"
            g = read_obj(geo, log) if geo.lower().endswith(".obj") else read_gltf(geo, log, not keep_sky)
            gunits = units if units != "auto" else ("cm" if is_husky(geo) else "in" if geo.lower().endswith(".obj") else "m")
            meshes = to_game(g, up if up != "auto" else ("y" if geo.lower().endswith((".glb", ".gltf")) else gu),
                             gunits, mirror_y, scale)
            log("geometry %s: %d meshes" % (os.path.basename(geo), len(g)))
            with open(det.get("placements") or main, encoding="utf-8", errors="replace") as stream:
                ents = parse_entities(stream.read())
        else:
            world, ents = read_radiant_world(det.get("placements") or main, log)
            meshes = to_game(world, "z", "in", mirror_y, scale)
            if not world:
                warn.append("no native world brushes found; supply the paired OBJ/GLB for an exporter placement map")
            else:
                warn.append("native Radiant import uses convex world brushes. Buyable doors use placement markers. "
                            "Curved patches, clip volumes and material data are omitted.")
        dirs = list(models or []) + [os.path.dirname(main)]
        idx = model_index(dirs)
        cache, placed, miss = {}, 0, {}
        for e in ents:
            if e.get("classname") not in ("misc_model", "script_model", "misc_prefab") or not e.get("model"):
                continue
            mname = os.path.splitext(os.path.basename(e["model"].replace("\\", "/")))[0]
            f = idx.get(mname.lower())
            if not f:
                miss[mname] = miss.get(mname, 0) + 1
                continue
            if f not in cache:
                try:
                    cache[f] = load_model_game(f, model_units, log)
                except (SourceError, OSError, struct.error, ValueError) as ex:
                    log("model %s: %s" % (os.path.basename(f), ex))
                    cache[f] = []
            o = nums(e.get("origin")) or [0, 0, 0]
            a = nums(e.get("angles")) or [0, 0, 0]
            sc = float(e.get("modelscale") or e.get("scale") or 1.0)
            fw, lf, upv = cod_angles(*a)
            m = axes_matrix(fw, lf, upv, [c * scale for c in o], sc * scale)
            for me in cache[f]:
                meshes.append(me.placed(m, mname, "prop"))
            placed += 1
        log("placements: %d models placed from %s" % (placed, os.path.basename(det.get("placements") or main)))
        if miss:
            warn.append("%d placed models have no exported mesh (first: %s); export them and add the folder as "
                        "Models folder" % (len(miss), ", ".join(sorted(miss, key=lambda k: -miss[k])[:6])))
        s_units, s_up = "in", "z"
    else:
        if ext in BLENDER_EXTS:
            main = blender_to_glb(main, os.path.join(out, "_bridge"), blender, log)
            ext = ".glb"
        if ext in (".glb", ".gltf"):
            g = read_gltf(main, log, not keep_sky)
            s_up = "y" if up == "auto" else up
            s_units = "m" if units == "auto" else units
            if math.isfinite(scale) and scale > 0:
                visual_scene = {"path": os.path.abspath(main), "units": s_units, "up": s_up,
                                "scale": scale, "mirror_y": mirror_y, "keep_sky": keep_sky}
        elif ext == ".cast":
            g, cu = read_cast(main, log)
            s_up = (cu or "z") if up == "auto" else up
            s_units = "cm" if units == "auto" else units
        elif ext == ".semodel":
            g, s_up, s_units = read_semodel(main, log), ("z" if up == "auto" else up), ("cm" if units == "auto" else units)
        elif ext == ".xmodel_export":
            g, s_up, s_units = read_xmodel_export(main, log), ("z" if up == "auto" else up), ("in" if units == "auto" else units)
        elif ext in (".psk", ".pskx"):
            g, s_up, s_units = read_psk(main, log), ("ue" if up == "auto" else up), ("cm" if units == "auto" else units)
        elif ext == ".obj":
            g = read_obj(main, log)
            s_up = (obj_up(main) or "y") if up == "auto" else up
            s_units = units
            if units == "auto":
                d = diag_of(g)
                s_units = "m" if d < 600 else "in"
        else:
            raise SourceError("%s: no reader for %s" % (os.path.basename(main), ext))
        meshes = to_game(g, s_up, s_units, mirror_y, scale)
    if not meshes:
        raise SourceError("nothing to import: no triangles were read from %s" % main)
    d = diag_of(meshes)
    if d and d < 120 and scale == 1.0 and src in ("frosty", "mesh", "unity", "umodel"):
        log("size check: the whole export is %.0f units (%.1f m) across: x100 (a 1/100-scale FBX); --scale 1 keeps it" % (d, d / 39.37))
        meshes = [Mesh(m.name, [(x * 100, y * 100, z * 100) for x, y, z in m.v], m.f, m.kind) for m in meshes]
        if visual_scene:
            visual_scene["scale"] *= 100
    # tiny clutter (cans, decals) only slows the importer: left out
    kept, small = [], 0
    for m in meshes:
        lo, hi = m.bbox()
        if min_prop and m.kind == "prop" and max(hi[i] - lo[i] for i in range(3)) < min_prop:
            small += 1
            continue
        kept.append(m)
    if small:
        log("left out %d placed models smaller than %g units (--min-prop 0 keeps them)" % (small, min_prop))
    meshes = kept
    # entities -> markers
    mk, zres = None, None
    if markers or mode == "zm":
        if det.get("entities") and os.path.isfile(det["entities"]):
            ents2 = parse_entities(open(det["entities"], encoding="utf-8", errors="replace").read())
            ents2 = resolve_numbered_keys(ents2)
            ents = ents + ents2
        if mode == "zm":
            import mp_to_zm
            own_ents = src == "graywolf_map"      # one export: mesh and entities have the same units
            old = os.path.splitext(os.path.basename(main))[0].lower()
            old = old if re.match(r"mp_", old) else name
            if not det.get("entities"):
                det["entities"] = find_entities(main, old)
                if det["entities"]:
                    log("entity list: %s" % det["entities"])
                    with open(det["entities"], encoding="utf-8", errors="replace") as stream:
                        ents = ents + resolve_numbered_keys(parse_entities(stream.read()))
                else:
                    warn.append("no entity list found for %s: the start and the zones are guessed from the floor. Give one with --entities, "
                                "or put %s_map_ents.txt into an 'entities' folder of the export" % (old, old))
            if units == "auto" and up == "auto" and not own_ents and not is_husky(det.get("geometry") or main):
                meshes, warn2 = fit_to_entities(meshes, ents, log)
                warn += warn2
            try:
                meshes, ents, zres = mp_to_zm.convert(meshes, ents, old, out, main, zones=zones, extinction=extinction, log=log)
            except mp_to_zm.PlanError as ex:
                raise SourceError("MP to Zombies: %s" % ex)
            name = zres["name"]
        if ents:
            mk = markers_from_entities(ents, log, crop)
            # a machine the mesh already holds (vending_* / magic_box / packapunch groups become use points in
            # map_import by their name): the marker would make a second one at the same spot
            mach = []
            for m in meshes:
                if MACHINE_MESH_RX.search(m.name or ""):
                    lo, hi = m.bbox()
                    mach.append(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2))
            if mach and mk.get("props"):
                keep = [p for p in mk["props"] if p.get("kind") == "wallbuy" or not any(
                    math.hypot(p["pos"][0] - x, p["pos"][1] - y) < 96 for x, y in mach)]
                if len(keep) < len(mk["props"]):
                    log("markers: %d machines left out (the mesh already has them)" % (len(mk["props"]) - len(keep)))
                mk["props"] = keep
                if not keep:
                    del mk["props"]
            if len(mk) <= 1:
                mk = None
    obj = os.path.join(out, name + ".obj")
    ntri = sum(len(m.f) for m in meshes)
    write_obj(meshes, obj, ["import_sources.py: %s" % SOURCES.get(src, (src,))[0],
                            "from %s" % main, "z-up, units in (game units), %d meshes, %d triangles" % (len(meshes), ntri)])
    mpath = None
    if mk:
        mk["_about"] = "import_sources.py markers from %s (%s). Game units. Review before building." % (
            os.path.basename(det.get("entities") or main), src)
        mpath = os.path.join(out, name + "_markers.json")
        json.dump(mk, open(mpath, "w", encoding="utf-8"), indent=1)
    log("wrote %s: %d meshes, %d triangles, %.0f units across (%.1f s)" % (obj, len(meshes), ntri, diag_of(meshes), time.time() - t0))
    for w in warn:
        log("WARNING: " + w)
    res = {"obj": obj, "markers": mpath, "units": "in", "up": "z", "ground_plane": "auto", "source": src,
           "read_units": s_units, "read_up": s_up}
    if zres:
        res["zombies"] = {"name": zres["name"], "tour": zres["report"]["result"], "handoff": zres["handoff"], "glb": zres["glb"],
                          "report": os.path.join(out, "tour_report.md")}
        res["ground_plane"] = "off"
    if visual_scene:
        res["visual_scene"] = {**visual_scene, "layout_obj": os.path.abspath(obj)}
    _save_summary(out, name, res, det, warn, t0)
    return res


def fit_to_entities(meshes, ents, log=print):
    """a Husky / Greyhound mesh and its entity list can differ in units (inch, cm, m) and in the up axis. The spawns and path
    points must stand on the mesh, so try each and keep the one where they do. -> meshes, warnings"""
    import mp_to_zm
    import numpy as np
    pts = [s[0] for s in mp_to_zm.spots_of(ents)]
    if len(pts) < 8 or not meshes:
        return meshes, []
    pts = np.array(pts[::max(1, len(pts) // 150)], float)
    T = np.concatenate([np.array(m.v, float)[np.array(m.f, int)] for m in meshes if m.f])

    def score(up, unit):
        """the share of the points with a face within 72 units above or below them, and how much of the mesh they span"""
        t = T * TO_INCH[unit]
        if up == "y":
            t = np.stack([t[..., 0], -t[..., 2], t[..., 1]], -1)
        lo, hi, hit = t[..., :2].min(1), t[..., :2].max(1), 0
        for q in pts:
            f = t[((lo <= q[:2]) & (hi >= q[:2])).all(1)]
            a, u, v = f[:, 0], f[:, 1] - f[:, 0], f[:, 2] - f[:, 0]
            det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
            f = np.abs(det) > 1e-6
            a, u, v, det, w = a[f], u[f], v[f], det[f], q[:2] - a[f][:, :2]
            b, c = (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / det, (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / det
            z = a[:, 2] + b * u[:, 2] + c * v[:, 2]
            hit += bool(((b >= -.001) & (c >= -.001) & (b + c <= 1.001) & (np.abs(z - q[2]) < 72)).any())
        return hit / len(pts), float((np.ptp(pts[:, :2], axis=0) / np.maximum(hi.max(0) - lo.min(0), 1)).max())
    fit = {(u, n): score(u, n) for u in ("z", "y") for n in ("in", "cm", "m")}
    top = max(v[0] for v in fit.values())
    good = [k for k, v in fit.items() if v[0] >= max(.5, top - .05)]
    if not good:
        return meshes, []              # nothing fits: the converter refuses with the numbers
    # flat maps can fit at two sizes: the points of a mode span a good part of its map
    best = next((k for k in good if fit[k][1] >= .4), good[0])
    warn = []
    good = [k for k in good if fit[k][1] >= .4] or good
    if len(good) > 1:
        warn.append("the spawns fit this mesh at more than one size (%s): %s was taken, check the scale" % (
            ", ".join("up %s %s" % k for k in good), "up %s %s" % best))
    log("entities on the mesh: %.0f%% (up %s, units %s)" % (100 * fit[best][0], *best))
    if best == ("z", "in"):
        return meshes, warn
    return to_game(meshes, *best), warn + ["the mesh was turned to up=%s, units=%s so that its spawns stand on it" % best]


def _save_summary(out, name, res, det, warn, t0):
    js = dict(res, detect=det, warnings=warn, seconds=round(time.time() - t0, 1), when=time.strftime("%Y-%m-%d %H:%M"))
    json.dump(js, open(os.path.join(out, name + "_source.json"), "w", encoding="utf-8"), indent=1)


# ===================================================================================================== map_import hook
# formats map_import.load_mesh does not read itself; see docs\SOURCE_TOOLS.md "Hook proposal"
NATIVE_EXTS = (".cast", ".semodel", ".xmodel_export", ".psk", ".pskx") + BLENDER_EXTS


def load_groups(path, log=print):
    """-> [{"name", "tris"}] in GAME units (inches, Z up) for map_import.load_mesh; the caller must use units 'in'"""
    work = tempfile.mkdtemp(prefix="bw_src_")
    try:
        r = convert(path, "auto", "mesh", work, markers=False, log=log)
        out = []
        for m in read_obj(r["obj"]):
            v = m.v
            out.append({"name": m.name, "tris": [(v[a], v[b], v[c]) for a, b, c in m.f]})
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ===================================================================================================== Ghosts export folder
# One folder with whatever Husky and Greyhound wrote (their own layouts, read from their public sources):
#   exported_maps\ghosts\<mp|sp>\<map>\<map>.obj .mtl .map          Husky: surfaces in cm, models of the map in inches
#   exported_files\ghosts\xmodels\<model>\<model>_LOD0.semodel      Greyhound: cm; <material>_images.txt = "semantic,image_name"
#   exported_files\ghosts\xmodels\_images\  or  <model>\_images\    pictures of the models;  ximages\ = pictures alone
#   exported_files\ghosts\xanims\*.seanim, sounds\...               animations and sound
#   entities\<map>_map_ents.txt                                     the entity list; neither tool writes one
GHOST_KINDS = (("drill", r"(^|_)drill"), ("hive", r"hive|cortex|_lung|seeder"), ("weapon", r"^(weapon|viewmodel|viewhands|vm|wm|attach\w*|projectile)_|^(ak|ar|smg|lmg|sniper|shotgun|pistol)_"),
               ("operator", r"^(mp_|sp_)?(body|fullbody|head|character|char)_"),
               ("cryptid", r"^alien_(minion|goon|brute|queen|spitter|elite|seeder|locust|leper|mammoth|spider|gargoyle|phantom|bomber|ancestor|kraken|tentacle|body|dlc)|cryptid|scorpion|kraken|gargoyle|mammoth|locust|^alien_\w*(body|head)"))
PICTURES = (".dds", ".png", ".tga", ".tif", ".tiff", ".jpg")
CUTOUT_RX = re.compile(r"foliage|leaf|leaves|fence|chain|grate|grass|ivy|branch|bush|wire|railing|cutout", re.I)
NOTHING_RX = re.compile(r"^(~?\$|\$)|^(default|identitynormalmap|white|black|gray|grey|_?missing\w*|placeholder\w*|nullimage)$", re.I)


def ghosts_kind(name):
    """cryptid / drill / hive / operator / weapon / prop, by the asset's own name"""
    return next((k for k, rx in GHOST_KINDS if re.search(rx, name, re.I)), "prop")


def is_graywolf(p):
    """a map as GrayWolf writes it: <map>.glb with <map>.materials.json beside it"""
    return p.lower().endswith(".glb") and os.path.isfile(os.path.splitext(p)[0] + ".materials.json")


def ghosts_folder(folder):
    """what lies in an export folder -> {maps, entities, models, anims, sounds, pictures, materials}. Reads names and the small text lists only"""
    if not os.path.isdir(folder):
        raise SourceError("the export folder is not there: %s" % folder)
    r = {"root": os.path.abspath(folder), "maps": {}, "entities": {}, "models": {}, "anims": {}, "sounds": {}, "pictures": {}, "materials": {}}
    rank = {".cast": 0, ".semodel": 1, ".xmodel_export": 2}
    for d, ds, fs in os.walk(folder):
        ds[:] = sorted(q for q in ds if not q.startswith((".", "_bw")) and q != "zombies")          # not into our own results
        for f in sorted(fs):
            p, (stem, ext) = os.path.join(d, f), os.path.splitext(f)
            ext, low = ext.lower(), stem.lower()
            if ext == ".obj":
                if is_husky(p):
                    r["maps"].setdefault(low, p)
            elif ext == ".glb":
                if is_graywolf(p):                               # it also has the lights and the moving parts, so it goes before Husky's
                    r["maps"][low] = p
            elif ext in rank:
                lod = re.search(r"_lod(\d+)$", low)
                key = re.sub(r"_lod\d+$", "", low)
                new = (int(lod[1]) if lod else 0, rank[ext], p)
                if key not in r["models"] or new < r["models"][key]:
                    r["models"][key] = new
            elif ext == ".seanim":
                r["anims"][low] = p
            elif ext in (".wav", ".flac", ".mp3", ".ogg"):
                r["sounds"][os.path.relpath(p, folder).lower().replace(os.sep, "/")] = p
            elif ext in PICTURES:
                r["pictures"].setdefault(low, p)
            elif f.lower().endswith("_images.txt"):
                with open(p, encoding="utf-8", errors="replace") as fh:
                    rows = [q.strip().split(",", 1) for q in fh if "," in q]
                if rows and rows[0][0].lower() == "semantic":
                    r["materials"][low[:-len("_images")]] = {a.strip().lower(): os.path.splitext(os.path.basename(b.strip().replace("\\", "/")))[0].lower() for a, b in rows[1:]}
            elif re.search(r"_lod\d+\.materials\.json$", f, re.I):       # GrayWolf: the materials of one model
                try:
                    with open(p, encoding="utf-8") as fh:
                        rows = json.load(fh)["materials"]
                    for q in rows:
                        r["materials"].setdefault(q["name"].lower(), {s: os.path.splitext(os.path.basename(q[k]["path"]))[0].lower() for s, k in (("colormap", "albedo"), ("normalmap", "normal"), ("specularmap", "specular")) if (q.get(k) or {}).get("path")})
                except (ValueError, KeyError, TypeError, AttributeError):
                    r.setdefault("damaged", []).append(p)
            else:
                m = re.match(r"((?:mp|sp|zm|so)_\w+?)(?:_map_ents\.txt|_mapents\.txt|\.map_ents)$", f, re.I)
                if m:
                    r["entities"][m[1].lower()] = p
    r["models"] = {k: v[2] for k, v in r["models"].items()}
    return r


def ghosts_report(r):
    """the folder in words: what can be used and what is still missing"""
    import collections
    kinds = collections.Counter(ghosts_kind(m) for m in r["models"])
    return {"schema": "blackwing_ghosts_folder/1", "root": r["root"],
            "maps": {m: {"mesh": p, "entities": r["entities"].get(m), "ready": m in r["entities"]} for m, p in sorted(r["maps"].items())},
            "entity_lists_without_mesh": sorted(set(r["entities"]) - set(r["maps"])), "models": dict(sorted(kinds.items())),
            "assets": {k: sorted(m for m in r["models"] if ghosts_kind(m) == k) for k in ("cryptid", "drill", "hive", "operator", "weapon")},
            "animations": len(r["anims"]), "sounds": len(r["sounds"]), "pictures": len(r["pictures"]), "materials": len(r["materials"]),
            "evidence": "files only; no game was read"}


def ghosts_maps(folder):
    """{mp_x: its Husky .obj or GrayWolf .glb}: the Ghosts maps of an export folder that can be made into Zombies maps (mesh AND entity list)"""
    if not os.path.isdir(folder):
        return {}
    r = ghosts_folder(folder)
    return {m: p for m, p in r["maps"].items() if m.startswith("mp_") and (m in r["entities"] or find_entities(p, m))}


def read_husky(path):
    """-> [(material, corners, normals, uv, triangles)] in inches with the front of every face on the side of its normals, {material: {slot: picture}}"""
    import numpy as np
    rows, cur, groups = {"v": [], "vn": [], "vt": []}, "?", {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            k, _, rest = line.partition(" ")
            if k in rows:
                rows[k].append(rest)
            elif k == "f":
                groups.setdefault(cur, []).append(rest)
            elif k == "usemtl":
                cur = rest.strip()
    if not rows["v"] or not groups:
        raise SourceError("%s has no surfaces" % path)
    V, N, T = (np.array(" ".join(rows[k]).split(), float).reshape(len(rows[k]), -1 if rows[k] else 3) for k in ("v", "vn", "vt"))
    if not np.isfinite(V).all():
        raise SourceError("%s has corners that are no numbers" % path)
    out = []
    for m, fs in groups.items():
        parts = [re.split(r"\s+", f.strip()) for f in fs]
        if any(len(p) != 3 for p in parts):                     # Husky writes triangles only; a changed file may have more
            parts = [[p[0], p[i], p[i + 1]] for p in parts for i in range(1, len(p) - 1)]
        c = np.array([[int(x or 0) for x in (q.split("/") + ["", ""])[:3]] for p in parts for q in p], np.int64)
        for col, a in zip((0, 1, 2), (V, T, N)):
            c[:, col] = np.where(c[:, col] < 0, len(a) + c[:, col], c[:, col] - 1)
        if c[:, 0].min() < 0 or c[:, 0].max() >= len(V):
            raise SourceError("%s: a face names a corner that is not there" % path)
        u, f = np.unique(c, axis=0, return_inverse=True)
        f = f.reshape(-1, 3)
        v = V[u[:, 0]] * TO_INCH["cm"]
        fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        if len(N) and u[:, 2].min() >= 0:
            n = N[u[:, 2]]
            if (np.einsum("ij,ij->i", fn, n[f].sum(1)) < 0).sum() > len(f) / 2:
                f = f[:, [0, 2, 1]]
        else:
            n = np.zeros_like(v)
            for i in range(3):
                np.add.at(n, f[:, i], fn)
        n = n / (np.linalg.norm(n, axis=1)[:, None] + 1e-12)
        uv = np.c_[T[u[:, 1], 0], 1 - T[u[:, 1], 1]] if len(T) and u[:, 1].min() >= 0 else np.zeros((len(v), 2))
        out.append((m, v, n, uv, f))
    mats, cur = {}, None
    mtl = os.path.splitext(path)[0] + ".mtl"
    if os.path.isfile(mtl):
        slot = {"map_kd": "colormap", "map_bump": "normalmap", "map_ks": "specularmap"}
        with open(mtl, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                k, _, rest = line.strip().partition(" ")
                if k == "newmtl":
                    cur = mats.setdefault(rest.strip().lower(), {})
                elif k.lower() in slot and cur is not None and rest.strip():
                    cur[slot[k.lower()]] = os.path.splitext(os.path.basename(rest.strip().replace("\\", "/")))[0].lower()
    return out, mats


def ghosts_pictures(material, r, mats=None):
    """{colormap / normalmap / specularmap: (picture name, file or None, "ok" | "placeholder" | "missing")} of one material"""
    names = dict((mats or {}).get(material.lower(), {}))
    names.update({k: v for k, v in r["materials"].get(material.lower(), {}).items()})
    out = {}
    for slot, keys in (("colormap", ("colormap", "diffusemap", "basecolormap", "colormap00")), ("normalmap", ("normalmap",)), ("specularmap", ("specularmap", "speccolormap"))):
        n = next((names[k] for k in keys if names.get(k)), None)
        if not n:
            continue
        f = r["pictures"].get(n)
        out[slot] = (n, f, "placeholder" if NOTHING_RX.search(n) else "ok" if f else "missing")
    return out


def ghosts_model(path):
    """a Greyhound model as [(material, corners, normals, uv, triangles)] in inches"""
    import numpy as np
    if path.lower().endswith(".xmodel_export"):
        rows = [(m.name, np.array(m.v, float), None, None, np.array(m.f, np.int64)) for m in read_xmodel_export(path)]
    else:
        import bw_operator_rig as RIG
        _b, ms = RIG.read_model(path)
        rows = [(m["m"] or "?", m["vp"].astype(float) * TO_INCH["cm"], m["vn"].astype(float), m["u0"].astype(float), m["f"]) for m in ms if len(m["f"])]
    out = []
    for mat, v, n, uv, f in rows:
        fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        if n is None:
            n = np.zeros_like(v)
            for i in range(3):
                np.add.at(n, f[:, i], fn)
        elif (np.einsum("ij,ij->i", fn, n[f].sum(1)) < 0).sum() > len(f) / 2:
            f = f[:, [0, 2, 1]]
        out.append((mat, v, n / (np.linalg.norm(n, axis=1)[:, None] + 1e-12), uv if uv is not None else np.zeros((len(v), 2)), f))
    return out


def ghosts_import(name, path, out, folder=None, log=print):
    """one Ghosts map -> <out>/<zm_x>.glb + .materials.json + .map_ents + .mp_source.json, the same four files map_port/mp_source.py
    writes for a BO3 map, so every later step is shared. path = its Husky .obj. Nothing is taken out here: mp_to_zm.py does that, in
    the way that is chosen there (preserve / zombies). A GrayWolf .glb has the right shape already: it is taken over as it is, with
    the models of the entity list added. -> the .glb"""
    import collections
    import numpy as np
    import mp_to_zm as Z
    from map_port import mp_source as S
    from handoff_standard import euler_matrix
    zm, name = Z.zm_name(name), name.lower()
    if folder is None:                                           # the top of the export folder: where exported_maps or entities lies
        d = os.path.dirname(os.path.abspath(path))
        folder = d
        for _i in range(6):
            if any(os.path.isdir(os.path.join(d, q)) for q in ("exported_maps", "exported_files", "entities", "models")):
                folder = d
                break
            d = os.path.dirname(d)
    r = ghosts_folder(folder)
    lst = next((q for q in [os.path.splitext(path)[0] + ".map_ents"] if os.path.isfile(q)), None) or r["entities"].get(name) or find_entities(path, name)
    if not lst:
        raise SourceError("%s has no entity list. Husky writes none: put %s_map_ents.txt into %s" % (name, name, os.path.join(folder, "entities")))
    with open(lst, encoding="utf-8", errors="replace") as fh:
        ents = resolve_numbered_keys(parse_entities(fh.read()))
    iw6 = any(e.get("_iw6") for e in ents)
    if not ents or not any(e.get("classname") == "worldspawn" for e in ents):
        raise SourceError("%s is no entity list of a map" % lst)
    wolf = is_graywolf(path)
    g = Wolf(path, {e["model"][1:] for e in ents if e.get("model", "").startswith("*") and Z.LUNG.search(e.get("targetname", ""))}) if wolf else S.Glb()
    surf, mats = ([(m.name, m.v, None, None, m.f) for m in Z.glb_meshes(path, g.renamed, ents) if m.kind == "world"], {}) if wolf else read_husky(path)
    hit = spawn_floor([(v, f) for _m, v, _n, _u, f in surf], ents)
    if hit is not None and hit < .5:
        raise SourceError("only %.0f%% of the spawn places of %s lie on the mesh: they are not from the same map" % (100 * hit, os.path.basename(lst)))
    for m, v, n, uv, f in () if wolf else surf:
        g.node("world/" + m, g.mesh("world/" + m, [(m, v, n, uv, f)]))
    clips = player_clips(path) if wolf else None
    if clips:
        v, n = np.concatenate([q[0] for q in clips]), np.concatenate([q[1] for q in clips])
        g.node("world_clip/bw_clip_player", g.mesh("world_clip/bw_clip_player", [("bw_clip_player", v, n, np.zeros((len(v), 2)), np.arange(len(v)).reshape(-1, 3))]), np.eye(4))
    # models of the map: Husky's .map has the still ones, the entity list the moving ones
    todo = []
    mp = os.path.splitext(path)[0] + ".map"
    if os.path.isfile(mp) and not wolf:
        with open(mp, encoding="utf-8", errors="replace") as fh:
            todo += [e for e in parse_entities(fh.read()) if e.get("classname") == "misc_model"]
    profile = Z.profile_of(name, ents)
    todo += [e for e in ents if e.get("classname") in ("script_model", "dyn_model") and e.get("model") and not e["model"].startswith("*") and not Z.reason_to_drop(e, profile)]
    shape, placed, missing, bad = {}, 0, collections.Counter(), {}
    for e in todo:
        k = os.path.splitext(os.path.basename(e.get("model", "").replace("\\", "/")))[0].lower()
        if k and k not in shape:
            shape[k] = None
            if k in r["models"]:
                try:
                    prims = [(m + SOFT if SOFT_RX.search(m) else m, *q) for m, *q in ghosts_model(r["models"][k])]      # leaves of a new model stop nobody either, as in Wolf.soften
                    shape[k] = g.mesh(k, prims) if prims else None
                except (SourceError, OSError, ValueError, KeyError, struct.error) as ex:
                    bad[k] = "%s: %s" % (type(ex).__name__, str(ex)[:80])
        if not k or shape[k] is None:
            missing[k or "?"] += 1
            continue
        M = np.eye(4)
        M[:3, :3] = euler_matrix(S.vec(e.get("angles"))) * float(e.get("modelscale") or 1)
        M[:3, 3] = S.vec(e.get("origin"))
        e["bw_mesh"] = "smodel_%d" % (g.first + placed if wolf else placed)       # mp_to_zm must find the shape of a gate again
        g.node(e["bw_mesh"], shape[k], M)
        placed += 1
    # pictures
    os.makedirs(out, exist_ok=True)
    img, rows, flags = os.path.join(os.path.dirname(out), "images"), [], {}
    os.makedirs(img, exist_ok=True)
    for m in g.mat:
        if m == "bw_clip_player":                                # solid but never drawn, like the clips map_port/mp_source.py writes
            rows.append({"name": m, "alpha": "blend", "bw_collision": True})
            continue
        if wolf and m in g.rows:                                 # GrayWolf's own row, its pictures stay where they are
            q = g.rows[m]
            c = (q.get("albedo") or {}).get("path")
            flags[m] = {"colormap": "missing" if not c or not os.path.isfile(c) else "placeholder" if NOTHING_RX.search(os.path.splitext(os.path.basename(c))[0]) else "ok"}
            rows.append(q)
            continue
        old = m[:-len(SOFT)] if m.endswith(SOFT) else m          # its pictures are listed under the name it had
        q = {"name": m, "alpha": "cutout" if CUTOUT_RX.search(old) else "opaque", "metalness_value": 0.0, "roughness_value": 0.6}
        pics = ghosts_pictures(old, r, mats)
        c = pics.get("colormap")
        if c and c[2] == "ok":
            f = "%s_%08x.png" % (re.sub(r"[^a-z0-9_]+", "_", c[0]), S.hash_of(c[1].lower()))
            if S._safe_picture((c[1], os.path.join(img, f))):
                q["albedo"] = {"path": "../images/" + f}
            else:
                pics["colormap"] = (c[0], c[1], "missing")
        flags[m] = {s: v[2] for s, v in pics.items()} or {"colormap": "missing"}
        flags[m].setdefault("colormap", "missing")
        q["source_pictures"] = {s: {"name": v[0], "path": v[1], "state": v[2]} for s, v in pics.items()}
        if "albedo" not in q:
            q["alpha"] = "opaque"
        if old != m and "shadow_caster" in old.lower():          # never seen in Ghosts, only its shadow
            q["alpha"] = "blend"
        rows.append(q)
    base = os.path.join(out, zm)
    g.write(base + ".glb")
    S._json(base + ".materials.json", {"adapter": "iw6", "format": "greyhound-materials", "game": "iw6", "materials": rows})
    S.write_ents(base + ".map_ents", [{k: v for k, v in e.items() if not k.startswith("_")} for e in ents])
    nopic = sorted(m for m, q in flags.items() if q["colormap"] != "ok")
    n_brush = sum(e.get("model", "").startswith("*") for e in ents)
    info = {"schema": S.SCHEMA, "game": "iw6" if iw6 else "other", "map_from": name, "map_to": zm, "source": os.path.relpath(path, folder).replace(os.sep, "/"), "entity_list": os.path.relpath(lst, folder).replace(os.sep, "/")
            if os.path.splitdrive(lst)[0] == os.path.splitdrive(os.path.abspath(folder))[0] else lst,
            "missing_models": dict(missing.most_common()), "unreadable_models": bad, "no_picture": nopic, "picture_states": flags,
            "exporter": "GrayWolf" if wolf else "Husky", "brush_models": {"count": n_brush, "in_file": g.brushes, "note": "Moving parts stand in the file as brushmodel_<number>. A number without a mesh was an invisible clip in Ghosts"} if wolf else {"count": n_brush, "note": "Husky writes no separate shapes for moving brushes (doors, lifts). They may lie at the zero point of the map or be missing: look there first"},
            "gates": g.gates if wolf else {}, "spawns_on_mesh": hit, "solid_by_colour_name": g.renamed if wolf else {}, "player_clips": None if clips is None else len(clips), "counts": {"entities": len(ents), "surfaces": len(surf), "props": placed + (g.first if wolf else 0), "props_missing": sum(missing.values()), "materials": len(rows), "triangles_in_file": g.tris},
            "evidence": "offline files only; nothing was run in Ghosts or BO7"}
    S._json(base + ".mp_source.json", info)
    placed += g.first if wolf else 0
    if wolf and g.renamed:
        log("   %d surfaces with light or vista in their name are floor or rock, they count as solid" % len(g.renamed))
    if wolf and g.soft:
        log("   %d surfaces of plants, tissue, dust, light or water are drawn but not solid (%d of the map itself)" % (g.soft, g.thin))
    if clips is not None:
        log("   %d invisible walls that stop players are in the map" % len(clips))
    log("   %s -> %s: %d surfaces, %d props (%d places have no file), %d of %d materials without their picture, %.0f%% of the spawn places on the mesh" % (
        name, zm, len(surf), placed, sum(missing.values()), len(nopic), len(rows), 100 * (hit if hit is not None else 0)))
    return base + ".glb"


# leaves and grass on models: drawn, but you walk through them. The converter knows that kind of surface by the word curtain_cloth in
# its name (bo3_solid_map.SKIP), so they get it. Bark, logs and stumps have other materials and stay solid
GATE_RX = re.compile(r"(?<![a-z])(?:door(?!_?frame|way)|gate(?!_?(?:frame|post))|blocker|force_?field|roadblock)", re.I)
SOFT, SOFT_RX = "_curtain_cloth", re.compile(r"foliage|grass|shrub|fern|flower|(^|_)ivy|weed|canopy|shadow_caster|bush|brush_|leaf|leaves|(^|_)vine|tree_line|root_cutout|trenchroots", re.I)
PLAYER_CLIP = 0x10000                                            # content bit "stops players" of the IW engine


def brush_faces(sides):
    """a brush as its planes [nx, ny, nz, d, ...] (inside: n*x <= d) -> (corners, triangles), fronts outward; None = no body"""
    import numpy as np
    P = np.array([q[:4] for q in sides], float)
    v, f = [], []
    for i, (nx, ny, nz, d) in enumerate(P):
        n = np.array([nx, ny, nz])
        a = np.cross(n, (0, 0, 1.0) if abs(nz) < .9 else (1.0, 0, 0))
        a /= np.linalg.norm(a)
        b, o = np.cross(n, a), n * d
        q = [o + 2e5 * (s * a + u * b) for s, u in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for j, w in enumerate(P):
            if j == i or not q:
                continue
            h, new = [float(w[:3] @ x - w[3]) for x in q], []
            if j < i and np.allclose(w, P[i], atol=.002):          # the same plane twice: only the first counts
                q = []
                break
            for k in range(len(q)):
                m = k - 1
                if (h[k] > .01) != (h[m] > .01):
                    new.append(q[m] + (q[k] - q[m]) * min(1.0, max(0.0, h[m] / (h[m] - h[k]))))        # an edge that nearly lies in the plane must not shoot past its end
                if h[k] <= .01:
                    new.append(q[k])
            q = new
        if len(q) >= 3:
            f += [(len(v), len(v) + k, len(v) + k + 1) for k in range(1, len(q) - 1)]
            v += q
    return (np.array(v), np.array(f, np.int64)) if len(f) >= 4 else None


def player_clips(path):
    """the invisible walls that hold players inside a map, from GrayWolf's <map>_collision.json -> [(corners, normals, triangles)].
    Without them a map has no edge: every roof and hill behind the play area counts as floor"""
    import numpy as np
    p = os.path.splitext(path)[0] + "_collision.json"
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as fh:
        c = json.load(fh)
    if c.get("format") != "graywolf-collision":
        raise SourceError("%s is no GrayWolf collision file" % p)
    out = []
    for b in c.get("brushes", []):
        if b["contents"] & PLAYER_CLIP:
            q = brush_faces(b["sides"])
            if q:
                v, f = q
                n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
                n = np.repeat(n / (np.linalg.norm(n, axis=1)[:, None] + 1e-12), 3, 0)
                out.append((v[f].reshape(-1, 3), n, np.arange(3 * len(f)).reshape(-1, 3)))
    return out


class Wolf:
    """a GrayWolf map file that gets a few models more; the same four calls as the writer in map_port/mp_source.py"""
    def __init__(self, path, tissue=()):
        import mp_to_zm as Z
        self.Z, self.air, src = Z, set(), os.path.dirname(os.path.abspath(path))
        self.doc, self.buf = Z.read_glb(path)
        full = lambda q: {k: os.path.normpath(os.path.join(src, v)) if k == "path" and isinstance(v, str) else full(v) for k, v in q.items()} if isinstance(q, dict) else [full(v) for v in q] if isinstance(q, list) else q
        with open(os.path.splitext(path)[0] + ".materials.json", encoding="utf-8") as fh:
            self.rows = {q["name"]: full(q) for q in json.load(fh)["materials"]}
        for im in self.doc.get("images", []):
            if im.get("uri") and not im["uri"].startswith("data:"):
                im["uri"] = os.path.normpath(os.path.join(src, im["uri"])).replace(os.sep, "/")
        names = [n.get("name") or "" for n in self.doc["nodes"]]
        self.first = 1 + max((int(m[1]) for m in (re.match(r"smodel_(\d+)", n) for n in names) if m), default=-1)
        self.colour_names(os.path.splitext(path)[0] + "_collision.json")
        self.soften(tissue)
        me = self.doc["meshes"]                                  # still models that may shut a way: mp_to_zm.barriers measures which do
        self.gates = {n["name"]: me[n["mesh"]].get("name") or "" for n in self.doc["nodes"] if "mesh" in n and (n.get("name") or "").startswith("smodel_") and GATE_RX.search(me[n["mesh"]].get("name") or "")}
        self.brushes = len({n.split("/")[0] for n in names if n.startswith("brushmodel_")})
        root = self.doc["scenes"][self.doc.get("scene", 0)]["nodes"]
        self.top = self.doc["nodes"][root[0]].setdefault("children", []) if len(root) == 1 and "mesh" not in self.doc["nodes"][root[0]] else root
        self.tris = sum(self.doc["accessors"][q["indices"]]["count"] // 3 for m in self.doc["meshes"] for q in m["primitives"] if "indices" in q)

    @property
    def mat(self):
        return [m["name"] for m in self.doc["materials"]]

    def colour_names(self, collision):
        """the converter takes no surface as floor that has light_ (a lamp) or vista (far scenery) in its name. In Ghosts asphalt_road_light_01
        is a light grey road and ag_rock_light_01 a rock: the first real map had holes in its main road. A surface that is solid in the game,
        or a "light" on a model that is no lamp, gets the word broken up"""
        solid, self.air = set(), set()                           # air: dust, light beams, water. The game itself lets everybody through
        if os.path.isfile(collision):
            with open(collision, encoding="utf-8") as fh:
                rows = json.load(fh).get("materials", [])
            solid = {n.lower() for n, bits in rows if bits & 1}
            self.air = {n.lower() for n, _bits in rows} - solid
        ms, where = self.doc["materials"], {}
        for n in self.doc["nodes"]:
            if "mesh" in n:
                me = self.doc["meshes"][n["mesh"]]
                for q in me["primitives"]:
                    if "material" in q:
                        where.setdefault(ms[q["material"]]["name"], set()).add(None if (n.get("name") or "").startswith(("world", "terrain", "brushmodel")) else (me.get("name") or "").lower())
        self.renamed = {}
        for m, on in where.items():
            low = m.lower()
            if any(w in low for w in ("sky", "fog", "decal")) or not any(w in low for w in ("light_", "vista")):
                continue
            if low in solid if None in on else "light_" in low and "vista" not in low and not any("light" in k or "lamp" in k for k in on):
                self.renamed[m] = re.sub("vista", "vsta", re.sub("light_", "lite_", m, flags=re.I), flags=re.I)
        taken = {m["name"] for m in ms}
        self.renamed = {a: b for a, b in self.renamed.items() if b not in taken}
        for m in ms:
            if m["name"] in self.renamed:
                new = self.renamed[m["name"]]
                if m["name"] in self.rows:
                    self.rows[new] = dict(self.rows.pop(m["name"]), name=new)
                m["name"] = new
        for q in self.doc["nodes"] + self.doc["meshes"]:
            k, _, m = (q.get("name") or "").partition("/")
            if m in self.renamed:
                q["name"] = k + "/" + self.renamed[m]

    def soften(self, tissue=()):
        """plants must not stop anybody: with their leaves solid a forest floor falls into a hundred pieces. The same for the tissue round
        the hives (numbers of the moving parts): it lies across the roads, and no script takes it away here when a hive dies"""
        ms, new = self.doc["materials"], {}
        used = {n["mesh"] for n in self.doc["nodes"] if "mesh" in n and (n.get("name") or "").startswith(("smodel_", "dynent_"))}
        grown = {n["mesh"] for n in self.doc["nodes"] if "mesh" in n and (n.get("name") or "").startswith("brushmodel_") and n["name"].split("/")[0][11:] in tissue}
        air = {n["mesh"] for n in self.doc["nodes"] if "mesh" in n and (n.get("name") or "").startswith("world/")} - used - grown
        self.soft, self.tissue, self.thin = 0, len(tissue), 0
        for i in sorted(used | grown | air):
            for q in self.doc["meshes"][i]["primitives"]:
                m = ms[q["material"]]["name"] if "material" in q else ""
                if not m or m.endswith(SOFT) or not (m.lower() in self.air if i in air else i in grown or SOFT_RX.search(m)):
                    continue
                self.thin += i in air
                if m not in new:
                    new[m] = len(ms)
                    ms.append(dict(ms[q["material"]], name=m + SOFT))
                    if m in self.rows:                        # a shadow caster is never seen in Ghosts, only its shadow
                        self.rows[m + SOFT] = dict(self.rows[m], name=m + SOFT, **({"alpha": "blend"} if "shadow_caster" in m.lower() else {}))
                q["material"] = new[m]
                self.soft += 1

    def mesh(self, name, prims):
        """all surfaces of one model in one mesh; add_mesh makes a node for each, those are taken back"""
        keep, first = len(self.doc["nodes"]), len(self.doc["meshes"])
        for m, v, n, uv, f in prims:
            self.Z.add_mesh(self.doc, self.buf, name, v, f, m, uv, n)
            self.tris += len(f)
        del self.doc["nodes"][keep:]
        self.doc["meshes"][first]["primitives"] = [q for m in self.doc["meshes"][first:] for q in m["primitives"]]
        del self.doc["meshes"][first + 1:]
        return first

    def node(self, name, mesh, M):
        self.top.append(len(self.doc["nodes"]))
        self.doc["nodes"].append({"name": name, "mesh": mesh, "matrix": [float(q) for q in M.T.reshape(-1)]})

    def write(self, path):
        self.Z.save_glb(path, self.doc, self.buf)


def spawn_floor(parts, ents):
    """the share of the spawn places with a face from 100 below to 24 above them; None = under 4 spawn places"""
    import numpy as np
    import mp_to_zm as Z
    pt = np.array([s[0] for s in Z.spots_of(ents)], float)
    if len(pt) < 4:
        return None
    ok = np.zeros(len(pt), bool)
    T = np.concatenate([v[f] for v, f in parts])
    lo, hi = T.min(1), T.max(1)
    for i, p in enumerate(pt):
        t = T[(lo[:, 0] <= p[0]) & (hi[:, 0] >= p[0]) & (lo[:, 1] <= p[1]) & (hi[:, 1] >= p[1]) & (lo[:, 2] <= p[2] + 24) & (hi[:, 2] >= p[2] - 100)]
        if not len(t):
            continue
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        keep = np.abs(d) > 1e-6
        a, b, c, d = a[keep], b[keep], c[keep], d[keep]
        u = ((b[:, 1] - c[:, 1]) * (p[0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (p[1] - c[:, 1])) / d
        w = ((c[:, 1] - a[:, 1]) * (p[0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (p[1] - c[:, 1])) / d
        z = u * a[:, 2] + w * b[:, 2] + (1 - u - w) * c[:, 2]
        ok[i] = ((u > -1e-6) & (w > -1e-6) & (u + w < 1 + 1e-6) & (z <= p[2] + 24) & (z >= p[2] - 100)).any()
    return float(ok.mean())


def ghosts_convert(folder, out, only=None, extinction="preserve", zones=0, assets=True, log=print):
    """a whole export folder: every map with a mesh and an entity list -> Zombies; operators, weapons, Cryptids, drill and hive -> checked
    files with DDS pictures. What is missing is written down, never made up. -> the summary (also <out>/ghosts_import.json)"""
    import mp_to_zm as Z
    r = ghosts_folder(folder)
    rep = ghosts_report(r)
    os.makedirs(out, exist_ok=True)
    todo = {m: p for m, p in r["maps"].items() if m.startswith("mp_") and (not only or m in only)}
    res = {}
    for m, p in sorted(todo.items()):
        t0 = time.time()
        try:
            zm = Z.zm_name(m)
            glb = ghosts_import(m, p, os.path.join(out, m, "source", "maps"), folder, log)
            q = Z.scaffold_folder(os.path.dirname(glb), zm, os.path.join(out, m, "zombies"), zones=zones, mode=extinction, log=log)[2]
            res[m] = {"name": zm, "result": q["report"]["result"], "failed": [x["check"] for x in q["report"]["rows"] if x["ok"] is False], "report": os.path.join(q["folder"], "tour_report.md"),
                      "handoff": q["handoff"], "source": glb, "extinction": extinction if m.startswith("mp_alien_") else None}
        except (SourceError, Z.PlanError) as e:
            res[m] = {"result": "STOPPED", "why": str(e)}
            log("%s: %s" % (m, e))
        res[m]["seconds"] = round(time.time() - t0)
    rep["zombies"] = res
    if assets and any(rep["assets"].values()):
        import bw_operator_rig as RIG
        rep["rigs"] = RIG.port_ghosts(r, os.path.join(out, "assets"), log)
    if not todo:
        log("no Husky or GrayWolf map (mp_*) is in %s yet" % folder)
    with open(os.path.join(out, "ghosts_import.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    return rep


# ===================================================================================================== CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Map Maker: read the exports of public game-asset tools")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tools")
    t.add_argument("--json", action="store_true")
    d = sub.add_parser("detect")
    d.add_argument("path")
    d.add_argument("--json", action="store_true")
    c = sub.add_parser("convert")
    c.add_argument("path")
    c.add_argument("--source", default="auto", choices=sorted(SOURCES))
    c.add_argument("--name")
    c.add_argument("--out")
    c.add_argument("--models", action="append", default=[], help="folder of exported models (repeatable)")
    c.add_argument("--units", default="auto", choices=["auto", "m", "cm", "mm", "in"])
    c.add_argument("--model-units", default="auto", choices=["auto", "m", "cm", "mm", "in"])
    c.add_argument("--up", default="auto", choices=["auto", "y", "z", "ue"])
    c.add_argument("--scale", type=float, default=1.0)
    c.add_argument("--keep-sky", action="store_true")
    c.add_argument("--min-prop", type=float, default=8.0)
    c.add_argument("--no-markers", action="store_true")
    c.add_argument("--no-crop", action="store_true")
    c.add_argument("--mirror-y", action="store_true")
    c.add_argument("--blender", default="")
    c.add_argument("--mode", default="copy", choices=["copy", "zm"], help="zm: make a Zombies map out of a Multiplayer / Extinction map")
    c.add_argument("--entities", help="the map's entity list when it is not next to the mesh (map_ents text)")
    c.add_argument("--extinction", default="preserve", choices=["preserve", "zombies"], help="with --mode zm on mp_alien_* maps: "
                   "preserve keeps hive, drill, barrier and Cryptid anchors as data in entities.json; zombies leaves them out")
    c.add_argument("--zones", type=int, default=0, help="with --mode zm: how many zones (default: by size)")
    g = sub.add_parser("ghosts", help="a folder with Husky / Greyhound or GrayWolf exports of Call of Duty: Ghosts")
    g.add_argument("folder")
    g.add_argument("--out", help="make the Zombies maps and the checked models here; without it the folder is only listed")
    g.add_argument("--map", action="append", help="only this map (repeatable)")
    g.add_argument("--extinction", default="preserve", choices=["preserve", "zombies"])
    g.add_argument("--zones", type=int, default=0)
    g.add_argument("--no-assets", action="store_true", help="maps only")
    a = ap.parse_args(argv)
    if a.cmd == "ghosts":
        try:
            rep = ghosts_convert(a.folder, a.out, a.map, a.extinction, a.zones, not a.no_assets) if a.out else ghosts_report(ghosts_folder(a.folder))
        except (SourceError, OSError, ValueError, struct.error, KeyError) as e:
            print("ERROR: %s" % e)
            return 1
        print(json.dumps(rep, indent=1))
        return 0 if all(q["result"] == "PASS" for q in rep.get("zombies", {}).values()) else 3
    if a.cmd == "tools":
        if a.json:
            print(json.dumps({k: {"label": v[0], "engine": v[1], "how": v[2], "pick": v[3]} for k, v in SOURCES.items()}, indent=1))
        else:
            for k, v in SOURCES.items():
                print("%-13s %-10s %s" % (k, v[1], v[0]))
        return 0
    if a.cmd == "detect":
        r = detect(a.path)
        print(json.dumps(r, indent=1) if a.json else "source=%s main=%s %s" % (r["source"], r["main"], " ".join(r["notes"])))
        return 0 if r["source"] else 2
    try:
        r = convert(a.path, a.source, a.name, a.out, a.models, a.units, a.up, a.scale, a.keep_sky, a.min_prop,
                    not a.no_markers, not a.no_crop, a.mirror_y, a.blender, a.model_units, mode=a.mode, entities=a.entities,
                    zones=a.zones, extinction=a.extinction)
    except (SourceError, OSError, ValueError, struct.error, KeyError) as e:
        print("ERROR: %s" % e)
        return 1
    print("RESULT_OBJ=%s" % r["obj"])
    print("RESULT_MARKERS=%s" % (r["markers"] or ""))
    print("RESULT_UNITS=%s" % r["units"])
    print("RESULT_UP=%s" % r["up"])
    print("RESULT_GROUND=%s" % r.get("ground_plane", "auto"))
    print("RESULT_SOURCE=%s" % r["source"])
    if r.get("zombies"):
        print("RESULT_NAME=%s" % r["zombies"]["name"])
        print("RESULT_TOUR=%s" % r["zombies"]["tour"])
        print("RESULT_REPORT=%s" % r["zombies"]["report"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
