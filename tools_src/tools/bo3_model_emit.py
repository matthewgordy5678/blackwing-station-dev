r"""bo3_model_emit.py - emit BO3 Mod Tools inputs from bw_models bundles.

Input : a ``bw_models`` bundle as written by model_convert.py (dev repo HEAD
        4f62359): ``index.json`` (format ``bw_model_index`` v1), per-model
        ``mesh.json`` (``bw_model`` v1), ``material.json`` (``bw_material`` v1),
        ``collision.json`` (``bw_collision`` v1), ``lod<N>.bin`` (48 bytes/vert:
        position f32x3 + normal f32x3 + tangent f32x4 + uv0 f32x2), ``textures/``.
Output: under ``--out`` (default ``<bundle>/bo3_emit``):
        - ``bw_materials.gdt``   GDT material + image entries (CONFIRMED fields only)
        - ``xmodel_refs.txt``    xmodel REFERENCE list (names + LOD stats only)
        - ``images.csv``         image alias list (image name -> baseImage path)
        - ``sound_aliases.csv``  sound alias list (header only: bw_models carry no sounds)
        - ``emit_report.json``   machine-readable manifest incl. unproven slots
        - ``emit_report.md``     human-readable summary

Grounding - HARD rule, do not weaken it
----------------------------------------
Every emitted field is grounded in bo3_gdt_textures.py (repo HEAD 4f62359),
whose FIELD regex confirms exactly two GDT field names:

    "colorMap"  on ("material.gdf") entries
    "baseImage" on ("image.gdf") entries

No other GDT field name is confirmed anywhere in the repo. In particular
``normalMap`` / ``specularMap`` / ``emissive`` (or any spelling of them) are
UNPROVEN: they are NEVER emitted, never guessed. A bw_models material carries
a packed NOG texture (normal XY + occlusion + gloss) and possibly extra slots
(emissive / detail / thermal / specular / roughness, carried by
model_convert_fix); every such slot is reported in the emit report as
MISSING / UNPROVEN, with its source texture named, and the GDT file carries
a comment saying the slot was deliberately left out.

Refusal (non-zero exit, named error) - never emit a guess
---------------------------------------------------------
The emitter REFUSES instead of emitting something unproven or incomplete:

    MISSING_INPUT   bw_models dir / index.json / a per-model file is absent
    BAD_INDEX       index.json is not bw_model_index v1
    BAD_MODEL       mesh.json / material.json is not the expected format/version
    MISSING_TEXTURE a material's colour texture file is absent from textures/
    MISSING_COLOUR  a material has no colour texture at all, so no colorMap
                    can be emitted (model_convert.py can produce such
                    materials: "no colour map (stock BO3 material...)").
                    Opt-in override: --allow-untextured emits the entry with
                    colorMap omitted and marks it UNTEXTURED; it never
                    invents a texture name.
    CORRUPT_LOD     lod0.bin is smaller than verts*48 bytes from mesh.json
    OUTPUT_EXISTS   --write target files already exist and --overwrite was
                    not passed
    UNPROVEN_SLOT   (only with --strict) a material has data for a slot whose
                    BO3 GDT field name is unproven (NOG, extra_slots)

Exit codes: 0 ok (note: a run that emitted colorMap-only entries while
unproven slots exist still exits 0, but the report status is
"PARTIAL-UNPROVEN-SLOTS" and says so loudly); 2 refusal (named error above).

--dry-run (default) prints the plan and writes NOTHING. --write writes the
files. Existing output is never overwritten without --overwrite.

What this does NOT do
---------------------
* It does NOT write .xmodel files. No xmodel file layout is proven in the
  repo; the reference list tells the Mod Tools operator which models to
  export (from the .cast files / source OBJs) and what LODs exist. The
  actual xmodel asset must come from the BO3 Mod Tools exporter.
* It does NOT write Radiant .map/.prefab files, GSC/CSC, or a zone file:
  all unproven, all proposed-not-verified (see README.md).
* It does NOT touch BO7, Kronos, or any game binary. Offline only.

Stdlib only, Python 3.12.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import struct
import sys

# ---------------------------------------------------------------------------
# Grounding: the ONLY GDT field names the repo proves.
# Source: tools_src/tools/bo3_gdt_textures.py @ 4f62359, FIELD regex:
#   FIELD = re.compile(r'^"(colorMap|baseImage)"\s+"((?:\\.|[^"\\])*)"', re.I)
#   HEADER = re.compile(r'^"([^"]+)"\s*\(\s*"(material|image)\.gdf"\s*\)\s*\{?$', re.I)
# colorMap is only meaningful on a material entry; baseImage only on an image
# entry. Everything else is unproven - see UNPROVEN_SLOTS.
# ---------------------------------------------------------------------------
CONFIRMED_GDT_FIELDS = {
    "material": ("colorMap",),
    "image": ("baseImage",),
}
CONFIRMED_GDT_HEADER = '"{name}" ("{kind}.gdf") {{'

# Slots a bw_models material can carry whose BO3 GDT field name is UNPROVEN.
# Keys are the bw_models-side slot names (from model_convert.py /
# model_convert_fix.py); values explain what the source data is.
UNPROVEN_SLOTS = {
    "nog_normal": "packed NOG texture: normal X in A, normal Y in G (model_convert.py L824-860)",
    "nog_occlusion": "packed NOG texture: occlusion in B",
    "nog_gloss": "packed NOG texture: gloss in R",
    "extra_slots": "model_convert_fix extra slots (emissive/detail/thermal/specular/roughness)",
}

VERTEX_BYTES = 48  # position 12 + normal 12 + tangent 16 + uv0 8 (model_convert.py)

INDEX_FORMAT = "bw_model_index"
INDEX_VERSION = 1
MESH_FORMAT = "bw_model"
MESH_VERSION = 1
MATERIAL_FORMAT = "bw_material"
MATERIAL_VERSION = 1
COLLISION_FORMAT = "bw_collision"
COLLISION_VERSION = 1

EXIT_OK = 0
EXIT_REFUSAL = 2

# ---------------------------------------------------------------------------
# Errors: every refusal carries a stable machine-readable name.
# ---------------------------------------------------------------------------


class EmitRefusal(Exception):
    """A named refusal: the emitter will not emit a guess. ``code`` is the name."""

    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


def _refuse(code, message):
    raise EmitRefusal(code, message)


# ---------------------------------------------------------------------------
# Input loading + validation (refuse on anything missing or malformed).
# ---------------------------------------------------------------------------


def _load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        _refuse("MISSING_INPUT", "%s not found: %s" % (what, path))
    except (OSError, json.JSONDecodeError) as exc:
        _refuse("MISSING_INPUT", "cannot read %s %s: %s" % (what, path, exc))


def _bundle_path(bundle_dir, relative, what):
    """Resolve a bundle-relative path and refuse absolute or escaping paths.

    Bundle manifests are converter input and may be malformed. Resolve links
    before checking containment so a symlink/junction cannot point the emitter
    outside the bundle either.
    """
    if (not isinstance(relative, str) or not relative or "\0" in relative
            or os.path.isabs(relative) or os.path.splitdrive(relative)[0]):
        _refuse("PATH_ESCAPE", "%s must be a safe bundle-relative path: %r" % (what, relative))
    root = os.path.realpath(os.path.abspath(bundle_dir))
    try:
        target = os.path.realpath(os.path.join(root, relative))
        common = os.path.commonpath((root, target))
    except (OSError, ValueError):
        _refuse("PATH_ESCAPE", "%s cannot be resolved inside the bundle: %r" % (what, relative))
    if os.path.normcase(common) != os.path.normcase(root):
        _refuse("PATH_ESCAPE", "%s escapes the bundle: %r" % (what, relative))
    return target


def load_bundle(bundle_dir, only_models=None):
    """Load and validate a bw_models bundle. Returns (index, models).

    models: list of dicts with keys model/room/dir/mesh/material/collision/
    lods/textures. Refuses (EmitRefusal) on any missing or malformed input.
    """
    bundle_dir = os.path.abspath(bundle_dir)
    if not os.path.isdir(bundle_dir):
        _refuse("MISSING_INPUT", "bw_models directory not found: %s" % bundle_dir)
    index_path = os.path.join(bundle_dir, "index.json")
    index = _load_json(index_path, "bw_models index.json")
    if not isinstance(index, dict):
        _refuse("BAD_INDEX", "index.json must contain a JSON object")
    if index.get("format") != INDEX_FORMAT or index.get("version") != INDEX_VERSION:
        _refuse(
            "BAD_INDEX",
            "index.json is not %s v%d (got format=%r version=%r); "
            "re-run model_convert.py or point at a real bw_models bundle"
            % (INDEX_FORMAT, INDEX_VERSION, index.get("format"), index.get("version")),
        )
    rows = index.get("models")
    if not isinstance(rows, list) or not rows:
        _refuse("BAD_INDEX", "index.json has no 'models' list (empty bundle?)")

    models = []
    for row in rows:
        if not isinstance(row, dict):
            _refuse("BAD_INDEX", "index model rows must be objects: %r" % (row,))
        name = row.get("model")
        room = row.get("room")
        if not isinstance(name, str) or not name or not isinstance(room, str) or not room:
            _refuse("BAD_INDEX", "index model row missing 'model'/'room': %r" % (row,))
        if any(ch in name or ch in room for ch in ('"', "\n", "\r")):
            _refuse("BAD_INDEX", "index model/room names contain unsafe text: %r" % (row,))
        if only_models and room not in only_models and name not in only_models:
            continue
        mdir = _bundle_path(bundle_dir, room, "model directory for %s" % name)
        if not os.path.isdir(mdir):
            _refuse("MISSING_INPUT", "model directory not found: %s" % mdir)
        mesh = _load_json(os.path.join(mdir, "mesh.json"), "mesh.json for %s" % name)
        if not isinstance(mesh, dict):
            _refuse("BAD_MODEL", "%s mesh.json must contain a JSON object" % name)
        if mesh.get("format") != MESH_FORMAT or mesh.get("version") != MESH_VERSION:
            _refuse(
                "BAD_MODEL",
                "%s mesh.json is not %s v%d (got format=%r version=%r)"
                % (name, MESH_FORMAT, MESH_VERSION, mesh.get("format"), mesh.get("version")),
            )
        mat = _load_json(os.path.join(mdir, "material.json"), "material.json for %s" % name)
        if not isinstance(mat, dict):
            _refuse("BAD_MODEL", "%s material.json must contain a JSON object" % name)
        if mat.get("format") != MATERIAL_FORMAT or mat.get("version") != MATERIAL_VERSION:
            _refuse(
                "BAD_MODEL",
                "%s material.json is not %s v%d (got format=%r version=%r)"
                % (name, MATERIAL_FORMAT, MATERIAL_VERSION, mat.get("format"), mat.get("version")),
            )
        collision = None
        cpath = os.path.join(mdir, "collision.json")
        if os.path.isfile(cpath):
            collision = _load_json(cpath, "collision.json for %s" % name)
            if not isinstance(collision, dict):
                _refuse("BAD_MODEL", "%s collision.json must contain a JSON object" % name)
            if collision.get("format") != COLLISION_FORMAT or collision.get("version") != COLLISION_VERSION:
                _refuse(
                    "BAD_MODEL",
                    "%s collision.json is not %s v%d (got format=%r version=%r)"
                    % (name, COLLISION_FORMAT, COLLISION_VERSION,
                       collision.get("format"), collision.get("version")),
                )
        lods = mesh.get("lods") or []
        if not isinstance(lods, list) or not lods or any(not isinstance(lod, dict) for lod in lods):
            _refuse("BAD_MODEL", "%s mesh.json has no LODs" % name)
        lod0 = lods[0]
        # lod0.bin must hold at least verts*48 bytes of vertex data.
        lod0_path = _bundle_path(mdir, lod0.get("buffer", "lod0.bin"),
                                 "LOD0 buffer for %s" % name)
        if not os.path.isfile(lod0_path):
            _refuse("MISSING_INPUT", "LOD0 buffer not found: %s" % lod0_path)
        nverts = lod0.get("verts", 0)
        if isinstance(nverts, bool) or not isinstance(nverts, int) or nverts < 0:
            _refuse("BAD_MODEL", "%s LOD0 verts must be a non-negative integer" % name)
        size = os.path.getsize(lod0_path)
        if size < nverts * VERTEX_BYTES:
            _refuse(
                "CORRUPT_LOD",
                "%s lod0.bin is %d bytes but mesh.json LOD0 needs >= %d "
                "(%d verts x %d bytes/vert); bundle is corrupt or truncated"
                % (name, size, nverts * VERTEX_BYTES, nverts, VERTEX_BYTES),
            )
        models.append(
            {
                "model": name,
                "room": room,
                "dir": mdir,
                "mesh": mesh,
                "material": mat,
                "collision": collision,
                "lods": lods,
                "index_row": row,
            }
        )
    if only_models and not models:
        _refuse(
            "MISSING_INPUT",
            "no models matched --models %s in %s" % (sorted(only_models), bundle_dir),
        )
    return index, models


def _texture_relpath(tex_entry):
    """Bundle-relative path of a texture entry's PNG (or DDS), or None."""
    if not isinstance(tex_entry, dict):
        return None
    return tex_entry.get("png") or tex_entry.get("dds")


