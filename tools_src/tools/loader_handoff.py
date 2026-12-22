r"""loader_handoff.py - upgrade #4: one-click loader-ready handoff ZIP (Map Maker).

One command takes a saved Map Maker project and produces a single
private offline handoff ZIP:

    3D export (visual_bundle.py) -> model convert (model_convert.py)
    -> bundle check (model_bundle_check.py) -> handoff ZIP

The ZIP is a private offline intermediate for a future supported BO7
model loader (Kronos / Hina ZoneTool / official tools). It is NOT a
native BO7 package, zone, XSUB, fastfile or loadable mod, and nothing
in this module makes BO7 load a BO3 model in-game: Kronos v1.42 cannot
load new models, materials, zones or world textures. The ZIP, its
README and its manifest all say so.

What goes in the ZIP (layout mirrors the BO3->BO7 Offline Converter
where the two overlap, so the two handoffs stay comparable):

    README_LOADER_HANDOFF.txt   what is in here, and what it is NOT
    handoff_manifest.json       schema blackwing_loader_handoff_zip/1,
                                SHA-256 + bytes for every member except
                                itself (a file cannot hash itself), plus
                                the check results and the "not loadable"
                                status in plain text
    source/map_project.json     the Map Maker project, verbatim
    visual_bundle/...           the visual bundle (rooms/*.obj + .mtl,
                                textures, manifest.json) and bw_models/
                                (index.json, textures, per-model mesh /
                                material / collision / lod bins / .cast)
    checks/model_bundle_check.txt + .json   the gate result
    checks/lod_uv_check.json / .txt         check_model_lod_uv.py result
                                (when numpy is available; otherwise a
                                note that it was not run)
    zonetool/route_readiness.json           same schema as the Offline
                                Converter (blackwing_zonetool_route_
                                readiness/1): Hina BOIII -> MW2019 ->
                                BO7 route, target contract unavailable
    zonetool/README_ZONETOOL_ROUTE.txt
    zonetool/bo3_fastfile_candidate.json    only when --converter-zip
                                names an Offline Converter ZIP to carry
                                the inventory forward from (paths + hashes
                                only; the .ff/.xpak archives are NEVER
                                copied)
    wishlists/model_wishlist.json           models the map still needs:
                                project rooms with no converted model,
                                plus any user-supplied wishlist attached
                                verbatim (see --extra-wishlist)
    wishlists/missing_assets.json + .csv    missing textures / files the
                                export and the bundle check reported
    handoff/standard_layout.json            crosswalk: which slot of the
                                handoff_standard.py folder layout
                                (docs/handoff_standard.md) each ZIP
                                member fills, and which slots this
                                pipeline does not produce (rigs,
                                entities.json)

The gate: the ZIP is only written when the bundle check passes
(0 bad, every model ok, no UV damage) and, when it can run, the LOD
UV check flags nothing. A broken bundle produces NO zip file at all.
An existing output file is never overwritten.

Reuse: when bw_models/index.json already exists, is newer than the
project file, and names the same project, the export + convert steps
are skipped and the existing (checked) bundle is packaged. Use
--force-export to rebuild from scratch. Freshness is by mtime only,
the same rule validate_3d.py documents; a project edit after the last
export forces a rebuild.

Offline only. No game, Kronos, fastfile or anti-tamper involvement.
Run tools\publish_safety.py before anything goes to GitHub/Drive.

  py -3.12 tools\loader_handoff.py build <project.json> --out <zip>
  py -3.12 tools\loader_handoff.py build <project.json> --out <zip> --force-export
  py -3.12 tools\loader_handoff.py build <project.json> --out <zip> --converter-zip <offline_conversion.zip>
  py -3.12 tools\loader_handoff.py build <project.json> --out <zip> --extra-wishlist <wishlist.json>
  py -3.12 tools\loader_handoff.py check <project.json>     (dry run: gate + wishlists, no ZIP)

Exit codes for build/check: 0 = ok (ZIP written / gate passed),
1 = the bundle check failed, so NO zip was written, 2 = bad input.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SCHEMA = "blackwing_loader_handoff_zip/1"
ROUTE_SCHEMA = "blackwing_zonetool_route_readiness/1"
STATUS = "offline_intermediate_not_loadable_by_bo7"
NOT_LOADABLE = (
    "This ZIP is a private offline intermediate. It is NOT a native BO7 package, "
    "zone, XSUB, fastfile or loadable mod, and it does not make BO7 load any BO3 "
    "model, material, zone or world texture in-game. Kronos v1.42 cannot load new "
    "models, materials, zones or world textures; that waits for a supported loader "
    "(Kronos / Hina / official tools)."
)
# Suffixes that do not compress (same set the Offline Converter uses).
STORED_SUFFIXES = {".png", ".bin", ".dds", ".exr"}
# Summary line model_bundle_check.py prints, e.g.
# "model_bundle_check: 25 model(s) checked (25 ok, 0 bad), 3 warning(s)"
CHECK_SUMMARY_RE = re.compile(
    r"^model_bundle_check: (\d+) model\(s\) checked \((\d+) ok, (\d+) bad\), (\d+) warning\(s\)$",
    re.I | re.M)


class HandoffError(ValueError):
    """A build failure. .code is 'gate_failed' (no ZIP was written) or
    'bad_input' (bad project / paths / options)."""

    def __init__(self, message, code="bad_input"):
        super().__init__(message)
        self.code = code


def log_default(text):
    print(text)


def digest_file(path):
    sha = hashlib.sha256()
    size = 0
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            sha.update(block)
    return {"bytes": size, "sha256": sha.hexdigest()}


def digest_bytes(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def python_cmd(explicit=None):
    """Python to run the sibling tools with. sys.executable is right
    when this module is run by Map Maker's py_cmd(); --python or
    BW_LOADER_HANDOFF_PYTHON overrides it (e.g. a frozen exe)."""
    if explicit:
        return [explicit]
    env = os.environ.get("BW_LOADER_HANDOFF_PYTHON")
    if env:
        return [env]
    return [sys.executable, "-B"]


def run_tool(tools_dir, script, args, log):
    """Run a sibling tool (visual_bundle / model_convert /
    model_bundle_check / check_model_lod_uv) and return (code, lines).
    The tool's own stdout is logged verbatim."""
    script_path = os.path.join(tools_dir, script)
    if not os.path.isfile(script_path):
        raise HandoffError("Required tool not found: %s (expected in %s)" % (script, tools_dir))
    cmd = python_cmd() + [script_path] + [str(a) for a in args]
    log("$ " + subprocess.list2cmdline(cmd))
    proc = subprocess.Popen(cmd, cwd=tools_dir, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    lines = []
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\n")
        lines.append(line)
        log(line)
    return proc.wait(), lines


def find_tools_dir(explicit=None):
    """Folder holding visual_bundle.py etc. Defaults to this module's
    folder (tools/ in the repo); --tools-dir overrides it (tests)."""
    if explicit:
        return os.path.abspath(explicit)
    return HERE


def locate_bundle_dir(project, project_path, tools_dir):
    """Where the visual bundle for this project lives, via
    visual_bundle.default_out() (same answer Map Maker's 3D export
    and Check 3D use). Raises HandoffError when visual_bundle cannot
    be imported and no --bundle-dir was given."""
    bundle_dir = None
    try:
        sys.path.insert(0, tools_dir)
        import visual_bundle as VB  # noqa: PLC0415
        source = VB.source_mesh(project, project_path=project_path)
        bundle_dir = VB.default_out(project, source)
    except Exception as exc:  # noqa: BLE001
        raise HandoffError("Could not locate the visual bundle output "
                           "(visual_bundle.py not importable from %s: %s). "
                           "Pass --bundle-dir explicitly." % (tools_dir, exc))
    return bundle_dir


def bundle_is_fresh(project_path, project, bundle_dir):
    """True when an existing bw_models bundle can be reused: index.json
    and the visual manifest both exist, are newer than the project
    file, and name this project. Mtime only (same rule validate_3d.py
    documents); any project edit after the last export forces rebuild."""
    index_path = os.path.join(bundle_dir, "bw_models", "index.json")
    manifest_path = os.path.join(bundle_dir, "manifest.json")
    if not (os.path.isfile(index_path) and os.path.isfile(manifest_path)):
        return False
    try:
        project_mtime = os.path.getmtime(project_path)
        if os.path.getmtime(index_path) < project_mtime:
            return False
        if os.path.getmtime(manifest_path) < project_mtime:
            return False
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)
        return (index.get("project") == project.get("map")
                and manifest.get("project") == project.get("map"))
    except (OSError, ValueError):
        return False


