"""Blackwing tools: shared folder settings (main pc helper TOOLS EXE 11-29; PORTABLE TOOLS 11-30).

Every tool asks this module for its folders. Nothing in the tools is hard-coded to one PC any more.

ONE CONFIG FILE (JSON), the first one found:
  1. env BW_TOOLS_SETTINGS (tests)
  2. blackwing_tools_config.json next to the exe (or next to this file when run from source) - "portable" install
  3. %APPDATA%\\BlackwingTools\\config.json                                                    - the normal place
  (the 11-29 %APPDATA%\\BlackwingTools\\settings.json is still read when no config.json exists)

Keys (all optional except kronos_root; blank = default / feature off). Env BW_<KEY> overrides a key.
  kronos_root   the folder that holds cod25\\kronos (cod25\\kronos\\mods = the Kronos mods folder)
  work_dir      our own big-file folder; default Documents\\BlackwingTools. Its subfolders are the defaults for:
  staging backups logs map_export publish bo3_pack voices_root voices_work voices portraits bo7_dump graywolf_out
  workbench     blackwing_bo7_prototype (data\\, lua\\, tools\\). From source: the folder above tools\\.
  drive_dir     Google Drive share folder for release zips  (blank = Drive copy off)
  group_chat    group_chat.md for release notes             (blank = off)
  bo3_project   our BO3 mod project (Desktop\\zm_battlefront_outbreak\\zm_battlefront_outbreak by default)
  bo3_root      Call of Duty Black Ops III game install (sound_assets)          (blank = off)
  bo3_tools_root  BO3 Mod Tools install (map_source\\zm)                         (blank = off)
  acts          acts.exe (Atian COD Tools); also found next to the exe or in cod25\\kronos\\tools
  python312     a Python 3.12 with Pillow + lupa (only used when run from source)
  port_doctor   bo3_port_doctor.py (Voice Maker extra)                          (blank = off)
  drive_zip_script  make_drive_zip.py (default <publish>\\make_drive_zip.py)

Setup window: a packaged exe shows it on first run (no config, or kronos_root without cod25\\kronos); start any exe
with --settings to see it again. Blackwing Studio has Settings > Paths (paths_dialog) for every key.
From source (py x.py) there is never a prompt: run  py -3.12 bw_paths.py --setup  once, or Blackwing Studio.

require(key)  -> the path, or raises PathMissing("X not found: set it in Settings > Paths ...") for tools to show.
"""
import json
import os
import string
import sys

APP_DIR_NAME = "BlackwingTools"
CONFIG_NAME = "blackwing_tools_config.json"
_HERE = os.path.dirname(os.path.abspath(__file__))
_cache = None
_cache_file = None

# key -> (label, kind, hint). kind: dir / file / exe. Order = order in the Paths window.
KEYS = [
    ("kronos_root", "BO7 Kronos folder", "dir", "The folder that holds cod25\\kronos (needed)."),
    ("workbench", "Workbench (blackwing_bo7_prototype)", "dir", "The folder with data\\, lua\\ and tools\\ inside."),
    ("work_dir", "Work folder", "dir", "Our big files. Blank = Documents\\BlackwingTools. The rows below default to "
                                       "subfolders of it."),
    ("staging", "Staging", "dir", "Built mods before they are copied (default <work>\\staging)."),
    ("backups", "Backups", "dir", "Every Save backs up here first (default <work>\\backups)."),
    ("logs", "Logs", "dir", "Game log copies + test results (default <work>\\logs)."),
    ("map_export", "BO3 map exports", "dir", "Exported BO3 rooms/models (default <work>\\map_export)."),
    ("publish", "Publish folder", "dir", "Release zips (default <work>\\publish)."),
    ("drive_zip_script", "Drive zip script", "file", "make_drive_zip.py (default <publish>\\make_drive_zip.py)."),
    ("drive_dir", "Google Drive share folder", "dir", "Blank = no Drive copy."),
    ("group_chat", "Group chat file", "file", "group_chat.md on Drive. Blank = off."),
    ("bo3_project", "BO3 mod project", "dir", "Our BO3 project (map_source, sheets, sound). Optional."),
    ("bo3_root", "Black Ops III game", "dir", "Call of Duty Black Ops III install. Optional."),
    ("bo3_tools_root", "Black Ops III Mod Tools", "dir", "The BO3 Mod Tools install (map_source). Optional."),
    ("voices_root", "Voice work folder", "dir", "Voice packs, caches, dumps (default <work>\\voices)."),
    ("voices_work", "Voice hash work folder", "dir", "hashes CSV etc. (default <voices>\\work)."),
    ("voices", "Voice packs (packs_v2)", "dir", "Built voice packs (default <voices>\\packs_v2)."),
    ("character_packs", "Character packs", "dir", "The finished packs and packs.json (Character Studio)."),
    ("new_characters", "New characters", "dir", "Inbox and made models (default <work>\\new_characters)."),
    ("hero_voices", "Hero voices", "dir", "The heroes' own voice recordings and their script (Character Studio)."),
    ("portraits", "Portrait packs", "dir", "Operator portraits (default <work>\\portraits)."),
    ("bo7_dump", "BO7 data dump", "dir", "Exported BO7 files (ui images, stringtables). Optional."),
    ("graywolf_out", "GrayWolf exports", "dir", "Prop Match model exports (default <work>\\propmatch\\gw)."),
    ("bo3_pack", "BO3 asset pack output", "dir", "BO3 Asset Port Path C output (default <work>\\bo3_pack)."),
    ("bo7_install", "BO7 game install", "dir", "Call of Duty HQ in Steam (read only). Optional."),
    ("acts", "acts.exe", "exe", "Atian COD Tools (GSC compile checks). Optional: checks are skipped without it."),
    ("graywolf", "GrayWolf.exe", "exe", "Model exporter for Prop Match. Optional."),
    ("python312", "Python 3.12", "exe", "Only for running from source: a Python with Pillow + lupa."),
    ("port_doctor", "BO3 port doctor", "file", "bo3_port_doctor.py (Voice Maker extra). Optional."),
]
LABELS = {k: lab for k, lab, _kind, _h in KEYS}


