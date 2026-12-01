r"""external_tools.py - find third-party tools on this PC and use them as OUTSIDE programs (12-01).

We never copy, import or bundle their code (Greyhound is GPL-3.0). We only find the program, read its version /
settings / export folders, and start its GUI when a human asked for it. See docs\EXTERNAL_TOOLS.md.

PRIVATE USE: game art exported with these tools (Greyhound, Cordycep, Aperion output) is for private use on the
owner's PC only. It is never published; tools\publish_safety.py BLOCKs greyhound / cordycep folders and .cast /
.semodel / .xmodel_bin / .obj / .dds ... files.

Tools: greyhound, acts, cordycep, aperion, blender, bo3_modtools.
"verified" comes ONLY from data\external_tools.json, set by a human or the main-PC Claude, never by this module.
Nothing here runs a tool to detect it: versions are read from the exe's version resource / folder name.
Aperion is never executed by this module (not verified on this PC yet).

API:
    status() -> {tool: {found, path, version, verified, note, ...}}
    open_greyhound() -> (ok, message)            starts the Greyhound GUI only (user-driven); needs verified
    greyhound_exports(root=None) -> [{folder, game, models, images, anims, model_files}]
    import_greyhound_export(folder, map_key) -> summary dict; writes data\prop_match\greyhound_catalog_<key>.json
        (rows like prop_match's bo7/bo3 catalogs, described with prop_match.describe/read_cast/read_obj) and adds
        the folder to data\external_tools\model_viewer_folders.json
    bo3_port_plan(project) -> {project, steps: [{n, step, ready, detail, command}], ready_count}

CLI:
    py -3.12 tools\external_tools.py status
    py -3.12 tools\external_tools.py plan data\maps\imp_harvest_lf_v2.json
    py -3.12 tools\external_tools.py exports [--root DIR]
    py -3.12 tools\external_tools.py import <export folder> <map_key>
    py -3.12 tools\external_tools.py open-greyhound
"""
import argparse
import ctypes
import datetime
import glob
import json
import os
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE) if HERE not in sys.path else None
try:
    import bw_paths
except ImportError:  # pragma: no cover
    bw_paths = None

CONFIG_FILE = os.path.join(REPO, "data", "external_tools.json")
STATE_DIR = os.path.join(REPO, "data", "external_tools")
MV_FOLDERS = os.path.join(STATE_DIR, "model_viewer_folders.json")
CATALOG_DIR = os.path.join(REPO, "data", "prop_match")
MAPS_DIR = os.path.join(REPO, "data", "maps")
DESKTOP = os.path.join(os.path.expanduser("~"), "Desktop")
TOOLS = ("greyhound", "acts", "cordycep", "aperion", "blender", "bo3_modtools")
DEFAULT_APERION = r"D:\tools_downloads\aperion"
LICENCES = {
    "greyhound": "GPL-3.0 (Scobalula/Greyhound) - run as an outside program only, no code copied",
    "acts": "Atian COD Tools (Kronos tools folder) - outside program",
    "cordycep": "Cordycep (Scobalula) - outside program, own licence",
    "aperion": "Aperion - outside program, licence to be checked when installed",
    "blender": "GPL (Blender Foundation) - outside program",
    "bo3_modtools": "Black Ops III Mod Tools (Activision/Treyarch EULA) - detect only",
}
IS_WIN = os.name == "nt"


