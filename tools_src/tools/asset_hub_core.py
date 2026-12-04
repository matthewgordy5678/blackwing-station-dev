r"""asset_hub_core.py - Blackwing ASSET IMPORT HUB (core, 12-01).

Takes assets that ALREADY sit on disk, in a folder the user picks:
  * files the owner exported himself with established third-party tools
      FModel (Unreal) / AssetRipper (Unity) / Frosty Editor (EA Frostbite, e.g. Star Wars Battlefront II 2017)
  * files downloaded by the owner from licensed free sources
      Sketchfab (CC-BY / CC0), Poly Haven (CC0), Quixel / Fab (store licence)
and converts them into our pipeline. It is NOT an extractor or ripper: it never opens a game archive, never
downloads anything, never runs FModel / AssetRipper / Frosty and never bypasses any protection.

Formats in:  glTF / GLB (own reader), FBX (Blender headless, when installed), OBJ (+MTL),
             PNG / TGA / DDS / JPG (Pillow), WAV / OGG (ffmpeg when installed; WAV copy without it)
Cleanup:     units -> CoD inches, Y-up -> Z-up, LOD0 fit to the target triangle budget (model_convert.simplify),
             LOD chain + pow2 textures + NOG normal packing + LOD0 dedup (model_convert.py and its companions
             texture_pow2_mips / lod0_dedup / normal_fidelity), Frostbite _NAM normal Z rebuild, bone budget report.
Targets:     bo3 / waw / bo1  -> <name>_LOD<n>.xmodel_export (VERSION 6 text) + textures (png / tga) + GDT stub
             bo7              -> PLACEHOLDER: bw_model data only, "only if Kronos adds model support"
Library:     D:\zm_bo7_staging\asset_library\<source>\<name>\  asset_manifest.json (source, licence, date, every
             file's sha256), CREDITS.txt for CC-BY; library-wide CREDITS.txt; data\asset_hub_local_only_hashes.json
             (publish_safety.py BLOCKs those hashes; CC-BY needs a credit line naming the author).

API:
    scan(paths) -> [candidate dict]                 what is importable in the picked folder / files
    load_source(path, units, up, log) -> Src         geometry + materials, before normalising
    normalise(src, units, up, scale) -> Src          inches, Z up (OBJ UV convention: v = 0 at the bottom)
    preview_model(src) -> model_viewer_core.Model    for the window's preview (no files written)
    import_asset(candidate, meta, options, lib_root=None, log=print) -> result dict (manifest + paths)
    build_credits(lib_root) -> path                  rebuild_hash_list(lib_root, hash_file) -> counts
    library(lib_root) -> [manifest dict]
CLI:
    py -3.12 tools\asset_hub_core.py scan <folder>
    py -3.12 tools\asset_hub_core.py import <file> --source sketchfab --licence CC-BY --author A --url U
                                    [--name N] [--targets bo3,waw,bo1,bo7] [--units auto|m|cm|in] [--up auto|y|z]
    py -3.12 tools\asset_hub_core.py list | credits | hashes
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import bw_compat  # shared format inventory and dependency-aware project scan

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

DEFAULT_LIB = os.environ.get("BW_ASSET_LIBRARY") or r"D:\zm_bo7_staging\asset_library"
HASH_FILE = os.path.join(ROOT, "data", "asset_hub_local_only_hashes.json")
MANIFEST_NAME = "asset_manifest.json"
MANIFEST_FORMAT = "blackwing_asset_manifest"
HEAD_BYTES = 8 << 20          # == publish_safety.MAX_TEXT: the scan reads at most this much of a file
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

MODEL_EXT = (".gltf", ".glb", ".fbx", ".obj", ".cast", ".semodel", ".xmodel_export")
GEOMETRY_ONLY_EXT = (".cast", ".semodel", ".xmodel_export")   # import_sources readers: no UVs / materials
IMAGE_EXT = (".png", ".tga", ".dds", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
AUDIO_EXT = (".wav", ".ogg")

# ------------------------------------------------------------------------------------------------ licences / sources
LICENCES = {
    "own": {"label": "own - our own work", "publish": "ok", "author": False},
    "CC0": {"label": "CC0 - public domain (Poly Haven, some Sketchfab)", "publish": "ok", "author": False},
    "CC-BY": {"label": "CC-BY - credit the author (most Sketchfab)", "publish": "credit", "author": True},
    "game-asset-local-only": {"label": "game-asset-local-only - from a game, never published", "publish": "block",
                              "author": False},
    "no-redistribute": {"label": "no-redistribute - store licence (Quixel / Fab): use, never share raw files",
                        "publish": "block", "author": False},
    "mod-tools-raw": {"label": "mod-tools raw (use in mods for that game; cross-game = local-only)",
                      "publish": "block", "author": False},
}
LOCAL_ONLY = ("game-asset-local-only", "no-redistribute", "mod-tools-raw")
CC_BY_URL = "https://creativecommons.org/licenses/by/4.0/"

# key -> label, the program that made the files, game/site, default licence, notes shown in the window
SOURCES = {
    "frosty": {"label": "EA Frostbite - Frosty Editor export (e.g. Battlefront II 2017)", "tool": "Frosty Editor",
               "where": "Star Wars Battlefront II (2017)", "licence": "game-asset-local-only", "units": "auto",
               "note": "Owner-approved for LOCAL use only. Export FBX + PNG in Frosty first. _CS = colour, "
                       "_NAM = normal X/Y in R/G (Z is rebuilt here)."},
    "fmodel": {"label": "Unreal Engine - FModel export (glTF / PSK needs Blender add-on)", "tool": "FModel",
               "where": "", "licence": "game-asset-local-only", "units": "auto",
               "note": "Game asset: local use only. Export as glTF from FModel. Unreal normal maps are DirectX "
                       "style (green down): tick 'flip normal Y' if the bumps look inverted."},
    "assetripper": {"label": "Unity - AssetRipper export (FBX / glTF)", "tool": "AssetRipper", "where": "",
                    "licence": "game-asset-local-only", "units": "auto",
                    "note": "Game asset: local use only. Unity is Y-up metres; export the scene as glTF or FBX."},
    "sketchfab": {"label": "Sketchfab download (CC-BY / CC0)", "tool": "Sketchfab download", "where": "sketchfab.com",
                  "licence": "CC-BY", "units": "auto",
                  "note": "Fill in author + model URL. CC-BY assets get an automatic credit line."},
    "polyhaven": {"label": "Poly Haven download (CC0)", "tool": "Poly Haven download", "where": "polyhaven.com",
                  "licence": "CC0", "units": "auto", "note": "CC0: no credit needed (we still list it)."},
    "quixel": {"label": "Quixel Megascans / Fab download", "tool": "Quixel / Fab download", "where": "fab.com",
               "licence": "no-redistribute", "units": "auto",
               "note": "Store licence: fine inside our builds, but the raw files are never shared."},
    "oldcod_raw": {"label": "Older CoD - official Mod Tools raw folder (WaW / BO1 / BO3)", "tool": "Mod Tools",
                   "where": "", "licence": "mod-tools-raw", "units": "in",
                   "note": "Shipped by the Mod Tools for modders of THAT game. Using it in another game = local only. "
                           "Browse them in the Older CoD tab (names go straight into the Map Maker)."},
    "greyhound": {"label": "Older CoD - your Greyhound / Wraith / Cordycep export folder", "tool": "Greyhound / Wraith",
                  "where": "", "licence": "game-asset-local-only", "units": "in",
                  "note": "Exports you already made: LOCAL USE ONLY. OBJ / glTF keep UVs; .cast / .semodel / "
                          ".xmodel_export are read as geometry only (no UVs)."},
    "own": {"label": "Our own work (Blender, Map Maker ...)", "tool": "", "where": "", "licence": "own",
            "units": "auto", "note": ""},
}

# Per-target budgets. 'bones' for BO3 is the 384 limit we hit on 11-19; WaW/BO1 numbers are working guidelines
# (warnings, not engine-verified hard limits) - check in the mod tools when a model comes close.
TARGETS = {
    "bo3": {"label": "Black Ops III (mod tools)", "lod0_tris": 60000, "surface_verts": 65535, "bones": 384,
            "max_tex": 4096, "tex_ext": ".png", "placeholder": False},
    "waw": {"label": "World at War (mod tools)", "lod0_tris": 15000, "surface_verts": 65535, "bones": 128,
            "max_tex": 2048, "tex_ext": ".tga", "placeholder": False},
    "bo1": {"label": "Black Ops 1 (mod tools)", "lod0_tris": 25000, "surface_verts": 65535, "bones": 128,
            "max_tex": 2048, "tex_ext": ".tga", "placeholder": False},
    "bo7": {"label": "BO7 (placeholder - only if Kronos adds model support)", "lod0_tris": 60000,
            "surface_verts": 32000, "bones": 0, "max_tex": 2048, "tex_ext": ".png", "placeholder": True},
}
DEFAULT_LODS = [1.0, 0.5, 0.25, 0.1]
TO_INCH = {"m": 39.3701, "cm": 0.393701, "mm": 0.0393701, "in": 1.0}

COLOUR_SUFFIX = ("_c", "_d", "_col", "_color", "_colour", "_diffuse", "_diff", "_albedo", "_alb", "_basecolor",
                 "_base_color", "_bc", "_cs", "_maintex", "_basemap")
NORMAL_SUFFIX = ("_n", "_nrm", "_nor", "_normal", "_norm", "_nm", "_nml", "_nam", "_bumpmap", "_normalgl", "_nor_gl",
                 "_normaldx", "_nor_dx")


class HubError(Exception):
    pass


def _log_default(msg):
    print(msg)


def safe_name(s, fallback="asset"):
    s = re.sub(r"[^A-Za-z0-9_]+", "_", str(s or "")).strip("_").lower()
    return (s or fallback)[:60]


def sha256_file(path):
    """-> (full sha256, head sha256 of the first HEAD_BYTES, bytes). The head hash is what publish_safety can see."""
    full, head, n = hashlib.sha256(), hashlib.sha256(), 0
    with open(path, "rb") as fh:
        while True:
            b = fh.read(1 << 20)
            if not b:
                break
            full.update(b)
            if n < HEAD_BYTES:
                head.update(b[:HEAD_BYTES - n])
            n += len(b)
    return full.hexdigest(), head.hexdigest(), n


def find_blender():
    try:
        import external_tools as XT
        b = XT.find_blender()
        if isinstance(b, dict) and b.get("path"):
            return b["path"]
        if isinstance(b, str) and b:
            return b
    except Exception:  # noqa: BLE001 - fall back to import_sources' finder
        pass
    try:
        import import_sources as IS
        return IS.find_blender() or ""
    except Exception:  # noqa: BLE001
        return ""


def find_ffmpeg():
    try:
        import voice_maker_core as VMC
        p = VMC.ffmpeg_exe()
        if p:
            return p
    except Exception:  # noqa: BLE001
        pass
    return shutil.which("ffmpeg") or ""


# ------------------------------------------------------------------------------------------------ scan
def _texture_role(stem):
    s = stem.lower()
    if any(s.endswith(x) for x in NORMAL_SUFFIX) or "normal" in s:
        return "normal"
    if any(s.endswith(x) for x in COLOUR_SUFFIX) or any(k in s for k in ("albedo", "diffuse", "basecolor")):
        return "colour"
    return "other"


def scan(paths, depth=4):
    """-> [{kind: model|texture|audio, name, file, files, textures}] for the picked folder(s) / file(s)."""
    files = []
    for p in paths if isinstance(paths, (list, tuple)) else [paths]:
        p = os.path.abspath(p)
        if os.path.isfile(p):
            files.append(p)
        elif os.path.isdir(p):
            base = p.rstrip("\\/").count(os.sep)
            for dp, dns, fns in os.walk(p):
                if dp.count(os.sep) - base >= depth:
                    dns[:] = []
                dns[:] = [d for d in dns if not d.startswith(".") and d != "__pycache__"]
                files.extend(os.path.join(dp, f) for f in fns)
    files = sorted(set(files))
    out, used_tex = [], set()
    models = [f for f in files if f.lower().endswith(MODEL_EXT)]
    imgs = [f for f in files if f.lower().endswith(IMAGE_EXT)]
    for m in models:
        if m.lower().endswith(".gltf") and os.path.splitext(m)[0] + ".glb" in models:
            continue
        folder = os.path.dirname(m)
        near = [i for i in imgs if os.path.dirname(i) == folder or os.path.dirname(os.path.dirname(i)) == folder]
        used_tex.update(near)
        out.append({"kind": "model", "name": safe_name(os.path.splitext(os.path.basename(m))[0]), "file": m,
                    "files": [m], "textures": near, "format": os.path.splitext(m)[1].lower()[1:]})
    for i in imgs:
        if i in used_tex:
            continue
        stem = os.path.splitext(os.path.basename(i))[0]
        out.append({"kind": "texture", "name": safe_name(stem), "file": i, "files": [i], "textures": [i],
                    "role": _texture_role(stem), "format": os.path.splitext(i)[1].lower()[1:]})
    for a in files:
        if a.lower().endswith(AUDIO_EXT):
            out.append({"kind": "audio", "name": safe_name(os.path.splitext(os.path.basename(a))[0]), "file": a,
                        "files": [a], "textures": [], "format": os.path.splitext(a)[1].lower()[1:]})
    return out


def scan_project(paths, depth=8, asset_roots=None):
    """Universal SDK inventory for complete editable projects, without changing scan() output."""
    inventory = bw_compat.discover_project(paths if isinstance(paths, (str, os.PathLike)) else paths[0])
    root = inventory["root"]
    maps = []
    for path in inventory["maps"]:
        try:
            import bo3_map_intermediate as intermediate
            roots = [root] + [str(Path(p).resolve(strict=True)) for p in (asset_roots or [])]
            deps = intermediate.dependency_scan(path, roots)
            maps.append({"map": path, "resolved": deps["resolved_references"],
                         "unresolved": deps["unresolved_references"],
                         "dependency_files": deps["dependencies"],
                         "texture_slots": deps["texture_slot_resolution"]})
        except Exception as exc:
            maps.append({"map": path, "error": str(exc)})
    inventory["map_dependencies"] = maps
    inventory["asset_resolution_limits"] = [
        "Only exact supported source references are resolved; unresolved records remain explicit.",
        "BO3 GDT color map resolution is supported by the existing resolver; other texture slots remain evidence-dependent.",
        "No BO7 native asset registration is implied by an inventory result."]
    return inventory


# ------------------------------------------------------------------------------------------------ source models
class Src:
    """surfaces: [{material, pos (n,3), uv (n,2) OBJ convention, nrm (n,3) or None, idx (m,3)}]
    materials: {name: {"colour": path or None, "normal": path or None}}"""

    def __init__(self, path, fmt):
        self.path, self.format = path, fmt
        self.surfaces, self.materials = [], {}
        self.units, self.up = "m", "y"
        self.joints, self.notes = 0, []
        self.normalised = False

    def tris(self):
        return int(sum(len(s["idx"]) for s in self.surfaces))

    def verts(self):
        return int(sum(len(s["pos"]) for s in self.surfaces))

    def bounds(self):
        if not self.surfaces:
            return None
        P = np.vstack([s["pos"] for s in self.surfaces if len(s["pos"])] or [np.zeros((1, 3))])
        return P.min(axis=0), P.max(axis=0)

    def diag(self):
        b = self.bounds()
        return float(np.linalg.norm(b[1] - b[0])) if b else 0.0


def _mat4_trs(nd):
    if "matrix" in nd:
        return np.array(nd["matrix"], dtype=np.float64).reshape(4, 4).T
    t = nd.get("translation", [0, 0, 0])
    x, y, z, w = nd.get("rotation", [0, 0, 0, 1])
    s = nd.get("scale", [1, 1, 1])
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = R * np.array(s)[None, :]
    M[:3, 3] = t
    return M


def read_gltf(path, work, log=_log_default):
    """glTF 2.0 (.gltf + .bin or .glb) -> Src in glTF space (Y up, metres). Embedded images are written to work."""
    import import_sources as IS   # reuse its loader (.glb chunks, mmap, external / data: buffers)
    js, bufs = IS._gltf_load(path)
    bad = [e for e in js.get("extensionsRequired", []) if e in IS.UNSUPPORTED_GLTF]
    if bad:
        raise HubError("%s is compressed (%s): re-export it uncompressed or open it in Blender and export GLB"
                       % (os.path.basename(path), ", ".join(bad)))
    CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
    NORM = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}

    def acc(i):
        a = js["accessors"][i]
        dt, nc, cnt = np.dtype(CT[a["componentType"]]).newbyteorder("<"), NC[a["type"]], a["count"]
        if "bufferView" not in a:
            return np.zeros((cnt, nc))
        bv = js["bufferViews"][a["bufferView"]]
        buf = bufs[bv.get("buffer", 0)]
        base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride") or dt.itemsize * nc
        raw = np.frombuffer(buf, dtype=np.uint8, count=stride * (cnt - 1) + dt.itemsize * nc, offset=base) \
            if cnt else np.zeros(0, np.uint8)
        if stride == dt.itemsize * nc:
            arr = np.frombuffer(raw.tobytes(), dtype=dt).reshape(cnt, nc)
        else:
            rows = [np.frombuffer(raw[k * stride:k * stride + dt.itemsize * nc].tobytes(), dtype=dt) for k in range(cnt)]
            arr = np.array(rows).reshape(cnt, nc)
        arr = arr.astype(np.float64) if dt.kind == "f" else arr.astype(np.int64)
        if a.get("normalized") and a["componentType"] in NORM:
            arr = np.maximum(arr / NORM[a["componentType"]], -1.0)
        return arr

    src = Src(path, "glb" if path.lower().endswith(".glb") else "gltf")
    images = js.get("images") or []
    textures = js.get("textures") or []
    img_cache = {}

    def image_file(tex_index):
        if tex_index is None or tex_index >= len(textures):
            return None
        si = textures[tex_index].get("source")
        if si is None or si >= len(images):
            return None
        if si in img_cache:
            return img_cache[si]
        im = images[si]
        out = None
        if "uri" in im and not im["uri"].startswith("data:"):
            from urllib.parse import unquote
            cand = os.path.join(os.path.dirname(path), unquote(im["uri"]))
            out = cand if os.path.isfile(cand) else None
        else:
            if "bufferView" in im:
                bv = js["bufferViews"][im["bufferView"]]
                buf = bufs[bv.get("buffer", 0)]
                data = bytes(buf[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
            else:
                data = IS._uri_bytes(im["uri"], os.path.dirname(path))
            ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(im.get("mimeType"), ".png")
            os.makedirs(work, exist_ok=True)
            out = os.path.join(work, "%s_img%02d%s" % (safe_name(im.get("name") or "embedded"), si, ext))
            with open(out, "wb") as fh:
                fh.write(data)
        img_cache[si] = out
        return out

    mat_names = []
    for i, m in enumerate(js.get("materials") or []):
        name = safe_name(m.get("name") or "material_%d" % i, "material_%d" % i)
        while name in src.materials:
            name += "_%d" % i
        pbr = m.get("pbrMetallicRoughness") or {}
        src.materials[name] = {"colour": image_file((pbr.get("baseColorTexture") or {}).get("index")),
                               "normal": image_file((m.get("normalTexture") or {}).get("index"))}
        mat_names.append(name)
    for sk in js.get("skins") or []:
        src.joints = max(src.joints, len(sk.get("joints") or []))

    nodes = js.get("nodes") or []
    scene = (js.get("scenes") or [{}])[js.get("scene", 0)] if js.get("scenes") else {"nodes": list(range(len(nodes)))}
    roots = scene.get("nodes") or []
    if not js.get("scenes"):
        kids = {c for nd in nodes for c in nd.get("children", [])}
        roots = [i for i in range(len(nodes)) if i not in kids]
    stack = [(r, np.eye(4)) for r in roots]
    seen = 0
    while stack:
        ni, parent = stack.pop()
        nd = nodes[ni]
        M = parent @ _mat4_trs(nd)
        for c in nd.get("children", []):
            stack.append((c, M))
        if "mesh" not in nd:
            continue
        seen += 1
        N3 = np.linalg.inv(M[:3, :3]).T if abs(np.linalg.det(M[:3, :3])) > 1e-12 else M[:3, :3]
        flip = np.linalg.det(M[:3, :3]) < 0
        for prim in js["meshes"][nd["mesh"]].get("primitives") or []:
            if prim.get("mode", 4) != 4:
                src.notes.append("skipped a non-triangle primitive (mode %s)" % prim.get("mode"))
                continue
            at = prim.get("attributes") or {}
            if "POSITION" not in at:
                continue
            p = acc(at["POSITION"])[:, :3]
            p = p @ M[:3, :3].T + M[:3, 3]
            n = None
            if "NORMAL" in at:
                n = acc(at["NORMAL"])[:, :3] @ N3.T
                ln = np.linalg.norm(n, axis=1, keepdims=True)
                n = n / np.where(ln > 0, ln, 1.0)
            uv = acc(at["TEXCOORD_0"])[:, :2].copy() if "TEXCOORD_0" in at else np.zeros((len(p), 2))
            uv[:, 1] = 1.0 - uv[:, 1]          # glTF v=0 top -> OBJ v=0 bottom
            idx = acc(prim["indices"]).reshape(-1) if "indices" in prim else np.arange(len(p))
            idx = idx[:len(idx) - len(idx) % 3].reshape(-1, 3).astype(np.int64)
            if flip:
                idx = idx[:, [0, 2, 1]]
            mi = prim.get("material")
            mname = mat_names[mi] if mi is not None and mi < len(mat_names) else "default"
            src.materials.setdefault(mname, {"colour": None, "normal": None})
            src.surfaces.append({"material": mname, "pos": p, "uv": uv, "nrm": n, "idx": idx})
    if not seen:
        raise HubError("%s has no mesh nodes" % os.path.basename(path))
    src.units, src.up = "m", "y"
    return src


FBX_BRIDGE = r'''
import bpy, sys
a = sys.argv[sys.argv.index("--") + 1:]
src, dst = a[0], a[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
done = False
for name in ("import_scene.fbx", "wm.fbx_import"):
    m, n = name.split(".")
    f = getattr(getattr(bpy.ops, m), n, None)
    if f is None:
        continue
    try:
        f(filepath=src)
        done = True
        break
    except Exception as e:
        print("HUB_TRY %s: %s" % (name, e))
if not done:
    print("HUB_FAIL no FBX importer in this Blender")
    sys.exit(3)
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_apply=True, export_animations=False,
                          export_materials="EXPORT", export_image_format="AUTO", export_skins=True)
print("HUB_OK meshes=%d" % len([o for o in bpy.data.objects if o.type == "MESH"]))
'''


def fbx_to_glb(path, work, log=_log_default, blender=""):
    """FBX -> GLB with Blender's own importer, run headless (-b). Nothing else is run."""
    exe = blender or find_blender()
    if not exe or not os.path.isfile(exe):
        raise HubError("FBX needs Blender (not found). Install Blender, or export glTF / OBJ from the tool instead.")
    os.makedirs(work, exist_ok=True)
    script = os.path.join(work, "_hub_fbx_bridge.py")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(FBX_BRIDGE)
    dst = os.path.join(work, safe_name(os.path.splitext(os.path.basename(path))[0]) + "_from_fbx.glb")
    log("Blender (headless): %s -> %s" % (os.path.basename(path), os.path.basename(dst)))
    r = subprocess.run([exe, "-b", "--factory-startup", "--python", script, "--", path, dst], capture_output=True,
                       text=True, errors="replace", timeout=1800, creationflags=NOWIN)
    for ln in (r.stdout + r.stderr).splitlines():
        if ln.startswith("HUB_"):
            log("  " + ln)
    if r.returncode != 0 or not os.path.isfile(dst):
        raise HubError("Blender could not read %s (exit %d)" % (os.path.basename(path), r.returncode))
    return dst


