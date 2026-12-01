"""character_body_preview_check.py - Blackwing Character Maker upgrade 1 of 3:
3D body preview readiness checker + hero_body_models.json registry generator.

Companion to tools_src/tools/character_look_confidence.py (upgrade #3),
which added a 3D body preview per hero. That preview resolves a hero's
BO3 body through resolve_body_source() and renders it with the Model
Viewer core (model_viewer_core.preview_still) - but every hero reports
"no body source" until a BO3 character body has been converted with
model_convert.py, and a converted folder can still be unusable for the
preview (missing texture, a LOD bin that does not decode to the triangle
count mesh.json declares, ...). This tool answers, per hero, whether the
preview will actually work, and builds the registry that points heroes
at their converted bodies.

What it does
------------
1. ``check``: for each hero in characters.json, resolve the body source
   exactly the way character_look_confidence.resolve_body_source() does,
   then validate the found bundle for preview-readiness. Per hero:
     READY           the preview can render this body
     NO BODY SOURCE  no converted BO3 body found (the normal state until
                     a body is converted - nothing is faked)
     BROKEN          a source was found but it cannot preview, with the
                     exact missing file / mismatch named
2. ``gen-registry``: scan a bw_models dir, match each folder to heroes
   with the same rules the resolver uses, and write hero_body_models.json
   entries (by_idx, by_bo3_id, by_bo3_body) for the matches found.
   Ambiguous matches (one folder matching two heroes, or two folders
   matching one hero) are reported, never guessed. Matched folders that
   fail validation are reported and NOT written, unless --include-broken.

Resolution
----------
The real resolver is used whenever it can be imported: pass
--look-confidence <path to character_look_confidence.py>, or drop this
file next to character_look_confidence.py (e.g. tools_src/tools/) so a
plain ``import character_look_confidence`` finds it. Otherwise this
module uses its own faithful re-implementation of the same resolution
order (registry by_idx -> by_bo3_id -> by_bo3_body, then a scan of the
bw_models dir for a folder whose mesh.json name/room matches the BO3
body name or bo3_id, or whose folder name contains the bo3_id). The
report says which resolver was used ("character_look_confidence" or
"local"). The tests prove the local one returns the same (status, path,
model) as the real one for every hero of the real roster.

Validation (preview-readiness, per found bundle)
------------------------------------------------
Grounded in what model_convert.py writes and what the preview actually
consumes (model_viewer_core._load_bw_model / _decode_lod, and
model_bundle_check.check_model). A bw_model folder is READY when:
  * mesh.json parses, is format "bw_model" v1, has a non-empty name,
    and declares at least one LOD;
  * material.json parses, is format "bw_material" v1, and has at least
    one material;
  * every texture file referenced in material.json (colour/nog "png",
    relative to the bw_models root, e.g. "textures/foo_col.png")
    exists on disk - a referenced-but-missing file is BROKEN and the
    exact path is named; a material with no colour slot at all only
    warns (it renders untextured);
  * LOD0's lod0.bin exists and decodes, through its view table, to
    exactly the triangle count mesh.json declares per surface and in
    total (48 bytes per vertex: position f32x3 + normal f32x3 +
    tangent f32x4 + uv0 f32x2, plus the index block), with all indices
    in range and finite positions/UVs. A LOD with no usable view table
    cannot be decoded by the Model Viewer, so an undecodable LOD0 is
    BROKEN;
  * collision.json, if present, parses (format "bw_collision" v1). It
    is optional: the preview renders without collision boxes, so a
    missing collision.json is only a note, never BROKEN.
  LODs 1-3 are NOT required for a preview: a missing or undecodable
  higher LOD is a warning and is named ("missing LODs: 1, 2"), the
  preview still works at LOD0. Missing .cast files are only a note.
  An .obj source (registry only - the dir scan only sees folders) is
  READY when it parses as an OBJ with at least one face; it renders as
  a single LOD with no materials, which the report says plainly.

model_bundle_check.py (bundled copy, same folder) is reused when it can
be imported: its serialized-UV audit runs for every LOD, and its
check_model() runs as an extra deep check when index.json lists the
folder. Its "bad" lines become problems, except the collision-missing
line, which this tool downgrades to a warning (collision is optional
for the preview - see above), and its trailing "N problem(s)" summary
line, which is dropped to avoid double-counting. When
model_bundle_check cannot be imported, the inline checks above still
run and the report says so ("bundle_check: unavailable - inline
checks only").

What it will NOT do
-------------------
* It will NOT make BO7 load any BO3 character in-game. Kronos v1.42
  cannot load new models, materials, zones or world textures; that
  waits for a supported loader (Kronos / Hina / official). This only
  checks / prepares the OFFLINE preview.
* It will not invent a body source. A hero with no converted body
  reports NO BODY SOURCE. All tests use synthetic bundles built to the
  real model_convert.py format; no real BO3 body exists in this folder.
* It never publishes game assets, never touches BO7, never injects
  anything, and never edits the repo tools. It is a standalone module.

Inputs
------
  characters.json   data/characters/characters.json (739 rows in the
                    real file; idx 0 is the RANDOM row, not a hero, and
                    is skipped - same as character_look_confidence)
  hero_bodies.json  data/hero_bodies.json, optional: enriches each hero
                    with its BO7 stand-in body + Route B score for the
                    report; heroes missing from characters.json are
                    NOT added from it (it has no bo3_id)
  player_characters.json (BO3 sheet, --bo3-chars), optional: the only
                    source of bo3_body. character_maker_core.bo3_info()
                    reads it as a list of rows {"id", "kind",
                    "shown_name", "body", ...}; this loader does the
                    same. The file is BO3 data on the owner's PC, not
                    in the public repo - without it every hero's
                    bo3_body is empty and matching falls back to
                    bo3_id + hero name, exactly like the resolver does
                    with characters.json alone.
  hero_body_models.json (--registry), optional registry in the
                    by_idx / by_bo3_id / by_bo3_body shape.
  bw_models dir     the dir model_convert.py wrote (index.json +
                    textures/ + one folder per model). Required for
                    check (a missing dir is an input error, exit 2).

CLI:
  py -3.12 character_body_preview_check.py check <characters.json>
      --bw-models <dir> [--hero-bodies hero_bodies.json]
      [--bo3-chars player_characters.json] [--registry hero_body_models.json]
      [--look-confidence character_look_confidence.py]
      [--idx 10] [--out report.md] [--json] [--verbose]
  py -3.12 character_body_preview_check.py gen-registry
      --bw-models <dir> --characters <characters.json>
      [--hero-bodies hero_bodies.json] [--bo3-chars player_characters.json]
      [--registry existing.json] [--out hero_body_models.json]
      [--force] [--include-broken]

Exit codes: check: 0 = no BROKEN hero, 1 = at least one BROKEN hero,
2 = input error. gen-registry: 0 = registry written, 2 = input error.
"""
import argparse
import importlib.util
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# Per-vertex byte layout written by model_convert.convert_room:
# position f32x3 + normal f32x3 + tangent f32x4 + uv0 f32x2 = 48 bytes.
VERTEX_BYTES = 48
VERTEX_ATTRS = (("position", 3, "f"), ("normal", 3, "f"),
                ("tangent", 4, "f"), ("uv0", 2, "f"))
