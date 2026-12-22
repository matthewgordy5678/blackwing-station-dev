"""bo3_viewmodel_glb.py - original BO3 viewmodel (hands + gun) + original BO3 animation -> animated GLB (Claude 2, 2026-12-06).

Inputs are offline exports of the owner's own BO3 made with the installed GrayWolf (read-only):
  hands .semodel + gun .semodel (disk-export --type model --model-format semodel)
  anim  .seanim                  (disk-export --type anim  --anim-format seanim)
Output: one glTF 2.0 binary for the standalone/Godot route. NOT a BO7 asset; native BO7 writers stay fail-closed.

What is preserved, exactly:
  * every bone of hands and gun (gun's tag_weapon grafted under the hands' --attach bone, default tag_weapon_right)
  * every animated bone's keys at their original frames (time = frame / fps), LINEAR; bones without keys hold
    their bind pose; SEAnim per-bone "relative" modifiers are applied on top of the bind pose
  * notetracks (sound / rumble / clip_out / ...) in animations[0].extras.notetracks and a sidecar .json
Bone data is never rotated or scaled: Z-up -> Y-up and the unit scale live on ONE wrapper node
("bw_viewmodel_root"); --unit-scale defaults to 0.01: GrayWolf writes SE/Cast in CENTIMETRES by default (its "unit" setting scales game inches
by 2.54; LiveExport.cpp), so cm -> metres. Gauty's 32x map scale is a different,
untouched pipeline step. Animated bones that exist in neither model are listed in the report (never dropped silently).

  py -3.12 tools\\bo3_viewmodel_glb.py --hands H.semodel --gun G.semodel --anim A.seanim --out X.glb
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import semodel_reader as SM  # noqa: E402
import seanim_reader as SA  # noqa: E402

REL_MODIFIERS = {2}  # SEAnim per-bone modifier: 0 absolute, 1 additive, 2 relative, 3 delta


def cast_modes(cast_path):
    """{bone: {"loc"|"rot"|"scale": "absolute"|"relative"|"additive"}} from a Cast anim (same clip, same exporter).

    Measured 2026-12-06: GrayWolf's SEAnim of ai_zombie_base_walk_ad_v1 has NO bone modifiers while its Cast marks the
    translations of j_mainroot, tag_origin and 19 corrective/tag joints "relative" (j_mainroot keys ~(3.7,3.9,-7.4)
    vs bind z=94.6: absolute would drop the pelvis to the floor). Key values are identical in both files.
    """
    tp = os.path.join(HERE, "third_party", "cast")
    if tp not in sys.path:
        sys.path.insert(0, tp)
    import cast as C  # vendored MIT reader (tools/third_party/cast)
    anim = [n for r in C.Cast.load(cast_path).Roots() for n in r.ChildrenOfType(C.Animation)][0]
    kind = {"tx": "loc", "ty": "loc", "tz": "loc", "rq": "rot", "sx": "scale", "sy": "scale", "sz": "scale"}
    out = {}
    for cv in anim.Curves():
        k = kind.get(cv.KeyPropertyName())
        if k:
            out.setdefault(cv.NodeName(), {})[k] = cv.Mode()
    return out


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qnorm(q):
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx))


def mat_from_trs(t, q):
    x, y, z, w = q
    return [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w), 0,
            2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w), 0,
            2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y), 0,
            t[0], t[1], t[2], 1]  # column-major


def inverse_rigid(t, q):
    qi = (-q[0], -q[1], -q[2], q[3])
    ti = qrot(qi, t)
    return mat_from_trs((-ti[0], -ti[1], -ti[2]), qi)


def merge_skeleton(hands, gun, attach):
    names = [b["name"] for b in hands["bones"]]
    if gun is None:
        gun = {"bones": [], "meshes": []}
    elif attach not in names:
        raise ValueError("attach bone %s not in hands skeleton" % attach)
    bones = [dict(name=b["name"], parent=b["parent"], t=tuple(b["local_pos"]), q=qnorm(b["local_rot"]), src="hands")
             for b in hands["bones"]]
    off = len(bones)
    gun_map = {}
    # a hands tag that skins nothing may share its name with a gun bone (BO3 dempsey viewhands tag_flashlight under
    # tag_camera vs the AP9's weighted tag_flashlight, 2026-12-06): the gun copy is kept as "<name>@gun". A hands bone
    # that skins vertices stays a hard conflict.
    hands_weighted = {bi for m in hands.get("meshes", []) for vw in m.get("weights", []) for bi, w in vw if w > 0}
    for i, b in enumerate(gun["bones"]):
        nm = b["name"]
        if nm in names:
            if names.index(nm) in hands_weighted:
                raise ValueError("gun bone %s collides with a hands bone" % nm)
            nm = nm + "@gun"
        parent = names.index(attach) if b["parent"] < 0 else off + b["parent"]
        t, q = (tuple(b["local_pos"]), qnorm(b["local_rot"])) if b["parent"] >= 0 else ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))
        bones.append(dict(name=nm, parent=parent, t=t, q=q, src="gun", **({"renamed_from": b["name"]} if nm != b["name"] else {})))
        gun_map[i] = off + i
    # world bind (for inverse bind matrices)
    for i, b in enumerate(bones):
        if b["parent"] < 0:
            b["wt"], b["wq"] = b["t"], b["q"]
        else:
            p = bones[b["parent"]]
            if "wt" not in p:
                raise ValueError("bones are not parent-first ordered")
            pt = qrot(p["wq"], b["t"])
            b["wt"], b["wq"] = (p["wt"][0] + pt[0], p["wt"][1] + pt[1], p["wt"][2] + pt[2]), qnorm(qmul(p["wq"], b["q"]))
    return bones, {i: i for i in range(off)}, gun_map


class _Buf:
    def __init__(self):
        self.data = bytearray()
        self.views, self.accs = [], []

    def add(self, raw, comp, count, typ, target=None, mn=None, mx=None):
        while len(self.data) % 4:
            self.data.append(0)
        view = {"buffer": 0, "byteOffset": len(self.data), "byteLength": len(raw)}
        if target:
            view["target"] = target
        self.data += raw
        self.views.append(view)
        acc = {"bufferView": len(self.views) - 1, "componentType": comp, "count": count, "type": typ}
        if mn is not None:
            acc["min"], acc["max"] = mn, mx
        self.accs.append(acc)
        return len(self.accs) - 1


def _key_at(ks, f, rot=False):
    if f <= ks[0][0]:
        return ks[0][1]
    for i in range(1, len(ks)):
        if f <= ks[i][0]:
            (f0, a), (f1, b) = ks[i - 1], ks[i]
            u = (f - f0) / float(f1 - f0 or 1)
            if rot and sum(x * y for x, y in zip(a, b)) < 0:
                b = tuple(-x for x in b)
            v = tuple(x + (y - x) * u for x, y in zip(a, b))
            return qnorm(v) if rot else v
    return ks[-1][1]


def world_anim_to_local(anim, bones, scale=1.0, conjugate=False):
    """Model-space (world) keys -> local keys on the merged skeleton, frame by frame.

    Measured 2026-12-06 on the BO2 Blundergat that ships in the BO3 Mod Tools (xanim_export/black_ops_2, converted by
    GrayWolf xanimbin-to-seanim): the keys are MODEL-SPACE in inches (elbow->wrist distance 9.72..9.88 in on every frame
    = 24.7-25.1 cm, the BO3 forearm is 24.9 cm), and the stored rotations are the INVERSE of the bone's world rotation
    (tag_flash predicted from tag_weapon within 0.0004 in with the conjugate, 39.8 in off without).
    Bones without keys keep their bind local transform under their (animated) parent."""
    tr = anim["tracks"]
    frames = sorted({f for t in tr.values() for ks in t.values() for f, _v in ks})
    out = {b["name"]: {"loc": [], "rot": []} for b in bones if tr.get(b["name"], {}).get("loc") or tr.get(b["name"], {}).get("rot")}
    for f in frames:
        W = []
        for i, b in enumerate(bones):
            t = tr.get(b["name"], {})
            pw = W[b["parent"]] if b["parent"] >= 0 else ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))
            r = qrot(pw[1], b["t"])
            rest = ((pw[0][0] + r[0], pw[0][1] + r[1], pw[0][2] + r[2]), qnorm(qmul(pw[1], b["q"])))
            loc = tuple(c * scale for c in _key_at(t["loc"], f)) if t.get("loc") else rest[0]
            if t.get("rot"):
                q = _key_at(t["rot"], f, rot=True)
                q = qnorm((-q[0], -q[1], -q[2], q[3]) if conjugate else q)
            else:
                q = rest[1]
            W.append((loc, q))
            if b["name"] in out:
                iq = (-pw[1][0], -pw[1][1], -pw[1][2], pw[1][3])
                d = (loc[0] - pw[0][0], loc[1] - pw[0][1], loc[2] - pw[0][2])
                out[b["name"]]["loc"].append((f, qrot(iq, d)))
                out[b["name"]]["rot"].append((f, qnorm(qmul(iq, q))))
    a = dict(anim)
    a["tracks"] = out
    a["modifiers"] = {}
    a["modes"] = None
    a["space_converted"] = {"from": "world", "scale": scale, "conjugate": conjugate, "frames": len(frames)}
    return a


def combine(gun, extra, parent):
    """Attach a separate part model (e.g. a magazine whose root is tag_clip) under a gun bone. Both files must be in the same
    model space (GrayWolf view parts: every root at the origin, identity) -- checked, never assumed."""
    names = [b["name"] for b in gun["bones"]]
    if parent not in names:
        raise ValueError("extra parent bone %s not in gun skeleton" % parent)
    pi = names.index(parent)
    pw = gun["bones"][pi]
    for b in (pw, [b for b in extra["bones"] if b["parent"] < 0][0]):
        if max(abs(x) for x in b.get("world_pos", b["local_pos"])) > 1e-4 or abs(abs(qnorm(b.get("world_rot", b["local_rot"]))[3]) - 1) > 1e-6:
            raise ValueError("extra model root / parent %s is not at the origin: model spaces differ, refusing" % b["name"])
    off = len(gun["bones"])
    bones = list(gun["bones"])
    for b in extra["bones"]:
        if b["name"] in names:
            raise ValueError("extra bone %s already in gun" % b["name"])
        bones.append(dict(b, parent=pi if b["parent"] < 0 else off + b["parent"]))
    meshes = list(gun["meshes"])
    for m in extra["meshes"]:
        m = dict(m)
        if m.get("weights"):
            m["weights"] = [[(j + off, w) for j, w in vw] for vw in m["weights"]]
        meshes.append(m)
    return {"bones": bones, "meshes": meshes}


def write_primitive(buf, m, bmap, xform=None):
    """One reader mesh -> glTF primitive (POSITION/NORMAL/TEXCOORD_0/JOINTS_0/WEIGHTS_0 + indices). Shared by the viewmodel
    and character builders. xform(p, normal=False) moves points / normals into the skin's bind space (None = as is)."""
    xf = xform or (lambda p, normal=False: p)
    pos = [xf(p) for p in m["positions"]]
    nrm = [xf(n, True) for n in m["normals"]] if m["normals"] else None
    mn = [min(p[k] for p in pos) for k in range(3)]
    mx = [max(p[k] for p in pos) for k in range(3)]
    attrs = {"POSITION": buf.add(b"".join(struct.pack("<3f", *p) for p in pos), 5126, len(pos), "VEC3", 34962, mn, mx)}
    if nrm:
        attrs["NORMAL"] = buf.add(b"".join(struct.pack("<3f", *qnorm(n + (0.0,))[:3]) if any(n) else struct.pack("<3f", 0, 0, 1)
                                           for n in nrm), 5126, len(pos), "VEC3", 34962)
    if m["uvs"]:
        attrs["TEXCOORD_0"] = buf.add(b"".join(struct.pack("<2f", *uv) for uv in m["uvs"]), 5126, len(pos), "VEC2", 34962)
    if m["weights"]:
        js, ws = bytearray(), bytearray()
        for vw in m["weights"]:
            top = sorted(vw, key=lambda x: -x[1])[:4]
            top += [(0, 0.0)] * (4 - len(top))
            tot = sum(w for _j, w in top) or 1.0
            js += struct.pack("<4H", *[bmap[j] for j, _w in top])
            ws += struct.pack("<4f", *[w / tot for _j, w in top])
        attrs["JOINTS_0"] = buf.add(bytes(js), 5123, len(pos), "VEC4", 34962)
        attrs["WEIGHTS_0"] = buf.add(bytes(ws), 5126, len(pos), "VEC4", 34962)
    # Readers return SEModel triangle order, which is CLOCKWISE against the stored vertex normals (measured
    # 2026-12-06: 3/7,046 Ray Gun triangles agree in that order). glTF front faces are counter-clockwise, so
    # write (a, c, b); the Cast file's own order is already CCW. Checked by test_glb_faces_point_outward.
    tri = m["indices"]
    tri = [tri[i + k] for i in range(0, len(tri) - 2, 3) for k in (0, 2, 1)]
    ind = buf.add(struct.pack("<%dI" % len(tri), *tri), 5125, len(tri), "SCALAR", 34963)
    return {"attributes": attrs, "indices": ind}


