"""material_scalars.py - carry MTL scalar material properties into bw_model bundles.

OFFLINE ONLY. Never touches BO7, Kronos, game memory or fastfiles. It does
NOT make BO7 load any model or texture in-game; that still waits for a
supported loader (Kronos / Hina / official).

The gap (grounded in the public dev repo, commit c2f86e7):

* ``tools/visual_bundle.py`` ``export_obj`` builds each room material as
  ``{"name", "textures", "colour_map", "normal_map", "notes"}`` only
  (``visual_bundle.py`` mlist construction in ``export_obj``). The source
  .mtl's scalar lines -- ``Kd`` / ``Ka`` / ``Ks`` / ``Ns`` / ``d`` / ``Tr`` /
  ``illum`` -- are written verbatim into the room's ``.mtl`` file by
  ``write_room`` but never reach the manifest.
* ``tools/model_convert.py`` ``convert_room`` reads only that manifest dict,
  and ``convert_textures`` only reads ``colour_map`` / ``normal_map``. A
  material with no colour map gets ``textures.colour = None`` and the note
  "no colour map (stock BO3 material: re-skin in BO7)"
  (``model_convert.py`` convert_textures, ``else`` branch), and its
  ``alpha`` is recorded as ``"opaque"`` even when the MTL says ``d 0.6``.
* The Model Viewer then colours that surface with a hash of the material
  name (``model_viewer_core.py`` ``material_colour``: md5(name) -> an
  arbitrary grey-ish RGB). Measured on a synthetic brick material
  (``Kd 0.80 0.10 0.10``): the viewer shows (130, 104, 164) -- a mauve --
  instead of the authored brick red (204, 26, 26).

What this module does:

1. Parse the scalars out of a room ``.mtl`` (the file visual_bundle
   already writes), or out of a manifest ``"scalars"`` dict when the
   visual_bundle patch below has been applied.
2. Record them in ``material.json`` per material: ``scalars`` (raw values),
   ``base_colour`` (Kd as 0-255 RGB), ``specular`` (Ks), ``gloss``
   (``Ns / 1000``, clamped 0-1 -- see the assumption note below),
   ``opacity`` (``d``, or ``1 - Tr``), ``alpha_mode`` (``"blend"`` when the
   opacity is below 1, a ``map_d`` alpha map is present, or the colour
   texture has alpha; else ``"opaque"``).
3. When a material has a ``Kd`` but no colour map, write a solid-colour
   ``<material>_col.png`` (64x64, RGB, or RGBA with alpha = opacity when
   opacity < 1) into ``bw_models/textures/`` and point
   ``textures.colour`` at it. The Model Viewer samples
   ``textures.colour.png`` and nothing else, so this makes the viewer
   show the authored colour with NO viewer change. The PNG is labelled
   ``"source": "scalar Kd (no colour map)"`` so nobody mistakes it for
   source art.
4. When a ``map_d`` alpha map is present it is recorded, and -- for a
   solid-colour material only -- used as the alpha channel of the solid
   PNG. It is never composited into an existing textured colour PNG:
   silently rewriting source art would be worse than leaving it.

Assumptions, stated plainly:

* ``gloss = Ns / 1000`` is a convention of this module, not a verified
  BO7 mapping. MTL ``Ns`` (specular exponent, 0-1000) has no BO7 slot id
  asserted anywhere in the repo; the value is recorded as
  ``"gloss_from_ns"`` so a loader author can see exactly where it came
  from and re-map it.
* ``map_Ke`` / emissive / detail / thermal slots are NOT handled here;
  that is ``model_convert_fix.py`` (#5, ``carry_extra_slots``).
* ``illum`` is recorded, not interpreted: no BO7 technique set is
  invented from it.

Use (post-process an already-converted bundle)::

    py -3.12 tools\\material_scalars.py scalars <bw_models dir> [--bundle <visual bundle dir>] [--dry-run]

With the model_convert patch applied, the same enrichment happens at
convert time and the post-process step is a no-op (it skips materials
that already carry ``scalars``).

Exit codes: 0 = ok, 1 = no materials enriched / bad input, 2 = bad args.
"""

