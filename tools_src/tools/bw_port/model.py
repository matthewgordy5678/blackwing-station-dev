"""Models of any file type in the one shape bw_operator_rig.read_model gives for CAST and SEModel: bones [name, parent, world place,
local place, local turn, world matrix] and meshes {vp, vn, u0, f, m, mi, wb, wv, name}, in cm, Z up, forward +X.
read() -> {"bones", "meshes", "materials" {name: pictures}, "clips", "flags"}"""
import copy
import os
import re

import numpy as np

import bw_gltf_transform as GT
import bw_operator_rig as RIG
import glbcast
import import_sources as IS

from . import PortError

CM = 2.54
MODEL = np.array([[0, 0, 1.0], [1, 0, 0], [0, 1, 0]])            # glTF: Y up, looks along +Z -> Z up, looks along +X
MAP = np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]])             # maps: as import_sources.to_game(up="y"), north stays north
NORM = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}


def flag(code, where, text, level="info"):
    return {"code": code, "where": where, "text": text, "level": level}


def read(path, work, log=print, axes=MODEL, pictures=True):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".cast", ".semodel", ".xmodel_export"):
        bones, meshes = RIG.read_model(path)
        return {"bones": bones, "meshes": [dict(m, name=m.get("n") or "mesh%d" % i) for i, m in enumerate(meshes)], "materials": {}, "clips": [], "flags": []}
    if ext == ".obj":
        return read_obj(path, axes)
    if ext in IS.BLENDER_EXTS:
        path, ext = IS.blender_to_glb(path, os.path.join(work, "_bridge"), log=log, keep=True), ".glb"
    if ext not in (".glb", ".gltf"):
        raise PortError("%s: no reader for %s" % (os.path.basename(path), ext))
    return read_gltf(path, work, axes, pictures)


def _accessor(js, bufs, i, cache):
    if i in cache:
        return cache[i]
    a = js["accessors"][i]
    if "sparse" in a:
        raise PortError("a sparse glTF accessor: export the file again without sparse data")
    t, n, c = np.dtype(glbcast.CT[a["componentType"]]), glbcast.NC[a["type"]], a["count"]
    if "bufferView" not in a:
        r = np.zeros((c, n), t)
    else:
        v = js["bufferViews"][a["bufferView"]]
        o, st = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride") or t.itemsize * n
        if c and o + (c - 1) * st + t.itemsize * n > len(bufs[v.get("buffer", 0)]):
            raise PortError("glTF accessor %d reads past the end of its buffer" % i)
        r = np.ndarray((c, n), t, bufs[v.get("buffer", 0)], o, (st, t.itemsize)).copy() if c else np.zeros((0, n), t)
    if a.get("normalized") and a["componentType"] in NORM:
        r = np.maximum(r / NORM[a["componentType"]], -1.0)
    cache[i] = r
    return r


def normals_of(v, f):
    fn, n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), np.zeros_like(v, dtype=float)
    for i in range(3):
        np.add.at(n, f[:, i], fn)
    return unit(n)


def unit(n):
    ln = np.linalg.norm(n, axis=1)[:, None]
    return np.where(ln > 1e-12, n / np.maximum(ln, 1e-12), (0.0, 0.0, 1.0))


def frame(m):
    """(turn without scale, scale) of a matrix"""
    s = float(abs(np.linalg.det(m[:3, :3]))) ** (1 / 3)
    if s < 1e-9:
        raise PortError("a node has the scale 0")
    r = m[:3, :3] / s
    return (r if np.linalg.det(r) > 0 else r @ np.diag([1, 1, -1.0])), s


def bone(name, parent, W, bones):
    L = np.linalg.inv(bones[parent][5]) @ W if parent >= 0 else W
    return [name, parent, W[:3, 3].copy(), L[:3, 3].copy(), RIG.quat(L[:3, :3]), W]


def _up(i, parents):
    while i is not None:
        yield i
        i = parents.get(i)