class PathMissing(RuntimeError):
    """a folder/program a tool needs is not set or not there; str(e) is the message to show"""


def frozen():
    return bool(getattr(sys, "frozen", False))


def exe_dir():
    """folder of the running .exe (packaged) or of this tools folder (plain Python)"""
    return os.path.dirname(os.path.abspath(sys.executable)) if frozen() else _HERE


def _appdata_dir():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_DIR_NAME)


def settings_file():
    """the config file in use (or the one a save will create)"""
    p = os.environ.get("BW_TOOLS_SETTINGS")
    if p:
        return p
    local = os.path.join(exe_dir(), CONFIG_NAME)
    if os.path.isfile(local):
        return local
    return os.path.join(_appdata_dir(), "config.json")


config_file = settings_file


def _legacy_file():
    return os.path.join(_appdata_dir(), "settings.json")


def _lenient_json(text):
    """hand-edited config files often have single backslashes in Windows paths (C:\\BO7 Kronos): accept them"""
    import re
    try:
        return json.loads(text)
    except ValueError:
        return json.loads(re.sub(r'\\\\|\\"|\\u[0-9a-fA-F]{4}|\\',
                                 lambda m: m.group(0) if len(m.group(0)) > 1 else "\\\\", text))


def load(refresh=False):
    global _cache, _cache_file
    f = settings_file()
    if _cache is None or refresh or f != _cache_file:
        d = None
        cands = [f] if os.environ.get("BW_TOOLS_SETTINGS") else [f, _legacy_file()]
        for c in cands:
            try:
                with open(c, encoding="utf-8-sig") as fh:
                    d = _lenient_json(fh.read())
                break
            except (OSError, ValueError):
                continue
        _cache = d if isinstance(d, dict) else {}
        _cache_file = f
    return _cache


def config_exists():
    f = settings_file()
    return os.path.isfile(f) or (not os.environ.get("BW_TOOLS_SETTINGS") and os.path.isfile(_legacy_file()))


def save(d):
    global _cache, _cache_file
    p = settings_file()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=2)
    os.replace(tmp, p)
    _cache = dict(d)
    _cache_file = p


_IGNORE = set()  # keys treated as unset (paths_dialog shows the default value)


def _get(key):
    if key in _IGNORE:
        return None
    v = os.environ.get("BW_" + key.upper())
    if v:
        return v
    v = load().get(key)
    return os.path.expandvars(v.strip()) if isinstance(v, str) and v.strip() else None


def get(key, default=None):
    """a configured value (env BW_<KEY> first) or default"""
    return _get(key) or default


def normalize_kronos_root(p):
    """accept C:\\BO7 Kronos, ...\\cod25 or ...\\cod25\\kronos (or ...\\mods) and return the folder that holds cod25"""
    if not p:
        return p
    p = os.path.normpath(p)
    low = [s.lower() for s in p.split(os.sep)]
    if len(low) >= 3 and low[-1] == "mods" and low[-2] == "kronos" and low[-3] == "cod25":
        return os.path.dirname(os.path.dirname(os.path.dirname(p)))
    if len(low) >= 2 and low[-1] == "kronos" and low[-2] == "cod25":
        return os.path.dirname(os.path.dirname(p))
    if low and low[-1] == "cod25":
        return os.path.dirname(p)
    return p


def valid_kronos_root(p):
    return bool(p) and os.path.isdir(os.path.join(p, "cod25", "kronos"))


def _drives():
    if os.name != "nt":
        return ["/"]
    return [d + ":\\" for d in string.ascii_uppercase if os.path.isdir(d + ":\\")]


