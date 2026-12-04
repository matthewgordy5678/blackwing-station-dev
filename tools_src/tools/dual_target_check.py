"""dual_target_check.py - shared dual-target (bo7|bo3) validation shim.

One stdlib-only module that the three Blackwing checkers import so they can
validate a bundle for BO7 (Kronos) or BO3 (Mod Tools) without duplicating
the BO3 reference logic:

  * GDT material/image resolution - vendored from the repo's own
    ``bo3_gdt_textures.py`` (commit 4f62359): only the ``colorMap``
    (``material.gdf``) and ``baseImage`` (``image.gdf``) fields are
    confirmed, and only the folders ``texture_assets`` / ``art_assets`` /
    ``source_data`` are scanned. No other GDT field name is guessed here.
  * ``.xmodel_export`` parsing - the text format the repo's own emitter
    ``barrel_glb_to_xmodel.py`` writes (``MODEL`` / ``VERSION 6`` /
    ``NUMVERTS`` / ``NUMFACES`` / ``NUMOBJECTS`` / ``NUMMATERIALS`` /
    ``MATERIAL <i> "<name>" "Lambert" "<png>"``). Whether BO3 Mod Tools
    accept that file is NOT proven in the repo; this shim only checks
    that the file matches what the repo emitter would have written.

What is NOT checked here, on purpose (proposed-not-verified):
  * BO3 sound aliases - no BO3 sound-alias format is proven anywhere in
    the repo (``bo3_vo_pack.py`` covers BO7/Kronos ``.ogg`` aliasing
    only). Callers must report sound aliases as ``not_checked``.
  * GDT fields other than ``colorMap`` / ``baseImage`` (normal /
    specular / emissive, ...). See ``gdt_slots`` (audit item 9): a field
    map can only come from probing a real GDT tree.
  * LOD switch distances and any ``.xmodel_export`` LOD syntax - the
    repo emitter writes a single LOD; no multi-LOD xmodel format is
    proven.
  * Whether BO3 Mod Tools accept any of these files - that needs a real
    BO3 Mod Tools build on a PC.

Offline only. Never launches BO7, never touches Kronos or any game
file. Nothing here loads a model into any game.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections import defaultdict
from pathlib import Path, PureWindowsPath

TARGETS = ("bo7", "bo3")
DEFAULT_TARGET = "bo7"

# ---------------------------------------------------------------------------
# target parsing
# ---------------------------------------------------------------------------


class UnknownTargetError(ValueError):
    """Raised when --target names something other than bo7|bo3."""


def parse_target(value):
    """Return the normalised target, or raise UnknownTargetError.

    Accepts only the exact strings "bo7" and "bo3" (case-insensitive,
    surrounding whitespace stripped). Anything else is refused, never
    silently mapped to a default.
    """
    if value is None:
        return DEFAULT_TARGET
    text = str(value).strip().lower()
    if text in TARGETS:
        return text
    raise UnknownTargetError(
        "unknown target %r: expected 'bo7' or 'bo3'" % (value,))


# ---------------------------------------------------------------------------
# GDT index - vendored from repo bo3_gdt_textures.py (commit 4f62359).
# Only colorMap (material.gdf) and baseImage (image.gdf) are confirmed.
# ---------------------------------------------------------------------------

GDT_FOLDERS = ("texture_assets", "art_assets", "source_data")
GDT_HEADER = re.compile(r'^"([^"]+)"\s*\(\s*"(material|image)\.gdf"\s*\)\s*\{?$', re.I)
GDT_FIELD = re.compile(r'^"(colorMap|baseImage)"\s+"((?:\\.|[^"\\])*)"', re.I)
CONFIRMED_GDT_FIELDS = {"material": ("colorMap",), "image": ("baseImage",)}


def index_gdt(root):
    """{(kind, name): {values}} for a BO3 tools root, exactly as the repo does it.

    ``kind`` is "material" or "image", ``name`` is casefolded. Only the
    confirmed fields are read: ``colorMap`` for materials, ``baseImage``
    for images. Raises OSError naming the unreadable ``*.gdt`` file.
    """
    root = Path(root)
    values = defaultdict(set)
    for folder in GDT_FOLDERS:
        for gdt in sorted((root / folder).rglob("*.gdt")):
            active = None
            try:
                with gdt.open(encoding="utf-8-sig", errors="replace") as stream:
                    for line in stream:
                        line = line.strip()
                        match = GDT_HEADER.fullmatch(line)
                        if match:
                            active = (match[2].lower(), match[1].casefold())
                        elif line.startswith("}"):
                            active = None
                        elif active and (match := GDT_FIELD.match(line)):
                            if match[1].lower() == ("colormap" if active[0] == "material" else "baseimage"):
                                values[active].add(match[2].replace("\\", "/").replace("//", "/"))
            except OSError as exc:
                raise OSError("Could not read BO3 GDT %s: %s" % (gdt, exc)) from exc
    return values


def check_gdt_materials(root, material_names):
    """Check each material name against the GDT tree under ``root``.

    For every material the same safety rules as the repo's
    ``resolve_colours`` apply: exactly one ``colorMap`` image per
    material, exactly one ``baseImage`` source per image, the source
    path must be relative (no drive/UNC anchor, no escape from the
    root), and the file must exist and be non-empty. Anything else is
    a problem, never a guess.

    Returns {"status", "materials", "problems", "warnings"} where
    ``materials[name]`` is {"status", "image", "source", "path"} and
    status is one of: ok, missing_material, ambiguous_material,
    missing_image, ambiguous_image, missing_file, empty_file,
    absolute_path.
    """
    root = Path(root).resolve()
    try:
        entries = index_gdt(root)
    except OSError as exc:
        return {"status": "fail", "materials": {}, "problems": [str(exc)], "warnings": []}
    problems = []
    details = {}
    for name in material_names:
        key = name.casefold()
        images = entries.get(("material", key), ())
        if not images:
            details[name] = {"status": "missing_material", "image": None, "source": None, "path": None}
            problems.append("BO3 GDT: no material entry for %r (no colorMap in any *.gdt under %s)"
                            % (name, "/".join(GDT_FOLDERS)))
            continue
        if len(images) != 1:
            details[name] = {"status": "ambiguous_material", "image": None, "source": None, "path": None}
            problems.append("BO3 GDT: material %r has %d colorMap images (ambiguous, refusing to pick one)"
                            % (name, len(images)))
            continue
        image = next(iter(images))
        sources = entries.get(("image", image.casefold()), ())
        if not sources:
            details[name] = {"status": "missing_image", "image": image, "source": None, "path": None}
            problems.append("BO3 GDT: material %r colorMap %r has no image entry (no baseImage)"
                            % (name, image))
            continue
        if len(sources) != 1:
            details[name] = {"status": "ambiguous_image", "image": image, "source": None, "path": None}
            problems.append("BO3 GDT: image %r (colorMap of %r) has %d baseImage sources (ambiguous)"
                            % (image, name, len(sources)))
            continue
        relative = next(iter(sources))
        if not relative or PureWindowsPath(relative).anchor:
            details[name] = {"status": "absolute_path", "image": image, "source": relative, "path": None}
            problems.append("BO3 GDT: image %r baseImage %r is not a relative path" % (image, relative))
            continue
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            details[name] = {"status": "absolute_path", "image": image, "source": relative, "path": None}
            problems.append("BO3 GDT: image %r baseImage %r escapes the BO3 root" % (image, relative))
            continue
        if not path.is_file():
            details[name] = {"status": "missing_file", "image": image, "source": relative, "path": str(path)}
            problems.append("BO3 GDT: image %r baseImage file missing: %s" % (image, relative))
            continue
        if not path.stat().st_size:
            details[name] = {"status": "empty_file", "image": image, "source": relative, "path": str(path)}
            problems.append("BO3 GDT: image %r baseImage file is empty: %s" % (image, relative))
            continue
        details[name] = {"status": "ok", "image": image, "source": relative, "path": str(path)}
    return {"status": "fail" if problems else "pass", "materials": details,
            "problems": problems, "warnings": []}


def resolve_colour(root, material_names):
    """{material: source path} for materials that resolve cleanly.

    Same rule as repo ``resolve_colours``: a material resolves only
    when its GDT chain is unambiguous and the file exists non-empty.
    Anything else is skipped silently here; use
    :func:`check_gdt_materials` when the reason matters.
    """
    checked = check_gdt_materials(root, material_names)
    return {name: d["path"] for name, d in checked["materials"].items()
            if d["status"] == "ok"}


# ---------------------------------------------------------------------------
# .xmodel_export - the text format repo barrel_glb_to_xmodel.py writes.
# Acceptance by BO3 Mod Tools is NOT proven; this only checks the file
# matches what the repo emitter would have written.
# ---------------------------------------------------------------------------

XMODEL_VERSION = 6  # barrel_glb_to_xmodel.py writes "VERSION 6"


def parse_xmodel_export(path):
    """Parse a repo-emitter ``.xmodel_export`` file.

    Returns {"name", "version", "verts", "faces", "materials", "object"}.
    Raises ValueError naming the first structural problem. Only the
    header/object/material lines are interpreted; vertex/face bodies
    are counted, not re-decoded.
    """
    text = Path(path).read_text(encoding="ascii", errors="strict")
    lines = [ln.strip() for ln in text.splitlines()]
    # The repo emitter writes a "// <name>: ..." comment first; the first
    # meaningful line must be MODEL.
    meaningful = [ln for ln in lines if ln and not ln.startswith("//")]
    if not meaningful or meaningful[0] != "MODEL":
        raise ValueError("%s: first meaningful line is not MODEL" % path)
    version = None
    verts = faces = None
    objects = []
    materials = []
    in_materials = False
    for ln in lines:
        if ln.startswith("VERSION "):
            try:
                version = int(ln.split(None, 1)[1])
            except ValueError:
                raise ValueError("%s: bad VERSION line %r" % (path, ln)) from None
        elif ln.startswith("NUMVERTS "):
            verts = int(ln.split(None, 1)[1])
        elif ln.startswith("NUMFACES "):
            faces = int(ln.split(None, 1)[1])
        elif ln.startswith("OBJECT "):
            objects.append(ln)
        elif ln.startswith("NUMMATERIALS "):
            in_materials = True
        elif in_materials and ln.startswith("MATERIAL "):
            parts = ln.split('"')
            # MATERIAL <i> "<name>" "Lambert" "<png>"
            if len(parts) < 6:
                raise ValueError("%s: malformed MATERIAL line %r" % (path, ln))
            materials.append({"name": parts[1], "png": parts[5]})
    if version is None:
        raise ValueError("%s: no VERSION line" % path)
    if version != XMODEL_VERSION:
        raise ValueError("%s: VERSION is %d, repo emitter writes %d" % (path, version, XMODEL_VERSION))
    if verts is None or verts <= 0:
        raise ValueError("%s: NUMVERTS missing or not positive" % path)
    if faces is None or faces < 0:
        raise ValueError("%s: NUMFACES missing or negative" % path)
    if not objects:
        raise ValueError("%s: no OBJECT line" % path)
    obj_name = objects[0].split('"')[1] if '"' in objects[0] else None
    if obj_name is None:
        raise ValueError("%s: OBJECT line has no quoted name" % path)
    return {"name": obj_name, "version": version, "verts": verts, "faces": faces,
            "materials": [m["name"] for m in materials],
            "material_pngs": {m["name"]: m["png"] for m in materials},
            "object": obj_name}


def check_xmodel_export(path, expected_name, expected_materials):
    """Check one ``.xmodel_export`` against its expected model/materials.

    Returns {"status", "path", "problems", "warnings", "parsed"}.
    "status" is "pass", "fail" or "skipped" (file absent). A pass means
    the file exists, parses as repo-emitter output, names the expected
    model, and lists exactly the expected materials - nothing more
    about BO3 acceptance is claimed.
    """
    path = Path(path)
    if not path.is_file():
        return {"status": "skipped", "path": str(path),
                "problems": ["BO3 xmodel: %s not found (run the repo emitter first; "
                             "the emitter output location is not standardised in the repo)" % path],
                "warnings": [], "parsed": None}
    try:
        parsed = parse_xmodel_export(path)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return {"status": "fail", "path": str(path), "problems": ["BO3 xmodel: %s" % exc],
                "warnings": [], "parsed": None}
    problems = []
    if parsed["name"] != expected_name:
        problems.append("BO3 xmodel: OBJECT name is %r, expected %r" % (parsed["name"], expected_name))
    want = sorted(expected_materials)
    got = sorted(parsed["materials"])
    if got != want:
        problems.append("BO3 xmodel: MATERIALS are %s, expected %s" % (got, want))
    return {"status": "fail" if problems else "pass", "path": str(path),
            "problems": problems, "warnings": [], "parsed": parsed}


# ---------------------------------------------------------------------------
# Shared report helpers
# ---------------------------------------------------------------------------

BO3_NOT_CHECKED = {
    "sound_aliases": (
        "No BO3 sound-alias format is proven in the repo: bo3_vo_pack.py "
        "covers BO7/Kronos .ogg aliasing only. Proposed-not-verified: a "
        "sound-alias check cannot run until a BO3 sound-alias list format "
        "is confirmed from a real BO3 Mod Tools build."),
    "gdt_other_fields": (
        "GDT fields other than colorMap (material) and baseImage (image) "
        "are not checked: no other field name is confirmed in the repo. "
        "Probe a real GDT tree first (see gdt_slots)."),
    "xmodel_lod_syntax": (
        "No multi-LOD .xmodel_export syntax is proven: the repo emitter "
        "writes a single LOD. LOD switch distances are not checked."),
    "bo3_acceptance": (
        "Whether BO3 Mod Tools accept these files is not proven by any "
        "offline check here; it needs a real BO3 Mod Tools build on a PC."),
}


def not_checked(kind):
    """Standard proposed-not-verified wording for a check we refuse to guess."""
    return BO3_NOT_CHECKED[kind]


def _load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# Checker 1: model_bundle_check.py -- BO3 mode
# ---------------------------------------------------------------------------


def check_bundle_bo3(bw_models_dir, bo3_root, xmodel_dir=None):
    """BO3 checks for a bw_model bundle (index.json + per-model folders).

    Checked, exactly:
      * every material name in every model's material.json has a GDT
        material entry whose colorMap image has an image entry whose
        baseImage file exists and is non-empty under ``bo3_root``
        (confirmed fields only - see module docstring);
      * when ``xmodel_dir`` is given, ``<xmodel_dir>/<model>.xmodel_export``
        exists, parses as repo-emitter output, and lists exactly the
        model's material.json materials. When it is not given, the
        xmodel part is reported as skipped, never passed.

    Returns {"status", "problems", "warnings", "notes", "gdt", "xmodel"}.
    A bundle problem in the BO7 sense (missing material.json, ...) is
    not re-reported here; the BO7 check owns that.
    """
    bw_models_dir = Path(bw_models_dir)
    problems, warnings, notes = [], [], []
    xmodel_results = {}
    try:
        index = _load_json(bw_models_dir / "index.json")
        models = index.get("models") or []
    except (OSError, ValueError) as exc:
        return {"status": "fail", "problems": ["BO3: cannot read bundle index.json: %s" % exc],
                "warnings": [], "notes": [], "gdt": {"status": "fail"}, "xmodel": {}}
    material_names = []
    per_model_materials = {}
    for row in models:
        if not isinstance(row, dict):
            continue
        room = row.get("room")
        model_name = row.get("model") or room or "?"
        mat_path = bw_models_dir / str(room) / "material.json"
        try:
            mat = _load_json(mat_path)
        except (OSError, ValueError):
            continue  # BO7 check reports the unreadable material.json
        names = []
        for m in mat.get("materials") or []:
            if isinstance(m, dict) and m.get("name"):
                names.append(m["name"])
        per_model_materials[model_name] = names
        material_names.extend(names)
    material_names = sorted(set(material_names))
    if not material_names:
        notes.append("BO3: bundle declares no materials, so no GDT check applies")
        gdt = {"status": "skipped", "materials": {}, "problems": [], "warnings": []}
    else:
        gdt = check_gdt_materials(bo3_root, material_names)
        problems.extend(gdt["problems"])
    if xmodel_dir is None:
        notes.append("BO3 xmodel: skipped - no --bo3-xmodel-dir given "
                     "(emitter output location is not standardised in the repo)")
    else:
        for model_name, names in sorted(per_model_materials.items()):
            res = check_xmodel_export(Path(xmodel_dir) / ("%s.xmodel_export" % model_name),
                                      model_name, names)
            xmodel_results[model_name] = res
            problems.extend(res["problems"])
            warnings.extend(res["warnings"])
    notes.append("BO3 not checked (proposed-not-verified): sound aliases - %s"
                 % not_checked("sound_aliases"))
    notes.append("BO3 not checked (proposed-not-verified): %s" % not_checked("gdt_other_fields"))
    notes.append("BO3 not checked (proposed-not-verified): %s" % not_checked("bo3_acceptance"))
    return {"status": "fail" if problems else "pass", "problems": problems,
            "warnings": warnings, "notes": notes, "gdt": gdt, "xmodel": xmodel_results}


# ---------------------------------------------------------------------------
# Checker 2: check_model_lod_uv.py -- BO3 mode
# ---------------------------------------------------------------------------


def check_lod_uv_bo3(manifest_path, converted_dir, bo3_root=None, xmodel_dir=None):
    """BO3 checks for a converted-room folder (same input as check_model_lod_uv).

    The BO7 LOD/UV decode runs first in the caller and is not repeated
    here. Checked, exactly:
      * every room has contiguous LODs 0..n-1, n >= 1 (workbench 12-01: the
        BO7 check here accepts any LOD count since its deep-check patch, so
        this no longer insists on exactly 4);
      * the material set is identical across all LODs of a room - a BO3
        emitter writes one MATERIAL list per model, so LODs that disagree
        cannot come from one emitter run;
      * every surface material appears in the room's material.json when
        that file exists; a missing material.json is a problem (the
        emitter material list cannot be derived from the converted
        folder);
      * when ``bo3_root`` is given, the GDT chain for every material
        (confirmed fields only);
      * when ``xmodel_dir`` is given, ``<xmodel_dir>/<model>.xmodel_export``
        parses as repo-emitter output and lists exactly the room's
        materials.

    Returns {"status", "problems", "warnings", "notes", "rooms", "gdt", "xmodel"}.
    """
    converted = Path(converted_dir)
    problems, warnings, notes = [], [], []
    rooms_report = {}
    xmodel_results = {}
    try:
        manifest = _load_json(manifest_path)
        rooms = [r["room"] for r in manifest["rooms"]]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": "fail", "problems": ["BO3: cannot read manifest: %s" % exc],
                "warnings": [], "notes": [], "rooms": {}, "gdt": {"status": "fail"}, "xmodel": {}}
    all_materials = set()
    for room in rooms:
        folder = converted / room
        try:
            mesh = _load_json(folder / "mesh.json")
        except (OSError, ValueError) as exc:
            problems.append("BO3: room %s mesh.json unreadable: %s" % (room, exc))
            continue
        lods = mesh.get("lods") or []
        lod_numbers = [r.get("lod") for r in lods if isinstance(r, dict)]
        if not lod_numbers or lod_numbers != list(range(len(lod_numbers))):
            problems.append("BO3: room %s has LODs %s, expected contiguous 0..n-1 "
                            "(a BO3 emitter needs one shared material list across all LODs)"
                            % (room, lod_numbers))
            continue
        per_lod = []
        for lod in lods:
            per_lod.append(sorted({s.get("material") for s in lod.get("surfaces") or []
                                   if isinstance(s, dict) and s.get("material")}))
        if len({tuple(m) for m in per_lod}) != 1:
            problems.append("BO3: room %s material sets differ across LODs: %s"
                            % (room, per_lod))
        materials = set(per_lod[0]) if per_lod else set()
        all_materials |= materials
        mat_path = folder / "material.json"
        if not mat_path.is_file():
            problems.append("BO3: room %s has no material.json - the emitter material list "
                            "cannot be derived from the converted folder" % room)
        else:
            try:
                declared = {m.get("name") for m in _load_json(mat_path).get("materials") or []
                            if isinstance(m, dict) and m.get("name")}
            except (OSError, ValueError) as exc:
                problems.append("BO3: room %s material.json unreadable: %s" % (room, exc))
                declared = set()
            missing = sorted(materials - declared)
            if missing:
                problems.append("BO3: room %s surfaces use materials missing from material.json: %s"
                                % (room, missing))
            unused = sorted(declared - materials)
            if unused:
                warnings.append("BO3: room %s material.json declares materials no surface uses: %s"
                                % (room, unused))
        rooms_report[room] = {"lods": 4, "materials": sorted(materials),
                              "model": mesh.get("name") or room}
        if xmodel_dir is not None:
            model_name = mesh.get("name") or room
            res = check_xmodel_export(Path(xmodel_dir) / ("%s.xmodel_export" % model_name),
                                      model_name, sorted(materials))
            xmodel_results[room] = res
            problems.extend(res["problems"])
            warnings.extend(res["warnings"])
    if bo3_root is not None:
        gdt = check_gdt_materials(bo3_root, sorted(all_materials))
        problems.extend(gdt["problems"])
    else:
        gdt = {"status": "skipped", "materials": {}, "problems": [], "warnings": []}
        notes.append("BO3 GDT: skipped - no --bo3-root given")
    if xmodel_dir is None:
        notes.append("BO3 xmodel: skipped - no --bo3-xmodel-dir given")
    notes.append("BO3 not checked (proposed-not-verified): %s" % not_checked("xmodel_lod_syntax"))
    notes.append("BO3 not checked (proposed-not-verified): sound aliases - %s"
                 % not_checked("sound_aliases"))
    notes.append("BO3 not checked (proposed-not-verified): %s" % not_checked("bo3_acceptance"))
    return {"status": "fail" if problems else "pass", "problems": problems,
            "warnings": warnings, "notes": notes, "rooms": rooms_report,
            "gdt": gdt, "xmodel": xmodel_results}


# ---------------------------------------------------------------------------
# Checker 3: validate_package_manifest.py -- BO3 mode
# ---------------------------------------------------------------------------


def check_manifest_bo3(prop, glb_slots, bo3_root=None, xmodel_dir=None):
    """BO3 checks for a loader handoff (``prop``/``slots`` as returned by
    validate_package_manifest.load_prop_generic / glb_slots).

    Checked, exactly:
      * GDT chain for every GLB material slot (confirmed fields only),
        when ``bo3_root`` is given;
      * when ``xmodel_dir`` is given, ``<xmodel_dir>/<model>.xmodel_export``
        parses as repo-emitter output, names the handoff model, and lists
        exactly the GLB material slots; the emitter-written texture file
        for each slot (``<image name>`` from the GLB, or ``<slot>_c.png``
        when the GLB image has no name - the emitter's own fallback)
        must exist in the same directory;
      * sound aliases: NOT checked - see BO3_NOT_CHECKED. The result
        always carries ``sound_aliases: {"status": "not_checked"}``.

    Returns {"target", "model", "status", "problems", "warnings",
    "notes", "gdt", "xmodel", "images", "sound_aliases"}.
    """
    problems, warnings, notes = [], [], []
    model_name = prop.get("name")
    slot_names = sorted(glb_slots)
    if bo3_root is not None:
        gdt = check_gdt_materials(bo3_root, slot_names)
        problems.extend(gdt["problems"])
    else:
        gdt = {"status": "skipped", "materials": {}, "problems": [], "warnings": []}
        notes.append("BO3 GDT: skipped - no --bo3-root given")
    if xmodel_dir is None:
        xmodel = {"status": "skipped", "path": None, "problems": [], "warnings": [], "parsed": None}
        images = {"status": "skipped", "missing": [], "problems": []}
        notes.append("BO3 xmodel: skipped - no --bo3-xmodel-dir given")
        notes.append("BO3 images: skipped - no --bo3-xmodel-dir given (emitter output dir unknown)")
    else:
        xmodel_path = Path(xmodel_dir) / ("%s.xmodel_export" % model_name)
        xmodel = check_xmodel_export(xmodel_path, model_name, slot_names)
        problems.extend(xmodel["problems"])
        missing = []
        img_problems = []
        for slot in slot_names:
            base = glb_slots[slot].get("base_colour") or ("%s_c.png" % slot)
            if not base.endswith(".png"):
                img_problems.append("BO3 images: slot %s base-colour name %r is not a .png "
                                    "(emitter writes it verbatim; cannot guess the file name)" % (slot, base))
                continue
            if not (Path(xmodel_dir) / base).is_file():
                missing.append(base)
        if missing:
            img_problems.append("BO3 images: emitter texture file(s) missing from %s: %s"
                                % (xmodel_dir, ", ".join(sorted(missing))))
        images = {"status": "fail" if (missing or img_problems) else "pass",
                  "missing": sorted(missing), "problems": img_problems}
        problems.extend(img_problems)
    notes.append("BO3 not checked (proposed-not-verified): sound aliases - %s"
                 % not_checked("sound_aliases"))
    notes.append("BO3 not checked (proposed-not-verified): %s" % not_checked("gdt_other_fields"))
    notes.append("BO3 not checked (proposed-not-verified): %s" % not_checked("bo3_acceptance"))
    return {"target": "bo3", "model": model_name, "status": "fail" if problems else "pass",
            "problems": problems, "warnings": warnings, "notes": notes,
            "gdt": gdt, "xmodel": xmodel, "images": images,
            "sound_aliases": {"status": "not_checked", "reason": not_checked("sound_aliases")}}
