"""apply_patches.py -- apply the three cache patches to COPIES of the repo files.

This script does NOT touch the repo. It takes pristine copies of the
three tool files and writes patched copies elsewhere, using exact-string
replacement (each anchor must match exactly once, or it fails loudly
instead of producing a bad patch). Claude can use it on the main PC to
preview the patched files before merging, or to regenerate the .patch
files in this directory:

    python3 patches/apply_patches.py <orig_dir> <mod_dir>

where <orig_dir> holds pristine map_import.py / model_convert.py /
visual_bundle.py and <mod_dir> receives the patched copies. Then:

    diff -u --label a/tools_src/tools/<f>.py --label b/tools_src/tools/<f>.py \\
        <orig_dir>/<f>.py <mod_dir>/<f>.py > patches/<f>_cache.patch

Repo files use CRLF line endings; this script preserves them (a patch
that rewrote the whole file's line endings would be unreviewable).
"""

import os
import sys

FILES = ("map_import.py", "model_convert.py", "visual_bundle.py")


def replace(text, old, new, name):
    # Callers pass text with \n; repo files are CRLF, so convert anchors.
    old = old.replace("\n", "\r\n")
    new = new.replace("\n", "\r\n")
    n = text.count(old)
    assert n == 1, "%s: anchor matched %d times (want 1)" % (name, n)
    return text.replace(old, new)


