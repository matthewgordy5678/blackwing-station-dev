r"""model_convert_fix.py - OFFLINE fixes for the known losses in model_convert.py.

This module does NOT replace model_convert.py. It is a companion that
model_convert.py can import (guarded: it still works without it) and that
can also run on its own against an already-converted ``bw_models/`` folder.

What it fixes (all offline, stdlib + numpy + Pillow, no game touch):

  1. BC7 DDS.  model_convert.py writes colour DDS as BC1 (opaque) / BC3
     (alpha) and NOG DDS as uncompressed RGBA, and only *notes* BC7 as a
     target format. This module tries a real BC7 encoder first
     (``texconv`` on PATH, or the program named by ``BW_BC7_ENCODER``),
     and VERIFIES the file it produces by parsing the DDS header
     (DX10 FourCC + dxgiFormat 98/99). If no real encoder is available
     it falls back to the BC1/BC3 (colour) / uncompressed (NOG) output
     and records the fact honestly -- it never labels a file BC7 that
     is not BC7. It also writes ``bc7_jobs.json``: one exact texconv
     command per texture, so the Windows build can produce real BC7.
     Pillow alone cannot do this: Pillow 10.2.0 here silently writes
     uncompressed 32-bit RGBA for every ``pixel_format`` asked for
     (BC7/DXT1/DXT5/BC5 all came out 384 bytes for an 8x8 image, no
     FourCC), so the on-disk format is always re-checked, never assumed.
  2. Extra material slots.  model_convert.py only carries colour
     (0x47) + NOG (0x48). The visual bundle's material dict already
     holds every MTL map in ``textures`` (map_Kd, map_Bump, map_Ke,
     ...), but only map_Kd / map_Bump are read. This module carries
     emissive (map_Ke, semantic 0x4A), detail and thermal (semantic
     0x05 -- see the warning below), specular and roughness when the
     source has them, instead of dropping them.
  3. UV repair.  A pure-stdlib/numpy pass over the lod bins: non-finite
     UVs are replaced with the surface median UV; triangles that are
     collapsed in UV (3D area > 1e-6, UV area < 1e-10) get their UVs
     re-projected from 3D position -- but ONLY for vertices that belong
     to collapsed triangles alone. A vertex shared with a healthy
     triangle is left alone (moving it would smear the healthy one)
     and is named as unrepairable. UVs beyond +/-16 are TILING and
     are left untouched on purpose; they are reported, not repaired.
  4. Measured LOD switch distances.  model_convert.py suggests
     ``radius * (0 if LOD0 else 2 ** (lod + 1))`` (LOD1 4x, LOD2 8x,
     LOD3 16x radius). This module measures the real geometric error
     of each LOD against LOD0 (95th-percentile nearest-neighbour
     distance, inches) and converts it to a distance with the
     screen-space rule ``d = error * screen_h / (2 * tan(fov/2) *
     max_pixel_error)`` (defaults: 70 deg fov, 1080 px, 2 px), clamped
     to [radius * 0.5, radius * 64]. The old suggestion is kept in
     ``switch_distance``; the measured value goes in
     ``switch_distance_measured``.

What it will NOT do (read this before integrating):
  * It will NOT make BO7 load any BO3 model or texture in-game.
    Kronos v1.42 cannot load new models, materials, zones or world
    textures; that waits for a supported loader (Kronos / Hina /
    official). A BC7 file is still just an offline file until then.
  * BC7 is the *expected* IW-family format, NOT verified against
    BO7's own loader. The slot ids 0x4A (emissive) and 0x05 (detail /
    thermal) are recorded from the source material / the converter's
    own notes; they are NOT asserted as BO7-native slot ids.
  * It will NOT fix a model whose source data is missing (a texture
    file that does not exist is reported, not invented), and it will
    NOT publish game assets: everything it writes stays under the
    bundle folder, and ``tools\\publish_safety.py`` still gates any
    push to GitHub / Drive.

  model_convert_fix.py fix <bw_models dir> [--bc7] [--repair-uv] [--lod-distances]
                         [--all] [--dry-run] [--json] [--config config.json]
                         [--profile] [--timing-report timing.json]
       exit 0 = ok / everything fixed, 1 = unrepairable UVs remain
       (a BC7 fallback is a warning, not a failure -- it is expected
       on any machine without texconv), 2 = no bundle / bad input
  model_convert_fix.py slots <visual bundle dir> --out <bw_models dir>
      carry extra slots from a visual bundle's materials into the
      bw_models textures/ + slots.json (merged into material.json by
      the convert-time hook; see INTEGRATION.md)
"""
import argparse
import hashlib
import json
import logging
import math
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow is a stated Blackwing dep
    Image = None

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration loading
# ---------------------------------------------------------------------------
DEFAULT_CONFIG = {
    "uv": {
        "uv_area_eps": 1e-10,
        "pos_area_eps": 1e-6,
        "tile_limit": 16.0,
        "chunk_size": 50000  # Process triangles in chunks for memory efficiency
    },
    "lod": {
        "fov_deg": 70.0,
        "screen_height": 1080,
        "max_pixel_error": 2.0,
        "min_switch_multiplier": 0.5,
        "max_switch_multiplier": 64.0
    },
    "bc7": {
        "encoder_env": "BW_BC7_ENCODER",
        "encoder_names": ["texconv", "texconv.exe"],
        "verify_output": True
    },
    "performance": {
        "profile": False,
        "timing_report": None,
        "max_triangles_per_chunk": 100000
    }
}