INDEX_TYPES = {"u16": ("H", 2), "u32": ("I", 4)}

# ------------------------------------------------------------------ optional reuse
try:
    import model_bundle_check as _MBC
except Exception:  # noqa: BLE001 - bundled copy absent / broken: inline only
    _MBC = None


def _load_look_confidence(explicit_path=None):
    """-> (module or None, how: "explicit path" | "import" | None).

    The real character_look_confidence module when it can be found,
    else None (caller falls back to the local re-implementation).
    """
    if explicit_path:
        if not os.path.isfile(explicit_path):
            raise OSError("look-confidence module not found: %s" % explicit_path)
        spec = importlib.util.spec_from_file_location(
            "character_look_confidence", explicit_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod, "explicit path %s" % explicit_path
    try:
        import character_look_confidence as mod  # noqa: F401
        return mod, "import character_look_confidence"
    except Exception:  # noqa: BLE001 - not on sys.path: local resolver
        return None, None


# ------------------------------------------------------------------ roster loading
def load_characters_json(path):
    """-> [hero, ...] from a characters.json file (idx 0 excluded:
    it is the RANDOM row, not a hero). Same rule as
    character_look_confidence.load_characters_json."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    heroes = data.get("heroes") if isinstance(data, dict) else data
    return [h for h in (heroes or []) if isinstance(h, dict) and h.get("idx") != 0]


def count_roster_rows(path):
    """-> number of rows in characters.json (idx 0 RANDOM included)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    heroes = data.get("heroes") if isinstance(data, dict) else data
    return len(heroes or [])


def load_hero_bodies_json(path):
    """-> {str(idx): entry} from hero_bodies.json ({} if absent)."""
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): v for k, v in (data or {}).items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_bo3_chars(path):
    """-> {bo3_id: bo3_body} from a BO3 player_characters.json sheet.

    Same shape character_maker_core reads: a JSON list of rows with
    "id", "kind" ("model"/"slot"), "shown_name", "body". A dict
    {id: row} is also accepted. Rows without a body are skipped.
    Returns ({}, 0) when the file is absent/unreadable - the caller
    then just has no bo3_body values, like characters.json alone.
    """
    if not path:
        return {}, 0
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}, 0
    rows = data.values() if isinstance(data, dict) else data
    out = {}
    seen = 0
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        seen += 1
        if r.get("kind") not in (None, "model", "slot"):
            continue
        rid = r.get("id") or r.get("bo3_id")
        body = r.get("body")
        if rid and body:
            out[str(rid)] = str(body)
    return out, seen


def enrich_heroes(heroes, bo3_map):
    """Fill hero["bo3_body"] from the BO3 sheet where it is missing.

    characters.json ships bo3_body as null for every hero; the BO3
    sheet is the only source. Returns the number of heroes enriched.
    """
    n = 0
    for h in heroes:
        if h.get("bo3_body"):
            continue
        body = (bo3_map or {}).get(h.get("bo3_id") or "")
        if body:
            h["bo3_body"] = body
            n += 1
    return n