def apply_all(orig_dir, mod_dir):
    texts = {}
    for fn in FILES:
        with open(os.path.join(orig_dir, fn), encoding="utf-8", newline="") as f:
            texts[fn] = f.read()

    # ---------------------------------------------------------------- map_import
    t = texts["map_import.py"]
    t = replace(t, '''    usings, bodies, keys = [], [], []
    pack_usings = []
    for pp in project_paths:
        proj = M.load_project(pp)
        tmp = tempfile.mkdtemp(prefix="bwimp_")
        try:
            if not build_pack(proj, True, tmp):
                raise SystemExit("build failed: %s" % pp)
            gp = os.path.join(tmp, "scripts", "zm_blackwing_import_%s.gsc" % proj["map"])
            text = open(gp, encoding="utf-8").read()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        pu = [line for line in text.splitlines() if line.startswith("#using")]''',
'''    usings, bodies, keys = [], [], []
    pack_usings = []
    # --- incremental build cache (map_build_cache.py, 2026-12-01) --------
    # Reuse a pack's cached GSC when the project JSON + builder code are
    # unchanged and the cached file still hashes OK. Any miss, any error,
    # or a missing map_build_cache.py falls back to a full build_pack.
    # Requires map_build_cache.py next to map_import.py (same tools dir).
    # NOTE: a cache hit skips build_pack's side effects (_plan.json +
    # mod.json writes into the temp dir); those files already exist with
    # identical content from the first build of this fingerprint.
    try:
        import map_build_cache as _MBC
        _cache = _MBC.CacheManifest(_MBC.manifest_path_for(bundle_dir(name)))
        _versions = _MBC.default_tool_versions(
            [os.path.abspath(__file__), getattr(M, "__file__", None)])
        _pack_cache_dir = os.path.join(bundle_dir(name), ".bw_pack_cache")
        os.makedirs(_pack_cache_dir, exist_ok=True)
    except Exception as _cache_err:  # noqa: BLE001 - cache must never break a build
        _cache = None
        log("build cache disabled (%s)" % _cache_err)
    for pp in project_paths:
        proj = M.load_project(pp)
        _pack_key = _pack_fp = None
        _hit = False
        _why = "cache disabled"
        if _cache is not None:
            try:
                _pack_key = _MBC.pack_key_for(pp, proj)
                _pack_fp = _MBC.fingerprint(pp, None, _versions)
                _hit, _why, _ent = _cache.check_pack(_pack_key, _pack_fp)
            except (OSError, ValueError) as _exc:
                _hit, _why, _ent = False, "fingerprint failed (%s)" % _exc, None
            if _hit:
                log("pack %s SKIPPED (unchanged, cached GSC verified)" % _pack_key)
                text = open(_ent["gsc_path"], encoding="utf-8").read()
        if not _hit:
            if _cache is not None:
                log("pack %s REBUILT (%s)" % (_pack_key, _why))
            tmp = tempfile.mkdtemp(prefix="bwimp_")
            try:
                if not build_pack(proj, True, tmp):
                    raise SystemExit("build failed: %s" % pp)
                gp = os.path.join(tmp, "scripts", "zm_blackwing_import_%s.gsc" % proj["map"])
                text = open(gp, encoding="utf-8").read()
                if _cache is not None and _pack_fp is not None:
                    _cached_gp = os.path.join(
                        _pack_cache_dir, "zm_blackwing_import_%s.gsc" % proj["map"])
                    with open(_cached_gp, "w", encoding="utf-8", newline="\\n") as _f:
                        _f.write(text)
                    _cache.record_pack(_pack_key, _pack_fp, _cached_gp)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        pu = [line for line in text.splitlines() if line.startswith("#using")]''',
              "map_import: build_bundle cache check")
    t = replace(t, '''    d = bundle_dir(name)
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)''',
'''    if _cache is not None:
        _cache.save()
    d = bundle_dir(name)
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)''',
              "map_import: save pack manifest after loop")
    texts["map_import.py"] = t

    # ------------------------------------------------------------- model_convert
    t = texts["model_convert.py"]
    t = replace(t, '''def convert(bundle, rooms=None, lods=None, max_tex=2048, dds=True, cast=True, out=None, log=print):''',
'''# --- incremental build cache (map_build_cache.py, 2026-12-01) ------------
# Helpers for the per-room cache in convert() below. A room is skipped
# only when its fingerprint matches AND every recorded output still
# exists and hashes OK (map_build_cache verifies, never trusts blindly).
# The summary row for a skipped room is rebuilt from its cached
# mesh.json / material.json / collision.json -- no convert_room call.

def _room_output_paths(out_root, rid):
    """All files convert_room wrote for one room (room dir + its textures)."""
    paths = []
    room_dir = os.path.join(out_root, rid)
    if os.path.isdir(room_dir):
        for dp, _dn, fs in os.walk(room_dir):
            paths.extend(os.path.join(dp, fn) for fn in sorted(fs))
    try:
        mat = json.load(open(os.path.join(room_dir, "material.json"), encoding="utf-8"))
    except (OSError, ValueError):
        mat = {}
    rels = []
    for m in mat.get("materials", []):
        for slot in ("colour", "nog"):
            tex = (m.get("textures") or {}).get(slot) or {}
            rels.extend(tex.get(k) for k in ("png", "dds") if tex.get(k))
        for slot in (m.get("extra_slots") or {}).values():
            if isinstance(slot, dict):
                rels.extend(slot.get(k) for k in ("png", "dds") if slot.get(k))
    for rel in rels:
        p = os.path.join(out_root, rel)
        if os.path.isfile(p) and p not in paths:
            paths.append(p)
    return paths


def _cached_room_row(out_root, room):
    """Rebuild convert_room's summary row from cached room files.

    Returns None when any cached file is missing/unreadable (the caller
    must then rebuild the room instead of trusting the cache).
    """
    rid = room["room"]
    room_dir = os.path.join(out_root, rid)
    try:
        mesh = json.load(open(os.path.join(room_dir, "mesh.json"), encoding="utf-8"))
        mat = json.load(open(os.path.join(room_dir, "material.json"), encoding="utf-8"))
        col = json.load(open(os.path.join(room_dir, "collision.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return None
    lod_rows = mesh.get("lods") or []
    if not lod_rows:
        return None
    uv_problems = sum(1 for s in lod_rows[0].get("surfaces", [])
                      if not (s.get("uv_check") or {}).get("ok", True))
    return {"model": mesh.get("name", "bw_%s" % rid), "room": rid,
            "lods": [(r.get("tris", 0), r.get("verts", 0)) for r in lod_rows],
            "surfaces": len(lod_rows[0].get("surfaces", [])),
            "materials": len(mat.get("materials", [])),
            "collision_boxes": len(col.get("data", [])),
            "uv_problems": uv_problems}


def convert(bundle, rooms=None, lods=None, max_tex=2048, dds=True, cast=True, out=None, log=print):''',
              "model_convert: cache helpers before convert()")
    t = replace(t, '''    _TEX_DONE.clear()
    _BC7_JOBS.clear()
    t0 = time.time()
    rows = []
    for room in man["rooms"]:
        if rooms and room["room"] not in rooms:
            continue
        r = convert_room(bundle, room, out, lods, max_tex, dds, cast, log)
        if r:
            rows.append(r)
            log("  %-22s LOD tris %s  surfaces %d  materials %d  collision boxes %d%s" % (
                r["room"], "/".join(str(t) for t, _v in r["lods"]), r["surfaces"], r["materials"], r["collision_boxes"],
                "  UV problems %d" % r["uv_problems"] if r["uv_problems"] else ""))''',
'''    _TEX_DONE.clear()
    _BC7_JOBS.clear()
    t0 = time.time()
    # --- incremental build cache (map_build_cache.py, 2026-12-01) --------
    # Skips rooms whose room fingerprint + cached outputs verify OK.
    # A missing map_build_cache.py (or any cache error) disables the
    # cache; the build always proceeds. Requires map_build_cache.py
    # next to model_convert.py (same tools dir).
    try:
        import map_build_cache as _MBC
        _cache = _MBC.CacheManifest(_MBC.manifest_path_for(out))
        _versions = _MBC.default_tool_versions([os.path.abspath(__file__)])
    except Exception as _cache_err:  # noqa: BLE001 - cache must never break a build
        _cache = None
        log("room cache disabled (%s)" % _cache_err)
    rows = []
    for room in man["rooms"]:
        if rooms and room["room"] not in rooms:
            continue
        _rkey = _rfp = None
        _rhit = False
        _rwhy = "cache disabled"
        if _cache is not None:
            try:
                _rkey = "%s:%s" % (man.get("project", os.path.basename(os.path.normpath(bundle))),
                                   room["room"])
                _rfp = _MBC.fingerprint_room(
                    room, os.path.join(bundle, room["mesh"]["file"]), _versions)
                _rhit, _rwhy, _rent = _cache.check_room(_rkey, _rfp)
            except (OSError, ValueError, KeyError) as _exc:
                _rhit, _rwhy = False, "fingerprint failed (%s)" % _exc
            if _rhit:
                r = _cached_room_row(out, room)
                if r is not None:
                    rows.append(r)
                    log("  %-22s SKIPPED (unchanged, cached outputs verified)" % r["room"])
                    continue
                _rhit, _rwhy = False, "cached room files unreadable"
        if _cache is not None and not _rhit:
            log("  %-22s REBUILT (%s)" % (room["room"], _rwhy))
        r = convert_room(bundle, room, out, lods, max_tex, dds, cast, log)
        if r:
            rows.append(r)
            if _cache is not None and _rfp is not None:
                _cache.record_room(_rkey, _rfp, _room_output_paths(out, room["room"]))
            log("  %-22s LOD tris %s  surfaces %d  materials %d  collision boxes %d%s" % (
                r["room"], "/".join(str(t) for t, _v in r["lods"]), r["surfaces"], r["materials"], r["collision_boxes"],
                "  UV problems %d" % r["uv_problems"] if r["uv_problems"] else ""))''',
              "model_convert: room cache check in convert()")
    t = replace(t, '''    size = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _d, fs in os.walk(out) for fn in fs)''',
'''    if _cache is not None:
        _cache.save()
    size = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _d, fs in os.walk(out) for fn in fs)''',
              "model_convert: save room manifest after loop")
    texts["model_convert.py"] = t

    # ------------------------------------------------------------- visual_bundle
    t = texts["visual_bundle.py"]
    t = replace(t, '''    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "rooms"))''',
'''    # --- incremental build cache (map_build_cache.py, 2026-12-01) --------
    # The old code deleted the whole output dir on every export, so even
    # unchanged textures were re-copied. Now the output dir is kept,
    # stale room dirs are removed, and textures are copied only when
    # changed (copy_texture_if_changed: byte-identical dests are skipped).
    # Room OBJ/MTL files are still rewritten every export -- the expensive
    # convert stage is what the room cache (model_convert patch) saves.
    # Missing map_build_cache.py falls back to the old wipe-and-recopy.
    try:
        import map_build_cache as _MBC
    except ImportError:
        _MBC = None
    if _MBC is None:
        if os.path.isdir(out):
            shutil.rmtree(out)
        os.makedirs(os.path.join(out, "rooms"))
        _tex_cache = None
    else:
        os.makedirs(os.path.join(out, "rooms"), exist_ok=True)
        for _old in os.listdir(os.path.join(out, "rooms")):
            _oldp = os.path.join(out, "rooms", _old)
            if os.path.isdir(_oldp) and _old not in by_room:
                shutil.rmtree(_oldp)
        _tex_cache = _MBC.CacheManifest(_MBC.manifest_path_for(out))''',
              "visual_bundle: keep output dir, drop stale rooms")
    t = replace(t, '''    copied, missing = [], []
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    for path, alias in aliases.items():
        if os.path.isfile(path):
            if textures:
                shutil.copy2(path, os.path.join(out, "textures", alias))
            copied.append(alias)
        else:
            missing.append(path)''',
'''    copied, missing = [], []
    skipped_tex = 0
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    for path, alias in aliases.items():
        if os.path.isfile(path):
            if textures:
                if _MBC is not None:
                    if _MBC.copy_texture_if_changed(
                            path, os.path.join(out, "textures", alias)) == "skipped":
                        skipped_tex += 1
                    _tex_cache.record_texture(os.path.join(out, "textures", alias), path)
                else:
                    shutil.copy2(path, os.path.join(out, "textures", alias))
            copied.append(alias)
        else:
            missing.append(path)
    if _MBC is not None:
        _tex_cache.save()
        log("  textures: %d copied, %d skipped (identical)" % (len(copied) - skipped_tex, skipped_tex))''',
              "visual_bundle: skip identical texture copies")
    texts["visual_bundle.py"] = t

    os.makedirs(mod_dir, exist_ok=True)
    for fn in FILES:
        with open(os.path.join(mod_dir, fn), "w", encoding="utf-8", newline="") as f:
            f.write(texts[fn])
    return texts


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: apply_patches.py <orig_dir> <mod_dir>", file=sys.stderr)
        return 2
    apply_all(argv[0], argv[1])
    print("patched copies written to %s" % argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