def parse_check_summary(lines):
    """(checked, ok, bad, warnings) from model_bundle_check.py output,
    or None when it printed no recognised summary line."""
    text = "\n".join(lines)
    match = CHECK_SUMMARY_RE.search(text)
    if not match:
        return None
    return tuple(int(g) for g in match.groups())


def build_wishlists(project, visual_manifest, index, check_lines):
    """model_wishlist.json + missing_assets.json/.csv, from real data
    only -- never invented entries.

    Model wishlist: project rooms that have no converted model in
    bw_models/index.json (a room the export produced but the convert
    did not, or a project room the export never saw).
    Missing assets: textures the visual export reported missing, plus
    files the bundle check warned are missing.
    """
    indexed_rooms = set()
    if isinstance(index, dict):
        for row in index.get("models") or []:
            if isinstance(row, dict) and row.get("room"):
                indexed_rooms.add(row["room"])
    visual_rooms = []
    if isinstance(visual_manifest, dict):
        for room in visual_manifest.get("rooms") or []:
            if isinstance(room, dict) and room.get("room"):
                visual_rooms.append(room["room"])
    project_rooms = []
    for room in project.get("rooms") or []:
        if isinstance(room, dict) and room.get("id"):
            project_rooms.append(room["id"])

    wishlist = []
    for room in project_rooms:
        if room not in indexed_rooms:
            wishlist.append({
                "kind": "room_model_not_converted",
                "room": room,
                "detail": ("Project room %s has no model in bw_models/index.json"
                           % room),
                "source": "project rooms vs bw_models/index.json",
            })
    for room in visual_rooms:
        if room not in indexed_rooms and room not in project_rooms:
            wishlist.append({
                "kind": "room_model_not_converted",
                "room": room,
                "detail": ("Visual bundle room %s has no model in "
                           "bw_models/index.json" % room),
                "source": "visual bundle manifest vs bw_models/index.json",
            })

    missing = []
    if isinstance(visual_manifest, dict):
        for entry in visual_manifest.get("textures_missing") or []:
            if isinstance(entry, dict):
                missing.append({
                    "kind": "texture_missing",
                    "file": entry.get("file") or entry.get("name") or str(entry),
                    "room": entry.get("room"),
                    "material": entry.get("material"),
                    "detail": "Visual export reported this texture missing",
                    "source": "visual bundle manifest textures_missing",
                })
            else:
                missing.append({
                    "kind": "texture_missing",
                    "file": str(entry),
                    "detail": "Visual export reported this texture missing",
                    "source": "visual bundle manifest textures_missing",
                })
    for line in check_lines:
        if line.startswith("!") and "missing" in line.lower():
            # Optional .cast sidecars are only a tolerated warning in
            # model_bundle_check.py (see validate_3d.py): a bundle without
            # them is still valid, so they are not "missing assets".
            if ".cast" in line.lower():
                continue
            missing.append({
                "kind": "file_missing",
                "file": line[1:].strip(),
                "detail": "model_bundle_check.py warning",
                "source": "model_bundle_check.py",
            })
    return wishlist, missing