def _parse_mtl(path):
    mats, cur = {}, None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                t = line.strip().split(None, 1)
                if not t:
                    continue
                k = t[0].lower()
                if k == "newmtl":
                    cur = t[1].strip() if len(t) > 1 else "default"
                    mats[cur] = {"colour": None, "normal": None}
                elif cur and len(t) > 1 and k in ("map_kd", "map_bump", "bump", "norm", "map_kn"):
                    f = t[1].split()[-1]          # options (-bm 1 ...) come first, the file is last
                    p = f if os.path.isabs(f) else os.path.join(os.path.dirname(path), f)
                    mats[cur]["colour" if k == "map_kd" else "normal"] = p if os.path.isfile(p) else None
    except OSError:
        pass
    return mats


def read_obj(path, log=_log_default):
    """OBJ (+MTL) -> Src. Quads / n-gons are fan-triangulated (model_convert.read_room_obj keeps 3 corners only)."""
    import model_convert as MC
    V, T, N, surf, cur, mtllibs = [], [], [], {}, "default", []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            c = line[:2]
            if c == "v ":
                a = line.split()
                V.append((float(a[1]), float(a[2]), float(a[3])))
            elif c == "vt":
                a = line.split()
                T.append((float(a[1]), float(a[2]) if len(a) > 2 else 0.0))
            elif c == "vn":
                a = line.split()
                N.append((float(a[1]), float(a[2]), float(a[3])))
            elif c == "f ":
                cs = []
                for tok in line.split()[1:]:
                    p = tok.split("/")

                    def ix(s, n):
                        if not s:
                            return -1
                        i = int(s)
                        return i - 1 if i > 0 else n + i
                    cs.append((ix(p[0], len(V)), ix(p[1], len(T)) if len(p) > 1 else -1,
                               ix(p[2], len(N)) if len(p) > 2 else -1))
                for k in range(1, len(cs) - 1):
                    surf.setdefault(cur, []).append([cs[0], cs[k], cs[k + 1]])
            elif line.startswith("usemtl"):
                cur = line[7:].strip() or "default"
            elif line.startswith("mtllib"):
                mtllibs.append(line[7:].strip())
    src = Src(path, "obj")
    mats = {}
    for lib in mtllibs:
        mats.update(_parse_mtl(os.path.join(os.path.dirname(path), lib)))
    Va = np.array(V, dtype=np.float64).reshape(-1, 3)
    Ta = np.array(T, dtype=np.float64).reshape(-1, 2)
    Na = np.array(N, dtype=np.float64).reshape(-1, 3)
    for mname, tris in surf.items():
        pos, uv, nrm, idx = MC.unify(Va, Ta, Na, tris)
        name = safe_name(mname, "default")
        src.surfaces.append({"material": name, "pos": pos, "uv": uv, "nrm": nrm if len(Na) else None, "idx": idx})
        src.materials.setdefault(name, mats.get(mname, {"colour": None, "normal": None}))
    try:
        import import_sources as IS
        src.up = IS.obj_up(path) or "y"
    except Exception:  # noqa: BLE001
        src.up = "y"
    src.units = "auto"
    return src


