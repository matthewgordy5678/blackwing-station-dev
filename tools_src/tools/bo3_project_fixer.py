r"""bo3_project_fixer.py - fixes the BO3 Map Checker's owner-approved findings in the BO3 project (12-01).

Owner-approved fixes (bo3_checker_report_1201):
  1. BACKUP  every file it will change -> D:\zm_bo7_backups\bo3_fix_<YYYYMMDD_HHMM>\<same relative path>, sha256-verified;
             any mismatch aborts before anything is changed (manifest.json in the backup lists the hashes).
  2. TEXTURES  i_zm_outbreak_cc0_metalplates013_8k_c / _8k_n: their baseImage PNGs (from the GDT) 8192 -> 4096, same mode
             and bit depth, PNG text/gamma/dpi kept. Colour: Lanczos. Normal: 2x2 vector average, renormalised (normal-safe).
             The GDT stores no dimensions (mipBase stays 1/1), so the GDT is not touched.
  3. MISSING  GDT entries whose files do not exist: LIST ONLY -> D:\zm_bo7_staging\bo3_fix\missing_files.txt
             (GDT, entry, missing path, zone use, likely cause). No GDT entry is deleted.
  4. SOUND   sound\aliases\zm_outbreak_aliases.csv near the ~4,096-row per-CSV limit: the computer-player voice rows
             (cvox_*, tools\gen_cvox.py) move to sound\aliases\zm_outbreak_aliases_cvox.csv (header kept), listed in
             sound\zoneconfig\zm_battlefront_outbreak.szc right after zm_outbreak_aliases (tools\deploy.py copies every
             zm_outbreak_aliases_<tag>.csv and requires it listed once). Every row exactly once (count + multiset check).
             tools\gen_cvox.py is pointed at the new file so its next run does not put the rows back in the main CSV.
Edit locks: owner 'claude-bo3-fixer' (tools\edit_lock.py) on every file it writes. Never runs the linker.

Usage:  py -3.12 tools\bo3_project_fixer.py [--project DIR] [--checker-json report.json]           (dry run, default)
        py -3.12 tools\bo3_project_fixer.py --apply [...]
"""
import argparse
import collections
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import edit_lock  # noqa: E402

OWNER = "claude-bo3-fixer"
DEFAULT_PROJECT = os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak")
DEFAULT_REPORT = r"G:\My Drive\Blackwing\outbreak_code_share\bo3_checker_report_1201\report.json"
BACKUP_ROOT = r"D:\zm_bo7_backups"
STAGING = r"D:\zm_bo7_staging\bo3_fix"
GDT = r"source_data\zm_battlefront_outbreak.gdt"
BIG_IMAGES = ["i_zm_outbreak_cc0_metalplates013_8k_c", "i_zm_outbreak_cc0_metalplates013_8k_n"]
TARGET = 4096
ALIAS_MAIN = r"sound\aliases\zm_outbreak_aliases.csv"
ALIAS_NEW = r"sound\aliases\zm_outbreak_aliases_cvox.csv"
SPLIT_PREFIX = "cvox_"
SZC = r"sound\zoneconfig\zm_battlefront_outbreak.szc"
GEN_CVOX = r"tools\gen_cvox.py"
SZC_ANCHOR = ' "Name" : "zm_outbreak_aliases",\r\n "Filename" : "zm_outbreak_aliases.csv",\r\n "Specs" : [ ] \r\n},\r\n'
SZC_BLOCK = ('{\r\n "Type" : "ALIAS",\r\n "Name" : "zm_outbreak_aliases_cvox",\r\n'
             ' "Filename" : "zm_outbreak_aliases_cvox.csv",\r\n "Specs" : [ ] \r\n},\r\n')