def load_config(config_path=None):
    """Load configuration from file or use defaults."""
    config = DEFAULT_CONFIG.copy()
    if config_path and os.path.isfile(config_path):
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                user_config = json.load(f)
            # Deep merge
            for key, value in user_config.items():
                if key in config and isinstance(config[key], dict) and isinstance(value, dict):
                    config[key].update(value)
                else:
                    config[key] = value
            log.info(f"Loaded config from {config_path}")
        except Exception as e:
            log.warning(f"Failed to load config from {config_path}: {e}, using defaults")
    return config


# ---------------------------------------------------------------------------
# DDS header parsing / verification (never trust a label, read the file)
# ---------------------------------------------------------------------------
# DXGI formats we care about (from the DX10 extended header, +20 bytes).
DXGI_FORMATS = {
    71: "BC1_UNORM", 72: "BC1_UNORM_SRGB", 74: "BC2_UNORM", 75: "BC2_UNORM_SRGB",
    77: "BC3_UNORM", 78: "BC3_UNORM_SRGB", 80: "BC4_UNORM", 83: "BC5_UNORM",
    98: "BC7_UNORM", 99: "BC7_UNORM_SRGB",
}
FOURCC_FORMATS = {b"DXT1": "BC1/DXT1", b"DXT3": "BC2/DXT3", b"DXT5": "BC3/DXT5",
                  b"BC4U": "BC4", b"BC5U": "BC5", b"ATI2": "BC5 (ATI2)"}


def dds_format_of(path):
    """Return the *verified* format of a DDS file by parsing its header.

    Examples: "BC7_UNORM_SRGB (DX10 99)", "BC1/DXT1", "BC3/DXT5",
    "uncompressed A8R8G8B8", "not a DDS file", "truncated DDS header".
    """
    try:
        with open(path, "rb") as f:
            head = f.read(148)
    except OSError:
        return "unreadable"
    if len(head) < 128 or head[:4] != b"DDS ":
        return "not a DDS file"
    # DDS_PIXELFORMAT starts at offset 76: dwSize, dwFlags, dwFourCC, ...
    _pf_size, pf_flags, fourcc = struct.unpack_from("<III", head, 76)
    fourcc_b = fourcc.to_bytes(4, "little")
    if fourcc == 0x30315844:  # "DX10"
        if len(head) < 148:
            return "DX10 header truncated"
        dxgi = struct.unpack_from("<I", head, 128)[0]
        return "%s (DX10 %d)" % (DXGI_FORMATS.get(dxgi, "DXGI %d" % dxgi), dxgi)
    if fourcc_b in FOURCC_FORMATS:
        return FOURCC_FORMATS[fourcc_b]
    bitcount = struct.unpack_from("<I", head, 88)[0]
    if pf_flags & 0x41:  # DDPF_RGB | DDPF_ALPHAPIXELS
        return "uncompressed A8R8G8B8" if bitcount == 32 else "uncompressed RGB (%d-bit)" % bitcount
    return "unknown DDS (fourcc %r)" % fourcc_b


def is_bc7_format(fmt):
    return fmt.startswith("BC7")


# ---------------------------------------------------------------------------
# BC7 encoder discovery
# ---------------------------------------------------------------------------
def find_bc7_encoder():
    """-> (kind, path) or None. texconv (DirectXTex) is the only
    external encoder wired in by name, because its flags are stable
    and testable; anything else goes through BW_BC7_ENCODER as a
    command template the user supplies (see encode_dds)."""
    env = os.environ.get("BW_BC7_ENCODER", "").strip()
    if env:
        return ("custom", env)
    for name in ("texconv", "texconv.exe"):
        p = shutil.which(name)
        if p:
            return ("texconv", p)
    return None


def _texconv_command(exe, png_in, dds_out, srgb):
    fmt = "BC7_UNORM_SRGB" if srgb else "BC7_UNORM"
    return [exe, "-f", fmt, "-o", os.path.dirname(dds_out) or ".", "-y",
            "-n", os.path.basename(dds_out), png_in]


def encode_dds(im, dds_path, srgb=True, kind="colour", encoder=None):
    """Write im to dds_path as BC7 if a real encoder is available,
    otherwise as the honest fallback (BC1 opaque / BC3 alpha for
    colour, uncompressed RGBA for NOG). Always verifies the result
    by parsing the header. Returns a report dict; never claims BC7
    for a file that is not BC7.

    encoder: None (auto-detect), ("texconv", path), ("custom", template)
    where a custom template may use {in} {out} {format} placeholders.
    """
    if Image is None:
        raise RuntimeError("Pillow is required to write textures")
    encoder = encoder if encoder is not None else find_bc7_encoder()
    os.makedirs(os.path.dirname(dds_path) or ".", exist_ok=True)
    report = {"dds": os.path.basename(dds_path), "bc7_status": "fallback",
              "encoder": None, "command": None, "dds_format": None}
    png_tmp = dds_path + ".bc7src.png"
    try:
        im.convert("RGBA").save(png_tmp)
        if encoder is not None:
            ekind, epath = encoder
            if ekind == "texconv":
                cmd = _texconv_command(epath, png_tmp, dds_path, srgb)
            else:  # custom template supplied by the user
                fmt = "BC7_UNORM_SRGB" if srgb else "BC7_UNORM"
                cmd = [a.replace("{in}", png_tmp).replace("{out}", dds_path)
                       .replace("{format}", fmt) for a in epath.split()]
            report["encoder"] = ekind
            report["command"] = " ".join(cmd)
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                if r.returncode == 0 and os.path.isfile(dds_path):
                    fmt = dds_format_of(dds_path)
                    if is_bc7_format(fmt):
                        report["dds_format"] = fmt
                        report["bc7_status"] = "encoded"
                        return report
                    report["note"] = "encoder ran but produced %s, not BC7" % fmt
            except (OSError, subprocess.TimeoutExpired) as exc:
                report["note"] = "encoder failed: %s" % exc
        # Fallback: Pillow BC1/BC3 for colour, uncompressed for NOG.
        # Pillow 10.2 here ignores pixel_format and writes uncompressed
        # RGBA for every format, so the result is always re-verified.
        if kind == "nog":
            im.convert("RGBA").save(dds_path)
        else:
            has_a = im.convert("RGBA").getextrema()[3][0] < 250
            im.convert("RGBA").save(dds_path, pixel_format="DXT5" if has_a else "DXT1")
        report["dds_format"] = dds_format_of(dds_path)
        report["bc7_status"] = "fallback"
        report["fallback_format"] = report["dds_format"]
        return report
    finally:
        try:
            os.remove(png_tmp)
        except OSError:
            pass