def read_geometry_only(path, log=_log_default):
    """.cast / .semodel / .xmodel_export through import_sources' readers (CoD exports: inches, Z up). Geometry only:
    no UVs, one material, so the model is flat-coloured (export OBJ / glTF from the tool for textures)."""
    import import_sources as IS
    import model_convert as MC
    ext = os.path.splitext(path)[1].lower()
    rd = {".cast": IS.read_cast, ".semodel": IS.read_semodel, ".xmodel_export": IS.read_xmodel_export}[ext]
    res = rd(path, log=lambda *_a: None)
    meshes, up = (res if isinstance(res, tuple) else (res, None))
    src = Src(path, ext[1:])
    for m in meshes:
        if not m.f:
            continue
        p = np.array(m.v, dtype=np.float64).reshape(-1, 3)
        idx = np.array(m.f, dtype=np.int64).reshape(-1, 3)
        src.surfaces.append({"material": "default", "pos": p, "uv": np.zeros((len(p), 2)),
                             "nrm": MC.fix_normals(p, np.zeros_like(p), idx), "idx": idx})
    if not src.surfaces:
        raise HubError("%s has no triangles" % os.path.basename(path))
    src.materials["default"] = {"colour": None, "normal": None}
    src.units, src.up = "in", (up or "z")
    src.notes.append("geometry only (%s reader has no UVs): flat colour" % ext)
    return src