def detect_kronos(limit=8):
    """search common places for <X>\\cod25\\kronos\\mods; returns kronos_root candidates (best first)"""
    found = []

    def check(base):
        try:
            if os.path.isdir(os.path.join(base, "cod25", "kronos", "mods")):
                n = os.path.normpath(base)
                if n.lower() not in [x.lower() for x in found]:
                    found.append(n)
        except (OSError, ValueError):
            pass

    check(os.path.dirname(default_source_workbench()))
    home = os.path.expanduser("~")
    roots = _drives() + [os.path.join(home, s) for s in ("Desktop", "Documents", "Downloads", "Games")]
    for r in roots:
        check(r)
        try:
            names = os.listdir(r)
        except OSError:
            continue
        for n in names:
            if n.startswith(("$", ".")) or n.lower() in ("windows", "programdata", "$recycle.bin", "system volume information"):
                continue
            p = os.path.join(r, n)
            if not os.path.isdir(p):
                continue
            check(p)
            if any(k in n.lower() for k in ("bo7", "kronos", "game", "cod", "call of duty", "steam", "program files")):
                try:
                    for m in os.listdir(p)[:400]:
                        check(os.path.join(p, m))
                except OSError:
                    pass
            if len(found) >= limit:
                return found
    return found


def default_source_workbench():
    return os.path.dirname(_HERE)


def kronos_root():
    v = normalize_kronos_root(_get("kronos_root"))
    if v:
        return v
    # nothing configured: the workbench usually sits next to cod25 (<root>\\blackwing_bo7_prototype)
    return os.path.dirname(workbench())


def cod25():
    return os.path.join(kronos_root(), "cod25")


def kronos():
    return os.path.join(cod25(), "kronos")


def kronos_mods():
    return os.path.join(kronos(), "mods")


def _looks_like_workbench(p):
    return bool(p) and os.path.isdir(os.path.join(p, "data")) and (
        os.path.isdir(os.path.join(p, "lua")) or os.path.isdir(os.path.join(p, "tools")))


def default_workbench():
    """from source: the folder above tools\\. Packaged: next to the exe (or one folder up), else <kronos_root>\\..."""
    if not frozen():
        return default_source_workbench()
    for c in (exe_dir(), os.path.dirname(exe_dir())):
        if _looks_like_workbench(c):
            return c
    k = normalize_kronos_root(_get("kronos_root"))
    return os.path.join(k, "blackwing_bo7_prototype") if k else os.path.join(exe_dir(), "blackwing_bo7_prototype")


def workbench():
    if not frozen():
        # plain Python: the tools folder sits inside the workbench, exactly as before
        return os.environ.get("BW_WORKBENCH") or default_source_workbench()
    return _get("workbench") or default_workbench()


def documents_dir():
    """the user's Documents folder (Windows known folder when available)"""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:  # CSIDL_PERSONAL
                return buf.value
        except Exception:  # noqa: BLE001
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def default_work_dir():
    return os.path.join(documents_dir(), "BlackwingTools")


def work_dir():
    return _get("work_dir") or default_work_dir()


def _sub(key, *parts):
    return _get(key) or os.path.join(work_dir(), *parts)


def staging():
    """built mods before copying; map_import etc. write <staging>\\mods"""
    return _sub("staging", "staging")


def backups():
    return _sub("backups", "backups")


def logs():
    return _sub("logs", "logs")


def map_export():
    return _sub("map_export", "map_export")


def publish():
    return _sub("publish", "publish")


def publish_zip():
    return os.path.join(publish(), "blackwing_menu_mod.zip")


def drive_zip_script():
    return _get("drive_zip_script") or os.path.join(publish(), "make_drive_zip.py")


def bo3_pack():
    return _sub("bo3_pack", "bo3_pack")


def voices_root():
    return _sub("voices_root", "voices")


def voices_work():
    return _get("voices_work") or os.path.join(voices_root(), "work")


def voices():
    return _get("voices") or os.path.join(voices_root(), "packs_v2")


def portraits():
    return _sub("portraits", "portraits")


def bo7_dump():
    return _sub("bo7_dump", "bo7_dump")


def graywolf_out():
    return _sub("graywolf_out", "propmatch", "gw")


def drive_dir():
    """Google Drive share folder, or '' when not set (Drive copy off)"""
    return _get("drive_dir") or ""


def group_chat():
    return _get("group_chat") or ""


def bo3_project():
    return _get("bo3_project") or os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak",
                                               "zm_battlefront_outbreak")


def bo3_root():
    return _get("bo3_root") or ""


def bo3_tools_root():
    return _get("bo3_tools_root") or ""


def port_doctor():
    return _get("port_doctor") or ""


def acts():
    """acts.exe (Atian COD Tools) or None. Order: next to the exe, Kronos tools, configured path."""
    cands = [os.path.join(exe_dir(), "acts.exe"), os.path.join(exe_dir(), "acts", "acts.exe"),
             os.path.join(kronos(), "tools", "acts.exe")]
    v = _get("acts")
    if v:
        cands.append(os.path.join(v, "acts.exe") if os.path.isdir(v) else v)
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


ACTS_MISSING_NOTE = "checks limited: acts.exe not found (GSC compile check skipped; set it in Settings > Paths)"


def graywolf():
    """GrayWolf.exe (Prop Match exports) or '' when not set"""
    return _get("graywolf") or ""


def bo7_install():
    """the BO7 / Call of Duty HQ Steam install (read only)"""
    return _get("bo7_install") or os.path.join(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)",
                                               "Steam", "steamapps", "common", "Call of Duty HQ")


