"""map_d_composite.py - opt-in compositing of an MTL map_d (dissolve map)
into a textured colour PNG.

OFFLINE ONLY. Never touches BO7, Kronos, game memory or fastfiles. It does
NOT make BO7 load any model or texture in-game; that still waits for a
supported loader (Kronos / Hina / official). This only makes the offline
converted bundle carry the dissolve the source material authored.

The gap (audit item #10, grounded in the public dev repo, main):
* ``tools/model_convert.py``, ``convert_textures``: ``has_a`` is true
  when any pixel has alpha < 250, and ``map_d`` (MTL dissolve map) is
  never read for textured materials. A material whose colour PNG is
  fully opaque but whose MTL says ``map_d`` is recorded ``"alpha":
  "opaque"`` and the dissolve is silently lost.
* Item #1 (``material_scalars.py``) records ``map_d`` and uses it for
  solid-colour materials only. Compositing it into an existing textured
  colour PNG was deliberately left out there, because it would rewrite
  source art.

What this module does, and the safety rule it never breaks:
* DEFAULT (annotate): only *records* ``map_d`` in ``material.json``
  (file name, whether the file exists, opacity) and notes that
  compositing is opt-in. It writes no new texture and never touches a
  colour PNG.
* OPT-IN (``composite`` subcommand, or ``model_convert.py convert
  --map-d-composite``): for a material with a textured colour PNG and a
  ``map_d``, writes a NEW file ``<colour>_<hash>_dissolved.png`` next to
  the converted colour PNG and records it as
  ``textures.colour_dissolved`` (with both the source and the map_d
  paths). The source colour PNG is NEVER overwritten in place -- the
  composite refuses when the output path resolves to the source path.
  The original ``textures.colour`` entry is kept unchanged.

Composite math (documented, verified pixel-by-pixel in the tests):
  out_rgb   = colour_rgb (unchanged; map_d only affects alpha)
  out_alpha = round(colour_alpha * map_d / 255 * opacity)
where colour_alpha is 255 when the colour PNG has no alpha channel,
map_d is the dissolve map read as greyscale (resized to the colour
size with BOX area-averaging when the sizes differ), and opacity is
the MTL ``d`` (or ``1 - Tr``) when present, else 1.0. The output is
RGBA when any output alpha is < 255, else RGB (identical pixels to
the source when map_d is fully opaque and the colour was opaque).

Requires Pillow + numpy (the same as model_convert.py).
"""
import argparse
import hashlib
import json
import os
import re
import sys

OPT_IN = False  # set by model_convert.py --map-d-composite; default off
REPORT_NAME = "map_d_composite_report.json"


# ---------------------------------------------------------------------------
# MTL parsing (map_d / d / Tr only -- the scalars module owns the rest)
# ---------------------------------------------------------------------------
def _floats(vals, n):
    try:
        out = [float(v) for v in vals[:n]]
    except ValueError:
        return None
    return out if len(out) == n and all(v == v for v in out) else None


def parse_mtl_lines(lines):
    """MTL text lines -> {material name: {"alpha_map": str, "opacity": float}}.

    Only ``map_d``, ``d`` and ``Tr`` are read. ``map_d`` may carry MTL
    options before the file name (e.g. ``-bm 0.5 file.png``); the last
    token is taken as the file name, matching how the repo's other MTL
    readers take the trailing token.
    """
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
        elif k == "map_d" and v:
            out[cur]["alpha_map"] = v[-1].strip()
        elif k == "d" and v:
            vals = _floats(v, 1)
            if vals is not None:
                out[cur]["opacity"] = max(0.0, min(1.0, vals[0]))
        elif k == "tr" and v:
            vals = _floats(v, 1)
            if vals is not None:
                out[cur]["opacity"] = max(0.0, min(1.0, 1.0 - vals[0]))
    return {name: d for name, d in out.items() if d}


def parse_mtl_file(path):
    """-> {material name: {"alpha_map", "opacity"}}; {} when missing."""
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return parse_mtl_lines(f.readlines())


def map_d_from_scalars(scalars):
    """Manifest ``"scalars"`` dict (visual_bundle scalars patch) ->
    (alpha_map or None, opacity or None)."""
    if not isinstance(scalars, dict):
        return None, None
    return scalars.get("alpha_map"), scalars.get("opacity")


