"""weapon_extract2.py - glTF/GLB binary decode + a real FBX reader for the weapon extractor.

Companion to tools_src/tools/weapon_source_extractor.py (upgrade #2). It finishes
the two halves that extractor left as a stub / JSON-only:

  * glTF / GLB: full binary decode. GLB JSON + BIN chunks, .gltf with an external
    .bin or a data: URI, every accessor component type (5120/5121/5122/5123/5125/
    5126) and type (SCALAR/VEC2/VEC3/VEC4/MAT4), indexed and non-indexed
    primitives, multiple meshes / primitives, material / texture / image names.
    Skins (joint node names, JOINTS_0/WEIGHTS_0 presence) and animations
    (names, channel/sampler counts) are INVENTORIED, not converted: no rig is
    retargeted and no animation curve is turned into a BO7 animation.
  * FBX: a real reader, binary and ASCII. Binary node records (32-bit and
    64-bit/FBX 7.5+ layouts), typed properties including float/double/int
    arrays (raw and zlib-compressed), Geometry Vertices / PolygonVertexIndex /
    LayerElementNormal / LayerElementUV (ByPolygonVertex Direct + IndexToDirect,
    and ByVertice), Model nodes (LimbNode joints inventoried, not retargeted),
    Material names, and AnimationStack/Layer presence. ASCII FBX parses the
    same arrays out of Geometry blocks. A file it cannot parse returns an
    honest error (UnsupportedFormat / ParseError) - it never invents geometry.
  * CAST: still geometry/materials only, delegated to prop_match.read_cast
    when that module is importable; otherwise honestly unavailable.
  * OBJ: small stdlib reader, so this module also works standalone.

Everything is read-only and offline. Nothing here loads anything into BO7,
retargets a rig, converts an animation, invents weapon stats, or touches a
game / Kronos binary. Kronos v1.42 cannot load new models, so the bundles
this feeds are loader-ready data waiting for a supported loader, not
in-game weapons.

Usage (py -3.12):
    py -3.12 weapon_extract2.py read <file.glb|.gltf|.fbx|.obj|.cast> [--json]
    py -3.12 weapon_extract2.py inventory <file> [--json]
    py -3.12 weapon_extract2.py scan <folder> [--out <dir>]
"""
import argparse
import base64
import json
import math
import os
import re
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

VERSION = "0.2.0"

# ---------------------------------------------------------------- errors
class UnsupportedFormat(Exception):
    """The file is a format (or a corner of one) this reader does not support."""


class ParseError(Exception):
    """The file claims to be a supported format but cannot be parsed."""


# ---------------------------------------------------------------- shared output
def empty_result(fmt, path):
    return {
        "format": fmt, "path": os.path.basename(path),
        "positions": [], "uvs": [], "normals": [], "tris": [],
        "materials": [], "textures": [], "images": [],
        "meshes": [], "nodes": [], "skins": [], "animations": [],
        "skeleton": [], "unsupported": [],
    }


def describe(d, name):
    """Bounds / counts for a reader result. tris are (i0, i1, i2) triples."""
    V = d.get("positions") or []
    tris = d.get("tris") or []
    if V:
        xs = [v[0] for v in V]
        ys = [v[1] for v in V]
        zs = [v[2] for v in V]
        size = [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)]
        lo = [min(xs), min(ys), min(zs)]
        hi = [max(xs), max(ys), max(zs)]
    else:
        size = [0.0, 0.0, 0.0]
        lo = [0.0, 0.0, 0.0]
        hi = [0.0, 0.0, 0.0]
    return {"size": size, "lo": lo, "hi": hi, "tris": len(tris),
            "verts": len(V), "materials": list(d.get("materials") or [])}


def weapon_kind(name, size, ntris):
    n = name.lower()
    rx = [
        (r"pistol|1911|colt|deagle|magnum|dl-44|dl44|e-11|blaster|blaster_pistol", "pi"),
        (r"smg|mp5|mp40|ppsh|thompson|sten|uzi|ak74u|p90|vector", "sm"),
        (r"rifle|ar_|ar15|m4|ak|scar|falcon|eagle|condor|hawk|vulture", "ar"),
        (r"lmg|mg42|rpd|hamr|dingo|typhon|minigun", "lm"),
        (r"shotgun|olympia|trench|spas|ksg|akita|husky", "sh"),
        (r"sniper|kar98|svu|drag|caspian|albatross", "sn"),
        (r"melee|knife|saber|lightsaber|sword|baton|wrench", "me"),
        (r"grenade|claymore|betty|monkey|frag|octobomb|shield|spike", "eq"),
    ]
    for rxp, k in rx:
        if re.search(rxp, n):
            return k
    return "misc"