def load_registry(path_or_dict):
    """-> {"by_idx": {...}, "by_bo3_id": {...}, "by_bo3_body": {...}}.

    Same shape/behaviour as character_look_confidence.load_registry:
    a dict is used as-is, a path is loaded, anything unreadable is {}.
    """
    if isinstance(path_or_dict, dict):
        data = path_or_dict
    elif path_or_dict:
        try:
            with open(path_or_dict, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
    else:
        return {}
    out = {}
    for key in ("by_idx", "by_bo3_id", "by_bo3_body"):
        section = (data or {}).get(key) or {}
        if isinstance(section, dict):
            out[key] = {str(k): str(v) for k, v in section.items()}
    return out


# ------------------------------------------------------------------ hero normalising
def _normalise_hero(h):
    """-> {"idx", "name", "bo3_id", "bo3_body"}.

    Mirrors character_look_confidence.normalise_hero for the fields
    resolution needs (name from the hero or its row; bo3_id / bo3_body
    are top-level hero fields only, never from the row).
    """
    h = dict(h or {})
    row = h.get("row") if isinstance(h.get("row"), dict) else {}
    return {
        "idx": h.get("idx"),
        "name": str(h.get("name") or row.get("name") or ""),
        "bo3_id": h.get("bo3_id") or "",
        "bo3_body": h.get("bo3_body") or "",
    }


def _match_keys(hero):
    """The key set the resolver matches mesh.json name/room against:
    {bo3_id, bo3_body, hero name with spaces as underscores}, lowered,
    empty strings dropped."""
    keys = {str(hero["bo3_id"]).lower(), str(hero["bo3_body"]).lower(),
            str(hero["name"]).lower().replace(" ", "_")}
    keys.discard("")
    return keys


def _is_model_folder(path):
    return (os.path.isdir(path) and
            (os.path.isfile(os.path.join(path, "mesh.json")) or
             os.path.isfile(os.path.join(path, "model.json")) or
             (os.path.isfile(path) if path.lower().endswith(".obj") else False)))


def _mesh_names(folder):
    """(name, room) from a bw_model folder's mesh.json, or (None, None)."""
    try:
        with open(os.path.join(folder, "mesh.json"), encoding="utf-8") as f:
            mesh = json.load(f)
        return mesh.get("name"), mesh.get("room")
    except (OSError, ValueError):
        return None, None


# ------------------------------------------------------------------ resolution
def _resolve_body_source_local(hero, bw_models_dir=None, registry=None):
    """Faithful re-implementation of
    character_look_confidence.resolve_body_source, used only when that
    module cannot be imported. Same resolution order, same candidate
    rules, same statuses (including the quirks: a registry entry that
    exists but is not a model folder returns "not_a_model_folder"
    immediately and shadows any later scan match; a registry entry
    pointing at nothing is skipped silently).

    Resolution order: registry (by idx, then bo3_id, then BO3 body
    name) -> scan the bw_models dir for a folder whose mesh.json
    name/room matches the BO3 body name or bo3_id, or whose folder
    name contains the bo3_id.
    """
    h = _normalise_hero(hero)
    reg = registry if isinstance(registry, dict) else load_registry(registry)
    searched = []
    cands = []
    for section, key in (("by_idx", h["idx"]), ("by_bo3_id", h["bo3_id"]),
                         ("by_bo3_body", h["bo3_body"])):
        if key in (None, ""):
            continue
        val = (reg.get(section) or {}).get(str(key))
        if val:
            cands.append(val)
            searched.append("%s[%s] -> %s" % (section, key, val))
    if bw_models_dir and os.path.isdir(bw_models_dir):
        searched.append("bw_models dir: %s" % os.path.abspath(bw_models_dir))
        for name in sorted(os.listdir(bw_models_dir)):
            folder = os.path.join(bw_models_dir, name)
            if not os.path.isdir(folder):
                continue
            mname, room = _mesh_names(folder)
            keys = _match_keys(h)
            if (mname and mname.lower() in keys) or (room and room.lower() in keys):
                cands.append(folder)
                searched.append("mesh.json match: %s (name=%s room=%s)" % (folder, mname, room))
            elif h["bo3_id"] and h["bo3_id"].lower() in name.lower():
                cands.append(folder)
                searched.append("folder-name match: %s" % folder)
    elif bw_models_dir:
        searched.append("bw_models dir given but missing: %s" % bw_models_dir)
    for cand in cands:
        path = cand if os.path.isabs(cand) else os.path.join(bw_models_dir or "", cand)
        path = os.path.normpath(path)
        if os.path.isfile(path) and path.lower().endswith(".obj"):
            return {"status": "found", "path": path, "model": os.path.basename(path),
                    "kind": "obj", "searched": searched}
        if _is_model_folder(path):
            mname, _room = _mesh_names(path)
            return {"status": "found", "path": path,
                    "model": mname or os.path.basename(path),
                    "kind": "bw_model", "searched": searched}
        if os.path.exists(path):
            return {"status": "not_a_model_folder", "path": path,
                    "model": None, "searched": searched,
                    "reason": "registry points at %s, which has no mesh.json / model.json" % path}
    if not bw_models_dir or not os.path.isdir(bw_models_dir or ""):
        return {"status": "no_bw_models_dir", "path": None, "model": None,
                "searched": searched,
                "reason": "no bw_models dir given or it does not exist - "
                          "convert a BO3 character model with model_convert.py first"}
    return {"status": "no_body_source", "path": None, "model": None,
            "searched": searched,
            "reason": "no converted BO3 body source for %s (bo3_id=%s) in %s - "
                      "nothing to preview; this is expected until a BO3 character "
                      "model is converted" % (h["name"], h["bo3_id"] or "?", bw_models_dir)}


def resolve_body_source(hero, bw_models_dir=None, registry=None,
                        look_confidence=None):
    """-> the character_look_confidence.resolve_body_source result dict,
    plus "resolver": "character_look_confidence" | "local".

    ``look_confidence`` is the module (or None to try importing it).
    When it cannot be imported, the faithful local re-implementation
    above is used and the report says so.
    """
    if look_confidence is None:
        look_confidence, _how = _load_look_confidence()
    if look_confidence is not None and hasattr(look_confidence, "resolve_body_source"):
        res = look_confidence.resolve_body_source(hero, bw_models_dir, registry)
        res = dict(res)
        res["resolver"] = "character_look_confidence"
        return res
    res = _resolve_body_source_local(hero, bw_models_dir, registry)
    res["resolver"] = "local"
    return res


# ------------------------------------------------------------------ bundle validation
def _load_json_file(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except (OSError, ValueError) as e:
        return None, "could not read %s %s: %s" % (what, path, e)


def _texture_refs(material_row):
    """-> [(slot, png_path), ...] for every texture reference in one
    material.json material row: the colour/nog "png" fields (relative
    to the bw_models root, e.g. "textures/foo_col.png") and any "png"
    field inside extra_slots (emissive / detail / thermal, carried by
    model_convert_fix). A slot with no dict / no png is skipped here;
    the caller warns about a missing colour slot separately."""
    refs = []
    tx = material_row.get("textures") or {}
    for slot in ("colour", "nog"):
        t = tx.get(slot)
        if isinstance(t, dict) and isinstance(t.get("png"), str) and t.get("png"):
            refs.append((slot, t["png"]))
    extra = material_row.get("extra_slots") or {}
    if isinstance(extra, dict):
        for slot, t in extra.items():
            if isinstance(t, dict) and isinstance(t.get("png"), str) and t.get("png"):
                refs.append(("extra:%s" % slot, t["png"]))
    return refs


def _decode_lod(mdir, lod, li, problems, warnings):
    """Decode one LOD through its view table and check it against what
    mesh.json declares. Returns {"tris", "verts", "surfaces", "ok"}.

    Mirrors what the preview does (model_viewer_core._decode_lod: a
    surface with no usable position/uv0/index views is skipped, so a
    view-less LOD renders nothing) and what model_bundle_check
    checks (view offsets 4-aligned and in order, view byte sizes
    matching verts/tris, file size == end of last view).
    """
    bn = lod.get("buffer") or "lod%d.bin" % li
    bp = os.path.join(mdir, bn)
    out = {"tris": 0, "verts": 0, "surfaces": 0, "ok": True}
    if not os.path.isfile(bp):
        (problems if li == 0 else warnings).append(
            "LOD%d buffer missing: %s" % (li, bn))
        out["ok"] = False
        return out
    try:
        with open(bp, "rb") as f:
            buf = f.read()
    except OSError as e:
        (problems if li == 0 else warnings).append(
            "LOD%d: cannot read %s (%s)" % (li, bn, e))
        out["ok"] = False
        return out
    fsize = len(buf)
    views = {}
    for v in lod.get("views") or []:
        if isinstance(v, dict):
            views[(v.get("surface"), v.get("attr"))] = v
    surfaces = lod.get("surfaces") or []
    if not views and surfaces:
        # The Model Viewer cannot decode a view-less LOD at all
        # (_decode_lod raises KeyError("no views") per surface), so
        # it renders nothing. Fall back to the size formula only to
        # say whether the bytes are even there.
        expected = 0
        for surf in surfaces:
            verts = int(surf.get("verts") or 0)
            tris = int(surf.get("tris") or 0)
            idx_bytes = 4 if surf.get("index_type") == "u32" else 2
            expected += verts * VERTEX_BYTES + ((tris * 3 * idx_bytes + 3) & ~3)
        msg = ("LOD%d has no view table - the Model Viewer cannot decode it "
               "(%s is %d bytes, size formula expects ~%d)"
               % (li, bn, fsize, expected))
        (problems if li == 0 else warnings).append(msg)
        out["ok"] = False
        return out
    cur = 0
    for si, surf in enumerate(surfaces):
        verts = int(surf.get("verts") or 0)
        tris = int(surf.get("tris") or 0)
        idx_code, idx_bytes = INDEX_TYPES.get(surf.get("index_type"), ("H", 2))
        if surf.get("index_type") not in INDEX_TYPES:
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: unknown index type %r" % (li, si, surf.get("index_type")))
            out["ok"] = False
        # view byte sizes must match the declared verts/tris
        for attr, comps, code, count in (
                ("position", 3, "f", verts), ("normal", 3, "f", verts),
                ("tangent", 4, "f", verts), ("uv0", 2, "f", verts),
                ("index", 1, idx_code, tris * 3)):
            v = views.get((si, attr))
            if v is None:
                (problems if li == 0 else warnings).append(
                    "LOD%d surface %d: missing %s view" % (li, si, attr))
                out["ok"] = False
                continue
            want = count * comps * struct.calcsize("<" + code)
            if v.get("bytes") != want or v.get("components") != comps:
                (problems if li == 0 else warnings).append(
                    "LOD%d surface %d: %s view is %s bytes / %s components, "
                    "declared verts/tris need %d bytes / %d components"
                    % (li, si, attr, v.get("bytes"), v.get("components"), want, comps))
                out["ok"] = False
            off = v.get("offset")
            if not isinstance(off, int) or off < 0 or off + (v.get("bytes") or 0) > fsize:
                (problems if li == 0 else warnings).append(
                    "LOD%d surface %d: %s view runs outside %s (%d bytes)"
                    % (li, si, attr, bn, fsize))
                out["ok"] = False
        # view order/offsets must follow the writer (4-aligned, in order);
        # only checked when all five views are present, so a missing
        # view does not cascade into spurious offset errors. ``cur``
        # still tracks the end of the furthest view seen, so the
        # file-size check below stays meaningful.
        surf_views = [views.get((si, a)) for a in
                      ("position", "normal", "tangent", "uv0", "index")]
        if all(isinstance(v, dict) and isinstance(v.get("offset"), int)
               for v in surf_views):
            for attr, v in zip(("position", "normal", "tangent", "uv0", "index"),
                               surf_views):
                start = (cur + 3) & ~3
                if v["offset"] % 4:
                    (problems if li == 0 else warnings).append(
                        "LOD%d surface %d: %s view offset %d is not 4-aligned"
                        % (li, si, attr, v["offset"]))
                    out["ok"] = False
                elif v["offset"] != start:
                    (problems if li == 0 else warnings).append(
                        "LOD%d surface %d: %s view starts at %d, the writer puts it at %d"
                        % (li, si, attr, v["offset"], start))
                    out["ok"] = False
                cur = v["offset"] + (v.get("bytes") or 0)
        else:
            for v in surf_views:
                if isinstance(v, dict) and isinstance(v.get("offset"), int):
                    cur = max(cur, v["offset"] + (v.get("bytes") or 0))
        # decode position / uv0 / index and count real triangles.
        # Counts come from the views' own byte sizes, never from the
        # declared verts/tris - a lying mesh.json must be caught here.
        try:
            pos_v, uv_v, idx_v = (views.get((si, a)) for a in ("position", "uv0", "index"))
            if not (pos_v and uv_v and idx_v):
                continue
            n_pos = (pos_v.get("bytes") or 0) // 12
            n_uv = (uv_v.get("bytes") or 0) // 8
            n_idx = (idx_v.get("bytes") or 0) // idx_bytes
            pos = struct.unpack_from("<%df" % (n_pos * 3), buf, pos_v["offset"])
            uv = struct.unpack_from("<%df" % (n_uv * 2), buf, uv_v["offset"])
            idx = struct.unpack_from("<%d%s" % (n_idx, idx_code), buf, idx_v["offset"])
        except (struct.error, TypeError) as e:
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: cannot decode buffer (%s)" % (li, si, e))
            out["ok"] = False
            continue
        if n_idx % 3:
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: index count %d is not a multiple of 3"
                % (li, si, n_idx))
            out["ok"] = False
        decoded_tris = n_idx // 3
        if decoded_tris != tris:
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: decoded %d triangles, mesh.json declares %d"
                % (li, si, decoded_tris, tris))
            out["ok"] = False
        if n_pos != verts or n_uv != verts:
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: decoded %d position verts / %d UV verts, "
                "mesh.json declares %d" % (li, si, n_pos, n_uv, verts))
            out["ok"] = False
        bad_idx = sum(1 for i in idx if i >= verts)
        if bad_idx:
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: %d indices out of range (verts=%d)"
                % (li, si, bad_idx, verts))
            out["ok"] = False
        if not all(math.isfinite(v) for v in pos):
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: non-finite positions" % (li, si))
            out["ok"] = False
        if not all(math.isfinite(v) for v in uv):
            (problems if li == 0 else warnings).append(
                "LOD%d surface %d: non-finite UVs" % (li, si))
            out["ok"] = False
        out["tris"] += decoded_tris
        out["verts"] += n_pos
        out["surfaces"] += 1
    if views and fsize != cur:
        (problems if li == 0 else warnings).append(
            "LOD%d %s size %d != end of its last view %d"
            % (li, bn, fsize, cur))
        out["ok"] = False
    declared_tris = lod.get("tris")
    declared_verts = lod.get("verts")
    if declared_tris is not None and int(declared_tris) != out["tris"]:
        (problems if li == 0 else warnings).append(
            "LOD%d: decoded %d triangles, mesh.json declares %d"
            % (li, out["tris"], declared_tris))
        out["ok"] = False
    if declared_verts is not None and int(declared_verts) != out["verts"]:
        (problems if li == 0 else warnings).append(
            "LOD%d: decoded %d verts, mesh.json declares %d"
            % (li, out["verts"], declared_verts))
        out["ok"] = False
    return out