def build_route_readiness(project, rooms_checked, source_triangles,
                          source_textures, model_ok, converter_inventory,
                          reused_bundle):
    """zonetool/route_readiness.json, same schema the Offline Converter
    writes (blackwing_zonetool_route_readiness/1). The route is a
    reported public route; the target contract is unavailable."""
    return {
        "schema": ROUTE_SCHEMA,
        "status": "source_handoff_prepared_target_contract_unavailable",
        "route_reported_publicly": ["Black Ops III (T7)", "MW2019 (IW8) intermediate",
                                    "BO7 Zombies (SAT)"],
        "project": project.get("map"),
        "bo7_host_reference": project.get("bo7map"),
        "offline_export": {
            "room_models": rooms_checked,
            "source_triangles": source_triangles,
            "source_textures": source_textures,
            "model_bundle_ok": model_ok,
            "bundle_reused_from_last_export": reused_bundle,
            "converter_bundle_is_mw2019_input": False,
            "note": ("Blackwing bw_model/Cast/GLB-derived files are source handoff "
                     "data, not a claimed IW8 or BO7 format. Built by "
                     "loader_handoff.py (Map Maker upgrade #4) from a checked "
                     "bw_models bundle."),
        },
        "bo3_fastfile_inventory": {
            "attached": converter_inventory is not None,
            "manifest_member": ("zonetool/bo3_fastfile_candidate.json"
                                if converter_inventory is not None else None),
            "source_archives_copied": False,
            "candidate_pair_count": (
                len(converter_inventory.get("same_stem_pair_candidates", []))
                if converter_inventory else 0),
            "pairing_verified_by_zone_tool": False,
            "provenance": (converter_inventory or {}).get("_provenance"),
        },
        "reported_features_not_independently_verified": [
            "BOIII map conversion through an MW2019 intermediate toward BO7",
            "BOIII asset/effect conversion and environment/lighting work",
            "sound conversion through MW2019",
        ],
        "blocked_or_unknown": [
            "BO7 ZoneTool executable/release and versioned input contract",
            "accepted BOIII .ff/.xpak pair and required source build",
            "whether MW2019 must be installed/owned and exact intermediate requirements",
            "native BO7 package output and supported runtime loading contract",
            "in-game rendering, collision, lighting, fog, skybox, and imported zombie navigation",
        ],
        "public_evidence": [
            "https://x.com/hinatyu/status/2120093109866619189",
            "https://www.nitter.cf/hinatyu",
        ],
        "privacy": "Contains paths and hashes for proprietary source archives when inventory is attached. Keep this ZIP local/private.",
    }


ROUTE_README = (
    "HINA ZONETOOL ROUTE HANDOFF\n\n"
    "This handoff groups Blackwing's checked offline conversion with an optional inventory of the original BO3 usermap archives. "
    "Public progress describes BOIII -> MW2019 -> BO7 Zombies, but the BO7 ZoneTool release and its accepted formats are not included.\n\n"
    "The bw_model and Cast outputs are NOT asserted to be IW8/MW2019 assets. The .ff/.xpak inventory records local paths, sizes, "
    "and SHA-256 only; the archive files themselves are not copied. Same-stem names are candidates, not verified pairings.\n\n"
    "This is useful preparation for checking against a future released tool. It does NOT create an MW2019 fastfile, BO7 zone/XSUB, "
    "or loadable BO7 mod. Exact commands, versions, model/material conversion, and runtime loading remain unknown.\n"
    "Contains private map/source references. Keep the ZIP local.\n"
)


def standard_layout_crosswalk():
    """handoff/standard_layout.json: which slot of the handoff_standard
    folder layout (docs/handoff_standard.md, schema
    blackwing_handoff_standard 1.0) each member of this ZIP fills, and
    which slots this pipeline does not produce. The ZIP is not itself a
    handoff_standard folder; this is a crosswalk, not a claim."""
    return {
        "schema": "blackwing_loader_handoff_standard_layout_crosswalk/1",
        "handoff_standard_schema": "blackwing_handoff_standard 1.0",
        "note": ("This ZIP is a loader-ready handoff, not a handoff_standard.py "
                 "folder. The table below maps ZIP members onto that layout so a "
                 "future loader can find them; slots marked missing are not "
                 "produced by this pipeline."),
        "slots": {
            "manifest.json": {
                "in_this_zip": "handoff_manifest.json",
                "note": "Same role (every file with bytes + SHA-256, project + host placement), different schema; see handoff_manifest.json.",
            },
            "README.md": {
                "in_this_zip": "README_LOADER_HANDOFF.txt",
                "note": "Format + what this ZIP is not.",
            },
            "entities.json": {
                "in_this_zip": None,
                "note": "Not produced by this pipeline. handoff_standard.py build <map> writes it from the BO3 .map / GrayWolf export.",
            },
            "models.json": {
                "in_this_zip": "visual_bundle/bw_models/index.json",
                "note": "Per-model rows (triangles per LOD, surfaces, materials, collision boxes). Texture semantics live in the visual bundle manifest, not in a models.json.",
            },
            "geometry/rooms/<room>/<room>.gltf + .bin": {
                "in_this_zip": None,
                "note": "Not produced by this pipeline. The same rooms are here as OBJ + converted bw_model LOD bins (visual_bundle/rooms/<room>/ and visual_bundle/bw_models/<room>/).",
            },
            "geometry/rooms/<room>/<room>.obj + .mtl": {
                "in_this_zip": "visual_bundle/rooms/<room>/<room>.obj + .mtl",
                "note": "One OBJ + MTL per room, in BO7 world coordinates.",
            },
            "geometry/textures/": {
                "in_this_zip": "visual_bundle/textures/",
                "note": "PNG base-colour textures the rooms use.",
            },
            "geometry/manifest.json": {
                "in_this_zip": "visual_bundle/manifest.json",
                "note": "The room list in the blackwing_visual_bundle v1 layout.",
            },
            "rigs/": {
                "in_this_zip": None,
                "note": "Not produced by this pipeline. handoff_standard.py build <map> writes the LEGO rigs (or refresh them with: handoff_standard.py rigs).",
            },
            "validation.json": {
                "in_this_zip": "checks/model_bundle_check.json + checks/lod_uv_check.json",
                "note": "The last validation result, per check.",
            },
        },
        "frame": {
            "units": "inches",
            "axis": "Z up",
            "note": "Same frame as handoff_standard.md. bo7_placement in handoff_manifest.json records the Map Maker anchor + yaw; it is NOT applied to the geometry.",
        },
    }