def python312():
    """the configured Python 3.12 (with Pillow + lupa), or '' """
    return _get("python312") or ""


def python312_candidates(isolated=False, include_configured=True):
    """argv prefixes for a Python 3.12 with Pillow + lupa, best first (configured, user install, py launcher).
    isolated=True adds -I to the configured one (the build venv was always run with -I)."""
    out = []
    v = _get("python312") if include_configured else None
    if v:
        out.append([v, "-I"] if isolated else [v])
    la = os.environ.get("LOCALAPPDATA")
    if la:
        p = os.path.join(la, "Programs", "Python", "Python312", "python.exe")
        if os.path.isfile(p):
            out.append([p])
    out.append(["py", "-3.12"])
    return out


def missing_message(key, what=None, path=None):
    what = what or LABELS.get(key, key)
    where = " (%s)" % path if path else ""
    return ("%s not found%s: set it in Settings > Paths (Blackwing Studio), or start the tool with --settings."
            % (what, where))


def require(key, what=None, must_exist=True):
    """the path for key, or raise PathMissing with a clear message. key may also be a function name here."""
    fn = globals().get(key)
    v = fn() if callable(fn) and key not in ("get",) else _get(key)
    if key == "kronos_root" and v and not valid_kronos_root(v):
        raise PathMissing(missing_message(key, what or "BO7 Kronos (cod25\\kronos)", v))
    if not v or (must_exist and not os.path.exists(v)):
        raise PathMissing(missing_message(key, what, v or None))
    return v


def menu_gsc_src(kronos_dir=None):
    """editable per-file GSC sources of mods\\blackwing_menu (GSC 64 LIMIT, 11-29): <kronos>\\mods\\blackwing_menu\\gsc_src.
    Kronos loads at most 64 custom scripts per match and only reads a mod's scripts\\ folder, so scripts\\ holds just
    the zm_bwb_*.gsc bundles that tools\\gsc_bundle.py builds from these files. Makers read/write here, then run
    gsc_bundle.py install (One-Click Release and the Studio 'GSC Bundler' button run it too)."""
    return os.path.join(kronos_dir or kronos(), "mods", "blackwing_menu", "gsc_src")


# ---------------------------------------------------------------- setup windows -----------------------------------

def setup_needed():
    """no config yet, or the configured BO7 Kronos folder has no cod25\\kronos (packaged: workbench too)"""
    if not config_exists():
        return True
    d = load()
    k = normalize_kronos_root(d.get("kronos_root") or "")
    if not valid_kronos_root(k):
        return True
    if frozen() and not (d.get("workbench") or _looks_like_workbench(default_workbench())):
        return True
    return False


_COL = dict(BG="#14161c", CARD="#1f232d", FG="#f2f4f8", DIM="#9aa3b5", BTN="#3a4056", OK="#2a7a4b")