import argparse
import hashlib
import json
import os
import re
import sys

SOLID_SIZE = 64


# ---------------------------------------------------------------------------
# MTL parsing
# ---------------------------------------------------------------------------
def _floats(parts, n):
    try:
        vals = [float(p) for p in parts[:n]]
    except ValueError:
        return None
    if len(vals) < n or not all(v == v and abs(v) != float("inf") for v in vals):
        return None
    return vals


def parse_mtl_lines(lines):
    """MTL text lines -> {material name: scalars dict}. Last value wins."""
    out, cur = {}, None
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        k = parts[0].lower()
        v = parts[1:]
        if k == "newmtl":
            cur = " ".join(v).strip()
            out.setdefault(cur, {})
        elif cur is None:
            continue
        elif k in ("kd", "ka", "ks") and len(v) >= 3:
            vals = _floats(v, 3)
            if vals is not None:
                out[cur][{"kd": "diffuse", "ka": "ambient", "ks": "specular"}[k]] = [
                    max(0.0, min(1.0, x)) for x in vals]
        elif k == "ns" and v:
            vals = _floats(v, 1)
            if vals is not None:
                out[cur]["shininess"] = vals[0]
        elif k == "d" and v:
            vals = _floats(v, 1)
            if vals is not None:
                out[cur]["opacity"] = max(0.0, min(1.0, vals[0]))
        elif k == "tr" and v:
            vals = _floats(v, 1)
            if vals is not None:
                out[cur]["opacity"] = max(0.0, min(1.0, 1.0 - vals[0]))
        elif k == "illum" and v:
            try:
                out[cur]["illum"] = int(float(v[0]))
            except ValueError:
                pass
        elif k == "map_d" and v:
            out[cur]["alpha_map"] = " ".join(v).strip()
    return out


def parse_mtl_file(path):
    """-> {material name: scalars dict}; {} when the file is missing."""
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return parse_mtl_lines(f.readlines())


def mtl_scalars(lines):
    """One material's scalar lines (visual_bundle helper) -> scalars dict."""
    parsed = parse_mtl_lines(["newmtl _"] + list(lines or []))
    return parsed.get("_", {})


def scalars_for_room(bundle_dir, room):
    """Scalars for every material of one visual-bundle room.

    Prefers the manifest ``"scalars"`` dict (visual_bundle patch); falls
    back to parsing the room's ``.mtl`` file, which visual_bundle always
    writes next to the room OBJ.
    """
    out = {}
    man_path = os.path.join(bundle_dir, "manifest.json")
    room_entry = None
    if os.path.isfile(man_path):
        try:
            with open(man_path, encoding="utf-8") as f:
                man = json.load(f)
            for r in man.get("rooms") or []:
                if r.get("room") == room.get("room") if isinstance(room, dict) else r.get("room") == room:
                    room_entry = r
                    break
        except (OSError, ValueError):
            room_entry = None
    rid = room.get("room") if isinstance(room, dict) else room
    if room_entry:
        for m in room_entry.get("materials") or []:
            if isinstance(m.get("scalars"), dict) and m["scalars"]:
                out[m["name"]] = dict(m["scalars"])
        if out:
            return out
        mtl_rel = ((room_entry.get("mesh") or {}).get("mtl")
                   or "rooms/%s/%s.mtl" % (rid, rid))
        mtl_path = os.path.join(bundle_dir, mtl_rel)
    else:
        mtl_path = os.path.join(bundle_dir, "rooms", rid, rid + ".mtl")
    return parse_mtl_file(mtl_path)


# ---------------------------------------------------------------------------
# Enrichment
# ---------------------------------------------------------------------------
def gloss_from_ns(shininess):
    """MTL Ns (0-1000) -> gloss 0-1. Module convention, NOT a verified BO7
    mapping; recorded as gloss_from_ns wherever it is written."""
    if shininess is None:
        return None
    return max(0.0, min(1.0, float(shininess) / 1000.0))