def handoff_readme(project, report):
    lines = [
        "BLACKWING LOADER-READY HANDOFF — %s" % (project.get("map") or "map"),
        "",
        NOT_LOADABLE,
        "",
        "WHAT THIS ZIP IS",
        "  A private offline intermediate for a future supported BO7 model loader",
        "  (Kronos model loading, Hina's BO7 ZoneTool, or official tools). It groups",
        "  the checked 3D export of one Map Maker project so that loader has",
        "  everything in one place when it exists.",
        "",
        "WHAT IT IS NOT",
        "  - NOT a native BO7 package, zone, XSUB, fastfile or loadable mod.",
        "  - NOT installable into kronos\\mods, and it will not make these models",
        "    appear in a BO7 match. Kronos v1.42 cannot load new models, materials,",
        "    zones or world textures.",
        "  - NOT a claim that the bw_model / Cast files are IW8/MW2019 assets.",
        "    They are Blackwing offline data in the converter's own format.",
        "  - The collision boxes are converter estimates; navigation is not compiled.",
        "  - DDS output was omitted (BO7 texture compression settings are not",
        "    verified). PNG sources and packed offline material data are retained.",
        "",
        "WHAT IS IN HERE",
        "  source/map_project.json        the Map Maker project, verbatim",
        "  visual_bundle/                 rooms as OBJ + MTL, textures, manifest,",
        "                                 and bw_models/ (LOD bins, materials,",
        "                                 collision estimates, .cast sidecars)",
        "  checks/                        model_bundle_check + LOD UV check results",
        "                                 (the gate this ZIP had to pass)",
        "  zonetool/                      Hina route readiness + optional BO3",
        "                                 .ff/.xpak inventory (paths + hashes only;",
        "                                 the archives themselves are NOT copied)",
        "  wishlists/                     models this map still needs + assets",
        "                                 reported missing (from real data only)",
        "  handoff/standard_layout.json   crosswalk onto the handoff_standard.py",
        "                                 folder layout (docs/handoff_standard.md)",
        "  handoff_manifest.json          SHA-256 + bytes for every member except",
        "                                 itself (a file cannot hash itself).",
        "                                 Re-opening the ZIP and re-hashing every",
        "                                 member against it is part of the build.",
        "",
        "COUNTS (this build)",
        "  rooms checked: %s (ok %s, bad %s, warnings %s)" % (
            report["model_check"]["models"], report["model_check"]["ok"],
            report["model_check"]["bad"], report["model_check"]["warnings"]),
        "  source triangles: %s; source textures: %s" % (
            report.get("source_triangles"), report.get("source_textures")),
        "  bundle reused from last export: %s" % report.get("bundle_reused"),
        "  wishlist models still needed: %d; missing assets: %d" % (
            len(report.get("model_wishlist", [])),
            len(report.get("missing_assets", []))),
        "",
        "PRIVACY",
        "  Contains game source artwork and private path/hash metadata.",
        "  Keep this ZIP local/private. Run tools\\publish_safety.py before",
        "  anything goes to GitHub or Drive.",
        "",
        "Built by tools\\loader_handoff.py (Map Maker upgrade #4), offline only.",
    ]
    return "\n".join(lines) + "\n"


def read_converter_inventory(converter_zip, log):
    """Carry the zonetool/ inventory forward from an Offline Converter
    ZIP: read (never copy) its bo3_fastfile_candidate.json and
    README_ZONETOOL_ROUTE.txt. Returns (candidate_dict_or_None, readme_or_None)."""
    with zipfile.ZipFile(converter_zip) as archive:
        names = set(archive.namelist())
        candidate = None
        if "zonetool/bo3_fastfile_candidate.json" in names:
            candidate = json.loads(archive.read(
                "zonetool/bo3_fastfile_candidate.json").decode("utf-8"))
            candidate["_provenance"] = (
                "carried forward from Offline Converter ZIP %s "
                "(paths + hashes only; .ff/.xpak archives not copied)"
                % os.path.basename(converter_zip))
            log("Carried forward the BO3 fastfile inventory from %s "
                "(%d candidate pairs)." % (
                    os.path.basename(converter_zip),
                    len(candidate.get("same_stem_pair_candidates", []))))
        else:
            log("Converter ZIP has no zonetool/bo3_fastfile_candidate.json; "
                "no fastfile inventory attached.")
        readme = None
        if "zonetool/README_ZONETOOL_ROUTE.txt" in names:
            readme = archive.read("zonetool/README_ZONETOOL_ROUTE.txt").decode("utf-8")
        return candidate, readme