def _gdt_safe(name):
    """GDT names must not contain quotes or newlines; refuse anything odd."""
    if not isinstance(name, str) or not name or '"' in name or "\n" in name or "\r" in name:
        _refuse("BAD_MODEL", "unsafe GDT name (empty, or contains quote/newline): %r" % (name,))
    return name


# ---------------------------------------------------------------------------
# Emission (pure: bundle data in, file contents out; no guessing).
# ---------------------------------------------------------------------------


def plan_emit(bundle_dir, only_models=None, allow_untextured=False, strict=False):
    """Validate the bundle and build every output in memory.

    Returns (report, files) where files maps filename -> text content.
    Refuses (EmitRefusal) on missing input / missing colour / (with --strict)
    unproven slots. Unproven slots are otherwise REPORTED, never emitted.
    """
    _index, models = load_bundle(bundle_dir, only_models=only_models)

    gdt_lines = [
        "// bw_materials.gdt - emitted by bo3_model_emit.py from a bw_models bundle",
        "// GROUNDING: the only GDT field names used here are the ones",
        "// bo3_gdt_textures.py (repo HEAD 4f62359) confirms:",
        '//   "colorMap"  on ("material.gdf") entries',
        '//   "baseImage" on ("image.gdf") entries',
        "// Normal / occlusion / gloss / emissive / specular slots are DELIBERATELY",
        "// NOT emitted: no GDT field name for them is proven in the repo.",
        "// See emit_report.json 'unproven_slots' for the full list per material.",
        "",
    ]
    image_rows = []  # (image_name, base_image, width, height, srgb, model, material)
    xmodel_lines = [
        "# xmodel_refs.txt - REFERENCE LIST ONLY (proposed-not-verified)",
        "# No .xmodel file layout is proven in the repo, so this emitter does",
        "# NOT write .xmodel files. Use this list in the BO3 Mod Tools exporter",
        "# (Maya/Blender plugin): one xmodel per bw_models model, LODs as listed.",
        "# Format per line: xmodel <name> ; lod0 <tris> tris / <verts> verts /",
        "#   <surfaces> surfaces ; source <room>/lod<N>.bin ; collision boxes <n>",
        "",
    ]
    report_models = []
    unproven_total = []
    emitted_materials = 0

    for m in models:
        mesh = m["mesh"]
        lod0 = m["lods"][0]
        collision = m["collision"] or {}
        xmodel_lines.append(
            "xmodel %s ; lod0 %d tris / %d verts / %d surfaces ; source %s/lod0.bin ; "
            "lods %s ; collision boxes %s"
            % (
                m["model"],
                lod0.get("tris"),
                lod0.get("verts"),
                len(lod0.get("surfaces") or []),
                m["room"],
                ",".join("lod%d:%d" % (r.get("lod"), r.get("tris")) for r in m["lods"]),
                collision.get("boxes", "unknown (no collision.json)"),
            )
        )
        model_report = {
            "model": m["model"],
            "room": m["room"],
            "lod0_tris": lod0.get("tris"),
            "lod0_verts": lod0.get("verts"),
            "surfaces": len(lod0.get("surfaces") or []),
            "lods": len(m["lods"]),
            "collision_boxes": collision.get("boxes"),
            "materials": [],
        }
        materials = m["material"].get("materials") or []
        if not isinstance(materials, list):
            _refuse("BAD_MODEL", "%s material.json 'materials' must be a list" % m["model"])
        for mat in materials:
            if not isinstance(mat, dict):
                _refuse("BAD_MODEL", "%s material rows must be objects: %r" % (m["model"], mat))
            mname = mat.get("name")
            if not mname:
                _refuse("BAD_MODEL", "%s material row has no 'name': %r" % (m["model"], mat))
            textures = mat.get("textures") or {}
            if not isinstance(textures, dict):
                _refuse("BAD_MODEL", "%s material %r 'textures' must be an object" % (m["model"], mname))
            colour = textures.get("colour")
            nog = textures.get("nog")
            extra = mat.get("extra_slots") or {}
            if (not isinstance(extra, dict)
                    or any(not isinstance(slot_name, str) for slot_name in extra)):
                _refuse("BAD_MODEL", "%s material %r 'extra_slots' must be an object with string keys"
                        % (m["model"], mname))

            # --- unproven slots present in the source data: report, never emit.
            unproven = []
            if nog:
                unproven.extend(["nog_normal", "nog_occlusion", "nog_gloss"])
            if extra:
                unproven.append("extra_slots")
            if unproven and strict:
                _refuse(
                    "UNPROVEN_SLOT",
                    "%s material %r carries data for unproven BO3 GDT slot(s) %s "
                    "(--strict: refusing rather than emitting a colorMap-only "
                    "entry). Re-run without --strict to emit colorMap-only and "
                    "have the slots listed as missing in the report."
                    % (m["model"], mname, ", ".join(sorted(set(unproven)))),
                )
            for slot in sorted(set(unproven)):
                unproven_total.append(
                    {"model": m["model"], "material": mname, "slot": slot,
                     "detail": UNPROVEN_SLOTS[slot],
                     "source_texture": _texture_relpath(nog) if slot.startswith("nog") else None,
                     "extra_slot_names": sorted(extra) if slot == "extra_slots" else None}
                )

            # --- colour: required for the one confirmed material field.
            colour_rel = _texture_relpath(colour)
            colour_name = None
            if colour_rel:
                _gdt_safe(colour_rel)
                cpath = _bundle_path(bundle_dir, colour_rel,
                                     "%s material %r colour texture" % (m["model"], mname))
                if not os.path.isfile(cpath):
                    _refuse(
                        "MISSING_TEXTURE",
                        "%s material %r colour texture file missing: %s"
                        % (m["model"], mname, cpath),
                    )
                colour_name = os.path.splitext(os.path.basename(colour_rel))[0]
                colour_size = colour.get("size") or [None, None]
                if not isinstance(colour_size, (list, tuple)) or len(colour_size) != 2:
                    _refuse("BAD_MODEL", "%s material %r colour texture size must have two values"
                            % (m["model"], mname))
            else:
                if not allow_untextured:
                    _refuse(
                        "MISSING_COLOUR",
                        "%s material %r has no colour texture, so no colorMap "
                        "can be emitted (model_convert.py: 'no colour map'). "
                        "Refusing rather than inventing a texture name. "
                        "Re-run with --allow-untextured to emit the entry "
                        "with colorMap omitted and marked UNTEXTURED."
                        % (m["model"], mname),
                    )

            gdt_name = _gdt_safe("bw_%s" % mname)
            image_name = _gdt_safe("bw_%s_col" % mname) if colour_name else None
            # Material entry: only the confirmed colorMap field, plus comments.
            gdt_lines.append(CONFIRMED_GDT_HEADER.format(name=gdt_name, kind="material"))
            if colour_name:
                gdt_lines.append('    "colorMap" "%s"' % _gdt_safe(image_name))
                image_rows.append(
                    (image_name, colour_rel,
                     colour_size[0],
                     colour_size[1],
                     colour.get("srgb"), m["model"], mname)
                )
            else:
                gdt_lines.append("    // UNTEXTURED: no colour texture in bw_models; "
                                 "colorMap deliberately omitted, not guessed.")
            if unproven:
                gdt_lines.append(
                    "    // UNPROVEN SLOTS NOT EMITTED: %s "
                    "(no GDT field name proven in the repo; see emit_report.json)"
                    % ", ".join(sorted(set(unproven)))
                )
            gdt_lines.append("}")
            # Image entry: only the confirmed baseImage field.
            if colour_name:
                gdt_lines.append(CONFIRMED_GDT_HEADER.format(name=image_name, kind="image"))
                gdt_lines.append('    "baseImage" "%s"' % colour_rel.replace(os.sep, "/"))
                gdt_lines.append("}")
            gdt_lines.append("")
            emitted_materials += 1
            model_report["materials"].append(
                {
                    "name": mname,
                    "gdt_material": gdt_name,
                    "colorMap": image_name,
                    "colour_texture": colour_rel,
                    "alpha": mat.get("alpha"),
                    "unproven_slots": sorted(set(unproven)),
                    "untextured": colour_name is None,
                }
            )
        report_models.append(model_report)

    # --- images.csv ---
    img_buf = io.StringIO()
    w = csv.writer(img_buf)
    w.writerow(["image", "baseImage", "width", "height", "srgb", "model", "material"])
    for row in image_rows:
        w.writerow(row)

    # --- sound_aliases.csv: bw_models carry no sounds, so this is header-only.
    snd_buf = io.StringIO()
    w = csv.writer(snd_buf)
    w.writerow(["alias", "file", "model", "note"])
    # No rows: a bw_models bundle has no sound data. Emitting a fabricated
    # alias would be a guess. The Mod Tools operator adds real aliases here.

    status = "PARTIAL-UNPROVEN-SLOTS" if unproven_total else "COMPLETE"
    report = {
        "format": "bw_bo3_emit_report",
        "version": 1,
        "emitter": "bo3_model_emit.py",
        "grounding": {
            "gdt_fields_confirmed": {
                "material": list(CONFIRMED_GDT_FIELDS["material"]),
                "image": list(CONFIRMED_GDT_FIELDS["image"]),
            },
            "gdt_source": "tools_src/tools/bo3_gdt_textures.py @ repo HEAD 4f62359 "
                          "(FIELD regex: only colorMap / baseImage)",
            "bundle_format": "bw_model_index v1 (model_convert.py @ 4f62359)",
        },
        "bundle": os.path.abspath(bundle_dir),
        "status": status,
        "models_emitted": len(models),
        "materials_emitted": emitted_materials,
        "images_emitted": len(image_rows),
        "sounds_emitted": 0,
        "sounds_note": "bw_models bundles carry no sound data; sound_aliases.csv "
                       "is header-only by design. Add real aliases in Mod Tools.",
        "unproven_slots": unproven_total,
        "unproven_slots_note": (
            "Slots listed here have source data in the bw_models bundle but no "
            "proven BO3 GDT field name, so they were NOT emitted. Do not invent "
            "field names (normalMap/specularMap/emissive are guesses, not facts). "
            "To emit them, first confirm the field names from a real BO3 GDT / "
            "Mod Tools export and extend CONFIRMED_GDT_FIELDS with a repo citation."
        ),
        "xmodel_note": (
            "xmodel_refs.txt is a reference list only (proposed-not-verified). "
            "No .xmodel file layout is proven in the repo; export the real "
            "xmodels with the BO3 Mod Tools exporter from the .cast/source files."
        ),
        "models": report_models,
    }

    report_md = [
        "# BO3 model emit report",
        "",
        "Bundle: `%s`" % os.path.abspath(bundle_dir),
        "Status: **%s**" % status,
        "",
        "Models emitted: %d | Materials: %d | Images: %d | Sounds: 0 (none in bundle)"
        % (len(models), emitted_materials, len(image_rows)),
        "",
        "## Grounding",
        "",
        "Only two GDT field names are confirmed (bo3_gdt_textures.py @ 4f62359): "
        "`colorMap` (material) and `baseImage` (image). Everything else is unproven.",
        "",
    ]
    if unproven_total:
        report_md.append("## Unproven slots (reported, NOT emitted)")
        report_md.append("")
        for u in unproven_total:
            report_md.append(
                "- %s / %s: `%s` - %s" % (u["model"], u["material"], u["slot"], u["detail"])
            )
        report_md.append("")
    else:
        report_md.append("No unproven slots in this bundle.")
        report_md.append("")
    report_md.append("## Next step (PC, BO3 Mod Tools)")
    report_md.append("")
    report_md.append(
        "Build + link one emitted bundle (e.g. the Barrel) in BO3 Mod Tools; "
        "see README.md for the exact steps. A colorMap-only material is "
        "expected to link but look flat until the normal/occlusion/gloss "
        "field names are confirmed from a real BO3 GDT."
    )

    files = {
        "bw_materials.gdt": "\n".join(gdt_lines),
        "xmodel_refs.txt": "\n".join(xmodel_lines) + "\n",
        "images.csv": img_buf.getvalue(),
        "sound_aliases.csv": snd_buf.getvalue(),
        "emit_report.json": json.dumps(report, indent=1) + "\n",
        "emit_report.md": "\n".join(report_md),
    }
    return report, files


