"""kronos_folder_check.py - looks through the Kronos folders (read only) and says what gets in each other's way.

    py -3.12 kronos_folder_check.py [images|audio]

Finds: two different pictures / sounds for the same BO7 name (only one of them can show), more pictures than Kronos loads (4,096),
files of a kind Kronos does not read, broken pictures, files in folders Kronos makes but never reads.
Sound, Voice, Menu and HUD Maker have it as a button ("Check game folders"): open_check(root, "audio").
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo3_asset_port as P  # noqa: E402

CAP = 4096
NOT_READ = ("MapEnts", "Rawfiles", "StringTable", "Scripts")


def enabled_mods(kronos):
    """mods that are not switched off in mods.json (a mod that is not listed is on)"""
    import json
    try:
        with open(os.path.join(kronos, "mods.json"), encoding="utf-8") as fh:
            on = json.load(fh).get("enabled") or {}
    except (OSError, ValueError, AttributeError):
        on = {}
    d = os.path.join(kronos, "mods")
    return [m for m in (sorted(os.listdir(d)) if os.path.isdir(d) else []) if os.path.isdir(os.path.join(d, m)) and on.get(m, True)]


def _files(root):
    for dp, _dn, fs in os.walk(root):
        for f in sorted(fs):
            yield os.path.join(dp, f)


def image_key(root, path):
    return "%016x" % P.xhash(os.path.splitext(os.path.relpath(path, root))[0].replace(os.sep, "/"))


def sound_key(path):
    s = os.path.splitext(os.path.basename(path))[0].lower()
    m = re.fullmatch(r"(?:hash_)?([0-9a-f]{15,16})", s)
    return "%016x" % int(m.group(1), 16) if m else s


def _same(a, b):
    import filecmp
    return filecmp.cmp(a, b, False)


def _png_problem(p):
    with open(p, "rb") as fh:
        h = fh.read(26)
    if len(h) < 26 or h[:8] != b"\x89PNG\r\n\x1a\n":
        return "is not a real PNG"
    w, hh = int.from_bytes(h[16:20], "big"), int.from_bytes(h[20:24], "big")
    return "is %d x %d, the biggest is 8192" % (w, hh) if max(w, hh) > 8192 or not min(w, hh) else ""


def scan(kronos=None, what=("images", "audio")):
    """{"images": n, "audio": n, "problems": [(bad | note, text)]}. Writes nothing."""
    k = kronos or P.KRONOS
    assets, out = os.path.join(k, "Assets"), []
    res = {"images": 0, "audio": 0, "problems": out}

    def short(p):
        return os.path.relpath(p, k)

    def twice(seen, key, p, word):
        if key in seen and not _same(seen[key], p):
            out.append(("bad", "two different %s for the same BO7 name, only one can be used: %s  and  %s" % (word, short(seen[key]), short(p))))
        seen.setdefault(key, p)
    if "images" in what:
        seen = {}
        for root in [os.path.join(assets, "Images")] + [os.path.join(k, "mods", m, "images") for m in enabled_mods(k)]:
            for p in _files(root):
                if not p.lower().endswith(".png"):
                    if os.path.splitext(p)[1].lower() in (".jpg", ".jpeg", ".tga", ".dds", ".bmp", ".webp"):
                        out.append(("bad", "Kronos reads only PNG pictures: " + short(p)))
                    continue
                res["images"] += 1
                bad = _png_problem(p)
                if bad:
                    out.append(("bad", "%s %s" % (short(p), bad)))
                twice(seen, image_key(root, p), p, "pictures")
        if res["images"] > CAP:
            out.append(("bad", "%d pictures, Kronos loads %d: the last %d are missing in the game" % (res["images"], CAP, res["images"] - CAP)))
        elif res["images"] > CAP * 0.9:
            out.append(("note", "%d of %d pictures used, almost full" % (res["images"], CAP)))
    if "audio" in what:
        seen, root = {}, os.path.join(assets, "Audio")
        for p in _files(root):
            e = os.path.splitext(p)[1].lower()
            if e in (".wav", ".mp3", ".flac", ".m4a"):
                out.append(("bad", "Kronos reads only OGG sounds: " + short(p)))
            elif e == ".ogg":
                res["audio"] += 1
                with open(p, "rb") as fh:
                    if fh.read(4) != b"OggS":
                        out.append(("bad", short(p) + " is not a real OGG file"))
                twice(seen, sound_key(p), p, "sounds")
    for f in NOT_READ:
        n = sum(1 for _ in _files(os.path.join(assets, f)))
        if n:
            out.append(("note", "%d files in Assets/%s: Kronos makes this folder but never reads it, they do nothing" % (n, f)))
    return res


def text(res, what=("images", "audio")):
    bad = [t for s, t in res["problems"] if s == "bad"]
    o = []
    if "images" in what:
        o.append("Pictures in the game: %d of %d" % (res["images"], CAP))
    if "audio" in what:
        o.append("Sounds in the game: %d" % res["audio"])
    o += ["", "Nothing gets in each other's way." if not bad else "%d problems:" % len(bad)]
    return "\n".join(o + ["- " + t for t in bad] + ["Note: " + t for s, t in res["problems"] if s == "note"])


def open_check(root, *what):
    """check in the background, then show the result in its own small window"""
    import threading
    import tkinter as tk
    from tkinter import ttk

    def show(t):
        w = tk.Toplevel(root)
        w.title("Check game folders")
        w.geometry("820x420")
        box = tk.Text(w, wrap="word", font=("Segoe UI", 10))
        sb = ttk.Scrollbar(w, command=box.yview)
        box.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        box.pack(fill="both", expand=True)
        box.insert("1.0", t)
        box.configure(state="disabled")

    def work():
        try:
            t = text(scan(what=what), what)
        except Exception as e:  # noqa: BLE001 - shown to the person
            t = "The check did not work: %s" % e
        root.after(0, lambda: show(t))
    threading.Thread(target=work, daemon=True).start()


def main(argv):
    what = tuple(a for a in argv if a in ("images", "audio")) or ("images", "audio")
    if [a for a in argv if a not in ("images", "audio")]:
        print(__doc__)
        return 2
    r = scan(what=what)
    print(text(r, what))
    return 1 if any(s == "bad" for s, _t in r["problems"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