def bc7_job(source_png, target_dds, srgb, reason="no BC7 encoder on this machine"):
    """One entry for bc7_jobs.json: the exact texconv command that
    produces real BC7 for this texture on a machine with DirectXTex."""
    fmt = "BC7_UNORM_SRGB" if srgb else "BC7_UNORM"
    return {"source_png": source_png, "target_dds": target_dds, "format": fmt,
            "texconv": "texconv -f %s -o <textures dir> -y -n %s %s" % (
                fmt, os.path.basename(target_dds), os.path.basename(source_png)),
            "reason": reason}


# ---------------------------------------------------------------------------
# Extra material slots
# ---------------------------------------------------------------------------
# MTL key (visual_bundle "textures" dict) or material top-level key ->
# (slot name, semantic label, sRGB?). The 0x4A / 0x05 ids come from
# model_convert.py's own notes; they are NOT verified against BO7's
# loader, and the README says so.
SLOT_KEYS = [
    ("map_ke", "emissive_map", "emissive", "0x4A emissive", True),
    ("map_detail", "detail_map", "detail", "0x05 detail", True),
    ("map_thermal", "thermal_map", "thermal", "0x05 thermal (slot id unverified)", False),
    ("map_ks", "specular_map", "specular", "specular (no BO7 slot id asserted)", False),
    ("map_ns", "roughness_map", "roughness", "roughness (no BO7 slot id asserted)", False),
]


def pow2_floor(n):
    return 1 << max(2, int(math.floor(math.log2(max(4, n)))))


def carry_extra_slots(material, tex_src_dir, tex_out, max_tex=2048, dds=True, encoder=None):
    """Carry emissive / detail / thermal / specular / roughness maps
    from a visual-bundle material dict into tex_out, like
    convert_textures() does for colour + NOG. Returns
    {"slots": {slot: {...}}, "notes": [...], "bc7_jobs": [...]}.
    A slot whose file does not exist is a note, never an error."""
    if Image is None:
        raise RuntimeError("Pillow is required to write textures")
    os.makedirs(tex_out, exist_ok=True)
    textures = dict(material.get("textures") or {})
    for _mtl, top, _slot, _sem, _srgb in SLOT_KEYS:  # top-level keys count too
        if material.get(top) and top not in textures:
            textures[_mtl] = material[top]
    slots, notes, jobs = {}, [], []
    base0 = os.path.splitext(material.get("colour_map") or material.get("name", "mat"))[0]
    for mtl_key, top_key, slot, semantic, srgb in SLOT_KEYS:
        src = textures.get(mtl_key) or textures.get(top_key)
        if not src:
            continue
        src_path = os.path.join(tex_src_dir, src)
        if not os.path.isfile(src_path):
            notes.append("%s: source file missing (%s) - slot not carried" % (slot, src))
            continue
        key = hashlib.blake2s(json.dumps([material.get("name"), slot, src]).encode("utf-8"),
                              digest_size=6).hexdigest()
        base = "%s_%s_%s" % (base0[:40], slot, key)
        im = Image.open(src_path)
        has_a = im.mode in ("RGBA", "LA", "PA") and im.convert("RGBA").getextrema()[3][0] < 250
        im = im.convert("RGBA" if has_a else "RGB")
        w, h = im.size
        size = (min(max_tex, pow2_floor(w)), min(max_tex, pow2_floor(h)))
        if size != (w, h):
            im = im.resize(size, Image.LANCZOS)
        p = os.path.join(tex_out, base + ".png")
        im.save(p)
        row = {"png": "textures/" + os.path.basename(p), "size": list(size), "srgb": srgb,
               "semantic": semantic, "source": src}
        if dds:
            dp = p[:-4] + ".dds"
            enc = encode_dds(im, dp, srgb=srgb, kind="colour", encoder=encoder)
            row["dds"] = "textures/" + os.path.basename(dp)
            row["dds_format"] = enc["dds_format"]
            row["bc7_status"] = enc["bc7_status"]
            if enc["bc7_status"] != "encoded":
                jobs.append(bc7_job(row["png"], row["dds"], srgb))
        slots[slot] = row
        notes.append("%s carried from %s (%s)" % (slot, src, semantic))
    return {"slots": slots, "notes": notes, "bc7_jobs": jobs}