# ================================================================ glTF / GLB
_COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2),
         5125: ("I", 4), 5126: ("f", 4)}
_TYPE_N = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4,
           "MAT3": 9, "MAT4": 16}


def _load_gltf_json(path):
    """-> (json_dict, list_of_buffer_bytes). Handles .glb, .gltf + .bin, data: URIs."""
    with open(path, "rb") as f:
        head = f.read(20)
    if head[:4] == b"glTF":
        if len(head) < 20:
            raise ParseError("GLB file too short for a header: %s" % path)
        _magic, version, _length = struct.unpack("<III", head[:12])
        if version not in (1, 2):
            raise UnsupportedFormat("GLB version %d not supported (1/2 only)" % version)
        with open(path, "rb") as f:
            data = f.read()
        off = 12
        js = None
        buffers = []
        while off + 8 <= len(data):
            clen, ctype = struct.unpack("<I4s", data[off:off + 8])
            chunk = data[off + 8:off + 8 + clen]
            if len(chunk) != clen:
                raise ParseError("GLB chunk overruns file: %s" % path)
            if ctype == b"JSON":
                js = json.loads(chunk.decode("utf-8"))
            elif ctype == b"BIN\x00":
                buffers.append(chunk)
            off += 8 + clen
        if js is None:
            raise ParseError("GLB has no JSON chunk: %s" % path)
        return js, buffers
    # plain .gltf JSON
    with open(path, encoding="utf-8") as f:
        js = json.load(f)
    buffers = []
    base = os.path.dirname(os.path.abspath(path))
    for b in js.get("buffers", []):
        uri = b.get("uri") or ""
        if uri.startswith("data:"):
            try:
                buffers.append(base64.b64decode(uri.split(",", 1)[1]))
            except Exception as e:
                raise ParseError("bad data: URI in buffer: %s" % e)
        elif uri:
            bp = os.path.join(base, uri)
            if not os.path.isfile(bp):
                raise ParseError("external .bin not found next to .gltf: %s" % uri)
            with open(bp, "rb") as f:
                buffers.append(f.read())
        else:
            buffers.append(b"")
    return js, buffers


def _accessor_data(js, buffers, ai):
    """Decode one accessor -> flat list of tuples. Sparse accessors are refused honestly."""
    accs = js.get("accessors", [])
    if ai is None or ai >= len(accs):
        raise ParseError("accessor index %r out of range" % (ai,))
    acc = accs[ai]
    if "sparse" in acc:
        raise UnsupportedFormat("sparse accessor %d not supported (no values invented)" % ai)
    ctype = acc.get("componentType")
    atype = acc.get("type")
    if ctype not in _COMP or atype not in _TYPE_N:
        raise UnsupportedFormat("accessor %d: componentType %r / type %r not supported"
                                % (ai, ctype, atype))
    fmt, csize = _COMP[ctype]
    ncomp = _TYPE_N[atype]
    count = int(acc.get("count") or 0)
    bviews = js.get("bufferViews", [])
    bvi = acc.get("bufferView")
    if bvi is None:
        # accessor with no bufferView is all zeros (glTF spec) - report it, don't invent
        return [(0.0,) * ncomp for _ in range(count)], acc
    if bvi >= len(bviews):
        raise ParseError("accessor %d: bufferView %r out of range" % (ai, bvi))
    bv = bviews[bvi]
    bi = bv.get("buffer") or 0
    if bi >= len(buffers):
        raise ParseError("accessor %d: buffer %r not present in file" % (ai, bi))
    buf = buffers[bi]
    start = int(bv.get("byteOffset") or 0) + int(acc.get("byteOffset") or 0)
    stride = int(bv.get("byteStride") or (csize * ncomp))
    if stride < csize * ncomp:
        raise ParseError("accessor %d: byteStride %d < element size %d" % (ai, stride, csize * ncomp))
    out = []
    for i in range(count):
        off = start + i * stride
        vals = struct.unpack_from("<%d%s" % (ncomp, fmt), buf, off)
        out.append(tuple(float(v) if fmt == "f" else int(v) for v in vals))
    return out, acc