def ask_folders(app_title="Blackwing Tools", parent=None):
    """first-run window: BO7 Kronos (auto-detect / browse), workbench, work folder, optional Drive + group chat.
    Returns True when saved. Window title ends in ' - folders' (test_gui.py looks for it)."""
    import tkinter as tk
    from tkinter import filedialog, messagebox
    d = dict(load())
    kr = normalize_kronos_root(d.get("kronos_root") or "")
    if not valid_kronos_root(kr):
        det = detect_kronos(limit=3)
        kr = det[0] if det else (kr or "")
    wb = d.get("workbench") or default_workbench()
    if not _looks_like_workbench(wb) and kr and _looks_like_workbench(os.path.join(kr, "blackwing_bo7_prototype")):
        wb = os.path.join(kr, "blackwing_bo7_prototype")  # the usual layout: workbench next to cod25
    wd = d.get("work_dir") or default_work_dir()
    c = _COL
    root = tk.Toplevel(parent) if parent is not None else tk.Tk()
    root.title(app_title + " - folders")
    root.configure(bg=c["BG"])
    root.resizable(False, False)
    res = {"ok": False}
    v_kr, v_wb, v_wd = tk.StringVar(value=kr), tk.StringVar(value=wb), tk.StringVar(value=wd)
    v_dr, v_gc = tk.StringVar(value=d.get("drive_dir", "")), tk.StringVar(value=d.get("group_chat", ""))

    def row(label, hint, var, kind="dir", extra=None):
        f = tk.Frame(root, bg=c["CARD"])
        f.pack(fill="x", padx=16, pady=4)
        tk.Label(f, text=label, bg=c["CARD"], fg=c["FG"], font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=10,
                                                                                              pady=(6, 0))
        tk.Label(f, text=hint, bg=c["CARD"], fg=c["DIM"], font=("Segoe UI", 9), justify="left").pack(anchor="w",
                                                                                                    padx=10)
        line = tk.Frame(f, bg=c["CARD"])
        line.pack(fill="x", padx=10, pady=(4, 8))
        tk.Entry(line, textvariable=var, width=62, font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True)

        def browse():
            if kind == "file":
                p = filedialog.askopenfilename(parent=root, title=label, initialdir=os.path.dirname(var.get()) or None)
            else:
                p = filedialog.askdirectory(parent=root, title=label, initialdir=var.get() or None)
            if p:
                var.set(os.path.normpath(p))
        tk.Button(line, text="Browse...", command=browse, bg=c["BTN"], fg="white", bd=0,
                  font=("Segoe UI", 10, "bold")).pack(side="left", padx=(6, 0), ipadx=6)
        if extra:
            tk.Button(line, text=extra[0], command=extra[1], bg=c["BTN"], fg="white", bd=0,
                      font=("Segoe UI", 10, "bold")).pack(side="left", padx=(6, 0), ipadx=6)

    def detect():
        root.config(cursor="watch")
        root.update()
        det = detect_kronos()
        root.config(cursor="")
        if not det:
            messagebox.showinfo(app_title, "No cod25\\kronos\\mods folder found on the usual drives.\n"
                                "Use Browse... to pick the folder that holds cod25.", parent=root)
            return
        v_kr.set(det[0])
        if len(det) > 1:
            messagebox.showinfo(app_title, "Found:\n  " + "\n  ".join(det) + "\n\nUsing the first one.", parent=root)

    tk.Label(root, text="First run: where are your folders?", bg=c["BG"], fg=c["FG"],
             font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
    tk.Label(root, text="Saved in " + settings_file() + "   (start a tool with --settings, or Blackwing Studio > "
             "Settings > Paths, to change it later)", bg=c["BG"], fg=c["DIM"], font=("Segoe UI", 9)).pack(
        anchor="w", padx=16)
    row("Where is your BO7 Kronos folder?", "The folder that holds cod25\\kronos\\mods (for example C:\\BO7 Kronos).",
        v_kr, extra=("Find it", detect))
    if frozen():
        row("Where is the data / workbench folder?",
            "blackwing_bo7_prototype: the folder with data\\, lua\\ and tools\\ inside.", v_wb)
    row("Work folder (backups, logs, staging, exports)", "Default: Documents\\BlackwingTools. Made when needed.", v_wd)
    row("Google Drive share folder (optional)", "Release zips are copied here. Leave blank to turn it off.", v_dr)
    row("Group chat file (optional)", "group_chat.md for release notes. Leave blank to turn it off.", v_gc, "file")

    def ok():
        k = normalize_kronos_root(v_kr.get().strip())
        w = os.path.normpath(v_wb.get().strip()) if v_wb.get().strip() else ""
        probs = []
        if not valid_kronos_root(k):
            probs.append("No cod25\\kronos folder inside:\n  %s" % (k or "(empty)"))
        if frozen() and (not w or not os.path.isdir(os.path.join(w, "data"))):
            probs.append("No data folder inside:\n  %s" % (w or "(empty)"))
        if probs and not messagebox.askyesno(app_title, "\n\n".join(probs) + "\n\nUse these folders anyway?",
                                             parent=root):
            return
        d.update(kronos_root=k, work_dir=os.path.normpath(v_wd.get().strip()) if v_wd.get().strip() else "",
                 drive_dir=v_dr.get().strip(), group_chat=v_gc.get().strip())
        if frozen():
            d["workbench"] = w
        save(d)
        res["ok"] = True
        root.destroy()

    bar = tk.Frame(root, bg=c["BG"])
    bar.pack(fill="x", padx=16, pady=(6, 14))
    tk.Button(bar, text="Save", command=ok, bg=c["OK"], fg="white", bd=0, width=12,
              font=("Segoe UI", 11, "bold")).pack(side="right", ipady=4)
    tk.Button(bar, text="Cancel", command=root.destroy, bg=c["BTN"], fg="white", bd=0, width=10,
              font=("Segoe UI", 11, "bold")).pack(side="right", padx=8, ipady=4)
    root.bind("<Return>", lambda e: ok())
    auto = os.environ.get("BW_TOOLS_AUTOSAVE_FIRSTRUN")  # automated tests: press Save after N seconds
    if auto:
        root.after(int(float(auto) * 1000), ok)
    if parent is not None:
        if parent.winfo_viewable():
            root.transient(parent)
        root.grab_set()
        parent.wait_window(root)
    else:
        root.mainloop()
    return res["ok"]


def paths_dialog(parent=None, app_title="Blackwing Tools"):
    """Settings > Paths: every key, its value (blank = default shown greyed), Browse, Save. Returns True when saved."""
    import tkinter as tk
    from tkinter import filedialog, messagebox
    d = dict(load())
    c = _COL
    win = tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title(app_title + " - Settings > Paths")
    win.configure(bg=c["BG"])
    tk.Label(win, text="Paths", bg=c["BG"], fg=c["FG"], font=("Segoe UI", 16, "bold")).grid(
        row=0, column=0, columnspan=4, sticky="w", padx=14, pady=(12, 0))
    tk.Label(win, text="Config: %s   Blank = the default on the right. Every tool reads this file when it starts."
             % settings_file(), bg=c["BG"], fg=c["DIM"], font=("Segoe UI", 9)).grid(
        row=1, column=0, columnspan=4, sticky="w", padx=14, pady=(0, 8))
    vars_ = {}
    defaults = {}
    for i, (key, label, kind, hint) in enumerate(KEYS):
        r = i + 2
        _IGNORE.add(key)
        try:
            fn = globals().get(key)
            dv = fn() if callable(fn) else ""
        except Exception:  # noqa: BLE001
            dv = ""
        finally:
            _IGNORE.discard(key)
        defaults[key] = dv or ""
        tk.Label(win, text=label, bg=c["BG"], fg=c["FG"], font=("Segoe UI", 10, "bold"), anchor="w").grid(
            row=r, column=0, sticky="w", padx=(14, 6), pady=2)
        v = tk.StringVar(value=d.get(key, "") or "")
        vars_[key] = v
        e = tk.Entry(win, textvariable=v, width=58, font=("Segoe UI", 9))
        e.grid(row=r, column=1, sticky="we", pady=2)

        def browse(v=v, kind=kind, label=label):
            if kind in ("file", "exe"):
                p = filedialog.askopenfilename(parent=win, title=label)
            else:
                p = filedialog.askdirectory(parent=win, title=label, initialdir=v.get() or None)
            if p:
                v.set(os.path.normpath(p))
        tk.Button(win, text="...", command=browse, bg=c["BTN"], fg="white", bd=0, width=3).grid(
            row=r, column=2, padx=4, pady=2)
        state = ""
        cur = v.get() or defaults[key]
        if cur:
            state = "  (ok)" if os.path.exists(cur) else "  (missing)"
        tk.Label(win, text=(defaults[key] or "(off)") + state if not v.get() else hint, bg=c["BG"], fg=c["DIM"],
                 font=("Segoe UI", 8), anchor="w").grid(row=r, column=3, sticky="w", padx=(4, 14))
    win.columnconfigure(1, weight=1)
    res = {"ok": False}

    def find_kronos():
        det = detect_kronos()
        if det:
            vars_["kronos_root"].set(det[0])
        else:
            messagebox.showinfo(app_title, "No cod25\\kronos\\mods folder found. Use ... to browse.", parent=win)

    def ok():
        nd = dict(load())
        for k, v in vars_.items():
            s = v.get().strip()
            if s:
                nd[k] = normalize_kronos_root(s) if k == "kronos_root" else os.path.normpath(s)
            else:
                nd.pop(k, None)
        if not valid_kronos_root(nd.get("kronos_root", "")) and not messagebox.askyesno(
                app_title, "BO7 Kronos folder has no cod25\\kronos:\n  %s\n\nSave anyway?" % nd.get("kronos_root", ""),
                parent=win):
            return
        save(nd)
        res["ok"] = True
        messagebox.showinfo(app_title, "Saved. Tools that are already open read the new paths when they restart.",
                            parent=win)
        win.destroy()

    bar = tk.Frame(win, bg=c["BG"])
    bar.grid(row=len(KEYS) + 3, column=0, columnspan=4, sticky="we", padx=14, pady=(8, 12))
    tk.Button(bar, text="Find BO7 Kronos", command=find_kronos, bg=c["BTN"], fg="white", bd=0, padx=10,
              font=("Segoe UI", 10, "bold")).pack(side="left", ipady=3)
    tk.Button(bar, text="Save", command=ok, bg=c["OK"], fg="white", bd=0, width=12,
              font=("Segoe UI", 11, "bold")).pack(side="right", ipady=3)
    tk.Button(bar, text="Cancel", command=win.destroy, bg=c["BTN"], fg="white", bd=0, width=10,
              font=("Segoe UI", 11, "bold")).pack(side="right", padx=8, ipady=3)
    if parent is not None:
        if parent.winfo_viewable():
            win.transient(parent)
        win.grab_set()
        parent.wait_window(win)
    else:
        win.mainloop()
    return res["ok"]


def show_missing(e, title="Blackwing Tools", parent=None):
    """show a PathMissing (or any message) in a box; safe to call without a window"""
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = None
        if parent is None:
            r = tk.Tk()
            r.withdraw()
        messagebox.showerror(title, str(e), parent=parent or r)
        if r is not None:
            r.destroy()
    except Exception:  # noqa: BLE001
        print(str(e), file=sys.stderr)


# ---------------------------------------------------------------- packaged exe only -------------------------------

_PY_NAMES = ("py", "py.exe", "pyw", "pyw.exe")


def _is_python_cmd(c0):
    import re
    base = os.path.basename(str(c0)).lower()
    if base in _PY_NAMES or re.fullmatch(r"pythonw?(\d+(\.\d+)?)?(\.exe)?", base):
        return True
    try:
        return os.path.normcase(os.path.abspath(str(c0))) == os.path.normcase(os.path.abspath(sys.executable))
    except (TypeError, ValueError):
        return False


def rewrite_cmd(args):
    """['py','-3.12','x.py',..] / [python.exe, x.py] -> [this exe, '--bw-run', ...] (packaged exe only)"""
    if not frozen() or isinstance(args, (str, bytes)) or not args:
        return args
    args = list(args)
    if _is_python_cmd(args[0]) and not (len(args) > 1 and args[1] == "--bw-run"):
        return [sys.executable, "--bw-run"] + [os.fspath(a) for a in args[1:]]
    return args


def _install_subprocess_shim():
    import subprocess
    if getattr(subprocess.Popen, "_bw_shim", False):
        return
    base = subprocess.Popen

    class BwPopen(base):
        _bw_shim = True

        def __init__(self, args, *a, **kw):
            super().__init__(rewrite_cmd(args), *a, **kw)

    subprocess.Popen = BwPopen


def _fix_std_streams():
    """a windowed exe started with pipes: reconnect sys.stdout/stderr to them so the parent sees the output"""
    for name, fd, h in (("stdout", 1, -11), ("stderr", 2, -12)):
        if getattr(sys, name) is not None:
            continue
        stream = None
        try:
            stream = open(fd, "w", encoding="utf-8", errors="replace", closefd=False)
            stream.write("")
            stream.flush()
        except (OSError, ValueError):
            stream = None
            try:
                import ctypes
                import msvcrt
                hnd = ctypes.windll.kernel32.GetStdHandle(h)
                if hnd not in (0, -1, None):
                    stream = open(msvcrt.open_osfhandle(hnd, os.O_WRONLY), "w", encoding="utf-8", errors="replace")
            except (OSError, ValueError, AttributeError, ImportError):
                stream = None
        setattr(sys, name, stream if stream is not None else open(os.devnull, "w"))


def _run_child(args):
    """emulate 'python [flags] (-c code | -m mod | script) args' inside the exe; never returns"""
    import runpy
    import traceback
    _fix_std_streams()
    code = 0
    try:
        while args and args[0].startswith("-") and args[0] not in ("-c", "-m", "-"):
            a = args.pop(0)
            if a.startswith("-0") or a in ("--list", "--list-paths"):
                sys.exit(0)  # py -0p: no other Pythons to list here
            if a in ("-X", "-W") and args:
                args.pop(0)
        if not args:
            sys.exit(0)
        if args[0] == "-c":
            sys.argv = ["-c"] + args[2:]
            g = {"__name__": "__main__"}
            exec(compile(args[1] if len(args) > 1 else "", "<string>", "exec"), g)
        elif args[0] == "-m":
            sys.argv = [args[1]] + args[2:]
            runpy.run_module(args[1], run_name="__main__", alter_sys=True)
        else:
            script = os.path.abspath(args[0])
            inner = os.path.join(getattr(sys, "_MEIPASS", ""), os.path.basename(script))
            packed = _packed_copy(script)
            if not packed and (os.environ.get("BW_TOOLS_RUN_BUNDLED") or not os.path.isfile(script)) and os.path.isfile(inner):
                packed = inner  # tests: run the copy packed inside this exe
            script = real_file(packed) if packed else script
            sys.argv = [script] + args[1:]
            sys.path.insert(0, os.path.dirname(script))
            if packed:      # 12-22: the packed code, but it knows its real folder
                import types
                main = sys.modules["__main__"] = types.ModuleType("__main__")
                main.__file__ = script
                with open(packed, "rb") as f:
                    exec(compile(f.read(), script, "exec"), main.__dict__)
            else:
                runpy.run_path(script, run_name="__main__")
    except SystemExit as e:
        c = e.code
        code = c if isinstance(c, int) else (0 if c is None else 1)
        if not isinstance(c, (int, type(None))):
            print(c, file=sys.stderr)
    except PathMissing as e:
        print(str(e), file=sys.stderr)
        code = 2
    except BaseException:  # noqa: BLE001
        traceback.print_exc()
        code = 1
    for s in (sys.stdout, sys.stderr):
        try:
            s.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(code)


_REAL_TOOLS = None      # <project>\tools, looked up once: the finder below must not read settings (that imports, which asks the finder again)


def real_file(path):
    """12-22: inside an EXE a tool's __file__ is in a temporary unpack folder, so the folder above that was taken for the project: saved work of
    several makers was not found and new work went to TEMP. -> the same file in the project's tools folder, when it is there"""
    global _REAL_TOOLS
    base = getattr(sys, "_MEIPASS", "")
    if not frozen() or not base:
        return path
    try:
        if _REAL_TOOLS is None:
            _REAL_TOOLS = os.path.join(workbench(), "tools")
        rel = os.path.relpath(os.path.abspath(path), base)
        if rel.startswith("..") or os.path.isabs(rel):
            return path
        rel = rel[:-1] if rel.lower().endswith(".pyc") else rel
        if rel.lower().endswith((".py", ".pyw")):
            for real in (os.path.join(_REAL_TOOLS, rel), os.path.join(_REAL_TOOLS, rel + "w")):     # in an EXE the main program x.pyw is called x.py
                if os.path.isfile(real):
                    return real
        return path
    except (OSError, ValueError, TypeError, PathMissing):
        return path


def _packed_copy(script):
    """a helper script by its place in the project or in the unpack folder -> the copy inside this EXE (it fits the packed modules), or None"""
    base = getattr(sys, "_MEIPASS", "")
    for root in (base, _REAL_TOOLS):
        try:
            rel = os.path.relpath(script, root) if root else ".."
        except ValueError:                                  # an other drive
            continue
        inner = os.path.join(base, rel)
        if not rel.startswith("..") and os.path.isfile(inner):
            return inner
    return None


import importlib.machinery  # noqa: E402 - before the finder below: it must not import anything itself


class _PackedFirst:
    """the packed modules are used (never an other version from the disk), but each knows its real place"""

    @staticmethod
    def find_spec(name, path=None, target=None):
        spec = importlib.machinery.PathFinder.find_spec(name, [sys._MEIPASS] if path is None else path)
        real = real_file(spec.origin) if spec is not None and spec.has_location and spec.origin else None
        if not real or real == spec.origin:
            return None
        spec.origin = real
        return spec


def _use_real_files():
    global _REAL_TOOLS
    _REAL_TOOLS = None
    real_file(os.path.join(getattr(sys, "_MEIPASS", ""), "bw_paths.py"))     # the lookup, before the finder is in
    if _REAL_TOOLS and os.path.isdir(_REAL_TOOLS) and not any(f is _PackedFirst for f in sys.meta_path):
        sys.meta_path.insert(0, _PackedFirst)


def _excepthook_for_gui(title):
    """an uncaught PathMissing in a packaged tool = a message box, not a silent crash"""
    old = sys.excepthook

    def hook(t, v, tb):
        if isinstance(v, PathMissing):
            show_missing(v, title)
            return
        old(t, v, tb)
    sys.excepthook = hook
    try:
        import tkinter as tk
        orig = tk.Tk.report_callback_exception

        def rce(self, t, v, tb):
            if isinstance(v, PathMissing):
                show_missing(v, title, parent=self)
                return
            orig(self, t, v, tb)
        tk.Tk.report_callback_exception = rce
    except Exception:  # noqa: BLE001
        pass


def boot(app_title=None):
    """called by the PyInstaller runtime hook before the tool's own code"""
    if not frozen():
        return
    base = getattr(sys, "_MEIPASS", "")
    for var, sub in (("TCL_LIBRARY", "_tcl_data"), ("TK_LIBRARY", "_tk_data")):  # our hook runs before PyInstaller's tkinter one
        if os.path.isdir(os.path.join(base, sub)):
            os.environ[var] = os.path.join(base, sub)
    _install_subprocess_shim()
    argv = sys.argv[1:]
    if argv and argv[0] == "--bw-run":
        _use_real_files()
        _run_child(argv[1:])
    _exe_icon_for_windows()
    title = app_title or os.path.splitext(os.path.basename(sys.executable))[0]
    try:                                                                   # 12-22: one look for every tool (bw_ui.py; off with --classic)
        import bw_ui
        bw_ui.install(title)
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
    _excepthook_for_gui(title)
    force = "--settings" in argv
    if force:
        sys.argv = [a for a in sys.argv if a != "--settings"]
    if (force or setup_needed()) and not os.environ.get("BW_TOOLS_NO_PROMPT"):
        if not ask_folders(title) and setup_needed():
            try:
                from tkinter import messagebox
                import tkinter as tk
                r = tk.Tk()
                r.withdraw()
                messagebox.showinfo(title, "No folders saved. Using the defaults:\n\nBO7 Kronos: %s\nWorkbench: %s\n"
                                    "Work folder: %s\n\nTools that need BO7 Kronos will say so."
                                    % (kronos_root(), workbench(), work_dir()), parent=r)
                r.destroy()
            except Exception:  # noqa: BLE001
                pass
    os.environ.setdefault("BW_TOOLS_EXE", sys.executable)
    _use_real_files()                                                       # last: the question above can change the folders


def _exe_icon_for_windows():
    """tool windows show the exe's own icon instead of the Tk feather"""
    try:
        import tkinter as tk
        if getattr(tk.Tk, "_bw_icon", False):
            return
        orig = tk.Tk.__init__

        def init(self, *a, **kw):
            orig(self, *a, **kw)
            try:
                self.iconbitmap(default=sys.executable)
            except Exception:  # noqa: BLE001
                pass
        tk.Tk.__init__ = init
        tk.Tk._bw_icon = True
    except Exception:  # noqa: BLE001
        pass


def summary():
    rows = [("config", settings_file() + ("" if config_exists() else "  (not written yet)"))]
    for k in ("kronos_root", "kronos", "workbench", "work_dir", "staging", "backups", "logs", "map_export", "publish",
              "drive_zip_script", "drive_dir", "group_chat", "bo3_project", "bo3_root", "bo3_tools_root",
              "voices_root", "voices_work", "voices", "portraits", "bo7_dump", "graywolf_out", "bo3_pack", "acts",
              "graywolf", "bo7_install", "python312", "port_doctor"):
        v = globals()[k]()
        rows.append((k, v if v else "(off)"))
    return rows


if __name__ == "__main__":
    if "--setup" in sys.argv:
        ask_folders("Blackwing Tools")
    elif "--paths" in sys.argv:
        paths_dialog()
    for k, v in summary():
        print("%-17s %s" % (k, v))
