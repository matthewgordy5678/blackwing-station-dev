"""Blackwing Perk Maker: icon jobs (main pc helper PERK MAKER, 11-29). Needs Pillow -> run with py -3.12.
Uses the SAME drawing code as tools\\make_augment_icons.py (emblem) and tools\\augment_symbols.py (our own vector symbols,
no font, no emoji, nothing downloaded).

    py -3.12 perk_icons.py symbols                         print the symbol names (JSON)
    py -3.12 perk_icons.py thumbs <dir> [size]             one small picture per symbol into <dir> (for the picker)
    py -3.12 perk_icons.py preview <symbol> <rrggbb> <out.png> [perk|slot]
    py -3.12 perk_icons.py perk <id> <idx> <name> <symbol> <rrggbb> <aug_dir> [--badge <badge_dir>] [--manifest icons.json]
                                                           the 256 x 256 Augments icon bw_aug_perk_<id>.png (+ the 64 x 64 menu
                                                           badge bw_perk_<id>.png) and the icons.json rows for it
    py -3.12 perk_icons.py slot <symbol> <rrggbb> <aug_dir> [--manifest icons.json]
                                                           a research-slot picture bw_aug_slotsym_<symbol>_<rrggbb>.png
    py -3.12 perk_icons.py remove <id> <idx> <aug_dir> [--badge <badge_dir>] [--manifest icons.json]
    py -3.12 perk_icons.py item ammo|field <id> <n> <name> <symbol> <rrggbb> <aug_dir> [--manifest icons.json]
                                                           bw_aug_ammo_<id>.png / bw_aug_field_<id>.png + icons.json rows
    py -3.12 perk_icons.py remove_item ammo|field <id> <n> <aug_dir> [--manifest icons.json]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image  # noqa: E402
import augment_symbols  # noqa: E402
import make_augment_icons as mai  # noqa: E402
import perks_gen as G  # noqa: E402


def rgb(hexs):
    v = int(hexs, 16)
    return ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def art(symbol, mono=False):
    """The vector art for a symbol. Raises on an unknown name: the old code
    silently drew "sparkles" instead, so a typo shipped the wrong icon with
    no error (12-01 perk_icon_check)."""
    a = augment_symbols.render(symbol, mono)
    if a is None:
        raise ValueError("no vector symbol named %r (refused: would have silently used 'sparkles')" % symbol)
    return a


def perk_icon(symbol, hexs):
    return mai.emblem(rgb(hexs), art(symbol), "perk")


def slot_icon(symbol, hexs):
    return mai.emblem(rgb(hexs), art(symbol, mono=True), "slot", art_side=210, flat=True)


def load_man(path):
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def save_man(man, path):
    if not path or man is None:
        return
    det = man.get("detail", {}).values()
    if "counts" in man:
        man["counts"].update({"perk": len(man.get("perk", {})), "slot": len(man.get("slot", {})),
                              "ammo": len(man.get("ammo", {})), "field": len(man.get("field", {})),
                              "reused_art": sum(1 for v in det if v.get("art") == "reused"),
                              "generated": sum(1 for v in det if v.get("art") == "generated"),
                              "original_vector": sum(1 for v in det if v.get("source") == "original_vector")})
    raw = open(path, "rb").read() if os.path.isfile(path) else b""
    nl = "\r\n" if b"\r\n" in raw else "\n"
    txt = json.dumps(man, indent=1, ensure_ascii=True).replace("\n", nl)
    with open(path, "wb") as fh:
        fh.write(txt.encode("utf-8"))


def note_added(path, files):
    """icons_added_files.txt next to the manifest: the uninstall list"""
    if not path:
        return
    lst = os.path.join(os.path.dirname(path), "icons_added_files.txt")
    have = set()
    if os.path.isfile(lst):
        with open(lst, encoding="utf-8") as fh:
            have = {ln.strip() for ln in fh if ln.strip()}
    new = [f for f in files if f not in have and os.path.basename(f).startswith("bw_aug_")]
    if new:
        with open(lst, "a", encoding="utf-8") as fh:
            fh.write("\n".join(new) + "\n")


def opt(args, name):
    return args[args.index(name) + 1] if name in args else None


def main(a):
    if not a:
        print(__doc__)
        return 2
    cmd = a[0]
    if cmd == "symbols":
        print(json.dumps(list(augment_symbols.NAMES)))
        return 0
    if cmd == "thumbs":
        out = a[1]
        size = int(a[2]) if len(a) > 2 else 48
        os.makedirs(out, exist_ok=True)
        n = 0
        for name in augment_symbols.NAMES:
            p = os.path.join(out, name + ".png")
            if os.path.isfile(p):
                continue
            im = art(name)
            k = (size - 4) / max(im.size)
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            bg = Image.new("RGBA", (size, size), (34, 38, 48, 255))
            bg.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
            bg.save(p)
            n += 1
        print("thumbs: %d new in %s" % (n, out))
        return 0
    if cmd == "preview":
        symbol, hexs, out = a[1], a[2], a[3]
        kind = a[4] if len(a) > 4 else "perk"
        if kind == "slot":
            im = slot_icon(symbol, hexs)
        elif kind in ("ammo", "field"):
            im = mai.emblem(rgb(hexs), art(symbol), kind, art_side=250)
        else:
            im = perk_icon(symbol, hexs)
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        im.save(out)
        print("preview", out)
        return 0
    if cmd == "perk":
        pid, idx, name, symbol, hexs, aug_dir = a[1], a[2], a[3], a[4], a[5], a[6]
        badge, man_path = opt(a, "--badge"), opt(a, "--manifest")
        os.makedirs(aug_dir, exist_ok=True)
        stem = "bw_aug_perk_" + pid
        im = perk_icon(symbol, hexs)
        p = os.path.join(aug_dir, stem + ".png")
        im.save(p, optimize=True)
        made = [p]
        if badge:
            os.makedirs(badge, exist_ok=True)
            bp = os.path.join(badge, "bw_perk_%s.png" % pid)
            im.resize((64, 64), Image.LANCZOS).save(bp, optimize=True)
            made.append(bp)
        man = load_man(man_path)
        if man is not None:
            man.setdefault("perk", {})[pid] = stem
            man.setdefault("perk_by_idx", {})[str(idx)] = stem
            man.setdefault("detail", {})[stem] = {"kind": "perk", "id": pid, "name": name, "art": "generated",
                                                 "source": "original_vector", "symbol": symbol, "colour": hexs,
                                                 "made_by": "perk_maker"}
            save_man(man, man_path)
            note_added(man_path, [os.path.join(G.AUG_IMAGES, stem + ".png")])
        print("icon", " ".join(made))
        return 0
    if cmd == "item":
        kind, iid, n, name, symbol, hexs, aug_dir = a[1], a[2], a[3], a[4], a[5], a[6].lower(), a[7]
        man_path = opt(a, "--manifest")
        os.makedirs(aug_dir, exist_ok=True)
        stem = "bw_aug_%s_%s" % (kind, iid)
        im = mai.emblem(rgb(hexs), art(symbol), kind, art_side=250)
        im.save(os.path.join(aug_dir, stem + ".png"), optimize=True)
        man = load_man(man_path)
        if man is not None:
            man.setdefault(kind, {})[iid] = stem
            man.setdefault(kind + "_by_n", {})[str(n)] = stem
            old = man.setdefault("detail", {}).get(stem, {})
            man["detail"][stem] = {"kind": kind, "id": iid, "n": int(n), "name": name, "art": "generated", "source": "original_vector",
                                   "symbol": symbol, "colour": hexs}
            if old.get("replaces"):
                man["detail"][stem]["replaces"] = old["replaces"]
            if not old:
                man["detail"][stem]["made_by"] = "perk_maker"
            save_man(man, man_path)
            note_added(man_path, [os.path.join(G.AUG_IMAGES, stem + ".png")])
        print("icon", stem)
        return 0
    if cmd == "remove_item":
        kind, iid, n, aug_dir = a[1], a[2], a[3], a[4]
        man_path = opt(a, "--manifest")
        stem = "bw_aug_%s_%s" % (kind, iid)
        p = os.path.join(aug_dir, stem + ".png")
        if os.path.isfile(p):
            os.remove(p)
        man = load_man(man_path)
        if man is not None:
            man.get(kind, {}).pop(iid, None)
            if man.get(kind + "_by_n", {}).get(str(n)) == stem:
                man[kind + "_by_n"].pop(str(n), None)
            man.get("detail", {}).pop(stem, None)
            save_man(man, man_path)
            lst = os.path.join(os.path.dirname(man_path), "icons_added_files.txt")
            if os.path.isfile(lst):
                raw = open(lst, "rb").read().decode("utf-8")
                keep = [ln for ln in raw.splitlines(True) if os.path.basename(ln.strip()) != stem + ".png"]
                with open(lst, "wb") as fh:
                    fh.write("".join(keep).encode("utf-8"))
        print("removed", stem)
        return 0
    if cmd == "slot":
        symbol, hexs, aug_dir = a[1], a[2].lower(), a[3]
        man_path = opt(a, "--manifest")
        stem = "bw_aug_slotsym_%s_%s" % (symbol.replace("+", "_"), hexs)
        os.makedirs(aug_dir, exist_ok=True)
        p = os.path.join(aug_dir, stem + ".png")
        if not os.path.isfile(p):
            slot_icon(symbol, hexs).save(p, optimize=True)
        man = load_man(man_path)
        if man is not None:
            man.setdefault("detail", {})[stem] = {"kind": "slot_pick", "id": stem, "art": "generated", "source": "original_vector",
                                                 "symbol": symbol, "colour": hexs, "made_by": "perk_maker"}
            save_man(man, man_path)
            note_added(man_path, [os.path.join(G.AUG_IMAGES, stem + ".png")])
        print("slot", stem)
        return 0
    if cmd == "remove":
        pid, idx, aug_dir = a[1], a[2], a[3]
        badge, man_path = opt(a, "--badge"), opt(a, "--manifest")
        stem = "bw_aug_perk_" + pid
        gone = []
        for p in [os.path.join(aug_dir, stem + ".png")] + ([os.path.join(badge, "bw_perk_%s.png" % pid)] if badge else []):
            if os.path.isfile(p):
                os.remove(p)
                gone.append(p)
        man = load_man(man_path)
        if man is not None:
            man.get("perk", {}).pop(pid, None)
            if man.get("perk_by_idx", {}).get(str(idx)) == stem:
                man["perk_by_idx"].pop(str(idx), None)
            man.get("detail", {}).pop(stem, None)
            save_man(man, man_path)
            lst = os.path.join(os.path.dirname(man_path), "icons_added_files.txt")
            if os.path.isfile(lst):
                raw = open(lst, "rb").read().decode("utf-8")
                keep = [ln for ln in raw.splitlines(True) if os.path.basename(ln.strip()) != stem + ".png"]
                with open(lst, "wb") as fh:
                    fh.write("".join(keep).encode("utf-8"))
        print("removed", " ".join(gone) or "(nothing)")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
