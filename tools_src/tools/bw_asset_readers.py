r"""bw_asset_readers.py (Claude 2, 2026-12-06): one entry point for the ORIGINAL-asset readers used by the Universal Asset
Factory (tools/bw_asset_hub.py) and tools/bo3_viewmodel_glb.py. Pure Python, read-only, no install.

Formats (detected by magic, not by name):
  Cast  (.cast, "cast")       tools/cast_reader.py          GrayWolf default export; per-curve absolute/relative modes
  SEModel (.semodel, "SEModel") tools/semodel_reader.py
  SEAnim  (.seanim, "SEAnim")   tools/seanim_reader.py
  XMODEL_BIN ("*LZ4*")          tools/xmodel_bin_reader.py    BO3 Mod Tools binary XMODEL_EXPORT (e.g. BO2 Blundergat)

Conventions are INFERRED from the data with recorded evidence, never assumed from the file name:
  infer_anim_conventions(anim)     local vs model-space keys, rotation stored as-is or inverse (conjugate)
  infer_unit_scale(anim|model)     cm vs inch from a known limb (BO3 forearm j_elbow -> j_wrist = 24.9 cm)
  find_part_models(gun, missing)   magazine / battery / slide part models whose root bone the anim drives
  classify_jumps(per-bone tracks)  intentional hide/teleport (shells, mags, batteries) vs invalid limb jumps

  py -3.12 tools\bw_asset_readers.py info <file>             format, counts, units/conventions with evidence
  py -3.12 tools\bw_asset_readers.py conventions <anim>      anim space / rotation / units only
  py -3.12 tools\bw_asset_readers.py find <name> [--verify]  path of a recovered Cast anim from Claude 5's index
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

BO3_FOREARM_CM = 24.9   # c_zom_der_dempsey_viewhands j_elbow_ri -> j_wrist_ri, measured 2026-12-06
HAND_BONE_PREFIXES = ("j_shoulder", "j_elbow", "j_wrist", "j_index", "j_mid", "j_ring", "j_pinky", "j_thumb", "j_clavicle")
PART_BONE_HINTS = ("ammo", "shell", "bullet", "clip", "mag", "battery", "slide", "brass", "casing", "loader", "round", "cell")


CAST_INDEX = os.environ.get("BW_ANIM_CAST_INDEX", r"E:\Blackwing_Temp\asset_recovery\anim_cast_index.json")
_CAST_INDEX_CACHE = {}


def find_anim(name, index_path=None, verify=False):
    """Look an anim up by name in Claude 5's read-only Cast index (blackwing.anim_cast_index/1; files stay in place).

    Returns a list of {path, src, bytes, sha256, has_seanim_twin, exists[, sha_ok]}; [] when the index is missing or the
    name is unknown. A name may match more than one source. verify=True re-hashes the file (sha_ok)."""
    import hashlib
    p = index_path or CAST_INDEX
    if p not in _CAST_INDEX_CACHE:
        try:
            with open(p, encoding="utf-8-sig") as fh:
                d = json.load(fh)
            by = {}
            for r in d.get("rows", []):
                by.setdefault(r["name"].lower(), []).append(r)
            _CAST_INDEX_CACHE[p] = (d.get("roots", {}), by)
        except (OSError, ValueError):
            _CAST_INDEX_CACHE[p] = ({}, {})
    roots, by = _CAST_INDEX_CACHE[p]
    key = os.path.splitext(os.path.basename(name))[0].lower()
    out = []
    for r in by.get(key, []):
        root = roots.get(r.get("src"))
        path = os.path.join(root, r["rel"]) if root else None
        hit = {"path": path, "src": r.get("src"), "bytes": r.get("bytes"), "sha256": r.get("sha256"),
               "has_seanim_twin": r.get("has_seanim_twin"), "exists": bool(path and os.path.isfile(path))}
        if verify and hit["exists"]:
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            hit["sha_ok"] = h.hexdigest() == r.get("sha256")
        out.append(hit)
    return out


def detect_format(path):
    with open(path, "rb") as fh:
        head = fh.read(8)
    if head[:4] == b"cast":
        return "cast"
    if head[:7] == b"SEModel":
        return "semodel"
    if head[:6] == b"SEAnim":
        return "seanim"
    if head[:5] == b"*LZ4*":
        return "xmodel_bin" if path.lower().endswith(".xmodel_bin") else "export2bin"
    raise ValueError("%s: unknown format (magic %r)" % (path, head))


def read_model(path):
    f = detect_format(path)
    if f == "cast":
        import cast_reader as CR
        return CR.read_model(path)
    if f == "semodel":
        import semodel_reader as SM
        return SM.read(path)
    if f == "xmodel_bin":
        import xmodel_bin_reader as XB
        return XB.read(path)
    raise ValueError("%s is %s, not a model" % (path, f))


def read_anim(path):
    f = detect_format(path)
    if f == "cast":
        import cast_reader as CR
        a = CR.read_anim_keys(path)
    elif f == "seanim":
        import seanim_reader as SA
        a = SA.read_keys(path)
        a.setdefault("source", "seanim")
    else:
        raise ValueError("%s is %s, not an anim" % (path, f))
    return a


def _keys(track, label):
    return dict(track.get(label) or [])


def _qconj(q):
    return (-q[0], -q[1], -q[2], q[3])


def _qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx))


def _qn(q):
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def _spread(vals):
    return (max(vals) - min(vals)) if vals else 0.0


# arm chains every viewmodel anim has; parent -> child pairs for the space test
_CHAINS = [("j_shoulder_ri", "j_elbow_ri"), ("j_elbow_ri", "j_wrist_ri"), ("j_shoulder_le", "j_elbow_le"),
           ("j_elbow_le", "j_wrist_le"), ("j_mainroot", "j_spinelower"), ("j_hip_ri", "j_knee_ri"), ("j_knee_ri", "j_ankle_ri")]


def infer_anim_conventions(anim):
    """-> {"space": "local"|"world"|"unknown", "rot_conjugate": bool|None, "evidence": {...}}

    Space test (model-free): for a rigid parent->child pair keyed in every frame, LOCAL keys keep the child's own
    translation vector constant, WORLD keys keep the parent-child DISTANCE constant while the vector changes.
    Rotation test (world only): the child position expressed in the parent's frame, inv(R_parent)*(p_child - p_parent),
    must be constant over frames; it is computed with the stored quaternion and with its conjugate."""
    tr = anim["tracks"]
    ev = {"pairs": []}
    local_votes = world_votes = 0
    rot_err = {"as_is": [], "conjugate": []}
    for p, c in _CHAINS:
        if p not in tr or c not in tr:
            continue
        pl, cl, pr = _keys(tr[p], "loc"), _keys(tr[c], "loc"), _keys(tr[p], "rot")
        fr = sorted(set(pl) & set(cl))
        nrot_c = len(tr[c].get("rot") or [])
        if len(cl) <= 1 and (nrot_c >= 3 or anim.get("frames", 0) >= 2):
            # a model-space (world) anim must key the child's translation whenever it moves; one static local
            # offset with many rotation keys is a parent-relative (local) anim
            ev["pairs"].append({"pair": [p, c], "child_loc_keys": len(cl), "child_rot_keys": nrot_c, "vote": "local"})
            local_votes += 1
            continue
        if len(fr) < 3:
            continue
        vec_spread = max(_spread([cl[f][k] for f in fr]) for k in range(3))
        dist_spread = _spread([math.dist(pl[f], cl[f]) for f in fr])
        mean_len = statistics.mean(math.dist(pl[f], cl[f]) for f in fr)
        row = {"pair": [p, c], "frames": len(fr), "child_vector_spread": round(vec_spread, 4),
               "parent_child_distance_spread": round(dist_spread, 4), "mean_distance": round(mean_len, 4)}
        if vec_spread < 1e-3 and dist_spread < 1e-3:
            row["vote"] = "static"
        elif dist_spread < vec_spread * 0.2:
            row["vote"] = "world"
            world_votes += 1
            if pr and dist_spread < 0.02 * mean_len:  # rotation test only on rigid pairs (no twist bone in between)
                for name, conj in (("as_is", False), ("conjugate", True)):
                    loc_in_parent = []
                    for f in fr:
                        if f in pr:
                            q = _qn(pr[f])
                            q = _qconj(q) if conj else q
                            d = tuple(a - b for a, b in zip(cl[f], pl[f]))
                            loc_in_parent.append(_qrot(_qconj(q), d))
                    if loc_in_parent:
                        rot_err[name].append(max(_spread([v[k] for v in loc_in_parent]) for k in range(3)))
        else:
            row["vote"] = "local"
            local_votes += 1
        ev["pairs"].append(row)
    space = "world" if world_votes > local_votes else ("local" if local_votes > world_votes else "unknown")
    conj = None
    if space == "world" and rot_err["as_is"] and rot_err["conjugate"]:
        a, b = max(rot_err["as_is"]), max(rot_err["conjugate"])
        ev["rotation_test_max_spread"] = {"as_is": round(a, 4), "conjugate": round(b, 4)}
        conj = b < a * 0.25
        if not (b < a * 0.25 or a < b * 0.25):
            conj = None  # not decisive: refuse to guess
    return {"space": space, "rot_conjugate": conj if space == "world" else False, "evidence": ev}


def infer_folder_conventions(paths):
    """Per-clip conventions for a set of anims from ONE export source. Clips whose own motion is not decisive (idle, fire,
    ADS: arms barely move) inherit the unanimous result of the decisive clips, marked "inherited"; if the decisive clips
    disagree nothing is inherited (returned as unknown, so the builder refuses rather than guesses)."""
    res = {}
    for p in paths:
        try:
            res[p] = infer_anim_conventions(read_anim(p))
            res[p]["basis"] = "own_motion"
        except Exception as exc:  # unreadable clip: report, never guess
            res[p] = {"space": "unknown", "rot_conjugate": None, "basis": "error: %s" % exc}
    decisive = {(r["space"], r["rot_conjugate"]) for r in res.values()
                if r["space"] != "unknown" and r["rot_conjugate"] is not None}
    if len(decisive) == 1:
        space, conj = decisive.pop()
        n = sum(1 for r in res.values() if r.get("basis") == "own_motion" and r["space"] != "unknown")
        for p, r in res.items():
            if r["space"] == "unknown" or r["rot_conjugate"] is None:
                r.update(space=space, rot_conjugate=conj, basis="inherited from %d decisive clips of the same source" % n)
    return res


def infer_unit_scale(anim=None, model=None, reference_cm=BO3_FOREARM_CM, space=None):
    """scale that turns the data into cm (1.0 or 2.54), from the elbow->wrist length; None when no arm is present."""
    lens = []
    if anim is not None:
        conv = infer_anim_conventions(anim)
        for row in conv["evidence"]["pairs"]:
            # a static pair measures the forearm too once the space is known to be world (e.g. inherited for an idle)
            if row["pair"][0].startswith("j_elbow") and (row["vote"] == "world" or (row["vote"] == "static" and space == "world")):
                lens.append(row["mean_distance"])
        if not lens:
            for side in ("ri", "le"):
                w = anim["tracks"].get("j_wrist_" + side, {})
                if (space or conv["space"]) == "local" and w.get("loc"):
                    lens.append(math.dist((0, 0, 0), w["loc"][0][1]))
    if model is not None:
        names = {b["name"]: b for b in model["bones"]}
        for side in ("ri", "le"):
            if "j_wrist_" + side in names and "j_elbow_" + side in names:
                lens.append(math.dist(names["j_wrist_" + side]["world_pos"], names["j_elbow_" + side]["world_pos"]))
    if not lens:
        return {"scale": None, "evidence": "no elbow/wrist pair"}
    L = statistics.median(lens)
    for s in (1.0, 2.54):
        if abs(L * s - reference_cm) / reference_cm < 0.12:
            return {"scale": s, "evidence": {"forearm": round(L, 3), "as_cm": round(L * s, 2), "reference_cm": reference_cm}}
    return {"scale": None, "evidence": {"forearm": round(L, 3), "reference_cm": reference_cm, "note": "neither cm nor inch fits"}}


def infer_translation_modes(anim, bind_local, min_bind_cm=2.0, ratio=3.0):
    """Are a clip's translation keys ABSOLUTE local positions or offsets RELATIVE to the bind pose? Decided from the data:
    for each bone with translation keys whose bind offset is >= min_bind_cm, absolute keys sit near the bind offset and
    relative keys near zero (median distance, `ratio` separation). Verified 2026-12-06 against the 7 GrayWolf Cast files of
    ai_zombie_base_* (Cast says relative on every curve; this test says relative on 7/7, 0 absolute votes).
    Returns {"verdict": relative|absolute|conflict|unknown, "votes": {...}, "bones": {bone: vote}}."""
    votes, per = {"relative": 0, "absolute": 0, "unclear": 0}, {}
    for b, t in anim["tracks"].items():
        ks = [v for _f, v in t.get("loc") or []]
        bt = bind_local.get(b)
        if not ks or bt is None or math.dist(bt, (0.0, 0.0, 0.0)) < min_bind_cm:
            continue
        vals = [tuple(0.0 if x is None else x for x in v) for v in ks]
        d_abs = statistics.median(math.dist(v, bt) for v in vals)
        d_rel = statistics.median(math.dist(v, (0.0, 0.0, 0.0)) for v in vals)
        vote = "relative" if d_rel * ratio < d_abs else "absolute" if d_abs * ratio < d_rel else "unclear"
        votes[vote] += 1
        per[b] = vote
    if votes["relative"] and votes["absolute"]:
        verdict = "conflict"
    elif votes["relative"]:
        verdict = "relative"
    elif votes["absolute"]:
        verdict = "absolute"
    else:
        verdict = "unknown"
    return {"verdict": verdict, "votes": votes, "bones": per}


def find_part_models(gun_model_path, anim_bones, gun_bones):
    """Moving weapon parts (magazine, battery, clip, bolt, shell ...) exported by GrayWolf as separate view models beside
    the gun: .../models/wpn_<x>_view/wpn_<x>_view_LOD0.cast -> siblings .../models/wpn_<x>_<part>_view/*_LOD0.*.
    A part is attached only when the ANIM drives its root bone and the gun lacks that bone (evidence that the part
    belongs to this clip); optional attachments the anim never moves (scopes, sights) are not attached.
    -> [{"model", "root", "kind", "parent"}]; parent = gun root bone (combine() verifies both sit at the origin)."""
    gun_dir = os.path.dirname(os.path.abspath(gun_model_path))
    base = os.path.basename(gun_dir)
    if not base.endswith("_view"):
        return []
    stem = base[:-len("_view")]
    gun_root = gun_bones[0]
    want = set(anim_bones) - set(gun_bones)
    out, taken = [], set()
    for d in sorted(glob.glob(os.path.join(os.path.dirname(gun_dir), stem + "_*_view"))):
        files = [f for f in sorted(glob.glob(os.path.join(d, "*LOD0.*"))) if f.lower().endswith((".cast", ".semodel", ".xmodel_bin"))]
        if not files:
            continue
        m = read_model(files[0])
        names = [b["name"] for b in m["bones"]]
        roots = [b["name"] for b in m["bones"] if b["parent"] < 0]
        if len(roots) == 1 and roots[0] in want and (set(names) - {roots[0]}) & set(gun_bones):
            continue  # part repeats gun bones (e.g. ppsh drum vs gun tag_bullet_animate): not the same model space family, skip
        if len(roots) == 1 and roots[0] in want and not (set(names) & taken):
            kind = os.path.basename(d)[len(stem) + 1:-len("_view")]
            out.append({"model": files[0], "root": roots[0], "kind": kind, "parent": gun_root})
            taken |= set(names)
    return out


def classify_jumps(frames_world, parents=None, threshold_cm=8.0, stretch_cm=1.0, authored_translation=()):
    """frames_world: [{bone: (x,y,z)}] per frame (cm); parents: {bone: parent_bone}. Every per-frame move above
    threshold_cm is put in exactly one class:
      intentional  weapon PART bone (shell, ammo, mag, battery, clip, slide, loader..) or a move > 100 cm: the original
                   animator hides / teleports the part (e.g. BO2 Blundergat j_ammo_* 499 cm at the shell swap)
      invalid      the bone STRETCHES from its parent (bone length changes > stretch_cm) or SPIKES for one frame and
                   returns (pos[f+1] ~ pos[f-1]): a conversion error (wrong space/scale/rotation), never authored
      motion       fast but rigid authored movement (a reload flick moves fingers ~20 cm per frame at 30 fps), or a
                   stretch on a bone whose SOURCE anim keys its translation (corrective bulge/crease/shoulder bones)
    A child that moves in the same frame its parent part is hidden/teleported is intentional too."""
    out = {"intentional": [], "invalid": [], "motion": []}
    parents = parents or {}
    n = len(frames_world)
    authored = set(authored_translation)
    for i in range(1, n):
        a, b = frames_world[i - 1], frames_world[i]
        hidden = set()  # first pass: parts hidden/teleported in this frame (order-independent)
        for bone, p in b.items():
            if bone in a:
                d0 = math.dist(p, a[bone])
                low0 = bone.lower()
                if d0 > threshold_cm and (d0 > 100 or (any(h in low0 for h in PART_BONE_HINTS) and not low0.startswith(HAND_BONE_PREFIXES))):
                    hidden.add(bone)
        for bone, p in b.items():
            if bone not in a:
                continue
            d = math.dist(p, a[bone])
            if d <= threshold_cm:
                continue
            low = bone.lower()
            row = {"bone": bone, "frame": i, "cm": round(d, 2)}
            par = parents.get(bone)
            stretch = None
            if par in a and par in b:
                stretch = abs(math.dist(p, b[par]) - math.dist(a[bone], a[par]))
                row["stretch_cm"] = round(stretch, 3)
            spike = i + 1 < n and bone in frames_world[i + 1] and math.dist(frames_world[i + 1][bone], a[bone]) < 0.25 * d
            part = any(h in low for h in PART_BONE_HINTS) and not low.startswith(HAND_BONE_PREFIXES)
            anc, inherited = par, False
            while anc is not None and not inherited:
                inherited = anc in hidden
                anc = parents.get(anc)
            if part or d > 100 or inherited:
                if inherited and not (part or d > 100):
                    row["reason"] = "child of a hidden/teleported part"
                out["intentional"].append(row)
            elif stretch is not None and stretch > stretch_cm and bone in authored and not spike:
                row["reason"] = "authored translation"
                out["motion"].append(row)
            elif (stretch is not None and stretch > stretch_cm) or spike:
                row["reason"] = "spike" if spike else "stretch"
                out["invalid"].append(row)
            else:
                out["motion"].append(row)
    return out


def bone_length_check(frames_world, bind_world, parents, authored_translation=(), tol_cm=1.0):
    """Every frame, every bone: |bone - parent| must equal its bind length unless the SOURCE anim keys that bone's
    translation (corrective bones, sliding parts) or it is a weapon part. A wrong space or a wrong unit scale changes
    bone lengths of the arm chains; returns the worst offenders. (A wrong rotation convention keeps lengths: that is
    caught by infer_anim_conventions' rotation test, not here.)"""
    authored = set(authored_translation)
    worst = {}
    for i, fw in enumerate(frames_world):
        for bone, par in parents.items():
            if bone in authored or bone not in fw or par not in fw or bone not in bind_world or par not in bind_world:
                continue
            low = bone.lower()
            if any(h in low for h in PART_BONE_HINTS) and not low.startswith(HAND_BONE_PREFIXES):
                continue
            dev = abs(math.dist(fw[bone], fw[par]) - math.dist(bind_world[bone], bind_world[par]))
            if dev > tol_cm and dev > worst.get(bone, (0, 0))[0]:
                worst[bone] = (round(dev, 2), i)
    rows = sorted(({"bone": b, "max_dev_cm": d, "frame": f} for b, (d, f) in worst.items()), key=lambda r: -r["max_dev_cm"])
    return {"bones_off_bind": len(rows), "worst": rows[:8]}


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def glb_frames(path, anim_index=0):
    """Animated skinned GLB (animation `anim_index`, default the first) -> per-frame model-space joint positions (GLB units
    before the wrapper scale, i.e. cm for bo3_viewmodel_glb / bo3_character_glb output)."""
    import struct
    with open(path, "rb") as fh:
        g = fh.read()
    jl = struct.unpack_from("<I", g, 12)[0]
    doc = json.loads(g[20:20 + jl])
    bin_ = g[20 + jl + 8:]

    def acc(i):
        a = doc["accessors"][i]
        v = doc["bufferViews"][a["bufferView"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        flat = struct.unpack_from("<%df" % (a["count"] * n), bin_, v.get("byteOffset", 0))
        return [flat[k * n:(k + 1) * n] for k in range(a["count"])]
    nodes = doc["nodes"]
    joints = set(doc["skins"][0]["joints"])
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    name = {i: nodes[i]["name"] for i in joints}
    an = doc["animations"][anim_index]
    ch = [(c["target"]["node"], c["target"]["path"], [x[0] for x in acc(an["samplers"][c["sampler"]]["input"])],
           acc(an["samplers"][c["sampler"]]["output"])) for c in an["channels"]]
    fps, frames = an["extras"]["fps"], an["extras"]["frames"]
    authored = set()  # the anim SETS this translation: it varies, or holds an offset other than the bind pose
    for node, pa, ts, vs in ch:
        if pa == "translation" and node in joints:
            rest_t = nodes[node].get("translation", (0, 0, 0))
            if max(max(v[k] for v in vs) - min(v[k] for v in vs) for k in range(3)) > 0.05 or max(math.dist(v, rest_t) for v in vs) > 0.05:
                authored.add(name[node])

    def world(p):
        w = {}

        def W(i):
            if i not in w:
                t_, q = p[i]
                pp = parent.get(i)
                if pp is None or pp not in joints:
                    w[i] = (t_, q)
                else:
                    pt, pq = W(pp)
                    r = _qrot(pq, t_)
                    w[i] = ((pt[0] + r[0], pt[1] + r[1], pt[2] + r[2]), _qmul(pq, q))
            return w[i]
        return {name[i]: W(i)[0] for i in joints}
    rest = {i: [tuple(nodes[i].get("translation", (0, 0, 0))), tuple(nodes[i].get("rotation", (0, 0, 0, 1)))] for i in joints}
    seq = []
    for f in range(frames):
        t = f / fps
        p = {i: list(v) for i, v in rest.items()}
        for node, pa, ts, vs in ch:
            # LINEAR, as the GLB sampler declares (step sampling invents spikes where keys are staggered across bones)
            k = max(0, sum(1 for x in ts if x <= t + 1e-6) - 1)
            k2 = min(k + 1, len(ts) - 1)
            u = 0.0 if k2 == k else max(0.0, min(1.0, (t - ts[k]) / (ts[k2] - ts[k])))
            a_, b_ = vs[k], vs[k2]
            if pa == "rotation" and sum(x * y for x, y in zip(a_, b_)) < 0:
                b_ = tuple(-x for x in b_)
            val = tuple(x + (y - x) * u for x, y in zip(a_, b_))
            if pa == "translation":
                p[node][0] = val
            elif pa == "rotation":
                p[node][1] = _qn(val)
        seq.append(world(p))
    return {"frames": seq, "bind": world(rest), "parents": {name[i]: name[parent[i]] for i in joints if parent.get(i) in joints},
            "authored_translation": authored, "extras": doc.get("extras", {}), "notes": an["extras"].get("notetracks", []),
            "fps": fps, "gun_bones": [name[i] for i in joints if i >= min((j for j in joints if name[j] == "tag_weapon"), default=10 ** 9)],
            "animation": an.get("name"), "animation_count": len(doc["animations"])}


def glb_face_orientation(path):
    """Share of triangles whose geometric normal (glTF CCW order) agrees with the stored vertex normals, per GLB.
    Correct output is ~1.0; ~0.0 means the whole model is inside out (back faces culled in Godot)."""
    import struct
    with open(path, "rb") as fh:
        g = fh.read()
    jl = struct.unpack_from("<I", g, 12)[0]
    doc = json.loads(g[20:20 + jl])
    b = g[20 + jl + 8:]

    def acc(i):
        a = doc["accessors"][i]
        v = doc["bufferViews"][a["bufferView"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        f = {5126: "f", 5125: "I", 5123: "H", 5121: "B"}[a["componentType"]]
        flat = struct.unpack_from("<%d%s" % (a["count"] * n, f), b, v.get("byteOffset", 0) + a.get("byteOffset", 0))
        return [flat[k * n:(k + 1) * n] for k in range(a["count"])]
    good = tot = 0
    for m in doc.get("meshes", []):
        for pr in m["primitives"]:
            if "NORMAL" not in pr["attributes"] or "indices" not in pr:
                continue
            P, N = acc(pr["attributes"]["POSITION"]), acc(pr["attributes"]["NORMAL"])
            I = [x[0] for x in acc(pr["indices"])]
            for t in range(0, len(I) - 2, 3):
                a, bb, c = I[t:t + 3]
                u = [P[bb][k] - P[a][k] for k in range(3)]
                v = [P[c][k] - P[a][k] for k in range(3)]
                nrm = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
                d = sum(x * (N[a][k] + N[bb][k] + N[c][k]) for k, x in enumerate(nrm))
                if abs(d) > 1e-12:
                    tot += 1
                    good += d > 0
    return {"outward": good, "triangles": tot, "share": round(good / tot, 4) if tot else None}


def validate_glb(path, anim_index=0):
    """Model/hands/anim checks on a built viewmodel or character GLB (animation `anim_index`): jump classes, bone lengths
    vs bind, wrist-to-gun gaps (viewmodels only)."""
    g = glb_frames(path, anim_index)
    local = g["extras"].get("anim_conventions", {}).get("anim_space", "local") == "local"
    auth = g["authored_translation"] if local else ()
    jumps = classify_jumps(g["frames"], g["parents"], authored_translation=auth)
    lengths = bone_length_check(g["frames"], g["bind"], g["parents"], auth)
    gaps = {}
    for side in ("le", "ri"):
        w = "j_wrist_" + side
        v = [min(math.dist(f[w], f[b]) for b in g["gun_bones"]) for f in g["frames"] if w in f and g["gun_bones"]]
        if v:
            gaps[side] = {"min": round(min(v), 2), "median": round(statistics.median(v), 2), "max": round(max(v), 2)}
    agg = {}
    for r in jumps["intentional"]:
        a = agg.setdefault(r["bone"], [0, 0.0])
        a[0] += 1
        a[1] = max(a[1], r["cm"])
    return {"glb": path, "animation": g["animation"], "frames": len(g["frames"]), "notetracks": len(g["notes"]), "faces": glb_face_orientation(path),
            "intentional_jump_bones": {b: {"frames": n, "max_cm": round(c, 2)} for b, (n, c) in sorted(agg.items(), key=lambda x: -x[1][1])},
            "invalid_jumps": jumps["invalid"][:10], "invalid_jump_count": len(jumps["invalid"]),
            "motion_bones": len({r["bone"] for r in jumps["motion"]}), "bone_length": lengths, "wrist_gap_cm": gaps}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("info")
    i.add_argument("file")
    c = sub.add_parser("conventions")
    c.add_argument("anim")
    f = sub.add_parser("find", help="look an anim up by name in the read-only Cast index")
    f.add_argument("name")
    f.add_argument("--index", default=None)
    f.add_argument("--verify", action="store_true", help="re-hash the file against the index sha256")
    a = ap.parse_args(argv)
    if a.cmd == "find":
        hits = find_anim(a.name, a.index, a.verify)
        print(json.dumps({"name": a.name, "index": a.index or CAST_INDEX, "hits": hits}, indent=1))
        return 0 if hits else 1
    if a.cmd == "info":
        fmt = detect_format(a.file)
        if fmt in ("cast", "semodel", "xmodel_bin"):
            try:
                m = read_model(a.file)
                if not m["bones"] and not m["meshes"]:
                    raise ValueError("no model data (anim file)")
                print(json.dumps({"format": fmt, "bones": len(m["bones"]), "meshes": [(x.get("name"), x["verts"], x["faces"]) for x in m["meshes"]],
                                  "units": infer_unit_scale(model=m)}, indent=1))
                return 0
            except Exception:  # a Cast file may hold an animation instead of a model
                pass
        an = read_anim(a.file)
        print(json.dumps({"format": fmt, "fps": an["fps"], "frames": an["frames"], "bones": len(an["tracks"]),
                          "notes": len(an["notes"]), "conventions": infer_anim_conventions(an), "units": infer_unit_scale(anim=an)}, indent=1))
    else:
        an = read_anim(a.anim)
        print(json.dumps({"conventions": infer_anim_conventions(an), "units": infer_unit_scale(anim=an)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