def _solid_png(path, rgb255, alpha=None):
    from PIL import Image
    mode = "RGBA" if alpha is not None else "RGB"
    px = tuple(rgb255) + ((alpha,) if alpha is not None else ())
    im = Image.new(mode, (SOLID_SIZE, SOLID_SIZE), px)
    im.save(path)
    return {"png": "textures/" + os.path.basename(path), "size": [SOLID_SIZE, SOLID_SIZE],
            "srgb": True, "alpha": alpha is not None,
            "semantic": "0x47 albedo", "source": "scalar Kd (no colour map)",
            "target_format": "BC7 sRGB (BC1 when opaque is enough)"}


def enrich_material_row(row, scalars, tex_src_dir, tex_out, max_tex=2048):
    """Add scalar fields to one material.json row (in place). Returns a
    list of note strings. tex_out is bw_models/textures/."""
    notes = []
    if not scalars:
        return ["no MTL scalars found for this material"]
    row["scalars"] = dict(scalars)
    kd = scalars.get("diffuse")
    if kd and all(c >= 0.999 for c in kd) and not (row.get("textures") or {}).get("colour"):
        # Blackwing 12-01 merge: visual_bundle writes "Kd 1.0 1.0 1.0" as the
        # placeholder for materials with no texture source, so plain white
        # is not an authored colour -- recorded, but no solid PNG / c0 tint.
        row["base_colour_placeholder"] = [255, 255, 255]
        notes.append("Kd 1 1 1 is the visual_bundle placeholder: no solid colour written")
        kd = None
    if kd:
        row["base_colour"] = [int(round(c * 255)) for c in kd]
    if scalars.get("specular"):
        row["specular"] = [int(round(c * 255)) for c in scalars["specular"]]
    gloss = gloss_from_ns(scalars.get("shininess"))
    if gloss is not None:
        row["gloss"] = round(gloss, 3)
        row["gloss_from_ns"] = True
        notes.append("gloss %.3f from MTL Ns %.1f (module convention Ns/1000, not a verified BO7 mapping)"
                     % (gloss, scalars["shininess"]))
    opacity = scalars.get("opacity")
    if opacity is not None:
        row["opacity"] = round(float(opacity), 3)
    alpha_map = scalars.get("alpha_map")
    tex = row.get("textures") or {}
    colour = tex.get("colour")
    tex_alpha = bool(colour and colour.get("alpha"))
    blend = bool(tex_alpha or (opacity is not None and opacity < 0.999) or alpha_map)
    row["alpha_mode"] = "blend" if blend else "opaque"
    if blend and row.get("alpha") == "opaque":
        row["alpha"] = "blend"
    # Solid-colour fallback: Kd but no colour map -> the viewer shows the
    # authored colour instead of a hash of the material name.
    if kd and not colour:
        alpha = None
        if opacity is not None and opacity < 0.999:
            alpha = int(round(opacity * 255))
        if alpha_map and tex_src_dir:
            ap = os.path.join(tex_src_dir, alpha_map)
            if os.path.isfile(ap):
                try:
                    from PIL import Image
                    am = Image.open(ap).convert("L").resize(
                        (SOLID_SIZE, SOLID_SIZE), Image.BOX)
                    import numpy as _np
                    alpha = int(_np.asarray(am).mean())
                    notes.append("solid-colour alpha from map_d %s (mean %d)" % (alpha_map, alpha))
                except Exception as e:  # noqa: BLE001 - keep the solid colour, note the miss
                    notes.append("map_d %s unreadable (%s); opacity used instead" % (alpha_map, e))
                    alpha = int(round((opacity if opacity is not None else 1.0) * 255)) \
                        if (opacity is not None and opacity < 0.999) else None
            else:
                notes.append("map_d %s not found; opacity used instead" % alpha_map)
        base = re.sub(r"[^A-Za-z0-9_.-]+", "_", row.get("name") or "mat")[:48]
        key = hashlib.blake2s(json.dumps([row.get("name"), kd, opacity]).encode("utf-8"),
                              digest_size=6).hexdigest()
        os.makedirs(tex_out, exist_ok=True)
        out_path = os.path.join(tex_out, "%s_%s_col.png" % (base, key))
        row.setdefault("textures", {})["colour"] = _solid_png(
            out_path, [int(round(c * 255)) for c in kd], alpha)
        notes.append("solid colour texture written from Kd %s (no colour map in source)"
                     % (row["base_colour"],))
    elif kd and colour:
        notes.append("Kd %s recorded; colour map kept (map wins in the viewer)"
                     % (row.get("base_colour"),))
    elif not kd and not colour:
        notes.append("no Kd and no colour map: material stays untextured")
    return notes