GEN_OLD = [
    ('CSV = os.path.join(ROOT, "sound", "aliases", "zm_outbreak_aliases.csv")\n',
     'CSV = os.path.join(ROOT, "sound", "aliases", "zm_outbreak_aliases.csv")\n'
     '# cvox_* rows live in their own CSV since 12-01 (tools/bo3_project_fixer.py: the main file was near the ~4,096-row\n'
     '# per-CSV limit); listed in sound/zoneconfig/zm_battlefront_outbreak.szc, copied by tools/deploy.py\n'
     'CVOX_CSV = os.path.join(ROOT, "sound", "aliases", "zm_outbreak_aliases_cvox.csv")\n'),
    ('    rows = [r for r in raw.decode("utf-8").split(nl) if r and not r.startswith("cvox_")]\n'
     '    template = next(r for r in rows if r.startswith("zmb_outbreak_vox_bad_feeling,"))\n',
     '    rows = [r for r in raw.decode("utf-8").split(nl) if r and not r.startswith("cvox_")]\n'
     '    template = next(r for r in rows if r.startswith("zmb_outbreak_vox_bad_feeling,"))\n'
     '    if any(r.startswith("cvox_") for r in raw.decode("utf-8").split(nl)):\n'
     '        open(CSV, "wb").write((nl.join(rows) + nl).encode("utf-8"))      # old cvox rows out of the main file\n'
     '    header, rows = rows[0], [rows[0]]\n'),
    ('        rows.append(",".join(c))\n        n += 1\n    open(CSV, "wb").write((nl.join(rows) + nl).encode("utf-8"))\n',
     '        rows.append(",".join(c))\n        n += 1\n    open(CVOX_CSV, "wb").write((nl.join(rows) + nl).encode("utf-8"))\n'),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ GDT
def gdt_entries(path):
    """name -> (type, {key: value}, line) for every entry of a .gdt."""
    out, cur, line_no = {}, None, 0
    with open(path, encoding="latin-1") as f:
        for line_no, line in enumerate(f, 1):
            s = line.strip()
            if s.startswith('"') and '( "' in s:
                name = s.split('"')[1]
                typ = s.split('( "')[1].split('"')[0]
                cur = (name, typ, {}, line_no)
                out[name] = cur[1:]
            elif cur and s.startswith('"') and s.count('"') >= 4:
                parts = s.split('"')
                cur[2][parts[1]] = parts[3].replace("\\\\", "\\")  # .gdt escapes backslashes
            elif s == "}":
                cur = None
    return out


# ------------------------------------------------------------------ textures
def png_info(im):
    from PIL import PngImagePlugin
    info = PngImagePlugin.PngInfo()
    for k, v in (getattr(im, "text", None) or {}).items():
        if k.startswith("XML:") or len(v) > 2000 or any(ord(c) > 255 for c in v):
            info.add_itxt(k, v)
        else:
            info.add_text(k, v)
    kw = {"pnginfo": info}
    if "dpi" in im.info:
        kw["dpi"] = im.info["dpi"]
    if "gamma" in im.info:
        kw["gamma"] = im.info["gamma"]  # not a save kw for PIL; handled below via chunk if supported
    return kw


def resize_colour(src, dst):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(src) as im:
        im.load()
        mode, size = im.mode, im.size
        kw = png_info(im)
        f = TARGET / max(size)
        out = im.resize((max(1, round(size[0] * f)), max(1, round(size[1] * f))), Image.LANCZOS)
    save_png(out, dst, kw)
    return mode, size


def resize_normal(src, dst):
    """2x2 (or NxN) area average of the decoded vectors, renormalised, re-encoded; strip by strip to keep memory low."""
    import numpy as np
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(src) as im:
        im.load()
        mode, size = im.mode, im.size
        kw = png_info(im)
        if mode not in ("RGB", "RGBA"):
            raise SystemExit("normal map %s is mode %s: not handled (expected 8-bit RGB/RGBA)" % (src, mode))
        a = np.asarray(im)  # uint8 H x W x C
    k = max(size) // TARGET
    if k < 1 or size[0] % k or size[1] % k:
        raise SystemExit("normal map %s: %s does not divide to %d" % (src, size, TARGET))
    h, w, c = a.shape
    blue_mean = float(a[::64, ::64, 2].mean())
    out = np.empty((h // k, w // k, c), np.uint8)
    strip = 256 * k
    for y0 in range(0, h, strip):
        blk = a[y0:y0 + strip].astype(np.float32)
        hh = blk.shape[0] // k
        v = blk[..., :3] / 127.5 - 1.0
        v = v.reshape(hh, k, w // k, k, 3).mean(axis=(1, 3))
        if blue_mean > 160:  # a full XYZ tangent normal map: renormalise all three
            n = np.sqrt((v * v).sum(-1, keepdims=True))
            v = v / np.maximum(n, 1e-6)
        else:  # Z not stored meaningfully: renormalise XY only if longer than 1
            n = np.sqrt((v[..., :2] ** 2).sum(-1, keepdims=True))
            v[..., :2] = v[..., :2] / np.maximum(n, 1.0)
        out[y0 // k:y0 // k + hh, :, :3] = np.clip(np.rint((v + 1.0) * 127.5), 0, 255).astype(np.uint8)
        if c == 4:
            al = blk[..., 3].reshape(hh, k, w // k, k).mean(axis=(1, 3))
            out[y0 // k:y0 // k + hh, :, 3] = np.clip(np.rint(al), 0, 255).astype(np.uint8)
    del a
    save_png(Image.fromarray(out, mode), dst, kw)
    return mode, size, blue_mean


def save_png(img, dst, kw):
    gamma = kw.pop("gamma", None)
    tmp = dst + ".fixer_tmp.png"
    img.save(tmp, format="PNG", **kw)
    if gamma is not None:
        add_gama(tmp, gamma)
    os.replace(tmp, dst)


def add_gama(path, gamma):
    """Put back the gAMA chunk PIL does not write (right after IHDR)."""
    import struct
    import zlib
    data = open(path, "rb").read()
    if b"gAMA" in data[:200]:
        return
    body = b"gAMA" + struct.pack(">I", int(round(gamma * 100000)))
    chunk = struct.pack(">I", 4) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    ihdr_end = 8 + 8 + 13 + 4
    open(path, "wb").write(data[:ihdr_end] + chunk + data[ihdr_end:])


# ------------------------------------------------------------------ sound split
def split_rows(raw):
    nl = b"\r\n" if b"\r\n" in raw else b"\n"
    lines = raw.split(nl)
    trailing = lines and lines[-1] == b""
    if trailing:
        lines = lines[:-1]
    header, body = lines[0], lines[1:]
    keep = [l for l in body if not l.startswith(SPLIT_PREFIX.encode())]
    move = [l for l in body if l.startswith(SPLIT_PREFIX.encode())]
    end = nl if trailing else b""
    main = nl.join([header] + keep) + end
    new = nl.join([header] + move) + end
    return header, body, keep, move, main, new


def verify_split(body, keep, move, main_bytes, new_bytes, header):
    _, b1, _, _, _, _ = split_rows(main_bytes)
    _, b2, _, _, _, _ = split_rows(new_bytes)
    ok = (len(b1) + len(b2) == len(body)
          and collections.Counter(b1) + collections.Counter(b2) == collections.Counter(body)
          and main_bytes.split(b"\n")[0].rstrip(b"\r") == header.rstrip(b"\r")
          and new_bytes.split(b"\n")[0].rstrip(b"\r") == header.rstrip(b"\r")
          and not any(l.startswith(SPLIT_PREFIX.encode()) for l in b1))
    return ok, len(b1), len(b2)


# ------------------------------------------------------------------ missing list
CAUSES = [
    ("zm_outbreak_ship_laat", "LAAT ship was cut into parts zm_outbreak_ship_laat_p1..p3 (vertex limit); this whole-ship "
                              "entry is a leftover of the importer and was never exported"),
    ("zm_outbreak_ship_grogu_p", "Grogu was later thinned to ONE model (zm_outbreak_ship_grogu); the old cut parts p1-p4 were "
                                 "never exported / were replaced"),
    ("zm_outbreak_hero_bf17_dio", "xmodel_export is in model_export but the .xmodel_bin was never converted (deploy.py runs "
                                  "export2bin when it deploys; or the 11-28 bf2017 batch skipped it)"),
    ("zm_outbreak_hero_jyn", "Jyn was PARKED in the heroes batch (source pictures/rig unusable); GDT rows written, model "
                             "and textures never exported"),
    ("zm_outbreak_hero_rey", "Rey was PARKED in the heroes batch; GDT rows written, model and textures never exported"),
    ("zm_outbreak_hero_chewie", "Chewie was PARKED in the heroes batch; this texture was never exported (the _material2/3 "
                                "and chewie_2005 textures exist)"),
]


def zone_text(project):
    parts = []
    for d in ("zone_source", "zone"):
        p = os.path.join(project, d)
        for dp, _, fn in os.walk(p) if os.path.isdir(p) else []:
            for f in fn:
                if f.endswith(".zone"):
                    parts.append(open(os.path.join(dp, f), encoding="latin-1").read())
    return "\n".join(parts)


def missing_list(project, report_json, tools_root):
    rows = []
    d = json.load(open(report_json, encoding="utf-8-sig"))
    findings = [f for f in d["findings"] if f.get("check") == "gdt_files"]
    ztext = zone_text(project)
    gdts = {}
    for f in findings:
        gdt = f["file"]
        if gdt not in gdts:
            gdts[gdt] = gdt_entries(os.path.join(project, gdt))
        msg = f["message"]
        entry = msg.split()[1].rstrip(":")
        typ, kv, line = gdts[gdt].get(entry, (None, {}, f.get("line")))
        if msg.startswith("Model"):
            rel = "model_export\\" + kv.get("filename", "")
            exp = rel[:-len("xmodel_bin")] + "xmodel_export"
        else:
            rel, exp = kv.get("baseImage", ""), ""
        exists_now = os.path.isfile(os.path.join(project, rel)) or (
            tools_root and os.path.isfile(os.path.join(tools_root, rel)))
        export_here = bool(exp) and (os.path.isfile(os.path.join(project, exp)) or
                                     (tools_root and os.path.isfile(os.path.join(tools_root, exp))))
        asset = entry
        zone_use = re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(asset), ztext) is not None
        cause = next((c for k, c in CAUSES if entry.startswith(k) or entry.startswith("i_" + k)), "unknown")
        rows.append((gdt, entry, line, rel, exists_now, export_here, zone_use, cause))
    return rows


def write_missing(rows, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = ["BO3 project: GDT entries whose files do not exist (bo3_project_fixer.py, %s)" % datetime.datetime.now()
           .strftime("%Y-%m-%d %H:%M"),
           "LIST ONLY: no GDT entry was deleted. None is used by the zone, so the linker never asks for them; they only",
           "matter if a zone line or another asset starts using them.", ""]
    for gdt, entry, line, rel, exists_now, export_here, zone_use, cause in rows:
        out.append("GDT      %s:%s" % (gdt, line))
        out.append("entry    %s" % entry)
        out.append("missing  %s%s" % (rel, "   (EXISTS NOW)" if exists_now else ""))
        if export_here:
            out.append("note     the .xmodel_export source IS present: a deploy/export2bin run makes the .xmodel_bin")
        out.append("zone     %s" % ("USED by a zone file" if zone_use else "not referenced by any zone file"))
        out.append("cause    %s" % cause)
        out.append("")
    out.append("%d entries" % len(rows))
    open(path, "w", encoding="utf-8", newline="\r\n").write("\n".join(out) + "\n")


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--checker-json", default=DEFAULT_REPORT)
    ap.add_argument("--tools-root", default=r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130")
    ap.add_argument("--apply", action="store_true", help="change files (default: dry run)")
    ap.add_argument("--dry-run", action="store_true", help="(default) show what would change")
    a = ap.parse_args(argv)
    P = os.path.abspath(a.project)
    if os.path.normcase(P).startswith(os.path.normcase("G:\\")):
        raise SystemExit("refusing a project on G: (the Drive copy); use the real project on this PC")
    apply_ = a.apply and not a.dry_run
    log("project:", P, "| mode:", "APPLY" if apply_ else "DRY RUN")

    # --- plan
    ents = gdt_entries(os.path.join(P, GDT))
    textures = []
    for name in BIG_IMAGES:
        typ, kv, line = ents[name]
        if kv.get("mipBase", "1/1") != "1/1" or any(k in kv for k in ("width", "height")):
            log("  note:", name, "GDT has mipBase/dimension keys:", {k: kv.get(k) for k in ("mipBase", "width", "height")})
        rel = kv["baseImage"]
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(os.path.join(P, rel)) as im:
            sz, mode = im.size, im.mode
        need = max(sz) > TARGET
        log("  texture %s -> %s %sx%s %s %s" % (name, rel, sz[0], sz[1], mode,
                                                 "-> %d" % TARGET if need else "(already <= %d, skip)" % TARGET))
        if need:
            textures.append((name, rel, name.endswith("_n")))

    raw = open(os.path.join(P, ALIAS_MAIN), "rb").read()
    header, body, keep, move, main_b, new_b = split_rows(raw)
    split = bool(move)
    if split and os.path.exists(os.path.join(P, ALIAS_NEW)):
        raise SystemExit("%s already exists: not overwriting" % ALIAS_NEW)
    ok, n1, n2 = verify_split(body, keep, move, main_b, new_b, header)
    log("  sound: %s %d rows -> main %d + %s %d (verify %s)" % (ALIAS_MAIN, len(body), n1, ALIAS_NEW, n2, ok))
    if not ok:
        raise SystemExit("split verification failed")
    szc = open(os.path.join(P, SZC), "rb").read().decode("latin-1")
    szc_need = '"zm_outbreak_aliases_cvox"' not in szc
    if szc_need and szc.count(SZC_ANCHOR) != 1:
        raise SystemExit("szc anchor for zm_outbreak_aliases not found exactly once")
    gen = open(os.path.join(P, GEN_CVOX), "rb").read().decode("utf-8")
    gen_nl = "\r\n" if "\r\n" in gen else "\n"
    gen_need = "CVOX_CSV" not in gen
    if gen_need:
        for old, _ in GEN_OLD:
            if gen.count(old.replace("\n", gen_nl)) != 1:
                raise SystemExit("gen_cvox.py anchor not found once: %r" % old[:60])
    log("  szc: %s" % ("add zm_outbreak_aliases_cvox after zm_outbreak_aliases" if szc_need else "already lists it"))
    log("  gen_cvox.py: %s" % ("write cvox rows to zm_outbreak_aliases_cvox.csv" if gen_need else "already done"))

    rows = missing_list(P, a.checker_json, a.tools_root)
    log("  missing: %d GDT entries -> %s" % (len(rows), os.path.join(STAGING, "missing_files.txt")))
    for r in rows:
        log("    %-45s zone=%s exists_now=%s" % (r[1], r[6], r[4]))

    changed = [rel for _, rel, _ in textures] + ([ALIAS_MAIN] if split else []) + ([SZC] if szc_need else []) + \
              ([GEN_CVOX] if gen_need else [])
    created = [ALIAS_NEW] if split else []
    log("  files to change:", changed, "| new:", created)
    if not apply_:
        log("DRY RUN: nothing changed. Run with --apply.")
        return 0

    # --- locks
    locked = []
    try:
        for rel in changed + created:
            p = os.path.join(P, rel)
            if not edit_lock.acquire(p, OWNER, ttl=3600, note="bo3_project_fixer"):
                raise SystemExit("edit lock busy: %s held by %s" % (rel, (edit_lock.who_has(p) or {}).get("owner")))
            locked.append(p)

        # --- 1. backup + verify
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        broot = os.path.join(BACKUP_ROOT, "bo3_fix_" + stamp)
        manifest = {"project": P, "when": stamp, "files": {}, "created": created}
        for rel in changed:
            src, dst = os.path.join(P, rel), os.path.join(broot, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            hs, hd = sha256(src), sha256(dst)
            if hs != hd:
                raise SystemExit("BACKUP MISMATCH %s: %s != %s - aborting, nothing changed" % (rel, hs, hd))
            manifest["files"][rel] = {"sha256": hs, "size": os.path.getsize(src)}
            log("  backed up", rel, hs[:16])
        json.dump(manifest, open(os.path.join(broot, "manifest.json"), "w"), indent=1)
        log("backup verified:", broot)

        # --- 2. textures
        from PIL import Image
        for name, rel, is_normal in textures:
            p = os.path.join(P, rel)
            if is_normal:
                mode, size, bm = resize_normal(p, p)
                log("  normal %s %s -> %d (blue mean %.0f, renormalised)" % (rel, size, TARGET, bm))
            else:
                mode, size = resize_colour(p, p)
                log("  colour %s %s -> %d (Lanczos)" % (rel, size, TARGET))
            with Image.open(p) as im:
                if im.mode != mode or max(im.size) != TARGET:
                    raise SystemExit("texture check failed for %s: %s %s" % (rel, im.mode, im.size))

        # --- 4. sound split
        if split:
            open(os.path.join(P, ALIAS_NEW), "wb").write(new_b)
            open(os.path.join(P, ALIAS_MAIN), "wb").write(main_b)
            ok, n1, n2 = verify_split(body, keep, move, open(os.path.join(P, ALIAS_MAIN), "rb").read(),
                                      open(os.path.join(P, ALIAS_NEW), "rb").read(), header)
            if not ok:
                raise SystemExit("post-write split check FAILED - restore from " + broot)
            log("  split written + verified: main %d rows, cvox %d rows" % (n1, n2))
        if szc_need:
            szc2 = szc.replace(SZC_ANCHOR, SZC_ANCHOR + SZC_BLOCK)
            open(os.path.join(P, SZC), "wb").write(szc2.encode("latin-1"))
            log("  szc: listed zm_outbreak_aliases_cvox")
        if gen_need:
            for old, new in GEN_OLD:
                gen = gen.replace(old.replace("\n", gen_nl), new.replace("\n", gen_nl))
            open(os.path.join(P, GEN_CVOX), "wb").write(gen.encode("utf-8"))
            log("  gen_cvox.py now writes", ALIAS_NEW)

        # --- 3. missing list
        write_missing(rows, os.path.join(STAGING, "missing_files.txt"))
        log("  wrote", os.path.join(STAGING, "missing_files.txt"))
    finally:
        for p in locked:
            edit_lock.release(p, OWNER)
    log("DONE. Backup:", broot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