def _match_textures(src, texture_files):
    """Fill missing colour / normal maps by file name (FBX exports often point at paths that do not exist here)."""
    if not texture_files:
        return
    by_stem = [(safe_name(os.path.splitext(os.path.basename(t))[0]), t) for t in texture_files]
    single = len(src.materials) == 1
    for mname, m in src.materials.items():
        for role in ("colour", "normal"):
            if m.get(role) and os.path.isfile(m[role]):
                continue
            best = None
            for stem, t in by_stem:
                if _texture_role(stem) != role:
                    continue
                core = stem
                for suf in (COLOUR_SUFFIX if role == "colour" else NORMAL_SUFFIX):
                    if core.endswith(suf):
                        core = core[:-len(suf)]
                        break
                if core and (core in mname or mname in core):
                    best = t
                    break
                if single and best is None:
                    best = t
            if best:
                m[role] = best
                src.notes.append("%s %s map matched by file name: %s" % (mname, role, os.path.basename(best)))


def load_source(path, work, texture_files=None, log=_log_default, blender=""):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".gltf", ".glb"):
        src = read_gltf(path, work, log)
    elif ext == ".fbx":
        src = read_gltf(fbx_to_glb(path, work, log, blender), work, log)
        src.path, src.format = path, "fbx"
    elif ext == ".obj":
        src = read_obj(path, log)
    elif ext in GEOMETRY_ONLY_EXT:
        src = read_geometry_only(path, log)
    else:
        raise HubError("not a model this hub reads: %s (glTF / GLB / FBX / OBJ)" % os.path.basename(path))
    _match_textures(src, texture_files or [])
    return src


def guess_units(src):
    """OBJ has no unit: guess from size (a prop is 1-20 ft). glTF / FBX-via-glTF are metres by spec."""
    if src.units != "auto":
        return src.units
    d = src.diag()
    if d < 30:
        return "m"
    if d > 1200:
        return "cm"
    return "in"


def normalise(src, units="auto", up="auto", scale=1.0):
    """-> a new Src in CoD units (inches) and Z up. 'auto' keeps what the reader found / guessed."""
    if src.normalised:
        return src
    u = guess_units(src) if units == "auto" else units
    a = src.up if up == "auto" else up
    k = TO_INCH[u] * float(scale or 1.0)
    out = Src(src.path, src.format)
    out.materials, out.joints = dict(src.materials), src.joints
    out.notes = list(src.notes) + ["units %s -> inches (x%.4f), up %s -> Z" % (u, k, a)]
    out.units, out.up, out.normalised = "in", "z", True
    for s in src.surfaces:
        p, n = s["pos"], s["nrm"]
        if a == "y":                       # (x, y, z) Y-up -> (x, -z, y) Z-up: a rotation, winding unchanged
            p = np.stack([p[:, 0], -p[:, 2], p[:, 1]], axis=1)
            n = np.stack([n[:, 0], -n[:, 2], n[:, 1]], axis=1) if n is not None else None
        out.surfaces.append({"material": s["material"], "pos": p * k, "uv": s["uv"], "nrm": n, "idx": s["idx"]})
    return out


def fit_budget(src, max_tris, log=_log_default):
    """Simplify LOD0 (model_convert.simplify, the same clustering the LOD chain uses) down to max_tris."""
    t = src.tris()
    if not max_tris or t <= max_tris:
        return src, None
    import model_convert as MC
    ratio = max(0.01, float(max_tris) / t)
    for s in src.surfaces:
        nrm = s["nrm"] if s["nrm"] is not None else MC.fix_normals(s["pos"], np.zeros_like(s["pos"]), s["idx"])
        p2, u2, n2, i2 = MC.simplify(s["pos"], s["uv"], nrm, s["idx"], ratio)[:4]
        s.update(pos=p2, uv=u2, nrm=n2, idx=i2)
    note = "LOD0 fitted to the budget: %d -> %d triangles (ratio %.3f)" % (t, src.tris(), ratio)
    src.notes.append(note)
    log(note)
    return src, {"before": t, "after": src.tris(), "budget": max_tris}


def preview_model(src, name="preview"):
    """model_viewer_core.Model of a (normalised) Src, for the window's preview. Writes nothing."""
    import model_viewer_core as MVC
    m = MVC.Model("obj", os.path.dirname(src.path), name)
    m.lods = [[MVC.Surface(s["material"], s["pos"], s["uv"], s["idx"], uv_flip=True) for s in src.surfaces]]
    m.lod_info = [{"tris": src.tris(), "verts": src.verts()}]
    m.materials = {k: {"png": v.get("colour")} for k, v in src.materials.items()}
    return m


