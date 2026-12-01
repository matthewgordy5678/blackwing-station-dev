"""texture_pow2_mips.py - power-of-two texture sizing + mip chains for model_convert.py.

OFFLINE ONLY. Never touches BO7, Kronos, game memory, fastfiles or
anti-tamper. It does NOT make BO7 load any model or texture in-game;
that still waits for a supported loader (Kronos / Hina / official).
It only prepares converted textures better offline.

The gap (grounded in the public dev repo, tools_audit_3d.md item 4,
``tools_src/tools/model_convert.py`` ``pow2_floor`` / ``convert_textures``,
current main -- which already has the #5 BC7 patch merged)::

    def pow2_floor(n):
        return 1 << max(2, int(math.floor(math.log2(max(4, n)))))

``convert_textures`` sizes BOTH the colour map and the packed NOG map
with that floor, with no option to round to the nearest power of two:

    1920 -> 1024 floor (2048 nearest)     1000x1000 -> 512x512 floor
    1000 ->  512 floor (1024 nearest)     = 262,144 px of 1,000,000 source px
                                            (73.8% of pixels thrown away)

And no mipmaps are written anywhere (PNG or DDS), although
``tools_src/docs/3d_models_plan.md`` section 1.2 says BO7 images are
BCn-compressed and power of two, **with mips**.

What this module provides (the patch in ``patches/`` wires it into
``model_convert.py`` as ``--pow2 nearest|floor`` and ``--mips``):

1. ``pow2_nearest`` -- nearest power of two in *log* space: ``n`` goes
   up when ``n >= sqrt(lo * hi)`` (the geometric mean of the two
   neighbouring powers), down otherwise. So 1920 -> 2048, 1000 -> 1024,
   700 -> 512, 724 -> 512, 725 -> 1024. Minimum size 4, same as the
   repo's floor (``1 << max(2, ...)``).
2. ``pow2_size`` -- per-axis sizing plus an honest before/after report
   (source pixels, output pixels, % change). The ``--pow2 floor`` mode
   reproduces the old sizes exactly.
3. ``mip_sizes`` / ``make_mip_chain`` / ``write_png_mips`` -- a PNG
   mip chain as sidecar files (PNG has no mip chain inside one file):
   ``<base>_col_mip1.png`` ... ``<base>_col_mipN.png`` next to the
   level-0 PNG, recorded in ``material.json`` under ``textures.colour.mips``
   / ``textures.nog.mips`` as ``{"levels", "files", "sizes"}``.
   Colour levels are LANCZOS halves (the same resampler the converter
   already uses). NOG levels are **renormalised**: the packed normal
   (A = normal X, G = normal Y) is box-averaged as vectors, the Z is
   reconstructed and the vector renormalised, so a mip level does not
   silently flatten the normals the way a raw channel resize does
   (that tilt is what the normal-fidelity upgrade measured: 12.77 deg
   mean error on a detailed map). Gloss (R) and occlusion (B) are
   scalar channels and are box-averaged. If numpy is unavailable the
   NOG chain falls back to plain LANCZOS and says so in the report.
4. ``encode_dds_with_mips`` -- a BC7 + full mip chain DDS via texconv
   (``texconv -f BC7_UNORM[_SRGB] -m 0 ...``; ``-m 0`` = full chain in
   DirectXTex). It reuses ``model_convert_fix``'s encoder discovery and
   header verification when that module is present, and verifies the
   result by *parsing the DDS header* (``parse_dds_mips``): format must
   read BC7 and the header's mipMapCount must be > 1, or the report says
   so. With no encoder on the machine it writes the same honest
   fallback the #5 module writes (BC1/BC3 attempt for colour,
   uncompressed RGBA for NOG), reports ``dds_mip_levels: 1``, and returns
   a ``mip_job`` -- the exact texconv command for the PC -- so the
   fallback DDS is never claimed to carry mips.

Known limits, stated plainly:
* texconv is a Windows tool; on this Linux VM there is no texconv, so
  the real BC7+mips encode is exercised here only through a stub
  encoder (see tests) plus command construction. A real run needs
  Matthew's PC with DirectXTex texconv (``texconv -h`` lists ``-m``).
* Colour mip levels are averaged in sRGB space (LANCZOS on the bytes),
  which is what the converter already does for the base resize;
  gamma-correct mip averaging is a further refinement, not done here.
* ``model_convert_fix.carry_extra_slots`` (emissive / detail / thermal /
  specular / roughness) has its own copy of ``pow2_floor`` and still
  floors; this item's scope is colour + NOG only, so that is left as a
  one-line follow-up for Claude (use ``pow2_size`` there too).
* A mip chain is only as good as the base level: it does not fix the
  NOG base-level resample -- that is the normal-fidelity upgrade's job,
  and the two stack (merge that one first or re-generate this patch
  after it; see INTEGRATION.md).

Usage (after the patch is merged into tools/ next to model_convert.py)::

    python -3.12 tools\\model_convert.py convert <bundle> --pow2 nearest --mips
    python -3.12 tools\\model_convert.py convert <bundle> --pow2 floor        # old sizes

Standalone (no repo files needed)::

    from texture_pow2_mips import pow2_size, mip_sizes, write_png_mips
    size, info = pow2_size(1920, 1080, "nearest", 2048)   # (2048, 1024), info
"""