def read_gltf(path, work, axes=MODEL, pictures=True, unit_cm=100.0):
    js, bufs = IS._gltf_load(path)
    bad = [e for e in js.get("extensionsRequired", []) if e in IS.UNSUPPORTED_GLTF]
    if bad:
        raise PortError("%s is compressed (%s): export it without compression, or as FBX" % (os.path.basename(path), ", ".join(bad)))
    flags, cache, nodes = [], {}, js.get("nodes") or []
    acc = lambda i: _accessor(js, bufs, i, cache)
    order, info = GT.scene_nodes(js)
    parents = GT.parent_map(js)
    G = np.eye(4)
    G[:3, :3] = axes * unit_cm
    world = {}
    for i in order:                                              # parents come first in this order
        world[i] = (world[parents[i]] if i in parents else np.eye(4)) @ GT.local_matrix(nodes[i])
    joints = {j for s in js.get("skins") or [] for j in s["joints"]}
    holds = set()                                                # wrappers above the skeleton are no bones
    for j in joints:
        while j in parents:
            j = parents[j]
            holds.add(j)
    ids, bones, scale = {}, [], {}
    for i in order:
        if i not in joints and (i in holds or "skin" in nodes[i]):
            continue
        p = parents.get(i)
        while p is not None and p not in ids:
            p = parents.get(p)
        r, s = frame(world[i])
        W = np.eye(4)
        W[:3, :3], W[:3, 3] = axes @ r @ axes.T, (G @ np.append(world[i][:3, 3], 1))[:3]
        scale[i] = s
        bones.append(bone((nodes[i].get("name") or "node_%d" % i).lower().replace(" ", "_"), ids[p] if p is not None else -1, W, bones))
        ids[i] = len(bones) - 1
    seen = {}
    for b in bones:                                              # two nodes may share a name; bones may not
        n = b[0]
        seen[n] = seen.get(n, 0) + 1
        if seen[n] > 1:
            b[0] = "%s_%d" % (n, seen[n])
    mats = [m.get("name") or "material_%d" % i for i, m in enumerate(js.get("materials") or [])]
    meshes = []
    for i in order:
        n = nodes[i]
        if "mesh" not in n:
            continue
        skin = js["skins"][n["skin"]] if "skin" in n else None
        me = js["meshes"][n["mesh"]]
        inst = n.get("extensions", {}).get("EXT_mesh_gpu_instancing", {}).get("attributes")
        places = [world[i]]
        if inst and skin is None:
            get = lambda k, d: acc(inst[k]).astype(float) if k in inst else None
            T, R, S = get("TRANSLATION", 0), get("ROTATION", 0), get("SCALE", 0)
            c = next(len(q) for q in (T, R, S) if q is not None)
            places = [world[i] @ GT.local_matrix({k: q[j].tolist() for k, q in (("translation", T), ("rotation", R), ("scale", S)) if q is not None}) for j in range(c)]
        for pr in me["primitives"]:
            at = pr.get("attributes", {})
            if pr.get("mode", 4) != 4 or "POSITION" not in at:
                flags.append(flag("no_triangles", me.get("name") or "mesh", "lines, points or strips are left out", "review"))
                continue
            pos = acc(at["POSITION"]).astype(float)
            f = (acc(pr["indices"]).reshape(-1) if "indices" in pr else np.arange(len(pos))).astype(np.int64)
            f = f[:len(f) // 3 * 3].reshape(-1, 3)
            if not len(f):
                continue
            nrm = unit(acc(at["NORMAL"]).astype(float)) if "NORMAL" in at else normals_of(pos, f)
            uv = acc(at["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in at else None
            if uv is None:
                uv = np.zeros((len(pos), 2))
                flags.append(flag("no_uv", me.get("name") or "mesh", "no picture coordinates in the file", "review"))
            if pr.get("targets"):
                flags.append(flag("morph", me.get("name") or "mesh", "face shapes (morph targets) are not carried over"))
            if skin:
                J = np.concatenate([acc(at[k]) for k in ("JOINTS_0", "JOINTS_1") if k in at], 1).astype(int)
                wt = np.concatenate([acc(at[k]) for k in ("WEIGHTS_0", "WEIGHTS_1") if k in at], 1).astype(float)
                tot = wt.sum(1)
                if (tot <= 0).any():
                    wt[tot <= 0, 0] = 1
                wt /= wt.sum(1)[:, None]
                inv = acc(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1) if "inverseBindMatrices" in skin else np.eye(4)[None].repeat(len(skin["joints"]), 0)
                M = np.array([world[j] @ q for j, q in zip(skin["joints"], inv)])          # the pose the bones stand in, whatever the bind pose was
                v = np.einsum("nk,nkij,nj->ni", wt, M[J], np.c_[pos, np.ones(len(pos))])[:, :3]
                nn = unit(np.einsum("nk,nkij,nj->ni", wt, M[J][..., :3, :3], nrm))
                wb = np.array([ids[j] for j in skin["joints"]])[J]
                placed = [(v, nn, f)]
            else:
                wb, wt, placed = np.full((len(pos), 1), ids[i]), np.ones((len(pos), 1)), []
                for P in places:
                    v, nn, ff, _t = GT.transform_geometry(P, pos, nrm, f)
                    placed.append((v, nn, ff))
            m = pr.get("material")
            for v, nn, ff in placed:
                meshes.append({"vp": (v @ G[:3, :3].T).astype(np.float32), "vn": (nn @ axes.T).astype(np.float32), "u0": uv.astype(np.float32), "f": ff,
                               "m": mats[m] if m is not None else "no_material", "mi": np.array([wt.shape[1]]), "wb": wb.reshape(-1), "wv": wt.reshape(-1),
                               "name": n.get("name") or me.get("name") or "mesh", "held": skin is not None or any(j in joints for j in _up(i, parents))})
    for k in ("meshes_not_in_scene",):
        if info[k]:
            flags.append(flag("outside_scene", os.path.basename(path), "%d meshes are in no scene and are left out" % len(info[k])))
    clips = [_clip(js, acc, a, no, ids, bones, parents, nodes, world, scale, axes, unit_cm, flags) for no, a in enumerate(js.get("animations") or [])]
    return {"bones": bones, "meshes": meshes, "materials": _materials(js, bufs, path, work, flags) if pictures else {}, "clips": [c for c in clips if c], "flags": flags}


def _clip(js, acc, a, no, ids, bones, parents, nodes, world, scale, axes, unit_cm, flags):
    tracks, end, steps, fps = {}, 0.0, [], 30.0
    for c in a["channels"]:
        n, what = c["target"].get("node"), c["target"]["path"]
        if n not in ids or what not in ("translation", "rotation"):
            if what in ("scale", "weights"):
                flags.append(flag("clip_part", a.get("name") or "clip %d" % no, "%s moves are not carried over" % what))
            continue
        s = a["samplers"][c["sampler"]]
        t, v = acc(s["input"]).reshape(-1).astype(float), acc(s["output"]).astype(float)
        if s.get("interpolation") == "CUBICSPLINE":
            v = v.reshape(len(t), 3, -1)[:, 1]
        pre, q = np.eye(4), parents.get(n)                        # wrappers between this bone and the next real one
        while q is not None and q not in ids:
            pre, q = GT.local_matrix(nodes[q]) @ pre, parents.get(q)
        if what == "translation":
            up = scale[q] if q is not None else 1.0
            v = (v @ pre[:3, :3].T + pre[:3, 3]) @ axes.T * unit_cm * up
        else:
            P = frame(pre)[0]
            v = np.array([RIG.quat(axes @ P @ RIG.X.rot(k) @ axes.T) for k in v])
        keys = list(zip((t * fps).tolist(), map(tuple, v.tolist())))
        if s.get("interpolation") == "STEP":                     # hold, then jump
            keys = [k for i, q in enumerate(keys) for k in (([(q[0] - 1e-3, keys[i - 1][1])] if i else []) + [q])]
        tracks.setdefault(bones[ids[n]][0], {})["loc" if what == "translation" else "rot"] = keys
        end = max(end, float(t[-1]))
        steps += np.diff(t).tolist()
    if not tracks:
        return None
    step = min((s for s in steps if s > 1e-4), default=1 / 30)
    return {"name": a.get("name") or "clip_%d" % no, "fps": fps, "source_fps": round(1 / step, 3), "frames": int(round(end * fps)) + 1, "tracks": tracks, "notes": [], "modifiers": {}, "anim_type": 0}


def _materials(js, bufs, path, work, flags):
    """-> {material: {"albedo" / "normal" / "rough_metal" / "occlusion" / "specgloss": file, "colour": [r, g, b, a], "roughness": number}}"""
    out, folder, made = {}, os.path.join(work, "_pictures"), {}

    def picture(ref):
        if not ref:
            return None
        t = js["textures"][ref["index"]]
        i = t.get("source", (t.get("extensions", {}).get("EXT_texture_webp") or {}).get("source"))
        if i is None:
            return None
        if i not in made:
            im = js["images"][i]
            if "uri" in im and not im["uri"].startswith("data:"):
                p = os.path.normpath(os.path.join(os.path.dirname(path), IS.unquote(im["uri"])))
                made[i] = p if os.path.isfile(p) else None
                if made[i] is None:
                    flags.append(flag("picture_missing", im["uri"], "the file names a picture that is not there", "review"))
            else:
                if "uri" in im:
                    raw = IS._uri_bytes(im["uri"], "")
                else:
                    v = js["bufferViews"][im["bufferView"]]
                    raw = bytes(bufs[v.get("buffer", 0)][v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])
                os.makedirs(folder, exist_ok=True)
                ext = ".jpg" if raw[:3] == b"\xff\xd8\xff" else ".webp" if raw[8:12] == b"WEBP" else ".png"
                made[i] = os.path.join(folder, "%s_%d%s" % (re.sub(r"[^A-Za-z0-9_]+", "_", im.get("name") or "picture")[:40], i, ext))
                with open(made[i], "wb") as f:
                    f.write(raw)
        return made[i]
    for i, m in enumerate(js.get("materials") or []):
        p = m.get("pbrMetallicRoughness", {})
        sg = m.get("extensions", {}).get("KHR_materials_pbrSpecularGlossiness", {})
        out[m.get("name") or "material_%d" % i] = {
            "albedo": picture(p.get("baseColorTexture") or sg.get("diffuseTexture")), "normal": picture(m.get("normalTexture")),
            "rough_metal": picture(p.get("metallicRoughnessTexture")), "specgloss": picture(sg.get("specularGlossinessTexture")),
            "occlusion": picture(m.get("occlusionTexture")), "colour": p.get("baseColorFactor") or sg.get("diffuseFactor") or [1, 1, 1, 1],
            "roughness": p.get("roughnessFactor", 1.0) if p else None, "alpha": m.get("alphaMode", "OPAQUE").lower()}
    return out


def read_obj(path, axes=MODEL):
    """a shape without bones; pictures through its .mtl"""
    import weapon_source_extractor as W
    r = W.read_obj(path)
    up = IS.obj_up(path) or "y"
    turn = axes if up == "y" else np.eye(3)
    V, T, N = (np.array(r[k], float).reshape(-1, n) for k, n in (("positions", 3), ("uvs", 2), ("normals", 3)))
    groups = dict(r["materials"])
    used = {id(t) for ts in groups.values() for t in ts}
    rest = [t for t in r["tris"] if id(t) not in used]
    if rest:
        groups["no_material"] = rest
    meshes, flags = [], []
    for m, tris in groups.items():
        c = np.array(tris).reshape(-1, 3)
        u, at = np.unique(c, axis=0, return_inverse=True)
        v, f = V[u[:, 0]] @ turn.T * 100, at.reshape(-1, 3)
        n = unit(N[u[:, 2]] @ turn.T) if len(N) and (u[:, 2] >= 0).all() else normals_of(v, f)
        uv = np.where(u[:, 1:2] >= 0, T[u[:, 1]] * (1, -1) + (0, 1), 0.0) if len(T) else np.zeros((len(u), 2))
        if not len(T):
            flags.append(flag("no_uv", m, "no picture coordinates in the file", "review"))
        meshes.append({"vp": v.astype(np.float32), "vn": n.astype(np.float32), "u0": uv.astype(np.float32), "f": f, "m": m, "mi": np.array([1]),
                       "wb": np.zeros(len(v), int), "wv": np.ones(len(v)), "name": m})
    if not meshes:
        raise PortError("%s has no triangles" % os.path.basename(path))
    return {"bones": [bone("root", -1, np.eye(4), [])], "meshes": meshes, "materials": _mtl(path), "clips": [], "flags": flags}


def _mtl(path):
    out, cur, base = {}, None, os.path.dirname(os.path.abspath(path))
    with open(path, encoding="utf-8", errors="replace") as f:
        libs = [ln.split(None, 1)[1].strip().strip('"') for ln in f if ln.lower().startswith("mtllib ")]
    slot = {"map_kd": "albedo", "map_bump": "normal", "bump": "normal", "norm": "normal", "map_ka": None, "map_pr": "rough"}
    for lib in libs:
        p = os.path.join(base, lib)
        if not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            for ln in f:
                a = ln.split(None, 1)
                if len(a) < 2:
                    continue
                k, v = a[0].lower(), a[1].strip()
                if k == "newmtl":
                    cur = out[v] = {"albedo": None, "normal": None, "rough_metal": None, "specgloss": None, "occlusion": None, "colour": [1, 1, 1, 1], "roughness": None, "alpha": "opaque"}
                elif cur is not None and k == "kd":
                    cur["colour"] = [float(x) for x in v.split()[:3]] + [1]
                elif cur is not None and slot.get(k):
                    q = os.path.normpath(os.path.join(base, v.split()[-1] if not os.path.isfile(os.path.join(base, v)) else v))
                    if os.path.isfile(q) and slot[k] in cur:
                        cur[slot[k]] = q
    return out


def change(part, R=None, s=1.0, clips=()):
    """turn and scale a whole model with its clips (a bone's own axes turn with it, so local values change the same way everywhere)"""
    R = np.eye(3) if R is None else np.asarray(R, float)
    q = [RIG.quat(R @ RIG.X.rot(b[4]) @ R.T) for b in part["bones"]]
    for b, k in zip(part["bones"], q):
        W = np.eye(4)
        W[:3, :3], W[:3, 3] = R @ b[5][:3, :3] @ R.T, R @ b[5][:3, 3] * s
        b[2], b[3], b[4], b[5] = W[:3, 3].copy(), R @ b[3] * s, k, W
    for m in part["meshes"]:
        m["vp"], m["vn"] = (m["vp"] @ R.T * s).astype(np.float32), (m["vn"] @ R.T).astype(np.float32)
    for c in clips:
        for t in c["tracks"].values():
            if t.get("loc"):
                t["loc"] = [(f, tuple((R @ np.array(v) * s).tolist())) for f, v in t["loc"]]
            if t.get("rot"):
                t["rot"] = [(f, tuple(RIG.quat(R @ RIG.X.rot(v) @ R.T).tolist())) for f, v in t["rot"]]


def copy_of(part):
    return copy.deepcopy({k: part[k] for k in ("bones", "meshes")})


def bounds(part):
    v = np.concatenate([m["vp"] for m in part["meshes"]])
    return v.min(0).astype(float), v.max(0).astype(float)
