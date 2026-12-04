"""bo3_project_fixes.py - fix the BO3 project's problems found by the checker.

OFFLINE ONLY. Never touches BO7, Kronos, game memory, fastfiles, DLLs or
any loader. It does NOT make BO7 load anything new. BO3 work uses only the
official BO3 Mod Tools path, grounded in the repo's existing BO3 code.

The real BO3 project and the checker output live on the owner's PC and were
NOT available when this tool was built. This tool therefore runs ON THE PC
against a project dir + a checker report, and was tested here only with
synthetic fixtures that reproduce the exact findings (see tests/).

Three fixers, one shared backup-first rule:

1. ``resize-textures`` - shrink 8192px textures to 2048 and/or 4096.
2. ``missing-files``   - list the missing files from a checker report and
                         relink the ones that provably exist elsewhere.
3. ``split-sounds``    - split a nearly-full sound list into two lists.

``fix-all`` runs all three in that order under one shared backup.

BACKUP FIRST (every mutating run):
  * Nothing is written unless ``--write`` is passed. Without it the tool
    only plans and writes reports.
  * With ``--write``, every file that will change is copied first into a
    timestamped backup dir, and each copy is verified byte-for-byte
    (SHA-256) against the original BEFORE anything is touched. If any
    verification fails the run refuses with BACKUP_VERIFY_FAILED and
    writes nothing.
  * ``restore`` (subcommand) copies a backup back and verifies
    byte-for-byte, so a fix can be undone exactly.

Grounding (dev repo HEAD b4b3578 unless noted; see GROUNDING.md):
  * BO7 textures: power-of-two, max 2048 on a side - PROVEN.
    ``model_convert.py`` header: "colour (sRGB) power-of-two, max 2048"
    and ``--max-tex 2048``; ``model_bundle_check.py`` reports
    "size exceeds 2048" as bad. So for ``--target bo7`` every texture
    caps at 2048, hero or not, and 4096 is refused for bo7.
  * BO3 texture max: UNPROVEN in the repo. No BO3 image-size limit is
    stated anywhere in the repo files checked (model_convert.py,
    bo3_gdt_textures.py, model_bundle_check.py, tools_audit_bo3.md).
    The BO3 default cap here is therefore 4096, labelled
    PROPOSED-NOT-VERIFIED, and overridable with ``--max-tex``.
    Confirm the real BO3 Mod Tools limit on the PC and update
    DEFAULT_BO3_MAX_TEX with a repo/Mod Tools citation if it differs.
  * Normal maps: never LANCZOS-resample raw normals without
    renormalising - PROVEN by ``normal_fidelity.py`` (measured 12.77 deg
    mean angular error for the legacy path vs 0.18 deg renormalised).
    This tool reuses that exact method: BOX downscale, decode to XYZ,
    renormalise, re-encode. Without numpy it REFUSES a normal map
    rather than silently resampling it wrong.
  * BO7 sound memory: FULL, ~2 s free - PROVEN (project memory,
    ``bw_target.py`` bo7 note). That is a memory budget, not a count.
  * BO3 soundalias limits: UNPROVEN. The audit
    (``tools_audit_bo3.md``) states: "No BO3 soundalias writer exists.
    The only alias code is a BO7 alias reader
    (``sound_maker_core.py:462`` ``bo7_sound_aliases``)" and BO3 audio
    budgeting is "zone/soundalias-based, not Kronos memory". No numeric
    BO3 alias-count limit is proven anywhere in the repo. The splitter
    therefore takes its per-list limit from ``--max-per-list`` (or, with
    no limit given, splits the list in half by category) and NEVER
    claims a BO3 limit. ``--max-per-list`` must come from the checker's
    own finding / the Mod Tools linker error on the PC.
  * BO3 soundalias CSV format: UNPROVEN (same audit finding). The
    splitter preserves the input file's own header and column order
    verbatim and never invents a canonical format; it only partitions
    rows. If the real list is not CSV/JSON (e.g. a ``.csv`` with a
    different dialect), the tool refuses with UNSUPPORTED_SOUND_LIST.

Usage (on the PC, Python 3.12, Pillow + numpy are Blackwing deps)::

    py -3.12 tools\\bo3_project_fixes.py resize-textures <project> --write
    py -3.12 tools\\bo3_project_fixes.py missing-files <project> --checker-report <report> --write --apply-relink
    py -3.12 tools\\bo3_project_fixes.py split-sounds <project> --sound-list <list.csv> --write
    py -3.12 tools\\bo3_project_fixes.py fix-all <project> --checker-report <report> --sound-list <list.csv> --write
    py -3.12 tools\\bo3_project_fixes.py restore <backup-manifest.json>

Every subcommand takes ``--target bo7|bo3`` (default bo7, via bw_target.py).
BO7 behaviour is byte-identical in the sense that bo7 caps and rules are
the repo's existing ones; the tool itself is new, so "byte-identical"
here means: it never changes a bo7 file to something the repo rules
would reject (no >2048 texture, no un-renormalised normal).

Exit codes: 0 = ok (or plan-only ok), 1 = nothing fixed / bad input,
2 = refusal (backup failed, unproven limit needed, split would break a
reference, missing file faked, non-pow2 output, unknown target).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bw_target  # noqa: E402  (vendored copy, same dir)

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

__all__ = [
    "FixRefusal", "BackupError", "DEFAULT_BO3_MAX_TEX", "BO7_MAX_TEX",
    "is_pow2", "pow2_floor", "resize_target_size", "is_normal_map",
    "classify_texture", "sha256_file", "backup_files", "restore_backup",
    "parse_checker_report", "find_missing_files", "plan_missing_fixes",
    "apply_relinks", "load_sound_list", "split_sound_list",
    "verify_split", "scan_references", "plan_resize", "apply_resize",
]

BO7_MAX_TEX = 2048          # PROVEN: model_convert.py --max-tex 2048; model_bundle_check >2048 = bad.
DEFAULT_BO3_MAX_TEX = 4096  # PROPOSED-NOT-VERIFIED: no BO3 image max is proven in the repo.
DEFAULT_HERO_PATTERNS = ("hero",)
IMAGE_EXTS = (".png", ".tga", ".bmp", ".jpg", ".jpeg")
# A texture whose name matches one of these is treated as a normal map
# (packed NOG included: its G/A channels carry the normal).
NORMAL_HINTS = ("_n.", "_normal", "normal", "_nog", "nog.", "_nrm", "_nrmap")
# DDS inputs are never resized in place: re-encoding BCn needs texconv
# on the PC and a PNG round-trip would silently change the format.
DDS_EXTS = (".dds",)


class FixRefusal(Exception):
    """A named refusal: the tool will not do the requested thing."""

    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


class BackupError(FixRefusal):
    def __init__(self, message):
        super().__init__("BACKUP_VERIFY_FAILED", message)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def is_pow2(n):
    return isinstance(n, int) and n > 0 and (n & (n - 1)) == 0


def pow2_floor(n):
    """Largest power of two <= n, minimum 4 (repo model_convert.py verbatim)."""
    return 1 << max(2, int(math.floor(math.log2(max(4, n)))))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel_to_root(path, root):
    try:
        return os.path.relpath(path, root)
    except ValueError:
        return os.path.basename(path)


def is_normal_map(path):
    """True when the filename marks this texture as a normal / NOG map."""
    name = os.path.basename(path).lower()
    return any(h in name for h in NORMAL_HINTS)


def classify_texture(path, hero_patterns=DEFAULT_HERO_PATTERNS):
    """'hero' when any hero pattern occurs in the path, else 'standard'."""
    low = path.replace("\\", "/").lower()
    for pat in hero_patterns:
        if pat.lower() in low:
            return "hero"
    return "standard"


def resize_target_size(w, h, target_max):
    """-> (new_w, new_h). Scale so the long side is target_max, then floor
    each axis to a power of two (min 4). Outputs are always power-of-two;
    a non-pow2 result raises FixRefusal (never write it)."""
    if not is_pow2(target_max):
        raise FixRefusal("NON_POW2_TARGET",
                         "target size %r is not a power of two" % (target_max,))
    scale = float(target_max) / max(w, h)
    nw = pow2_floor(max(4, int(round(w * scale))))
    nh = pow2_floor(max(4, int(round(h * scale))))
    if not (is_pow2(nw) and is_pow2(nh)):
        raise FixRefusal("NON_POW2_OUTPUT",
                         "resize %dx%d -> %dx%d is not power-of-two" % (w, h, nw, nh))
    return (nw, nh)


def _resample_normals_pil(im, size):
    """BOX downscale + decode/renormalise/re-encode (normal_fidelity.py
    method). Requires numpy; raises FixRefusal without it - never fall
    back to LANCZOS on raw normals."""
    if np is None:
        raise FixRefusal(
            "NO_NUMPY_NORMAL",
            "normal map %s needs numpy to renormalise after resampling; "
            "refusing rather than LANCZOS-resampling raw normals" % (im,))
    w, h = im.size
    tw, th = size
    filt = Image.BOX if (tw < w or th < h) else Image.BILINEAR
    small = im.convert("RGB").resize((tw, th), filt)
    f = np.asarray(small).astype(np.float64) / 255.0 * 2.0 - 1.0
    xyz = f[:, :, :3].copy()
    ln = np.linalg.norm(xyz, axis=2, keepdims=True)
    bad = ln[:, :, 0] < 1e-9
    xyz[bad] = (0.0, 0.0, 1.0)
    ln[bad] = 1.0
    xyz = xyz / ln
    out = np.clip(np.round((xyz * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGB")


def _resample_image(im, size, normal):
    if normal:
        return _resample_normals_pil(im, size)
    return im.convert("RGB").resize(size, Image.LANCZOS)


# ---------------------------------------------------------------------------
# Backup first
# ---------------------------------------------------------------------------

def backup_files(paths, project_dir, backup_root=None):
    """Copy ``paths`` into a timestamped backup dir, then verify every
    copy byte-for-byte (SHA-256) BEFORE the caller touches anything.

    Returns (backup_dir, manifest_dict). Raises BackupError on any
    missing source or any hash mismatch. Writes backup_manifest.json
    inside the backup dir. Nothing is modified by this function except
    the backup dir itself."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if backup_root:
        backup_dir = os.path.join(backup_root, "bo3_project_fixes_%s" % stamp)
    else:
        backup_dir = os.path.join(project_dir, "backups",
                                  "bo3_project_fixes_%s" % stamp)
    os.makedirs(backup_dir, exist_ok=True)
    entries = []
    for src in paths:
        src = os.path.abspath(src)
        if not os.path.isfile(src):
            raise BackupError("backup source is not a file: %s" % src)
        rel = _rel_to_root(src, os.path.abspath(project_dir))
        # Never let a rel path escape the backup dir (absolute / .. paths).
        safe_rel = rel.replace("\\", "/")
        if safe_rel.startswith("/") or safe_rel.startswith(".."):
            safe_rel = os.path.basename(src)
        dst = os.path.join(backup_dir, safe_rel)
        os.makedirs(os.path.dirname(dst) or backup_dir, exist_ok=True)
        shutil.copyfile(src, dst)
        src_hash = sha256_file(src)
        dst_hash = sha256_file(dst)
        if src_hash != dst_hash:
            raise BackupError(
                "backup copy of %s does not match the original "
                "(src %s != copy %s); refusing to touch anything"
                % (src, src_hash[:12], dst_hash[:12]))
        entries.append({"source": src, "backup": dst,
                        "relative": safe_rel, "sha256": src_hash,
                        "bytes": os.path.getsize(src)})
    manifest = {"tool": "bo3_project_fixes.py", "created": stamp,
                "backup_dir": backup_dir, "project_dir": os.path.abspath(project_dir),
                "files": entries}
    with open(os.path.join(backup_dir, "backup_manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    return backup_dir, manifest


def restore_backup(manifest_path):
    """Restore every file in a backup manifest, verifying byte-for-byte
    after the copy. Returns a report dict; raises BackupError on any
    mismatch (the files already restored stay restored - the report
    names the failed one so the operator can re-run from the backup)."""
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    report = {"manifest": manifest_path, "restored": [], "failed": []}
    for entry in manifest.get("files") or []:
        src = entry["backup"]
        dst = entry["source"]
        if not os.path.isfile(src):
            report["failed"].append({"file": dst, "error": "backup copy missing: %s" % src})
            continue
        os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
        shutil.copyfile(src, dst)
        if sha256_file(dst) != entry["sha256"]:
            report["failed"].append(
                {"file": dst, "error": "restored hash != backup hash"})
            continue
        report["restored"].append({"file": dst, "sha256": entry["sha256"],
                                   "bytes": entry["bytes"]})
    if report["failed"]:
        raise BackupError("restore failed for %d file(s): %s"
                          % (len(report["failed"]),
                             "; ".join(f["file"] for f in report["failed"])))
    return report


# ---------------------------------------------------------------------------
# Checker report parsing
# ---------------------------------------------------------------------------
# The real checker report lives on the owner's PC and was not available
# here, so the parser accepts the shapes a Blackwing checker plausibly
# emits and says so. Supported:
#   * JSON: keys missing_files / missing / files_missing (list of str or
#     {path, referenced_by: [{file, line}] or ["file:line"]}); keys
#     oversized_textures / textures_oversize (list of str "path 8192x8192"
#     or {path, width, height}); key sound_list {path, entries, limit}.
#     Also scans "bad"/"warn" string lists for the text patterns below.
#   * Text: lines matching MISSING / NOT FOUND / missing file / size
#     exceeds / 8192x8192 patterns (see _TEXT_PATTERNS).
# Anything else -> the finding is reported as UNPARSED, never guessed.

_TEXT_MISSING = re.compile(
    r"(?:missing(?: file)?|not found|file not found|does not exist)\s*[:\-]?\s*"
    r"(?P<path>[^\s\"']+\.[A-Za-z0-9]{1,5})", re.I)
_TEXT_MISSING_REF = re.compile(
    r"referenc\w+ (?:by|in)\s+(?P<file>[^\s:\"']+)(?::(?P<line>\d+))?", re.I)
_TEXT_SIZE = re.compile(
    r"(?P<path>[^\s\"']+\.(?:png|tga|dds|bmp|jpg|jpeg))\b.*?"
    r"(?P<w>\d{3,5})\s*[xX]\s*(?P<h>\d{3,5})", re.I)
_TEXT_EXCEEDS = re.compile(r"size exceeds (?P<max>\d+)", re.I)


def _norm_path(p):
    return p.replace("\\", "/").strip().strip("\"'")


def parse_checker_report(report_path):
    """-> {"missing_files": [{path, referenced_by: [{file, line}]}],
    "oversized_textures": [{path, width, height}],
    "sound_list": {path, entries, limit} | None,
    "unparsed_lines": [...], "format": "json"|"text"}.

    Never invents a finding: a line that matches no pattern lands in
    unparsed_lines for the operator to read."""
    if not os.path.isfile(report_path):
        raise FixRefusal("MISSING_INPUT", "checker report not found: %s" % report_path)
    with open(report_path, encoding="utf-8-sig", errors="replace") as f:
        raw = f.read()
    out = {"missing_files": [], "oversized_textures": [],
           "sound_list": None, "unparsed_lines": [], "format": "text"}
    seen_missing = set()
    seen_tex = set()

    def add_missing(path, refs=None):
        key = _norm_path(path).lower()
        if key in seen_missing:
            return
        seen_missing.add(key)
        out["missing_files"].append(
            {"path": _norm_path(path), "referenced_by": refs or []})

    def add_tex(path, w, h):
        key = _norm_path(path).lower()
        if key in seen_tex:
            return
        seen_tex.add(key)
        out["oversized_textures"].append(
            {"path": _norm_path(path), "width": int(w), "height": int(h)})

    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            out["format"] = "json"
            for key in ("missing_files", "missing", "files_missing"):
                for item in data.get(key) or []:
                    if isinstance(item, str):
                        add_missing(item)
                    elif isinstance(item, dict):
                        refs = []
                        for r in item.get("referenced_by") or item.get("references") or []:
                            if isinstance(r, str):
                                m = re.match(r"^(?P<f>.+?)(?::(?P<l>\d+))?$", r)
                                refs.append({"file": m.group("f"),
                                             "line": int(m.group("l")) if m.group("l") else None})
                            elif isinstance(r, dict):
                                refs.append({"file": r.get("file"),
                                             "line": r.get("line")})
                        add_missing(item.get("path") or item.get("file") or "", refs)
            for key in ("oversized_textures", "textures_oversize", "textures"):
                for item in data.get(key) or []:
                    if isinstance(item, str):
                        m = _TEXT_SIZE.search(item)
                        if m:
                            add_tex(m.group("path"), m.group("w"), m.group("h"))
                    elif isinstance(item, dict):
                        w = item.get("width") or item.get("w")
                        h = item.get("height") or item.get("h")
                        if item.get("path") and w and h:
                            add_tex(item["path"], w, h)
            sl = data.get("sound_list") or data.get("soundlist")
            if isinstance(sl, dict):
                out["sound_list"] = {"path": sl.get("path"),
                                     "entries": sl.get("entries"),
                                     "limit": sl.get("limit") or sl.get("max_entries")}
            elif isinstance(sl, str):
                out["sound_list"] = {"path": sl, "entries": None, "limit": None}
            for key in ("bad", "warn", "errors", "findings"):
                for line in data.get(key) or []:
                    if isinstance(line, str):
                        _parse_text_line(line, add_missing, add_tex, out)
            return out
    except (ValueError, TypeError):
        pass  # not JSON: fall through to text parsing

    for line in raw.splitlines():
        if not line.strip():
            continue
        before = (len(out["missing_files"]), len(out["oversized_textures"]))
        _parse_text_line(line, add_missing, add_tex, out)
        if (len(out["missing_files"]), len(out["oversized_textures"])) == before:
            out["unparsed_lines"].append(line.strip())
    return out


def _parse_text_line(line, add_missing, add_tex, out):
    m = _TEXT_MISSING.search(line)
    m2 = _TEXT_SIZE.search(line)
    if m:
        # A line like "texture not found: x.png 8192x8192" is an
        # oversized-texture finding about x.png, not a missing file:
        # only count it as missing when it names a different path
        # than the sized texture (or when there is no sized texture).
        if not (m2 and _norm_path(m.group("path")).lower()
                == _norm_path(m2.group("path")).lower()):
            refs = []
            rm = _TEXT_MISSING_REF.search(line)
            if rm:
                refs.append({"file": rm.group("file"),
                             "line": int(rm.group("line")) if rm.group("line") else None})
            add_missing(m.group("path"), refs)
    if m2 and (int(m2.group("w")) >= 4096 or int(m2.group("h")) >= 4096
               or _TEXT_EXCEEDS.search(line)):
        add_tex(m2.group("path"), m2.group("w"), m2.group("h"))


# ---------------------------------------------------------------------------
# 1. Texture resize
# ---------------------------------------------------------------------------

def plan_resize(project_dir, texture_paths, spec, size_map=None,
                hero_patterns=DEFAULT_HERO_PATTERNS):
    """-> (plan_list, summary). Pure planning: reads image headers only
    (Pillow), writes nothing. Each plan entry: {path, kind, size_before,
    size_after, target_max, reason, status, bytes_before}.

    status: resize | already_ok | unsupported_dds | missing |
    refused_non_pow2_source (source dims are not pow2 AND aspect would
    not survive a pow2 floor - actually any source resizes to a pow2
    output, so this status is only used when the computed output fails
    the pow2 check) | error."""
    if Image is None:
        raise FixRefusal("NO_PILLOW",
                         "Pillow is required to resize textures (Blackwing dep; "
                         "install it on the PC or run inside the Blackwing tools env)")
    size_map = size_map or {}
    plan = []
    for tex in texture_paths:
        entry = {"path": tex, "kind": classify_texture(tex, hero_patterns),
                 "size_before": None, "size_after": None, "target_max": None,
                 "reason": "", "status": "error", "bytes_before": None}
        plan.append(entry)
        apath = tex if os.path.isabs(tex) else os.path.join(project_dir, tex)
        if not os.path.isfile(apath):
            entry["status"] = "missing"
            entry["reason"] = "file not found under the project dir"
            continue
        entry["bytes_before"] = os.path.getsize(apath)
        ext = os.path.splitext(apath)[1].lower()
        if ext in DDS_EXTS:
            entry["status"] = "unsupported_dds"
            entry["reason"] = (
                "DDS is not resized in place: re-encoding BCn needs texconv "
                "on the PC (texconv -f BC7_UNORM_SRGB -m 0). Resize the "
                "source PNG/TGA instead, or re-encode by hand.")
            continue
        if ext not in IMAGE_EXTS:
            entry["status"] = "unsupported_format"
            entry["reason"] = "extension %s is not a supported image input" % ext
            continue
        try:
            with Image.open(apath) as im:
                w, h = im.size
        except Exception as exc:  # noqa: BLE001 - report, don't crash the plan
            entry["status"] = "error"
            entry["reason"] = "cannot read image header: %s" % exc
            continue
        entry["size_before"] = [w, h]
        # Per-texture choice: explicit size map wins; else hero -> 4K,
        # standard -> 2K; the target's proven cap always wins over both.
        rel = _rel_to_root(apath, os.path.abspath(project_dir)).replace("\\", "/")
        wanted = None
        for key in (tex, rel, os.path.basename(tex)):
            if key in size_map:
                wanted = int(size_map[key])
                entry["reason"] = "per-texture size map (%s -> %d)" % (key, wanted)
                break
        if wanted is None:
            if spec.name == "bo7":
                wanted = BO7_MAX_TEX
                entry["reason"] = ("bo7 target: repo cap 2048 (model_convert.py "
                                   "--max-tex 2048) applies to every texture")
            elif entry["kind"] == "hero":
                wanted = 4096
                entry["reason"] = ("hero texture (matches %s): safer 4K - seen "
                                   "close-up, detail matters; 75%% fewer pixels "
                                   "than 8K" % (hero_patterns,))
            else:
                wanted = 2048
                entry["reason"] = ("standard texture: 2K - the repo's proven "
                                   "BO7 cap, 93.75%% fewer pixels than 8K")
        cap = BO7_MAX_TEX if spec.name == "bo7" else spec_max_tex(spec)
        if wanted > cap:
            entry["reason"] += ("; requested %d exceeds the %s cap %d, capped"
                                % (wanted, spec.name, cap))
            wanted = cap
        if spec.name == "bo7" and wanted > BO7_MAX_TEX:
            wanted = BO7_MAX_TEX
        entry["target_max"] = wanted
        if max(w, h) <= wanted:
            entry["status"] = "already_ok"
            entry["size_after"] = [w, h]
            entry["reason"] += "; already at or under the target, no resize"
            continue
        try:
            nw, nh = resize_target_size(w, h, wanted)
        except FixRefusal as exc:
            entry["status"] = "refused_non_pow2_output"
            entry["reason"] = str(exc)
            continue
        entry["size_after"] = [nw, nh]
        entry["status"] = "resize"
        entry["normal_map"] = is_normal_map(apath)
        if entry["normal_map"]:
            entry["reason"] += "; normal/NOG map: BOX + renormalise (normal_fidelity.py method)"
        else:
            entry["reason"] += "; colour map: LANCZOS (repo converter resampler)"
    summary = {"total": len(plan),
               "resize": sum(1 for e in plan if e["status"] == "resize"),
               "already_ok": sum(1 for e in plan if e["status"] == "already_ok"),
               "unsupported": sum(1 for e in plan if e["status"] in
                                  ("unsupported_dds", "unsupported_format")),
               "missing": sum(1 for e in plan if e["status"] == "missing"),
               "refused": sum(1 for e in plan if e["status"].startswith("refused")),
               "errors": sum(1 for e in plan if e["status"] == "error")}
    return plan, summary


def spec_max_tex(spec):
    """Per-target max texture side. bo7: proven 2048. bo3: the default
    4096 cap, PROPOSED-NOT-VERIFIED (see module docstring)."""
    if spec.name == "bo7":
        return BO7_MAX_TEX
    return DEFAULT_BO3_MAX_TEX


def apply_resize(project_dir, plan, spec, max_tex_override=None):
    """Execute a plan (entries with status 'resize'). The caller must
    have backed up first and verified the backup. Resizes in place,
    updates a bw_models material.json size field when one provably
    references the texture, and returns per-file results with
    before/after sizes and bytes saved. Raises FixRefusal if a resized
    output fails its pow2 / size check (the file is left as the
    backup copy - the caller reports it)."""
    results = []
    for entry in plan:
        if entry["status"] != "resize":
            continue
        apath = entry["path"] if os.path.isabs(entry["path"]) else \
            os.path.join(project_dir, entry["path"])
        before_bytes = os.path.getsize(apath)
        with Image.open(apath) as im:
            fmt = im.format
            resized = _resample_image(im, tuple(entry["size_after"]),
                                      is_normal_map(apath))
            resized.save(apath, format=fmt)
        with Image.open(apath) as check:
            if list(check.size) != entry["size_after"]:
                raise FixRefusal("RESIZE_VERIFY_FAILED",
                                 "%s resized to %s, expected %s"
                                 % (apath, check.size, entry["size_after"]))
            if not (is_pow2(check.size[0]) and is_pow2(check.size[1])):
                raise FixRefusal("NON_POW2_OUTPUT",
                                 "resized %s is not power-of-two: %s" % (apath, check.size))
        after_bytes = os.path.getsize(apath)
        mat_updated = _update_material_size(project_dir, apath, entry)
        results.append({"path": entry["path"], "kind": entry["kind"],
                        "size_before": entry["size_before"],
                        "size_after": entry["size_after"],
                        "bytes_before": before_bytes, "bytes_after": after_bytes,
                        "bytes_saved": before_bytes - after_bytes,
                        "pixels_before": entry["size_before"][0] * entry["size_before"][1],
                        "pixels_after": entry["size_after"][0] * entry["size_after"][1],
                        "normal_map": is_normal_map(apath),
                        "material_json_updated": mat_updated})
    return results


def _update_material_size(project_dir, texture_path, entry):
    """If a bw_models material.json under the project references this
    texture's PNG with a matching old size, update the size field.
    Returns the material.json path updated, or None. Only an exact
    basename + old-size match updates anything."""
    base = os.path.basename(texture_path)
    old = entry["size_before"]
    new = entry["size_after"]
    for root, _dirs, files in os.walk(project_dir):
        if "backups" in root.replace("\\", "/").split("/"):
            continue
        if "material.json" not in files:
            continue
        mpath = os.path.join(root, "material.json")
        try:
            with open(mpath, encoding="utf-8") as f:
                mat = json.load(f)
        except (OSError, ValueError):
            continue
        changed = False
        for row in mat.get("materials") or []:
            for slot in ((row.get("textures") or {}).values()):
                if not isinstance(slot, dict):
                    continue
                png = slot.get("png") or ""
                if os.path.basename(png.replace("\\", "/")) == base and \
                        slot.get("size") == old:
                    slot["size"] = list(new)
                    changed = True
        if changed:
            with open(mpath, "w", encoding="utf-8") as f:
                json.dump(mat, f, indent=1)
            return mpath
    return None


# ---------------------------------------------------------------------------
# 2. Missing files
# ---------------------------------------------------------------------------

def _scan_project_files(project_dir):
    """All files under the project (relative, /-separated), skipping the
    backups dir this tool creates."""
    found = []
    for root, dirs, files in os.walk(project_dir):
        rel_root = os.path.relpath(root, project_dir).replace("\\", "/")
        if rel_root.split("/")[0] == "backups":
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d != "backups" or rel_root != "."]
        for name in files:
            found.append((rel_root + "/" + name) if rel_root != "." else name)
    return found


def scan_references(project_dir, needle):
    """All (file, line) in text files under the project that mention
    ``needle`` (case-insensitive, path separators normalised). Binary
    files are skipped silently. Returns a sorted list."""
    refs = []
    needle_n = needle.replace("\\", "/").lower()
    needle_base = os.path.basename(needle_n)
    text_exts = (".gsc", ".csc", ".lua", ".csv", ".json", ".gdt", ".zone",
                 ".txt", ".md", ".map", ".prefab", ".cfg", ".ini")
    for rel in _scan_project_files(project_dir):
        if not rel.lower().endswith(text_exts):
            continue
        p = os.path.join(project_dir, rel)
        try:
            with open(p, encoding="utf-8-sig", errors="replace") as f:
                for i, line in enumerate(f, start=1):
                    low = line.replace("\\", "/").lower()
                    if needle_n in low or needle_base in low:
                        refs.append({"file": rel, "line": i,
                                     "text": line.strip()[:200]})
        except OSError:
            continue
    refs.sort(key=lambda r: (r["file"], r["line"]))
    return refs


def find_missing_files(project_dir, missing_entries):
    """For each missing entry, classify it against the real project:

    * relinkable - exactly ONE file in the project has the same basename
      (case-insensitive) at a different path. The reference can be
      re-pointed at it; the content is the project's own file, never
      invented.
    * ambiguous  - two or more same-basename candidates; a human must
      choose. Never relink.
    * missing    - no candidate anywhere; listed with its referencing
      file+line, never faked with an empty placeholder.
    * present    - the expected path actually exists (stale checker
      report); nothing to do.
    Referencing file+line comes from the report when present, else from
    a project-wide scan for the missing path."""
    all_files = _scan_project_files(project_dir)
    by_base = {}
    for rel in all_files:
        by_base.setdefault(os.path.basename(rel).lower(), []).append(rel)
    results = []
    for entry in missing_entries:
        path = _norm_path(entry["path"])
        refs = list(entry.get("referenced_by") or [])
        if not refs:
            refs = [{"file": r["file"], "line": r["line"]}
                    for r in scan_references(project_dir, path)]
        apath = os.path.join(project_dir, path)
        if os.path.isfile(apath):
            results.append({"path": path, "status": "present",
                            "referenced_by": refs, "candidate": None,
                            "note": "expected path exists; checker report is stale"})
            continue
        cands = [c for c in by_base.get(os.path.basename(path).lower(), [])
                 if c.replace("\\", "/").lower() != path.lower()]
        if len(cands) == 1:
            status, note = "relinkable", ("same basename exists at a different "
                                          "path in this project")
        elif len(cands) > 1:
            status, note = "ambiguous", ("%d same-basename candidates; a human "
                                         "must choose" % len(cands))
        else:
            status, note = "missing", ("no file with this basename anywhere in "
                                       "the project; genuinely absent, not faked")
        results.append({"path": path, "status": status,
                        "referenced_by": refs, "candidate": cands[0] if len(cands) == 1 else None,
                        "candidates": cands if len(cands) > 1 else [],
                        "note": note})
    return results


def plan_missing_fixes(project_dir, missing_entries):
    """find_missing_files + counts. Planning only; writes nothing."""
    found = find_missing_files(project_dir, missing_entries)
    counts = {"total": len(found)}
    for st in ("present", "relinkable", "ambiguous", "missing"):
        counts[st] = sum(1 for r in found if r["status"] == st)
    return found, counts


def apply_relinks(project_dir, found):
    """Rewrite references to relinkable files in their referencing
    files: replace the missing path string with the candidate path.
    Caller must have backed up the referencing files first and
    verified. Only files named in referenced_by are edited, only the
    exact missing-path string (both / and \\ spellings) is replaced,
    and every edit is verified by re-reading the file. Returns
    per-file edit records. Ambiguous / missing entries are never
    touched, and no placeholder file is ever created."""
    edits = []
    for item in found:
        if item["status"] != "relinkable" or not item.get("candidate"):
            continue
        old = item["path"]
        new = item["candidate"]
        for ref in item["referenced_by"]:
            rfile = ref.get("file")
            if not rfile:
                continue
            apath = os.path.join(project_dir, rfile)
            if not os.path.isfile(apath):
                continue
            with open(apath, encoding="utf-8-sig", errors="replace") as f:
                text = f.read()
            new_text = text
            for spelling in (old, old.replace("/", "\\")):
                new_text = new_text.replace(spelling, new)
            if new_text == text:
                # The reference may cite only the basename.
                base = os.path.basename(old)
                if base in text and os.path.basename(new) == base:
                    new_text = text.replace(base, new)
            if new_text == text:
                continue
            with open(apath, "w", encoding="utf-8") as f:
                f.write(new_text)
            with open(apath, encoding="utf-8") as f:
                verify = f.read()
            if old in verify.replace("\\", "/") and old not in new:
                raise FixRefusal("RELINK_VERIFY_FAILED",
                                 "old path %s still present in %s after relink"
                                 % (old, rfile))
            edits.append({"missing_path": old, "candidate": new,
                          "referencing_file": rfile,
                          "line": ref.get("line")})
    return edits


# ---------------------------------------------------------------------------
# 3. Sound list split
# ---------------------------------------------------------------------------

KNOWN_PREFIX_CATEGORY = {
    "vo": "voice", "vox": "voice", "mus": "music", "music": "music",
    "amb": "ambience", "ambience": "ambience", "sfx": "sfx",
    "wpn": "weapon", "weapon": "weapon", "weap": "weapon",
    "ui": "ui", "chr": "character", "zmb": "zombie", "zm": "zombie",
    "ee": "easter_egg", "perk": "perk", "pap": "pack_a_punch",
}

SOUND_TEXT_EXTS = (".gsc", ".csc", ".lua", ".csv", ".json", ".gdt",
                   ".zone", ".txt")


def load_sound_list(path):
    """-> {"format": "csv"|"json", "header": [... ]|None, "rows": [row],
    "names": [alias...], "raw_rows": [...]}.

    CSV: the alias is the first column (header detected when the first
    row's first cell is non-numeric text like 'alias'/'name'/'sound' or
    any row-0 cell matches a known header word); the file's own header
    and column order are preserved verbatim. JSON: a list of dicts with
    a 'name'/'alias'/'sound' key, or {"aliases": [...]} / {"sounds": [...]}.
    Anything else raises FixRefusal UNSUPPORTED_SOUND_LIST - the BO3
    soundalias format is unproven, so an unknown shape is refused,
    never guessed."""
    if not os.path.isfile(path):
        raise FixRefusal("MISSING_INPUT", "sound list not found: %s" % path)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for key in ("aliases", "sounds", "entries", "sound_list"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
        if not isinstance(data, list):
            raise FixRefusal("UNSUPPORTED_SOUND_LIST",
                             "JSON sound list is not a list: %s" % path)
        rows, names = [], []
        for i, item in enumerate(data):
            if isinstance(item, str):
                rows.append({"name": item})
                names.append(item)
            elif isinstance(item, dict):
                nm = item.get("name") or item.get("alias") or item.get("sound")
                if not nm:
                    raise FixRefusal("UNSUPPORTED_SOUND_LIST",
                                     "JSON sound row %d has no name/alias/sound key" % i)
                rows.append(item)
                names.append(str(nm))
            else:
                raise FixRefusal("UNSUPPORTED_SOUND_LIST",
                                 "JSON sound row %d is not a string or object" % i)
        return {"format": "json", "header": None, "rows": rows,
                "names": names, "raw_rows": rows}
    if ext == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as f:
            sample = f.read(8192)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
            except csv.Error:
                dialect = csv.excel
            reader = csv.reader(f, dialect)
            raw = [r for r in reader if r and any(c.strip() for c in r)]
        if not raw:
            raise FixRefusal("UNSUPPORTED_SOUND_LIST", "sound list is empty: %s" % path)
        header = None
        first = [c.strip().lower() for c in raw[0]]
        if any(c in ("alias", "name", "sound", "soundalias", "sound_alias",
                     "id", "aliasname") for c in first):
            header = raw[0]
            raw = raw[1:]
        rows = []
        names = []
        for i, r in enumerate(raw):
            nm = (r[0] or "").strip()
            if not nm:
                raise FixRefusal("UNSUPPORTED_SOUND_LIST",
                                 "CSV sound row %d has an empty alias (first column)" % i)
            rows.append(r)
            names.append(nm)
        return {"format": "csv", "header": header, "rows": rows,
                "names": names, "raw_rows": raw}
    raise FixRefusal("UNSUPPORTED_SOUND_LIST",
                     "sound list must be .csv or .json, got %s: %s" % (ext, path))


def _category_of(name, row, header):
    if isinstance(row, dict):
        for key in ("category", "cat", "type", "group"):
            if row.get(key):
                return str(row[key]).strip().lower()
    if isinstance(row, list) and header:
        low = [h.strip().lower() for h in header]
        for key in ("category", "cat", "type", "group"):
            if key in low:
                val = row[low.index(key)].strip().lower()
                if val:
                    return val
    prefix = name.split("_")[0].lower() if "_" in name else "uncategorised"
    return KNOWN_PREFIX_CATEGORY.get(prefix, prefix or "uncategorised")


def split_sound_list(loaded, max_per_list=None):
    """Split into two lists by category, keeping every entry, whole
    categories together where possible, balanced by count (greedy
    largest-category-first bin packing).

    Refusals (FixRefusal, nothing written):
    * SPLIT_REFUSED_DUPLICATE - the input itself has a duplicate alias.
    * SPLIT_REFUSED_CATEGORY_TOO_LARGE - with --max-per-list, one
      category alone exceeds it, so no two-list split can respect the
      limit without breaking a category apart.
    * SPLIT_REFUSED_TOO_LARGE - with --max-per-list, even the balanced
      half exceeds it (needs more than two lists - out of scope).
    With no --max-per-list the split is a balanced half split; the
    report states the limit is NOT a proven BO3 limit (see docstring).
    Returns {"part_a": [...indices...], "part_b": [...], "manifest": {...}}."""
    names = loaded["names"]
    if len(names) != len(set(names)):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise FixRefusal("SPLIT_REFUSED_DUPLICATE",
                         "sound list has duplicate aliases: %s" % ", ".join(dupes[:10]))
    cats = {}
    for i, nm in enumerate(names):
        cats.setdefault(_category_of(nm, loaded["rows"][i], loaded.get("header")), []).append(i)
    if max_per_list is not None:
        for cat, idxs in cats.items():
            if len(idxs) > max_per_list:
                raise FixRefusal(
                    "SPLIT_REFUSED_CATEGORY_TOO_LARGE",
                    "category %r has %d entries, over --max-per-list %d; "
                    "splitting a category across lists would scatter one "
                    "group's sounds - raise the limit or split by hand"
                    % (cat, len(idxs), max_per_list))
    order = sorted(cats.items(), key=lambda kv: -len(kv[1]))
    a, b = [], []
    cat_assign = {}
    for cat, idxs in order:
        if len(a) <= len(b):
            a.extend(idxs)
            cat_assign[cat] = "part_a"
        else:
            b.extend(idxs)
            cat_assign[cat] = "part_b"
    a.sort()
    b.sort()
    if max_per_list is not None and (len(a) > max_per_list or len(b) > max_per_list):
        raise FixRefusal(
            "SPLIT_REFUSED_TOO_LARGE",
            "balanced split is %d / %d, over --max-per-list %d; two lists "
            "cannot hold %d entries at that limit - use a higher limit or "
            "more lists" % (len(a), len(b), max_per_list, len(names)))
    manifest = {"total_entries": len(names),
                "part_a_count": len(a), "part_b_count": len(b),
                "max_per_list": max_per_list,
                "limit_provenance": (
                    "operator-supplied --max-per-list" if max_per_list is not None
                    else "NONE: no numeric BO3 soundalias limit is proven in "
                         "the repo (see README grounding); this is a balanced "
                         "half split by category, not a limit-driven split"),
                "categories": {cat: {"count": len(idxs), "part": cat_assign[cat]}
                               for cat, idxs in sorted(cats.items())},
                "part_a_aliases": [names[i] for i in a],
                "part_b_aliases": [names[i] for i in b]}
    return {"part_a": a, "part_b": b, "manifest": manifest}


def verify_split(loaded, part_a, part_b):
    """Count before == count after, no entry lost or duplicated (set
    equality on aliases AND on row indices). Returns True or raises."""
    before = set(range(len(loaded["names"])))
    after = set(part_a) | set(part_b)
    if before != after:
        raise FixRefusal("SPLIT_VERIFY_FAILED",
                         "split lost/duplicated entries: before %d, after %d "
                         "(missing %s, extra %s)"
                         % (len(before), len(after),
                            sorted(before - after)[:5], sorted(after - before)[:5]))
    if len(part_a) + len(part_b) != len(loaded["names"]):
        raise FixRefusal("SPLIT_VERIFY_FAILED", "split counts do not add up")
    return True


def write_split_files(loaded, split, out_a_path, out_b_path):
    """Write the two lists, preserving the input format/header/column
    order verbatim. Returns {part_a: {path, sha256, count}, ...}."""
    out = {}
    for key, path in (("part_a", out_a_path), ("part_b", out_b_path)):
        idxs = split[key]
        if loaded["format"] == "csv":
            with open(path, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                if loaded.get("header"):
                    w.writerow(loaded["header"])
                for i in idxs:
                    w.writerow(loaded["rows"][i])
        else:
            with open(path, "w", encoding="utf-8") as f:
                json.dump([loaded["rows"][i] for i in idxs], f, indent=1)
        out[key] = {"path": path, "sha256": sha256_file(path), "count": len(idxs)}
    return out


def check_split_references(project_dir, sound_list_path, loaded):
    """Would the split break a reference? A reference BREAKS only if a
    file loads the original list by filename (zone file, GDT, script
    include, or a manifest naming the list) - after the split that
    filename no longer holds every alias. A bare alias mention
    (playsound "vo_x" in a .gsc) does NOT break: both lists are still
    loaded, the alias still resolves. Returns
    {"breaking": [...], "alias_only": [...]} with file+line each.
    Callers refuse the split when breaking is non-empty."""
    list_base = os.path.basename(sound_list_path)
    breaking, alias_only = [], []
    for rel in _scan_project_files(project_dir):
        if not rel.lower().endswith(SOUND_TEXT_EXTS):
            continue
        if os.path.abspath(os.path.join(project_dir, rel)) == \
                os.path.abspath(sound_list_path):
            continue
        p = os.path.join(project_dir, rel)
        try:
            with open(p, encoding="utf-8-sig", errors="replace") as f:
                lines = f.readlines()
        except OSError:
            continue
        for i, line in enumerate(lines, start=1):
            low = line.replace("\\", "/").lower()
            if list_base.lower() in low:
                breaking.append({"file": rel, "line": i,
                                 "text": line.strip()[:200],
                                 "reason": "loads the original list by filename"})
            else:
                for nm in loaded["names"]:
                    if nm.lower() in low:
                        alias_only.append({"file": rel, "line": i,
                                           "text": line.strip()[:200],
                                           "alias": nm})
                        break
    return {"breaking": breaking, "alias_only": alias_only}


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

def write_report(out_dir, name, data):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    return path


def render_resize_md(report):
    lines = ["# Texture resize report", "",
             "target: %s" % report["target"],
             "project: %s" % report["project_dir"],
             "backup: %s" % (report.get("backup_dir") or "none (dry run)"),
             "mode: %s" % ("WRITE" if report.get("written") else "DRY RUN (nothing changed)"), ""]
    lines.append("| file | kind | before | after | bytes saved |")
    lines.append("|---|---|---|---|---|")
    for r in report.get("resized", []):
        lines.append("| %s | %s | %sx%s | %sx%s | %d |"
                     % (r["path"], r["kind"], r["size_before"][0], r["size_before"][1],
                        r["size_after"][0], r["size_after"][1], r["bytes_saved"]))
    for e in report.get("plan", []):
        if e["status"] != "resize":
            lines.append("| %s | %s | %s | - | - |  (%s: %s)"
                         % (e["path"], e["kind"],
                            "x".join(map(str, e["size_before"])) if e["size_before"] else "?",
                            e["status"], e["reason"]))
    lines += ["",
              "totals: %d resized, %d already ok, %d unsupported, %d missing, "
              "%d refused, %d errors" % (
                  report["summary"]["resize"], report["summary"]["already_ok"],
                  report["summary"]["unsupported"], report["summary"]["missing"],
                  report["summary"]["refused"], report["summary"]["errors"]),
              "bytes saved: %d" % sum(r["bytes_saved"] for r in report.get("resized", [])),
              "pixels: %d -> %d" % (
                  sum(r["pixels_before"] for r in report.get("resized", [])),
                  sum(r["pixels_after"] for r in report.get("resized", [])))]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _add_common(p):
    bw_target.add_target_arg(p)
    p.add_argument("--write", action="store_true",
                   help="actually change files (default: plan only, dry run)")
    p.add_argument("--backup-dir", default=None,
                   help="parent dir for the timestamped backup (default: <project>/backups)")
    p.add_argument("--out", default=None,
                   help="report output dir (default: ./bo3_project_fixes_out)")
    p.add_argument("--checker-report", default=None,
                   help="checker report (JSON or text) naming the problems")
    return p


def _out_dir(args, project):
    return args.out or os.path.join(os.getcwd(), "bo3_project_fixes_out")


def _do_backup(args, project, paths):
    if not paths:
        return None, None
    return backup_files(paths, project, args.backup_dir)


def cmd_resize(args):
    spec = bw_target.validate_target(args.target)
    project = os.path.abspath(args.project)
    size_map = {}
    if args.size_map:
        with open(args.size_map, encoding="utf-8") as f:
            size_map = json.load(f)
        if not isinstance(size_map, dict):
            raise FixRefusal("BAD_SIZE_MAP", "--size-map must be a JSON object {path: size}")
    hero_patterns = tuple(p.strip() for p in args.hero_patterns.split(",")) \
        if args.hero_patterns else DEFAULT_HERO_PATTERNS
    if args.target_size:
        if spec.name == "bo7" and int(args.target_size) > BO7_MAX_TEX:
            raise FixRefusal("BO7_CAP",
                             "--target-size %s exceeds the proven bo7 cap 2048"
                             % args.target_size)
    textures = list(args.textures or [])
    report_path = args.checker_report
    parsed = None
    if report_path:
        parsed = parse_checker_report(report_path)
        for t in parsed["oversized_textures"]:
            p = t["path"]
            if p not in textures:
                textures.append(p)
    if not textures:
        raise FixRefusal("MISSING_INPUT",
                         "no textures given: pass --textures ... or a --checker-report "
                         "naming oversized textures")
    # --target-size applies as a per-texture override for every texture.
    if args.target_size:
        for t in textures:
            size_map.setdefault(t, int(args.target_size))
            size_map.setdefault(os.path.basename(t), int(args.target_size))
    plan, summary = plan_resize(project, textures, spec, size_map, hero_patterns)
    # bo7 hard rule, re-checked after planning: no 4096 for bo7, ever.
    if spec.name == "bo7":
        for e in plan:
            if (e.get("target_max") or 0) > BO7_MAX_TEX:
                raise FixRefusal("BO7_CAP", "bo7 plan exceeds 2048 for %s" % e["path"])
    report = {"tool": "bo3_project_fixes.py resize-textures",
              "target": spec.name, "project_dir": project,
              "written": bool(args.write), "plan": plan, "summary": summary,
              "checker_report": report_path,
              "bo3_max_tex_note": ("4096 default is PROPOSED-NOT-VERIFIED; "
                                   "no BO3 image max is proven in the repo"
                                   if spec.name == "bo3" else None),
              "resized": [], "backup_dir": None}
    if args.write:
        to_change = []
        for e in plan:
            if e["status"] == "resize":
                to_change.append(e["path"] if os.path.isabs(e["path"])
                                 else os.path.join(project, e["path"]))
        # material.json files that will be updated ride in the same backup.
        mat_files = []
        for e in plan:
            if e["status"] == "resize":
                base = os.path.basename(e["path"])
                for root, _d, files in os.walk(project):
                    if "material.json" in files:
                        mp = os.path.join(root, "material.json")
                        try:
                            with open(mp, encoding="utf-8") as f:
                                if base in f.read():
                                    mat_files.append(mp)
                        except OSError:
                            pass
        bdir, manifest = _do_backup(args, project, sorted(set(to_change + mat_files)))
        report["backup_dir"] = bdir
        report["backup_manifest"] = os.path.join(bdir, "backup_manifest.json")
        report["resized"] = apply_resize(project, plan, spec)
    out_dir = _out_dir(args, project)
    write_report(out_dir, "resize_report.json", report)
    with open(os.path.join(out_dir, "resize_report.md"), "w", encoding="utf-8") as f:
        f.write(render_resize_md(report))
    print("resize-textures [%s] %s: %d resize, %d already ok, %d unsupported, "
          "%d missing, %d refused, %d errors; bytes saved %d; reports in %s"
          % (spec.name, "WROTE" if args.write else "DRY RUN",
             summary["resize"], summary["already_ok"], summary["unsupported"],
             summary["missing"], summary["refused"], summary["errors"],
             sum(r["bytes_saved"] for r in report["resized"]), out_dir))
    if parsed and parsed["unparsed_lines"]:
        print("note: %d checker-report line(s) did not match any known pattern; "
              "see resize_report.json unparsed_lines" % len(parsed["unparsed_lines"]))
    return 0 if not (summary["refused"] or summary["errors"] or summary["missing"]) else 1


def cmd_missing(args):
    spec = bw_target.validate_target(args.target)
    project = os.path.abspath(args.project)
    if not args.checker_report:
        raise FixRefusal("MISSING_INPUT",
                         "missing-files needs --checker-report (the checker output "
                         "naming the missing files)")
    parsed = parse_checker_report(args.checker_report)
    if not parsed["missing_files"]:
        raise FixRefusal("MISSING_INPUT",
                         "checker report names no missing files (format json/text; "
                         "see README for the accepted shapes; %d line(s) unparsed)"
                         % len(parsed["unparsed_lines"]))
    found, counts = plan_missing_fixes(project, parsed["missing_files"])
    report = {"tool": "bo3_project_fixes.py missing-files",
              "target": spec.name, "project_dir": project,
              "written": bool(args.write and args.apply_relink),
              "counts": counts, "files": found,
              "unparsed_lines": parsed["unparsed_lines"],
              "backup_dir": None, "edits": []}
    if args.write and args.apply_relink:
        relinkable = [f for f in found if f["status"] == "relinkable"]
        ref_files = sorted({os.path.join(project, r["file"])
                            for f in relinkable for r in f["referenced_by"]
                            if r.get("file") and os.path.isfile(os.path.join(project, r["file"]))})
        bdir, _manifest = _do_backup(args, project, ref_files)
        report["backup_dir"] = bdir
        report["edits"] = apply_relinks(project, found)
        # Re-plan after relinking so the report reflects the new state.
        found2, counts2 = plan_missing_fixes(project, parsed["missing_files"])
        report["files_after_relink"] = found2
        report["counts_after_relink"] = counts2
    out_dir = _out_dir(args, project)
    write_report(out_dir, "missing_files_report.json", report)
    lines = ["# Missing files report", "",
             "target: %s" % spec.name, "project: %s" % project,
             "mode: %s" % ("WROTE relinks" if report["written"] else "LIST ONLY (nothing changed)"), "",
             "counts: %s" % counts, "",
             "| expected path | status | candidate | referenced by |",
             "|---|---|---|---|"]
    for f in found:
        refs = "; ".join("%s:%s" % (r.get("file"), r.get("line") or "?")
                         for r in f["referenced_by"]) or "-"
        lines.append("| %s | %s | %s | %s |" % (
            f["path"], f["status"], f.get("candidate") or
            (", ".join(f.get("candidates") or []) or "-"), refs))
    lines += ["",
              "Rules: genuinely absent files are listed as MISSING and are NEVER "
              "faked with an empty placeholder. Ambiguous files (2+ same-basename "
              "candidates) are never auto-relinked - a human must choose.",
              "Relinks only ever re-point a reference at a file that already "
              "exists in this project under a different path."]
    with open(os.path.join(out_dir, "missing_files_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("missing-files [%s] %s: %d total (%d present, %d relinkable, "
          "%d ambiguous, %d missing); reports in %s"
          % (spec.name, "WROTE relinks" if report["written"] else "LIST ONLY",
             counts["total"], counts["present"], counts["relinkable"],
             counts["ambiguous"], counts["missing"], out_dir))
    if not args.write or not args.apply_relink:
        print("note: list-only run. Re-run with --write --apply-relink to relink "
              "the %d relinkable file(s)." % counts["relinkable"])
    return 0 if counts["missing"] == 0 and counts["ambiguous"] == 0 else 1


def cmd_split(args):
    spec = bw_target.validate_target(args.target)
    project = os.path.abspath(args.project)
    if not args.sound_list:
        if args.checker_report:
            parsed = parse_checker_report(args.checker_report)
            sl = parsed.get("sound_list") or {}
            args.sound_list = sl.get("path")
        if not args.sound_list:
            raise FixRefusal("MISSING_INPUT",
                             "split-sounds needs --sound-list <file.csv|.json> (or a "
                             "--checker-report naming one)")
    loaded = load_sound_list(args.sound_list)
    refs = check_split_references(project, args.sound_list, loaded)
    if refs["breaking"]:
        raise FixRefusal(
            "SPLIT_WOULD_BREAK_REFERENCE",
            "splitting would break %d reference(s) that load the original "
            "list by filename: %s. Rename the split lists in those files "
            "first, or keep one list."
            % (len(refs["breaking"]),
               "; ".join("%s:%s" % (r["file"], r["line"]) for r in refs["breaking"][:10])))
    split = split_sound_list(loaded, args.max_per_list)
    verify_split(loaded, split["part_a"], split["part_b"])
    stem, ext = os.path.splitext(args.sound_list)
    out_a = "%s_part_a%s" % (stem, ext)
    out_b = "%s_part_b%s" % (stem, ext)
    manifest = dict(split["manifest"])
    manifest["tool"] = "bo3_project_fixes.py split-sounds"
    manifest["target"] = spec.name
    manifest["original"] = os.path.abspath(args.sound_list)
    manifest["original_sha256"] = sha256_file(args.sound_list)
    manifest["part_a_file"] = os.path.basename(out_a)
    manifest["part_b_file"] = os.path.basename(out_b)
    manifest["breaking_references"] = refs["breaking"]
    manifest["alias_only_references"] = refs["alias_only"]
    manifest["written"] = bool(args.write)
    manifest["note"] = (
        "BO7 note: sound memory is FULL (~2 s free, proven) - a count split "
        "does not free BO7 sound memory; this split is organisational. "
        if spec.name == "bo7" else
        "BO3 note: no numeric BO3 soundalias limit is proven in the repo; "
        "the per-list limit used here is %s."
        % ("operator-supplied --max-per-list %d" % args.max_per_list
           if args.max_per_list is not None else
           "NONE (balanced half split by category)"))
    report = {"manifest": manifest, "backup_dir": None, "files": {}}
    if args.write:
        bdir, _m = _do_backup(args, project, [os.path.abspath(args.sound_list)])
        report["backup_dir"] = bdir
        report["files"] = write_split_files(loaded, split, out_a, out_b)
        # Verify the written files round-trip: same names, same counts.
        for key, path in (("part_a", out_a), ("part_b", out_b)):
            reloaded = load_sound_list(path)
            if sorted(reloaded["names"]) != sorted(split["manifest"]["%s_aliases" % key]):
                raise FixRefusal("SPLIT_VERIFY_FAILED",
                                 "written %s does not round-trip" % path)
        manifest["files"] = report["files"]
    out_dir = _out_dir(args, project)
    write_report(out_dir, "sound_split_manifest.json",
                 {"manifest": manifest, "backup_dir": report["backup_dir"],
                  "files": report["files"]})
    print("split-sounds [%s] %s: %d entries -> part_a %d, part_b %d; "
          "breaking refs %d, alias-only refs %d; manifest in %s"
          % (spec.name, "WROTE" if args.write else "DRY RUN",
             manifest["total_entries"], manifest["part_a_count"],
             manifest["part_b_count"], len(refs["breaking"]),
             len(refs["alias_only"]), out_dir))
    return 0


def cmd_fix_all(args):
    # fix-all = resize + missing + split, one shared backup, in that order.
    # Each subcommand is invoked with --write only if the top-level --write
    # was passed; a refusal in any step stops the run (earlier steps that
    # already wrote stay written - their backups cover the undo).
    print("fix-all: resize -> missing -> split (shared backup per step)")
    rc = 0
    for fn in (cmd_resize, cmd_missing, cmd_split):
        try:
            r = fn(args)
            rc = max(rc, r)
        except FixRefusal as exc:
            # A step with nothing to do (no textures / no sound list in
            # the report) is a skip, not a failure of the whole run.
            if exc.code == "MISSING_INPUT":
                print("fix-all: skipping %s (%s)" % (fn.__name__, exc.message))
                continue
            print("fix-all stopped: %s" % exc)
            return 2
    return rc


def cmd_restore(args):
    report = restore_backup(args.manifest)
    print("restore: %d file(s) restored byte-for-byte from %s"
          % (len(report["restored"]), args.manifest))
    for r in report["restored"]:
        print("  restored %s" % r["file"])
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("resize-textures", help="shrink 8K textures to 2K/4K")
    pr.add_argument("project", help="BO3 project dir")
    pr.add_argument("--textures", nargs="+", default=None,
                    help="texture paths (project-relative or absolute)")
    pr.add_argument("--size-map", default=None,
                    help="JSON {texture path: target size} per-texture override")
    pr.add_argument("--target-size", type=int, default=None,
                    help="one target size for every texture (2048 or 4096; "
                         "bo7 refuses >2048)")
    pr.add_argument("--hero-patterns", default="hero",
                    help="comma-separated substrings marking a hero texture "
                         "(default: hero)")
    pr.add_argument("--max-tex", type=int, default=None,
                    help="BO3 max texture side (default 4096, PROPOSED-NOT-VERIFIED; "
                         "bo7 always 2048)")
    _add_common(pr)
    pr.set_defaults(func=cmd_resize)

    pm = sub.add_parser("missing-files", help="list / relink missing files")
    pm.add_argument("project", help="BO3 project dir")
    pm.add_argument("--apply-relink", action="store_true",
                    help="with --write, re-point references at the single "
                         "same-basename candidate (never for ambiguous/missing)")
    _add_common(pm)
    pm.set_defaults(func=cmd_missing)

    ps = sub.add_parser("split-sounds", help="split a nearly-full sound list in two")
    ps.add_argument("project", help="BO3 project dir")
    ps.add_argument("--sound-list", default=None, help="sound list .csv or .json")
    ps.add_argument("--max-per-list", type=int, default=None,
                    help="max entries per output list (operator-supplied; no "
                         "BO3 limit is proven in the repo)")
    _add_common(ps)
    ps.set_defaults(func=cmd_split)

    pa = sub.add_parser("fix-all", help="resize + missing + split, in order")
    pa.add_argument("project", help="BO3 project dir")
    pa.add_argument("--textures", nargs="+", default=None)
    pa.add_argument("--size-map", default=None)
    pa.add_argument("--target-size", type=int, default=None)
    pa.add_argument("--hero-patterns", default="hero")
    pa.add_argument("--max-tex", type=int, default=None)
    pa.add_argument("--sound-list", default=None)
    pa.add_argument("--max-per-list", type=int, default=None)
    pa.add_argument("--apply-relink", action="store_true")
    _add_common(pa)
    pa.set_defaults(func=cmd_fix_all)

    prst = sub.add_parser("restore", help="restore files from a backup manifest")
    prst.add_argument("manifest", help="backup_manifest.json from a backup dir")
    prst.set_defaults(func=cmd_restore)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    # --max-tex (bo3 only) overrides the proposed 4096 default.
    if getattr(args, "max_tex", None) is not None:
        if args.target == "bo7":
            print("error: --max-tex is bo3-only; bo7 is capped at proven 2048")
            return 2
        if not is_pow2(args.max_tex) or args.max_tex < 4:
            print("error: --max-tex must be a power of two >= 4")
            return 2
        globals()["DEFAULT_BO3_MAX_TEX"] = args.max_tex
    try:
        return args.func(args)
    except FixRefusal as exc:
        print("REFUSED [%s] %s" % (exc.code, exc.message))
        return 2
    except FileNotFoundError as exc:
        print("error: file not found: %s" % exc)
        return 1
    except (OSError, ValueError) as exc:
        print("error: %s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