# ---------------------------------------------------------------------------
# UV repair
# ---------------------------------------------------------------------------
# Default constants (can be overridden by config)
UV_AREA_EPS_DEFAULT = 1e-10      # same epsilons as model_convert.py / check_model_lod_uv.py
POS_AREA_EPS_DEFAULT = 1e-6
TILE_LIMIT_DEFAULT = 16.0        # advisory only: UVs beyond +/-16 are tiling, never repaired


def _get_uv_config(config):
    """Extract UV config with defaults."""
    uv_cfg = config.get("uv", {})
    return {
        "uv_area_eps": uv_cfg.get("uv_area_eps", UV_AREA_EPS_DEFAULT),
        "pos_area_eps": uv_cfg.get("pos_area_eps", POS_AREA_EPS_DEFAULT),
        "tile_limit": uv_cfg.get("tile_limit", TILE_LIMIT_DEFAULT),
        "chunk_size": uv_cfg.get("chunk_size", 50000)
    }


def _tri_areas(pos, uv, idx):
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    a3 = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2.0
    p, q, r = uv[idx[:, 0]], uv[idx[:, 1]], uv[idx[:, 2]]
    a2 = np.abs((q[:, 0] - p[:, 0]) * (r[:, 1] - p[:, 1])
                - (r[:, 0] - p[:, 0]) * (q[:, 1] - p[:, 1])) / 2.0
    return a3, a2


def _uv_density(pos, uv, idx):
    """Median |dUV| / |dPos| over healthy edges (0 when unusable)."""
    if not len(idx):
        return 0.0
    a, b = idx[:, 0], idx[:, 1]
    dp = np.linalg.norm(pos[b] - pos[a], axis=1)
    du = np.linalg.norm(uv[b] - uv[a], axis=1)
    ok = (dp > 1e-9) & np.isfinite(du)
    return float(np.median(du[ok] / dp[ok])) if ok.any() else 0.0


def repair_surface_uvs(pos, uv, idx, config=None):
    """Repair one surface's UVs in place-safe fashion.

    Returns (new_uv, report). Rules:
      * non-finite UVs -> the surface median UV (always safe);
      * a collapsed triangle (real 3D area, ~no UV area) is repaired
        ONLY for vertices that belong to collapsed triangles alone:
        their UVs are re-projected from 3D position (dominant-plane
        projection, scaled by the surface's median UV density,
        anchored on the surface UV centroid);
      * a collapsed triangle that shares a vertex with a healthy
        triangle is NOT repaired (moving that vertex would smear the
        healthy one) -- it is named in unrepairable_tris;
      * UVs beyond +/-16 are tiling: counted, never touched.
    """
    uv_config = _get_uv_config(config) if config else {
        "uv_area_eps": UV_AREA_EPS_DEFAULT,
        "pos_area_eps": POS_AREA_EPS_DEFAULT,
        "tile_limit": TILE_LIMIT_DEFAULT
    }
    
    uv = np.array(uv, dtype=np.float64).reshape(-1, 2)
    pos = np.asarray(pos, dtype=np.float64).reshape(-1, 3)
    idx = np.asarray(idx, dtype=np.int64).reshape(-1, 3)
    report = {"repaired_nonfinite": 0, "repaired_collapsed_tris": 0,
              "repaired_verts": 0, "unrepairable_tris": [], "unrepairable_verts": [],
              "tiled_verts_advisory": 0, "ok": True}
    if not len(idx) or not len(uv):
        return uv, report
    finite = np.isfinite(uv).all(axis=1)
    if not finite.all():
        med = np.median(uv[finite], axis=0) if finite.any() else np.array([0.5, 0.5])
        uv[~finite] = med
        report["repaired_nonfinite"] = int((~finite).sum())
    a3, a2 = _tri_areas(pos, uv, idx)
    collapsed = (a3 > uv_config["pos_area_eps"]) & (a2 < uv_config["uv_area_eps"])
    report["tiled_verts_advisory"] = int((np.abs(uv) > uv_config["tile_limit"]).any(axis=1).sum())
    if not collapsed.any():
        return uv, report
    healthy = ~collapsed
    # vertices used by healthy triangles: hands off.
    healthy_verts = set(np.unique(idx[healthy]).tolist()) if healthy.any() else set()
    collapsed_verts = set(np.unique(idx[collapsed]).tolist())
    repairable = collapsed_verts - healthy_verts
    unrepairable_tris = [int(i) for i in np.where(collapsed)[0]
                         if set(idx[i].tolist()) & healthy_verts]
    report["unrepairable_tris"] = unrepairable_tris
    report["unrepairable_verts"] = sorted(collapsed_verts & healthy_verts)
    if repairable:
        # Planar projection from 3D position, per collapsed triangle's
        # dominant plane, scaled by the surface UV density.
        dens = _uv_density(pos, uv, idx[healthy]) if healthy.any() else 0.0
        if dens <= 0:
            dens = 1.0 / max(1.0, float(np.max(pos.max(axis=0) - pos.min(axis=0))))
        centroid = np.median(uv, axis=0)
        pcent = pos.mean(axis=0)
        for ti in np.where(collapsed)[0]:
            if int(ti) in unrepairable_tris:
                continue
            tri = idx[ti]
            n = np.cross(pos[tri[1]] - pos[tri[0]], pos[tri[2]] - pos[tri[0]])
            drop = int(np.argmax(np.abs(n)))  # dominant axis -> drop it
            keep = [a for a in range(3) if a != drop]
            for vi in tri:
                if int(vi) in repairable:
                    uv[vi] = centroid + (pos[vi][keep] - pcent[keep]) * dens
            report["repaired_collapsed_tris"] += 1
        report["repaired_verts"] = len(repairable)
    report["ok"] = not report["unrepairable_tris"]
    return uv, report


