"""cast_reader.py (Claude 2, 2026-12-06): GrayWolf .cast model/anim -> the same dicts as semodel_reader.read() and
seanim_reader.read_keys(), so tools/bo3_viewmodel_glb.py can take Cast input without a second pipeline.

Uses the vendored MIT reader with a local file-close fix in tools/third_party/cast. Read-only.
Cast animation curves are per component (tx, ty, tz, rq, sx, sy, sz) with their own key frames; components are merged
per bone on the union of key frames with linear interpolation (Cast curves are linear between keys).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_TP = os.path.join(HERE, "third_party", "cast")
if _TP not in sys.path:
    sys.path.insert(0, _TP)
import cast as C  # noqa: E402


class CastError(ValueError):
    pass


def _first(path, typ):
    nodes = [n for r in C.Cast.load(path).Roots() for n in r.ChildrenOfType(typ)]
    if not nodes:
        raise CastError("%s has no %s node" % (path, typ.__name__))
    return nodes[0]


def _grp(flat, n):
    return [tuple(flat[i:i + n]) for i in range(0, len(flat), n)]


def read_model(path, meshes=True):
    m = _first(path, C.Model)
    sk = m.Skeleton()
    bones = []
    for i, b in enumerate(sk.Bones() if sk else []):
        p = b.ParentIndex()
        p = -1 if p is None or p < 0 or p >= 0xFFFFFFFF else p
        if p == i:
            raise CastError("bone %s is its own parent" % b.Name())
        bones.append({"name": b.Name(), "parent": p,
                      "local_pos": tuple(b.LocalPosition() or (0, 0, 0)), "local_rot": tuple(b.LocalRotation() or (0, 0, 0, 1)),
                      "world_pos": tuple(b.WorldPosition() or (0, 0, 0)), "world_rot": tuple(b.WorldRotation() or (0, 0, 0, 1))})
    out = []
    for me in m.Meshes():
        pos = list(me.VertexPositionBuffer() or [])
        nv = len(pos) // 3
        faces = list(me.FaceBuffer() or [])
        d = {"verts": nv, "faces": len(faces) // 3, "uv_layers": me.UVLayerCount() or 0,
             "max_influence": me.MaximumWeightInfluence() or 0, "name": me.Name()}
        mt = me.Material()
        if mt is not None:  # GrayWolf Cast: material name + slot -> image path relative to the model folder (images/...)
            d["material"] = mt.Name()
            d["material_slots"] = {k: v.Path() for k, v in mt.Slots().items() if v is not None and hasattr(v, "Path") and v.Path()}
        if meshes:
            if faces and max(faces) >= nv:
                raise CastError("face index out of range in %s" % path)
            nrm = me.VertexNormalBuffer()
            uv = me.VertexUVLayerBuffer(0) if d["uv_layers"] else None
            d["positions"] = _grp(pos, 3)
            d["normals"] = _grp(list(nrm), 3) if nrm else None
            d["uvs"] = _grp(list(uv), 2) if uv else None
            # GrayWolf writes Cast triangles in the opposite winding to its SEModel (c,b,a vs a,b,c; measured on the
            # Ray Gun and Dempsey hands, 100% of faces); normalise to the SEModel order the GLB path was verified with
            d["indices"] = [faces[i + k] for i in range(0, len(faces), 3) for k in (2, 1, 0)]
            wb, wv, mi = me.VertexWeightBoneBuffer(), me.VertexWeightValueBuffer(), d["max_influence"]
            if wb and wv and mi:
                wb, wv = list(wb), list(wv)
                d["weights"] = [[(wb[k * mi + j], wv[k * mi + j]) for j in range(mi) if wv[k * mi + j] > 0] or [(wb[k * mi], 1.0)]
                                for k in range(nv)]
            elif bones:  # rigid mesh: Cast omits weights when every vertex follows bone 0
                d["weights"] = [[(0, 1.0)] for _ in range(nv)]
            else:
                d["weights"] = None
        out.append(d)
    return {"bones": bones, "meshes": out, "source": "cast"}


def _sample(kf, kv, f):
    if f <= kf[0]:
        return kv[0]
    for i in range(1, len(kf)):
        if f <= kf[i]:
            t = (f - kf[i - 1]) / float(kf[i] - kf[i - 1] or 1)
            return tuple(a + (b - a) * t for a, b in zip(kv[i - 1], kv[i]))
    return kv[-1]


def read_anim_keys(path):
    """-> {"fps", "frames", "tracks": {bone: {"loc"|"rot"|"scale": [(frame, values)]}}, "notes": [(frame, name)],
    "modifiers": {}, "modes": {bone: {"loc"|"rot"|"scale": mode}}}"""
    a = _first(path, C.Animation)
    fps = float(a.Framerate() or 30.0)
    chans, modes, last = {}, {}, 0
    kind = {"tx": ("loc", 0), "ty": ("loc", 1), "tz": ("loc", 2), "rq": ("rot", None), "sx": ("scale", 0), "sy": ("scale", 1), "sz": ("scale", 2)}
    for cv in a.Curves():
        k = kind.get(cv.KeyPropertyName())
        if not k:
            continue
        kf = [int(f) for f in cv.KeyFrameBuffer() or []]
        kv = list(cv.KeyValueBuffer() or [])
        if not kf:
            continue
        kv = _grp(kv, 4) if k[0] == "rot" else [(v,) for v in kv]
        if len(kv) != len(kf):
            raise CastError("curve %s.%s: %d frames vs %d values" % (cv.NodeName(), cv.KeyPropertyName(), len(kf), len(kv)))
        last = max(last, kf[-1])
        chans.setdefault(cv.NodeName(), {}).setdefault(k[0], {})[k[1]] = (kf, kv)
        modes.setdefault(cv.NodeName(), {})[k[0]] = cv.Mode()
    tracks = {}
    for bone, ch in chans.items():
        t = {}
        for label, comps in ch.items():
            if label == "rot":
                t["rot"] = list(zip(*comps[None]))
                continue
            frames = sorted({f for kf, _ in comps.values() for f in kf})
            # a component without a curve keeps its bind/rest value: None here, filled in by the GLB builder
            t[label] = [(f, tuple(_sample(*comps[c], f)[0] if c in comps else None for c in range(3))) for f in frames]
        tracks[bone] = t
    notes = sorted((int(f), nt.Name()) for nt in a.Notifications() for f in (nt.KeyFrameBuffer() or []))
    return {"fps": fps, "frames": last + 1, "tracks": tracks, "notes": notes, "modifiers": {}, "modes": modes, "source": "cast"}