# ------------------------------------------------------------------------------------------------ config
def load_config(path=None):
    """data\\external_tools.json: {"paths": {tool: path}, "verified": {tool: bool}}. Missing = all unverified."""
    try:
        with open(path or CONFIG_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {}
    d.setdefault("paths", {})
    d.setdefault("verified", {})
    return d


def _setting(key):
    """a path from data\\external_tools.json paths, else bw_paths settings (Settings > Paths), else ''"""
    v = load_config()["paths"].get(key)
    if v:
        return v
    if bw_paths:
        try:
            return bw_paths.get(key) or ""
        except Exception:  # noqa: BLE001
            return ""
    return ""


def verified(tool, cfg=None):
    return bool((cfg or load_config())["verified"].get(tool) is True)


# ------------------------------------------------------------------------------------------------ helpers
def lnk_target(path):
    """target path of a Windows .lnk (Shell Link LinkInfo LocalBasePath); '' when unreadable. Pure Python, no COM."""
    try:
        b = open(path, "rb").read()
    except OSError:
        return ""
    if len(b) < 0x4C or struct.unpack_from("<I", b, 0)[0] != 0x4C:
        return ""
    flags = struct.unpack_from("<I", b, 0x14)[0]
    off = 0x4C
    if flags & 0x1:  # HasLinkTargetIDList
        off += 2 + struct.unpack_from("<H", b, off)[0]
    if not flags & 0x2:  # HasLinkInfo
        return ""
    li = off
    try:
        hsize = struct.unpack_from("<I", b, li + 4)[0]
        lflags = struct.unpack_from("<I", b, li + 8)[0]
        if not lflags & 0x1:  # VolumeIDAndLocalBasePath
            return ""
        if hsize >= 0x24:
            uoff = struct.unpack_from("<I", b, li + 28)[0]
            if uoff:
                end = b.index(b"\x00\x00", li + uoff)
                while (end - (li + uoff)) % 2:
                    end = b.index(b"\x00\x00", end + 1)
                return b[li + uoff:end].decode("utf-16-le", "replace")
        aoff = struct.unpack_from("<I", b, li + 16)[0]
        end = b.index(b"\x00", li + aoff)
        return b[li + aoff:end].decode("mbcs" if IS_WIN else "latin-1", "replace")
    except (ValueError, struct.error):
        return ""


def file_version(path):
    """'1.2.3.4' from the exe's version resource (nothing is run), or ''"""
    if not IS_WIN or not os.path.isfile(path):
        return ""
    try:
        ver = ctypes.WinDLL("version")
        size = ver.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, buf):
            return ""
        p = ctypes.c_void_p()
        n = ctypes.c_uint()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(n)) or not n.value:
            return ""
        raw = ctypes.string_at(p.value, n.value)
        ms, ls = struct.unpack_from("<II", raw, 8)
        return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except (OSError, AttributeError, struct.error):
        return ""