# ------------------------------------------------------------------------------------------------ textures
def _open_image(path):
    from PIL import Image
    im = Image.open(path)
    im.load()
    return im


def nam_to_normal(im):
    """Frostbite _NAM: normal X in R, Y in G (B / A carry AO / metal). -> RGB normal map with a rebuilt Z."""
    from PIL import Image
    a = np.asarray(im.convert("RGBA"), dtype=np.float64) / 255.0
    x, y = a[..., 0] * 2 - 1, a[..., 1] * 2 - 1
    z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    rgb = np.stack([x, y, z], axis=-1) * 0.5 + 0.5
    return Image.fromarray(np.clip(rgb * 255 + 0.5, 0, 255).astype(np.uint8), "RGB")


def prepare_texture(path, role, work):
    """-> a PNG model_convert / the targets can read (DDS / TGA / JPG decoded by Pillow, _NAM rebuilt)."""
    stem = safe_name(os.path.splitext(os.path.basename(path))[0])
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, stem + ".png")
    try:
        im = _open_image(path)
    except Exception as e:  # noqa: BLE001 - Pillow cannot read some DDS formats
        raise HubError("cannot read texture %s (%s); export it as PNG / TGA from the tool" % (os.path.basename(path), e))
    if role == "normal" and stem.endswith("_nam"):
        im = nam_to_normal(im)
    elif im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA" if "A" in im.mode or im.mode == "P" else "RGB")
    im.save(out)
    return out


def pow2_image(im, max_tex, role):
    import texture_pow2_mips as TPM
    (w2, h2), info = TPM.pow2_size(im.size[0], im.size[1], "nearest", max_tex)
    if (w2, h2) == im.size:
        return im, info
    if role == "normal":
        try:
            import normal_fidelity as NF
            return NF.resample_normals(im, (w2, h2)), info
        except Exception:  # noqa: BLE001
            pass
    from PIL import Image
    return im.resize((w2, h2), Image.LANCZOS), info


def save_texture(im, path):
    if path.lower().endswith(".tga"):
        im.save(path, compression=None)
    else:
        im.save(path)


# ------------------------------------------------------------------------------------------------ xmodel_export
def write_xmodel_export(path, name, surfaces, mat_files, comment=""):
    """CoD text model, VERSION 6 (the CoD4 / WaW format, the same one tools\\barrel_glb_to_xmodel.py writes for BO3).
    surfaces: [(material, pos, uv (OBJ v), nrm, idx)]. One bone (tag_origin): rigid prop."""
    mats = []
    for s in surfaces:
        if s[0] not in mats:
            mats.append(s[0])
    lines = ["// %s" % (comment or name), "// written by the Blackwing Asset Import Hub (tools/asset_hub_core.py)",
             "MODEL", "VERSION 6", "", "NUMBONES 1", 'BONE 0 -1 "tag_origin"', "", "BONE 0",
             "OFFSET 0.000000, 0.000000, 0.000000", "SCALE 1.000000, 1.000000, 1.000000",
             "X 1.000000, 0.000000, 0.000000", "Y 0.000000, 1.000000, 0.000000", "Z 0.000000, 0.000000, 1.000000", ""]
    nv = sum(len(s[1]) for s in surfaces)
    nf = sum(len(s[4]) for s in surfaces)
    lines.append("NUMVERTS %d" % nv)
    base = 0
    for s in surfaces:
        for i, p in enumerate(s[1]):
            lines += ["VERT %d" % (base + i), "OFFSET %.6f, %.6f, %.6f" % tuple(p), "BONES 1", "BONE 0 1.000000", ""]
        base += len(s[1])
    lines.append("NUMFACES %d" % nf)
    base = 0
    for s in surfaces:
        mi = mats.index(s[0])
        uv, nrm = s[2], s[3]
        for tri in s[4]:
            lines.append("TRI 0 %d 0 0" % mi)
            for v in tri:
                n = nrm[v]
                lines += ["VERT %d" % (base + int(v)), "NORMAL %.6f %.6f %.6f" % (n[0], n[1], n[2]),
                          "COLOR 1.000000 1.000000 1.000000 1.000000", "UV 1 %.6f %.6f" % (uv[v][0], 1.0 - uv[v][1])]
        base += len(s[1])
    lines += ["", "NUMOBJECTS 1", 'OBJECT 0 "%s"' % name, "", "NUMMATERIALS %d" % len(mats)]
    for i, m in enumerate(mats):
        lines += ['MATERIAL %d "%s" "Lambert" "%s"' % (i, m, mat_files.get(m) or (m + "_c.png")),
                  "COLOR 0.000000 0.000000 0.000000 1.000000", "TRANSPARENCY 0.000000 0.000000 0.000000 1.000000",
                  "AMBIENTCOLOR 0.000000 0.000000 0.000000 1.000000",
                  "INCANDESCENCE 0.000000 0.000000 0.000000 1.000000", "COEFFS 0.800000 0.000000", "GLOW 0.000000 0",
                  "REFRACTIVE 6 1.000000", "SPECULARCOLOR -1.000000 -1.000000 -1.000000 1.000000",
                  "REFLECTIVECOLOR -1.000000 -1.000000 -1.000000 1.000000", "REFLECTIVE -1 -1.000000",
                  "BLINN -1.000000 -1.000000", "PHONG -1.000000", ""]
    with open(path, "w", encoding="ascii", errors="replace", newline="\n") as fh:
        fh.write("\n".join(lines))
    return {"verts": nv, "tris": nf, "materials": len(mats)}


def _gdt_stub(target, name, lod_files, mats):
    """A starting GDT for the mod tools. Field names differ between APE (BO3) and Asset Manager (WaW / BO1):
    open it in the tool and re-pick anything it complains about (README says the same)."""
    rows = ["{"]
    rows += ['\t"%s" ( "xmodel.gdf" )' % name, "\t{", '\t\t"filename" "%s"' % lod_files[0], '\t\t"type" "rigid"']
    if target in ("waw", "bo1"):
        for key, f, dist in zip(("mediumLod", "lowLod", "lowestLod"), lod_files[1:], (500, 1000, 2000)):
            rows += ['\t\t"%s" "%s"' % (key, f), '\t\t"%sDist" "%d"' % (key, dist)]
    rows += ["\t}"]
    for m, tex in mats.items():
        rows += ['\t"%s" ( "material.gdf" )' % m, "\t{", '\t\t"materialType" "%s"' % ("lit" if target == "bo3" else "world phong"),
                 '\t\t"colorMap" "%s"' % (tex.get("colour") or ""), '\t\t"normalMap" "%s"' % (tex.get("normal") or ""), "\t}"]
    rows.append("}")
    return "\n".join(rows) + "\n"


# ------------------------------------------------------------------------------------------------ import
def _entry_dir(lib_root, source, name):
    return os.path.join(lib_root, safe_name(source, "other"), safe_name(name))


def check_meta(meta):
    lic = meta.get("licence")
    if lic not in LICENCES:
        raise HubError("pick a licence: %s" % ", ".join(LICENCES))
    if LICENCES[lic]["author"] and not (meta.get("author") or "").strip():
        raise HubError("CC-BY needs the author's name (it goes into CREDITS.txt)")
    if LICENCES[lic]["author"] and not (meta.get("url") or "").strip():
        raise HubError("CC-BY needs the asset's web page (URL) for the credit line")
    if meta.get("source") not in SOURCES:
        raise HubError("pick a source: %s" % ", ".join(SOURCES))