def uv_check_local(pos, uv, idx, config=None):
    """Same rule as model_convert.uv_check / check_model_lod_uv.py."""
    uv_config = _get_uv_config(config) if config else {
        "uv_area_eps": UV_AREA_EPS_DEFAULT,
        "pos_area_eps": POS_AREA_EPS_DEFAULT,
        "tile_limit": TILE_LIMIT_DEFAULT
    }
    fin = np.isfinite(uv).all(axis=1)
    a3, a2 = _tri_areas(pos, uv, idx)
    flat = int(((a3 > uv_config["pos_area_eps"]) & (a2 < uv_config["uv_area_eps"])).sum())
    return {"non_finite": int((~fin).sum()),
            "zero_area_tris": int((a2 < uv_config["uv_area_eps"]).sum()),
            "range": [round(float(uv[fin].min()), 3), round(float(uv[fin].max()), 3)] if fin.any() else None,
            "outside_pm16": int((np.abs(uv[fin]) > uv_config["tile_limit"]).any(axis=1).sum()) if fin.any() else 0,
            "outside_pm16_advisory": True,
            "uv_flattened": flat,
            "ok": int((~fin).sum()) == 0 and flat == 0}


# ---------------------------------------------------------------------------
# lod.bin read / write (same layout as model_convert.py)
# ---------------------------------------------------------------------------
def _read_lod(model_dir, lod_row):
    """-> [(pos, uv, nrm, tan, idx, material)] per surface in a lod bin."""
    data = open(os.path.join(model_dir, lod_row["buffer"]), "rb").read()
    views = {(v["surface"], v["attr"]): v for v in lod_row["views"]}
    out = []
    for si, s in enumerate(lod_row["surfaces"]):
        def view(attr, count, comp, typ):
            v = views[(si, attr)]
            dt = np.dtype(typ)
            assert v["components"] == comp and v["bytes"] == count * comp * dt.itemsize
            return np.frombuffer(data, dtype=dt, count=count * comp,
                                 offset=v["offset"]).reshape(count, comp).astype(np.float64)
        pos = view("position", s["verts"], 3, "<f4")
        nrm = view("normal", s["verts"], 3, "<f4")
        tan = view("tangent", s["verts"], 4, "<f4")
        uv = view("uv0", s["verts"], 2, "<f4")
        iv = views[(si, "index")]
        dt = np.dtype("<u2" if s["index_type"] == "u16" else "<u4")
        idx = np.frombuffer(data, dtype=dt, count=s["tris"] * 3,
                            offset=iv["offset"]).reshape(-1, 3).astype(np.int64)
        out.append((pos, uv, nrm, tan, idx, s["material"]))
    return out


def _write_lod(model_dir, lod_row, surfaces):
    """Rewrite a lod bin from surfaces; recompute views + uv_check.
    surfaces: [(pos, uv, nrm, tan, idx, material)] in surface order."""
    buf = bytearray()
    views, surf_rows = [], []
    for si, (pos, uv, nrm, tan, idx, _mat) in enumerate(surfaces):
        rec = dict(lod_row["surfaces"][si])
        rec["uv_check"] = uv_check_local(pos, uv, idx)
        for nm_, arr, dt in (("position", pos, np.float32), ("normal", nrm, np.float32),
                             ("tangent", tan, np.float32), ("uv0", uv, np.float32),
                             ("index", idx.reshape(-1), np.uint16 if len(pos) <= 65535 else np.uint32)):
            while len(buf) % 4:
                buf.append(0)
            b = np.ascontiguousarray(arr, dtype=dt).tobytes()
            views.append({"surface": si, "attr": nm_, "offset": len(buf), "bytes": len(b),
                          "type": {np.float32: "f32", np.uint16: "u16", np.uint32: "u32"}[dt],
                          "components": 1 if nm_ == "index" else arr.shape[1]})
            buf += b
        rec["verts"] = len(pos)
        rec["tris"] = len(idx)
        surf_rows.append(rec)
    with open(os.path.join(model_dir, lod_row["buffer"]), "wb") as f:
        f.write(bytes(buf))
    lod_row["surfaces"] = surf_rows
    lod_row["views"] = views
    lod_row["tris"] = sum(r["tris"] for r in surf_rows)
    lod_row["verts"] = sum(r["verts"] for r in surf_rows)
    return lod_row


def _load_mesh(model_dir):
    with open(os.path.join(model_dir, "mesh.json"), encoding="utf-8") as f:
        return json.load(f)


def _save_mesh(model_dir, mesh):
    with open(os.path.join(model_dir, "mesh.json"), "w", encoding="utf-8") as f:
        json.dump(mesh, f, indent=1)