def verify_zip(zip_path, manifest):
    """Re-open a written ZIP and check it: integrity, every manifest
    member present with matching bytes + SHA-256, and no extra members
    except the manifest itself. Returns a list of problems (empty = ok)."""
    problems = []
    with zipfile.ZipFile(zip_path) as archive:
        bad = archive.testzip()
        if bad is not None:
            problems.append("ZIP integrity check failed on member %s" % bad)
            return problems
        names = set(archive.namelist())
        expected = set(manifest["files"]) | {"handoff_manifest.json"}
        if names != expected:
            problems.append("ZIP members do not match the manifest: "
                            "missing %s, extra %s" % (
                                sorted(expected - names), sorted(names - expected)))
        for name, want in manifest["files"].items():
            if name not in names:
                continue
            raw = archive.read(name)
            got = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            if got != want:
                problems.append("checksum mismatch: %s" % name)
    return problems


def build_handoff(project_path, out_zip, tools_dir=None, log=log_default,
                  force_export=False, converter_zip=None, extra_wishlist=None,
                  bundle_dir=None, run_lod_uv=True, dry_run=False):
    """Build the loader-ready handoff ZIP. Returns the report dict.
    Raises HandoffError (code 'gate_failed') when the bundle check
    fails -- in that case no ZIP file is written. Raises FileExistsError
    when the output already exists. dry_run runs everything except
    writing the ZIP."""
    project_path = os.path.abspath(project_path)
    out_zip = os.path.abspath(out_zip)
    if not os.path.isfile(project_path):
        raise HandoffError("Project not found: %s" % project_path)
    if os.path.exists(out_zip):
        raise FileExistsError("Choose a new output filename; refusing to "
                              "overwrite %s" % out_zip)
    if not os.path.isdir(os.path.dirname(out_zip) or "."):
        raise HandoffError("Output folder does not exist: %s"
                           % os.path.dirname(out_zip))
    try:
        with open(project_path, encoding="utf-8") as f:
            project = json.load(f)
        with open(project_path, "rb") as f:
            project_bytes = f.read()
    except (OSError, ValueError) as exc:
        raise HandoffError("Could not read project %s: %s" % (project_path, exc))
    if not isinstance(project, dict) or not isinstance(project.get("map"), str):
        raise HandoffError("Choose a saved Blackwing Map Maker project JSON")
    tools_dir = find_tools_dir(tools_dir)
    if converter_zip is not None:
        converter_zip = os.path.abspath(converter_zip)
        if not os.path.isfile(converter_zip):
            raise HandoffError("Converter ZIP not found: %s" % converter_zip)
    if extra_wishlist is not None:
        extra_wishlist = os.path.abspath(extra_wishlist)
        if not os.path.isfile(extra_wishlist):
            raise HandoffError("Extra wishlist not found: %s" % extra_wishlist)

    bundle_dir = os.path.abspath(bundle_dir) if bundle_dir else locate_bundle_dir(
        project, project_path, tools_dir)
    bw_models_dir = os.path.join(bundle_dir, "bw_models")
    visual_manifest_path = os.path.join(bundle_dir, "manifest.json")

    # ---- 1. export + convert, unless the bundle is fresh and reusable
    reused = False
    if not force_export and bundle_is_fresh(project_path, project, bundle_dir):
        reused = True
        log("Reusing bw_models bundle from the last 3D export (%s); "
            "it is newer than the project." % bw_models_dir)
    else:
        log("Exporting visual bundle for %s ..." % project["map"])
        code, _lines = run_tool(tools_dir, "visual_bundle.py",
                                ["export", project_path, "--out", bundle_dir], log)
        if code:
            raise HandoffError("visual_bundle.py export failed (exit %d); "
                               "no handoff ZIP was created" % code)
        with open(project_path, "rb") as f:
            changed = f.read() != project_bytes
        if changed:
            raise HandoffError("Map project changed during export; "
                               "no output ZIP was created")
        code, _lines = run_tool(tools_dir, "model_convert.py",
                                ["convert", visual_manifest_path, "--no-dds",
                                 "--out", bw_models_dir], log)
        if code:
            raise HandoffError("model_convert.py failed (exit %d); "
                               "no handoff ZIP was created" % code)
        with open(project_path, "rb") as f:
            changed = f.read() != project_bytes
        if changed:
            raise HandoffError("Map project changed during conversion; "
                               "no output ZIP was created")

    with open(visual_manifest_path, encoding="utf-8") as f:
        visual_manifest = json.load(f)
    totals = visual_manifest.get("totals", {}) if isinstance(visual_manifest, dict) else {}
    if not totals.get("rooms"):
        raise HandoffError("Visual export has no rooms; no handoff ZIP was created",
                           code="gate_failed")
    if totals.get("textures_missing", 0):
        log("NOTE: visual export reports %d missing texture(s); they are "
            "listed in wishlists/missing_assets.json, not silently dropped."
            % totals["textures_missing"])
    if project.get("map") != visual_manifest.get("project"):
        raise HandoffError("Visual export project identity does not match "
                           "the input project", code="gate_failed")

    # ---- 2. the gate: model_bundle_check.py must pass, no UV damage
    code, check_lines = run_tool(tools_dir, "model_bundle_check.py",
                                 ["check", bw_models_dir], log)
    check_text = "\n".join(check_lines)
    summary = parse_check_summary(check_lines)
    if summary is None:
        log(check_text)
        raise HandoffError("Model bundle checker did not produce a recognised "
                           "summary; no handoff ZIP was created", code="gate_failed")
    checked, good, bad, warnings = summary
    if code != 0 or bad or good != checked or checked != totals["rooms"]:
        log(check_text)
        raise HandoffError(
            "Model bundle validation failed (%d/%d OK, %d bad, %d warnings); "
            "no handoff ZIP was created. Fix the bundle (3D export / "
            "Check 3D model bundle) and try again."
            % (good, checked, bad, warnings), code="gate_failed")
    if re.search(r"UVs damaged|uv_flattened", check_text, re.I):
        raise HandoffError("Model bundle checker reports damaged UVs; "
                           "no handoff ZIP was created", code="gate_failed")
    check_report = {"models": checked, "ok": good, "bad": bad, "warnings": warnings}

    # ---- 3. LOD UV check (extra gate when numpy is available)
    lod_uv_report = {"ran": False, "reason": None, "flagged_surfaces": 0}
    lod_uv_text = ""
    if run_lod_uv:
        probe = subprocess.run(python_cmd() + ["-c", "import numpy"],
                               capture_output=True)
        if probe.returncode != 0:
            lod_uv_report["reason"] = ("numpy is not available, so "
                                       "check_model_lod_uv.py was not run; "
                                       "the model_bundle_check.py gate still applied")
            log("NOTE: " + lod_uv_report["reason"])
        else:
            code, uv_lines = run_tool(
                tools_dir, "check_model_lod_uv.py",
                [visual_manifest_path, bw_models_dir, "--summary"], log)
            lod_uv_text = "\n".join(uv_lines)
            if code == 2:
                lod_uv_report["reason"] = ("check_model_lod_uv.py could not "
                                           "complete: %s" % lod_uv_text[-500:])
                log("NOTE: LOD UV check incomplete; the model_bundle_check.py "
                    "gate still applied.")
            elif code == 1:
                flagged = re.search(r"REVIEW \((\d+) flagged surfaces\)", lod_uv_text)
                lod_uv_report["flagged_surfaces"] = int(flagged.group(1)) if flagged else -1
                raise HandoffError(
                    "LOD UV check flagged %s surface(s) with collapsed or "
                    "non-finite UVs; no handoff ZIP was created. Repair them "
                    "(tools\\model_convert_fix.py) and try again."
                    % lod_uv_report["flagged_surfaces"], code="gate_failed")
            else:
                lod_uv_report["ran"] = True
                log("LOD UV check passed (no collapsed or non-finite UVs).")
    else:
        lod_uv_report["reason"] = "skipped (--no-lod-uv-check)"

    with open(os.path.join(bw_models_dir, "index.json"), encoding="utf-8") as f:
        index = json.load(f)

    # ---- 4. wishlists, route readiness, converter inventory
    wishlist, missing = build_wishlists(project, visual_manifest, index, check_lines)
    converter_inventory, route_readme = None, ROUTE_README
    if converter_zip is not None:
        converter_inventory, carried_readme = read_converter_inventory(converter_zip, log)
        if carried_readme:
            route_readme = carried_readme
    route = build_route_readiness(project, checked, totals.get("triangles"),
                                  totals.get("textures"), good == checked and not bad,
                                  converter_inventory, reused)

    report = {
        "format": SCHEMA,
        "version": 1,
        "status": STATUS,
        "not_loadable_by_bo7": True,
        "project": project["map"],
        "host_map": project.get("bo7map"),
        "rooms": checked,
        "source_triangles": totals.get("triangles"),
        "source_textures": totals.get("textures"),
        "model_check": check_report,
        "lod_uv_check": lod_uv_report,
        "bundle_reused": reused,
        "dds_generated": False,
        "cast_sidecars_generated": True,
        "model_wishlist": wishlist,
        "missing_assets": missing,
        "bo7_placement": {
            "anchor_bo3": project.get("anchor_bo3"),
            "anchor_bo7": project.get("anchor_bo7"),
            "yaw": project.get("yaw", 0),
            "note": "Recorded only; NOT applied to the geometry in this ZIP.",
        },
        "zonetool_route_handoff": {
            "status": route["status"],
            "route": route["route_reported_publicly"],
            "bo3_fastfile_inventory_attached": converter_inventory is not None,
            "bo3_fastfile_candidate_pairs": route["bo3_fastfile_inventory"]["candidate_pair_count"],
            "native_or_loadable_by_bo7": False,
            "manifest_member": "zonetool/route_readiness.json",
        },
        "files": {},
    }

    if dry_run:
        report["dry_run"] = True
        report["zip_written"] = False
        log("loader_handoff: dry run -- gate passed (%d/%d models ok, %d warnings); "
            "no ZIP written." % (good, checked, warnings))
        return report

    # ---- 5. stage the ZIP (never write the final file until verified)
    payloads = {}   # member name -> path on disk
    for base, _dirs, names in os.walk(bundle_dir):
        for name in names:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, bundle_dir).replace(os.sep, "/")
            payloads["visual_bundle/" + rel] = path
    payloads["source/map_project.json"] = project_path
    work = tempfile.mkdtemp(prefix="bw-loader-handoff-", dir=os.path.dirname(out_zip) or ".")
    try:
        check_txt_path = os.path.join(work, "model_bundle_check.txt")
        with open(check_txt_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(check_text + "\n")
        payloads["checks/model_bundle_check.txt"] = check_txt_path
        check_json_path = os.path.join(work, "model_bundle_check.json")
        with open(check_json_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"tool": "model_bundle_check.py", "summary": check_report,
                       "warnings": [ln for ln in check_lines if ln.startswith("!")]},
                      f, indent=2)
            f.write("\n")
        payloads["checks/model_bundle_check.json"] = check_json_path
        uv_json_path = os.path.join(work, "lod_uv_check.json")
        with open(uv_json_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"tool": "check_model_lod_uv.py", "result": lod_uv_report,
                       "summary_text": lod_uv_text}, f, indent=2)
            f.write("\n")
        payloads["checks/lod_uv_check.json"] = uv_json_path

        route_path = os.path.join(work, "route_readiness.json")
        with open(route_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(route, f, indent=2)
            f.write("\n")
        payloads["zonetool/route_readiness.json"] = route_path
        route_readme_path = os.path.join(work, "README_ZONETOOL_ROUTE.txt")
        with open(route_readme_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(route_readme)
        payloads["zonetool/README_ZONETOOL_ROUTE.txt"] = route_readme_path
        if converter_inventory is not None:
            cand_path = os.path.join(work, "bo3_fastfile_candidate.json")
            with open(cand_path, "w", encoding="utf-8", newline="\n") as f:
                json.dump(converter_inventory, f, indent=2)
                f.write("\n")
            payloads["zonetool/bo3_fastfile_candidate.json"] = cand_path

        wishlist_path = os.path.join(work, "model_wishlist.json")
        with open(wishlist_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"format": "blackwing_model_wishlist/1",
                       "project": project.get("map"),
                       "note": ("Models this map still needs, from real data only: "
                                "project / visual-bundle rooms with no converted "
                                "model in bw_models/index.json. An entry here is a "
                                "gap to fill, not a promise that a loader exists."),
                       "models_still_needed": wishlist}, f, indent=2)
            f.write("\n")
        payloads["wishlists/model_wishlist.json"] = wishlist_path
        missing_path = os.path.join(work, "missing_assets.json")
        with open(missing_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"format": "blackwing_missing_assets/1",
                       "project": project.get("map"),
                       "note": ("Assets the export / bundle check reported missing. "
                                "Nothing here was invented; each entry names its source. "
                                "Optional .cast sidecar warnings are not listed: a "
                                "bundle without them is still valid."),
                       "missing_assets": missing}, f, indent=2)
            f.write("\n")
        payloads["wishlists/missing_assets.json"] = missing_path
        missing_csv_path = os.path.join(work, "missing_assets.csv")
        with open(missing_csv_path, "w", encoding="utf-8", newline="\n") as f:
            writer = csv.writer(f)
            writer.writerow(["kind", "file", "room", "material", "detail", "source"])
            for entry in missing:
                writer.writerow([entry.get("kind", ""), entry.get("file", ""),
                                 entry.get("room", ""), entry.get("material", ""),
                                 entry.get("detail", ""), entry.get("source", "")])
        payloads["wishlists/missing_assets.csv"] = missing_csv_path
        if extra_wishlist is not None:
            member = "wishlists/extra_wishlist" + os.path.splitext(extra_wishlist)[1]
            payloads[member] = extra_wishlist
            report["extra_wishlist"] = {
                "member": member,
                "source_file": os.path.basename(extra_wishlist),
                "note": "User-supplied wishlist, copied verbatim; not verified by this tool.",
            }

        crosswalk_path = os.path.join(work, "standard_layout.json")
        with open(crosswalk_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(standard_layout_crosswalk(), f, indent=2)
            f.write("\n")
        payloads["handoff/standard_layout.json"] = crosswalk_path

        readme_path = os.path.join(work, "README_LOADER_HANDOFF.txt")
        with open(readme_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(handoff_readme(project, report))
        payloads["README_LOADER_HANDOFF.txt"] = readme_path

        for name, path in payloads.items():
            report["files"][name] = digest_file(path)
        manifest = {
            "format": SCHEMA,
            "version": 1,
            "status": STATUS,
            "not_loadable_by_bo7": True,
            "not_loadable_note": NOT_LOADABLE,
            "project": project["map"],
            "host_map": project.get("bo7map"),
            "rooms": checked,
            "model_check": check_report,
            "lod_uv_check": lod_uv_report,
            "bundle_reused": reused,
            "files": report["files"],
            "files_note": ("SHA-256 + bytes for every member of this ZIP except "
                           "this manifest itself: a file cannot hash itself. "
                           "The build re-opens the ZIP and re-hashes every member "
                           "against this list before the file is released."),
        }
        manifest_path = os.path.join(work, "handoff_manifest.json")
        with open(manifest_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")

        staged = os.path.join(work, "loader_handoff.zip")
        with zipfile.ZipFile(staged, "x", compression=zipfile.ZIP_DEFLATED,
                             allowZip64=True) as archive:
            for name in sorted(payloads):
                path = payloads[name]
                method = (zipfile.ZIP_STORED
                          if os.path.splitext(path)[1].lower() in STORED_SUFFIXES
                          else zipfile.ZIP_DEFLATED)
                archive.write(path, name, compress_type=method)
            archive.write(manifest_path, "handoff_manifest.json",
                          compress_type=zipfile.ZIP_DEFLATED)
        problems = verify_zip(staged, manifest)
        if problems:
            raise HandoffError("Handoff ZIP failed its own verification (%s); "
                               "no output ZIP was released"
                               % "; ".join(problems), code="gate_failed")
        shutil.move(staged, out_zip)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    report["zip_written"] = True
    report["output_zip"] = out_zip
    report["output_bytes"] = os.path.getsize(out_zip)
    log("loader_handoff: %d model(s) checked (%d ok, %d bad), %d warning(s); "
        "%d wishlist model(s), %d missing asset(s)." % (
            checked, good, bad, warnings, len(wishlist), len(missing)))
    log("loader_handoff: wrote %s (%d bytes). OFFLINE INTERMEDIATE ONLY -- "
        "not a BO7 package, not loadable by BO7." % (out_zip, report["output_bytes"]))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cmd", choices=["build", "check"],
                        help="build = write the handoff ZIP; check = dry run, no ZIP")
    parser.add_argument("project", help="saved Map Maker project JSON")
    parser.add_argument("--out", help="new output .zip path (build only)")
    parser.add_argument("--tools-dir", default=None,
                        help="folder with visual_bundle.py etc. (default: this file's folder)")
    parser.add_argument("--bundle-dir", default=None,
                        help="visual bundle folder (default: located via visual_bundle.py)")
    parser.add_argument("--force-export", action="store_true",
                        help="rebuild the visual bundle + bw_models even when the bundle is fresh")
    parser.add_argument("--converter-zip", default=None,
                        help="Offline Converter ZIP to carry the zonetool/ fastfile inventory forward from")
    parser.add_argument("--extra-wishlist", default=None,
                        help="user-supplied wishlist file (JSON/CSV/TXT), copied into the ZIP verbatim")
    parser.add_argument("--no-lod-uv-check", action="store_true",
                        help="skip check_model_lod_uv.py (the bundle-check gate still applies)")
    parser.add_argument("--json", action="store_true",
                        help="print the final report as JSON (last line)")
    args = parser.parse_args(argv)

    if args.cmd == "build" and not args.out:
        parser.exit(2, "build needs --out <new zip path>\n")

    def log(text):
        if not args.json:
            print(text)

    try:
        report = build_handoff(
            args.project, args.out or os.path.join(tempfile.gettempdir(), "loader_handoff_dry_run.zip"),
            tools_dir=args.tools_dir, log=log, force_export=args.force_export,
            converter_zip=args.converter_zip, extra_wishlist=args.extra_wishlist,
            bundle_dir=args.bundle_dir, run_lod_uv=not args.no_lod_uv_check,
            dry_run=(args.cmd == "check"))
    except FileExistsError as exc:
        parser.exit(2, "Loader handoff failed: %s\n" % exc)
    except HandoffError as exc:
        if args.json:
            print(json.dumps({"ok": False, "code": exc.code, "error": str(exc)}))
        else:
            print("Loader handoff failed: %s" % exc)
        return 1 if exc.code == "gate_failed" else 2
    except (OSError, ValueError, KeyError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "code": "bad_input", "error": str(exc)}))
        else:
            print("Loader handoff failed: %s" % exc)
        return 2

    if args.json:
        print(json.dumps({"ok": True, **report}, indent=2))
    else:
        print("loader_handoff: %s" % ("dry run passed -- gate OK, no ZIP written"
                                      if args.cmd == "check"
                                      else "done: %s" % report["output_zip"]))
    return 0