def import_asset(cand, meta, options=None, lib_root=None, log=_log_default, hash_file=None):
    """cand: a scan() row. meta: {source, licence, author, url, title, where}. options: targets, units, up, scale,
    lods, max_tex, fit_budget, flip_normal_y, keep_source. -> {"manifest", "dir", "manifest_path"}"""
    check_meta(meta)
    o = {"targets": ["bo3", "waw", "bo1", "bo7"], "units": "auto", "up": "auto", "scale": 1.0, "lods": DEFAULT_LODS,
         "max_tex": 2048, "fit_budget": True, "flip_normal_y": False, "keep_source": False}
    o.update(options or {})
    lib_root = lib_root or DEFAULT_LIB
    name = safe_name(meta.get("name") or cand["name"])
    edir = _entry_dir(lib_root, meta["source"], name)
    if os.path.isdir(edir):
        shutil.rmtree(edir)
    os.makedirs(edir)
    work = os.path.join(edir, "work")
    man = {"format": MANIFEST_FORMAT, "version": 1, "name": name, "kind": cand["kind"],
           "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "source": {"key": meta["source"], "label": SOURCES[meta["source"]]["label"],
                      "tool": SOURCES[meta["source"]]["tool"],
                      "game_or_site": meta.get("where") or SOURCES[meta["source"]]["where"]},
           "licence": {"id": meta["licence"], "author": (meta.get("author") or "").strip(),
                       "url": (meta.get("url") or "").strip(), "title": (meta.get("title") or cand["name"]).strip()},
           "local_only": meta["licence"] in LOCAL_ONLY, "publish": LICENCES[meta["licence"]]["publish"],
           "inputs": [], "outputs": [], "targets": {}, "cleanup": {}, "notes": []}
    for f in cand["files"] + [t for t in cand.get("textures", []) if t not in cand["files"]]:
        full, head, n = sha256_file(f)
        man["inputs"].append({"file": f, "sha256": full, "head_sha256": head, "bytes": n})
    if o["keep_source"]:
        sd = os.path.join(edir, "source")
        os.makedirs(sd)
        for f in man["inputs"]:
            shutil.copy2(f["file"], sd)
    if cand["kind"] == "model":
        _import_model(cand, man, o, edir, work, log)
    elif cand["kind"] == "texture":
        _import_texture(cand, man, o, edir, work, log)
    elif cand["kind"] == "audio":
        _import_audio(cand, man, o, edir, log)
    else:
        raise HubError("unknown kind %s" % cand["kind"])
    if man["licence"]["id"] == "CC-BY":
        with open(os.path.join(edir, "CREDITS.txt"), "w", encoding="utf-8") as fh:
            fh.write(credit_line(man) + "\n")
    for dp, _d, fns in os.walk(edir):
        for fn in fns:
            p = os.path.join(dp, fn)
            if fn == MANIFEST_NAME:
                continue
            full, head, n = sha256_file(p)
            man["outputs"].append({"file": os.path.relpath(p, edir), "sha256": full, "head_sha256": head, "bytes": n})
    mp = os.path.join(edir, MANIFEST_NAME)
    with open(mp, "w", encoding="utf-8") as fh:
        json.dump(man, fh, indent=1)
    build_credits(lib_root)
    rebuild_hash_list(lib_root, hash_file)
    log("saved %s (%s, %s)" % (edir, man["licence"]["id"], "LOCAL ONLY" if man["local_only"] else man["publish"]))
    return {"manifest": man, "dir": edir, "manifest_path": mp}