# ---------------------------------------------------------------------------
# UV repair over a whole bw_models folder
# ---------------------------------------------------------------------------
def repair_bundle(bw_dir, rooms=None, dry_run=False, config=None):
    """Repair UVs in every LOD of every model in bw_dir.

    Returns a report dict; writes uv_repair.json next to index.json
    (unless dry_run) and updates each mesh.json uv_check. A model is
    only rewritten when at least one of its surfaces changed."""
    bw_dir = os.path.normpath(bw_dir)
    idx_path = os.path.join(bw_dir, "index.json")
    if not os.path.isfile(idx_path):
        raise FileNotFoundError("no index.json in %s - not a bw_models folder" % bw_dir)
    with open(idx_path, encoding="utf-8") as f:
        index = json.load(f)
    report = {"bundle": bw_dir, "dry_run": dry_run, "models": {}, "repaired": 0,
              "unrepairable": 0, "tiled_advisory": 0}
    for row in index.get("models", []):
        room = row.get("room")
        if rooms and room not in rooms:
            continue
        mdir = os.path.join(bw_dir, room)
        mesh_path = os.path.join(mdir, "mesh.json")
        if not os.path.isfile(mesh_path):
            report["models"][room] = {"status": "missing mesh.json"}
            continue
        mesh = _load_mesh(mdir)
        mrep = {"surfaces": {}, "repaired_tris": 0, "unrepairable_tris": 0}
        changed = False
        for lod in mesh["lods"]:
            try:
                surfaces = _read_lod(mdir, lod)
            except (OSError, KeyError, AssertionError, IndexError) as exc:
                mrep.setdefault("errors", []).append("LOD%d unreadable: %s" % (lod["lod"], exc))
                continue
            new_surfs = []
            for si, (pos, uv, nrm, tan, idx, mat) in enumerate(surfaces):
                new_uv, rep = repair_surface_uvs(pos, uv, idx, config=config)
                if rep["repaired_collapsed_tris"] or rep["repaired_nonfinite"]:
                    changed = True
                mrep["repaired_tris"] += rep["repaired_collapsed_tris"]
                mrep["unrepairable_tris"] += len(rep["unrepairable_tris"])
                mrep["surfaces"].setdefault(str(si), []).append(rep)
                new_surfs.append((pos, new_uv, nrm, tan, idx, mat))
            if changed and not dry_run:
                _write_lod(mdir, lod, new_surfs)
        if changed and not dry_run:
            _save_mesh(mdir, mesh)
        mrep["changed"] = changed
        report["models"][room] = mrep
        report["repaired"] += mrep["repaired_tris"]
        report["unrepairable"] += mrep["unrepairable_tris"]
    if not dry_run:
        with open(os.path.join(bw_dir, "uv_repair.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    return report


# ---------------------------------------------------------------------------
# Measured LOD switch distances
# ---------------------------------------------------------------------------
def lod_error(pos0, posn, sample=20000):
    """95th-percentile nearest-neighbour distance (inches) from LODn
    vertices to the LOD0 surface. Chunked so 32k-vert surfaces stay
    in memory; sampled deterministically when very large."""
    p0 = np.asarray(pos0, dtype=np.float64).reshape(-1, 3)
    pn = np.asarray(posn, dtype=np.float64).reshape(-1, 3)
    if not len(p0) or not len(pn):
        return 0.0
    if len(pn) > sample:
        pn = pn[np.linspace(0, len(pn) - 1, sample).astype(int)]
    worst = np.zeros(len(pn))
    for s in range(0, len(pn), 2048):
        chunk = pn[s:s + 2048]
        d2 = ((chunk[:, None, :] - p0[None, :, :]) ** 2).sum(axis=2)
        worst[s:s + 2048] = np.sqrt(d2.min(axis=1))
    return float(np.percentile(worst, 95))


def lod_switch_distance(error_in, radius, fov_deg=70.0, screen_h=1080, max_px_error=2.0):
    """Distance (inches) at which a geometric error of error_in inches
    subtends max_px_error pixels: d = e * screen_h / (2 * tan(fov/2)
    * max_px). Clamped to [radius * 0.5, radius * 64]; LOD0 is 0."""
    if error_in <= 0:
        return round(max(radius * 0.5, 1.0), 1)
    d = error_in * screen_h / (2.0 * math.tan(math.radians(fov_deg) / 2.0) * max_px_error)
    return round(min(max(d, radius * 0.5), radius * 64.0), 1)


def _get_lod_config(config):
    """Extract LOD config with defaults."""
    lod_cfg = config.get("lod", {})
    return {
        "fov_deg": lod_cfg.get("fov_deg", 70.0),
        "screen_height": lod_cfg.get("screen_height", 1080),
        "max_pixel_error": lod_cfg.get("max_pixel_error", 2.0),
        "min_switch_multiplier": lod_cfg.get("min_switch_multiplier", 0.5),
        "max_switch_multiplier": lod_cfg.get("max_switch_multiplier", 64.0)
    }


def measure_lod_distances(bw_dir, rooms=None, config=None, apply=False):
    """Per model: suggested (old radius formula) vs measured switch
    distance for every LOD. Writes lod_switch_report.json; with
    apply=True also writes switch_distance_measured into mesh.json."""
    lod_config = _get_lod_config(config) if config else {
        "fov_deg": 70.0,
        "screen_height": 1080,
        "max_pixel_error": 2.0,
        "min_switch_multiplier": 0.5,
        "max_switch_multiplier": 64.0
    }
    
    bw_dir = os.path.normpath(bw_dir)
    idx_path = os.path.join(bw_dir, "index.json")
    if not os.path.isfile(idx_path):
        raise FileNotFoundError("no index.json in %s" % bw_dir)
    with open(idx_path, encoding="utf-8") as f:
        index = json.load(f)
    report = {"bundle": bw_dir, "fov_deg": lod_config["fov_deg"], "screen_h": lod_config["screen_height"],
              "max_px_error": lod_config["max_pixel_error"], "models": {}}
    for row in index.get("models", []):
        room = row.get("room")
        if rooms and room not in rooms:
            continue
        mdir = os.path.join(bw_dir, room)
        mesh_path = os.path.join(mdir, "mesh.json")
        if not os.path.isfile(mesh_path):
            continue
        mesh = _load_mesh(mdir)
        radius = float(mesh.get("bounds_model", {}).get("radius", 0.0)) or 1.0
        base = None
        mrep = {"radius": radius, "lods": []}
        for lod in mesh["lods"]:
            li = lod["lod"]
            try:
                surfaces = _read_lod(mdir, lod)
            except (OSError, KeyError, AssertionError, IndexError) as exc:
                mrep["lods"].append({"lod": li, "error": str(exc)})
                continue
            pos = np.vstack([s[0] for s in surfaces]) if surfaces else np.zeros((0, 3))
            if li == 0:
                base = pos
                mrep["lods"].append({"lod": 0, "suggested": 0, "measured": 0, "error_in": 0.0})
                continue
            err = lod_error(base, pos)
            suggested = round(radius * (2 ** (li + 1)), 1)
            measured = lod_switch_distance(err, radius, lod_config["fov_deg"], 
                                          lod_config["screen_height"], lod_config["max_pixel_error"])
            mrep["lods"].append({"lod": li, "suggested": suggested, "measured": measured,
                                 "error_in": round(err, 3)})
            if apply:
                lod["switch_distance_measured"] = measured
                lod["switch_distance_error_in"] = round(err, 3)
        if apply:
            _save_mesh(mdir, mesh)
        report["models"][room] = mrep
    with open(os.path.join(bw_dir, "lod_switch_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    return report


# ---------------------------------------------------------------------------
# BC7 re-encode over an existing bw_models folder
# ---------------------------------------------------------------------------
def bc7_reencode(bw_dir, rooms=None, dry_run=False, encoder=None):
    """Re-encode every colour / NOG / extra-slot PNG in bw_dir's
    textures/ as BC7 where a real encoder exists; otherwise record
    the honest fallback + a bc7_jobs.json manifest. Returns a report.
    Existing DDS files are only replaced when the new encode verifies
    as BC7 (or, with no encoder, left exactly as they are)."""
    bw_dir = os.path.normpath(bw_dir)
    tex_dir = os.path.join(bw_dir, "textures")
    if not os.path.isdir(tex_dir):
        raise FileNotFoundError("no textures/ in %s" % bw_dir)
    encoder = encoder if encoder is not None else find_bc7_encoder()
    report = {"bundle": bw_dir, "encoder": encoder, "textures": {}, "jobs": [], "encoded": 0, "fallback": 0}
    for fn in sorted(os.listdir(tex_dir)):
        if not fn.lower().endswith(".png"):
            continue
        png = os.path.join(tex_dir, fn)
        stem = fn[:-4]
        srgb = "_nog" not in stem and "_thermal" not in stem
        dds_path = os.path.join(tex_dir, stem + ".dds")
        if Image is None:
            continue
        if encoder is None and os.path.isfile(dds_path):
            # No real encoder: do NOT overwrite an existing DDS with
            # an uncompressed fallback -- keep the file as-is, record
            # the fallback honestly, and add the texconv job.
            enc = {"dds": os.path.basename(dds_path), "dds_format": dds_format_of(dds_path),
                   "bc7_status": "fallback", "encoder": None,
                   "note": "no BC7 encoder here; existing DDS kept"}
            report["textures"][fn] = enc
            report["fallback"] += 1
            report["jobs"].append(bc7_job("textures/" + fn, "textures/" + stem + ".dds", srgb))
            continue
        im = Image.open(png)
        enc = encode_dds(im, dds_path, srgb=srgb,
                         kind="nog" if "_nog" in stem else "colour", encoder=encoder)
        report["textures"][fn] = enc
        if enc["bc7_status"] == "encoded":
            report["encoded"] += 1
        else:
            report["fallback"] += 1
            report["jobs"].append(bc7_job("textures/" + fn, "textures/" + stem + ".dds", srgb))
    if report["jobs"] and not dry_run:
        with open(os.path.join(tex_dir, "bc7_jobs.json"), "w", encoding="utf-8") as f:
            json.dump(report["jobs"], f, indent=1)
    return report


# ---------------------------------------------------------------------------
# Whole-bundle fix (CLI)
# ---------------------------------------------------------------------------
def fix_bundle(bw_dir, want_bc7=True, want_uv=True, want_lod=True, dry_run=False, config=None):
    """Run the selected fixes over a bw_models folder. Returns a
    report; exit code is 0 when nothing remains unrepairable and no
    BC7 fallback was needed, else 1."""
    report = {"bundle": os.path.normpath(bw_dir), "dry_run": dry_run, "steps": {}}
    if want_uv:
        report["steps"]["uv_repair"] = repair_bundle(bw_dir, dry_run=dry_run, config=config)
    if want_lod:
        report["steps"]["lod_distances"] = measure_lod_distances(bw_dir, config=config, apply=not dry_run)
    if want_bc7:
        report["steps"]["bc7"] = bc7_reencode(bw_dir, dry_run=dry_run)
    unrep = report["steps"].get("uv_repair", {}).get("unrepairable", 0)
    fallback = report["steps"].get("bc7", {}).get("fallback", 0)
    # A BC7 fallback is a warning, not a failure: it is expected on
    # any machine without texconv. Only unrepairable UVs fail the run.
    report["problems_remain"] = bool(unrep)
    report["summary"] = ("UV repaired %d tris, %d unrepairable; "
                         "LOD distances measured for %d models; "
                         "BC7 encoded %d, fallback %d" % (
                             report["steps"].get("uv_repair", {}).get("repaired", 0), unrep,
                             len(report["steps"].get("lod_distances", {}).get("models", {})),
                             report["steps"].get("bc7", {}).get("encoded", 0), fallback))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fix", "slots"])
    ap.add_argument("path")
    ap.add_argument("--out")
    ap.add_argument("--rooms")
    ap.add_argument("--bc7", action="store_true")
    ap.add_argument("--repair-uv", action="store_true")
    ap.add_argument("--lod-distances", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--config", help="JSON config file for thresholds and parameters")
    ap.add_argument("--profile", action="store_true", help="enable performance profiling")
    ap.add_argument("--timing-report", help="write timing report to JSON file")
    a = ap.parse_args(argv)
    
    # Load config
    config = load_config(a.config) if a.config else None
    
    # Apply profile settings from config
    if config and config.get("performance", {}).get("profile"):
        a.profile = True
    if config and config.get("performance", {}).get("timing_report"):
        a.timing_report = config["performance"]["timing_report"]
    
    timing = {}
    def timed(name, func, *args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - start
        timing[name] = elapsed
        if a.profile:
            log.info(f'TIMING: {name} took {elapsed:.3f}s')
        return result
    
    rooms = set(a.rooms.split(",")) if a.rooms else None
    if a.cmd == "slots":
        # Carry extra slots from a visual bundle's materials into a
        # bw_models textures/ folder (+ slots.json to merge).
        import glob as _glob
        man_path = a.path if a.path.endswith("manifest.json") else os.path.join(a.path, "manifest.json")
        if not os.path.isfile(man_path):
            print("no manifest.json in %s" % a.path)
            return 2
        with open(man_path, encoding="utf-8") as f:
            man = json.load(f)
        out = a.out or os.path.join(os.path.dirname(man_path), "bw_models")
        tex_out = os.path.join(out, "textures")
        os.makedirs(tex_out, exist_ok=True)
        all_slots, all_notes, all_jobs = {}, [], []
        for room in man.get("rooms", []):
            if rooms and room["room"] not in rooms:
                continue
            for mat in room.get("materials", []):
                r = carry_extra_slots(mat, os.path.join(os.path.dirname(man_path), "textures"),
                                      tex_out, encoder=find_bc7_encoder())
                all_slots.setdefault(room["room"], {})[mat["name"]] = r["slots"]
                all_notes += ["%s/%s: %s" % (room["room"], mat["name"], n) for n in r["notes"]]
                all_jobs += r["bc7_jobs"]
        with open(os.path.join(out, "slots.json"), "w", encoding="utf-8") as f:
            json.dump({"slots": all_slots, "notes": all_notes, "bc7_jobs": all_jobs}, f, indent=1)
        print("slots: %d materials with extra slots, %d bc7 jobs (see slots.json)" % (
            sum(len(v) for v in all_slots.values()), len(all_jobs)))
        for n in all_notes:
            print("  " + n)
        return 0
    # fix
    if not os.path.isdir(a.path) or not os.path.isfile(os.path.join(a.path, "index.json")):
        print("not a bw_models folder (no index.json): %s" % a.path)
        return 2
    want_all = a.all or not (a.bc7 or a.repair_uv or a.lod_distances)
    try:
        rep = timed("fix_bundle", fix_bundle, a.path, want_bc7=want_all or a.bc7, want_uv=want_all or a.repair_uv,
                    want_lod=want_all or a.lod_distances, dry_run=a.dry_run, config=config)
    except FileNotFoundError as exc:
        print(str(exc))
        return 2
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        print(rep["summary"])
        for step, detail in rep["steps"].items():
            if step == "uv_repair":
                for room, m in detail["models"].items():
                    if m.get("repaired_tris") or m.get("unrepairable_tris"):
                        print("  %s: repaired %d tris, unrepairable %d" % (
                            room, m["repaired_tris"], m["unrepairable_tris"]))
            if step == "lod_distances":
                for room, m in detail["models"].items():
                    print("  %s: %s" % (room, ", ".join(
                        "LOD%d %s->%s" % (l["lod"], l.get("suggested"), l.get("measured"))
                        for l in m["lods"] if "measured" in l)))
            if step == "bc7":
                print("  BC7 encoder: %s; encoded %d, fallback %d (see bc7_jobs.json)"
                      % (detail["encoder"], detail["encoded"], detail["fallback"]))
    
    # Output timing report
    if a.profile or a.timing_report:
        timing_report = {
            "total_time": sum(timing.values()),
            "breakdown": timing,
            "config_used": a.config is not None,
        }
        if a.timing_report:
            with open(a.timing_report, 'w', encoding='utf-8') as f:
                json.dump(timing_report, f, indent=2)
            log.info(f'Timing report written to {a.timing_report}')
        if a.profile:
            log.info(f'Total time: {timing_report["total_time"]:.3f}s')
            for name, t in timing.items():
                log.info(f'  {name}: {t:.3f}s ({t/timing_report["total_time"]*100:.1f}%)')
    
    return 1 if rep["problems_remain"] else 0


if __name__ == "__main__":
    sys.exit(main())