def read_gltf(path):
    """glTF/GLB with real binary decode -> normalized reader dict (see module docstring)."""
    js, buffers = _load_gltf_json(path)
    fmt = "glb" if open(path, "rb").read(4) == b"glTF" else "gltf"
    out = empty_result(fmt, path)
    nodes = js.get("nodes", [])
    out["nodes"] = [n.get("name") or "node%d" % i for i, n in enumerate(nodes)]
    for img in js.get("images", []):
        out["images"].append(img.get("uri") or img.get("name") or "image%d" % len(out["images"]))
    for tex in js.get("textures", []):
        out["textures"].append(tex.get("name") or "tex%d" % len(out["textures"]))
    mat_names = []
    for mi, m in enumerate(js.get("materials", [])):
        mat_names.append(m.get("name") or "material%d" % mi)
    # skins: joint node names only; no retarget, no bind-matrix use
    for si, sk in enumerate(js.get("skins", [])):
        joints = []
        for ji in sk.get("joints", []):
            joints.append(nodes[ji].get("name") if ji < len(nodes) and nodes[ji].get("name")
                          else "node%d" % ji)
        out["skins"].append({"name": sk.get("name") or "skin%d" % si,
                             "joints": joints, "joint_count": len(joints),
                             "note": "inventoried only; rig NOT retargeted"})
        out["skeleton"] = list(dict.fromkeys(out["skeleton"] + joints))
    # animations: names + channel/sampler counts only; curves NOT converted
    for ai, an in enumerate(js.get("animations", [])):
        targets = []
        for ch in an.get("channels", []):
            t = ch.get("target") or {}
            ni = t.get("node")
            targets.append("%s:%s" % (nodes[ni].get("name") if ni is not None and ni < len(nodes)
                                      and nodes[ni].get("name") else "node%s" % ni,
                                      t.get("path")))
        out["animations"].append({"name": an.get("name") or "anim%d" % ai,
                                  "channels": len(an.get("channels", [])),
                                  "samplers": len(an.get("samplers", [])),
                                  "targets": targets,
                                  "note": "inventoried only; animation NOT converted"})
    vbase = 0
    for mi, mesh in enumerate(js.get("meshes", [])):
        mname = mesh.get("name") or "mesh%d" % mi
        for pi, pr in enumerate(mesh.get("primitives", [])):
            attr = pr.get("attributes", {})
            try:
                pos, _ = _accessor_data(js, buffers, attr.get("POSITION"))
                pos = [tuple(v[:3]) for v in pos]
            except (UnsupportedFormat, ParseError) as e:
                out["unsupported"].append("mesh %s prim %d POSITION: %s" % (mname, pi, e))
                continue
            nrm = []
            if "NORMAL" in attr:
                try:
                    nrm, _ = _accessor_data(js, buffers, attr.get("NORMAL"))
                    nrm = [tuple(v[:3]) for v in nrm]
                except (UnsupportedFormat, ParseError) as e:
                    out["unsupported"].append("mesh %s prim %d NORMAL: %s" % (mname, pi, e))
            uv = []
            if "TEXCOORD_0" in attr:
                try:
                    uv, _ = _accessor_data(js, buffers, attr.get("TEXCOORD_0"))
                    uv = [tuple(v[:2]) for v in uv]
                except (UnsupportedFormat, ParseError) as e:
                    out["unsupported"].append("mesh %s prim %d TEXCOORD_0: %s" % (mname, pi, e))
            has_skin = "JOINTS_0" in attr or "WEIGHTS_0" in attr
            if has_skin:
                out["unsupported"].append(
                    "mesh %s prim %d has JOINTS_0/WEIGHTS_0: skin weights read as presence "
                    "only, rig NOT retargeted" % (mname, pi))
            idx = pr.get("indices")
            tris = []
            if idx is not None:
                try:
                    flat, _ = _accessor_data(js, buffers, idx)
                    flat = [int(v[0]) for v in flat]
                except (UnsupportedFormat, ParseError) as e:
                    out["unsupported"].append("mesh %s prim %d indices: %s" % (mname, pi, e))
                    flat = []
                mode = pr.get("mode", 4)
                if mode != 4:
                    out["unsupported"].append(
                        "mesh %s prim %d mode %s is not TRIANGLES; primitive skipped" % (mname, pi, mode))
                    continue
                for i in range(0, len(flat) - 2, 3):
                    tris.append((flat[i] + vbase, flat[i + 1] + vbase, flat[i + 2] + vbase))
            else:
                for i in range(0, len(pos) - 2, 3):
                    tris.append((vbase + i, vbase + i + 1, vbase + i + 2))
            mat = None
            if pr.get("material") is not None and pr["material"] < len(mat_names):
                mat = mat_names[pr["material"]]
            out["positions"].extend(pos)
            out["normals"].extend(nrm)
            out["uvs"].extend(uv)
            out["tris"].extend(tris)
            if mat and mat not in out["materials"]:
                out["materials"].append(mat)
            out["meshes"].append({"name": mname, "primitive": pi, "material": mat,
                                  "verts": len(pos), "tris": len(tris),
                                  "has_skin": has_skin})
            vbase += len(pos)
    if not out["meshes"]:
        out["unsupported"].append("no decodable mesh primitives found in %s" % os.path.basename(path))
    return out


