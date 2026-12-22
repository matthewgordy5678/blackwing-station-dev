r"""bo3_gun_to_ff.py (12-04): a BO3 model exported by GrayWolf (.cast + PNGs from the owner's own BO3 install) -> a custom BO7 zone
(mod.ff) that Stock Mod Zones loads. Uses custom_ff_core.py (Nebula) for the zone, the linker and the mod folder.

  py -3.12 tools\bo3_gun_to_ff.py <model folder with *_LOD0.cast + images> --folder bw_thundergun --model bw_thundergun [--out DIR]

BO3 keeps metal colour in the specular map (_s) and almost black in the colour map (_c); BO7 wants one colour: colour + part of specular.
Writes only into --out. Never starts the game, never installs."""
import argparse, glob, json, os, shutil, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_ff_core as C

SUF = {"c": "col", "n": "nrm", "g": "gloss", "o": "occ", "s": "spec", "e": "glow"}


def maps(img_dir, mat):
    base = mat[4:] if mat.startswith("mtl_") else mat
    out = {}
    for k, v in SUF.items():
        for n in ("i_%s_%s.png" % (base, k), "i_mtl_%s_%s.png" % (base, k)):
            p = os.path.join(img_dir, n)
            if os.path.isfile(p):
                out[v] = p
                break
    return out


def material(mat, m, own, tex):
    """PNGs + the linker's material row. -> (row, refs, note)"""
    note = None
    # RGBA throughout (batch5): the old convert("RGB") destroyed the colour
    # map's alpha before any cutout/blend label could use it. The specular
    # addition touches RGB only; alpha is the source alpha (resampled only
    # when _fit must change the size).
    if "col" in m:
        col = C._fit(C._rgba(m["col"]))
    elif "glow" in m:
        col, note = C._fit(C._rgba(m["glow"])), mat + ": colour from its glow map"
    else:
        col, note = Image.new("RGBA", (64, 64), (40, 44, 40, 255)), mat + ": no colour map, dark flat colour"
    size, a = col.size, np.asarray(col, np.float32).copy()
    if "spec" in m:
        a[..., :3] = np.clip(a[..., :3] + 0.6 * np.asarray(C._rgba(m["spec"], size).convert("RGB"), np.float32), 0, 255)
    p = {k: os.path.join(tex, own + s) for k, s in (("a", "_col.png"), ("n", "_nrm.png"), ("g", "_gls.png"), ("o", "_occ.png"))}
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA").save(p["a"])
    (C._rgba(m["nrm"], size) if "nrm" in m else Image.new("RGBA", size, (128, 128, 255, 255))).save(p["n"])
    (C._rgba(m["gloss"], size) if "gloss" in m else Image.new("RGBA", size, (90, 90, 90, 255))).save(p["g"])
    (C._rgba(m["occ"], size) if "occ" in m else Image.new("RGBA", size, (255, 255, 255, 255))).save(p["o"])
    alpha_val, techset_val, src_meta = C.resolve_material_props(m if isinstance(m, dict) else None)
    mat_row = {"name": own, "alpha": alpha_val, "techset": techset_val, "albedo": {"path": p["a"]},
               "normal": {"path": p["n"], "encoding": "xy"}, "roughness": {"path": p["g"], "channel": "r", "invert": True},
               "occlusion": {"path": p["o"], "channel": "r"}}
    if src_meta is not None:
        mat_row["source_material_meta"] = src_meta
    refs = {"albedo": p["a"], "normal": p["n"]}
    if "glow" in m and "col" in m and (src_meta or {}).get("experimental_preservation"):
        # real emissive picture, kept as its own slot (not baked into colour);
        # experimental only, and native consumption remains unproven
        e = os.path.join(tex, own + "_emi.png")
        C._rgba(m["glow"], size).save(e)
        mat_row["emissive"] = {"path": e}
        refs["emissive"] = e
    return (mat_row, refs, note)


class Side:
    """the materials list GrayWolf writes beside a model (which picture belongs where, layers, tints), read like a map's list"""

    def __init__(self, src):
        self.src, self.mats, self.j = src, {}, {}
        for p in sorted(glob.glob(os.path.join(src, "*_LOD0.materials.json")) or glob.glob(os.path.join(src, "*.materials.json")))[:1]:
            with open(p, encoding="utf-8") as f:
                self.mats = {m["name"]: m for m in json.load(f)["materials"]}

    def img(self, rel):
        p = os.path.normpath(os.path.join(self.src, rel))
        return p if os.path.isfile(p) else None