def _validate_obj(path):
    """Validate a .obj body source: parses, counts verts/faces.
    The Model Viewer loads OBJs as a single LOD with no materials
    (model_viewer_core.load_obj), so a parseable OBJ with >= 1 face
    is READY - with the plain note that it has no LODs, no
    material.json and no textures until converted with model_convert.py.
    """
    problems, warnings, notes = [], [], [
        "OBJ source (not a converted bw_model bundle): renders as a single "
        "LOD with no materials / textures; convert it with model_convert.py "
        "for LODs and textures"]
    verts = faces = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("v "):
                    verts += 1
                elif line.startswith("f "):
                    faces += 1
    except OSError as e:
        problems.append("cannot read %s (%s)" % (path, e))
        return {"status": "broken", "kind": "obj", "problems": problems,
                "warnings": warnings, "notes": notes,
                "details": {"verts": verts, "faces": faces}}
    if not faces:
        problems.append("OBJ has no faces (%d verts)" % verts)
        return {"status": "broken", "kind": "obj", "problems": problems,
                "warnings": warnings, "notes": notes,
                "details": {"verts": verts, "faces": faces}}
    return {"status": "ready", "kind": "obj", "problems": problems,
            "warnings": warnings, "notes": notes,
            "details": {"verts": verts, "faces": faces}}