def map_d_for_material(mat, bundle_dir=None, room=None):
    """Best-effort (alpha_map, opacity) for one manifest material dict.

    Prefers ``mat["scalars"]`` (visual_bundle scalars patch); falls back
    to parsing the room's ``.mtl`` when bundle_dir + room are given.
    Returns (None, None) when nothing is found.
    """
    alpha_map, opacity = map_d_from_scalars(mat.get("scalars") if isinstance(mat, dict) else None)
    if alpha_map:
        return alpha_map, opacity
    if bundle_dir and room is not None:
        rid = room.get("room") if isinstance(room, dict) else room
        mtl_rel = None
        if isinstance(room, dict):
            mtl_rel = ((room.get("mesh") or {}).get("mtl")
                       or "rooms/%s/%s.mtl" % (rid, rid))
        else:
            mtl_rel = "rooms/%s/%s.mtl" % (rid, rid)
        parsed = parse_mtl_file(os.path.join(bundle_dir, mtl_rel))
        name = mat.get("name") if isinstance(mat, dict) else None
        entry = parsed.get(name) or {}
        return entry.get("alpha_map"), entry.get("opacity")
    if isinstance(mat, dict):
        return mat.get("map_d"), mat.get("opacity")
    return None, None


# ---------------------------------------------------------------------------
# Compositing
# ---------------------------------------------------------------------------
def dissolved_filename(colour_png_name, material_name, alpha_map, opacity):
    """<colour base>_<hash6>_dissolved.png. The hash (material + map_d +
    opacity) keeps two materials that share one colour map from
    overwriting each other's dissolved file -- the same convention as
    material_scalars' solid-colour names."""
    base = os.path.splitext(os.path.basename(colour_png_name or "mat"))[0]
    base = base[:-4] if base.endswith("_col") else base
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", base)[:48] or "mat"
    key = hashlib.blake2s(json.dumps([material_name, alpha_map,
                                      opacity]).encode("utf-8"),
                          digest_size=6).hexdigest()
    return "%s_%s_dissolved.png" % (base, key)


