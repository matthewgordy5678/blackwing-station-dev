"""perk_icon_check.py - perk / ammo / field / slot icon integrity (Blackwing, 2D).

What it checks, against data/research/icons.json (the manifest) and the
mod's images folder (mods/blackwing_menu/images):

  * every manifest perk has its Augments icon (bw_aug_perk_<id>.png, 256x256)
    and its menu badge (bw_perk_<id>.png, 64x64) on disk;
  * sizes: an aug icon that is not 256x256, or a badge that is not 64x64, is
    an ERROR -- except badges whose art is "reused": the badge file IS the
    master art the aug icon was built from (make_augment_icons.py L358-362
    crops it into the emblem), so those stay at full size by design (INFO);
  * every symbol named in the manifest exists in augment_symbols.py
    (a typo there is the silent-sparkles trap: perk_icons.art() and
    make_augment_icons.sym_art() both fall back to "sparkles" without
    failing -- see patches/);
  * no two generated perks share one vector symbol, and no two aug icons
    are byte-identical (two perks you cannot tell apart in the menu);
  * every icon="bw_perk_<id>" named in the supplied Lua files has its badge
    file (the menu builds the rest dynamically: perk.icon = "bw_perk_" ..
    perk.id, blackwing_perks_data_post.lua L233);
  * files in the images folder that no manifest entry and no Lua file names
    (orphans -- e.g. bw_perk_glow.png, unreferenced anywhere in the menu Lua).

  py -3.12 perk_icon_check.py check --images <dir> --manifest <icons.json>
                                     [--lua <file.lua> ...] [--tools <tools dir>]
  py -3.12 perk_icon_check.py fix-badges --images <dir> --manifest <icons.json>
                                     [--apply]   (dry run unless --apply)

fix-badges only touches GENERATED badges at the wrong size, and only by
downscaling the badge file itself to 64x64 (the badge is its own art, NOT a
downscale of the aug icon -- the two differ for the same perk, e.g.
Afterlife's badge is a dark tile with a white ghost while its aug icon is a
light disc). Reused-source badges are never touched: shrinking the master
would degrade the next aug-icon regeneration. A .bak copy is kept next to
each rewritten file. Needs Pillow.

Exit code: 0 = no ERRORs (warnings/INFO allowed), 1 = an ERROR, 2 = usage.
No game, no models, no loader work: 2D pictures only, offline.
"""

import hashlib
import json
import os
import re
import struct
import sys

AUG_SIZE = (256, 256)
BADGE_SIZE = (64, 64)
ICON_RE = re.compile(r"""icon\s*=\s*"([^"]+)\"""")
DYNAMIC_ICON_RE = re.compile(r"""perk\.icon\s*=\s*"bw_perk_"\s*\.\.\s*perk\.id""")