# ================================================================ FBX
def _fbx_prop(data, off):
    """One FBX binary property at off -> (value, new_off)."""
    if off >= len(data):
        raise ParseError("FBX property overruns file")
    code = chr(data[off])
    off += 1
    if code == "Y":
        return struct.unpack_from("<h", data, off)[0], off + 2
    if code == "C":
        return bool(data[off]), off + 1
    if code == "I":
        return struct.unpack_from("<i", data, off)[0], off + 4
    if code == "F":
        return struct.unpack_from("<f", data, off)[0], off + 4
    if code == "D":
        return struct.unpack_from("<d", data, off)[0], off + 8
    if code == "L":
        return struct.unpack_from("<q", data, off)[0], off + 8
    if code == "S":
        (ln,) = struct.unpack_from("<I", data, off)
        return data[off + 4:off + 4 + ln].decode("utf-8", "replace"), off + 4 + ln
    if code == "R":
        (ln,) = struct.unpack_from("<I", data, off)
        return bytes(data[off + 4:off + 4 + ln]), off + 4 + ln
    if code in "fdi lb".replace(" ", ""):
        count, enc, clen = struct.unpack_from("<III", data, off)
        off += 12
        raw = data[off:off + clen]
        if len(raw) != clen:
            raise ParseError("FBX array overruns file")
        if enc == 1:
            try:
                raw = zlib.decompress(raw)
            except zlib.error as e:
                raise ParseError("FBX zlib array failed to decompress: %s" % e)
        elif enc != 0:
            raise UnsupportedFormat("FBX array encoding %d not supported" % enc)
        fmt = {"f": "f", "d": "d", "l": "q", "i": "i", "b": "B"}[code]
        need = count * struct.calcsize(fmt)
        if len(raw) < need:
            raise ParseError("FBX array too short: %d < %d bytes" % (len(raw), need))
        vals = list(struct.unpack_from("<%d%s" % (count, fmt), raw, 0))
        if code == "b":
            vals = [bool(v) for v in vals]
        return vals, off + clen
    raise UnsupportedFormat("FBX property type %r not supported" % code)


def _fbx_nodes(data, off, end, wide):
    """Parse node records in data[off:end] -> list of (name, props, children)."""
    nodes = []
    hdr = 25 if wide else 13
    while off + hdr <= end:
        if wide:
            eoff, nprops, plen = struct.unpack_from("<QQQ", data, off)
        else:
            eoff, nprops, plen = struct.unpack_from("<III", data, off)
        if eoff == 0 and nprops == 0 and plen == 0:
            off += hdr  # null node: end of this list
            break
        if eoff <= off or eoff > end:
            raise ParseError("FBX node end offset %d out of range (at %d)" % (eoff, off))
        nlen = data[off + (24 if wide else 12)]
        name = data[off + (25 if wide else 13):off + (25 if wide else 13) + nlen].decode("utf-8", "replace")
        p = off + (25 if wide else 13) + nlen
        props = []
        for _ in range(nprops):
            v, p = _fbx_prop(data, p)
            props.append(v)
        children = []
        if p < eoff:
            children = _fbx_nodes(data, p, eoff, wide)
        nodes.append((name, props, children))
        off = eoff
    return nodes


def _find_all(nodes, name):
    out = []
    for n, props, children in nodes:
        if n == name:
            out.append((props, children))
        out.extend(_find_all(children, name))
    return out


def _child(children, name):
    for n, props, ch in children:
        if n == name:
            return props, ch
    return None, None


def _num_list(props):
    """A numeric-array property value -> flat list of floats."""
    if not props:
        return []
    v = props[0]
    if isinstance(v, list):
        return [float(x) for x in v]
    return []


def _layer_values(children, layer_name, data_name):
    """LayerElementNormal / LayerElementUV -> (values, mapping, reference).

    values are flat floats; mapping is ByPolygonVertex / ByVertice / etc;
    reference is Direct / IndexToDirect. Returns ([], None, None) if absent.
    """
    props, ch = _child(children, layer_name)
    if props is None:
        return [], None, None
    mprops, _ = _child(ch, "MappingInformationType")
    rprops, _ = _child(ch, "ReferenceInformationType")
    dprops, _ = _child(ch, data_name)
    mapping = mprops[0] if mprops else None
    ref = rprops[0] if rprops else None
    vals = _num_list(dprops)
    if ref == "IndexToDirect":
        iprops, _ = _child(ch, data_name + "Index")
        idx = _num_list(iprops)
        vals = [vals[int(i) * (3 if data_name == "Normals" else 2):
                     int(i) * (3 if data_name == "Normals" else 2) +
                     (3 if data_name == "Normals" else 2)]
                for i in idx] if vals else []
        vals = [v for tup in vals for v in tup]
    return vals, mapping, ref