def composite_map_d(colour_path, map_d_path, out_path, opacity=None):
    """Composite map_d onto a converted colour PNG -> new file.

    Never overwrites the source: raises ValueError when out_path
    resolves to colour_path. Returns a report dict with the paths,
    sizes, map_d stats and output alpha stats.
    """
    from PIL import Image
    import numpy as np

    if not os.path.isfile(colour_path):
        raise SystemExit("colour PNG not found: %s" % colour_path)
    if not os.path.isfile(map_d_path):
        raise SystemExit("map_d file not found: %s" % map_d_path)
    if os.path.realpath(out_path) == os.path.realpath(colour_path):
        raise ValueError("refusing to overwrite the source colour PNG in place: %s" % out_path)
    op = 1.0 if opacity is None else max(0.0, min(1.0, float(opacity)))
    with Image.open(colour_path) as im:
        colour = im.convert("RGBA")
        size = colour.size
        rgb = np.asarray(colour.convert("RGB")).astype(np.float64)
        colour_alpha = np.asarray(colour)[:, :, 3].astype(np.float64)
        colour_had_alpha = bool(im.mode in ("RGBA", "LA", "PA")
                                and np.asarray(colour)[:, :, 3].min() < 250)
    with Image.open(map_d_path) as dm:
        # MTL map_d is a greyscale dissolve map; an RGB file is read as
        # luma (Pillow "L" conversion), which is documented, not silent.
        dmap = dm.convert("L")
        resized = dmap.size != size
        if resized:
            dmap = dmap.resize(size, Image.BOX)
        d = np.asarray(dmap).astype(np.float64)
    out_a = np.rint(colour_alpha * d / 255.0 * op).astype(np.uint8)
    alpha_present = bool(out_a.min() < 255)
    if alpha_present:
        out = Image.fromarray(
            np.dstack([rgb.astype(np.uint8), out_a]), "RGBA")
    else:
        out = Image.fromarray(rgb.astype(np.uint8), "RGB")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    out.save(out_path)
    with open(out_path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    return {"colour_png": os.path.basename(colour_path),
            "map_d": os.path.basename(map_d_path),
            "output_png": os.path.basename(out_path),
            "size": list(size), "opacity_applied": op,
            "colour_had_alpha": colour_had_alpha,
            "map_d_resized": resized,
            "map_d_mean": round(float(d.mean()), 2),
            "map_d_min": int(d.min()), "map_d_max": int(d.max()),
            "out_alpha_min": int(out_a.min()), "out_alpha_max": int(out_a.max()),
            "out_alpha_mean": round(float(out_a.mean()), 2),
            "alpha_present": alpha_present, "sha256": sha}


# ---------------------------------------------------------------------------
# material.json rows
# ---------------------------------------------------------------------------
def apply_to_row(row, alpha_map, opacity, tex_src_dir, tex_out,
                 bw_models_dir, composite=False, dry_run=False):
    """Annotate (and, only when composite=True, composite) one
    material.json row, in place. Returns (notes, status, report|None).

    tex_src_dir is the visual bundle's textures/ (where map_d lives);
    tex_out is bw_models/textures/ (where the converted colour PNG and
    any new dissolved PNG live); bw_models_dir resolves the relative
    textures.colour.png path.
    """
    notes = []
    tex = row.get("textures") or {}
    colour = tex.get("colour") or {}
    if not alpha_map:
        return notes, "no-map_d", None
    if not colour or not colour.get("png"):
        notes.append("map_d %s recorded but material has no textured colour PNG; "
                     "nothing to composite into" % alpha_map)
        row["map_d"] = {"file": alpha_map, "present": None,
                        "composited": False,
                        "note": "no textured colour PNG (solid-colour materials "
                                "are handled by material_scalars, not here)"}
        return notes, "no-colour-texture", None
    if colour.get("source") == "scalar Kd (no colour map)":
        notes.append("map_d %s recorded; colour PNG is a scalar solid "
                     "colour, already handled by material_scalars" % alpha_map)
        row["map_d"] = {"file": alpha_map, "present": None,
                        "composited": False,
                        "note": "solid-colour PNG from material_scalars; "
                                "map_d already applied there when present"}
        return notes, "solid-colour", None
    map_d_path = os.path.join(tex_src_dir, alpha_map) if tex_src_dir else None
    present = bool(map_d_path and os.path.isfile(map_d_path))
    colour_abs = os.path.join(bw_models_dir, colour["png"]) \
        if not os.path.isabs(colour["png"]) else colour["png"]
    entry = {"file": alpha_map, "present": present, "composited": False}
    if opacity is not None:
        entry["opacity"] = round(float(opacity), 3)
    if not present:
        notes.append("map_d %s not found in bundle textures; recorded only" % alpha_map)
        row["map_d"] = entry
        return notes, "map_d-missing-file", None
    if not composite:
        notes.append("map_d %s recorded, not composited (opt-in: "
                     "map_d_composite.py composite, or convert --map-d-composite)"
                     % alpha_map)
        row["map_d"] = entry
        return notes, "annotated-only", None
    out_name = dissolved_filename(colour["png"], row.get("name"), alpha_map, opacity)
    out_path = os.path.join(tex_out, out_name)
    existing = tex.get("colour_dissolved") or {}
    if existing.get("png") == "textures/" + out_name and os.path.isfile(out_path):
        entry["composited"] = True
        entry["output"] = existing["png"]
        entry["sha256"] = existing.get("sha256")
        row["map_d"] = entry
        notes.append("dissolved PNG already present (%s); re-run is a no-op" % out_name)
        return notes, "already-composited", None
    if dry_run:
        entry["output"] = "textures/" + out_name
        entry["note"] = "dry-run: dissolved PNG not written"
        row.setdefault("map_d", entry)
        notes.append("dry-run: would write %s" % out_name)
        return notes, "dry-run", None
    rep = composite_map_d(colour_abs, map_d_path, out_path, opacity)
    tex["colour_dissolved"] = {"png": "textures/" + out_name,
                               "size": rep["size"], "srgb": True,
                               "alpha": rep["alpha_present"],
                               "semantic": "0x47 albedo (map_d composited)",
                               "source": "map_d %s composited over %s"
                                         % (alpha_map, rep["colour_png"]),
                               "map_d": alpha_map,
                               "colour_png": rep["colour_png"],
                               "opacity_applied": rep["opacity_applied"],
                               "sha256": rep["sha256"]}
    entry.update({"composited": True, "output": "textures/" + out_name,
                  "sha256": rep["sha256"],
                  "out_alpha_min": rep["out_alpha_min"],
                  "out_alpha_max": rep["out_alpha_max"],
                  "out_alpha_mean": rep["out_alpha_mean"],
                  "map_d_mean": rep["map_d_mean"],
                  "map_d_resized": rep["map_d_resized"]})
    row["map_d"] = entry
    if rep["alpha_present"] and row.get("alpha") == "opaque":
        row["alpha"] = "blend"
    if rep["alpha_present"]:
        row["alpha_mode"] = "blend"
    notes.append("map_d %s composited -> %s (out alpha %d-%d, mean %.1f%s)"
                 % (alpha_map, out_name, rep["out_alpha_min"],
                    rep["out_alpha_max"], rep["out_alpha_mean"],
                    "; map_d resized to colour size" if rep["map_d_resized"] else ""))
    return notes, "composited", rep


def maybe_composite(row, mat, tex_src_dir, tex_out, bundle_dir=None, room=None):
    """Convert-time hook for model_convert.py convert_room (item #10).

    Always records map_d when one is found; composites only when the
    module-level OPT_IN flag is set (model_convert --map-d-composite).
    Never raises on a missing file -- the note carries the miss, so a
    convert never breaks on map_d work. Returns the note list.
    """
    bw_models_dir = os.path.dirname(os.path.abspath(tex_out))
    alpha_map, opacity = map_d_for_material(mat, bundle_dir, room)
    if not alpha_map:
        return []
    try:
        notes, _status, _rep = apply_to_row(
            row, alpha_map, opacity, tex_src_dir, tex_out, bw_models_dir,
            composite=OPT_IN)
    except Exception as e:  # noqa: BLE001 - never break a convert
        return ["map_d %s skipped (%s)" % (alpha_map, e)]
    return notes


# ---------------------------------------------------------------------------
# Bundle post-processing
# ---------------------------------------------------------------------------
def process_bundle(bw_models_dir, bundle_dir=None, composite=False, dry_run=False):
    """Annotate (and, only when composite=True, composite) every
    material.json under bw_models_dir. Returns a report dict; writes
    map_d_composite_report.json next to index.json (unless dry_run)."""
    index_path = os.path.join(bw_models_dir, "index.json")
    if not os.path.isfile(index_path):
        raise SystemExit("no index.json in %s" % bw_models_dir)
    with open(index_path, encoding="utf-8") as f:
        index = json.load(f)
    tex_out = os.path.join(bw_models_dir, "textures")
    tex_src = os.path.join(bundle_dir, "textures") if bundle_dir else None
    report = {"bundle": bw_models_dir, "models": 0, "materials": 0,
              "with_map_d": 0, "composited": 0, "annotated_only": 0,
              "notes": [], "per_material": []}
    for mrow in index.get("models") or []:
        room = mrow.get("room")
        mdir = os.path.join(bw_models_dir, room)
        mat_path = os.path.join(mdir, "material.json")
        if not os.path.isfile(mat_path):
            continue
        report["models"] += 1
        with open(mat_path, encoding="utf-8") as f:
            mat = json.load(f)
        changed = False
        for row in mat.get("materials") or []:
            report["materials"] += 1
            alpha_map, opacity = None, None
            sc = row.get("scalars") or {}
            if sc:
                alpha_map, opacity = map_d_from_scalars(sc)
            if not alpha_map and bundle_dir:
                _a, _o = map_d_for_material(
                    {"name": row.get("name"), "scalars": sc},
                    bundle_dir, {"room": room})
                alpha_map, opacity = _a, _o
            if not alpha_map:
                report["per_material"].append(
                    {"model": mrow.get("model"), "material": row.get("name"),
                     "status": "no-map_d"})
                continue
            report["with_map_d"] += 1
            notes, status, _rep = apply_to_row(
                row, alpha_map, opacity, tex_src, tex_out, bw_models_dir,
                composite=composite, dry_run=dry_run)
            if status == "composited":
                report["composited"] += 1
            elif status == "annotated-only":
                report["annotated_only"] += 1
            report["notes"].extend(notes)
            report["per_material"].append(
                {"model": mrow.get("model"), "material": row.get("name"),
                 "status": status, "map_d": alpha_map})
            changed = True
        if changed and not dry_run:
            with open(mat_path, "w", encoding="utf-8") as f:
                json.dump(mat, f, indent=1)
    if not dry_run:
        with open(os.path.join(bw_models_dir, REPORT_NAME), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["annotate", "composite"],
                    help="annotate: record map_d only (default, writes no new "
                         "texture). composite: OPT-IN, write a NEW "
                         "*_dissolved.png per textured material with a map_d; "
                         "the source colour PNG is never overwritten.")
    ap.add_argument("bw_models")
    ap.add_argument("--bundle", required=True,
                    help="visual bundle dir (for the room .mtl files and the "
                         "map_d source files in its textures/)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    report = process_bundle(a.bw_models, a.bundle,
                            composite=(a.cmd == "composite"),
                            dry_run=a.dry_run)
    if a.json:
        print(json.dumps(report, indent=1))
    else:
        print("map_d: %d models, %d materials, %d with map_d, %d composited, "
              "%d annotated-only" % (report["models"], report["materials"],
                                     report["with_map_d"], report["composited"],
                                     report["annotated_only"]))
        for n in report["notes"]:
            print("  " + n)
    if a.cmd == "composite":
        return 0 if report["composited"] or report["with_map_d"] else 1
    return 0 if report["with_map_d"] else 1


if __name__ == "__main__":
    sys.exit(main())