class Window:
    """what a double-click opens: the project, the new file, one button"""

    def __init__(self, root):
        import tkinter as tk
        import bw_paths
        import bw_port_ui as P
        import bw_ui as U
        real = bw_paths.real_file(__file__)          # in the EXE: the project's folder, not the temporary one
        self.root, self.P = root, P
        root.app = self
        root.title("Loader-ready Handoff ZIP")
        root.geometry("980x%d" % min(720, root.winfo_screenheight() - 90))
        root.minsize(820, 560)
        root._bw_framed = True                      # it draws its own page head
        head = root._bw_bar = P.Head(root, "Handoff ZIP", "Packs one saved Map Maker project, its models and all check results into a single file. "
                                     "It is not a mod: nothing is installed or started.")
        head.pack(fill="x")
        U.watch_bo7(root, head)
        self.project, self.target = tk.StringVar(), tk.StringVar()
        self.page = b = tk.Frame(root, bg=U.BG)
        b.pack(fill="both", expand=True, padx=26, pady=(10, 16))
        P.Slot(b, "Map project", self.project, "The .json you saved in the Map Maker", types=[("Map project", "*.json")], need=True,
               start=os.path.join(os.path.dirname(os.path.dirname(real)), "data", "maps")).pack(fill="x", pady=(0, 8))
        P.Slot(b, "New ZIP", self.target, "A new file name; an old file is never replaced", pick=("save",), types=[("ZIP file", "*.zip")], need=True,
               save=".zip").pack(fill="x", pady=(0, 8))
        self.hero = U.Hero(b, "Make the ZIP", "", lambda: self.go(False))
        self.hero.pack(fill="x", pady=(0, 8))
        row = tk.Frame(b, bg=U.BG)
        row.pack(fill="x", pady=(0, 8))
        self.check = U.Button(row, text="Only check, write nothing", kind="neutral", command=lambda: self.go(True))
        self.check.pack(side="left")
        self.verdict = P.Verdict(b)
        self.verdict.pack(fill="x", pady=(0, 6))
        b.out = self.out = P.Out(b, "Report", "First the models are written and checked. Only when every check is passed the ZIP is written.", height=5)
        self.out.pack(fill="both", expand=True)
        for v in (self.project, self.target):
            v.trace_add("write", lambda *_a: self.state())
        self.state()

    def state(self):
        have, to, busy = self.project.get().strip(), self.target.get().strip(), getattr(self.page, "_bw_job", False)
        self.hero.set("Working ..." if busy else "Make the ZIP", "choose the map project first" if not have else "choose a name for the new file" if not to else
                      "checks everything, then writes one file", bool(have and to and not busy))
        self.check.configure(state="normal" if have and not busy else "disabled")

    def go(self, dry):
        project, target = self.project.get().strip(), self.target.get().strip()

        def work(say):
            return build_handoff(project, os.path.join(tempfile.gettempdir(), "loader_handoff_dry_run.zip") if dry else target, log=say, dry_run=dry)

        def done(report, exc):
            self.state()
            if exc is not None:
                known = isinstance(exc, (HandoffError, OSError, ValueError))
                self.out.say("NOT DONE: %s" % (exc if known else repr(exc)), "bad")
                self.verdict.show("bad", "No ZIP was written", self.P.plain(exc))
            elif dry:
                self.verdict.show("good", "Every check is passed", "Nothing was written.")
            else:
                self.verdict.show("good", "The ZIP is ready", report["output_zip"])
        if self.P.run(self.page, work, done):
            self.out.clear()
            self.verdict.show("run", "Checking ..." if dry else "Making the ZIP ...", "This can take some minutes.")
            self.state()


def window():
    import bw_ui
    os.environ.pop("BW_UI", None)       # --classic: this window is only there in the new look
    bw_ui.install()
    import tkinter as tk
    root = tk.Tk()
    Window(root)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(main())
    window()