def _bundle_check_extra(folder, bw_models_dir, mesh_name, problems, warnings, notes):
    """Reuse the bundled model_bundle_check.py when it is importable.

    Returns a short string describing what ran:
      "used (index row <room>)" / "used (UV audit only; no index row)"
      / "unavailable - inline checks only".
    Its serialized-UV audit runs for every LOD when index.json does
    NOT list this folder; when it does, check_model() runs instead
    (it performs the same audit internally, so it is not run twice).
    "bad" lines become problems, except the collision-missing line
    (collision is optional for the preview - downgraded to a warning)
    and the trailing "N problem(s)" summary line (dropped: this tool
    already counts).
    """
    if _MBC is None:
        notes.append("model_bundle_check unavailable - inline checks only")
        return "unavailable - inline checks only"
    room = os.path.basename(os.path.normpath(folder))
    mesh, _err = _load_json_file(os.path.join(folder, "mesh.json"), "mesh")
    lods = (mesh or {}).get("lods") or []
    index_row = None
    index_path = os.path.join(bw_models_dir, "index.json") if bw_models_dir else ""
    if index_path and os.path.isfile(index_path):
        idx, _err = _load_json_file(index_path, "index")
        if isinstance(idx, dict):
            for row in idx.get("models") or []:
                if isinstance(row, dict) and (row.get("room") == room or
                                              row.get("model") == mesh_name):
                    index_row = row
                    break
    used = "used (UV audit only; no index row for %s)" % room
    if index_row is None:
        # No index row, so check_model() will not run: run the
        # serialized-UV audit directly (it needs only the folder).
        report = {"ok": [], "warn": [], "bad": [], "info": []}
        for li, lod in enumerate(lods):
            try:
                _MBC.audit_serialized_uv(mesh_name, li, folder, lod, report)
            except Exception as exc:  # noqa: BLE001 - same guard as check_model
                report.setdefault("uv_audit", {"surfaces": 0, "triangles": 0,
                                               "collapsed_uv_triangles": 0,
                                               "nonfinite_uv_vertices": 0,
                                               "invalid_indices": 0, "incomplete": 0})
                report["uv_audit"]["incomplete"] += 1
                report["warn"].append("model %s: LOD%d serialized UV audit incomplete: %s"
                                      % (mesh_name, li, exc))
        for line in report["warn"]:
            warnings.append("bundle_check: " + line)
        return used
    sub = {"ok": [], "warn": [], "bad": [], "info": []}
    try:
        _MBC.check_model(mesh_name, room, folder, bw_models_dir, index_row, sub)
    except Exception as exc:  # noqa: BLE001 - never let the extra check crash validation
        sub["warn"].append("model_bundle_check.check_model raised %s: %s"
                           % (exc.__class__.__name__, exc))
    for line in sub["bad"]:
        if "could not read collision" in line or "collision.json missing" in line:
            # Collision is optional for the preview (parses if
            # present) - a missing collision.json is a warning here.
            warnings.append("bundle_check: " + line)
        elif "problem(s)" in line and line.startswith("model %s" % mesh_name):
            continue  # trailing summary line: this tool counts itself
        else:
            problems.append("bundle_check: " + line)
    for line in sub["warn"]:
        warnings.append("bundle_check: " + line)
    return "used (index row %s)" % room


def validate_bundle(path, bw_models_dir=None, kind=None):
    """Validate one resolved body source for preview-readiness.

    -> {"status": "ready" | "broken", "kind": "bw_model" | "obj",
        "problems": [...], "warnings": [...], "notes": [...],
        "details": {...}}.
    ``kind`` is the resolver's kind ("bw_model" / "obj"); when omitted
    it is guessed from the path. Problems are exact (missing file /
    mismatch); warnings do not block READY.
    """
    if kind is None:
        kind = "obj" if (os.path.isfile(path) and path.lower().endswith(".obj")) else "bw_model"
    if kind == "obj":
        return _validate_obj(path)
    folder = path
    problems, warnings, notes = [], [], []
    details = {"folder": os.path.basename(os.path.normpath(folder)),
               "lods_present": [], "lods_missing": [], "tris_per_lod": [],
               "materials": 0, "textures_checked": 0, "collision_boxes": None,
               "bundle_check": "not run"}
    # --- mesh.json ---
    mesh, err = _load_json_file(os.path.join(folder, "mesh.json"), "mesh")
    if err:
        problems.append("mesh.json: " + err)
        return {"status": "broken", "kind": "bw_model", "problems": problems,
                "warnings": warnings, "notes": notes, "details": details}
    if mesh is None or not isinstance(mesh, dict):
        problems.append("mesh.json is not a JSON object")
        return {"status": "broken", "kind": "bw_model", "problems": problems,
                "warnings": warnings, "notes": notes, "details": details}
    if mesh.get("format") != "bw_model":
        problems.append("mesh.json format is %r, expected 'bw_model'" % mesh.get("format"))
    if mesh.get("version") != 1:
        problems.append("mesh.json version is %r, expected 1" % mesh.get("version"))
    name = mesh.get("name")
    if not name or not isinstance(name, str):
        problems.append("mesh.json has no name")
    details["name"] = name
    details["room"] = mesh.get("room")
    lods = mesh.get("lods") or []
    if not isinstance(lods, list) or not lods:
        problems.append("mesh.json declares no LODs")
        return {"status": "broken", "kind": "bw_model", "problems": problems,
                "warnings": warnings, "notes": notes, "details": details}
    # --- material.json ---
    mat, err = _load_json_file(os.path.join(folder, "material.json"), "material")
    if err:
        problems.append("material.json: " + err)
    elif mat is None or not isinstance(mat, dict):
        problems.append("material.json is not a JSON object")
    else:
        if mat.get("format") != "bw_material":
            problems.append("material.json format is %r, expected 'bw_material'"
                            % mat.get("format"))
        materials = mat.get("materials") or []
        if not isinstance(materials, list) or not materials:
            problems.append("material.json has no materials")
        else:
            details["materials"] = len(materials)
            for mi, m in enumerate(materials):
                if not isinstance(m, dict):
                    problems.append("material.json material[%d] is not an object" % mi)
                    continue
                mname = m.get("name") or ("material[%d]" % mi)
                tx = m.get("textures") or {}
                for slot in ("colour", "nog"):
                    if not tx.get(slot):
                        warnings.append("material %s has no %s texture (renders untextured)"
                                        % (mname, slot))
                for slot, png in _texture_refs(m):
                    details["textures_checked"] += 1
                    png_path = os.path.normpath(os.path.join(bw_models_dir or "", png))
                    if not os.path.isfile(png_path):
                        problems.append("material %s %s texture not found: %s"
                                        % (mname, slot, png))
    # --- collision.json (optional: parses if present) ---
    col_path = os.path.join(folder, "collision.json")
    if os.path.isfile(col_path):
        col, err = _load_json_file(col_path, "collision")
        if err:
            problems.append("collision.json: " + err)
        elif col is None or not isinstance(col, dict):
            problems.append("collision.json is not a JSON object")
        else:
            if col.get("format") != "bw_collision":
                problems.append("collision.json format is %r, expected 'bw_collision'"
                                % col.get("format"))
            boxes = col.get("data") or []
            details["collision_boxes"] = len(boxes)
            for bi, b in enumerate(boxes):
                if not isinstance(b, list) or len(b) != 6:
                    problems.append("collision box %d is not [x0 y0 z0 x1 y1 z1]: %r"
                                    % (bi, b))
                elif any(not isinstance(v, (int, float)) or not math.isfinite(float(v))
                         for v in b):
                    problems.append("collision box %d contains a non-finite value" % bi)
                elif any(b[i + 3] < b[i] for i in range(3)):
                    warnings.append("collision box %d has x1<x0 or y1<y0 or z1<z0" % bi)
    else:
        notes.append("collision.json absent (preview renders without collision boxes)")
    # --- LODs: LOD0 must decode; LODs 1-3 missing/undecodable only warn ---
    for li, lod in enumerate(lods):
        if not isinstance(lod, dict):
            (problems if li == 0 else warnings).append("LOD%d is not an object" % li)
            continue
        res = _decode_lod(folder, lod, li, problems, warnings)
        if res["ok"]:
            details["lods_present"].append(li)
        else:
            details["lods_missing"].append(li)
        details["tris_per_lod"].append(res["tris"])
    for li in range(1, 4):
        if li >= len(lods):
            notes.append("missing LOD%d (preview works at LOD0)" % li)
    # .cast files are optional (model_bundle_check only warns about them)
    if not any(os.path.isfile(os.path.join(folder, "%s_LOD%d.cast" % (name, li)))
               for li in range(len(lods)) if isinstance(name, str)):
        notes.append("no .cast files (optional; preview does not need them)")
    # --- extra deep check via the bundled model_bundle_check.py ---
    details["bundle_check"] = _bundle_check_extra(
        folder, bw_models_dir, name if isinstance(name, str) else details["folder"],
        problems, warnings, notes)
    status = "broken" if problems else "ready"
    return {"status": status, "kind": "bw_model", "problems": problems,
            "warnings": warnings, "notes": notes, "details": details}