def _fbx_tris(pvi):
    """PolygonVertexIndex -> list of (i0,i1,i2), fan-triangulating n-gons."""
    tris = []
    poly = []
    for v in pvi:
        if v < 0:
            poly.append(-v - 1)
            for k in range(1, len(poly) - 1):
                tris.append((poly[0], poly[k], poly[k + 1]))
            poly = []
        else:
            poly.append(v)
    return tris


def read_fbx_binary(path):
    """Binary FBX -> normalized reader dict (see module docstring)."""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 27 or not data.startswith(b"Kaydara FBX Binary"):
        raise ParseError("not a binary FBX file: %s" % path)
    (version,) = struct.unpack_from("<I", data, 23)
    wide = version >= 7500
    try:
        nodes = _fbx_nodes(data, 27, len(data), wide)
    except (struct.error, IndexError) as e:
        raise ParseError("FBX node parse failed: %s" % e)
    return _fbx_from_nodes(nodes, path, "fbx_binary", version)


def _fbx_name(s):
    """FBX object name -> plain name. Binary FBX 7.x stores "Name<NUL><SOH>Class"; ASCII uses "Class::Name"."""
    return s.split("\x00\x01", 1)[0].split("::")[-1]


def _fbx_from_nodes(nodes, path, fmt, version=None):
    out = empty_result(fmt, path)
    if version is not None:
        out["fbx_version"] = version
    geoms = _find_all(nodes, "Geometry")
    models = _find_all(nodes, "Model")
    mats = {}
    for props, _ch in _find_all(nodes, "Material"):
        if len(props) >= 2 and isinstance(props[1], str):
            mats[props[0]] = _fbx_name(props[1])
    # connections: (src_id, dst_id) for material -> geometry and geometry -> model
    # FBX 7.x binary writes each link as a "C" node under Connections ("OO", child, parent); older files use
    # "Connection". Materials normally hang off the MODEL (Material -> Model, Geometry -> Model), so a geometry
    # without a direct material link takes the first material of its parent model (Muse 12-01 review).
    conns = []
    for cname in ("C", "Connection", "Connect"):
        for props, _ch in _find_all(nodes, cname):
            if len(props) >= 3:
                conns.append((props[1], props[2]))
    geom_material = {}
    for src, dst in conns:
        if src in mats and dst is not None and dst not in geom_material:
            geom_material[dst] = mats[src]
    for src, dst in conns:
        if src not in mats and src not in geom_material and dst in geom_material:
            geom_material[src] = geom_material[dst]   # geometry -> model that carries the material
    model_names = {}
    for props, _ch in models:
        if len(props) >= 2 and isinstance(props[1], str):
            model_names[props[0]] = _fbx_name(props[1])
            if len(props) >= 3 and props[2] == "LimbNode":
                out["skeleton"].append(model_names[props[0]])
    anims = []
    for props, _ch in _find_all(nodes, "AnimationStack"):
        if len(props) >= 2 and isinstance(props[1], str):
            anims.append({"name": _fbx_name(props[1]),
                          "note": "inventoried only; animation NOT converted"})
    out["animations"] = anims
    if anims:
        out["unsupported"].append("%d AnimationStack(s) present; curves NOT decoded into BO7 anims"
                                  % len(anims))
    vbase = 0
    for props, children in geoms:
        if len(props) < 3 or props[2] != "Mesh":
            continue
        gid = props[0]
        gname = _fbx_name(props[1]) if isinstance(props[1], str) else "geometry%d" % gid
        vprops, _ = _child(children, "Vertices")
        iprops, _ = _child(children, "PolygonVertexIndex")
        verts = _num_list(vprops)
        pvi = [int(x) for x in _num_list(iprops)]
        if not verts or not pvi:
            out["unsupported"].append("geometry %s: no Vertices/PolygonVertexIndex; skipped" % gname)
            continue
        pos = [(verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts) - 2, 3)]
        tris = [(a + vbase, b + vbase, c + vbase) for (a, b, c) in _fbx_tris(pvi)]
        # normals / uvs are per polygon-vertex; expand to per-vertex by first use
        nvals, nmap, _nref = _layer_values(children, "LayerElementNormal", "Normals")
        uvals, umap, _uref = _layer_values(children, "LayerElementUV", "UV")
        nrm = [(0.0, 0.0, 0.0)] * len(pos)
        uv = [(0.0, 0.0)] * len(pos)
        if nvals and nmap == "ByPolygonVertex":
            seen = set()
            pv = 0
            for tri in _fbx_tris(pvi):
                for vi in tri:
                    if vi not in seen and pv * 3 + 2 < len(nvals):
                        nrm[vi] = (nvals[pv * 3], nvals[pv * 3 + 1], nvals[pv * 3 + 2])
                        seen.add(vi)
                    pv += 1
        elif nvals and nmap == "ByVertice":
            nrm = [(nvals[i * 3], nvals[i * 3 + 1], nvals[i * 3 + 2])
                   for i in range(min(len(pos), len(nvals) // 3))]
            nrm += [(0.0, 0.0, 0.0)] * (len(pos) - len(nrm))
        if uvals and umap == "ByPolygonVertex":
            seen = set()
            pv = 0
            for tri in _fbx_tris(pvi):
                for vi in tri:
                    if vi not in seen and pv * 2 + 1 < len(uvals):
                        uv[vi] = (uvals[pv * 2], uvals[pv * 2 + 1])
                        seen.add(vi)
                    pv += 1
        elif uvals and umap == "ByVertice":
            uv = [(uvals[i * 2], uvals[i * 2 + 1])
                  for i in range(min(len(pos), len(uvals) // 2))]
            uv += [(0.0, 0.0)] * (len(pos) - len(uv))
        mat = geom_material.get(gid)
        if mat and mat not in out["materials"]:
            out["materials"].append(mat)
        out["positions"].extend(pos)
        out["normals"].extend(nrm)
        out["uvs"].extend(uv)
        out["tris"].extend(tris)
        out["meshes"].append({"name": gname, "material": mat,
                              "verts": len(pos), "tris": len(tris), "has_skin": False})
        out["nodes"].append(model_names.get(gid, gname))
        vbase += len(pos)
    if out["skeleton"]:
        out["unsupported"].append(
            "skeleton present (%s); joints inventoried only, rig NOT retargeted"
            % ", ".join(out["skeleton"][:6]))
    if not out["meshes"]:
        out["unsupported"].append("no Mesh Geometry found in %s" % os.path.basename(path))
    return out


_FBX_ARR_RE = re.compile(r"(Vertices|PolygonVertexIndex|Normals|UV)\s*:\s*\*(\d+)\s*\{\s*a\s*:\s*([^}]*)\}", re.S)
_FBX_GEOM_RE = re.compile(r"Geometry\s*:\s*(\d+)\s*,\s*\"Geometry::([^\"]+)\"\s*,\s*\"([^\"]+)\"\s*\{", re.S)
_FBX_MODEL_RE = re.compile(r"Model\s*:\s*(\d+)\s*,\s*\"Model::([^\"]+)\"\s*,\s*\"([^\"]+)\"", re.S)
_FBX_MAT_RE = re.compile(r"Material\s*:\s*\d+\s*,\s*\"Material::([^\"]+)\"", re.S)


def read_fbx_ascii(path):
    """ASCII FBX -> normalized reader dict. Same honesty rules as binary."""
    text = open(path, encoding="utf-8", errors="replace").read()
    if "Kaydara FBX Binary" in text[:64]:
        raise ParseError("file looks binary, not ASCII FBX: %s" % path)
    out = empty_result("fbx_ascii", path)
    out["materials"] = sorted(set(_FBX_MAT_RE.findall(text)))
    for m in _FBX_MODEL_RE.finditer(text):
        out["nodes"].append(m.group(2))
        if m.group(3) == "LimbNode":
            out["skeleton"].append(m.group(2))
    if "AnimationStack" in text:
        out["animations"] = [{"name": "AnimationStack",
                              "note": "inventoried only; animation NOT converted"}]
        out["unsupported"].append("AnimationStack present; curves NOT decoded into BO7 anims")
    geoms = list(_FBX_GEOM_RE.finditer(text))
    if not geoms:
        raise ParseError("no Geometry blocks found in ASCII FBX: %s" % path)
    vbase = 0
    for gi, gm in enumerate(geoms):
        if gm.group(3) != "Mesh":
            continue
        gname = gm.group(2)
        block = text[gm.end():geoms[gi + 1].start() if gi + 1 < len(geoms) else len(text)]
        arrs = {}
        for am in _FBX_ARR_RE.finditer(block):
            try:
                arrs[am.group(1)] = [float(x) for x in am.group(3).replace(",", " ").split()]
            except ValueError:
                pass
        verts = arrs.get("Vertices", [])
        pvi = [int(x) for x in arrs.get("PolygonVertexIndex", [])]
        if not verts or not pvi:
            out["unsupported"].append("geometry %s: no Vertices/PolygonVertexIndex; skipped" % gname)
            continue
        pos = [(verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts) - 2, 3)]
        tris = [(a + vbase, b + vbase, c + vbase) for (a, b, c) in _fbx_tris(pvi)]
        nvals = arrs.get("Normals", [])
        nrm = [(nvals[i * 3], nvals[i * 3 + 1], nvals[i * 3 + 2])
               for i in range(min(len(pos), len(nvals) // 3))]
        nrm += [(0.0, 0.0, 0.0)] * (len(pos) - len(nrm))
        uvals = arrs.get("UV", [])
        uv = [(uvals[i * 2], uvals[i * 2 + 1])
              for i in range(min(len(pos), len(uvals) // 2))]
        uv += [(0.0, 0.0)] * (len(pos) - len(uv))
        out["positions"].extend(pos)
        out["normals"].extend(nrm)
        out["uvs"].extend(uv)
        out["tris"].extend(tris)
        out["meshes"].append({"name": gname, "material": None,
                              "verts": len(pos), "tris": len(tris), "has_skin": False})
        vbase += len(pos)
    if out["skeleton"]:
        out["unsupported"].append(
            "skeleton present (%s); joints inventoried only, rig NOT retargeted"
            % ", ".join(out["skeleton"][:6]))
    if not out["meshes"]:
        out["unsupported"].append("no Mesh Geometry found in %s" % os.path.basename(path))
    return out


def read_fbx(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head.startswith(b"Kaydara FBX Binary"):
        return read_fbx_binary(path)
    return read_fbx_ascii(path)


# ================================================================ OBJ / CAST
def read_obj(path):
    """Wavefront OBJ -> normalized reader dict (stdlib only)."""
    out = empty_result("obj", path)
    V, T, N = [], [], []
    tris, cur = [], None
    mats = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            a = s.split()
            if a[0] == "v" and len(a) >= 4:
                V.append((float(a[1]), float(a[2]), float(a[3])))
            elif a[0] == "vt" and len(a) >= 3:
                T.append((float(a[1]), float(a[2])))
            elif a[0] == "vn" and len(a) >= 4:
                N.append((float(a[1]), float(a[2]), float(a[3])))
            elif a[0] == "usemtl":
                cur = a[1] if len(a) > 1 else None
            elif a[0] == "f" and len(a) >= 4:
                tri = []
                for tok in a[1:4]:
                    p = tok.split("/")
                    tri.append((int(p[0]) - 1 if p[0] else -1,
                                int(p[1]) - 1 if len(p) > 1 and p[1] else -1,
                                int(p[2]) - 1 if len(p) > 2 and p[2] else -1))
                tris.append(tuple(t[0] for t in tri))
                if cur is not None:
                    mats.setdefault(cur, []).append(tri)
    out["positions"] = V
    out["uvs"] = T
    out["normals"] = N
    out["tris"] = tris
    out["materials"] = sorted(mats)
    out["meshes"] = [{"name": os.path.splitext(os.path.basename(path))[0],
                      "material": None, "verts": len(V), "tris": len(tris),
                      "has_skin": False}]
    out["unsupported"].append("OBJ is static geometry only: no rig, no animations, "
                              "no attachment slots, no stats")
    return out


def read_cast(path):
    """CAST via prop_match when available. Geometry/materials ONLY - no rig,
    no animations, no attachment slots, no stats (CAST carries none of those
    in a form this toolchain reads). Returns None when prop_match is absent."""
    try:
        import prop_match as PM
        d = PM.read_cast(path)
    except Exception:
        return None
    if not d:
        return None
    out = empty_result("cast", path)
    out["positions"] = d.get("positions") or []
    out["uvs"] = d.get("uvs") or []
    out["normals"] = d.get("normals") or []
    out["tris"] = d.get("tris") or []
    mats = d.get("materials")
    out["materials"] = list(mats) if isinstance(mats, list) else sorted(mats or {})
    out["meshes"] = [{"name": os.path.splitext(os.path.basename(path))[0],
                      "material": None, "verts": len(out["positions"]),
                      "tris": len(out["tris"]), "has_skin": False}]
    out["unsupported"].append("CAST: geometry/materials only; no rig/skeleton, "
                              "no animations, no attachment slots, no stats")
    return out


# ================================================================ dispatch
def read_weapon_mesh(path):
    """Read any supported weapon source file -> normalized reader dict.

    Raises UnsupportedFormat / ParseError / FileNotFoundError; never returns
    invented geometry. CAST with no prop_match returns None (caller reports
    it as unavailable, not as an empty mesh).
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        return read_gltf(path)
    if ext == ".fbx":
        return read_fbx(path)
    if ext == ".obj":
        return read_obj(path)
    if ext == ".cast":
        return read_cast(path)
    raise UnsupportedFormat("extension %r not supported (glb/gltf/fbx/obj/cast)" % ext)


def inventory(path):
    """One JSON-able report for a source file: what it has, what it lacks."""
    try:
        d = read_weapon_mesh(path)
    except FileNotFoundError:
        return {"path": path, "status": "missing", "error": "file not found"}
    except (UnsupportedFormat, ParseError) as e:
        return {"path": path, "status": "unreadable", "error": str(e)}
    if d is None:
        return {"path": path, "status": "unavailable",
                "error": "CAST reader (prop_match) not importable in this install; "
                         "no geometry invented"}
    desc = describe(d, os.path.splitext(os.path.basename(path))[0])
    return {
        "path": os.path.basename(path),
        "status": "read",
        "format": d["format"],
        "verts": desc["verts"], "tris": desc["tris"],
        "size_inches": [round(v, 2) for v in desc["size"]],
        "bounds_lo": [round(v, 2) for v in desc["lo"]],
        "bounds_hi": [round(v, 2) for v in desc["hi"]],
        "materials": d["materials"], "textures": d["textures"], "images": d["images"],
        "meshes": d["meshes"],
        "skins": d["skins"],
        "skeleton_joints": d["skeleton"],
        "animations": d["animations"],
        "attachment_slots": [],
        "stats": {"damage": None, "rof": None, "mag": None, "reload": None,
                  "ads": None, "move": None, "pellets": None, "spread": None,
                  "recoil": None, "alt_fire": None},
        "unsupported": d["unsupported"] + [
            "attachment slots: not present in any supported source format here",
            "weapon stats: never present in a mesh file; not invented"],
    }


WEAPON_RX = re.compile(r"(gun|weapon|rifle|pistol|smg|shotgun|sniper|lmg|blaster|saber|"
                       r"lightsaber|bowcaster|dl-44|e-11|wrench|knife|grenade|rocket|launcher)", re.I)


def scan_folder(folder):
    found = []
    for cur, _dirs, files in os.walk(folder):
        for fn in files:
            if os.path.splitext(fn)[1].lower() not in (".cast", ".obj", ".gltf", ".glb", ".fbx"):
                continue
            if WEAPON_RX.search(os.path.splitext(fn)[0]):
                found.append(os.path.join(cur, fn))
    return sorted(found)


def main():
    ap = argparse.ArgumentParser(description="weapon source reader v2: glTF/GLB binary + FBX")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("read", help="decode one source file and print a summary")
    p.add_argument("file")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("inventory", help="full inventory report for one source file")
    p.add_argument("file")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("scan", help="inventory every weapon-like asset under a folder")
    p.add_argument("folder")
    p.add_argument("--out", default=None, help="write one <name>.inventory.json per asset")
    a = ap.parse_args()

    if a.cmd in ("read", "inventory"):
        rep = inventory(a.file)
        if a.json or a.cmd == "inventory":
            print(json.dumps(rep, indent=2))
        else:
            print("%s: %s format=%s verts=%s tris=%s materials=%s" % (
                rep.get("path"), rep.get("status"), rep.get("format"),
                rep.get("verts"), rep.get("tris"), rep.get("materials")))
            for u in rep.get("unsupported", []):
                print("  ! %s" % u)
        return 0 if rep.get("status") == "read" else 1

    found = scan_folder(a.folder)
    print("scan: %d weapon-like assets in %s" % (len(found), a.folder))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    n = 0
    for path in found:
        rep = inventory(path)
        print("  %-40s %-12s format=%-10s verts=%-5s tris=%-5s skins=%d anims=%d" % (
            rep.get("path"), rep.get("status"), rep.get("format") or "-",
            rep.get("verts") or 0, rep.get("tris") or 0,
            len(rep.get("skins") or []), len(rep.get("animations") or [])))
        if a.out:
            safe = re.sub(r"[^a-z0-9_-]", "_", os.path.splitext(rep["path"])[0].lower())
            with open(os.path.join(a.out, safe + ".inventory.json"), "w", encoding="utf-8") as fh:
                json.dump(rep, fh, indent=2)
        if rep.get("status") == "read":
            n += 1
    print("read %d / %d" % (n, len(found)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