def anim_channels(buf, anim, bones, idx, modes, anim_scale=1.0):
    """Animation keys -> glTF samplers/channels on skeleton `bones` (node index = bone index). Returns
    (channels, samplers, animated, missing, relative_channels). Shared by the viewmodel and character builders."""
    fps = anim["fps"]
    channels, samplers, animated, missing, relative_channels = [], [], [], [], []
    for name, tr in anim["tracks"].items():
        if not any(tr.get(k) for k in ("loc", "rot", "scale")):
            continue
        if name not in idx:
            missing.append(name)
            continue
        bi = idx[name]
        rel_se = anim["modifiers"].get(name) in REL_MODIFIERS
        bmode = (modes or {}).get(name, {})
        bt, bq = bones[bi]["t"], bones[bi]["q"]
        animated.append(name)
        for label, path, typ in (("loc", "translation", "VEC3"), ("rot", "rotation", "VEC4"), ("scale", "scale", "VEC3")):
            ks = tr.get(label) or []
            if not ks:
                continue
            times = [fr / fps for fr, _v in ks]
            m = bmode.get(label)
            if m not in (None, "absolute", "relative"):
                raise ValueError("bone %s %s mode %s not supported" % (name, label, m))
            rel = (m == "relative") if modes is not None and m else rel_se
            if rel:
                relative_channels.append("%s.%s" % (name, label))
            vals = []
            for _fr, v in ks:
                if label == "loc":
                    v = tuple((0.0 if rel else bt[c]) if v[c] is None else v[c] * anim_scale for c in range(3))
                    vals.append((v[0] + bt[0], v[1] + bt[1], v[2] + bt[2]) if rel else v)
                elif label == "scale":
                    vals.append(tuple(1.0 if x is None else x for x in v))
                elif label == "rot":
                    vals.append(qnorm(qmul(bq, v)) if rel else qnorm(v))
            ti = buf.add(struct.pack("<%df" % len(times), *times), 5126, len(times), "SCALAR", None, [min(times)], [max(times)])
            vi = buf.add(b"".join(struct.pack("<%df" % len(x), *x) for x in vals), 5126, len(vals), typ)
            samplers.append({"input": ti, "output": vi, "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": bi, "path": path}})
    return channels, samplers, animated, missing, relative_channels


