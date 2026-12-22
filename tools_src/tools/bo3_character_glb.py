r"""bo3_character_glb.py - original BO3 character (body + head + hat + gore parts) + original AI animations -> ONE animated,
skinned, textured GLB for the standalone/Godot route (Claude 2, 2026-12-06). NOT a BO7 asset; native writers stay fail-closed.

Inputs (read in place, nothing copied or written next to them):
  * BO3 Mod Tools model_export XMODEL_BIN files and the character's GDT (t7_characters_zombie.gdt): the character entry names
    body / hat / headAlias (random head1..3) / legDmg1-4 / torsoDmg1-5; materials -> images -> .tif.
  * original ai_* SEAnim clips (GrayWolf retail export, cm) and, when present, their Cast twins (relative/absolute modes).

What is checked, never assumed:
  * every part bone that also exists in the body must have the SAME bind (<= 0.01 cm, <= 0.01 deg) or the build refuses;
    part-only bones (head face joints) are grafted under their named parent.
  * translation modes: from the clip's own Cast when present; otherwise the measured ai_zombie family rule (7/7 Casts on this
    PC: every translation curve relative to bind, every rotation absolute, 0 contradictions) and the rule is recorded per clip.
  * triangle facing and bone validation through bw_asset_readers after the build.

Part visibility: glTF has no hidden flag that Godot 4.3 imports, so the default state is in node names and extras:
  "part__<role>__<model>" visible by default, "hidden__<role>__<slot>__<model>" hidden by default (gore pieces, alternative
  heads). A sidecar <out>.json lists every part, clip, notetrack and sound note.

  py -3.12 tools\bo3_character_glb.py zombie --character c_zom_der_zombie2 --out E:\Blackwing_Temp\bo3_characters\zombie2.glb
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo3_viewmodel_glb as V  # noqa: E402  shared GLB writers (write_primitive, anim_channels, _Buf)

BO3 = r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130"
MT = os.path.join(BO3, "model_export")
ANIMS = r"E:\Blackwing_Temp\bo3_retail_anims\bo3\anims"
GDTS = ("t7_characters_zombie.gdt", "cod7_zombie_characters.gdt", "characters_zombies.gdt", "t7_characters_zombie_dlc3.gdt")

# Godot clip name -> original BO3 AI clip (ai_zombie_base_*, arms-down "ad" set)
ZOMBIE_CLIPS = [
    ("idle", "ai_zombie_base_idle_ad_v1"), ("walk", "ai_zombie_base_walk_ad_v1"), ("run", "ai_zombie_base_run_ad_v1"),
    ("sprint", "ai_zombie_base_sprint_ad_v1"), ("attack", "ai_zombie_base_ad_attack_v1"), ("attack_2", "ai_zombie_base_ad_attack_v2"),
    ("walk_attack", "ai_zombie_base_walk_ad_attack_v1"), ("hit_chest", "ai_zombie_base_run_ad_v1_pain_chest_f"),
    ("death", "ai_zombie_base_death_v1"), ("death_front", "ai_zombie_base_dth_f_v1"), ("death_back", "ai_zombie_base_dth_b_v1"),
    ("crawl", "ai_zombie_base_crawl_sprint_v1"), ("crawl_attack", "ai_zombie_base_crawl_attack_v1"),
    ("crawl_death", "ai_zombie_base_crawl_death_v1"),
]
GORE_SLOTS = ("legDmg1", "legDmg2", "legDmg3", "legDmg4", "torsoDmg1", "torsoDmg2", "torsoDmg3", "torsoDmg4", "torsoDmg5")


def _gdt():
    import bw_gdt_deps as G
    ents = {}
    for f in GDTS:
        p = os.path.join(MT, f)
        if os.path.isfile(p):
            for k, v in G.parse(p).items():
                ents.setdefault(k, v)
    return ents


def _model_file(ents, name):
    e = ents.get(name)
    if not e or e["gdf"] != "xmodel.gdf":
        return None
    fn = e["p"].get("filename", "").replace("\\\\", "\\")
    p = os.path.join(MT, fn)
    if os.path.isfile(p):
        return p
    alt = os.path.join(os.path.dirname(p), os.path.basename(p).lower())
    return alt if os.path.isfile(alt) else None


def _image_file(ents, image):
    e = ents.get(image)
    if not e:
        return None
    p = os.path.join(BO3, e["p"].get("baseImage", "").replace("\\\\", "\\"))
    return p if os.path.isfile(p) else None


def resolve_character(character, head_choice=1):
    """GDT character -> parts [(role, slot, model name, file, visible)] + material table. Names only, read-only."""
    ents = _gdt()
    c = ents.get(character)
    if not c or c["gdf"] != "character.gdf":
        raise ValueError("%s is not a character entry in %s" % (character, ", ".join(GDTS)))
    p = c["p"]
    parts = [("body", "body", p["body"], True)]
    heads = []
    if p.get("headAlias"):
        al = ents.get(p["headAlias"], {}).get("p", {})
        heads = [al[k] for k in sorted((k for k in al if k.startswith("model") and al[k]), key=lambda k: int(k[5:]))]
    elif p.get("head"):
        heads = [p["head"]]
    for i, h in enumerate(heads, 1):
        parts.append(("head", "head%d" % i, h, i == head_choice))
    if p.get("hat"):
        parts.append(("hat", "hat", p["hat"], True))
    seen = set()
    for s in GORE_SLOTS:
        m = p.get(s)
        if m and m not in seen:
            seen.add(m)
            parts.append(("gore", s, m, False))
    out, missing = [], []
    for role, slot, name, vis in parts:
        f = _model_file(ents, name)
        (out if f else missing).append({"role": role, "slot": slot, "model": name, "file": f, "visible": vis})
    return out, missing, ents


def skin_overrides(ents, model):
    """xmodel GDT "skinOverride": per-model material swaps applied when the model is compiled ("from to" pairs separated by
    \\r\\n; "invisible_mesh" hides the surface). Measured 2026-12-06: c_zom_der_hellhound_fb swaps its eye to the _eye_glow
    material and hides mtl_gen_eye_cornea_new; zombie head2/head3 swap their *u material to mtl_char_ger_zombie_eyes."""
    e = ents.get(model) if ents else None
    raw = (e or {}).get("p", {}).get("skinOverride", "") if e and e.get("gdf") == "xmodel.gdf" else ""
    out = {}
    for line in raw.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\r", "\n").split("\n"):
        f = line.split()
        if len(f) == 2:
            out[f[0]] = f[1]
    return out


def material_images(ents, material):
    e = ents.get(material)
    if not e or e["gdf"] != "material.gdf":
        return {"material": material, "found": False}
    q = e["p"]
    res = {"material": material, "found": True, "materialType": q.get("materialType"), "surfaceType": q.get("surfaceType")}
    for slot in ("colorMap", "normalMap", "cosinePowerMap", "occMap", "specColorMap", "alphaRevealMap", "colorMap00"):
        im = q.get(slot)
        if im and not im.startswith("$"):
            f = _image_file(ents, im)
            res[slot] = {"image": im, "file": f}
            if not f and slot == "colorMap00":
                # lit_emissive_script glow image (mtl_char_ger_zombie_eyes -> "zombie_eye") has no image entry in these GDTs;
                # the Mod Tools material library holds a file of exactly that name. Name match, recorded as such.
                hits = glob.glob(os.path.join(BO3, "art_assets", "material_library", "**", im + ".tif"), recursive=True)
                if len(hits) == 1:
                    res[slot] = {"image": im, "file": hits[0], "resolved_by": "material_library exact file name"}
        elif im and im.startswith("$"):
            res[slot] = {"image": im, "file": None, "builtin": True}
    return res


def open_rgba(path):
    """BO3 Mod Tools colour TIFFs of cut-out materials (hellhound fur, GDT coreSemantic sRGB3chAlpha) store alpha as a 4th
    sample marked ExtraSamples = 0 ("unspecified"); Pillow reads that as RGBX padding and DROPS it. Re-read such files as
    RGBA (measured 2026-12-06: c_zom_hellhound_fur_body_c.tif alpha 0..255, 85 % of texels < 128; RGB unchanged).
    Returns (image, alpha_source)."""
    from PIL import Image
    im = Image.open(path)
    tags = getattr(im, "tag_v2", {})
    if im.mode == "RGBA":
        return im, "rgba"
    if tags.get(277) == 4 and tuple(tags.get(338, ())) == (0,) and im.tile and im.tile[0].args and im.tile[0].args[0] == "RGBX":
        im.tile = [t._replace(args=("RGBA",) + tuple(t.args[1:])) for t in im.tile]
        im._mode = "RGBA"
        im.load()
        return im, "tiff_unspecified_4th_sample"
    return im, None


def _png(img, max_size):
    from PIL import Image
    if max_size and max(img.size) > max_size:
        s = max_size / float(max(img.size))
        img = img.resize((max(1, int(img.size[0] * s)), max(1, int(img.size[1] * s))), Image.LANCZOS)
    b = io.BytesIO()
    img.save(b, "PNG", optimize=False, compress_level=6)
    return b.getvalue()


def _textures(buf, doc, mat, max_size):
    """material table -> glTF material index. base colour, normal, ORM (R = occMap, G = 1 - cosinePowerMap gloss, B = 0)."""
    from PIL import Image, ImageChops, ImageOps

    def img(raw, name):
        while len(buf.data) % 4:
            buf.data.append(0)
        buf.views.append({"buffer": 0, "byteOffset": len(buf.data), "byteLength": len(raw)})
        buf.data += raw
        doc["images"].append({"bufferView": len(buf.views) - 1, "mimeType": "image/png", "name": name})
        doc["textures"].append({"source": len(doc["images"]) - 1, "sampler": 0})
        return len(doc["textures"]) - 1

    m = {"name": mat["material"], "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 1.0}, "extras": {"bw_source": mat}}
    used = {}
    mtype = (mat.get("materialType") or "").lower()
    alpha_test = "alphatest" in mtype
    if mat.get("colorMap", {}).get("file"):
        src, alpha_src = open_rgba(mat["colorMap"]["file"]) if alpha_test else (Image.open(mat["colorMap"]["file"]), None)
        keep_alpha = alpha_test and ("A" in src.getbands())
        if keep_alpha:
            used["alpha_source"] = alpha_src
        ti = img(_png(src.convert("RGBA" if keep_alpha else "RGB"), max_size), mat["colorMap"]["image"])
        m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": ti}
        used["base_color"] = mat["colorMap"]["image"]
        if mtype.startswith("emissive"):  # BO3 emissive_add (hellhound eyes): the colour map is the glow
            m["emissiveTexture"] = {"index": ti}
            m["emissiveFactor"] = [1.0, 1.0, 1.0]
            used["emissive"] = mat["colorMap"]["image"]
        if alpha_test:
            used["alpha_from_color_map"] = keep_alpha
    if mtype == "lit_emissive_script" and mat.get("colorMap00", {}).get("file"):
        # zombie eyes: base colour is the engine constant $color_black_40 (dark), the glow is colorMap00; in game the glow
        # strength is script-driven (zombie_utility eye glow), so emissiveFactor 1 is a default, not a measured value
        m["pbrMetallicRoughness"]["baseColorFactor"] = [0.0, 0.0, 0.0, 1.0]
        ti = img(_png(Image.open(mat["colorMap00"]["file"]).convert("RGB"), max_size), mat["colorMap00"]["image"])
        m["emissiveTexture"] = {"index": ti}
        m["emissiveFactor"] = [1.0, 1.0, 1.0]
        used["emissive"] = mat["colorMap00"]["image"]
        used["emissive_note"] = "lit_emissive_script: glow strength script-driven in BO3; base colour $color_black_40 shown as black"
    if alpha_test:  # BO3 lit_alphatest[_nocull] (fur cards): cutout, both sides when nocull
        m["alphaMode"] = "MASK"
        m["alphaCutoff"] = 0.5
        if "nocull" in mtype:
            m["doubleSided"] = True
    if mat.get("normalMap", {}).get("file"):
        m["normalTexture"] = {"index": img(_png(Image.open(mat["normalMap"]["file"]).convert("RGB"), max_size), mat["normalMap"]["image"])}
        used["normal"] = mat["normalMap"]["image"]
    g = mat.get("cosinePowerMap", {}).get("file")
    o = mat.get("occMap", {}).get("file")
    if g or o:
        size = Image.open(g or o).size
        rough = ImageOps.invert(Image.open(g).convert("RGB").split()[0]) if g else Image.new("L", size, 255)
        occ = Image.open(o).convert("RGB").split()[0] if o else Image.new("L", size, 255)
        if occ.size != rough.size:
            occ = occ.resize(rough.size)
        orm = Image.merge("RGB", (occ, rough, Image.new("L", rough.size, 0)))
        t = img(_png(orm, max_size), mat["material"] + "_orm")
        m["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": t}
        if o:
            m["occlusionTexture"] = {"index": t}
        used["orm"] = {"occlusion": bool(o), "roughness_from_gloss": bool(g)}
    m["extras"]["bw_textures"] = used
    m["extras"]["bw_note"] = ("BO3 lit_transition spec/gloss mapped to metal-rough: roughness = 1 - gloss, metallic 0, specColor not "
                              "used. Approximation, not a shader match.")
    doc["materials"].append(m)
    return len(doc["materials"]) - 1


def _ang(q1, q2):
    d = abs(sum(a * b for a, b in zip(V.qnorm(q1), V.qnorm(q2))))
    return math.degrees(2 * math.acos(min(1.0, d)))


def build_skeleton(models):
    """models: [(part dict, model)] body first. Returns bones (merge_skeleton format) and per-model bone maps."""
    body = models[0][1]
    bones = []
    by = {}
    for b in body["bones"]:
        by[b["name"].lower()] = len(bones)
        bones.append(dict(name=b["name"].lower(), parent=b["parent"], t=tuple(b["local_pos"]), q=V.qnorm(b["local_rot"]),
                          world=(tuple(b["world_pos"]), V.qnorm(b["world_rot"]))))
    body_names = set(by)
    maps, grafted, checks, split = [], [], [], []
    for part, m in models:
        bm, local = {}, {}
        for i, b in enumerate(m["bones"]):
            nm = b["name"].lower()
            if nm in by:
                bw = bones[by[nm]]["world"]
                dp = math.dist(bw[0], b["world_pos"])
                da = _ang(bw[1], b["world_rot"])
                if nm in body_names:
                    checks.append(dp)
                    if dp > 0.01 or da > 0.01:
                        raise ValueError("%s bone %s bind differs from the body (%.4f cm, %.4f deg): model spaces differ, refusing"
                                         % (part["model"], nm, dp, da))
                    bm[i] = local[nm] = by[nm]
                    continue
                if dp <= 0.01 and da <= 0.01:
                    bm[i] = local[nm] = by[nm]
                    continue
                # a part-only (face) bone already grafted by another part with a DIFFERENT bind (e.g. each head has its own
                # face rig): give this part its own copy, never move the other part's bone
                split.append({"bone": nm, "part": part["model"], "bind_diff_cm": round(dp, 4), "bind_diff_deg": round(da, 4)})
                nm_new = "%s@%s" % (nm, part["slot"])
            else:
                nm_new = nm
            if b["parent"] < 0:
                raise ValueError("%s root bone %s is not in the body skeleton" % (part["model"], nm))
            pn = m["bones"][b["parent"]]["name"].lower()
            pi = local.get(pn, by.get(pn))
            by[nm_new] = len(bones)
            bones.append(dict(name=nm_new, parent=pi, t=tuple(b["local_pos"]), q=V.qnorm(b["local_rot"]),
                              world=(tuple(b["world_pos"]), V.qnorm(b["world_rot"]))))
            grafted.append({"bone": nm_new, "parent": bones[pi]["name"], "from": part["model"]})
            bm[i] = local[nm] = by[nm_new]
        maps.append(bm)
    grafted.append({"split_part_bones": split})
    for i, b in enumerate(bones):
        if b["parent"] < 0:
            b["wt"], b["wq"] = b["t"], b["q"]
        else:
            p = bones[b["parent"]]
            pt = V.qrot(p["wq"], b["t"])
            b["wt"], b["wq"] = (p["wt"][0] + pt[0], p["wt"][1] + pt[1], p["wt"][2] + pt[2]), V.qnorm(V.qmul(p["wq"], b["q"]))
    return bones, maps, grafted, (max(checks) if checks else 0.0)


HELLHOUND_CLIPS = [
    ("idle", "ai_zombie_base_dog_idle"), ("walk", "ai_zombie_base_dog_trot"), ("run", "ai_zombie_base_dog_run_1"),
    ("run_start", "ai_zombie_base_dog_run_start"), ("attack", "ai_zombie_base_dog_run_attack"),
    ("attack_low", "ai_zombie_base_dog_run_attack_low"), ("turn_left", "ai_zombie_base_dog_run_turn_90_left"),
    ("turn_right", "ai_zombie_base_dog_run_turn_90_right"), ("jump", "ai_zombie_base_dog_traversal_procedural_jump"),
    ("land", "ai_zombie_base_dog_traversal_procedural_land"), ("death", "ai_zombie_base_dog_death_front"),
    ("death_back", "ai_zombie_base_dog_death_hit_back"), ("death_left", "ai_zombie_base_dog_death_hit_left"),
    ("death_right", "ai_zombie_base_dog_death_hit_right"),
]
CHARACTER_CLIPS = {"c_zom_der_hellhound": HELLHOUND_CLIPS}


def clip_modes(anim, anim_path, bind_local=None, family=None):
    """Translation modes, evidence first: (1) the clip's own Cast twin; (2) the clip's own keys vs the bind pose
    (bw_asset_readers.infer_translation_modes); (3) a clip with no decisive bone inherits the UNANIMOUS verdict of the
    other clips in the same build (`family`). Conflicts or no evidence -> refuse. Rotations stay absolute (every Cast of
    the family says so). Returns (modes, basis)."""
    import bw_asset_readers as R
    name = os.path.splitext(os.path.basename(anim_path))[0]
    cast = [h["path"] for h in R.find_anim(name) if h["exists"] and h["path"].lower().endswith(".cast")]
    if cast:
        return V.cast_modes(cast[0]), "cast:" + os.path.basename(cast[0])
    ev = R.infer_translation_modes(anim, bind_local or {})
    verdict, basis = ev["verdict"], "own_keys:%s %s" % (ev["verdict"], ev["votes"])
    if verdict == "unknown" and family in ("relative", "absolute"):
        verdict, basis = family, "inherited:%s (no decisive bone in this clip; unanimous over the build)" % family
    if verdict not in ("relative", "absolute"):
        raise ValueError("%s: translation mode not decisive (%s); refusing" % (name, basis))
    return {b: {"loc": verdict} for b, t in anim["tracks"].items() if t.get("loc")}, basis


GODOT_EPS = 1e-5            # Godot CMP_EPSILON used by is_equal_approx
NUDGE_CM = 1e-3             # 10 micrometres
NUDGE_ROT_DEG = 0.01


def _godot_equal(a, b):
    return all(abs(x - y) < max(GODOT_EPS, GODOT_EPS * abs(x)) for x, y in zip(a, b))


def _godot_keep(buf, an, bones):
    """Godot 4.3's glTF import (remove_immutable_tracks = true by default, editor and runtime) DROPS a track whose keys all
    equal the rest pose, and AnimationPlayer then keeps the previous clip's pose on that bone (measured 2026-12-06,
    order_test.gd: tag_weapon_chest stayed at death_back's (-91.5, 5.5, -97.6) cm in death_front). Such tracks get ONE key
    nudged by 0.001 cm / 0.01 deg so they survive import; far below anything visible. Returns the count."""
    n = 0
    for c in an["channels"]:
        path = c["target"]["path"]
        if path == "scale":
            rest = (1.0, 1.0, 1.0)
        else:
            b = bones[c["target"]["node"]]
            rest = tuple(b["t"]) if path == "translation" else tuple(b["q"])
        acc = buf.accs[an["samplers"][c["sampler"]]["output"]]
        off = buf.views[acc["bufferView"]]["byteOffset"]
        k = 4 if path == "rotation" else 3
        vals = [struct.unpack_from("<%df" % k, buf.data, off + i * 4 * k) for i in range(acc["count"])]
        if path == "rotation":
            same = all(_godot_equal(v, rest) or _godot_equal(tuple(-x for x in v), rest) for v in vals)
        else:
            same = all(_godot_equal(v, rest) for v in vals)
        if not same:
            continue
        v0 = vals[0]
        if path == "rotation":
            h = math.radians(NUDGE_ROT_DEG) / 2
            v0 = V.qnorm(V.qmul(v0, (math.sin(h), 0.0, 0.0, math.cos(h))))
        else:
            v0 = (v0[0] + NUDGE_CM,) + tuple(v0[1:])
        struct.pack_into("<%df" % k, buf.data, off, *v0)
        n += 1
    return n


def build(parts, clips, out_path, unit_scale=0.01, max_texture=2048, materials=None, ents=None):
    import xmodel_bin_reader as XB
    import seanim_reader as SA
    models = [(p, XB.read(p["file"])) for p in parts]
    bones, maps, grafted, max_bind_diff = build_skeleton(models)
    idx = {b["name"]: i for i, b in enumerate(bones)}
    buf = V._Buf()
    doc = {"asset": {"version": "2.0", "generator": "Blackwing bo3_character_glb.py (Claude 2)"}, "scene": 0,
           "materials": [], "images": [], "textures": [], "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]}
    nodes = [{"name": b["name"], "translation": list(b["t"]), "rotation": list(b["q"])} for b in bones]
    for i, b in enumerate(bones):
        if b["parent"] >= 0:
            nodes[b["parent"]].setdefault("children", []).append(i)
    roots = [i for i, b in enumerate(bones) if b["parent"] < 0]
    s = math.sqrt(0.5)
    wrapper = len(nodes)
    nodes.append({"name": "bw_character_root", "rotation": [-s, 0.0, 0.0, s], "scale": [unit_scale] * 3, "children": roots})
    ibm = b"".join(struct.pack("<16f", *V.inverse_rigid(b["wt"], b["wq"])) for b in bones)
    skin = {"joints": list(range(len(bones))), "inverseBindMatrices": buf.add(ibm, 5126, len(bones), "MAT4"), "skeleton": roots[0]}
    meshes, mesh_nodes, mat_index, part_rows = [], [], {}, []
    for (part, model), bm in zip(models, maps):
        prims = []
        ov = skin_overrides(ents, part["model"])
        applied, hidden = {}, []
        for m in model["meshes"]:
            if not m["verts"] or not m["indices"]:
                continue
            mn = m.get("material")
            if mn in ov:
                applied[mn] = ov[mn]
                if ov[mn] == "invisible_mesh":
                    hidden.append(mn)
                    continue
                mn = ov[mn]
            prim = V.write_primitive(buf, m, bm)
            if mn not in mat_index:
                mt = material_images(ents, mn) if ents and mn else {"material": mn, "found": False}
                (materials if materials is not None else []).append(mt)
                mat_index[mn] = _textures(buf, doc, mt, max_texture)
            prim["material"] = mat_index[mn]
            prims.append(prim)
        if not prims:
            continue
        nm = ("part__%s__%s" % (part["role"], part["model"])) if part["visible"] else ("hidden__%s__%s__%s" % (part["role"], part["slot"], part["model"]))
        meshes.append({"name": part["model"], "primitives": prims})
        mesh_nodes.append(len(nodes))
        nodes.append({"name": nm, "mesh": len(meshes) - 1, "skin": 0,
                      "extras": {"bw_role": part["role"], "bw_slot": part["slot"], "bw_default_visible": part["visible"]}})
        part_rows.append({"node": nm, "role": part["role"], "slot": part["slot"], "model": part["model"], "visible": part["visible"],
                          "verts": sum(x["verts"] for x in model["meshes"]), "faces": sum(x["faces"] for x in model["meshes"]),
                          "file": part["file"], "skin_override": applied, "hidden_by_skin_override": hidden})
    import bw_asset_readers as R
    bind_local = {b["name"]: b["t"] for b in bones}
    loaded = [(g, p, SA.read_keys(p)) for g, p in clips]
    verdicts = {R.infer_translation_modes(a, bind_local)["verdict"] for _g, _p, a in loaded} - {"unknown"}
    family = verdicts.pop() if len(verdicts) == 1 else None
    animations, clip_rows = [], []
    for gname, apath, anim in loaded:
        modes, basis = clip_modes(anim, apath, bind_local, family)
        ch, sm, animated, missing, rel = V.anim_channels(buf, anim, bones, idx, modes, 1.0)
        fps = anim["fps"]
        notes = [[round(fr / fps, 6), n] for fr, n in sorted(anim["notes"])]
        sounds = [[t, n.split("#", 1)[1]] for t, n in notes if n.startswith("sndnt#")]
        extras = {"original": os.path.splitext(os.path.basename(apath))[0], "fps": fps, "frames": anim["frames"],
                  "duration_s": round(anim["frames"] / fps, 6), "notetracks": notes, "sound_notes": sounds,
                  "loop": any(n == "loop_end" for _t, n in notes), "mode_basis": basis}
        animations.append({"name": gname, "channels": ch, "samplers": sm, "extras": extras})
        clip_rows.append(dict(extras, name=gname, file=apath, channels=len(ch), animated=len(animated), not_in_skeleton=missing,
                              relative_channels=len(rel)))
    # Godot's AnimationPlayer leaves a bone/path that the new clip does not key at whatever the PREVIOUS clip set (measured
    # 2026-12-06: tag_weapon_chest kept death_back's translation in death_front, 178.5 cm off). Every clip therefore keys
    # every (bone, path) that any clip of this file animates; the extra channels hold the bind pose (one key at t = 0).
    used = {(c["target"]["node"], c["target"]["path"]) for an in animations for c in an["channels"]}
    for an, row in zip(animations, clip_rows):
        have = {(c["target"]["node"], c["target"]["path"]) for c in an["channels"]}
        add = sorted(used - have)
        for node, path in add:
            b = bones[node]
            val, typ = {"translation": (tuple(b["t"]), "VEC3"), "rotation": (tuple(b["q"]), "VEC4"), "scale": ((1.0, 1.0, 1.0), "VEC3")}[path]
            ti = buf.add(struct.pack("<f", 0.0), 5126, 1, "SCALAR", None, [0.0], [0.0])
            vi = buf.add(struct.pack("<%df" % len(val), *val), 5126, 1, typ)
            an["samplers"].append({"input": ti, "output": vi, "interpolation": "LINEAR"})
            an["channels"].append({"sampler": len(an["samplers"]) - 1, "target": {"node": node, "path": path}})
        an["extras"]["bind_hold_channels"] = len(add)
        row["bind_hold_channels"] = len(add)
        row["godot_keep_nudged"] = an["extras"]["godot_keep_nudged"] = _godot_keep(buf, an, bones)
    doc.update({"scenes": [{"nodes": [wrapper] + mesh_nodes}], "nodes": nodes, "meshes": meshes, "skins": [skin],
                "animations": animations, "buffers": [{"byteLength": 0}], "bufferViews": buf.views, "accessors": buf.accs,
                "extras": {"source": "original BO3 Mod Tools model_export + original BO3 AI anims (owner's install)",
                           "level": "offline/standalone; not BO7", "unit_scale_on_wrapper": unit_scale}})
    for k in ("images", "textures", "materials"):
        if not doc[k]:
            doc.pop(k)
    while len(buf.data) % 4:
        buf.data.append(0)
    doc["buffers"][0]["byteLength"] = len(buf.data)
    js = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    glb = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(buf.data))
    glb += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(buf.data), 0x004E4942) + bytes(buf.data)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(glb)
    os.replace(tmp, out_path)
    return {"glb": out_path, "bytes": len(glb), "bones": len(bones), "grafted_bones": grafted, "max_shared_bind_diff_cm": round(max_bind_diff, 6),
            "parts": part_rows, "clips": clip_rows, "unit_scale": unit_scale, "max_texture": max_texture}


# Script evidence (BO3 Mod Tools share/raw/scripts/zm/_zm_audio.gsc): zmbAIVox_PlayVox builds the alias as
# "zmb_vocals_" + voicePrefix ("zombie") + "_" + type (line 1443); types arrive as bhtn_action_notify strings (lines 1365-1399:
# pain, death, behind, attack_melee, electrocute, close, teardown, taunt, ambient, sprint, crawler); line 1382: standard zombie
# attack vocals were moved into the anims (sndnt#zmb_attack_* notetracks).
VOCAL_STATE_BY_CLIP = {"idle": "ambient", "walk": "ambient", "run": "sprint", "sprint": "sprint", "hit_chest": "pain",
                       "death": "death", "death_front": "death", "death_back": "death", "crawl": "crawler",
                       "crawl_attack": "crawler", "crawl_death": "death"}
STEP_SURFACE_DEFAULT = "concrete"


def sound_map(rep, audio_root, modtools=BO3, ogg_dir=None, ffmpeg=None):
    """Original sounds for every clip: anim-driven (sndnt# notetracks), script-driven vocals per state, footsteps.
    Files stay where they are; with ogg_dir, each referenced file gets an OGG copy for Godot 4.3 (no FLAC import)."""
    import subprocess
    import bo3_anim_sound_sync as S
    al = S.load_aliases(audio_root)
    S.load_modtools_aliases(modtools, al)

    def files(alias):
        rows = al.get(alias, [])
        out = []
        for r in rows:
            f = r.get("file")
            row = {"file": f, "exists": bool(f and os.path.isfile(f)), "provenance": r.get("provenance", "retail_zone")}
            if ogg_dir and row["exists"]:
                dst = os.path.join(ogg_dir, alias, os.path.splitext(os.path.basename(f))[0] + ".ogg")
                if not os.path.isfile(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    p = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", f, "-c:a", "libvorbis", "-q:a", "5", dst],
                                       capture_output=True, text=True, creationflags=0x08000000 if os.name == "nt" else 0)
                    if p.returncode != 0:
                        row["ogg_error"] = p.stderr.strip()[:200]
                if os.path.isfile(dst):
                    row["ogg"] = dst
            out.append(row)
        return {"alias": alias, "defined": alias in al, "files": out}

    human = "zombie" in rep.get("character", "") and "hound" not in rep.get("character", "")
    clips = {}
    for c in rep["clips"]:
        ev = [{"t": t, **files(a)} for t, a in c["sound_notes"]]
        steps = []
        kind = "walk" if c["name"] in ("walk", "walk_attack", "idle", "attack", "attack_2") else "run"
        for t, n in c["notetracks"]:
            if n.startswith("footstep_"):
                steps.append({"t": t, "note": n, **files("fly_step_%s_npc_%s" % (kind, STEP_SURFACE_DEFAULT))})
        st = VOCAL_STATE_BY_CLIP.get(c["name"]) if human else None
        clips[c["name"]] = {"anim_sound_events": ev, "footsteps": steps if human else [],
                            "vocal_state": dict(files("zmb_vocals_zombie_" + st), state=st) if st else None}
    if human:
        vocal = {s: files("zmb_vocals_zombie_" + s) for s in ("ambient", "sprint", "crawler", "death", "pain", "behind", "taunt",
                                                               "teardown", "electrocute", "attack_melee")}
    else:  # no voicePrefix mapping verified for this character: candidate aliases by name only
        key = "hellhound" if "hound" in rep.get("character", "") else rep.get("character", "")
        vocal = {"_unmapped_candidates": sorted(a for a in al if key and key in a)[:80]}
        if "hound" in rep.get("character", ""):
            # share/raw/scripts/zm/_zm_ai_dogs.gsc: spawn 320-326 (prespawn, bolt, spawn), death 728 (explode), alive 938 (loop_fire)
            vocal["script_events"] = {
                "spawn": [dict(files(a), source="_zm_ai_dogs.gsc:%d" % ln) for a, ln in
                          (("zmb_hellhound_prespawn", 320), ("zmb_hellhound_bolt", 322), ("zmb_hellhound_spawn", 326))],
                "death": [dict(files("zmb_hellhound_explode"), source="_zm_ai_dogs.gsc:728")],
                "alive_loop": [dict(files("zmb_hellhound_loop_fire"), source="_zm_ai_dogs.gsc:938")]}
    return {"clips": clips, "vocal_states": vocal,
            "evidence": {"anim_events": "sndnt# notetracks in the original clips (exact time)",
                         "vocals": "_zm_audio.gsc zmbAIVox_PlayVox (alias = zmb_vocals_zombie_<type>, line 1443); state per clip is "
                                   "Claude 2's mapping of gameplay state to type, timing is script-random, not in the anim",
                         "footsteps": "footstep_* notetracks are exact; the surface sound is an engine lookup by ground material "
                                      "(not in shipped script); fly_step_<walk|run>_npc_%s shown as the default, NOT verified" % STEP_SURFACE_DEFAULT}}


def build_zombie(character, out_path, head_choice=1, max_texture=2048, clips=None):
    import bw_asset_readers as R
    parts, missing, ents = resolve_character(character, head_choice)
    clip_paths = [(g, os.path.join(ANIMS, a + ".seanim")) for g, a in (clips or CHARACTER_CLIPS.get(character, ZOMBIE_CLIPS))]
    absent = [p for _g, p in clip_paths if not os.path.isfile(p)]
    if absent:
        raise FileNotFoundError("clips not found: %s" % absent)
    mats = []
    rep = build(parts, clip_paths, out_path, max_texture=max_texture, materials=mats, ents=ents)
    rep["character"] = character
    rep["parts_missing"] = missing
    rep["materials"] = mats
    try:
        rep["validation"] = {"faces": R.glb_face_orientation(out_path)}
    except Exception as e:  # validation must never hide the build result
        rep["validation"] = {"error": str(e)}
    with open(os.path.splitext(out_path)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    z = sub.add_parser("zombie", help="GDT character -> animated GLB")
    z.add_argument("--character", default="c_zom_der_zombie2")
    z.add_argument("--out", required=True)
    z.add_argument("--head", type=int, default=1, help="which headAlias model is visible by default (1-based)")
    z.add_argument("--max-texture", type=int, default=2048)
    s = sub.add_parser("sounds", help="sound map (+ OGG copies) for a character GLB built by this tool")
    s.add_argument("--report", required=True, help="the .json written next to the GLB")
    s.add_argument("--audio", default=r"E:\Blackwing_Temp\bo3_audio\full")
    s.add_argument("--ogg-dir", default="")
    a = ap.parse_args(argv)
    if a.cmd == "sounds":
        import bo3_anim_sound_sync as S
        with open(a.report, encoding="utf-8") as fh:
            rep = json.load(fh)
        sm = sound_map(rep, a.audio, ogg_dir=a.ogg_dir or None, ffmpeg=S._ffmpeg() if a.ogg_dir else None)
        out = os.path.splitext(a.report)[0] + "_sounds.json"
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(sm, fh, indent=1)
        tot = [e for c in sm["clips"].values() for e in c["anim_sound_events"] + c["footsteps"] + ([c["vocal_state"]] if c["vocal_state"] else [])]
        print(json.dumps({"out": out, "events": len(tot), "resolved": sum(1 for e in tot if any(f["exists"] for f in e["files"])),
                          "unresolved": sorted({e["alias"] for e in tot if not any(f["exists"] for f in e["files"])}),
                          "vocal_states_resolved": {k: sum(f["exists"] for f in v["files"]) for k, v in sm["vocal_states"].items()
                                                    if isinstance(v, dict) and "files" in v}}, indent=1))
        return 0
    rep = build_zombie(a.character, a.out, a.head, a.max_texture)
    print(json.dumps({k: rep[k] for k in ("glb", "bytes", "bones", "max_shared_bind_diff_cm", "validation")}, indent=1))
    print("parts", [(p["node"], p["verts"]) for p in rep["parts"]], "missing", rep["parts_missing"])
    print("clips", [(c["name"], c["frames"], c["channels"], c["not_in_skeleton"][:3], c["mode_basis"][:30]) for c in rep["clips"]])
    print("materials", [(m["material"], m.get("found"), sorted(k for k in m if k.endswith("Map") and m[k].get("file"))) for m in rep["materials"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