def png_size(path):
    """(w, h) from the IHDR chunk, or None when the file is not a PNG."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(33)
    except OSError:
        return None
    if len(head) < 24 or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_symbols(tools_dir):
    """set of vector symbol names, or None when augment_symbols cannot be
    imported (the symbol check is then skipped, and says so)."""
    if not tools_dir:
        return None
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        import augment_symbols  # noqa: PLC0415
        return set(augment_symbols.NAMES)
    except Exception:  # noqa: BLE001
        return None


def check(images_dir, manifest, lua_files=(), tools_dir=None):
    """-> {"findings": [(level, code, item, text)], "counts": {...}}"""
    findings = []

    def add(level, code, item, text):
        findings.append((level, code, item, text))

    man = manifest
    detail = man.get("detail", {})
    perks = man.get("perk", {})
    names = load_symbols(tools_dir)
    if tools_dir and names is None:
        add("WARN", "symbols_unchecked", "augment_symbols",
            "could not import augment_symbols from %s: symbol names not verified" % tools_dir)

    # --- symbols named in the manifest must exist (the sparkles trap)
    if names is not None:
        for stem, d in sorted(detail.items()):
            sym = d.get("symbol")
            if not sym:
                continue
            for part in sym.split("+"):
                if part not in names:
                    add("ERROR", "unknown_symbol", d.get("id", stem),
                        "symbol %r is not in augment_symbols (perk_icons would silently draw 'sparkles')" % part)
    # --- same vector symbol on two generated icons of the SAME kind (a perk
    # and a research slot may share a symbol on purpose; two perks may not --
    # the manifest has no colour, so same symbol + same kind = same picture)
    by_symbol = {}
    for stem, d in sorted(detail.items()):
        if d.get("art") == "generated" and d.get("symbol"):
            by_symbol.setdefault((d.get("kind"), d["symbol"]), []).append(d.get("id", stem))
    for (kind, sym), ids in sorted(by_symbol.items(), key=lambda kv: str(kv[0])):
        if len(ids) > 1:
            add("WARN", "symbol_reused", sym,
                "vector symbol %r on %d %s icons (%s); check the colours differ"
                % (sym, len(ids), kind, ", ".join(ids)))

    files = set(os.listdir(images_dir)) if os.path.isdir(images_dir) else set()
    if not os.path.isdir(images_dir):
        add("ERROR", "images_dir_missing", images_dir, "images folder does not exist")
        return {"findings": findings, "counts": {}}

    def _check_file(stem, want_size, kind, item, art=None):
        p = os.path.join(images_dir, stem + ".png")
        if stem + ".png" not in files:
            add("ERROR", kind + "_missing", item, "%s.png is not in the images folder" % stem)
            return None
        sz = png_size(p)
        if sz is None:
            add("ERROR", kind + "_not_png", item, "%s.png is not a PNG" % stem)
            return None
        if sz != want_size:
            if kind == "badge" and art == "reused":
                add("INFO", "badge_reused_source", item,
                    "badge is %dx%d: it is the master art the aug icon was built from, kept at full size by design"
                    % sz)
            else:
                add("ERROR", kind + "_wrong_size", item,
                    "%s.png is %dx%d (want %dx%d)" % (stem, sz[0], sz[1], want_size[0], want_size[1]))
        return p

    aug_hashes = {}
    for pid, stem in sorted(perks.items()):
        d = detail.get(stem, {})
        p = _check_file(stem, AUG_SIZE, "aug", pid, d.get("art"))
        _check_file("bw_perk_" + pid, BADGE_SIZE, "badge", pid, d.get("art"))
        if p:
            h = sha256_file(p)
            if h in aug_hashes:
                add("ERROR", "duplicate_file", pid,
                    "aug icon is byte-identical to %s: two perks with the same picture" % aug_hashes[h])
            else:
                aug_hashes[h] = pid
    for kind in ("ammo", "field"):
        for iid, stem in sorted(man.get(kind, {}).items()):
            _check_file(stem, AUG_SIZE, kind, iid, detail.get(stem, {}).get("art"))
    for key, stem in sorted(man.get("slot", {}).items()):
        _check_file(stem, AUG_SIZE, "slot", key, detail.get(stem, {}).get("art"))

    # --- Lua references
    lua_refs = set()
    dynamic = False
    for lf in lua_files:
        try:
            text = open(lf, encoding="utf-8", errors="replace").read()
        except OSError as e:
            add("WARN", "lua_unreadable", lf, str(e))
            continue
        lua_refs |= set(ICON_RE.findall(text))
        if DYNAMIC_ICON_RE.search(text):
            dynamic = True
    for ref in sorted(lua_refs):
        if ref == "bw_perk_":
            continue  # the dynamic prefix in perk.icon = "bw_perk_" .. perk.id, not a file
        if ref.startswith("bw_perk_") and ref + ".png" not in files:
            add("ERROR", "lua_icon_missing", ref,
                "Lua names %s but %s.png is not in the images folder" % (ref, ref))
    if dynamic:
        add("INFO", "lua_dynamic_icons", "blackwing_perks_data_post.lua",
            "menu builds perk icons dynamically (bw_perk_ .. id); the file checks above cover them")

    # --- orphans: picture files nothing names
    known = {stem + ".png" for stem in
             list(perks.values()) + ["bw_perk_" + p for p in perks]
             + list(man.get("ammo", {}).values()) + list(man.get("field", {}).values())
             + list(man.get("slot", {}).values())}
    known |= {r + ".png" for r in lua_refs}
    for f in sorted(files):
        if not f.endswith(".png"):
            continue  # backups (.bak) and other side files are not pictures
        if (f.startswith("bw_aug_perk_") or f.startswith("bw_perk_")) and f not in known:
            add("WARN", "orphan_file", f,
                "%s is in the images folder but no manifest entry or Lua file names it" % f)

    counts = {"perks": len(perks), "ammo": len(man.get("ammo", {})),
              "field": len(man.get("field", {})), "slot": len(man.get("slot", {})),
              "errors": sum(1 for l, _c, _i, _t in findings if l == "ERROR"),
              "warnings": sum(1 for l, _c, _i, _t in findings if l == "WARN")}
    if "counts" in man and man["counts"].get("perk") != len(perks):
        add("ERROR", "manifest_count", "icons.json",
            "counts.perk is %s but the perk map has %d entries"
            % (man["counts"].get("perk"), len(perks)))
        counts["errors"] += 1
    return {"findings": findings, "counts": counts}


def fix_badges(images_dir, manifest, apply=False):
    """Downscale GENERATED badges at the wrong size to 64x64 (the badge file
    itself, never the aug icon, never a reused-source badge). -> [(path, before, after)]"""
    from PIL import Image  # noqa: PLC0415
    detail = manifest.get("detail", {})
    done = []
    for pid in sorted(manifest.get("perk", {})):
        stem = "bw_perk_" + pid
        d = detail.get("bw_aug_perk_" + pid, {})
        if d.get("art") == "reused":
            continue
        p = os.path.join(images_dir, stem + ".png")
        if not os.path.isfile(p):
            continue
        sz = png_size(p)
        if sz is None or sz == BADGE_SIZE:
            continue
        if not apply:
            done.append((p, sz, BADGE_SIZE))
            continue
        with Image.open(p) as im:
            small = im.convert("RGBA").resize(BADGE_SIZE, Image.LANCZOS)
        bak = p + ".bak"
        if not os.path.isfile(bak):
            with open(p, "rb") as fh, open(bak, "wb") as out:
                out.write(fh.read())
        small.save(p, optimize=True)
        done.append((p, sz, BADGE_SIZE))
    return done


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="perk icon integrity checker (see module docstring)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--images", required=True)
    c.add_argument("--manifest", required=True)
    c.add_argument("--lua", action="append", default=[])
    c.add_argument("--tools", default=None)
    c.add_argument("--json", default=None)
    f = sub.add_parser("fix-badges")
    f.add_argument("--images", required=True)
    f.add_argument("--manifest", required=True)
    f.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    with open(a.manifest, encoding="utf-8") as fh:
        man = json.load(fh)
    if a.cmd == "fix-badges":
        done = fix_badges(a.images, man, apply=a.apply)
        for p, before, after in done:
            print("%s %s: %dx%d -> %dx%d%s" % ("fixed" if a.apply else "would fix", p,
                                               before[0], before[1], after[0], after[1],
                                               " (backup %s.bak)" % p if a.apply else ""))
        print("%d badge(s)%s" % (len(done), "" if a.apply else " (dry run: pass --apply to write)"))
        return 0
    rep = check(a.images, man, a.lua, a.tools)
    for level, code, item, text in rep["findings"]:
        print("%-5s %-20s %-28s %s" % (level, code, item, text))
    print("counts: %(perks)d perks, %(ammo)d ammo, %(field)d field, %(slot)d slot icons; "
          "%(errors)d errors, %(warnings)d warnings" % rep["counts"])
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"findings": [list(x) for x in rep["findings"]], "counts": rep["counts"]},
                      fh, indent=1)
    return 0 if rep["counts"]["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
