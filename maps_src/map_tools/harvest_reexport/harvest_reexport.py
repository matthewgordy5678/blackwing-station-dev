#!/usr/bin/env python3
r"""harvest_reexport.py - Harvest re-export checklist / runner for Blackwing Station.

Re-exports Matthew's real Harvest models (bw_models) with the new fixes:
  * texture sizing  --pow2 nearest  + mip chains  --mips   (texture_pow2_mips)
  * LOD0 degenerate / duplicate triangle drop            (lod0_dedup)
  * winding / normal agreement report                    (winding_check)
  * per-bundle verification with --deep                  (model_bundle_deep_check)

and writes a before/after summary report (per-model LOD tri counts,
dropped counts, winding verdicts, deep-check verdict).

SAFETY (read this before running on the PC):
  * OFFLINE ONLY. Nothing here loads models / textures / materials into
    BO7, touches Kronos, game memory, fastfiles or anti-tamper. Kronos
    v1.42 still cannot load new models; that waits for a supported loader
    (Kronos / Hina / official). This only re-converts the offline model
    data that waits for that loader.
  * NEVER overwrites source art in place. The converter always writes to
    a NEW output folder (--out). The original bundle and its original
    bw_models/ are left untouched until the new bundles verify; the
    original index.json is copied into the report as before_index.json.
  * NEVER deletes anything. If --out already exists and is non-empty the
    run refuses (unless --allow-existing-out).
  * Source-mutation proof: every file under the bundle is SHA-256 hashed
    before and after the run; the report says SOURCE UNCHANGED (or names
    the changed files, and the run FAILS).
  * Paths are arguments / settings below -- never a hard-coded D: path
    or PC username path. Defaults are empty: pass --bundle / --out /
    --tools on the command line, or fill in the SETTINGS block.

FIX MODULES (detected, never assumed):
  The LOD1-3 dedup and the winding FIX are being built in parallel by
  sibling workers and are NOT in this zip. This script probes the tools
  directory for them (see SIBLING_CANDIDATES) and reports PRESENT /
  MISSING for each. A MISSING sibling is a note in the report, not a
  failure -- but RE-RUN this helper after those two land, because the
  re-exported bundles will not have LOD1+ dedup or winding fixes until
  then. Likewise --pow2 / --mips / lod0_dedup / winding_check are only
  used when the converter actually supports them (probed via --help and
  file presence); when a fix is missing the report says so loudly
  instead of silently converting with the old behaviour.

USAGE (on Matthew's PC, from any folder):
  py -3.12 harvest_reexport.py check --bundle <visual bundle dir> [--tools <tools dir>]
  py -3.12 harvest_reexport.py run   --bundle <visual bundle dir> --out <new bw_models dir>
                                     [--tools <tools dir>] [--rooms r1,r2]
                                     [--lods 1,0.5,0.25,0.1] [--max-tex 2048]
                                     [--pow2 nearest] [--mips] [--no-dds] [--no-cast]
                                     [--skip-convert] [--allow-existing-out]
  py -3.12 harvest_reexport.py verify --bw-models <bw_models dir> [--tools <tools dir>]
                                     [--report <report.md path>] [--bundle <bundle dir>]

EXIT CODES: 0 = PASS (a "mixed" winding surface only needs a human
decision, it does not fail the run); 1 = FAIL (convert failed, --deep
found bad problems, an INVERTED surface remains, or the source changed);
2 = bad input (missing bundle/tools, unsafe --out).

Python: stdlib only. The tools it shells out to (model_convert.py etc.)
need numpy + Pillow, like the repo tools themselves.
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import struct
import subprocess
import sys

VERSION = "1.0.0"

# --------------------------------------------------------------------------
# SETTINGS -- fill these in OR pass the same values as arguments.
# Arguments always win over these settings; environment variables win
# over these settings too (BW_TOOLS_DIR, HARVEST_BUNDLE, HARVEST_OUT).
# Leave a value empty ("") to force the argument to be given.
# NEVER put a D: path or a PC username path here in a shared copy.
# --------------------------------------------------------------------------
SETTINGS = {
    "tools_dir": os.environ.get("BW_TOOLS_DIR", ""),       # dir with model_convert.py
    "bundle": os.environ.get("HARVEST_BUNDLE", ""),        # visual bundle dir (manifest.json + rooms/ + textures/)
    "out": os.environ.get("HARVEST_OUT", ""),              # NEW bw_models dir (created by the run)
    "rooms": "",       # e.g. "harvest_hall,harvest_barn" -- empty = all rooms
    "lods": "1,0.5,0.25,0.1",
    "max_tex": 2048,
    "pow2": "nearest",  # nearest | floor -- only used if the converter supports --pow2
    "mips": True,       # only used if the converter supports --mips
}

# Fix modules this helper knows how to use. "probe" is how presence is
# decided: "file" = the module file exists in the tools dir;
# "flag"  = the converter's --help lists the flag.
KNOWN_FIXES = [
    {"key": "lod0_dedup", "file": "lod0_dedup.py",
     "desc": "LOD0 degenerate / duplicate tri drop (lod0_dedup.zip)"},
    {"key": "winding_check", "file": "winding_check.py",
     "desc": "winding / normal agreement report (winding_check.zip)"},
    {"key": "texture_pow2_mips", "file": "texture_pow2_mips.py",
     "desc": "pow2 sizing + mip chains module (texture_pow2_mips.zip)"},
    {"key": "pow2_flag", "flag": "--pow2",
     "desc": "converter flag --pow2 nearest|floor (texture_pow2_mips patch)"},
    {"key": "mips_flag", "flag": "--mips",
     "desc": "converter flag --mips (texture_pow2_mips patch)"},
    {"key": "deep_check", "file": "model_bundle_deep_check.py",
     "desc": "--deep bundle verifier (model_bundle_deep_check.zip)"},
    {"key": "deep_flag", "flag": "--deep",
     "desc": "model_bundle_check.py --deep flag (deep-check patch)"},
]

# Sibling work built in parallel -- filenames NOT known yet, so probe
# several likely names AND scan the tools dir for anything matching.
# A MISSING entry here is expected until those two land; re-run after.
SIBLING_CANDIDATES = [
    {"key": "lod123_dedup", "names": ["lod123_dedup.py", "lod_all_dedup.py",
                                      "lod_dedup.py", "lod1_dedup.py",
                                      "lod_dedup_all.py", "dedup_lods.py",
                                      "lod1_3_dedup.py"],
     "desc": "LOD1-3 degenerate / duplicate tri drop (sibling work, in progress)"},
    {"key": "winding_fix", "names": ["winding_fix.py", "fix_winding.py",
                                     "winding_flip.py", "model_winding_fix.py",
                                     "winding_repair.py"],
     "desc": "winding FIX - flips inverted surfaces (sibling work, in progress; winding_check only reports)"},
]

WIND_BAD_PCT = 5.0       # >5% disagreeing tris of decidable = bad (same as deep checker)
WIND_INVERTED_PCT = 90.0  # >=90% disagreeing = inverted surface
DEGEN_EPS = 1e-6         # doubled-area threshold, same as lod0_dedup / Model Viewer


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def log(msg):
    print(msg, flush=True)


def _f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    return math.sqrt(_dot(a, a))


def sha256_tree(root):
    """{relative path: sha256 hex} for every file under root (sorted)."""
    out = {}
    for dp, _dns, fns in os.walk(root):
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root)
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            out[rel] = h.hexdigest()
    return out


def run_cmd(argv, cwd=None):
    """Run a command, return (exit_code, stdout, stderr) as text."""
    try:
        proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                              timeout=3600)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except FileNotFoundError as e:
        return 127, "", str(e)
    except subprocess.TimeoutExpired:
        return 124, "", "command timed out after 3600s: %s" % " ".join(argv)


# --------------------------------------------------------------------------
# OBJ reading -- stdlib re-implementation of the converter's read_room_obj
# (first 3 corners of each face only) plus the lod0_dedup / winding rules.
# --------------------------------------------------------------------------
def parse_obj(path):
    """-> (verts, uvs, normals, surfaces) with surfaces {mtl: [((vi,ti,ni) x3)]}."""
    V, T, N, surf, cur = [], [], [], {}, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line[:2]
            if c == "v ":
                a = line.split()
                V.append((float(a[1]), float(a[2]), float(a[3])))
            elif c == "vt":
                a = line.split()
                T.append((float(a[1]), float(a[2])))
            elif c == "vn":
                a = line.split()
                N.append((float(a[1]), float(a[2]), float(a[3])))
            elif c == "f ":
                tri = []
                for tok in line.split()[1:4]:
                    p = tok.split("/")
                    vi = int(p[0]) - 1
                    ti = int(p[1]) - 1 if len(p) > 1 and p[1] else -1
                    ni = int(p[2]) - 1 if len(p) > 2 and p[2] else -1
                    tri.append((vi, ti, ni))
                if len(tri) == 3:
                    surf.setdefault(cur, []).append(tuple(tri))
            elif line.startswith("usemtl"):
                cur = line[7:].strip()
    return V, T, N, surf


def obj_room_pivot(V):
    """The converter's pivot: bounds centre in x/y, bounds low in z."""
    lo = [min(v[i] for v in V) for i in range(3)]
    hi = [max(v[i] for v in V) for i in range(3)]
    return ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2])