# ---------------------------------------------------------------------------
# Writing (dry-run default; --write writes; never overwrite w/o --overwrite).
# ---------------------------------------------------------------------------


def write_files(out_dir, files, overwrite=False):
    """Write the emitted files. Refuses OUTPUT_EXISTS unless --overwrite."""
    out_dir = os.path.abspath(out_dir)
    existing = [n for n in files if os.path.isfile(os.path.join(out_dir, n))]
    if existing and not overwrite:
        _refuse(
            "OUTPUT_EXISTS",
            "output file(s) already exist in %s: %s. Re-run with --overwrite "
            "to replace them, or pick a fresh --out directory."
            % (out_dir, ", ".join(sorted(existing))),
        )
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name in sorted(files):
        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(files[name])
        written.append(path)
    return written


def emit(bundle_dir, out_dir=None, models=None, dry_run=True, overwrite=False,
         allow_untextured=False, strict=False, log=print):
    """Full emit run. Returns (report, written_paths). Raises EmitRefusal."""
    out_dir = os.path.abspath(out_dir or os.path.join(bundle_dir, "bo3_emit"))
    report, files = plan_emit(bundle_dir, only_models=models,
                              allow_untextured=allow_untextured, strict=strict)
    if dry_run:
        log("dry-run: would write %d files to %s (nothing written):" % (len(files), out_dir))
        for name in sorted(files):
            log("  %s (%d bytes)" % (name, len(files[name].encode("utf-8"))))
    else:
        written = write_files(out_dir, files, overwrite=overwrite)
        for path in written:
            log("wrote %s" % path)
    log("status: %s | models %d | materials %d | images %d | unproven slots %d"
        % (report["status"], report["models_emitted"], report["materials_emitted"],
           report["images_emitted"], len(report["unproven_slots"])))
    if report["unproven_slots"]:
        log("NOTE: %d unproven slot(s) reported, none emitted - see emit_report.json"
            % len(report["unproven_slots"]))
    return report, ([] if dry_run else written)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["emit"], help="emit BO3 GDT/xmodel-ref/image lists")
    ap.add_argument("bundle", help="bw_models bundle directory (contains index.json)")
    ap.add_argument("--out", default=None,
                    help="output directory (default: <bundle>/bo3_emit)")
    ap.add_argument("--models", default=None,
                    help="comma-separated room/model names to emit (default: all)")
    ap.add_argument("--dry-run", action="store_true", default=True,
                    help="plan only, write nothing (default)")
    ap.add_argument("--write", action="store_true",
                    help="actually write the output files")
    ap.add_argument("--overwrite", action="store_true",
                    help="allow replacing existing output files")
    ap.add_argument("--allow-untextured", action="store_true",
                    help="emit materials with no colour texture with colorMap omitted "
                         "(marked UNTEXTURED); without it, such materials refuse")
    ap.add_argument("--strict", action="store_true",
                    help="refuse (UNPROVEN_SLOT) if any material carries data for "
                         "an unproven GDT slot instead of reporting it")
    a = ap.parse_args(argv)
    dry_run = not a.write
    try:
        emit(a.bundle, out_dir=a.out,
             models=set(a.models.split(",")) if a.models else None,
             dry_run=dry_run, overwrite=a.overwrite,
             allow_untextured=a.allow_untextured, strict=a.strict)
    except EmitRefusal as exc:
        print("REFUSED %s: %s" % (exc.code, exc.message), file=sys.stderr)
        return EXIT_REFUSAL
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