def cast_material(buf, doc, cache, m, max_size=1024):
    """GrayWolf Cast material (mesh "material" + "material_slots": albedo / normal / gloss / ao, images/*.png next to the model)
    -> glTF material index, cached per (model folder, material). albedo -> baseColor (MASK when its alpha has cut-out texels),
    normal as is (GrayWolf "xy" maps carry a rebuilt Z in blue; Y orientation not verified), roughness = 1 - gloss (G),
    occlusion = ao (R). Approximation of BO3's spec/gloss shader, stated in extras. None when nothing resolves."""
    from PIL import Image
    key = (m.get("_dir"), m.get("material"))
    if key in cache:
        return cache[key]
    slots = {k: os.path.join(m.get("_dir") or "", v) for k, v in (m.get("material_slots") or {}).items()}
    slots = {k: p for k, p in slots.items() if os.path.isfile(p)}

    def img(pil, name):
        if max_size and max(pil.size) > max_size:
            s = max_size / float(max(pil.size))
            pil = pil.resize((max(1, int(pil.size[0] * s)), max(1, int(pil.size[1] * s))), Image.LANCZOS)
        b = io.BytesIO()
        pil.save(b, "PNG", compress_level=6)
        raw = b.getvalue()
        while len(buf.data) % 4:
            buf.data.append(0)
        buf.views.append({"buffer": 0, "byteOffset": len(buf.data), "byteLength": len(raw)})
        buf.data += raw
        doc.setdefault("images", []).append({"bufferView": len(buf.views) - 1, "mimeType": "image/png", "name": name})
        doc.setdefault("textures", []).append({"source": len(doc["images"]) - 1, "sampler": 0})
        return len(doc["textures"]) - 1

    if not slots.get("albedo"):
        cache[key] = None
        return None
    doc.setdefault("samplers", [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}])
    mat = {"name": m.get("material") or "material", "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 1.0},
           "extras": {"bw_source": {k: os.path.basename(v) for k, v in slots.items()},
                      "bw_note": "BO3 spec/gloss mapped to metal-rough: roughness = 1 - gloss, metallic 0. Approximation."}}
    alb = Image.open(slots["albedo"]).convert("RGBA")
    cut = alb.getchannel("A").getextrema()[0] < 128
    mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": img(alb if cut else alb.convert("RGB"), os.path.basename(slots["albedo"]))}
    if cut:
        mat["alphaMode"], mat["alphaCutoff"], mat["doubleSided"] = "MASK", 0.5, True
    if slots.get("normal"):
        mat["normalTexture"] = {"index": img(Image.open(slots["normal"]).convert("RGB"), os.path.basename(slots["normal"]))}
    g, ao = slots.get("gloss"), slots.get("ao")
    if ao and os.path.basename(ao).startswith("$"):  # $occlusion = constant white placeholder
        ao = None
    if g or ao:
        size = Image.open(g or ao).size
        rough = Image.eval(Image.open(g).convert("RGB").getchannel("G"), lambda v: 255 - v) if g else Image.new("L", size, 255)
        occ = Image.open(ao).convert("RGB").getchannel("R").resize(rough.size) if ao else Image.new("L", rough.size, 255)
        t = img(Image.merge("RGB", (occ, rough, Image.new("L", rough.size, 0))), (m.get("material") or "m") + "_orm")
        mat["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": t}
        if ao:
            mat["occlusionTexture"] = {"index": t}
    doc.setdefault("materials", []).append(mat)
    cache[key] = len(doc["materials"]) - 1
    return cache[key]