def obj_tri_stats(path):
    """Per-material LOD0 dedup prediction, same rules as lod0_dedup.py.

    Degenerate: doubled area |cross(b-a, c-a)| < 1e-6 on pivot-subtracted
    float32-rounded positions. Duplicate: unordered corner triple seen
    before in the same surface (reversed order counted separately).
    Same counting as lod0_dedup.clean_surface: ``duplicate`` counts
    EVERY non-degenerate repeat, ``duplicate_reversed`` is the subset
    of those with a different winding, dropped = degenerate + duplicate.
    Returns {"materials": {mtl: {...}}, "totals": {...}}.
    """
    V, _T, _N, surf = parse_obj(path)
    pivot = obj_room_pivot(V) if V else (0.0, 0.0, 0.0)
    pos = [tuple(_f32(v[i] - pivot[i]) for i in range(3)) for v in V]
    mats, tot = {}, {"tris_in": 0, "tris_out": 0, "dropped": 0,
                     "degenerate": 0, "duplicate": 0, "duplicate_reversed": 0}
    for mname, tris in surf.items():
        seen_ordered, seen_sets = set(), set()
        r = {"tris_in": len(tris), "tris_out": 0, "dropped": 0,
             "degenerate": 0, "duplicate": 0, "duplicate_reversed": 0}
        for tri in tris:
            a, b, c = (pos[corner[0]] for corner in tri)
            doubled = _norm(_cross(_sub(b, a), _sub(c, a)))
            key = frozenset(tri)
            if doubled < DEGEN_EPS:
                r["degenerate"] += 1
            elif key in seen_sets:
                r["duplicate"] += 1
                if tri not in seen_ordered:
                    r["duplicate_reversed"] += 1
            else:
                r["tris_out"] += 1
            seen_ordered.add(tri)
            seen_sets.add(key)
        r["dropped"] = r["degenerate"] + r["duplicate"]
        mats[mname] = r
        for k in tot:
            tot[k] += r[k]
    return {"materials": mats, "totals": tot}


def obj_winding(path):
    """Per-material winding vs vertex normals, same rules as winding_check.py.

    agree: face-normal . mean vertex normal > 0; disagree: < 0;
    undecided: zero-area tri, zero/missing normals, or perpendicular.
    Verdicts: consistent / mixed / inverted (>=90% disagree of decidable)
    / no_normals / undecided.
    """
    V, _T, N, surf = parse_obj(path)
    out = {}
    for mname, tris in surf.items():
        agree = disagree = undecided = 0
        has_normals = False
        for tri in tris:
            a, b, c = (V[corner[0]] for corner in tri)
            fn = _cross(_sub(b, a), _sub(c, a))
            if _norm(fn) < 1e-12:
                undecided += 1
                continue
            ns = [N[corner[2]] for corner in tri if corner[2] >= 0]
            if not ns:
                undecided += 1
                continue
            has_normals = True
            mean = tuple(sum(n[i] for n in ns) / len(ns) for i in range(3))
            if _norm(mean) < 1e-12:
                undecided += 1
                continue
            d = _dot(fn, mean)
            if d > 0:
                agree += 1
            elif d < 0:
                disagree += 1
            else:
                undecided += 1
        decidable = agree + disagree
        pct = (100.0 * disagree / decidable) if decidable else 0.0
        if not has_normals:
            verdict = "no_normals"
        elif decidable == 0:
            verdict = "undecided"
        elif disagree == 0:
            verdict = "consistent"
        elif pct >= WIND_INVERTED_PCT:
            verdict = "inverted"
        else:
            verdict = "mixed"
        out[mname] = {"agree": agree, "disagree": disagree,
                      "undecided": undecided, "decidable": decidable,
                      "disagree_pct": round(pct, 2), "verdict": verdict,
                      "bad": pct > WIND_BAD_PCT}
    return out


# --------------------------------------------------------------------------
# bundle / bw_models reading
# --------------------------------------------------------------------------
def read_manifest(bundle):
    man = json.load(open(os.path.join(bundle, "manifest.json"), encoding="utf-8"))
    rooms = []
    for r in man.get("rooms", []):
        rooms.append({"room": r["room"],
                      "obj": os.path.join(bundle, r["mesh"]["file"]),
                      "materials": [m.get("name") for m in r.get("materials", [])]})
    return {"project": man.get("project"), "rooms": rooms,
            "raw": {k: v for k, v in man.items() if k != "rooms"}}


def read_index(bw_dir):
    """Per-model LOD tri counts from bw_models/index.json, or None."""
    p = os.path.join(bw_dir, "index.json")
    if not os.path.isfile(p):
        return None
    idx = json.load(open(p, encoding="utf-8"))
    models = {}
    for row in idx.get("models", []):
        models[row["room"]] = {
            "lods": [list(x) for x in row.get("lods", [])],  # [[tris, verts], ...]
            "surfaces": row.get("surfaces"),
            "materials": row.get("materials"),
            "collision_boxes": row.get("collision_boxes"),
            "lod0_dedup": row.get("lod0_dedup"),
            "winding_disagree": row.get("winding_disagree"),
        }
    return {"models": models,
            "totals_tris_per_lod": idx.get("totals", {}).get("tris_per_lod"),
            "pow2_mode": idx.get("pow2_mode"),
            "mips": idx.get("mips"),
            "models_count": idx.get("totals", {}).get("models")}