# ------------------------------------------------------------------ per-hero check
def check_hero(hero, bw_models_dir=None, registry=None, hero_bodies=None,
               look_confidence=None):
    """-> per-hero readiness dict.

    status: "READY" | "NO BODY SOURCE" | "BROKEN".
    "resolution" is the resolver result (status/path/model/kind/searched
    + which resolver was used). "problems" names the exact missing file
    / mismatch for BROKEN; "warnings"/"notes" do not block READY.
    """
    h = _normalise_hero(hero)
    entry = (hero_bodies or {}).get(str(h["idx"])) if h["idx"] is not None else None
    entry = entry if isinstance(entry, dict) else {}
    resolved = resolve_body_source(hero, bw_models_dir, registry, look_confidence)
    out = {"idx": h["idx"], "name": h["name"], "bo3_id": h["bo3_id"],
           "bo3_body": h["bo3_body"],
           "bo7_body": entry.get("body") or hero.get("body") or "",
           "body_score": entry.get("score", hero.get("body_score", "")),
           "resolution": resolved, "status": None,
           "problems": [], "warnings": [], "notes": [], "details": {}}
    if resolved["status"] == "found":
        v = validate_bundle(resolved["path"], bw_models_dir, resolved.get("kind"))
        out["details"] = v["details"]
        out["problems"] = list(v["problems"])
        out["warnings"] = list(v["warnings"])
        out["notes"] = list(v["notes"])
        out["status"] = "READY" if v["status"] == "ready" else "BROKEN"
    elif resolved["status"] == "not_a_model_folder":
        out["status"] = "BROKEN"
        out["problems"] = [resolved.get("reason") or
                           "registry points at a folder with no mesh.json / model.json"]
    else:  # no_body_source / no_bw_models_dir
        out["status"] = "NO BODY SOURCE"
        if resolved.get("reason"):
            out["notes"] = [resolved["reason"]]
    return out


def check_roster(heroes, bw_models_dir=None, registry=None, hero_bodies=None,
                 look_confidence=None):
    """-> (results, summary). ``summary`` counts READY / NO BODY SOURCE /
    BROKEN and records which resolver and bundle-check mode ran."""
    results = [check_hero(h, bw_models_dir, registry, hero_bodies, look_confidence)
               for h in heroes]
    summary = {"heroes": len(results),
               "ready": sum(1 for r in results if r["status"] == "READY"),
               "no_body_source": sum(1 for r in results if r["status"] == "NO BODY SOURCE"),
               "broken": sum(1 for r in results if r["status"] == "BROKEN"),
               "resolver": (results[0]["resolution"].get("resolver")
                            if results else "local"),
               "bundle_check": "model_bundle_check available" if _MBC is not None
                               else "model_bundle_check unavailable - inline checks only"}
    return results, summary


# ------------------------------------------------------------------ registry generator
def scan_bw_models(bw_models_dir):
    """-> [(folder_name, mesh_name, room), ...] for every model folder
    in the bw_models dir (sorted by folder name)."""
    found = []
    if not bw_models_dir or not os.path.isdir(bw_models_dir):
        return found
    for name in sorted(os.listdir(bw_models_dir)):
        folder = os.path.join(bw_models_dir, name)
        if not os.path.isdir(folder):
            continue
        if not (os.path.isfile(os.path.join(folder, "mesh.json")) or
                os.path.isfile(os.path.join(folder, "model.json"))):
            continue
        mname, room = _mesh_names(folder)
        found.append((name, mname, room))
    return found


def _which_key(hn, value):
    """Which hero key a mesh.json name/room value matched."""
    v = (value or "").lower()
    if hn["bo3_id"] and v == str(hn["bo3_id"]).lower():
        return "bo3_id"
    if hn["bo3_body"] and v == str(hn["bo3_body"]).lower():
        return "bo3_body"
    return "hero name"


def match_folder_to_heroes(folder_name, mesh_name, room, heroes):
    """-> [(hero, rule), ...] matching one folder to heroes, using the
    same rules as the resolver: mesh.json name/room equals a hero's
    bo3_id / bo3_body / name-with-underscores, or the folder name
    contains the hero's bo3_id (all case-insensitive)."""
    out = []
    for h in heroes:
        hn = _normalise_hero(h)
        keys = _match_keys(hn)
        if mesh_name and mesh_name.lower() in keys:
            out.append((h, "mesh.json name %r matches %s"
                        % (mesh_name, _which_key(hn, mesh_name))))
        elif room and room.lower() in keys:
            out.append((h, "mesh.json room %r matches %s"
                        % (room, _which_key(hn, room))))
        elif hn["bo3_id"] and hn["bo3_id"].lower() in folder_name.lower():
            out.append((h, "folder name %r contains bo3_id %r"
                        % (folder_name, hn["bo3_id"])))
    return out


