r"""asset_hub_oldcod.py - Asset Import Hub: the 'Older CoD' source (12-01).

NO extractor, NO ripper, nothing bypassed. Two read-only inputs:

1) the OFFICIAL Mod Tools 'raw' folders that ship assets for modders:
     WaW  <game>\raw\xmodel, raw\xmodelparts, raw\xmodelsurfs, raw\images, raw\sound, raw\materials
     BO1  <game>\raw\xmodel, raw\images, raw\sound, raw\materials
     BO3  <game>\share\raw\..., <game>\model_export\, <game>\texture_assets\, <game>\sound_assets\
   -> an index of names by game and kind (model / texture / sound), licence tag 'mod-tools-raw' = use in mods for
      THAT game; using one in another game is local-only (publish_safety blocks the files, never the names).
   Install paths are found read-only (Steam library folders); a missing game shows 'not installed'.
2) exports the owner ALREADY made with Greyhound / Wraith / Cordycep-style tools, from a folder he picks
   (external_tools.greyhound_exports lists Greyhound's folder) -> asset_hub_core import with licence
   'game-asset-local-only'.

Index: data\asset_hub_oldcod_index.json (names + relative paths + sizes only; no asset bytes are copied).
CLI:  py -3.12 tools\asset_hub_oldcod.py installs | index [--game bo3] | search <text> [--game waw] [--kind model]
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

INDEX_FILE = os.path.join(ROOT, "data", "asset_hub_oldcod_index.json")
GAMES = {
    "waw": {"title": "Call of Duty: World at War", "steam_dir": "Call of Duty World at War", "appid": 10090},
    "bo1": {"title": "Call of Duty: Black Ops", "steam_dir": "Call of Duty Black Ops", "appid": 42700},
    "bo3": {"title": "Call of Duty: Black Ops III", "steam_dir": "Call of Duty Black Ops III", "appid": 311210,
            "alt_dirs": ["Call of Duty Black Ops III 455130"]},   # the BO3 Mod Tools (app 455130) can sit apart
    "cod4": {"title": "Call of Duty 4: Modern Warfare", "steam_dir": "Call of Duty 4", "appid": 7940,
             "alt_dirs": ["Call of Duty 4 Modern Warfare"]},
    "cod2": {"title": "Call of Duty 2", "steam_dir": "Call of Duty 2", "appid": 2630},
}
LICENCE_TAG = "mod-tools-raw"
LICENCE_TEXT = "mod-tools raw (use in mods for that game; cross-game = local-only)"
# (folder relative to the game root, kind, file filter or None = every file / extension-less xmodel)
RAW_LAYOUT = {
    "waw": [(r"raw\xmodel", "model", None), (r"raw\images", "texture", None), (r"raw\sound", "sound", None),
            (r"raw\materials", "material", None)],
    "bo1": [(r"raw\xmodel", "model", None), (r"raw\images", "texture", None), (r"raw\sound", "sound", None),
            (r"raw\materials", "material", None)],
    "cod4": [(r"raw\xmodel", "model", None), (r"raw\images", "texture", None), (r"raw\sound", "sound", None),
             (r"raw\materials", "material", None)],
    "cod2": [(r"raw\xmodel", "model", None), (r"raw\images", "texture", None), (r"raw\sound", "sound", None),
             (r"raw\materials", "material", None)],
    "bo3": [(r"model_export", "model", (".xmodel_bin", ".xmodel_export", ".fbx", ".obj")),
            (r"share\raw\xmodel", "model", None),
            (r"texture_assets", "texture", (".tif", ".tiff", ".png", ".tga", ".dds", ".exr")),
            (r"share\raw\images", "texture", None),
            (r"sound_assets", "sound", (".wav", ".flac")), (r"share\raw\sound", "sound", None)],
}
MAX_PER_FOLDER = 200000


def steam_libraries():
    """Steam library 'common' folders from libraryfolders.vdf (read only) + the usual spots."""
    libs = []
    for steam in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
        vdf = os.path.join(steam, "steamapps", "libraryfolders.vdf")
        libs.append(os.path.join(steam, "steamapps", "common"))
        try:
            txt = open(vdf, encoding="utf-8", errors="replace").read()
            for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
                libs.append(os.path.join(m.group(1).replace("\\\\", "\\"), "steamapps", "common"))
        except OSError:
            pass
    try:
        import oldcod_target as OT          # the WaW / BO1 agent's list (same idea, extra drives)
        libs += list(OT.STEAM_LIBS)
    except Exception:  # noqa: BLE001
        pass
    out, seen = [], set()
    for lib in libs:
        k = os.path.normcase(os.path.normpath(lib))
        if k not in seen:
            seen.add(k)
            out.append(lib)
    return out


def installs():
    """-> {game: {"installed": bool, "root", "raw_folders": {rel: exists}, "status"}}"""
    libs = steam_libraries()
    res = {}
    for g, info in GAMES.items():
        root, best = None, -1
        cands = [os.path.join(lib, d) for lib in libs for d in [info["steam_dir"]] + info.get("alt_dirs", [])]
        for p in cands:            # a library can hold a stub folder (e.g. only 'players'): pick the fullest one
            if not os.path.isdir(p):
                continue
            score = sum(os.path.isdir(os.path.join(p, rel)) for rel, _k, _f in RAW_LAYOUT[g]) * 10 + \
                sum(1 for f in os.listdir(p) if f.lower().endswith(".exe"))
            if score > best:
                root, best = p, score
        row = {"title": info["title"], "installed": bool(root), "root": root, "raw_folders": {}}
        if root:
            for rel, _k, _f in RAW_LAYOUT[g]:
                row["raw_folders"][rel] = os.path.isdir(os.path.join(root, rel))
            have = [r for r, ok in row["raw_folders"].items() if ok]
            row["status"] = ("installed, Mod Tools raw folders: %s" % ", ".join(have)) if have else \
                "installed, but no Mod Tools raw folders (install the Mod Tools from Steam > Tools)"
        else:
            row["status"] = "not installed"
        res[g] = row
    return res


def _asset_name(fn, kind):
    base = os.path.basename(fn)
    for ext in (".xmodel_bin", ".xmodel_export"):
        if base.lower().endswith(ext):
            return base[:-len(ext)]
    return os.path.splitext(base)[0] if kind != "model" or "." in base else base


def index_game(game, root):
    rows = []
    for rel, kind, exts in RAW_LAYOUT[game]:
        top = os.path.join(root, rel)
        if not os.path.isdir(top):
            continue
        n = 0
        for dp, _dns, fns in os.walk(top):
            for fn in fns:
                if exts and not fn.lower().endswith(exts):
                    continue
                p = os.path.join(dp, fn)
                try:
                    size = os.path.getsize(p)
                except OSError:
                    continue
                rows.append({"name": _asset_name(fn, kind), "kind": kind, "game": game,
                             "rel": os.path.relpath(p, root), "bytes": size, "licence": LICENCE_TAG})
                n += 1
                if n >= MAX_PER_FOLDER:
                    break
            if n >= MAX_PER_FOLDER:
                break
    return rows


def build_index(games=None, index_file=None, roots=None):
    """roots: {game: folder} override (tests). Games that are not installed keep 'not installed'."""
    inst = installs()
    d = {"_about": "Older CoD Mod Tools raw assets by game (names + paths only, no bytes). Licence: " + LICENCE_TEXT,
         "licence": LICENCE_TAG, "games": {}, "rows": []}
    for g in (games or list(GAMES)):
        root = (roots or {}).get(g) or inst[g]["root"]
        if not root:
            d["games"][g] = {"status": "not installed", "root": None, "count": 0}
            continue
        rows = index_game(g, root)
        d["games"][g] = {"status": inst[g]["status"] if not (roots or {}).get(g) else "folder given", "root": root,
                         "count": len(rows)}
        d["rows"] += rows
    p = index_file or INDEX_FILE
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=0)
    return d


def load_index(index_file=None):
    try:
        return json.load(open(index_file or INDEX_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return {"games": {}, "rows": []}


def search(text="", game=None, kind=None, limit=500, index=None):
    d = index or load_index()
    words = [w for w in (text or "").lower().split() if w]
    out = []
    for r in d.get("rows", []):
        if game and r["game"] != game:
            continue
        if kind and r["kind"] != kind:
            continue
        if all(w in r["name"].lower() for w in words):
            out.append(r)
            if len(out) >= limit:
                break
    return out


def usable_in(row, target):
    """'ok' when the raw asset belongs to the target game, else 'local-only (cross-game)'."""
    return "ok" if row.get("game") == target else "local-only (cross-game)"


def greyhound_folders():
    """Greyhound export folders the owner already has (external_tools; read only)."""
    try:
        import external_tools as XT
        return XT.greyhound_exports()
    except Exception:  # noqa: BLE001
        return []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("installs")
    i = sub.add_parser("index")
    i.add_argument("--game", choices=list(GAMES))
    s = sub.add_parser("search")
    s.add_argument("text", nargs="?", default="")
    s.add_argument("--game", choices=list(GAMES))
    s.add_argument("--kind", choices=["model", "texture", "sound", "material"])
    a = ap.parse_args(argv)
    if a.cmd == "installs":
        for g, r in installs().items():
            print("%-4s %-30s %s" % (g, r["title"], r["status"]))
    elif a.cmd == "index":
        d = build_index([a.game] if a.game else None)
        for g, r in d["games"].items():
            print("%-4s %-60s %d" % (g, r["status"], r["count"]))
    else:
        for r in search(a.text, a.game, a.kind, 200):
            print("%-4s %-8s %s" % (r["game"], r["kind"], r["name"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