def read_mesh_stats(model_dir):
    """mesh.json facts for one converted model (or None)."""
    p = os.path.join(model_dir, "mesh.json")
    if not os.path.isfile(p):
        return None
    mesh = json.load(open(p, encoding="utf-8"))
    lods = []
    winding = {}
    for row in mesh.get("lods", []):
        lods.append({"lod": row.get("lod"), "ratio": row.get("ratio"),
                     "tris": row.get("tris"), "verts": row.get("verts")})
        for s in row.get("surfaces", []):
            if row.get("lod") == 0 and s.get("winding"):
                winding[s.get("material")] = s["winding"]
    return {"lods": lods, "lod0_dedup": mesh.get("lod0_dedup"),
            "source_obj_audit": mesh.get("source_obj_audit"),
            # convert-time winding (mesh.json): computed BEFORE the LOD0
            # drop, on the raw normals -- see winding_bin below.
            "winding": winding,
            # post-clean winding, decoded from the WRITTEN lod0.bin
            # (same rule, stored normals): what the deep checker sees.
            "winding_bin": decode_lod0_winding(model_dir, mesh),
            # degenerate tris REMAINING in the written lod0.bin (0 is good).
            "lod0_degenerate_remaining":
                count_lod0_degenerate(model_dir, mesh)}


