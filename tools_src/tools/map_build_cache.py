"""map_build_cache.py -- incremental build cache for the Blackwing Station map build.

Why this exists
---------------
The map build chain re-does unchanged work on every run (verified in the
repo files at 2026-12-01, see README.md "Grounded findings"):

* ``map_import.py:build_bundle`` (~line 5542) calls ``build_pack`` for EVERY
  project on every bundle build; ``build_pack`` (~line 5167) re-runs
  ``fit_rooms`` + ``derive_plan`` + ``gen_import_gsc`` and writes a temp dir
  each time. No fingerprint, no reuse.
* ``visual_bundle.py:export_obj`` (~line 543): ``if os.path.isdir(out):
  shutil.rmtree(out)`` then rewrites every room OBJ/MTL and re-copies every
  texture with ``shutil.copy2``, even when source mesh and project are
  unchanged.
* ``model_convert.py:convert_room`` re-converts every room every run;
  ``convert_textures`` has an in-process-only ``_TEX_DONE`` cache, cleared
  at the top of every ``convert()`` call -- nothing survives across runs.

This module is the standalone, stdlib-only cache those three stages can
share. It does NOT build anything itself and does NOT touch BO7: it only
answers "is this input unchanged since the last successful build, and are
the cached outputs still byte-identical to what was recorded?" The real
builders (``build_pack``, ``convert_room``, ``export_obj``) stay where they
are; the patches in ``patches/`` wire this module in front of them.

What a fingerprint covers
--------------------------
``fingerprint(project_json_path, source_mesh_path, tool_versions)`` is a
stable SHA-256 over, in order:

1. the project file's bytes (chunked, whole file -- projects are small),
2. the source mesh identity (see below),
3. a canonical JSON of ``tool_versions`` (sorted keys), which by default
   includes the SHA-256 of *this* module file, so editing the cache logic
   itself invalidates every entry. Callers should add the builder file
   (``map_import.py`` / ``model_convert.py`` / ``visual_bundle.py``) via
   :func:`tool_versions_for` so a builder edit also invalidates the cache.

Source-mesh hashing -- the honest trade-off
-------------------------------------------
Mesh files (OBJ) can be huge. The default rule:

* file <= ``FULL_HASH_MAX_BYTES`` (default 64 MiB): the whole file is
  hashed in 1 MiB chunks. Exact -- and the identity is content-only
  (SHA-256), so rewriting a file with byte-identical content does NOT
  invalidate the cache. That matters: ``visual_bundle`` rewrites room
  OBJs on every export, and a mere rewrite must not defeat the room cache.
* file larger: ``size + mtime_ns + SHA-256(first 1 MiB + last 1 MiB)``.
  This is a *sampling* fingerprint, not a full hash. It will miss an edit
  that changes only the middle of the file AND preserves both the byte size
  and the nanosecond mtime -- which in practice means deliberate tampering
  (a normal editor save changes mtime_ns). Pass ``full_hash=True``
  (CLI ``--full-hash``) to hash the whole file regardless of size and
  remove the risk entirely, at the cost of reading the whole mesh on every
  fingerprint check. The CLI prints which mode was used for each mesh.

Never trusted blindly
---------------------
A cache *hit* is only accepted after every recorded output file is
re-hashed and matches the hash stored in the manifest. A missing, edited,
or truncated cached file is a miss, never a silent reuse. A corrupt
manifest is backed up (``.corrupt-<timestamp>``) and treated as empty.

Manifest format (version 1)
---------------------------
One JSON file next to the output, by default
``<out>/.bw_build_cache.json``::

    {"format": "bw_build_cache", "version": 1,
     "packs": {pack_key: {"fingerprint": ..., "gsc_path": ...,
                          "gsc_sha256": ..., "gsc_bytes": ..., "updated": ...}},
     "rooms": {room_key: {"fingerprint": ...,
                          "outputs": [{"path": ..., "sha256": ..., "bytes": ...}],
                          "updated": ...}},
     "textures": {dest_path: {"src_sha256": ..., "src_bytes": ...,
                              "src_mtime_ns": ..., "updated": ...}}}

Keys are stable identifiers, never absolute paths where avoidable:
packs keyed by project map name (``proj["map"]``) falling back to the
project file's basename; rooms keyed by ``"<pack>:<room_id>"``.

Nothing here makes BO7 load new BO3 models in-game. This only skips
rebuilding work that is already built. See README.md.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import time

__version__ = "1.0.0"

MANIFEST_NAME = ".bw_build_cache.json"
MANIFEST_FORMAT = "bw_build_cache"
MANIFEST_VERSION = 1

#: Meshes at or below this size are always fully hashed (64 MiB).
FULL_HASH_MAX_BYTES = 64 * 1024 * 1024
#: Bytes hashed from each end of a large mesh in sampling mode.
EDGE_CHUNK_BYTES = 1024 * 1024
#: Chunk size for streaming hashes.
_HASH_CHUNK = 1024 * 1024


# --------------------------------------------------------------------------
# hashing helpers
# --------------------------------------------------------------------------

def sha256_file(path, full=True, edge_bytes=None):
    """SHA-256 of a file.

    ``full=True`` (default): the whole file, streamed in 1 MiB chunks.
    ``full=False``: sampling mode -- SHA-256 of ``first edge_bytes +
    last edge_bytes`` only. The caller must record size+mtime alongside
    it; see :func:`mesh_identity`. Returns the hex digest.
    """
    if edge_bytes is None:
        edge_bytes = EDGE_CHUNK_BYTES
    h = hashlib.sha256()
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        if full or size <= 2 * edge_bytes:
            while True:
                chunk = f.read(_HASH_CHUNK)
                if not chunk:
                    break
                h.update(chunk)
        else:
            h.update(f.read(edge_bytes))
            f.seek(max(0, size - edge_bytes))
            h.update(f.read(edge_bytes))
    return h.hexdigest()


def file_identity(path, full_hash=False, edge_bytes=None):
    """Identity dict for one file: size, sha256, and (sampled mode only) mtime.

    Always a full hash unless ``full_hash`` is False *and* the file is
    larger than :data:`FULL_HASH_MAX_BYTES`, in which case the sha is the
    edge-sample hash and ``"mode"`` is ``"sampled"`` (see module docstring
    for the trade-off) and ``"mtime_ns"`` is included, because the edge
    hash alone does not cover the middle of the file. In full mode the
    identity is content-only (no mtime): a byte-identical rewrite must
    not invalidate the cache.
    """
    if edge_bytes is None:
        edge_bytes = EDGE_CHUNK_BYTES
    size = os.path.getsize(path)
    mtime_ns = os.stat(path).st_mtime_ns
    if full_hash or size <= FULL_HASH_MAX_BYTES:
        return {"path": os.path.basename(path), "bytes": size,
                "sha256": sha256_file(path, full=True), "mode": "full"}
    return {"path": os.path.basename(path), "bytes": size,
            "mtime_ns": mtime_ns,
            "sha256": sha256_file(path, full=False, edge_bytes=edge_bytes),
            "mode": "sampled"}


def tool_versions_for(paths):
    """``{basename: sha256}`` for builder/tool files, for fingerprinting.

    Missing files are skipped (recorded nowhere -- a missing builder file
    is the caller's problem, not a cache input). The hash is always full:
    tool files are small.
    """
    out = {}
    for p in paths or []:
        if p and os.path.isfile(p):
            out[os.path.basename(p)] = sha256_file(p, full=True)
    return out


def default_tool_versions(extra_paths=None):
    """Tool versions for this module plus any extra builder files."""
    versions = {"map_build_cache.py": sha256_file(os.path.abspath(__file__), full=True)}
    versions.update(tool_versions_for(extra_paths or []))
    return versions


def canonical_json(obj):
    """Deterministic JSON bytes: sorted keys, no whitespace variance."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


# --------------------------------------------------------------------------
# fingerprints
# --------------------------------------------------------------------------

def fingerprint(project_json_path, source_mesh_path=None, tool_versions=None,
                full_hash=False):
    """Stable SHA-256 fingerprint for one map project.

    Covers: project file bytes + source-mesh identity + tool versions.
    ``source_mesh_path`` may be None (project has no mesh yet) -- the
    fingerprint then records ``"no-mesh"`` instead of mesh bytes, so adding
    a mesh later correctly changes the fingerprint. ``tool_versions`` may
    be None (defaults to :func:`default_tool_versions`, i.e. this module's
    own hash) or a dict such as ``tool_versions_for([map_import_path])``.

    Returns the hex digest. Raises ``FileNotFoundError`` for a missing
    project file and ``FileNotFoundError`` for a missing mesh file -- a
    missing input must never silently fingerprint as "unchanged".
    """
    if not os.path.isfile(project_json_path):
        raise FileNotFoundError("project not found: %s" % project_json_path)
    h = hashlib.sha256()
    h.update(b"bw-pack-v1\0")
    h.update(sha256_file(project_json_path, full=True).encode("ascii"))
    if source_mesh_path is None:
        h.update(b"no-mesh")
    else:
        if not os.path.isfile(source_mesh_path):
            raise FileNotFoundError("source mesh not found: %s" % source_mesh_path)
        ident = file_identity(source_mesh_path, full_hash=full_hash)
        h.update(canonical_json(ident))
    versions = tool_versions if tool_versions is not None else default_tool_versions()
    h.update(canonical_json(versions))
    return h.hexdigest()


def fingerprint_room(room, mesh_file_path=None, tool_versions=None,
                     full_hash=False):
    """Stable SHA-256 fingerprint for one room of a visual bundle.

    ``room`` is the room dict from a bundle ``manifest.json`` (id, level,
    transform, materials, mesh path, ...). The fingerprint covers the
    canonical JSON of that dict (with the ``mesh`` file entry normalised
    to its basename, so moving the bundle does not invalidate the cache)
    plus the room mesh file's identity, plus tool versions.

    ``mesh_file_path`` may be None when the caller has no mesh file to
    hash (e.g. the room dict alone changed) -- the room dict still covers
    the transform/materials, but a mesh-only edit would then be missed;
    callers should pass the mesh file whenever it exists.
    """
    h = hashlib.sha256()
    h.update(b"bw-room-v1\0")
    room_copy = dict(room or {})
    mesh = room_copy.get("mesh") or {}
    if isinstance(mesh, dict):
        mesh = dict(mesh)
        for k in ("file", "mtl"):
            if mesh.get(k):
                mesh[k] = os.path.basename(str(mesh[k]))
        room_copy["mesh"] = mesh
    elif isinstance(mesh, str) and mesh:
        # Plain string mesh path ("rooms/r01/r01.obj"): normalise to its
        # basename too, so moving the bundle does not invalidate the cache.
        room_copy["mesh"] = os.path.basename(mesh)
    h.update(canonical_json(room_copy))
    if mesh_file_path is None:
        h.update(b"no-mesh")
    else:
        if not os.path.isfile(mesh_file_path):
            raise FileNotFoundError("room mesh not found: %s" % mesh_file_path)
        h.update(canonical_json(file_identity(mesh_file_path, full_hash=full_hash)))
    versions = tool_versions if tool_versions is not None else default_tool_versions()
    h.update(canonical_json(versions))
    return h.hexdigest()


def fingerprint_texture(src_path, full_hash=False):
    """Identity dict for one texture source file (full hash; textures are small)."""
    return file_identity(src_path, full_hash=True)


# --------------------------------------------------------------------------
# texture skip (visual_bundle.py)
# --------------------------------------------------------------------------

def texture_is_identical(src_path, dest_path, check="sha"):
    """True if ``dest_path`` already holds an identical copy of ``src_path``.

    ``check="sha"`` (default, authoritative): same byte size AND same
    SHA-256. ``check="fast"``: same byte size AND same mtime_ns -- cheaper
    (no read of either file) but weaker: a same-size edit that preserves
    mtime would be missed, so "fast" is only for a first-pass probe and
    must not be the sole gate for a release build. A missing dest, or a
    missing src (raises ``FileNotFoundError``), is never "identical".
    """
    if not os.path.isfile(src_path):
        raise FileNotFoundError("texture source not found: %s" % src_path)
    if not os.path.isfile(dest_path):
        return False
    if os.path.getsize(src_path) != os.path.getsize(dest_path):
        return False
    if check == "fast":
        return os.stat(src_path).st_mtime_ns == os.stat(dest_path).st_mtime_ns
    if check != "sha":
        raise ValueError("unknown check mode: %r (want 'sha' or 'fast')" % check)
    return sha256_file(src_path) == sha256_file(dest_path)


def copy_texture_if_changed(src_path, dest_path, check="sha", log=None):
    """Copy ``src_path`` -> ``dest_path`` unless dest is already identical.

    Returns ``"copied"`` or ``"skipped"``. Creates the dest directory.
    Uses :func:`texture_is_identical`, so a skip means byte-identical
    (``check="sha"``) -- never a blind mtime guess. ``shutil.copy2``
    preserves the source mtime on a real copy, so a later "fast" probe
    still works.
    """
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    if texture_is_identical(src_path, dest_path, check=check):
        if log:
            log("  texture skipped (identical): %s" % os.path.basename(dest_path))
        return "skipped"
    shutil.copy2(src_path, dest_path)
    if log:
        log("  texture copied: %s" % os.path.basename(dest_path))
    return "copied"


# --------------------------------------------------------------------------
# manifest
# --------------------------------------------------------------------------

def manifest_path_for(out_dir):
    """Manifest path for an output directory: ``<out>/.bw_build_cache.json``."""
    return os.path.join(out_dir, MANIFEST_NAME)


class CacheManifest:
    """One JSON manifest file: pack + room + texture cache entries.

    All lookups verify recorded outputs by re-hashing them. A hit is
    only returned when every recorded output exists and hashes match.
    """

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.data = {"format": MANIFEST_FORMAT, "version": MANIFEST_VERSION,
                     "packs": {}, "rooms": {}, "textures": {}}
        self.corrupt = False
        self.load()

    # -- load / save ------------------------------------------------------
    def load(self):
        if not os.path.isfile(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or data.get("format") != MANIFEST_FORMAT:
                raise ValueError("not a %s manifest" % MANIFEST_FORMAT)
            for key in ("packs", "rooms", "textures"):
                if not isinstance(data.get(key), dict):
                    data[key] = {}
            self.data = data
        except (OSError, ValueError) as exc:
            # Never crash a build over a bad manifest: back it up, start empty.
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = "%s.corrupt-%s" % (self.path, stamp)
            try:
                shutil.copy2(self.path, backup)
            except OSError:
                backup = "(backup failed)"
            self.corrupt = True
            self.data = {"format": MANIFEST_FORMAT, "version": MANIFEST_VERSION,
                         "packs": {}, "rooms": {}, "textures": {}}
            self._corrupt_note = "corrupt manifest %s (%s); backed up to %s, starting empty" % (
                self.path, exc, backup)

    @property
    def corrupt_note(self):
        return getattr(self, "_corrupt_note", "")

    def save(self):
        """Atomic save: write temp file in the same directory, os.replace."""
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = "%s.tmp-%d" % (self.path, os.getpid())
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(self.data, f, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, self.path)

    # -- packs ------------------------------------------------------------
    def check_pack(self, pack_key, fp):
        """Return ``(hit, reason, entry)`` for a pack fingerprint.

        Hit only if the fingerprint matches AND the recorded GSC file
        still exists and still hashes to the recorded SHA-256.
        """
        entry = self.data["packs"].get(pack_key)
        if entry is None:
            return False, "no cache entry", None
        if entry.get("fingerprint") != fp:
            return False, "fingerprint changed", entry
        gsc = entry.get("gsc_path")
        if not gsc or not os.path.isfile(gsc):
            return False, "cached GSC missing: %s" % gsc, entry
        want = entry.get("gsc_sha256")
        if want and sha256_file(gsc) != want:
            return False, "cached GSC changed on disk (hash mismatch)", entry
        return True, "unchanged", entry

    def record_pack(self, pack_key, fp, gsc_path, inputs=None):
        """Record a freshly built pack GSC. Returns the entry dict.
        inputs: snapshot_inputs() of the build (12-01 merge); check_pack_full re-verifies every one."""
        entry = {"fingerprint": fp, "gsc_path": os.path.abspath(gsc_path),
                 "gsc_sha256": sha256_file(gsc_path),
                 "gsc_bytes": os.path.getsize(gsc_path),
                 "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
        if inputs is not None:
            entry["inputs"] = inputs
        self.data["packs"][pack_key] = entry
        return entry

    # -- rooms ------------------------------------------------------------
    def check_room(self, room_key, fp):
        """Return ``(hit, reason, entry)`` for a room fingerprint.

        Hit only if the fingerprint matches AND every recorded output
        file still exists and still hashes to its recorded SHA-256.
        """
        entry = self.data["rooms"].get(room_key)
        if entry is None:
            return False, "no cache entry", None
        if entry.get("fingerprint") != fp:
            return False, "fingerprint changed", entry
        outputs = entry.get("outputs") or []
        if not outputs:
            return False, "cache entry has no recorded outputs", entry
        for out in outputs:
            p = out.get("path")
            if not p or not os.path.isfile(p):
                return False, "cached output missing: %s" % p, entry
            if out.get("sha256") and sha256_file(p) != out["sha256"]:
                return False, "cached output changed on disk: %s" % p, entry
        return True, "unchanged", entry

    def record_room(self, room_key, fp, output_paths):
        """Record a freshly converted room and its output files."""
        outputs = []
        for p in output_paths or []:
            ap = os.path.abspath(p)
            if os.path.isfile(ap):
                outputs.append({"path": ap, "sha256": sha256_file(ap),
                                "bytes": os.path.getsize(ap)})
        entry = {"fingerprint": fp, "outputs": outputs,
                 "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.data["rooms"][room_key] = entry
        return entry

    # -- textures ---------------------------------------------------------
    def check_texture(self, dest_path, src_path):
        """True if the manifest says this dest already holds this src.

        Still verifies by size+sha against the live files -- the manifest
        entry alone is never trusted.
        """
        entry = self.data["textures"].get(os.path.abspath(dest_path))
        if not entry:
            return False
        try:
            ident = file_identity(src_path, full_hash=True)
        except OSError:
            return False
        if entry.get("src_sha256") != ident["sha256"]:
            return False
        return texture_is_identical(src_path, dest_path, check="sha")

    def record_texture(self, dest_path, src_path):
        try:
            ident = file_identity(src_path, full_hash=True)
        except OSError:
            return None
        entry = {"src_sha256": ident["sha256"], "src_bytes": ident["bytes"],
                 "src_mtime_ns": ident.get("mtime_ns"),
                 "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.data["textures"][os.path.abspath(dest_path)] = entry
        return entry

    # -- maintenance ------------------------------------------------------
    def prune_missing(self):
        """Drop entries whose recorded outputs no longer exist. Returns count."""
        dropped = 0
        for key in list(self.data["packs"]):
            gsc = self.data["packs"][key].get("gsc_path")
            if not gsc or not os.path.isfile(gsc):
                del self.data["packs"][key]
                dropped += 1
        for key in list(self.data["rooms"]):
            outs = self.data["rooms"][key].get("outputs") or []
            if not outs or any(not os.path.isfile(o.get("path", "")) for o in outs):
                del self.data["rooms"][key]
                dropped += 1
        for key in list(self.data["textures"]):
            if not os.path.isfile(key):
                del self.data["textures"][key]
                dropped += 1
        return dropped


# --------------------------------------------------------------------------
# project helpers
# --------------------------------------------------------------------------

def pack_key_for(project_path, project=None):
    """Stable pack key: ``proj["map"]`` if present, else project basename."""
    if project is None:
        try:
            with open(project_path, encoding="utf-8") as f:
                project = json.load(f)
        except (OSError, ValueError):
            project = {}
    name = (project or {}).get("map")
    if name:
        return str(name)
    return os.path.splitext(os.path.basename(project_path))[0]


def project_rooms(project):
    """Room list from a project dict: ``proj["rooms"]`` (list of dicts)."""
    rooms = (project or {}).get("rooms") or []
    return [r for r in rooms if isinstance(r, dict)]


def room_key_for(pack_key, room):
    return "%s:%s" % (pack_key, room.get("id") or room.get("room") or "?")


def source_mesh_for(project_path, project=None):
    """Best-guess source mesh path for a project, or None.

    Checks ``proj["source_mesh"]``, ``proj["import"]["source_mesh"]``,
    then a ``<map>.obj`` next to the project file. Returns None when
    nothing exists -- the fingerprint then records "no-mesh".
    """
    if project is None:
        try:
            with open(project_path, encoding="utf-8") as f:
                project = json.load(f)
        except (OSError, ValueError):
            return None
    for cand in (project.get("source_mesh"),
                 (project.get("import") or {}).get("source_mesh")):
        if cand and os.path.isfile(cand):
            return cand
        if cand and os.path.isfile(os.path.join(os.path.dirname(project_path), cand)):
            return os.path.join(os.path.dirname(project_path), cand)
    base = os.path.splitext(project_path)[0] + ".obj"
    if os.path.isfile(base):
        return base
    return None


# --------------------------------------------------------------------------
# synthetic builder (stand-in until the patches are merged)
# --------------------------------------------------------------------------

def synthetic_build_pack(project_path, out_dir, work_ms=0):
    """Stand-in for ``map_import.build_pack``: real file work, no BO7.

    Reads the project, counts triangles in each room mesh (or synthesises
    counts from the room dict when no mesh file exists), and writes a
    deterministic GSC-like file ``<out>/<pack>.gsc``. ``work_ms`` adds an
    optional sleep per pack to stand in for ``fit_rooms``/``gen_import_gsc``
    CPU cost in timing demos -- it is labelled simulation, not a real
    build, wherever it is used (see benchmark/benchmark.py).
    Returns the GSC path.
    """
    with open(project_path, encoding="utf-8") as f:
        project = json.load(f)
    pack_key = pack_key_for(project_path, project)
    os.makedirs(out_dir, exist_ok=True)
    lines = ["// synthetic pack %s (stand-in for build_pack output)" % pack_key,
             "// project sha %s" % sha256_file(project_path)]
    total_tris = 0
    for room in project_rooms(project):
        rid = room.get("id") or room.get("room") or "?"
        mesh = room.get("mesh") or room.get("obj") or ""
        tris = 0
        if mesh:
            mp = mesh if os.path.isfile(mesh) else os.path.join(
                os.path.dirname(project_path), mesh)
            if os.path.isfile(mp):
                tris = count_obj_tris(mp)
        if not tris:
            tris = int(room.get("tris") or 0)
        total_tris += tris
        lines.append("room %s tris %d" % (rid, tris))
    lines.append("// total_tris %d" % total_tris)
    if work_ms:
        time.sleep(work_ms / 1000.0)
    gsc_path = os.path.join(out_dir, "%s.gsc" % pack_key)
    with open(gsc_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return gsc_path


def synthetic_build_room(pack_key, room, bundle_dir, out_dir, work_ms=0):
    """Stand-in for ``model_convert.convert_room``: real file work, no BO7.

    Reads the room mesh OBJ (if present), writes ``<out>/<room>/mesh.json``
    + ``<out>/<room>/material.json`` derived from the mesh, and returns
    the list of output paths. ``work_ms`` optionally simulates LOD work.
    """
    rid = room.get("id") or room.get("room") or "?"
    room_dir = os.path.join(out_dir, rid)
    os.makedirs(room_dir, exist_ok=True)
    mesh = room.get("mesh") or room.get("obj") or ""
    tris = 0
    verts = 0
    if mesh:
        mp = mesh if os.path.isfile(mesh) else os.path.join(bundle_dir, mesh)
        if os.path.isfile(mp):
            tris = count_obj_tris(mp)
            verts = count_obj_verts(mp)
    if not tris:
        tris = int(room.get("tris") or 0)
        verts = int(room.get("verts") or tris * 3)
    if work_ms:
        time.sleep(work_ms / 1000.0)
    mesh_json = {"room": rid, "pack": pack_key, "tris": tris, "verts": verts,
                 "transform": room.get("transform"),
                 "materials": room.get("materials", [])}
    mat_json = {"room": rid, "materials": room.get("materials", [])}
    paths = []
    for name, payload in (("mesh.json", mesh_json), ("material.json", mat_json)):
        p = os.path.join(room_dir, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=1, sort_keys=True)
        paths.append(p)
    return paths


def count_obj_tris(obj_path):
    """Count ``f `` lines in an OBJ (cheap, streaming)."""
    n = 0
    with open(obj_path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("f "):
                n += 1
    return n


def count_obj_verts(obj_path):
    n = 0
    with open(obj_path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("v "):
                n += 1
    return n


# --------------------------------------------------------------------------
# cached build driver (what the patches call into)
# --------------------------------------------------------------------------

def run_cached_build(projects, out_dir, build_pack_fn=None,
                     build_room_fn=None, tool_versions=None, force=False,
                     status_only=False, full_hash=False, work_ms=0,
                     log=print):
    """Run a cached build over ``projects`` (project JSON paths).

    ``build_pack_fn(project_path, out_dir) -> gsc_path`` defaults to the
    synthetic stand-in; pass the real ``build_pack`` wrapper (see
    INTEGRATION.md / patches/) once merged. ``build_room_fn(pack_key,
    room, bundle_dir, out_dir) -> [output paths]`` defaults to the
    synthetic stand-in; pass a ``convert_room`` wrapper once merged.

    Returns a report dict: per-pack and per-room ``"skipped"`` /
    ``"rebuilt"`` decisions, reasons, and per-stage elapsed seconds.
    With ``status_only=True`` nothing is built or recorded -- the report
    says what WOULD be rebuilt. With ``force=True`` everything rebuilds.
    """
    t_start = time.perf_counter()
    os.makedirs(out_dir, exist_ok=True)
    manifest = CacheManifest(manifest_path_for(out_dir))
    if manifest.corrupt and log:
        log("WARNING: %s" % manifest.corrupt_note)
    build_pack_fn = build_pack_fn or (
        lambda pp, od: synthetic_build_pack(pp, od, work_ms=work_ms))
    build_room_fn = build_room_fn or (
        lambda pk, room, bd, od: synthetic_build_room(pk, room, bd, od, work_ms=work_ms))

    report = {"out_dir": os.path.abspath(out_dir),
              "manifest": manifest.path, "packs": [], "rooms": [],
              "status_only": bool(status_only), "force": bool(force),
              "timings": {}}
    t_fp = time.perf_counter()
    fp_seconds = 0.0
    pack_seconds = 0.0
    room_seconds = 0.0

    for project_path in projects:
        with open(project_path, encoding="utf-8") as f:
            project = json.load(f)
        pack_key = pack_key_for(project_path, project)
        mesh = source_mesh_for(project_path, project)
        t0 = time.perf_counter()
        fp = fingerprint(project_path, mesh, tool_versions, full_hash=full_hash)
        fp_seconds += time.perf_counter() - t0

        t0 = time.perf_counter()
        if force:
            hit, reason = False, "forced rebuild (--force)"
        elif status_only:
            hit, reason, _e = manifest.check_pack(pack_key, fp)
            reason = ("would skip (unchanged)" if hit
                      else "would rebuild: %s" % reason)
        else:
            hit, reason, _e = manifest.check_pack(pack_key, fp)
        if hit and not status_only:
            action = "SKIPPED"
        elif status_only:
            action = "WOULD SKIP" if hit else "WOULD REBUILD"
        else:
            action = "REBUILT"
        pack_seconds += time.perf_counter() - t0

        entry = {"pack": pack_key, "project": os.path.abspath(project_path),
                 "fingerprint": fp, "mesh": mesh, "action": action,
                 "reason": reason}
        if not hit and not status_only:
            t0 = time.perf_counter()
            gsc_path = build_pack_fn(project_path, out_dir)
            manifest.record_pack(pack_key, fp, gsc_path)
            entry["gsc"] = os.path.abspath(gsc_path)
            pack_seconds += time.perf_counter() - t0
        report["packs"].append(entry)
        if log:
            log("  pack %-22s %s (%s)" % (pack_key, action, reason))

        # -- rooms (per-room cache inside the same manifest) ---------------
        bundle_dir = os.path.dirname(project_path)
        for room in project_rooms(project):
            rid = room.get("id") or room.get("room") or "?"
            rkey = room_key_for(pack_key, room)
            mesh_file = None
            mesh_rel = room.get("mesh") or room.get("obj") or ""
            if mesh_rel:
                cand = mesh_rel if os.path.isfile(mesh_rel) else os.path.join(bundle_dir, mesh_rel)
                if os.path.isfile(cand):
                    mesh_file = cand
            t0 = time.perf_counter()
            rfp = fingerprint_room(room, mesh_file, tool_versions, full_hash=full_hash)
            fp_seconds += time.perf_counter() - t0
            t0 = time.perf_counter()
            if force:
                rhit, rreason = False, "forced rebuild (--force)"
            elif status_only:
                rhit, rreason, _e = manifest.check_room(rkey, rfp)
                rreason = ("would skip (unchanged)" if rhit
                           else "would rebuild: %s" % rreason)
            else:
                rhit, rreason, _e = manifest.check_room(rkey, rfp)
            if rhit and not status_only:
                raction = "SKIPPED"
            elif status_only:
                raction = "WOULD SKIP" if rhit else "WOULD REBUILD"
            else:
                raction = "REBUILT"
            room_seconds += time.perf_counter() - t0
            rent = {"pack": pack_key, "room": rid, "action": raction,
                    "reason": rreason, "fingerprint": rfp}
            if not rhit and not status_only:
                t0 = time.perf_counter()
                outputs = build_room_fn(pack_key, room, bundle_dir,
                                        os.path.join(out_dir, "rooms"))
                manifest.record_room(rkey, rfp, outputs)
                rent["outputs"] = [os.path.abspath(p) for p in outputs]
                room_seconds += time.perf_counter() - t0
            report["rooms"].append(rent)
            if log:
                log("    room %-20s %s (%s)" % (rid, raction, rreason))

    if not status_only:
        manifest.save()
    total = time.perf_counter() - t_start
    report["timings"] = {"fingerprint_s": round(fp_seconds, 3),
                         "pack_s": round(pack_seconds, 3),
                         "room_s": round(room_seconds, 3),
                         "total_s": round(total, 3)}
    report["summary"] = {
        "packs_skipped": sum(1 for p in report["packs"] if p["action"] == "SKIPPED"),
        "packs_rebuilt": sum(1 for p in report["packs"] if p["action"] == "REBUILT"),
        "rooms_skipped": sum(1 for r in report["rooms"] if r["action"] == "SKIPPED"),
        "rooms_rebuilt": sum(1 for r in report["rooms"] if r["action"] == "REBUILT"),
    }
    if log:
        log("  timings: fingerprint %.3fs pack %.3fs room %.3fs total %.3fs" % (
            fp_seconds, pack_seconds, room_seconds, total))
        log("  summary: packs %d skipped / %d rebuilt; rooms %d skipped / %d rebuilt" % (
            report["summary"]["packs_skipped"], report["summary"]["packs_rebuilt"],
            report["summary"]["rooms_skipped"], report["summary"]["rooms_rebuilt"]))
    return report


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_cli(argv=None):
    ap = argparse.ArgumentParser(
        prog="map_build_cache",
        description="Incremental build cache for the Blackwing map build "
                    "(packs, rooms, textures). Stdlib only, offline only.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("cache", help="build projects, skipping unchanged packs/rooms")
    c.add_argument("project", nargs="+", help="project JSON path(s)")
    c.add_argument("--out", default="bw_cache_out",
                   help="output dir (manifest lives here as .bw_build_cache.json)")
    c.add_argument("--force", action="store_true", help="rebuild everything")
    c.add_argument("--status", action="store_true",
                   help="report what WOULD be rebuilt; build nothing")
    c.add_argument("--full-hash", action="store_true",
                   help="fully hash large meshes instead of edge-sampling them")
    c.add_argument("--work-ms", type=int, default=0,
                   help="synthetic per-pack/per-room work in ms (timing demo only; "
                        "the real builders do real work instead)")
    c.add_argument("--tool-versions", default=None,
                   help="JSON dict of extra tool versions, e.g. "
                        "'{\"map_import.py\": \"<sha256>\"}'")

    f = sub.add_parser("fingerprint", help="print the fingerprint of one project")
    f.add_argument("project", help="project JSON path")
    f.add_argument("--mesh", default=None, help="source mesh path (default: auto-detect)")
    f.add_argument("--full-hash", action="store_true")
    f.add_argument("--tool-versions", default=None, help="JSON dict of extra tool versions")

    p = sub.add_parser("prune", help="drop manifest entries whose outputs no longer exist")
    p.add_argument("--out", default="bw_cache_out", help="output dir holding the manifest")

    return ap


def main(argv=None):
    ap = build_cli(argv)
    a = ap.parse_args(argv)
    versions = None
    if getattr(a, "tool_versions", None):
        try:
            versions = json.loads(a.tool_versions)
        except ValueError as exc:
            print("bad --tool-versions JSON: %s" % exc, file=sys.stderr)
            return 2
    if versions is None and a.cmd in ("cache", "fingerprint"):
        versions = default_tool_versions()

    if a.cmd == "fingerprint":
        mesh = a.mesh if a.mesh is not None else source_mesh_for(a.project)
        try:
            fp = fingerprint(a.project, mesh, versions, full_hash=a.full_hash)
        except FileNotFoundError as exc:
            print("ERROR: %s" % exc, file=sys.stderr)
            return 1
        ident = file_identity(mesh, full_hash=a.full_hash) if mesh else None
        print("project: %s" % a.project)
        print("mesh:    %s%s" % (mesh or "(none)",
                                 (" [%s hash]" % ident["mode"]) if ident else ""))
        print("sha256:  %s" % fp)
        return 0

    if a.cmd == "prune":
        man = CacheManifest(manifest_path_for(a.out))
        n = man.prune_missing()
        man.save()
        print("pruned %d dead entr%s from %s" % (n, "y" if n == 1 else "ies", man.path))
        return 0

    # cache
    t0 = time.perf_counter()
    report = run_cached_build(a.project, a.out, tool_versions=versions,
                              force=a.force, status_only=a.status,
                              full_hash=a.full_hash, work_ms=a.work_ms)
    print("cache %s: %d pack(s), %d room(s) in %.3fs -> %s" % (
        "status" if a.status else "build",
        len(report["packs"]), len(report["rooms"]),
        time.perf_counter() - t0, os.path.abspath(a.out)))
    return 0


# --------------------------------------------------------------------------
# 12-01 merge (claude-muse-d2): a cache hit can never ship a stale pack
# --------------------------------------------------------------------------
# Muse's pack key covered only the project file + map_import.py +
# map_maker_core.py. A pack's GSC also depends on bo3_room_to_bo7_geo (the
# loader TEMPLATE), map_audio / map_clear_replace / map_import_marker_checks /
# gsc_pool_check and every other tools module, and on data files (host probe
# navmesh, host_measured / deadzones / arenas json, built audio, ...). So:
#   * code_version(): ONE hash over every *.py / *.gsc / *.gsh / *.lua / *.csv
#     in the tools folder (names + bytes) + the Python version. Any tool or
#     template edit = every pack rebuilds.
#   * an input tracker: a process-wide audit hook records every file opened
#     for reading and every folder listed since map_import was imported, and
#     during a pack build os.path.isfile / isdir / exists / getsize / getmtime
#     and os.stat probes are recorded too. A pack entry stores the identity
#     of ALL those inputs (the whole process's union, so data a module
#     memoised for an earlier pack still counts) and a hit re-checks every
#     one: changed bytes, a file that appeared or vanished, a folder whose
#     names changed = miss. Over-recording only costs a rebuild, never a
#     stale pack.
#   * BW_BUILD_CACHE=0 turns the pack / room cache off entirely.

CODE_EXTS = (".py", ".gsc", ".gsh", ".lua", ".csv")
_CODE_VERSION = {}
SMALL_STAT_HASH = 4 * 1024 * 1024   # a stat-probed file up to this size is content-hashed, larger: size + mtime_ns


def cache_enabled():
    return os.environ.get("BW_BUILD_CACHE", "1").strip().lower() not in ("0", "off", "no", "false")


def code_version(tools_dir=None):
    """sha256 over every code / template file of the tools folder (top level, sorted names + bytes) + Python
    version. Computed once per process per folder."""
    d = os.path.abspath(tools_dir or os.path.dirname(os.path.abspath(__file__)))
    if d in _CODE_VERSION:
        return _CODE_VERSION[d]
    h = hashlib.sha256()
    h.update(("py%d.%d" % sys.version_info[:2]).encode("ascii"))
    for fn in sorted(os.listdir(d)):
        p = os.path.join(d, fn)
        if fn.lower().endswith(CODE_EXTS) and os.path.isfile(p):
            h.update(b"\0" + fn.encode("utf-8") + b"\0")
            h.update(sha256_file(p).encode("ascii"))
    _CODE_VERSION[d] = h.hexdigest()
    return _CODE_VERSION[d]


_SEEN = {"read": set(), "dir": set(), "stat": set()}
_HOOK = {"installed": False, "stat_on": 0}
_SKIP_ROOTS = []


def _norm(p):
    try:
        if isinstance(p, bytes):
            p = os.fsdecode(p)
        if not isinstance(p, str) or not p:
            return None
        return os.path.normcase(os.path.abspath(p))
    except Exception:  # noqa: BLE001
        return None


def _audit(event, args):
    try:
        if event == "open":
            path, mode, flags = args
            if mode is None:      # os.open: flags only
                if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC):
                    return
            elif any(c in str(mode) for c in "wax+"):
                return
            n = _norm(path)
            if n:
                _SEEN["read"].add(n)
        elif event in ("os.listdir", "os.scandir"):
            n = _norm(args[0] if args else ".")
            if n:
                _SEEN["dir"].add(n)
    except Exception:  # noqa: BLE001 - an audit hook must never raise
        pass


def install_tracker():
    """process-wide audit hook (cannot be removed; it only adds paths to a set). Call as early as possible."""
    if not _HOOK["installed"]:
        sys.addaudithook(_audit)
        _HOOK["installed"] = True
        py = [sys.prefix, sys.base_prefix, sys.exec_prefix] + [p for p in sys.path if "site-packages" in p]
        _SKIP_ROOTS[:] = sorted({os.path.normcase(os.path.abspath(p)) for p in py if p})
    return True


class track_stats(object):
    """context manager: while active, os.stat / os.path.isfile / isdir / exists / lexists / getsize / getmtime
    record the probed path (so a file that APPEARS later, e.g. built audio, invalidates the pack)."""
    NAMES = ("isfile", "isdir", "exists", "lexists", "getsize", "getmtime")

    def __enter__(self):
        self._saved = {}
        if _HOOK["stat_on"] == 0:
            for nm in self.NAMES:
                fn = getattr(os.path, nm)
                self._saved[nm] = fn
                setattr(os.path, nm, self._wrap(fn))
            self._saved["stat"] = os.stat
            os.stat = self._wrap(os.stat)
        _HOOK["stat_on"] += 1
        return self

    @staticmethod
    def _wrap(fn):
        def w(path, *a, **k):
            if not isinstance(path, int):
                n = _norm(path)
                if n:
                    _SEEN["stat"].add(n)
            return fn(path, *a, **k)
        w.__wrapped__ = fn
        return w

    def __exit__(self, *exc):
        _HOOK["stat_on"] -= 1
        for nm, fn in self._saved.items():
            if nm == "stat":
                os.stat = fn
            else:
                setattr(os.path, nm, fn)
        return False


def _real(fn_name):
    f = getattr(os.path, fn_name)
    return getattr(f, "__wrapped__", f)


def _skip(n, exclude):
    if n.endswith((".py", ".pyc", ".pyd", ".dll")) or (os.sep + "__pycache__" + os.sep) in n:
        return True
    for r in list(_SKIP_ROOTS) + list(exclude):
        if n == r or n.startswith(r.rstrip(os.sep) + os.sep):
            return True
    return False


def input_identity(path, kind):
    """identity of one recorded input NOW: None = absent; file -> sha256 (or size+mtime for big stat-only files);
    folder -> 'dir' (+ sha of sorted names when it was listed)."""
    isdir, isfile = _real("isdir"), _real("isfile")
    if kind == "dir":
        if not isdir(path):
            return None
        try:
            names = sorted(os.listdir(path))
        except OSError:
            return "dir:unreadable"
        return "names:" + hashlib.sha256("\0".join(names).encode("utf-8")).hexdigest()
    if isdir(path):
        return "dir"
    if not isfile(path):
        return None
    try:
        st = os.stat(path)
        if kind == "read" or st.st_size <= SMALL_STAT_HASH:
            return "sha:" + sha256_file(path)
        return "big:%d:%d" % (st.st_size, st.st_mtime_ns)
    except OSError:
        return "unreadable"


def snapshot_inputs(exclude=()):
    """{kind|path: identity} for every input seen so far (minus code files, Python itself and `exclude` folders)."""
    ex = [os.path.normcase(os.path.abspath(e)) for e in exclude if e]
    out = {}
    for kind in ("read", "dir", "stat"):
        for n in sorted(_SEEN[kind]):
            if _skip(n, ex):
                continue
            key = "%s|%s" % ("dir" if kind == "dir" else "file", n)
            if key in out:
                continue
            out[key] = input_identity(n, "dir" if kind == "dir" else kind if kind == "read" else "stat")
    # a file both read and stat-probed: the read identity (full hash) wins
    for n in _SEEN["read"]:
        k = "file|" + n
        if k in out and out[k] is not None and str(out[k]).startswith("big:"):
            out[k] = input_identity(n, "read")
    return out


def inputs_changed(inputs):
    """first recorded input whose identity differs now -> reason string, or '' when all still match"""
    for key, ident in sorted((inputs or {}).items()):
        kind, _sep, path = key.partition("|")
        now = input_identity(path, "dir" if kind == "dir" else ("read" if str(ident).startswith("sha:") else "stat"))
        if now != ident:
            return "input changed: %s (%s -> %s)" % (path, ident if ident is None else str(ident)[:16],
                                                     now if now is None else str(now)[:16])
    return ""


def pack_fingerprint(project_json_path, extra=None, tools_dir=None):
    """project bytes + code_version (all tools code + templates) + build options"""
    h = hashlib.sha256()
    h.update(b"bw-pack-v2\0")
    h.update(sha256_file(project_json_path).encode("ascii"))
    h.update(code_version(tools_dir).encode("ascii"))
    h.update(canonical_json(extra or {}))
    return h.hexdigest()


def check_pack_full(manifest, pack_key, fp):
    """check_pack + every recorded input re-verified -> (hit, reason, entry)"""
    hit, why, ent = manifest.check_pack(pack_key, fp)
    if not hit:
        return hit, why, ent
    if "inputs" not in ent:
        return False, "entry has no input record (older cache format)", ent
    ch = inputs_changed(ent["inputs"])
    if ch:
        return False, ch, ent
    return True, why, ent


def room_fingerprint_full(bundle, room, options, tools_dir=None):
    """model_convert room key: room dict + its OBJ + MTL + every texture its materials name (bundle/textures) +
    convert options + code_version."""
    h = hashlib.sha256()
    h.update(b"bw-room-v2\0")
    mesh = room.get("mesh") or {}
    objp = os.path.join(bundle, mesh.get("file", "")) if isinstance(mesh, dict) else None
    h.update(fingerprint_room(room, objp if objp and os.path.isfile(objp) else None, {}).encode("ascii"))
    if isinstance(mesh, dict) and mesh.get("mtl"):
        mp = os.path.join(bundle, mesh["mtl"])
        h.update(("mtl:" + (sha256_file(mp) if os.path.isfile(mp) else "absent")).encode("ascii"))
    tex = set()
    for m in room.get("materials") or []:
        for v in (m.get("textures") or {}).values():
            if isinstance(v, str) and v:
                tex.add(v)
        for k in ("colour_map", "normal_map", "emissive_map", "specular_map"):
            if isinstance(m.get(k), str) and m.get(k):
                tex.add(m[k])
    for t in sorted(tex):
        tp = os.path.join(bundle, "textures", t)
        h.update(("\0tex:%s:%s" % (t, sha256_file(tp) if os.path.isfile(tp) else "absent")).encode("utf-8"))
    h.update(canonical_json(options or {}))
    h.update(code_version(tools_dir).encode("ascii"))
    return h.hexdigest()


if __name__ == "__main__":
    sys.exit(main())