def generate_registry(heroes, bw_models_dir, validate=True, include_broken=False):
    """Scan a bw_models dir and build hero_body_models.json entries.

    -> {"by_idx", "by_bo3_id", "by_bo3_body", "matched", "ambiguous",
        "broken", "unmatched_folders", "unmatched_heroes"}.
    ``matched`` is [{idx, name, bo3_id, folder, rule}]. ``ambiguous``
    is [{folder, heroes, rules} | {hero, folders}] - reported, never
    guessed, and nothing is written for those. ``broken`` is matched
    folders that fail validation (not written unless include_broken).
    A hero matched by two folders and a folder matching two heroes are
    both ambiguous.
    """
    entries = {"by_idx": {}, "by_bo3_id": {}, "by_bo3_body": {}}
    matched, ambiguous, broken = [], [], []
    folders = scan_bw_models(bw_models_dir)
    folder_matches = {}   # folder -> [(hero, rule)]
    hero_folders = {}     # idx -> [folder]
    seen_heroes = set()   # heroes matched to any folder (any outcome)
    for folder_name, mesh_name, room in folders:
        ms = match_folder_to_heroes(folder_name, mesh_name, room, heroes)
        folder_matches[folder_name] = ms
        for h, _rule in ms:
            hero_folders.setdefault(_normalise_hero(h)["idx"], []).append(folder_name)
            seen_heroes.add(_normalise_hero(h)["idx"])
    # A hero matched by two folders is one ambiguity, reported once;
    # nothing is written for that hero.
    ambiguous_heroes = {}
    for idx, fs in sorted(hero_folders.items(), key=lambda kv: str(kv[0])):
        if len(fs) > 1:
            ambiguous_heroes[idx] = fs
            ambiguous.append({"hero": idx, "folders": sorted(fs),
                              "reason": "hero matches %d folders" % len(fs)})
    for folder_name, ms in folder_matches.items():
        if not ms:
            continue
        if len(ms) > 1:
            ambiguous.append({"folder": folder_name,
                              "heroes": [_normalise_hero(h)["idx"] for h, _r in ms],
                              "rules": [r for _h, r in ms],
                              "reason": "folder matches %d heroes" % len(ms)})
            continue
        h, rule = ms[0]
        hn = _normalise_hero(h)
        if hn["idx"] in ambiguous_heroes:
            continue  # already reported once above
        if validate:
            v = validate_bundle(os.path.join(bw_models_dir, folder_name),
                                bw_models_dir, "bw_model")
            if v["status"] != "ready" and not include_broken:
                broken.append({"folder": folder_name, "idx": hn["idx"],
                               "name": hn["name"], "problems": v["problems"]})
                continue
        entries["by_idx"][str(hn["idx"])] = folder_name
        if hn["bo3_id"]:
            entries["by_bo3_id"][hn["bo3_id"]] = folder_name
        if hn["bo3_body"]:
            entries["by_bo3_body"][hn["bo3_body"]] = folder_name
        matched.append({"idx": hn["idx"], "name": hn["name"],
                        "bo3_id": hn["bo3_id"], "folder": folder_name, "rule": rule})
    unmatched_folders = [f for f, ms in folder_matches.items() if not ms]
    return {"by_idx": entries["by_idx"], "by_bo3_id": entries["by_bo3_id"],
            "by_bo3_body": entries["by_bo3_body"], "matched": matched,
            "ambiguous": ambiguous, "broken": broken,
            "unmatched_folders": unmatched_folders,
            "unmatched_heroes": len(heroes) - len(seen_heroes)}


def write_registry(entries, out_path, existing=None, force=False):
    """Write hero_body_models.json, merging over an existing registry
    when ``existing`` (a path or dict) is given. Existing entries are
    kept; a new entry that conflicts with an existing one (same key,
    different folder) is reported in "conflicts" and kept unless
    force=True. Returns {"written": path, "added": n, "kept": n,
    "conflicts": [...]}."""
    merged = {"by_idx": {}, "by_bo3_id": {}, "by_bo3_body": {}}
    if existing is not None:
        old = load_registry(existing)
        for key in merged:
            merged[key].update(old.get(key) or {})
    added = kept = 0
    conflicts = []
    for key in ("by_idx", "by_bo3_id", "by_bo3_body"):
        for k, v in (entries.get(key) or {}).items():
            if k in merged[key] and merged[key][k] != v:
                conflicts.append({"section": key, "key": k,
                                  "existing": merged[key][k], "new": v})
                if force:
                    merged[key][k] = v
                    added += 1
                else:
                    kept += 1
            elif k in merged[key]:
                kept += 1
            else:
                merged[key][k] = v
                added += 1
    data = {"_note": "hero_body_models.json - registry mapping heroes to their "
                     "converted BO3 body models for the 3D preview "
                     "(character_look_confidence.resolve_body_source). "
                     "Values are folder names under the bw_models dir. "
                     "Generated by character_body_preview_check.py "
                     "gen-registry; a hero with no entry and no matching "
                     "folder reports 'no body source' - nothing is faked.",
            "by_idx": merged["by_idx"],
            "by_bo3_id": merged["by_bo3_id"],
            "by_bo3_body": merged["by_bo3_body"]}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
        f.write("\n")
    return {"written": os.path.abspath(out_path), "added": added,
            "kept": kept, "conflicts": conflicts}


# ------------------------------------------------------------------ reports + CLI
def render_check_report(results, summary, rows_read=None, verbose=False):
    """Human-readable check report. READY + BROKEN heroes are listed in
    full; NO BODY SOURCE heroes are a count unless verbose."""
    lines = ["# 3D body preview readiness",
             "",
             "%d heroes checked%s: %d READY, %d NO BODY SOURCE, %d BROKEN."
             % (summary["heroes"],
                " (%d rows read, idx 0 RANDOM skipped)" % rows_read if rows_read else "",
                summary["ready"], summary["no_body_source"], summary["broken"]),
             "Resolver: %s. Bundle check: %s."
             % (summary["resolver"], summary["bundle_check"]),
             ""]
    ready = [r for r in results if r["status"] == "READY"]
    broken = [r for r in results if r["status"] == "BROKEN"]
    if ready:
        lines.append("## READY (%d)" % len(ready))
        lines.append("")
        for r in ready:
            d = r["details"]
            lines.append("- #%s %s (bo3_id=%s, folder %s, LODs %s, %s tris LOD0, "
                         "%s material(s))"
                         % (r["idx"], r["name"], r["bo3_id"] or "?",
                            d.get("folder"), d.get("lods_present"),
                            (d.get("tris_per_lod") or [None])[0],
                            d.get("materials")))
            for w in r["warnings"]:
                lines.append("  ! %s" % w)
            for n in r["notes"]:
                lines.append("  i %s" % n)
        lines.append("")
    if broken:
        lines.append("## BROKEN (%d)" % len(broken))
        lines.append("")
        for r in broken:
            lines.append("- #%s %s (bo3_id=%s, source %s)"
                         % (r["idx"], r["name"], r["bo3_id"] or "?",
                            (r["resolution"] or {}).get("path")))
            for p in r["problems"]:
                lines.append("  X %s" % p)
            for w in r["warnings"]:
                lines.append("  ! %s" % w)
        lines.append("")
    if verbose:
        lines.append("## NO BODY SOURCE (%d)" % summary["no_body_source"])
        lines.append("")
        for r in results:
            if r["status"] == "NO BODY SOURCE":
                lines.append("- #%s %s (bo3_id=%s)" % (r["idx"], r["name"], r["bo3_id"] or "?"))
        lines.append("")
    else:
        lines.append("NO BODY SOURCE heroes: %d (use --verbose to list them)."
                     % summary["no_body_source"])
        lines.append("")
    return "\n".join(lines)