def _file_info(path):
    try:
        st = os.stat(path)
        return "%d bytes, %s" % (st.st_size, datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"))
    except OSError:
        return ""


def _first_file(cands):
    for c in cands:
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return ""


def _exe_in(folder, names):
    if not folder or not os.path.isdir(folder):
        return ""
    for n in names:
        for f in glob.glob(os.path.join(folder, n)) + glob.glob(os.path.join(folder, "*", n)):
            if os.path.isfile(f):
                return os.path.abspath(f)
    return ""


def desktop_shortcuts(rx, desktop=None):
    """[(lnk, target)] for desktop .lnk files whose name or target matches rx"""
    out = []
    for lnk in glob.glob(os.path.join(desktop or DESKTOP, "*.lnk")) + glob.glob(
            os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop", "*.lnk")):
        t = lnk_target(lnk)
        if re.search(rx, os.path.basename(lnk), re.I) or (t and re.search(rx, os.path.basename(t), re.I)):
            out.append((lnk, t))
    return out


COMMON_ROOTS = [r"C:\Tools", r"D:\tools_downloads", r"D:\Tools", r"E:\Tools",
                os.path.join(os.path.expanduser("~"), "Downloads"), DESKTOP,
                os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files")),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]


# ------------------------------------------------------------------------------------------------ finders
def find_greyhound():
    """(exe, how): settings path, desktop shortcuts (Greyhound / GreyhoundUpdater), common folders (2 levels)"""
    s = _setting("greyhound")
    if s:
        f = _first_file([s]) or _exe_in(s, ["Greyhound.exe"])
        if f:
            return f, "settings"
    for lnk, t in desktop_shortcuts(r"grey ?hound"):
        if t and os.path.isfile(t):
            exe = t if os.path.basename(t).lower() == "greyhound.exe" else _exe_in(os.path.dirname(t), ["Greyhound.exe"])
            if exe:
                return exe, "desktop shortcut " + os.path.basename(lnk)
    for r in COMMON_ROOTS:
        f = _exe_in(os.path.join(r, "Greyhound"), ["Greyhound.exe"]) or _exe_in(r, ["Greyhound.exe"])
        if f:
            return f, "common folder"
    return "", ""


def find_cordycep():
    s = _setting("cordycep")
    f = (_first_file([s]) or _exe_in(s, ["Cordycep.CLI.exe", "Cordycep*.exe"])) if s else ""
    if f:
        return f, "settings"
    for lnk, t in desktop_shortcuts(r"cordycep"):
        if t and os.path.isfile(t):
            return t, "desktop shortcut " + os.path.basename(lnk)
    for r in COMMON_ROOTS:
        f = _exe_in(os.path.join(r, "Cordycep"), ["Cordycep*.exe"]) or _exe_in(r, ["Cordycep*.exe"])
        if f:
            return f, "common folder"
    return "", ""


def find_acts():
    cands = [os.path.join(r"C:\BO7 Kronos", "cod25", "kronos", "tools", "acts.exe")]
    if bw_paths:
        try:
            cands.insert(0, bw_paths.acts() or "")
        except Exception:  # noqa: BLE001
            pass
    f = _first_file(cands)
    return f, ("bw_paths.acts()" if f else "")


def find_aperion():
    folder = _setting("aperion") or DEFAULT_APERION
    if os.path.isfile(folder):
        return folder, folder
    exe = _exe_in(folder, ["Aperion*.exe", "aperion*.exe"])
    return exe, folder


def find_blender():
    for lnk, t in desktop_shortcuts(r"blender"):
        if t and os.path.isfile(t):
            exe = _exe_in(os.path.dirname(t), ["blender.exe"]) or t
            return exe, "desktop shortcut " + os.path.basename(lnk)
    s = _setting("blender")
    f = (_first_file([s]) or _exe_in(s, ["blender.exe"])) if s else ""
    if f:
        return f, "settings"
    base = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Blender Foundation")
    for d in sorted(glob.glob(os.path.join(base, "Blender*")), reverse=True):
        f = _exe_in(d, ["blender.exe"])
        if f:
            return f, "Program Files"
    return "", ""


def find_bo3_modtools():
    """{root, bin, linker, radiant, game} - the Steam 'Call of Duty Black Ops III' install(s), detect only"""
    roots = []
    if bw_paths:
        for fn in ("bo3_tools_root", "bo3_root"):
            try:
                v = getattr(bw_paths, fn)()
            except Exception:  # noqa: BLE001
                v = ""
            if v:
                roots.append(v)
    for drv in "CDEF":
        for sub in (r"SteamLibrary\steamapps\common\Call of Duty Black Ops III",
                    r"Program Files (x86)\Steam\steamapps\common\Call of Duty Black Ops III"):
            roots.append(drv + ":\\" + sub)
    seen, best = set(), {}
    for r in roots:
        k = os.path.normcase(r)
        if k in seen or not os.path.isdir(r):
            continue
        seen.add(k)
        b = os.path.join(r, "bin")
        info = {"root": r, "bin": b if os.path.isdir(b) else "",
                "linker": _first_file([os.path.join(b, "linker_modtools.exe")]),
                "radiant": _first_file([os.path.join(b, "radiant_modtools.exe"),
                                        os.path.join(b, "radiant", "radiant_modtools.exe")]),
                "game": _first_file([os.path.join(r, "BlackOps3.exe")])}
        if info["linker"] or info["radiant"]:
            return info
        best = best or info
    return best


# ------------------------------------------------------------------------------------------------ status
def status():
    cfg = load_config()
    out = {}

    def row(tool, path, version="", note="", **kw):
        d = {"found": bool(path), "path": path or "", "version": version, "verified": verified(tool, cfg),
             "licence": LICENCES[tool], "note": note}
        d.update(kw)
        out[tool] = d

    gh, how = find_greyhound()
    row("greyhound", gh, file_version(gh) if gh else "",
        ("found via " + how) if gh else "not found: no Desktop shortcut / settings path / common folder. Set "
        "data\\external_tools.json paths.greyhound when installed",
        export_root=greyhound_export_root(gh) if gh else "")
    a, how = find_acts()
    row("acts", a, (file_version(a) or _file_info(a)) if a else "", "found via " + how if a else "acts.exe missing")
    c, how = find_cordycep()
    row("cordycep", c, file_version(c) if c else "", ("found via " + how) if c else "not installed")
    ap, folder = find_aperion()
    row("aperion", ap, file_version(ap) if ap else "",
        ("found in %s - %s" % (folder, "verified" if verified("aperion", cfg) else
                               "NOT VERIFIED: never executed until main-PC Claude/owner verifies it"))
        if ap else "not installed (looked in %s); not verified" % folder, folder=folder)
    bl, how = find_blender()
    ver = file_version(bl) if bl else ""
    m = re.search(r"Blender (\d+\.\d+)", bl or "")
    row("blender", bl, ver or (m.group(1) if m else ""), ("found via " + how) if bl else "not found",
        wanted="5.2", is_52=bool(m and m.group(1) == "5.2") or ver.startswith("5.2"))
    bo3 = find_bo3_modtools()
    row("bo3_modtools", bo3.get("linker") or bo3.get("radiant") or "", "",
        ("linker %s, radiant %s" % ("yes" if bo3.get("linker") else "no", "yes" if bo3.get("radiant") else "no"))
        if bo3 else "Black Ops III install not found", **{k: v for k, v in bo3.items()})
    return out


# ------------------------------------------------------------------------------------------------ Greyhound
def greyhound_export_root(exe=None):
    """Greyhound's export folder: a path-like value under an 'export' key in its settings files next to the exe,
    else <exe dir>\\exported_files"""
    exe = exe or find_greyhound()[0]
    if not exe:
        return ""
    d = os.path.dirname(exe)
    for f in glob.glob(os.path.join(d, "*")) + glob.glob(os.path.join(d, "Data", "*")):
        if not os.path.isfile(f) or os.path.getsize(f) > 512 * 1024:
            continue
        if not re.search(r"setting|\.cfg$|\.ini$|config", os.path.basename(f), re.I):
            continue
        try:
            text = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for m in re.finditer(r'"?([\w ]*export[\w ]*(?:dir|folder|path|directory)[\w ]*)"?\s*[:=]\s*"?([A-Za-z]:[\\/][^"\r\n]*)',
                             text, re.I):
            p = m.group(2).strip().rstrip(",").strip('"').replace("\\\\", "\\")
            if os.path.isdir(p):
                return p
    return os.path.join(d, "exported_files")


MODEL_EXT = (".cast", ".semodel", ".obj", ".fbx", ".xmodel_export", ".gltf", ".glb")
IMAGE_EXT = (".png", ".dds", ".tga", ".tif", ".tiff", ".exr")


def _count_models(folder):
    files = []
    for dp, _dn, fns in os.walk(folder):
        for fn in fns:
            if fn.lower().endswith(MODEL_EXT) and not re.search(r"_lod[1-9]", fn, re.I):
                files.append(os.path.join(dp, fn))
    return files


def greyhound_exports(root=None):
    """export folders under Greyhound's export root (one per game folder with xmodels / ximages / xanims)"""
    root = root or greyhound_export_root()
    if not root or not os.path.isdir(root):
        return []
    out = []
    for g in sorted(os.listdir(root)):
        gd = os.path.join(root, g)
        if not os.path.isdir(gd):
            continue
        subs = {s.lower(): os.path.join(gd, s) for s in os.listdir(gd) if os.path.isdir(os.path.join(gd, s))}
        mdir = subs.get("xmodels") or subs.get("models")
        idir = subs.get("ximages") or subs.get("images")
        adir = subs.get("xanims") or subs.get("anims")
        models = _count_models(mdir) if mdir else []
        images = sum(1 for _dp, _dn, fns in os.walk(idir) for f in fns if f.lower().endswith(IMAGE_EXT)) if idir else 0
        anims = sum(len(fns) for _dp, _dn, fns in os.walk(adir)) if adir else 0
        if models or images or anims:
            out.append({"folder": gd, "game": g, "models": len(models), "images": images, "anims": anims,
                        "model_files": models[:2000]})
    return out


def open_greyhound():
    """start the Greyhound GUI (the user drives it). Only when found AND verified in data\\external_tools.json."""
    exe, _how = find_greyhound()
    if not exe:
        return False, "Greyhound not found (set data\\external_tools.json paths.greyhound)"
    if not verified("greyhound"):
        return False, "Greyhound at %s is not verified yet (data\\external_tools.json verified.greyhound is set " \
                      "only by the owner / main-PC Claude) - not started" % exe
    subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True)
    return True, "Greyhound started: %s (export = PRIVATE use only)" % exe


def _model_name(path):
    n = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"_LOD0$", "", n, flags=re.I)


def import_greyhound_export(folder, map_key, describe=True, limit=None):
    """Greyhound export folder -> data\\prop_match\\greyhound_catalog_<map_key>.json (rows like prop_match's
    catalogs: name, size, rgb, kind, category, themes, mats, tris, file) using prop_match's own functions
    (read_cast / read_obj / describe / category / bo3_category / themes / wall_info), plus the folder in
    data\\external_tools\\model_viewer_folders.json. Reads the export, never copies it (private use only)."""
    import prop_match as PM  # call, don't copy
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    if not re.match(r"^[\w\-]+$", map_key or ""):
        raise ValueError("map_key must be letters / digits / _ / -")
    is_bo3 = bool(re.search(r"bo3|black ?ops ?(iii|3)|t7", folder, re.I))
    files = _count_models(folder)
    by_name = {}
    for f in files:  # prefer cast (prop_match reads it), then obj
        n = _model_name(f)
        rank = {".cast": 0, ".obj": 1}.get(os.path.splitext(f)[1].lower(), 5)
        if n not in by_name or rank < by_name[n][0]:
            by_name[n] = (rank, f)
    rows, skipped = [], []
    for i, (n, (rank, f)) in enumerate(sorted(by_name.items())):
        if limit and i >= limit:
            break
        row = {"name": n, "file": f, "category": PM.bo3_category(n) if is_bo3 else PM.category(n),
               "themes": PM.themes(n), "source": "greyhound export (private use)"}
        if describe and rank <= 1:
            try:
                d = PM.describe(PM.read_cast(f) if rank == 0 else PM.read_obj(f), n)
            except Exception as e:  # noqa: BLE001 - a bad export: list it undescribed
                skipped.append("%s: %s" % (n, e))
                d = None
            if d:
                row.update(size=d["size"], rgb=d["rgb"], kind=d["kind"], mats=d["mats"][:3], tris=d["tris"])
                row["themes"] = sorted(set(row["themes"]) | set(PM.themes(" ".join(d["mats"]))))
                row.update(PM.wall_info(n, d["size"]) or {})
        rows.append(row)
    os.makedirs(CATALOG_DIR, exist_ok=True)
    out = os.path.join(CATALOG_DIR, "greyhound_catalog_%s.json" % map_key)
    json.dump({"map_key": map_key, "folder": folder, "game": "bo3" if is_bo3 else "other", "private_use_only": True,
               "made": datetime.datetime.now().isoformat(timespec="seconds"), "count": len(rows),
               "props": rows}, open(out, "w", encoding="utf-8"), indent=0)
    # Model Viewer folder list (it opens bw_model / model.json folders: casts need model_convert first)
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        mv = json.load(open(MV_FOLDERS, encoding="utf-8"))
    except (OSError, ValueError):
        mv = {"_about": "folders for the Model Viewer (Open folder). Greyhound exports are PRIVATE use only.",
              "folders": []}
    if not any(os.path.normcase(e.get("path", "")) == os.path.normcase(folder) for e in mv["folders"]):
        mv["folders"].append({"path": folder, "map_key": map_key, "kind": "greyhound_export", "private": True})
    json.dump(mv, open(MV_FOLDERS, "w", encoding="utf-8"), indent=1)
    return {"catalog": out, "models": len(rows), "described": sum(1 for r in rows if "size" in r),
            "skipped": skipped[:20], "model_viewer_list": MV_FOLDERS}


# ------------------------------------------------------------------------------------------------ BO3 port plan
def _load_project(project):
    p = project
    if not os.path.isfile(p):
        p = os.path.join(MAPS_DIR, project if project.endswith(".json") else project + ".json")
    with open(p, encoding="utf-8") as fh:
        return os.path.abspath(p), json.load(fh)


def bo3_port_plan(project, st=None):
    """steps Map Maker project -> BO3 Radiant, with which are ready on this PC (nothing is run)"""
    path, d = _load_project(project)
    key = os.path.splitext(os.path.basename(path))[0]
    st = st or status()
    props = d.get("props") or []
    bo3_models = sorted({p.get("bo3_model") for p in props if p.get("bo3_model")})
    out_dir = os.path.join(r"D:\zm_bo7_staging\bo3_export", key)
    maps_out = glob.glob(os.path.join(out_dir, "*.map"))
    exporter = os.path.join(HERE, "export_to_bo3.py")
    gh, ap, bo3 = st["greyhound"], st["aperion"], st["bo3_modtools"]
    steps = [
        {"step": "Map Maker project", "ready": True,
         "detail": "%s: %d rooms, %d walls, %d doors, %d props (%d BO3 model names)" % (
             key, len(d.get("rooms") or []), len(d.get("walls") or []), len(d.get("doors") or []), len(props),
             len(bo3_models)), "command": ""},
        {"step": "tools\\export_to_bo3.py -> Radiant .map", "ready": os.path.isfile(exporter),
         "detail": ("already exported: %s" % maps_out[0]) if maps_out else "writes %s\\<name>.map" % out_dir,
         "command": "py -3.12 tools\\export_to_bo3.py %s" % key},
        {"step": "Greyhound export of the original art (PRIVATE use only, never published)",
         "ready": bool(gh["found"] and gh["verified"]),
         "detail": ("Greyhound %s; exports -> %s" % ("verified" if gh["verified"] else "found but NOT verified",
                                                     gh.get("export_root") or "?")) if gh["found"] else
         "Greyhound not found on this PC", "command": "external_tools.open_greyhound()  (user picks the models)"},
        {"step": "Aperion convert -> .xmodel_bin / .gdt", "ready": bool(ap["found"] and ap["verified"]),
         "detail": ap["note"], "command": "(none until verified)"},
        {"step": "Radiant (BO3 mod tools): open the .map, finish, compile + link",
         "ready": bool(bo3.get("radiant")),
         "detail": bo3.get("note") or "", "command": bo3.get("radiant") or ""},
    ]
    for i, s in enumerate(steps, 1):
        s["n"] = i
    return {"project": path, "key": key, "steps": steps, "ready_count": sum(1 for s in steps if s["ready"]),
            "bo3_models_sample": bo3_models[:15]}


def format_plan(plan):
    lines = ["BO3 port plan for %s  (%d/%d steps ready on this PC)" % (plan["key"], plan["ready_count"],
                                                                        len(plan["steps"]))]
    for s in plan["steps"]:
        lines.append("  %d. [%s] %s" % (s["n"], "READY" if s["ready"] else "  -  ", s["step"]))
        lines.append("       %s" % s["detail"])
        if s["command"]:
            lines.append("       > %s" % s["command"])
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Detect third-party tools and use them as outside programs.")
    sub = ap.add_subparsers(dest="cmd")  # no command = status (Studio launch)
    sub.add_parser("status")
    p = sub.add_parser("plan")
    p.add_argument("project")
    p = sub.add_parser("exports")
    p.add_argument("--root")
    p = sub.add_parser("import")
    p.add_argument("folder")
    p.add_argument("map_key")
    p.add_argument("--no-describe", action="store_true")
    sub.add_parser("open-greyhound")
    a = ap.parse_args(argv)
    if a.cmd in (None, "status"):
        for t, d in status().items():
            print("%-13s %-6s %-9s %-12s %s" % (t, "FOUND" if d["found"] else "-", "verified" if d["verified"]
                                                else "unverif.", d["version"][:12], d["path"] or d["note"]))
            if d["found"] and d["note"]:
                print("%-13s   %s" % ("", d["note"]))
    elif a.cmd == "plan":
        print(format_plan(bo3_port_plan(a.project)))
    elif a.cmd == "exports":
        ex = greyhound_exports(a.root)
        for e in ex:
            print("%s  models %d  images %d  anims %d" % (e["folder"], e["models"], e["images"], e["anims"]))
        if not ex:
            print("no Greyhound export folders found")
    elif a.cmd == "import":
        print(json.dumps(import_greyhound_export(a.folder, a.map_key, describe=not a.no_describe), indent=1))
    elif a.cmd == "open-greyhound":
        ok, msg = open_greyhound()
        print(msg)
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