def _view_array(data, views, surface, attr, nverts, ntris):
    """Decode one lod0.bin view (stdlib struct; mirrors the deep checker)."""
    for v in views:
        if v.get("surface") == surface and v.get("attr") == attr:
            off, nbytes = v["offset"], v["bytes"]
            typ, comp = v.get("type"), v.get("components", 0)
            count = (nverts if attr != "index" else ntris * 3) * comp
            if typ == "f32":
                vals = struct.unpack_from("<%df" % count, data, off)
                return [tuple(vals[i * comp:(i + 1) * comp])
                        for i in range(count // comp)]
            if typ in ("u16", "u32"):
                fmt = "H" if typ == "u16" else "I"
                vals = struct.unpack_from("<%d%s" % (count, fmt), data, off)
                return [tuple(vals[i * 3:(i + 1) * 3]) for i in range(ntris)]
    return None


def count_lod0_degenerate(model_dir, mesh):
    """Degenerate tris REMAINING in the written lod0.bin (doubled area
    < 1e-6). This is what "LOD0 zero-area warning 0" means -- NOT the
    converter's lod0_dedup.degenerate count, which is how many defects
    were DROPPED (nonzero is good: they were found and removed)."""
    remaining = 0
    lod0 = None
    for row in mesh.get("lods", []):
        if row.get("lod") == 0:
            lod0 = row
            break
    if lod0 is None:
        return None
    bin_path = os.path.join(model_dir, lod0.get("buffer") or "lod0.bin")
    if not os.path.isfile(bin_path):
        return None
    try:
        with open(bin_path, "rb") as f:
            data = f.read()
        views = lod0.get("views") or []
        for si, surf in enumerate(lod0.get("surfaces", [])):
            pos = _view_array(data, views, si, "position",
                              surf.get("verts", 0), surf.get("tris", 0))
            idx = _view_array(data, views, si, "index",
                              surf.get("verts", 0), surf.get("tris", 0))
            if pos is None or idx is None:
                continue
            for tri in idx:
                a, b, c = (pos[t] for t in tri)
                if _norm(_cross(_sub(b, a), _sub(c, a))) < DEGEN_EPS:
                    remaining += 1
    except (OSError, ValueError, struct.error, IndexError):
        return None
    return remaining


def decode_lod0_winding(model_dir, mesh):
    """Per-material winding verdicts decoded from the written lod0.bin.

    Same rule as winding_check.py (face normal vs mean stored vertex
    normal; inverted >= 90% disagree of decidable; bad > 5%), but
    computed on what was actually WRITTEN -- i.e. AFTER the LOD0 drop
    removed any reversed duplicates. Returns {} if the bin is missing
    or undecodable (caller falls back to the mesh.json winding).
    """
    out = {}
    lod0 = None
    for row in mesh.get("lods", []):
        if row.get("lod") == 0:
            lod0 = row
            break
    if lod0 is None:
        return out
    bin_path = os.path.join(model_dir, lod0.get("buffer") or "lod0.bin")
    if not os.path.isfile(bin_path):
        return out
    try:
        with open(bin_path, "rb") as f:
            data = f.read()
        views = lod0.get("views") or []
        for si, surf in enumerate(lod0.get("surfaces", [])):
            pos = _view_array(data, views, si, "position",
                              surf.get("verts", 0), surf.get("tris", 0))
            nrm = _view_array(data, views, si, "normal",
                              surf.get("verts", 0), surf.get("tris", 0))
            idx = _view_array(data, views, si, "index",
                              surf.get("verts", 0), surf.get("tris", 0))
            if pos is None or nrm is None or idx is None:
                continue
            agree = disagree = undecided = 0
            for tri in idx:
                a, b, c = (pos[t] for t in tri)
                fn = _cross(_sub(b, a), _sub(c, a))
                if _norm(fn) < 1e-12:
                    undecided += 1
                    continue
                ns = [nrm[t] for t in tri]
                mean = tuple(sum(n[i] for n in ns) / 3.0 for i in range(3))
                if _norm(mean) < 1e-12:
                    undecided += 1
                    continue
                d = _dot(fn, mean)
                if d > 0:
                    agree += 1
                elif d < 0:
                    disagree += 1
                else:
                    undecided += 1
            decidable = agree + disagree
            pct = (100.0 * disagree / decidable) if decidable else 0.0
            verdict = ("consistent" if disagree == 0 else
                       "inverted" if pct >= WIND_INVERTED_PCT else "mixed") \
                if decidable else "undecided"
            out[surf.get("material")] = {
                "agree": agree, "disagree": disagree, "undecided": undecided,
                "decidable": decidable, "disagree_pct": round(pct, 2),
                "verdict": verdict, "bad": pct > WIND_BAD_PCT}
    except (OSError, ValueError, struct.error, IndexError):
        return {}
    return out


def read_all_mesh_stats(bw_dir):
    out = {}
    if not os.path.isdir(bw_dir):
        return out
    for name in sorted(os.listdir(bw_dir)):
        mdir = os.path.join(bw_dir, name)
        if os.path.isdir(mdir):
            st = read_mesh_stats(mdir)
            if st is not None:
                out[name] = st
    return out


# --------------------------------------------------------------------------
# tool probing
# --------------------------------------------------------------------------
def probe_tools(tools_dir, python):
    """Detect which fix modules / flags are present. Never assumes."""
    probe = {"tools_dir": tools_dir, "converter": None, "fixes": {},
             "siblings": {}, "scan": []}
    if not tools_dir or not os.path.isdir(tools_dir):
        probe["error"] = "tools dir not found: %s" % tools_dir
        return probe
    conv = os.path.join(tools_dir, "model_convert.py")
    probe["converter"] = os.path.isfile(conv)
    help_text = ""
    if probe["converter"]:
        _rc, out, _err = run_cmd([python, conv, "--help"])
        help_text = out or ""
        if _rc != 0:  # --help may exit non-zero on old argparse setups; keep text anyway
            _rc2, out2, _err2 = run_cmd([python, conv, "convert", "--help"])
            help_text = out2 or out
    for fx in KNOWN_FIXES:
        if "file" in fx:
            present = os.path.isfile(os.path.join(tools_dir, fx["file"]))
            probe["fixes"][fx["key"]] = {"present": present, "desc": fx["desc"],
                                         "detail": fx["file"]}
        else:
            present = fx["flag"] in help_text
            probe["fixes"][fx["key"]] = {"present": present, "desc": fx["desc"],
                                         "detail": "converter --help lists %s" % fx["flag"]}
    for sib in SIBLING_CANDIDATES:
        found = [n for n in sib["names"]
                 if os.path.isfile(os.path.join(tools_dir, n))]
        probe["siblings"][sib["key"]] = {"present": bool(found),
                                         "desc": sib["desc"],
                                         "found": found,
                                         "looked_for": sib["names"]}
    # generic scan: anything else in the tools dir with dedup/winding in the name
    for fn in sorted(os.listdir(tools_dir)):
        low = fn.lower()
        if fn.endswith(".py") and ("dedup" in low or "winding" in low):
            known = {fx.get("file") for fx in KNOWN_FIXES}
            known |= {n for sib in SIBLING_CANDIDATES for n in sib["names"]}
            if fn not in known:
                probe["scan"].append(fn)
    # deep flag lives on model_bundle_check.py, not the converter
    chk = os.path.join(tools_dir, "model_bundle_check.py")
    if os.path.isfile(chk):
        _rc, out, _err = run_cmd([python, chk, "--help"])
        probe["fixes"]["deep_flag"]["present"] = "--deep" in (out or "")
    return probe


def format_probe(probe):
    lines = ["fix-module probe (tools dir: %s):" % probe.get("tools_dir")]
    if probe.get("error"):
        lines.append("  ERROR: %s" % probe["error"])
        return lines
    lines.append("  converter model_convert.py: %s"
                 % ("PRESENT" if probe["converter"] else "MISSING"))
    for key, fx in probe["fixes"].items():
        lines.append("  [%s] %-18s %s"
                     % ("OK  " if fx["present"] else "MISS", key, fx["desc"]))
    for key, sib in probe["siblings"].items():
        status = "OK  " if sib["present"] else "MISS"
        extra = ("found: %s" % ", ".join(sib["found"])) if sib["present"] \
            else "not landed yet -- re-run after it lands"
        lines.append("  [%s] %-18s %s (%s)" % (status, key, sib["desc"], extra))
    for fn in probe["scan"]:
        lines.append("  [note] unrecognised fix-like module in tools dir: %s" % fn)
    return lines


# --------------------------------------------------------------------------
# checkers (run the real tools, parse their output)
# --------------------------------------------------------------------------
def deep_check(tools_dir, bw_dir, python):
    """Run --deep verification. Returns dict with exit code + bad/warn lists.

    Prefers the standalone deep checker (machine-readable JSON); also
    runs model_bundle_check.py --deep when that flag exists.
    """
    result = {"tool": None, "exit": None, "bad": [], "warn": [], "info": []}
    deep = os.path.join(tools_dir, "model_bundle_deep_check.py")
    if os.path.isfile(deep):
        rc, out, err = run_cmd([python, deep, "check", bw_dir, "--json"])
        result["tool"] = "model_bundle_deep_check.py check --json"
        result["exit"] = rc
        try:
            # the CLI prints JSON then a one-line summary after it, so
            # decode just the first JSON value, not the whole stdout.
            rep, _end = json.JSONDecoder().raw_decode(out[out.index("{"):])
            result["bad"] = list(rep.get("bad", []))
            result["warn"] = list(rep.get("warn", []))
            result["info"] = list(rep.get("info", []))
        except (ValueError, IndexError):
            result["bad"] = (["could not parse deep-check JSON output"]
                             if rc != 0 else [])
            result["info"] = [out.strip()[:2000], err.strip()[:2000]]
        return result
    chk = os.path.join(tools_dir, "model_bundle_check.py")
    if os.path.isfile(chk):
        rc, out, err = run_cmd([python, chk, "check", bw_dir, "--deep"])
        result["tool"] = "model_bundle_check.py check --deep"
        result["exit"] = rc
        for line in (out + "\n" + err).splitlines():
            if line.startswith("X "):
                result["bad"].append(line[2:])
            elif line.startswith("! "):
                result["warn"].append(line[2:])
        return result
    result["tool"] = "none available"
    result["exit"] = None
    result["bad"] = ["no deep checker found in tools dir (need model_bundle_deep_check.py)"]
    return result


def winding_bundle_check(tools_dir, bw_dir, python):
    """Run winding_check.py bundle --json. Returns dict (empty if unavailable)."""
    result = {"tool": None, "exit": None, "surfaces": {}, "verdicts": {}}
    wc = os.path.join(tools_dir, "winding_check.py")
    if not os.path.isfile(wc):
        return result
    rc, out, err = run_cmd([python, wc, "bundle", bw_dir, "--json"])
    result["tool"] = "winding_check.py bundle --json"
    result["exit"] = rc
    try:
        # the CLI prints JSON then (for the deep checker) a one-line
        # summary after it, so decode just the first JSON value.
        rep, _end = json.JSONDecoder().raw_decode(out[out.index("{"):])
        result["surfaces"] = rep
    except (ValueError, IndexError):
        result["surfaces"] = {"_unparsed_stdout": out[:2000],
                              "_unparsed_stderr": err[:2000]}
    return result


def lod0_precheck(tools_dir, bundle, python):
    """Run lod0_dedup.py check over the bundle dir (read-only)."""
    result = {"tool": None, "exit": None, "stdout": ""}
    mod = os.path.join(tools_dir, "lod0_dedup.py")
    if not os.path.isfile(mod):
        return result
    rc, out, err = run_cmd([python, mod, "check", bundle])
    result["tool"] = "lod0_dedup.py check <bundle>"
    result["exit"] = rc
    result["stdout"] = (out + err).strip()
    return result


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def build_model_rows(before_idx, after_idx, precheck, after_mesh):
    """Per-model before/after table rows from the gathered facts."""
    rooms = sorted(set(list((before_idx or {}).get("models", {}).keys())
                       + list((after_idx or {}).get("models", {}).keys())
                       + list(precheck.keys())
                       + list(after_mesh.keys())))
    rows = []
    for room in rooms:
        b = (before_idx or {}).get("models", {}).get(room) or {}
        a = (after_idx or {}).get("models", {}).get(room) or {}
        pre = precheck.get(room) or {}
        mesh = after_mesh.get(room) or {}
        dd = (mesh.get("lod0_dedup") or a.get("lod0_dedup") or {})
        row = {
            "room": room,
            "before_lods": b.get("lods"),
            "after_lods": a.get("lods"),
            "lod0_in": (pre.get("dedup") or {}).get("totals", {}).get("tris_in"),
            "lod0_out": (dd.get("tris_out")
                         if dd else (a.get("lods") or [[None]])[0][0]),
            "dropped": dd.get("dropped"),
            "degenerate": dd.get("degenerate"),
            "duplicate": dd.get("duplicate"),
            "duplicate_reversed": dd.get("duplicate_reversed"),
            "predicted_dropped": (pre.get("dedup") or {}).get("totals", {}).get("dropped"),
            "winding_before": {m: w["verdict"]
                               for m, w in (pre.get("winding") or {}).items()},
            # "winding after" is the post-clean verdict decoded from the
            # written lod0.bin; fall back to the convert-time mesh.json
            # winding (computed before the LOD0 drop) when the bin cannot
            # be decoded. The convert-time value is kept separately as
            # winding_convert_time for transparency.
            "winding_after": {m: (w.get("verdict") or w)
                              for m, w in ((mesh.get("winding_bin") or
                                            mesh.get("winding") or {})).items()},
            "winding_convert_time": {m: (w.get("verdict") or w)
                                     for m, w in (mesh.get("winding") or {}).items()},
            "deep_ok": None,
        }
        rows.append(row)
    return rows


def verdict_from(report):
    """PASS / PASS WITH DECISIONS / FAIL from the collected facts."""
    if report["failures"]:
        return "FAIL"
    if report["human_decisions"]:
        return "PASS WITH DECISIONS"
    return "PASS"


def render_markdown(report):
    L = []
    L.append("# Harvest re-export report — %s" % report["verdict"])
    L.append("")
    L.append("Generated %s by harvest_reexport.py v%s (offline only; nothing "
             "here loads models/textures/materials into BO7)." % (
                 report["date"], VERSION))
    L.append("")
    L.append("Bundle: `%s`" % report["bundle"])
    L.append("Output (new folder): `%s`" % report["out"])
    L.append("Tools dir: `%s`" % report["tools_dir"])
    L.append("Original bw_models kept at: `%s`" %
             (report["original_bw_models"] or "(none existed)"))
    L.append("Source files SHA-256 before vs after: **%s**" %
             ("UNCHANGED" if report["source_unchanged"] else
              "CHANGED -- see failures"))
    L.append("")
    L.append("## Fix modules")
    L.append("")
    L.append("| module | status | what it is |")
    L.append("|---|---|---|")
    for key, fx in report["probe"]["fixes"].items():
        L.append("| %s | %s | %s |" % (
            key, "present" if fx["present"] else "MISSING", fx["desc"]))
    for key, sib in report["probe"]["siblings"].items():
        L.append("| %s | %s | %s |" % (
            key, "present" if sib["present"] else "MISSING (not landed yet)",
            sib["desc"]))
    if report["probe"].get("scan"):
        L.append("")
        L.append("Unrecognised fix-like modules found in the tools dir: %s"
                 % ", ".join(report["probe"]["scan"]))
    if report["convert"].get("flags_missing"):
        L.append("")
        L.append("**Converter flags NOT applied** (converter does not support "
                 "them yet -- merge the matching patch first, then re-run): %s"
                 % ", ".join(report["convert"]["flags_missing"]))
    if report["convert"].get("flags_applied"):
        L.append("")
        L.append("Converter flags applied: %s"
                 % ", ".join(report["convert"]["flags_applied"]))
    L.append("")
    L.append("## What good looks like (checklist)")
    L.append("")
    L.append("- [x] Convert exit 0: %s" % ("yes" if report["convert"].get("exit") == 0 else "NO"))
    L.append("- [x] --deep exit 0 per bundle: %s" %
             ("yes" if report["after"].get("deep_exit") == 0 else "NO"))
    L.append("- [x] LOD0 zero-area warning 0: %s" %
             ("yes (%s degenerate tris remaining in written LOD0 bins)"
              % report["after"].get("lod0_degenerate_remaining")
              if report["after"].get("lod0_zero_area") else
              "NO (%s degenerate tris remain)"
              % report["after"].get("lod0_degenerate_remaining")))
    L.append("- [x] No inverted surfaces remaining: %s" %
             ("yes" if not report["failures"] or
              not any("inverted" in f for f in report["failures"]) else "NO"))
    L.append("- [x] LOD1+ dropped counts reported: %s" %
             ("yes" if report["after"].get("lod_counts_reported") else "no"))
    L.append("")
    L.append("## Per-model before / after")
    L.append("")
    L.append("| model | LOD tris before | LOD tris after | LOD0 in -> out "
             "(dropped: deg/dup/rev) | winding before -> after |")
    L.append("|---|---|---|---|---|")
    for r in report["models"]:
        b = "/".join(str(t) for t, _v in r["before_lods"]) if r["before_lods"] else "-"
        a = "/".join(str(t) for t, _v in r["after_lods"]) if r["after_lods"] else "-"
        drop = ("- " if r["dropped"] is None else
                "%s -> %s (%d: %s/%s/%s)" % (
                    r["lod0_in"], r["lod0_out"], r["dropped"],
                    r["degenerate"], r["duplicate"], r["duplicate_reversed"]))
        wb = ", ".join("%s:%s" % kv for kv in sorted(r["winding_before"].items())) or "-"
        wa = ", ".join("%s:%s" % kv for kv in sorted(r["winding_after"].items())) or "-"
        L.append("| %s | %s | %s | %s | %s -> %s |" % (
            r["room"], b, a, drop, wb, wa))
    tot_b = report["before"].get("totals_tris_per_lod")
    tot_a = report["after"].get("totals_tris_per_lod")
    L.append("")
    L.append("Totals tris per LOD — before: %s; after: %s" % (tot_b, tot_a))
    L.append("")
    if report["human_decisions"]:
        L.append("## Human decisions needed (mixed winding surfaces)")
        L.append("")
        L.append("These surfaces are only PARTLY flipped, so no automatic flip "
                 "is safe. Open the model in the Model Viewer, confirm which "
                 "triangles look inside-out, and hand-fix the source OBJ. "
                 "Do NOT flip anything until the viewer confirms it.")
        L.append("")
        for d in report["human_decisions"]:
            L.append("- %s" % d)
        L.append("")
    if report["failures"]:
        L.append("## Failures")
        L.append("")
        for f in report["failures"]:
            L.append("- %s" % f)
        L.append("")
    if report["after"].get("deep_bad"):
        L.append("## --deep problems")
        L.append("")
        for b in report["after"]["deep_bad"]:
            L.append("- %s" % b)
        L.append("")
        if report["after"].get("deep_bad_label_only"):
            L.append("All of the above are DDS *label* mismatches, not "
                     "geometry: the converter (via model_convert_fix) "
                     "declares e.g. `uncompressed A8R8G8B8` while the deep "
                     "checker reads the same header as `uncompressed` and "
                     "requires an exact string match. The geometry checks "
                     "(degenerate / duplicate / winding / UV) are clean. "
                     "Fix the vocabulary in one place (see INTEGRATION.md), "
                     "or re-run with `--no-dds` to verify geometry alone.")
            L.append("")
    L.append("## Commands run")
    L.append("")
    for c in report["commands"]:
        L.append("- `%s` (exit %s)" % (c["cmd"], c["exit"]))
    L.append("")
    L.append("## Notes")
    L.append("")
    L.append("- LOD1+ tri counts move a little after an LOD0 clean even "
             "though the simplifier is unchanged: it picks cell size by "
             "bisection against a target, so a changed input lands on a "
             "different discrete cell. Each LOD must still stay at or under "
             "its target and the chain must strictly decrease.")
    L.append("- The report's \"winding after\" is decoded from the WRITTEN "
             "lod0.bin (post-clean, what the deep checker sees). The "
             "converter's mesh.json winding is computed BEFORE the LOD0 "
             "drop, so a reversed duplicate that dedup removed still shows "
             "there -- it is kept in the JSON report as "
             "winding_convert_time, and it is not a problem.")
    L.append("- LOD1-3 dedup and the winding FIX are sibling work not in "
             "this zip: re-run this helper after they land in the tools dir.")
    L.append("- Nothing in this report means the models load in BO7: Kronos "
             "v1.42 cannot load new models; that still waits for a supported "
             "loader (Kronos / Hina / official).")
    return "\n".join(L) + "\n"


def write_report(report, out_dir):
    md = render_markdown(report)
    md_path = os.path.join(out_dir, "harvest_reexport_report.md")
    json_path = os.path.join(out_dir, "harvest_reexport_report.json")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    return md_path, json_path


# --------------------------------------------------------------------------
# pipeline
# --------------------------------------------------------------------------
def do_run(args):
    tools_dir = args.tools or SETTINGS["tools_dir"]
    bundle = args.bundle or SETTINGS["bundle"]
    out = args.out or SETTINGS["out"]
    python = args.python or sys.executable
    failures, decisions, commands = [], [], []
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if not bundle or not os.path.isfile(os.path.join(bundle, "manifest.json")):
        log("ERROR: bundle not found or has no manifest.json: %s" % bundle)
        return 2
    if not tools_dir or not os.path.isfile(os.path.join(tools_dir, "model_convert.py")):
        log("ERROR: tools dir has no model_convert.py: %s" % tools_dir)
        return 2
    bundle = os.path.abspath(bundle)
    if not out:
        out = os.path.join(bundle, "bw_models_reexport_" +
                           datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    out = os.path.abspath(out)
    orig_bw = os.path.join(bundle, "bw_models")
    if out == orig_bw or out == bundle:
        log("ERROR: --out must be a NEW folder, never the bundle itself or "
            "its original bw_models/ (%s)" % out)
        return 2
    if os.path.isdir(out) and os.listdir(out) and not args.allow_existing_out:
        log("ERROR: --out already exists and is non-empty: %s "
            "(pass --allow-existing-out to reuse it, or pick a new folder)" % out)
        return 2
    if os.path.commonpath([out, orig_bw]) == orig_bw and out != orig_bw:
        log("ERROR: --out must not be inside the original bw_models/ (%s)" % out)
        return 2

    probe = probe_tools(tools_dir, python)
    for line in format_probe(probe):
        log(line)
    if any(not sib["present"] for sib in probe["siblings"].values()):
        log("NOTE: a sibling fix is still MISSING (LOD1-3 dedup / winding "
            "fix). This run is still useful, but RE-RUN after they land.")

    manifest = read_manifest(bundle)
    rooms = [r["room"] for r in manifest["rooms"]]
    if args.rooms:
        wanted = set(args.rooms.split(","))
        rooms = [r for r in rooms if r in wanted]
    log("bundle %s: %d room(s): %s" % (bundle, len(rooms), ", ".join(rooms)))

    # 1. source hash snapshot + BEFORE baseline (original bw_models, if any)
    hashes_before = sha256_tree(bundle)
    before_idx = read_index(orig_bw) if os.path.isdir(orig_bw) else None
    before_deep = None
    if os.path.isdir(orig_bw):
        log("BEFORE: original bw_models at %s (kept untouched)" % orig_bw)
        before_deep = deep_check(tools_dir, orig_bw, python)
        commands.append({"cmd": "%s (before baseline)" % (before_deep["tool"] or "deep check"),
                         "exit": before_deep["exit"]})
        log("BEFORE deep check exit %s, %d bad" %
            (before_deep["exit"], len(before_deep["bad"])))

    # 2. read-only pre-checks on the source OBJs
    precheck = {}
    for r in manifest["rooms"]:
        if r["room"] not in rooms:
            continue
        dedup = obj_tri_stats(r["obj"])
        wind = obj_winding(r["obj"])
        precheck[r["room"]] = {"dedup": dedup, "winding": wind}
        log("  pre  %-18s OBJ tris %4d -> predicted LOD0 out %4d "
            "(drop %d: %d degenerate, %d duplicate, %d reversed); winding %s"
            % (r["room"], dedup["totals"]["tris_in"], dedup["totals"]["tris_out"],
               dedup["totals"]["dropped"], dedup["totals"]["degenerate"],
               dedup["totals"]["duplicate"], dedup["totals"]["duplicate_reversed"],
               ", ".join("%s:%s" % (m, w["verdict"])
                         for m, w in sorted(wind.items())) or "-"))
    pre_lod0 = lod0_precheck(tools_dir, bundle, python)
    if pre_lod0.get("tool"):
        commands.append({"cmd": pre_lod0["tool"], "exit": pre_lod0["exit"]})
        log("lod0_dedup check exit %s" % pre_lod0["exit"])

    # 3. convert (unless skipped) into the NEW folder
    convert_info = {"exit": None, "flags_applied": [], "flags_missing": []}
    if not args.skip_convert:
        conv = os.path.join(tools_dir, "model_convert.py")
        cmd = [python, conv, "convert", bundle, "--out", out,
               "--lods", args.lods or SETTINGS["lods"],
               "--max-tex", str(args.max_tex or SETTINGS["max_tex"])]
        if args.rooms:
            cmd += ["--rooms", args.rooms]
        if args.no_dds:
            cmd += ["--no-dds"]
        if args.no_cast:
            cmd += ["--no-cast"]
        want_pow2 = args.pow2 or SETTINGS["pow2"]
        want_mips = args.mips if args.mips is not None else SETTINGS["mips"]
        if probe["fixes"]["pow2_flag"]["present"]:
            cmd += ["--pow2", want_pow2]
            convert_info["flags_applied"].append("--pow2 %s" % want_pow2)
        elif want_pow2:
            convert_info["flags_missing"].append("--pow2 %s" % want_pow2)
        if probe["fixes"]["mips_flag"]["present"] and want_mips:
            cmd += ["--mips"]
            convert_info["flags_applied"].append("--mips")
        elif want_mips:
            convert_info["flags_missing"].append("--mips")
        log("convert: %s" % " ".join(cmd))
        rc, c_out, c_err = run_cmd(cmd)
        convert_info["exit"] = rc
        convert_info["log_tail"] = (c_out + c_err).strip().splitlines()[-25:]
        commands.append({"cmd": " ".join(cmd), "exit": rc})
        for line in convert_info["log_tail"]:
            log("  conv | %s" % line)
        if rc != 0:
            failures.append("converter exit %s (see log above)" % rc)
    else:
        log("--skip-convert: re-using existing output at %s" % out)
        if not os.path.isdir(out):
            log("ERROR: --skip-convert but --out does not exist: %s" % out)
            return 2
        convert_info["exit"] = 0
        convert_info["flags_applied"] = ["--skip-convert (no conversion run)"]

    # 4. post-checks on the NEW output
    after_idx = read_index(out)
    after_mesh = read_all_mesh_stats(out)
    deep = deep_check(tools_dir, out, python)
    commands.append({"cmd": deep["tool"] or "deep check", "exit": deep["exit"]})
    log("--deep exit %s, %d bad, %d warn" %
        (deep["exit"], len(deep["bad"]), len(deep["warn"])))
    wind_bundle = winding_bundle_check(tools_dir, out, python)
    if wind_bundle.get("tool"):
        commands.append({"cmd": wind_bundle["tool"], "exit": wind_bundle["exit"]})
        log("winding bundle check exit %s" % wind_bundle["exit"])

    # LOD0 zero-area: degenerate tris REMAINING in the written lod0.bin
    # (decoded here), NOT the converter's lod0_dedup.degenerate count,
    # which is how many were dropped. None = bin undecodable (unknown).
    remaining = [m.get("lod0_degenerate_remaining") for m in after_mesh.values()]
    lod0_zero = (all(r == 0 for r in remaining if r is not None)
                 and any(r is not None for r in remaining))
    lod0_remaining_total = sum(r for r in remaining if r is not None)

    # 5. per-model rows + human decisions + failures
    rows = build_model_rows(before_idx, after_idx, precheck, after_mesh)
    for r in rows:
        r["deep_ok"] = (deep["exit"] == 0)
        for m, v in r["winding_before"].items():
            if v == "mixed":
                decisions.append(
                    "%s surface %s: winding MIXED before convert "
                    "(%s) -- hand-fix the source OBJ after a Model Viewer "
                    "check; do not auto-flip" % (r["room"], m, v))
        for m, v in r["winding_after"].items():
            if v == "mixed":
                decisions.append(
                    "%s surface %s: winding MIXED after convert -- "
                    "open in Model Viewer, confirm, hand-fix source OBJ"
                    % (r["room"], m))
            elif v == "inverted":
                failures.append(
                    "%s surface %s: winding INVERTED after convert -- "
                    "fix the source OBJ (one flip cures a whole inverted "
                    "surface) and re-run" % (r["room"], m))
    if convert_info["flags_missing"]:
        failures.append("converter is missing fixes this run wanted: %s "
                        "(merge the patches, then re-run -- the output was "
                        "still converted, but WITHOUT those fixes)"
                        % ", ".join(convert_info["flags_missing"]))
    # --deep problems that are ONLY a DDS label-vocabulary mismatch
    # (converter/MCF declares e.g. "uncompressed A8R8G8B8" or
    # "BC7_UNORM_SRGB (DX10 99)", the deep checker reads the header as
    # "uncompressed" / "BC7" and requires an exact string match) are
    # still failures -- --deep exit != 0 -- but they are NOT geometry
    # problems. Classify them so the report says so plainly instead of
    # burying a geometry-clean run under "FAIL".
    deep_bad = deep["bad"]
    label_only = bool(deep_bad) and all("(label lies)" in b for b in deep_bad)
    if label_only:
        failures.append("--deep exit %s, but ALL %d bad problem(s) are DDS "
                        "label mismatches (converter declares MCF's verbose "
                        "format string, deep checker expects its coarse "
                        "string) -- geometry (degenerate / winding / UV) is "
                        "clean. See INTEGRATION.md for the one-line "
                        "alignment fix; re-run with --no-dds to verify "
                        "geometry alone." % (deep["exit"], len(deep_bad)))
    elif deep["exit"] not in (0, None):
        failures.append("--deep exit %s on the new output (%d bad problems)"
                        % (deep["exit"], len(deep_bad)))
    if deep["exit"] is None:
        failures.append("no deep checker available in tools dir -- "
                        "the new output is UNVERIFIED")
    if not after_idx:
        failures.append("no index.json in the new output -- convert "
                        "produced nothing usable")

    # copy the BEFORE index.json into the report folder for the record
    if before_idx and os.path.isfile(os.path.join(orig_bw, "index.json")):
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(orig_bw, "index.json"), encoding="utf-8") as f:
            before_raw = f.read()
        with open(os.path.join(out, "before_index.json"), "w", encoding="utf-8") as f:
            f.write(before_raw)

    # 6. source-mutation proof (re-hash AFTER everything)
    hashes_after = sha256_tree(bundle)
    source_unchanged = (hashes_before == hashes_after)
    if not source_unchanged:
        changed = sorted(set(hashes_before) ^ set(hashes_after))
        changed += sorted(k for k in hashes_before
                          if k in hashes_after
                          and hashes_before[k] != hashes_after[k])
        failures.append("SOURCE CHANGED during the run: %s" % ", ".join(sorted(set(changed))))

    report = {
        "tool": "harvest_reexport", "version": VERSION, "date": now,
        "bundle": bundle, "out": out, "tools_dir": tools_dir,
        "original_bw_models": orig_bw if os.path.isdir(orig_bw) else None,
        "probe": probe,
        "source_unchanged": source_unchanged,
        "source_files": len(hashes_before),
        "before": {"totals_tris_per_lod":
                   (before_idx or {}).get("totals_tris_per_lod"),
                   "deep_exit": (before_deep or {}).get("exit"),
                   "deep_bad": (before_deep or {}).get("bad", [])},
        "convert": convert_info,
        "after": {"totals_tris_per_lod":
                  (after_idx or {}).get("totals_tris_per_lod"),
                  "pow2_mode": (after_idx or {}).get("pow2_mode"),
                  "mips": (after_idx or {}).get("mips"),
                  "deep_exit": deep["exit"], "deep_bad": deep["bad"],
                  "deep_warn": deep["warn"],
                  "deep_bad_label_only": label_only,
                  "lod0_zero_area": lod0_zero,
                  "lod0_degenerate_remaining": lod0_remaining_total,
                  "lod_counts_reported": bool(after_idx),
                  "winding_bundle": wind_bundle.get("surfaces", {})},
        "models": rows,
        "human_decisions": decisions,
        "failures": failures,
        "commands": commands,
    }
    report["verdict"] = verdict_from(report)
    os.makedirs(out, exist_ok=True)  # convert may have failed before creating it
    md_path, json_path = write_report(report, out)
    log("")
    log("VERDICT: %s" % report["verdict"])
    log("report: %s" % md_path)
    log("report (json): %s" % json_path)
    log("source SHA-256: %s (%d files)"
        % ("UNCHANGED" if source_unchanged else "CHANGED", len(hashes_before)))
    if decisions:
        log("human decisions (%d):" % len(decisions))
        for d in decisions:
            log("  - %s" % d)
    if failures:
        log("failures (%d):" % len(failures))
        for f in failures:
            log("  - %s" % f)
    return 0 if report["verdict"] in ("PASS", "PASS WITH DECISIONS") else 1


def do_verify(args):
    tools_dir = args.tools or SETTINGS["tools_dir"]
    python = args.python or sys.executable
    bw_dir = os.path.abspath(args.bw_models)
    if not os.path.isfile(os.path.join(bw_dir, "index.json")):
        log("ERROR: no index.json in %s" % bw_dir)
        return 2
    if not tools_dir or not os.path.isdir(tools_dir):
        log("ERROR: tools dir not found: %s" % tools_dir)
        return 2
    probe = probe_tools(tools_dir, python)
    for line in format_probe(probe):
        log(line)
    idx = read_index(bw_dir)
    mesh = read_all_mesh_stats(bw_dir)
    deep = deep_check(tools_dir, bw_dir, python)
    wind = winding_bundle_check(tools_dir, bw_dir, python)
    log("--deep exit %s, %d bad, %d warn" %
        (deep["exit"], len(deep["bad"]), len(deep["warn"])))
    failures, decisions = [], []
    precheck = {}
    if args.bundle:
        man = read_manifest(args.bundle)
        for r in man["rooms"]:
            precheck[r["room"]] = {"dedup": obj_tri_stats(r["obj"]),
                                   "winding": obj_winding(r["obj"])}
    rows = build_model_rows(None, idx, precheck, mesh)
    remaining = [m.get("lod0_degenerate_remaining") for m in mesh.values()]
    lod0_zero = (all(r == 0 for r in remaining if r is not None)
                 and any(r is not None for r in remaining))
    lod0_remaining_total = sum(r for r in remaining if r is not None)
    for r in rows:
        for m, v in r["winding_after"].items():
            if v == "mixed":
                decisions.append("%s surface %s: winding MIXED -- Model "
                                 "Viewer check, then hand-fix source OBJ"
                                 % (r["room"], m))
            elif v == "inverted":
                failures.append("%s surface %s: winding INVERTED"
                                % (r["room"], m))
    if deep["exit"] not in (0, None):
        if deep["bad"] and all("(label lies)" in b for b in deep["bad"]):
            failures.append("--deep exit %s, but ALL %d bad problem(s) are "
                            "DDS label mismatches (see INTEGRATION.md) -- "
                            "geometry is clean"
                            % (deep["exit"], len(deep["bad"])))
            label_only = True
        else:
            failures.append("--deep exit %s (%d bad)"
                            % (deep["exit"], len(deep["bad"])))
            label_only = False
    else:
        label_only = False
    if deep["exit"] is None:
        failures.append("no deep checker available -- output UNVERIFIED")
    report = {
        "tool": "harvest_reexport", "version": VERSION,
        "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "bundle": args.bundle or "",
        "out": bw_dir, "tools_dir": tools_dir,
        "original_bw_models": None,
        "probe": probe, "source_unchanged": None, "source_files": None,
        "before": {"totals_tris_per_lod": None, "deep_exit": None, "deep_bad": []},
        "convert": {"exit": None, "flags_applied": ["--verify only (no conversion)"],
                    "flags_missing": []},
        "after": {"totals_tris_per_lod": idx.get("totals_tris_per_lod"),
                  "pow2_mode": idx.get("pow2_mode"), "mips": idx.get("mips"),
                  "deep_exit": deep["exit"], "deep_bad": deep["bad"],
                  "deep_warn": deep["warn"], "deep_bad_label_only": label_only,
                  "lod0_zero_area": lod0_zero,
                  "lod0_degenerate_remaining": lod0_remaining_total,
                  "lod_counts_reported": True,
                  "winding_bundle": wind.get("surfaces", {})},
        "models": rows, "human_decisions": decisions, "failures": failures,
        "commands": [{"cmd": deep["tool"] or "deep check", "exit": deep["exit"]},
                     {"cmd": wind["tool"] or "winding check", "exit": wind["exit"]}],
    }
    report["verdict"] = verdict_from(report)
    md_path = args.report or os.path.join(os.getcwd(), "harvest_reexport_verify_report.md")
    json_path = md_path + ".json"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(report))
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    log("VERDICT: %s" % report["verdict"])
    log("report: %s" % md_path)
    return 0 if report["verdict"] in ("PASS", "PASS WITH DECISIONS") else 1


def do_check(args):
    tools_dir = args.tools or SETTINGS["tools_dir"]
    python = args.python or sys.executable
    probe = probe_tools(tools_dir, python)
    for line in format_probe(probe):
        log(line)
    if probe.get("error") or not probe.get("converter"):
        return 1
    bundle = args.bundle or SETTINGS["bundle"]
    if bundle:
        if not os.path.isfile(os.path.join(bundle, "manifest.json")):
            log("ERROR: bundle has no manifest.json: %s" % bundle)
            return 2
        man = read_manifest(bundle)
        log("bundle %s: %d room(s)" % (bundle, len(man["rooms"])))
        for r in man["rooms"]:
            ok = os.path.isfile(r["obj"])
            log("  %-18s %s (%s)" % (r["room"], r["obj"],
                                     "OBJ found" if ok else "OBJ MISSING"))
            if not ok:
                return 1
        orig = os.path.join(bundle, "bw_models")
        if os.path.isdir(orig):
            idx = read_index(orig)
            log("original bw_models present: %s models, tris per LOD %s"
                % (len((idx or {}).get("models", {})),
                   (idx or {}).get("totals_tris_per_lod")))
        else:
            log("no original bw_models/ in the bundle yet (first export)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Harvest re-export helper: re-convert Harvest bw_models "
                    "with the new fixes and verify them (offline only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="probe the tools dir and inventory the bundle (no writes)")
    p.add_argument("--bundle")
    p.add_argument("--tools")
    p.add_argument("--python")
    p = sub.add_parser("run", help="full pipeline: pre-check, convert to a NEW folder, verify, report")
    p.add_argument("--bundle")
    p.add_argument("--out")
    p.add_argument("--tools")
    p.add_argument("--rooms")
    p.add_argument("--lods")
    p.add_argument("--max-tex", type=int)
    p.add_argument("--pow2")
    p.add_argument("--mips", dest="mips", action="store_true", default=None)
    p.add_argument("--no-mips", dest="mips", action="store_false")
    p.add_argument("--no-dds", action="store_true")
    p.add_argument("--no-cast", action="store_true")
    p.add_argument("--skip-convert", action="store_true")
    p.add_argument("--allow-existing-out", action="store_true")
    p.add_argument("--python")
    p = sub.add_parser("verify", help="verify an existing bw_models dir only (no conversion)")
    p.add_argument("--bw-models", required=True)
    p.add_argument("--tools")
    p.add_argument("--bundle")
    p.add_argument("--report")
    p.add_argument("--python")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return do_check(a)
    if a.cmd == "run":
        return do_run(a)
    return do_verify(a)


if __name__ == "__main__":
    sys.exit(main())