# ---------------------------------------------------------------------------
# Bundle post-processing
# ---------------------------------------------------------------------------
def process_bundle(bw_models_dir, bundle_dir=None, dry_run=False):
    """Enrich every material.json under bw_models_dir. Returns a report dict."""
    index_path = os.path.join(bw_models_dir, "index.json")
    if not os.path.isfile(index_path):
        raise SystemExit("no index.json in %s" % bw_models_dir)
    with open(index_path, encoding="utf-8") as f:
        index = json.load(f)
    tex_out = os.path.join(bw_models_dir, "textures")
    tex_src = os.path.join(bundle_dir, "textures") if bundle_dir else None
    report = {"bundle": bw_models_dir, "models": 0, "materials": 0,
              "with_scalars": 0, "solid_colour_written": 0, "blend": 0,
              "notes": [], "per_material": []}
    for mrow in index.get("models") or []:
        room = mrow.get("room")
        mdir = os.path.join(bw_models_dir, room)
        mat_path = os.path.join(mdir, "material.json")
        if not os.path.isfile(mat_path):
            continue
        scalars_by = {}
        if bundle_dir:
            scalars_by = scalars_for_room(bundle_dir, {"room": room})
        with open(mat_path, encoding="utf-8") as f:
            mat = json.load(f)
        changed = False
        for row in mat.get("materials") or []:
            report["materials"] += 1
            sc = scalars_by.get(row.get("name")) or {}
            if not sc:
                # manifest scalars (patched visual_bundle) live in the row already
                sc = row.get("scalars") or {}
            if not sc:
                report["per_material"].append(
                    {"model": mrow.get("model"), "material": row.get("name"),
                     "status": "no-scalars"})
                continue
            if row.get("scalars"):
                # already enriched at convert time; count it, do not rewrite
                report["with_scalars"] += 1
                report["per_material"].append(
                    {"model": mrow.get("model"), "material": row.get("name"),
                     "status": "already-enriched"})
                continue
            notes = enrich_material_row(
                row, sc, tex_src or os.path.join(bw_models_dir, "textures"),
                tex_out) if not dry_run else ["dry-run: not written"]
            if any("solid colour texture written" in n for n in notes):
                report["solid_colour_written"] += 1
            if row.get("alpha_mode") == "blend":
                report["blend"] += 1
            report["with_scalars"] += 1
            report["per_material"].append(
                {"model": mrow.get("model"), "material": row.get("name"),
                 "status": "enriched", "notes": notes})
            changed = True
        if changed and not dry_run:
            with open(mat_path, "w", encoding="utf-8") as f:
                json.dump(mat, f, indent=1)
        report["models"] += 1
    with open(os.path.join(bw_models_dir, "material_scalars_report.json"), "w",
              encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["scalars"])
    ap.add_argument("bw_models")
    ap.add_argument("--bundle", default=None,
                    help="visual bundle dir (for the room .mtl files)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        rep = process_bundle(a.bw_models, a.bundle, a.dry_run)
    except SystemExit as e:
        print(str(e))
        return 1
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        print("material_scalars: %d models, %d materials, %d with scalars, "
              "%d solid-colour textures written, %d blend"
              % (rep["models"], rep["materials"], rep["with_scalars"],
                 rep["solid_colour_written"], rep["blend"]))
        for pm in rep["per_material"]:
            if pm["status"] == "enriched":
                print("  %s / %s: %s" % (pm["model"], pm["material"],
                                         "; ".join(pm.get("notes") or [])))
    return 0 if rep["with_scalars"] else 1


if __name__ == "__main__":
    sys.exit(main())