import hashlib
import math
import os
import shutil
import struct
import subprocess
import sys

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow is a stated Blackwing dep
    Image = None

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

# model_convert_fix (upgrade #5): optional -- encoder discovery and DDS
# header verification are reused when it is present; everything here
# still works without it (fallback + job record, never a false claim).
try:
    import model_convert_fix as MCF
except ImportError:
    MCF = None

POW2_MODES = ("nearest", "floor")

# ---------------------------------------------------------------------------
# Power-of-two sizing
# ---------------------------------------------------------------------------


def pow2_floor(n):
    """Repo behaviour, verbatim: largest power of two <= n, minimum 4."""
    return 1 << max(2, int(math.floor(math.log2(max(4, n)))))


def pow2_nearest(n):
    """Nearest power of two in log space, minimum 4.

    n goes up when n >= sqrt(lo * hi) (geometric mean of the two
    neighbouring powers), down otherwise: 1920 -> 2048, 1000 -> 1024,
    700 -> 512, 724 -> 512, 725 -> 1024, 512 -> 512, 4 -> 4.
    """
    n = max(4, int(n))
    lo = 1 << int(math.floor(math.log2(n)))
    hi = lo << 1
    return hi if n * n >= lo * hi else lo


def pow2_size(w, h, mode="nearest", max_tex=2048):
    """-> ((w2, h2), info). Per-axis pow2 sizing, capped at max_tex.

    info carries the before/after numbers so callers (and tests) never
    have to trust the sizing: source/out pixels and % pixel change.
    max_tex is applied after sizing, exactly as model_convert.py does
    today (a non-pow2 max_tex can still cap to a non-pow2 size).
    """
    if mode not in POW2_MODES:
        raise ValueError("pow2 mode must be 'nearest' or 'floor', got %r" % (mode,))
    fn = pow2_nearest if mode == "nearest" else pow2_floor
    size = (min(max_tex, fn(w)), min(max_tex, fn(h)))
    src_px = int(w) * int(h)
    out_px = size[0] * size[1]
    return size, {"mode": mode, "max_tex": max_tex,
                  "source": [int(w), int(h)], "size": [size[0], size[1]],
                  "source_pixels": src_px, "out_pixels": out_px,
                  "pixel_change_pct": round(100.0 * (out_px - src_px) / src_px, 1)
                  if src_px else 0.0}


# ---------------------------------------------------------------------------
# Mip chains (PNG sidecars)
# ---------------------------------------------------------------------------