def render_gen_report(gen, written=None):
    lines = ["# hero_body_models.json - registry generation",
             "",
             "Matched: %d hero(es). Ambiguous (not written): %d. "
             "Broken matches (not written): %d. Unmatched folders: %d. "
             "Unmatched heroes: %d."
             % (len(gen["matched"]), len(gen["ambiguous"]), len(gen["broken"]),
                len(gen["unmatched_folders"]), gen["unmatched_heroes"])]
    if written:
        lines.append("Wrote %s (added %d, kept %d, conflicts %d)."
                     % (written["written"], written["added"], written["kept"],
                        len(written["conflicts"])))
    lines.append("")
    for m in gen["matched"]:
        lines.append("- #%s %s -> %s (%s)" % (m["idx"], m["name"], m["folder"], m["rule"]))
    if gen["ambiguous"]:
        lines.append("")
        lines.append("## Ambiguous - NOT written, needs a human call")
        for a in gen["ambiguous"]:
            lines.append("- %s" % a)
    if gen["broken"]:
        lines.append("")
        lines.append("## Matched but BROKEN - NOT written (fix the bundle first)")
        for b in gen["broken"]:
            lines.append("- #%s %s -> %s" % (b["idx"], b["name"], b["folder"]))
            for p in b["problems"]:
                lines.append("  X %s" % p)
    if gen["unmatched_folders"]:
        lines.append("")
        lines.append("Unmatched folders (no hero): %s" % ", ".join(gen["unmatched_folders"]))
    lines.append("")
    return "\n".join(lines)


def _cli(argv):
    ap = argparse.ArgumentParser(
        description="3D body preview readiness checker + registry generator "
                    "for Blackwing Character Maker (offline only).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    cp = sub.add_parser("check", help="check every hero's preview readiness")
    cp.add_argument("characters", help="data/characters/characters.json")
    cp.add_argument("--bw-models", required=True, help="bw_models dir to check against")
    cp.add_argument("--hero-bodies", help="data/hero_bodies.json (optional)")
    cp.add_argument("--bo3-chars", help="BO3 sheets/player_characters.json (optional)")
    cp.add_argument("--registry", help="hero_body_models.json (optional)")
    cp.add_argument("--look-confidence", help="path to character_look_confidence.py (optional)")
    cp.add_argument("--idx", type=int, action="append",
                    help="check only this hero idx (repeatable)")
    cp.add_argument("--out", help="write the text report to this file")
    cp.add_argument("--json", action="store_true", help="print machine-readable JSON instead")
    cp.add_argument("--verbose", action="store_true", help="list NO BODY SOURCE heroes too")

    gp = sub.add_parser("gen-registry", help="generate hero_body_models.json from a bw_models dir")
    gp.add_argument("--bw-models", required=True, help="bw_models dir to scan")
    gp.add_argument("--characters", required=True, help="data/characters/characters.json")
    gp.add_argument("--hero-bodies", help="data/hero_bodies.json (optional)")
    gp.add_argument("--bo3-chars", help="BO3 sheets/player_characters.json (optional)")
    gp.add_argument("--registry", help="existing hero_body_models.json to merge over (optional)")
    gp.add_argument("--out", default="hero_body_models.json",
                    help="registry file to write (default: hero_body_models.json)")
    gp.add_argument("--force", action="store_true",
                    help="overwrite conflicting entries from --registry (default: keep existing)")
    gp.add_argument("--include-broken", action="store_true",
                    help="write entries for matched-but-BROKEN bundles too (default: skip them)")
    gp.add_argument("--no-validate", action="store_true",
                    help="match only, do not validate bundles before writing")

    a = ap.parse_args(argv)
    if not os.path.isdir(a.bw_models):
        print("bw_models dir not found: %s" % a.bw_models, file=sys.stderr)
        return 2
    try:
        heroes = load_characters_json(a.characters)
        rows_read = count_roster_rows(a.characters)
    except (OSError, ValueError) as e:
        print("cannot read %s: %s" % (a.characters, e), file=sys.stderr)
        return 2
    bodies = load_hero_bodies_json(a.hero_bodies) if a.hero_bodies else {}
    bo3_map, bo3_seen = load_bo3_chars(a.bo3_chars) if a.bo3_chars else ({}, 0)
    if bo3_map:
        n = enrich_heroes(heroes, bo3_map)
        print("bo3_chars: %d rows read, %d heroes given a bo3_body" % (bo3_seen, n))
    if a.cmd == "check":
        if a.idx:
            want = set(a.idx)
            heroes = [h for h in heroes if h.get("idx") in want]
            missing = want - {h.get("idx") for h in heroes}
            if missing:
                print("no hero with idx %s in %s" % (sorted(missing), a.characters),
                      file=sys.stderr)
                return 2
        lc = None
        if a.look_confidence:
            try:
                lc, _how = _load_look_confidence(a.look_confidence)
            except OSError as e:
                print(str(e), file=sys.stderr)
                return 2
        reg = load_registry(a.registry) if a.registry else {}
        results, summary = check_roster(heroes, a.bw_models, reg, bodies, lc)
        if a.json:
            text = json.dumps({"summary": summary, "rows_read": rows_read,
                               "results": results}, indent=1, default=str)
        else:
            text = render_check_report(results, summary, rows_read, a.verbose)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print("wrote %s" % a.out)
        else:
            print(text, end="" if text.endswith("\n") else "\n")
        print("%d heroes, %d READY, %d NO BODY SOURCE, %d BROKEN"
              % (summary["heroes"], summary["ready"],
                 summary["no_body_source"], summary["broken"]))
        return 1 if summary["broken"] else 0
    gen = generate_registry(heroes, a.bw_models,
                            validate=not a.no_validate,
                            include_broken=a.include_broken)
    written = write_registry(gen, a.out, existing=a.registry, force=a.force)
    print(render_gen_report(gen, written), end="")
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