def _import_model(cand, man, o, edir, work, log):
    import model_convert as MC
    src = load_source(cand["file"], os.path.join(work, "src"), cand.get("textures"), log)
    raw_tris = src.tris()
    src = normalise(src, o["units"], o["up"], o["scale"])
    targets = [t for t in o["targets"] if t in TARGETS]
    real = [t for t in targets if not TARGETS[t]["placeholder"]]
    budget = min(TARGETS[t]["lod0_tris"] for t in (real or targets)) if targets else 0
    fit = None
    if o["fit_budget"]:
        src, fit = fit_budget(src, budget, log)
    b = src.bounds()
    man["cleanup"] = {"source_format": src.format, "source_tris": raw_tris, "lod0_tris": src.tris(),
                      "verts": src.verts(), "units_in": "inches", "up": "Z",
                      "size_inches": [round(float(x), 2) for x in (b[1] - b[0])] if b else None,
                      "budget_fit": fit, "joints_in_source": src.joints, "lods": o["lods"]}
    man["notes"] += src.notes
    # 1) visual bundle (OBJ + MTL + textures) -> model_convert.py: LODs, pow2 textures, NOG, LOD0 dedup, .cast
    bundle = os.path.join(work, "bundle")
    rdir = os.path.join(bundle, "rooms", man["name"])
    tdir = os.path.join(bundle, "textures")
    os.makedirs(rdir)
    os.makedirs(tdir)
    mats_rows, tex_png = [], {}
    for mname, m in src.materials.items():
        row = {"name": mname, "textures": {}, "colour_map": None, "normal_map": None, "notes": []}
        for role in ("colour", "normal"):
            if m.get(role) and os.path.isfile(m[role]):
                png = prepare_texture(m[role], role, tdir)
                if role == "normal" and o["flip_normal_y"]:
                    from PIL import Image
                    a = np.asarray(Image.open(png).convert("RGB")).copy()
                    a[..., 1] = 255 - a[..., 1]
                    Image.fromarray(a, "RGB").save(png)
                row["colour_map" if role == "colour" else "normal_map"] = os.path.basename(png)
                tex_png.setdefault(mname, {})[role] = png
        mats_rows.append(row)
    objp = os.path.join(rdir, man["name"] + ".obj")
    with open(os.path.join(rdir, man["name"] + ".mtl"), "w", encoding="utf-8") as fh:
        for r in mats_rows:
            fh.write("newmtl %s\nKd 0.8 0.8 0.8\n" % r["name"])
            if r["colour_map"]:
                fh.write("map_Kd ../../textures/%s\n" % r["colour_map"])
            if r["normal_map"]:
                fh.write("norm ../../textures/%s\n" % r["normal_map"])
    with open(objp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Blackwing Asset Import Hub: %s (inches, Z up)\nmtllib %s.mtl\n" % (man["name"], man["name"]))
        base_v = 0
        for s in src.surfaces:
            n = s["nrm"] if s["nrm"] is not None else MC.fix_normals(s["pos"], np.zeros_like(s["pos"]), s["idx"])
            s["nrm"] = n
            fh.write("".join("v %.5f %.5f %.5f\n" % tuple(p) for p in s["pos"]))
            fh.write("".join("vt %.6f %.6f\n" % tuple(t) for t in s["uv"]))
            fh.write("".join("vn %.5f %.5f %.5f\n" % tuple(x) for x in n))
            fh.write("usemtl %s\n" % s["material"])
            fh.write("".join("f %d/%d/%d %d/%d/%d %d/%d/%d\n" % (a + base_v, a + base_v, a + base_v, b2 + base_v,
                                                                 b2 + base_v, b2 + base_v, c + base_v, c + base_v,
                                                                 c + base_v) for a, b2, c in (s["idx"] + 1)))
            base_v += len(s["pos"])
    manifest = {"format": "blackwing_visual_bundle", "version": 1, "project": "hub_" + man["name"], "host": "",
                "rooms": [{"room": man["name"], "name": man["name"], "level": 0, "transform": {},
                           "mesh": {"format": "obj", "file": "rooms/%s/%s.obj" % (man["name"], man["name"]),
                                    "mtl": "rooms/%s/%s.mtl" % (man["name"], man["name"])},
                           "materials": mats_rows, "verts": src.verts(), "triangles": src.tris(), "objects": 1,
                           "bounds_bo7": None, "top_objects": []}]}
    with open(os.path.join(bundle, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1)
    bw_models = os.path.join(edir, "bw_models")
    logs = []
    MC.convert(bundle, lods=[float(x) for x in o["lods"]], max_tex=int(o["max_tex"]), dds=False, cast=True,
               out=bw_models, log=logs.append, pow2="nearest")
    if any(r.get("normal_map") for r in mats_rows):
        try:
            import normal_fidelity as NF
            NF.rebuild_bundle(bw_models, bundle, flip_y=False)
            logs.append("normal_fidelity: NOG rebuilt from the source normal maps (renormalised)")
        except Exception as e:  # noqa: BLE001
            logs.append("normal_fidelity skipped (%s)" % e)
    for ln in logs:
        log("  " + str(ln))
    man["cleanup"]["convert_log"] = [str(x) for x in logs][-40:]
    man["checks"] = _run_checks(bundle, bw_models, objp)
    log("checks: %s" % man["checks"].get("verdict"))
    # 2) per-target outputs
    for t in targets:
        man["targets"][t] = _write_target(t, man, src, tex_png, o, edir, log)


def _run_checks(bundle, bw_models, objp):
    rep = {}
    try:
        import model_viewer_core as MVC
        folders = MVC.find_models(bw_models)
        rows = []
        for f in folders:
            r = MVC.run_checks(MVC.load_model(f))
            ok, txt = MVC.verdict(r)
            rows.append({"model": os.path.basename(f), "pass": ok, "verdict": txt, "bad": r.get("bad", [])[:10],
                         "warn": r.get("warn", [])[:10]})
        rep["model_viewer"] = rows
        rep["verdict"] = "PASS" if rows and all(r["pass"] for r in rows) else "FAIL"
    except Exception as e:  # noqa: BLE001
        rep["verdict"] = "not run (%s)" % e
    try:
        import winding_check as WC
        w = WC.check_obj(objp)
        rep["winding"] = {"bad": w.get("bad", [])[:5], "warn": w.get("warn", [])[:5], "summary": w.get("summary")}
    except Exception as e:  # noqa: BLE001
        rep["winding"] = "not run (%s)" % e
    try:
        import lod0_dedup as L0D
        rep["lod0_dedup_source"] = L0D.check_obj(objp)
    except Exception as e:  # noqa: BLE001
        rep["lod0_dedup_source"] = "not run (%s)" % e
    try:
        from pathlib import Path
        import check_model_lod_uv as CLU
        rep["lod_uv"] = CLU.check(Path(bundle) / "manifest.json", Path(bw_models))
    except Exception as e:  # noqa: BLE001
        rep["lod_uv"] = "not run (%s)" % e
    return json.loads(json.dumps(rep, default=str))


def _write_target(t, man, src, tex_png, o, edir, log):
    spec = TARGETS[t]
    tdir = os.path.join(edir, "targets", t)
    os.makedirs(tdir, exist_ok=True)
    over = []
    if src.tris() > spec["lod0_tris"]:
        over.append("LOD0 %d triangles > %s budget %d" % (src.tris(), t, spec["lod0_tris"]))
    big = [s["material"] for s in src.surfaces if len(s["pos"]) > spec["surface_verts"]]
    if big:
        over.append("surface verts over %d: %s" % (spec["surface_verts"], ", ".join(big[:5])))
    if src.joints and spec["bones"] and src.joints > spec["bones"]:
        over.append("rig has %d bones > %s limit %d" % (src.joints, t, spec["bones"]))
    rig = ("source rig (%d joints) exported RIGID (bind pose, 1 bone); rig export is not built yet" % src.joints
           if src.joints else "rigid prop (1 bone)")
    if spec["placeholder"]:
        with open(os.path.join(tdir, "README.txt"), "w", encoding="utf-8") as fh:
            fh.write("BO7 PLACEHOLDER - only if Kronos adds model support.\n\nThe converted model data for BO7 is in "
                     "..\\..\\bw_models (model_convert.py format: mesh.json, lodN.bin, textures, .cast).\nBO7 cannot "
                     "load it today; nothing here is installed anywhere.\n")
        return {"status": "placeholder", "note": "only if Kronos adds model support", "budget": over or "ok",
                "data": "bw_models"}
    mat_files, gdt_mats = {}, {}
    for mname, roles in tex_png.items():
        for role, png in roles.items():
            im = _open_image(png)
            im = im.convert("RGBA" if im.mode == "RGBA" else "RGB")
            im, _info = pow2_image(im, min(int(o["max_tex"]), spec["max_tex"]), role)
            fn = "%s_%s%s" % (mname, "c" if role == "colour" else "n", spec["tex_ext"])
            save_texture(im, os.path.join(tdir, fn))
            if role == "colour":
                mat_files[mname] = fn
            gdt_mats.setdefault(mname, {})[role] = fn
    for mname in src.materials:
        gdt_mats.setdefault(mname, {})
    import model_convert as MC
    lod_files, lod_rows = [], []
    for li, ratio in enumerate(o["lods"]):
        surfs = []
        for s in src.surfaces:
            if li == 0:
                surfs.append((s["material"], s["pos"], s["uv"], s["nrm"], s["idx"]))
            else:
                p2, u2, n2, i2 = MC.simplify(s["pos"], s["uv"], s["nrm"], s["idx"], float(ratio))[:4]
                if len(i2):
                    surfs.append((s["material"], p2, u2, n2, i2))
        if not surfs:
            continue
        fn = "%s_LOD%d.xmodel_export" % (man["name"], li)
        st = write_xmodel_export(os.path.join(tdir, fn), man["name"], surfs, mat_files,
                                 "%s LOD%d for %s" % (man["name"], li, spec["label"]))
        lod_files.append(fn)
        lod_rows.append({"lod": li, "file": fn, "tris": st["tris"], "verts": st["verts"]})
    with open(os.path.join(tdir, man["name"] + ".gdt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_gdt_stub(t, man["name"], lod_files, gdt_mats))
    with open(os.path.join(tdir, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write("%s - %s\n\n%s\nFiles: %s\nTextures: %s\nBudget: %s\n\nCopy the folder into your mod tools "
                 "model_export / texture_assets, open the .gdt in %s and check every field (it is a starting point).\n"
                 "Licence: %s%s\n" % (
                     man["name"], spec["label"], rig, ", ".join(lod_files), ", ".join(sorted(mat_files.values())) or
                     "none", "; ".join(over) or "within budget", "APE" if t == "bo3" else "Asset Manager",
                     man["licence"]["id"], " - LOCAL USE ONLY, never publish" if man["local_only"] else ""))
    log("  %s: %d LOD files, %d textures%s" % (t, len(lod_files), len(mat_files), (" - " + "; ".join(over)) if over else ""))
    return {"status": "written", "lods": lod_rows, "textures": sorted(mat_files.values()), "budget": over or "ok",
            "rig": rig, "folder": os.path.relpath(tdir, edir)}


def _import_texture(cand, man, o, edir, work, log):
    role = cand.get("role") or _texture_role(cand["name"])
    png = prepare_texture(cand["file"], role, work)
    if o["flip_normal_y"] and role == "normal":
        from PIL import Image
        a = np.asarray(Image.open(png).convert("RGB")).copy()
        a[..., 1] = 255 - a[..., 1]
        Image.fromarray(a, "RGB").save(png)
    im0 = _open_image(png)
    man["cleanup"] = {"role": role, "source_size": list(im0.size)}
    for t in o["targets"]:
        if t not in TARGETS:
            continue
        spec = TARGETS[t]
        tdir = os.path.join(edir, "targets", t)
        os.makedirs(tdir, exist_ok=True)
        im = im0.convert("RGBA" if im0.mode == "RGBA" else "RGB")
        im, info = pow2_image(im, min(int(o["max_tex"]), spec["max_tex"]), role)
        fn = "%s%s" % (man["name"], spec["tex_ext"])
        save_texture(im, os.path.join(tdir, fn))
        row = {"status": "written", "file": os.path.join("targets", t, fn), "size": list(im.size), "pow2": info}
        if t == "bo7":
            row["note"] = "PNG for Kronos Assets\\Images / mods\\<mod>\\images (image replacement by name only)"
            try:
                import texture_pow2_mips as TPM
                row["mips"] = TPM.write_png_mips(im, os.path.join(tdir, fn), kind="normal" if role == "normal"
                                                 else "colour")
            except Exception as e:  # noqa: BLE001
                row["mips"] = "not written (%s)" % e
        man["targets"][t] = json.loads(json.dumps(row, default=str))
        log("  %s: %s %dx%d" % (t, fn, im.size[0], im.size[1]))


def _import_audio(cand, man, o, edir, log):
    ff = find_ffmpeg()
    fmt = {"bo3": ("wav", 48000), "waw": ("wav", 44100), "bo1": ("wav", 44100), "bo7": ("ogg", 48000)}
    man["cleanup"] = {"ffmpeg": bool(ff)}
    for t in o["targets"]:
        if t not in fmt:
            continue
        ext, rate = fmt[t]
        tdir = os.path.join(edir, "targets", t)
        os.makedirs(tdir, exist_ok=True)
        dst = os.path.join(tdir, "%s.%s" % (man["name"], ext))
        if ff:
            args = [ff, "-y", "-v", "error", "-i", cand["file"], "-ar", str(rate)]
            args += ["-c:a", "pcm_s16le"] if ext == "wav" else ["-c:a", "libvorbis", "-q:a", "5"]
            r = subprocess.run(args + [dst], capture_output=True, text=True, errors="replace", creationflags=NOWIN,
                               timeout=600)
            ok = r.returncode == 0 and os.path.isfile(dst)
            man["targets"][t] = {"status": "written" if ok else "failed", "file": os.path.relpath(dst, edir),
                                 "rate": rate, "error": None if ok else r.stderr[-300:]}
        elif cand["file"].lower().endswith("." + ext):
            shutil.copy2(cand["file"], dst)
            man["targets"][t] = {"status": "copied (no ffmpeg: rate not changed)", "file": os.path.relpath(dst, edir)}
        else:
            man["targets"][t] = {"status": "skipped: needs ffmpeg to convert %s -> %s" % (cand["format"], ext)}
        log("  %s: %s" % (t, man["targets"][t]["status"]))


# ------------------------------------------------------------------------------------------------ library / credits / hashes
def library(lib_root=None):
    lib_root = lib_root or DEFAULT_LIB
    out = []
    if not os.path.isdir(lib_root):
        return out
    for dp, dns, fns in os.walk(lib_root):
        dns[:] = [d for d in dns if d not in ("work", "targets", "bw_models", "source")]
        if MANIFEST_NAME in fns:
            try:
                with open(os.path.join(dp, MANIFEST_NAME), encoding="utf-8") as fh:
                    m = json.load(fh)
            except (OSError, ValueError):
                continue
            if m.get("format") == MANIFEST_FORMAT:
                m["_dir"] = dp
                out.append(m)
    return sorted(out, key=lambda m: (m["source"]["key"], m["name"]))


def credit_line(m):
    lic = m["licence"]
    title = lic.get("title") or m["name"]
    if lic["id"] == "CC-BY":
        return ('"%s" by %s (%s), licensed under Creative Commons Attribution 4.0 (CC BY 4.0, %s). Changes: converted, '
                'rescaled and re-textured for Call of Duty mod tools by the Blackwing team.'
                % (title, lic["author"], lic["url"], CC_BY_URL))
    if lic["id"] == "CC0":
        return '"%s"%s%s - CC0 (public domain), thank you.' % (
            title, (" by " + lic["author"]) if lic.get("author") else "", (" (%s)" % lic["url"]) if lic.get("url") else "")
    return ""


def build_credits(lib_root=None):
    lib_root = lib_root or DEFAULT_LIB
    lib = library(lib_root)
    need = [m for m in lib if m["licence"]["id"] == "CC-BY"]
    thanks = [m for m in lib if m["licence"]["id"] == "CC0"]
    lines = ["Blackwing asset credits (built by tools/asset_hub_core.py, %s)" % datetime.date.today().isoformat(), ""]
    lines += ["Creative Commons Attribution (required):"] + ["  " + credit_line(m) for m in need] + (
        ["  (none)"] if not need else [])
    lines += ["", "CC0 (not required, listed with thanks):"] + ["  " + credit_line(m) for m in thanks] + (
        ["  (none)"] if not thanks else [])
    os.makedirs(lib_root, exist_ok=True)
    p = os.path.join(lib_root, "CREDITS.txt")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return p


def rebuild_hash_list(lib_root=None, hash_file=None):
    """data\\asset_hub_local_only_hashes.json from every manifest: local_only (BLOCK), attribution (CC-BY: OK only
    with a credit line naming the author), cleared (own / CC0). Keys are the head sha256 publish_safety computes."""
    lib_root = lib_root or DEFAULT_LIB
    hash_file = hash_file or HASH_FILE
    d = {"_about": "Asset Import Hub (tools/asset_hub_core.py) hash list. publish_safety.py BLOCKS every file whose "
                   "sha256 of the first 8 MB is under local_only (game assets / store licences: LOCAL USE ONLY), "
                   "needs a credit line naming the author for attribution (CC-BY), and accepts cleared (own / CC0). "
                   "Rebuilt from the asset library manifests on every import.",
         "library": lib_root, "local_only": {}, "attribution": {}, "cleared": {}}
    try:
        with open(hash_file, encoding="utf-8") as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        old = {}
    for sec in ("local_only", "attribution", "cleared"):   # keep entries of other libraries (other PCs / roots)
        for k, v in (old.get(sec) or {}).items():
            if isinstance(v, dict) and v.get("library") not in (None, lib_root):
                d[sec][k] = v
    for m in library(lib_root):
        lic = m["licence"]["id"]
        sec = "local_only" if lic in LOCAL_ONLY else "attribution" if lic == "CC-BY" else "cleared"
        for f in m.get("inputs", []) + m.get("outputs", []):
            h = f.get("head_sha256")
            if not h:
                continue
            row = {"label": "%s/%s %s" % (m["source"]["key"], m["name"], os.path.basename(f["file"])), "licence": lic,
                   "library": lib_root, "author": m["licence"].get("author", ""), "url": m["licence"].get("url", "")}
            if sec != "local_only" and h in d["local_only"]:
                continue                 # the same bytes are also known as local-only: the stricter rule wins
            if sec == "local_only":
                d["attribution"].pop(h, None)
                d["cleared"].pop(h, None)
            d[sec][h] = row
    os.makedirs(os.path.dirname(hash_file), exist_ok=True)
    tmp = hash_file + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.replace(tmp, hash_file)
    return {k: len(d[k]) for k in ("local_only", "attribution", "cleared")}


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Asset Import Hub (files already on disk only)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("paths", nargs="+")
    ps = sub.add_parser("project-scan", help="inventory an editable project and resolve map dependencies")
    ps.add_argument("root")
    ps.add_argument("--out", default="")
    ps.add_argument("--asset-root", action="append", default=[])
    i = sub.add_parser("import")
    i.add_argument("file")
    i.add_argument("--source", required=True, choices=list(SOURCES))
    i.add_argument("--licence", choices=list(LICENCES))
    i.add_argument("--author", default="")
    i.add_argument("--url", default="")
    i.add_argument("--title", default="")
    i.add_argument("--where", default="")
    i.add_argument("--name", default="")
    i.add_argument("--targets", default="bo3,waw,bo1,bo7")
    i.add_argument("--units", default="auto", choices=["auto", "m", "cm", "in"])
    i.add_argument("--up", default="auto", choices=["auto", "y", "z"])
    i.add_argument("--scale", type=float, default=1.0)
    i.add_argument("--max-tex", type=int, default=2048)
    i.add_argument("--no-fit", action="store_true")
    i.add_argument("--flip-normal-y", action="store_true")
    i.add_argument("--lib", default=None)
    for n in ("list", "credits", "hashes"):
        x = sub.add_parser(n)
        x.add_argument("--lib", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "scan":
        for c in scan(a.paths):
            print("%-8s %-30s %s%s" % (c["kind"], c["name"], c["file"],
                                       ("  (+%d textures)" % len(c["textures"])) if c["kind"] == "model" else ""))
        return 0
    if a.cmd == "project-scan":
        result = scan_project(a.root, asset_roots=a.asset_root)
        payload = json.dumps(result, indent=2)
        if a.out:
            Path(a.out).write_text(payload, encoding="utf-8")
            print(json.dumps({"inventory": a.out, "counts": result["counts"],
                              "maps": len(result["map_dependencies"])}))
        else:
            print(payload)
        return 0
    if a.cmd == "import":
        cands = [c for c in scan([a.file]) if os.path.normcase(c["file"]) == os.path.normcase(os.path.abspath(a.file))]
        if not cands:
            print("not importable: %s" % a.file)
            return 2
        meta = {"source": a.source, "licence": a.licence or SOURCES[a.source]["licence"], "author": a.author,
                "url": a.url, "title": a.title, "where": a.where, "name": a.name}
        try:
            r = import_asset(cands[0], meta, {"targets": [t for t in a.targets.split(",") if t], "units": a.units,
                                              "up": a.up, "scale": a.scale, "max_tex": a.max_tex,
                                              "fit_budget": not a.no_fit, "flip_normal_y": a.flip_normal_y}, a.lib)
        except HubError as e:
            print("ERROR: %s" % e)
            return 1
        print(r["manifest_path"])
        return 0
    if a.cmd == "list":
        for m in library(a.lib):
            print("%-12s %-30s %-8s %-22s %s" % (m["source"]["key"], m["name"], m["kind"], m["licence"]["id"], m["date"]))
        return 0
    if a.cmd == "credits":
        print(build_credits(a.lib))
        return 0
    if a.cmd == "hashes":
        print(rebuild_hash_list(a.lib))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