def mip_sizes(w, h):
    """Full halving chain from (w, h) down to 1x1 (level 0 included)."""
    sizes = [(int(w), int(h))]
    while sizes[-1] != (1, 1):
        pw, ph = sizes[-1]
        sizes.append((max(1, pw // 2), max(1, ph // 2)))
    return sizes


def mip_count(w, h):
    """Number of levels in the full chain, level 0 included."""
    return len(mip_sizes(w, h))


def _renormalised_nog_level(prev):
    """One NOG mip step: box-average 2x2 blocks, renormalise normals.

    prev is an RGBA PIL image in the converter's 0x48 layout
    (R gloss, G normal Y, B occlusion, A normal X). The normal is
    decoded from A/G, Z reconstructed, the 2x2 mean vector renormalised
    and re-encoded; gloss/occlusion are scalar box averages. Returns a
    PIL image at half size (odd edges repeat the edge texel).
    Requires numpy; the caller falls back to LANCZOS without it.
    """
    arr = np.asarray(prev).astype(np.float64)  # (h, w, 4) RGBA bytes
    h, w = arr.shape[:2]
    nw, nh = max(1, w // 2), max(1, h // 2)
    # Pad odd edges by repeating the last row/column, then 2x2 mean.
    ph = h + (h % 2)
    pw = w + (w % 2)
    pad = np.zeros((ph, pw, 4))
    pad[:h, :w] = arr
    if h % 2:
        pad[h, :w] = arr[-1]
    if w % 2:
        pad[:, w] = pad[:, w - 1]
    mean = pad.reshape(nh, 2, nw, 2, 4).mean(axis=(1, 3))
    nx = mean[:, :, 3] / 255.0 * 2.0 - 1.0   # A channel
    ny = mean[:, :, 1] / 255.0 * 2.0 - 1.0   # G channel
    nz = np.sqrt(np.maximum(0.0, 1.0 - nx * nx - ny * ny))
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    length = np.where(length < 1e-6, 1.0, length)
    nx, ny, nz = nx / length, ny / length, nz / length
    out = np.empty((nh, nw, 4), dtype=np.uint8)
    out[:, :, 0] = np.clip(np.round(mean[:, :, 0]), 0, 255)              # gloss: scalar mean
    out[:, :, 1] = np.clip(np.round((ny * 0.5 + 0.5) * 255.0), 0, 255)   # normal Y
    out[:, :, 2] = np.clip(np.round(mean[:, :, 2]), 0, 255)              # occlusion: scalar mean
    out[:, :, 3] = np.clip(np.round((nx * 0.5 + 0.5) * 255.0), 0, 255)   # normal X
    return Image.fromarray(out, "RGBA")


def make_mip_chain(im, kind="colour"):
    """-> (chain, report). chain[0] is im; chain[i] is level i.

    kind "colour": LANCZOS halves (same resampler the converter uses).
    kind "nog": renormalised box-average halves (see _renormalised_nog_level);
    without numpy it falls back to LANCZOS and report says so.
    """
    if Image is None:
        raise RuntimeError("Pillow is required to write textures")
    sizes = mip_sizes(*im.size)
    chain = [im]
    renormalized = False
    for size in sizes[1:]:
        if kind == "nog" and np is not None:
            chain.append(_renormalised_nog_level(chain[-1]))
            renormalized = True
        else:
            chain.append(chain[-1].resize(size, Image.LANCZOS))
    return chain, {"kind": kind, "levels": len(chain),
                   "sizes": [[w, h] for w, h in sizes],
                   "renormalized": renormalized,
                   "resample": "renormalised box average" if renormalized else "LANCZOS"}


def write_png_mips(im, base_png_path, kind="colour", url_prefix=""):
    """Write mip levels 1..N as sidecars of an already-saved level-0 PNG.

    Files: ``<stem>_mip1.png`` ... next to ``base_png_path`` (level 0 is
    the file itself, written by the caller). Returns the manifest dict
    for material.json: {"levels", "files", "sizes", "renormalized",
    "resample"}; "files" are url_prefix + basename, level 0 first.
    """
    chain, report = make_mip_chain(im, kind=kind)
    stem, _ext = os.path.splitext(base_png_path)
    files = [os.path.basename(base_png_path)]
    for i, level_im in enumerate(chain[1:], start=1):
        p = "%s_mip%d.png" % (stem, i)
        level_im.save(p)
        files.append(os.path.basename(p))
    report["files"] = [url_prefix + f for f in files]
    return report


# ---------------------------------------------------------------------------
# DDS header parsing (never trust a label, read the file)
# ---------------------------------------------------------------------------
_DXGI_FORMATS = {
    71: "BC1_UNORM", 72: "BC1_UNORM_SRGB", 74: "BC2_UNORM", 75: "BC2_UNORM_SRGB",
    77: "BC3_UNORM", 78: "BC3_UNORM_SRGB", 80: "BC4_UNORM", 83: "BC5_UNORM",
    98: "BC7_UNORM", 99: "BC7_UNORM_SRGB",
}
_FOURCC_FORMATS = {b"DXT1": "BC1/DXT1", b"DXT3": "BC2/DXT3", b"DXT5": "BC3/DXT5",
                   b"BC4U": "BC4", b"BC5U": "BC5", b"ATI2": "BC5 (ATI2)"}
_DDSD_MIPMAPCOUNT = 0x20000


def parse_dds_mips(path):
    """Parse a DDS header -> {"format", "width", "height", "mip_levels",
    "has_mipmap_flag"}. mip_levels is the header's dwMipMapCount when
    the DDSD_MIPMAPCOUNT flag is set, else 1. Raises ValueError on a
    file that is not a DDS, so a bad encode can never pass silently.
    """
    try:
        with open(path, "rb") as f:
            head = f.read(148)
    except OSError as exc:
        raise ValueError("unreadable DDS %s (%s)" % (path, exc))
    if len(head) < 128 or head[:4] != b"DDS ":
        raise ValueError("not a DDS file: %s" % path)
    flags, height, width, _pitch, _depth, mip_count = struct.unpack_from("<6I", head, 8)
    _pf_size, pf_flags, fourcc = struct.unpack_from("<III", head, 76)
    fourcc_b = fourcc.to_bytes(4, "little")
    if fourcc == 0x30315844:  # "DX10"
        if len(head) < 148:
            raise ValueError("DX10 header truncated: %s" % path)
        dxgi = struct.unpack_from("<I", head, 128)[0]
        fmt = "%s (DX10 %d)" % (_DXGI_FORMATS.get(dxgi, "DXGI %d" % dxgi), dxgi)
    elif fourcc_b in _FOURCC_FORMATS:
        fmt = _FOURCC_FORMATS[fourcc_b]
    else:
        bitcount = struct.unpack_from("<I", head, 88)[0]
        fmt = ("uncompressed A8R8G8B8" if bitcount == 32
               else "uncompressed RGB (%d-bit)" % bitcount) if pf_flags & 0x41 else "unknown DDS"
    has_flag = bool(flags & _DDSD_MIPMAPCOUNT)
    return {"format": fmt, "width": int(width), "height": int(height),
            "mip_levels": int(mip_count) if has_flag and mip_count else 1,
            "has_mipmap_flag": has_flag}


def is_bc7_format(fmt):
    """True when a parsed DDS format string is a BC7 variant."""
    return isinstance(fmt, str) and fmt.startswith("BC7")


# ---------------------------------------------------------------------------
# BC7 + mips via texconv (DirectXTex)
# ---------------------------------------------------------------------------


def texconv_mip_command(exe, png_in, dds_out, srgb, levels=0):
    """texconv command for a BC7 DDS with a mip chain.

    levels=0 is DirectXTex's "full chain" (halve to 1x1); any other
    value is an exact level count including level 0. -m is passed
    explicitly -- the module never relies on texconv's default.
    """
    fmt = "BC7_UNORM_SRGB" if srgb else "BC7_UNORM"
    return [exe, "-f", fmt, "-m", str(levels), "-o", os.path.dirname(dds_out) or ".",
            "-y", "-n", os.path.basename(dds_out), png_in]


def mip_bc7_job(source_png, target_dds, srgb, reason="no BC7 encoder on this machine"):
    """One entry for bc7_jobs.json: the exact texconv command that
    produces real BC7 *with a full mip chain* for this texture on a
    machine with DirectXTex. Same shape as model_convert_fix.bc7_job,
    plus the -m 0 flag and a "mips" field."""
    fmt = "BC7_UNORM_SRGB" if srgb else "BC7_UNORM"
    return {"source_png": source_png, "target_dds": target_dds, "format": fmt,
            "mips": "full chain (-m 0)",
            "texconv": "texconv -f %s -m 0 -o <textures dir> -y -n %s %s" % (
                fmt, os.path.basename(target_dds), os.path.basename(source_png)),
            "reason": reason}


def find_texconv():
    """-> (kind, path/template) or None. Mirrors model_convert_fix:
    BW_BC7_ENCODER wins, else texconv on PATH. A custom template cannot
    be given -m 0 by this module, so encode_dds_with_mips reports the
    mip count it actually finds in the output for those."""
    env = os.environ.get("BW_BC7_ENCODER", "").strip()
    if env:
        return ("custom", env)
    for name in ("texconv", "texconv.exe"):
        p = shutil.which(name)
        if p:
            return ("texconv", p)
    if MCF is not None:
        return MCF.find_bc7_encoder()
    return None


def encode_dds_with_mips(im, dds_path, srgb=True, kind="colour", encoder=None):
    """Write im to dds_path as BC7 *with a full mip chain* if a real
    encoder is available, else the honest fallback (no mips).

    Returns {"dds", "bc7_status", "encoder", "command", "dds_format",
    "dds_mip_levels", "mip_job" (or None), "note" (optional)}.
    bc7_status "encoded" is only returned when the written file parses
    as BC7 *and* its header carries mipMapCount > 1. A fallback file
    always reports dds_mip_levels 1 plus a mip_job for the PC.
    encoder: None (auto-detect), ("texconv", path), ("custom", template).
    """
    if Image is None:
        raise RuntimeError("Pillow is required to write textures")
    encoder = encoder if encoder is not None else find_texconv()
    os.makedirs(os.path.dirname(dds_path) or ".", exist_ok=True)
    report = {"dds": os.path.basename(dds_path), "bc7_status": "fallback",
              "encoder": None, "command": None, "dds_format": None,
              "dds_mip_levels": 1, "mip_job": None}
    png_tmp = dds_path + ".bc7src.png"
    try:
        im.convert("RGBA").save(png_tmp)
        if encoder is not None:
            ekind, epath = encoder
            if ekind == "texconv":
                cmd = texconv_mip_command(epath, png_tmp, dds_path, srgb, levels=0)
            else:  # custom template: {in} {out} {format}; -m 0 not injected
                fmt = "BC7_UNORM_SRGB" if srgb else "BC7_UNORM"
                cmd = [a.replace("{in}", png_tmp).replace("{out}", dds_path)
                       .replace("{format}", fmt) for a in epath.split()]
                report["note"] = ("custom encoder template used as-is; "
                                  "mip levels in the output were verified, not assumed")
            report["encoder"] = ekind
            report["command"] = " ".join(cmd)
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                if r.returncode == 0 and os.path.isfile(dds_path):
                    try:
                        parsed = parse_dds_mips(dds_path)
                    except ValueError as exc:
                        report["note"] = "encoder output is not a readable DDS (%s)" % exc
                        parsed = None
                    if parsed is not None:
                        report["dds_format"] = parsed["format"]
                        report["dds_mip_levels"] = parsed["mip_levels"]
                        if is_bc7_format(parsed["format"]):
                            if parsed["mip_levels"] > 1:
                                report["bc7_status"] = "encoded"
                                return report
                            report["note"] = ("encoder produced BC7 but only %d mip level(s); "
                                              "expected a full chain" % parsed["mip_levels"])
                        else:
                            report["note"] = ("encoder ran but produced %s, not BC7"
                                              % parsed["format"])
            except (OSError, subprocess.TimeoutExpired) as exc:
                report["note"] = "encoder failed: %s" % exc
        # Fallback: same honest fallback as model_convert_fix (Pillow
        # writes uncompressed RGBA here; the header is re-verified).
        # No mip chain is written in the fallback -- DDS mips need a
        # real BCn encoder, and the job below records how to get one.
        if kind == "nog":
            im.convert("RGBA").save(dds_path)
        else:
            has_a = im.convert("RGBA").getextrema()[3][0] < 250
            im.convert("RGBA").save(dds_path, pixel_format="DXT5" if has_a else "DXT1")
        try:
            parsed = parse_dds_mips(dds_path)
            report["dds_format"] = parsed["format"]
            report["dds_mip_levels"] = parsed["mip_levels"]
        except ValueError:
            report["dds_format"] = "not a DDS file"
        report["mip_job"] = mip_bc7_job(
            "textures/" + os.path.basename(dds_path)[:-4] + ".png",
            "textures/" + os.path.basename(dds_path), srgb,
            reason=("no BC7 encoder on this machine" if encoder is None
                    else "BC7 encode with mips did not verify"))
        return report
    finally:
        try:
            os.remove(png_tmp)
        except OSError:
            pass


# Backwards-compatible alias: the converter patch calls the _mips name.
encode_dds_mips = encode_dds_with_mips