def build(hands_path, gun_path, anim_path, out_path, attach="tag_weapon_right", unit_scale=0.01, cast_path="auto", extras=(), anim_scale=1.0, anim_space="local", anim_rot_conjugate=False, textures=False, max_texture=1024):
    import cast_reader as CR

    def model(p):
        if p.lower().endswith(".cast"):
            r = CR.read_model(p)
        elif p.lower().endswith(".xmodel_bin"):
            import xmodel_bin_reader as XB  # BO3 Mod Tools binary XMODEL_EXPORT (inches -> cm)
            r = XB.read(p)
        else:
            r = SM.read(p)
        if textures:
            for mm in r.get("meshes", []):
                mm["_dir"] = os.path.dirname(os.path.abspath(p))
        return r

    hands = model(hands_path)
    gun = model(gun_path) if gun_path else None
    for ep, parent in extras:
        if gun is None:
            raise ValueError("--extra needs --gun")
        gun = combine(gun, model(ep), parent)
    if anim_path.lower().endswith(".cast"):
        anim = CR.read_anim_keys(anim_path)
        cast_path = anim_path
    else:
        anim = SA.read_keys(anim_path)
    if cast_path == "auto":
        cand = os.path.splitext(anim_path)[0] + ".cast"
        cast_path = cand if os.path.isfile(cand) else None
    modes = anim.get("modes") if anim.get("source") == "cast" else (cast_modes(cast_path) if cast_path else None)
    bones, hmap, gmap = merge_skeleton(hands, gun, attach)
    renamed = [b["renamed_from"] for b in bones if b.get("renamed_from")]
    keyed = [n for n in renamed if n in anim.get("tracks", {})]
    if keyed:
        raise ValueError("%s keys %s, which both the hands and the gun carry: the target bone is ambiguous" % (anim_path, ", ".join(keyed)))
    conventions = {"anim_space": anim_space, "basis": "caller"}
    if anim_space == "auto":
        # evidence-based (tools/bw_asset_readers.py): own motion first, then the unanimous decisive clips of the same folder;
        # undecided -> refuse (fail closed), never guess
        import glob as _glob
        import bw_asset_readers as R
        c = R.infer_anim_conventions(anim)
        basis = "own_motion"
        if c["space"] == "unknown" or c["rot_conjugate"] is None:
            ext = os.path.splitext(anim_path)[1]
            # siblings of the SAME weapon only (first two name tokens, e.g. viewmodel_blundergat_*), at most 80 clips
            fam = "_".join(os.path.basename(anim_path).split("_")[:2])
            sib = sorted(_glob.glob(os.path.join(os.path.dirname(os.path.abspath(anim_path)), fam + "_*" + ext)))[:80]
            if os.path.abspath(anim_path) not in [os.path.abspath(x) for x in sib]:
                sib.append(anim_path)
            fc = R.infer_folder_conventions(sib).get(os.path.join(os.path.dirname(os.path.abspath(anim_path)), os.path.basename(anim_path)))
            if not fc or fc["space"] == "unknown" or fc["rot_conjugate"] is None:
                raise ValueError("%s: anim space/rotation convention not decisive from its own motion or its folder; pass --anim-space" % anim_path)
            c, basis = fc, fc["basis"]
        u = R.infer_unit_scale(anim=anim, space=c["space"])
        if c["space"] == "world":
            if u["scale"] is None:
                raise ValueError("%s: world-space anim but units not identified from the forearm length; pass --anim-scale" % anim_path)
            anim_scale = u["scale"]
        anim_space, anim_rot_conjugate = c["space"], bool(c["rot_conjugate"])
        conventions = {"anim_space": anim_space, "rot_conjugate": anim_rot_conjugate, "anim_scale": anim_scale, "basis": basis,
                       "units_evidence": u["evidence"], "rotation_test": c.get("evidence", {}).get("rotation_test_max_spread")}
    if anim_space == "world":
        anim = world_anim_to_local(anim, bones, anim_scale, anim_rot_conjugate)
        modes, cast_path, anim_scale = None, None, 1.0
    elif anim_space != "local":
        raise ValueError("anim_space must be local or world")
    idx = {b["name"]: i for i, b in enumerate(bones)}
    buf = _Buf()
    nodes = [{"name": b["name"], "translation": list(b["t"]), "rotation": list(b["q"])} for b in bones]
    for i, b in enumerate(bones):
        if b["parent"] >= 0:
            nodes[b["parent"]].setdefault("children", []).append(i)
    roots = [i for i, b in enumerate(bones) if b["parent"] < 0]
    s = math.sqrt(0.5)
    wrapper = len(nodes)
    nodes.append({"name": "bw_viewmodel_root", "rotation": [-s, 0.0, 0.0, s], "scale": [unit_scale] * 3, "children": roots})
    ibm = b"".join(struct.pack("<16f", *inverse_rigid(b["wt"], b["wq"])) for b in bones)
    ibm_acc = buf.add(ibm, 5126, len(bones), "MAT4")
    skin = {"joints": list(range(len(bones))), "inverseBindMatrices": ibm_acc, "skeleton": roots[0]}
    meshes, mesh_nodes = [], []
    # gun vertices are in the gun file's model space; move them into the merged bind space:
    # v' = merged_root_world * inverse(file_root_world) * v  (hands are already in their own bind space)
    groot = [i for i, b in enumerate(gun["bones"]) if b["parent"] < 0][0] if gun else None
    fb = gun["bones"][groot] if gun else {"local_rot": (0, 0, 0, 1), "local_pos": (0, 0, 0)}
    fq = qnorm(fb.get("world_rot", fb["local_rot"]))
    ft = tuple(fb.get("world_pos", fb["local_pos"]))
    mb = bones[gmap[groot]] if gun else {"wq": (0, 0, 0, 1), "wt": (0, 0, 0)}
    dq = qnorm(qmul(mb["wq"], (-fq[0], -fq[1], -fq[2], fq[3])))
    rt = qrot(dq, ft)
    dt = (mb["wt"][0] - rt[0], mb["wt"][1] - rt[1], mb["wt"][2] - rt[2])

    def to_bind(src, p, normal=False):
        if src != "gun":
            return p
        r = qrot(dq, p)
        return r if normal else (r[0] + dt[0], r[1] + dt[1], r[2] + dt[2])

    tex_doc, tex_cache = {}, {}
    for src, model, bmap in (("hands", hands, hmap), ("gun", gun or {"meshes": []}, gmap)):
        for mi, m in enumerate(model["meshes"]):
            if not m["verts"] or not m["indices"]:
                continue
            prim = write_primitive(buf, m, bmap, lambda p, normal=False, _s=src: to_bind(_s, p, normal))
            if textures and m.get("material_slots"):
                mat_i = cast_material(buf, tex_doc, tex_cache, m, max_texture)
                if mat_i is not None:
                    prim["material"] = mat_i
            meshes.append({"name": "%s_%d" % (src, mi), "primitives": [prim]})
            mesh_nodes.append(len(nodes))
            nodes.append({"name": "%s_mesh_%d" % (src, mi), "mesh": len(meshes) - 1, "skin": 0})
    # animation
    fps = anim["fps"]
    channels, samplers, animated, missing, relative_channels = anim_channels(buf, anim, bones, idx, modes, anim_scale)
    notes = [[round(fr / fps, 6), n] for fr, n in sorted(anim["notes"])]
    name = os.path.splitext(os.path.basename(anim_path))[0]
    doc = {"asset": {"version": "2.0", "generator": "Blackwing bo3_viewmodel_glb.py (Claude 2)"},
           "scene": 0, "scenes": [{"nodes": [wrapper] + mesh_nodes}], "nodes": nodes, "meshes": meshes,
           "skins": [skin], "animations": [{"name": name, "channels": channels, "samplers": samplers,
                                             "extras": {"notetracks": notes, "fps": fps, "frames": anim["frames"],
                                                        "duration_s": round(anim["frames"] / fps, 6)}}],
           "buffers": [{"byteLength": 0}], "bufferViews": buf.views, "accessors": buf.accs,
           "extras": {"source": "original asset from the owner's install (%s)" % ", ".join(sorted({m.get("source", "semodel") for m in [hands] + ([gun] if gun else [])} | {anim.get("source", "seanim")})),
                      "level": "offline/standalone; not BO7", "unit_scale_on_wrapper": unit_scale, "attach": attach,
                      "anim_conventions": conventions}}
    if tex_doc:  # only with textures=True, so default builds stay byte-identical
        doc.update(tex_doc)
    while len(buf.data) % 4:
        buf.data.append(0)
    doc["buffers"][0]["byteLength"] = len(buf.data)
    js = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    glb = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(buf.data))
    glb += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(buf.data), 0x004E4942) + bytes(buf.data)
    tmp = out_path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(glb)
    os.replace(tmp, out_path)
    report = {"glb": out_path, "bones": len(bones), "hands_bones": len(hands["bones"]), "gun_bones": len(gun["bones"]) if gun else 0,
              "anim_bones_with_keys": len(animated) + len(missing), "animated_preserved": len(animated),
              "animated_not_in_models": missing, "channels": len(channels), "meshes": len(meshes),
              "verts": sum(m["verts"] for m in hands["meshes"] + (gun["meshes"] if gun else [])), "fps": fps, "frames": anim["frames"],
              "duration_s": round(anim["frames"] / fps, 6), "notetracks": notes, "attach": attach if gun else None, "renamed_gun_bones": renamed,
              "unit_scale": unit_scale, "anim_scale": anim_scale, "anim_space": anim.get("space_converted") or "local", "mode_source": "cast:" + os.path.basename(cast_path) if cast_path else "seanim_modifiers_only",
              "relative_channels": relative_channels, "anim_conventions": conventions}
    with open(os.path.splitext(out_path)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    return report


WRIST_GAP_MAX_CM = 15.0  # correct builds: Ray Gun 5.4, M1911 4-8, Blundergat 9.5; wrong units (local M1911 x2.54) 20.5


def batch(calibration_dir, models_dir, anim_dirs, hands_path, out_dir, states=("reload", "reload_empty", "fire", "idle"), report_path=None, textures=False, max_texture=1024):
    """Every calibrated gun (data/weapon_calibration/<gun>.json: base + anim states) -> one animated GLB of its first
    available clip (priority order of `states`), moving parts attached from evidence (find_part_models), conventions
    auto, then validate_glb. Never stops on one gun: each failure is recorded with its reason. Offline only."""
    import glob as _glob
    import bw_asset_readers as R
    rows = []
    for f in sorted(_glob.glob(os.path.join(calibration_dir, "*.json"))):
        try:
            cal = json.load(open(f, encoding="utf-8-sig"))
        except ValueError:
            continue
        if not isinstance(cal, dict) or "base" not in cal or "states" not in cal:
            continue
        row = {"gun": cal.get("gun"), "base": cal["base"]}
        rows.append(row)
        gun = os.path.join(models_dir, "wpn_%s_view" % cal["base"], "wpn_%s_view_LOD0.cast" % cal["base"])
        if not os.path.isfile(gun):
            row["status"] = "no view model export"
            continue
        clip = None
        for st in states:
            for name in sorted(cal["states"].get(st, []), key=lambda n: (len(n), n)):  # canonical clip first (not dw_/ext/quick)
                for d in anim_dirs:
                    for ext in (".cast", ".seanim"):
                        if clip is None and os.path.isfile(os.path.join(d, name + ext)):
                            clip, row["state"] = os.path.join(d, name + ext), st
        if clip is None:
            row["status"] = "no clip of states %s exported" % ",".join(states)
            continue
        row["clip"] = os.path.basename(clip)
        try:
            gb = [b["name"] for b in R.read_model(gun)["bones"]]
            parts = R.find_part_models(gun, R.read_anim(clip)["tracks"].keys(), gb)
            row["parts"] = [{"kind": p["kind"], "root": p["root"]} for p in parts]
            out = os.path.join(out_dir, row["gun"], os.path.splitext(row["clip"])[0] + ".glb")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            r = build(hands_path, gun, clip, out, extras=[(p["model"], p["parent"]) for p in parts], anim_space="auto",
                      textures=textures, max_texture=max_texture)
            row.update(glb=out, animated_preserved=r["animated_preserved"], animated_missing=r["animated_not_in_models"],
                       notetracks=len(r["notetracks"]), conventions={k: r["anim_conventions"].get(k) for k in ("anim_space", "rot_conjugate", "anim_scale", "basis")})
            v = R.validate_glb(out)
            row.update(invalid_jumps=v["invalid_jump_count"], bones_off_bind=v["bone_length"]["bones_off_bind"],
                       intentional_jump_bones=list(v["intentional_jump_bones"])[:8], wrist_gap_cm=v["wrist_gap_cm"])
            why = []
            if v["invalid_jump_count"]:
                why.append("%d invalid jumps" % v["invalid_jump_count"])
            if v["bone_length"]["bones_off_bind"]:
                why.append("%d bones off bind" % v["bone_length"]["bones_off_bind"])
            ri = (v["wrist_gap_cm"].get("ri") or {}).get("median")
            if ri is not None and ri > WRIST_GAP_MAX_CM:
                why.append("right wrist %.1f cm from the gun (median)" % ri)
            row["faces_outward_share"] = v["faces"]["share"]
            if v["faces"]["share"] is not None and v["faces"]["share"] < 0.95:
                why.append("only %.1f%% of triangles face outward" % (100 * v["faces"]["share"]))
            row["status"] = "check: " + "; ".join(why) if why else "ok"
        except Exception as exc:  # recorded, never hidden
            row["status"] = "error: %s" % exc
    summary = {"by_status": {}, "guns": len(rows)}
    for r in rows:
        k = r["status"].split(":")[0]
        summary["by_status"][k] = summary["by_status"].get(k, 0) + 1
    rep = {"tool": "bo3_viewmodel_glb.py batch (Claude 2)", "level": "offline/standalone GLB; not BO7", "hands": hands_path,
           "summary": summary, "rows": rows}
    if report_path:
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=1)
    return rep


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["batch"]:
        bp = argparse.ArgumentParser(description="batch: every calibrated gun -> animated GLB + validation")
        bp.add_argument("cmd")
        bp.add_argument("--calibration-dir", required=True)
        bp.add_argument("--models", required=True)
        bp.add_argument("--anims", required=True, help="comma-separated anim folders, searched in order")
        bp.add_argument("--hands", required=True)
        bp.add_argument("--out", required=True)
        bp.add_argument("--states", default="reload,reload_empty,fire,idle")
        bp.add_argument("--report", required=True)
        bp.add_argument("--textures", action="store_true", help="embed the original GrayWolf Cast materials (albedo/normal/gloss/ao)")
        bp.add_argument("--max-texture", type=int, default=1024)
        b = bp.parse_args(argv)
        rep = batch(b.calibration_dir, b.models, b.anims.split(","), b.hands, b.out, tuple(b.states.split(",")), b.report,
                    textures=b.textures, max_texture=b.max_texture)
        print(json.dumps(rep["summary"]))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hands", required=True, help="hands / character SEModel")
    ap.add_argument("--gun", default="", help="weapon SEModel; omit for a single model (zombie, character)")
    ap.add_argument("--anim", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--attach", default="tag_weapon_right")
    ap.add_argument("--unit-scale", type=float, default=0.01, help="GrayWolf SE/Cast default unit is cm (x2.54 of game inches) -> 0.01")
    ap.add_argument("--anim-scale", type=float, default=1.0, help="multiply anim translations (2.54: an inch anim, e.g. from xanim_bin, on cm models)")
    ap.add_argument("--anim-space", choices=("local", "world", "auto"), default="local",
                    help="world: model-space keys (BO2 xanim_export via GrayWolf xanimbin-to-seanim), converted per frame; "
                         "auto: inferred from the arm chains with evidence (refuses when not decisive)")
    ap.add_argument("--anim-rot-conjugate", action="store_true", help="stored rotations are inverse world rotations (xanimbin-to-seanim)")
    ap.add_argument("--extra", action="append", default=[], help="part model@parent_bone, e.g. mag_view.cast@tag_weapon (repeatable)")
    ap.add_argument("--cast", default="auto", help="Cast anim of the same clip for per-bone modes (auto: sibling .cast; none)")
    a = ap.parse_args(argv)
    r = build(a.hands, a.gun or None, a.anim, a.out, a.attach, a.unit_scale, None if a.cast == "none" else a.cast,
              [tuple(e.rsplit("@", 1)) for e in a.extra], a.anim_scale,
              a.anim_space, a.anim_rot_conjugate)
    print(json.dumps({k: v for k, v in r.items() if k != "notetracks"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