def best_material(side, mat, own, tex, cap=1024):
    """-> (row, refs, note), or None for a see-through part (hair strands, lashes, threads): BO7 would draw it solid"""
    import bo3_map_room_to_ff as R
    m = side.mats.get(mat)
    if R.undrawn(m, mat):
        return None
    if m and os.environ.get("BW_EXPERIMENTAL_MATERIALS", "0") != "1" and (m.get("alpha") == "blend" or R.holes(side, m)[0] < 0.45):
        return None   # default opaque profile: caller notes "see-through, left out" (explicit, not silent); experimental mode keeps the part and its preserved meta
    if m and (side.img((m.get("albedo") or {}).get("path") or "-") or m.get("layers")):
        return R.material(side, {"name": mat}, own, tex, cap)
    return material(mat, maps(os.path.join(side.src, "images"), mat), own, tex)


def read(src):
    f = sorted(glob.glob(os.path.join(src, "*_LOD0.cast"))) or sorted(glob.glob(os.path.join(src, "*.cast")))
    if not f:
        raise C.BadInput("no .cast in " + src)
    return f[0], C.read_cast(f[0])


def build(src, folder, model, out, shown=None, author="Blackwing", log=print, scale=1 / 2.54):
    C.check_folder_name(folder)
    cast, r = read(src)
    work = os.path.join(out, "_work_" + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, "textures")
    os.makedirs(tex)
    rows, refs, names, notes, surfs, side_ = [], {}, {}, [], [], Side(src)
    for mat in sorted({m["m"] for m in r["meshes"]}):
        own = C.material_name(folder, mat)
        names[mat] = own
        b = best_material(side_, mat, own, tex)
        if b is None:
            names[mat] = None
            notes.append(mat + ": see-through, left out")
            continue
        row, refs[own], note = b
        rows.append(row)
        if note:
            notes.append(note)
    v = t = turned = 0
    lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m in r["meshes"]:
        if names[m["m"]] is None:
            continue
        pos, nrm = (m["vp"] * scale).astype(np.float32), m["vn"].astype(np.float32)
        faces, n = C.orient_faces(pos, nrm, m["f"])
        turned += n
        lo, hi = np.minimum(lo, pos.min(0)), np.maximum(hi, pos.max(0))
        for old, f in C.split_surface(len(pos), faces):
            surfs.append((pos[old], nrm[old], m["u0"][old].astype(np.float32), f, names[m["m"]], C.cast_extras(m, old)))
            v, t = v + len(old), t + len(f)
    if not surfs:
        raise C.BadInput("nothing solid in this model")
    side = os.path.join(work, "materials.json")
    json.dump({"materials": rows}, open(side, "w", encoding="utf-8"), indent=1)
    c = os.path.join(work, model + ".cast")
    C.write_cast(c, model, surfs, refs)
    info = {"name": model, "source": os.path.basename(cast), "cast": c, "radius": float(np.linalg.norm(np.maximum(abs(lo), abs(hi)))),
            "placement": None, "surfaces": len(surfs), "verts": v, "tris": t, "turned": turned}
    log("%s: %d surfaces, %d verts, %d tris, %d faces turned, size %s .. %s" % (model, len(surfs), v, t, turned, lo.round(1), hi.round(1)))
    zone = "kmod_" + folder
    lk = C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, [info], os.path.join(work, "build"), log)
    mod, _g = C.write_mod(out, folder, ff, zone, [info], {"gsc": "none", "name": shown or folder, "author": author,
                                                         "source_label": "the owner's BO3 install (GrayWolf)"}, notes, log=log)
    shutil.copyfile(os.path.join(work, "build", "linker.log"), os.path.join(out, folder + ".linker.log"))
    return mod


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("src"); a.add_argument("--folder", required=True); a.add_argument("--model", required=True)
    a.add_argument("--out", default=C.staging_dir()); a.add_argument("--name")
    o = a.parse_args()
    print(build(o.src, o.folder, o.model, o.out, o.name))
