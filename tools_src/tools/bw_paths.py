"""Blackwing tools: shared folder settings (main pc helper TOOLS EXE, 11-29).

Every tool asks this module for its folders instead of hard-coding C:\\BO7 Kronos etc.

  kronos_root()  C:\\BO7 Kronos                  (the folder that holds cod25)
  cod25()        <kronos_root>\\cod25
  kronos()       <kronos_root>\\cod25\\kronos
  workbench()    blackwing_bo7_prototype         (the data / workbench folder: data\\, tools\\, lua\\ ...)
  backups()      D:\\zm_bo7_backups if D: exists, else <workbench>\\Backups
  acts()         acts.exe next to the exe, then in Kronos (cod25\\kronos\\tools), then the configured path; None if missing
  voices(), portraits(), bo3_project(), drive_zip_script()   optional extras (callers check that they exist)

Settings live in %APPDATA%\\BlackwingTools\\settings.json (env BW_TOOLS_SETTINGS = another file, for tests).
Run as plain .py/.pyw: no prompt ever; the defaults are the same paths the tools always used.
Run as a packaged .exe (PyInstaller): boot() (called from the runtime hook before the tool starts) asks once
"Where is your BO7 Kronos folder?" + the workbench folder, and makes "py -3.12 x.py" / [sys.executable, x.py]
subprocess calls run inside the exe itself (it carries Python 3.12 + Pillow + lupa).
Start an exe with --settings to see the folder questions again.
"""
import json
import os
import sys

APP_DIR_NAME = "BlackwingTools"
DEFAULT_KRONOS_ROOT = r"C:\BO7 Kronos"
_HERE = os.path.dirname(os.path.abspath(__file__))
_cache = None


def frozen():
    return bool(getattr(sys, "frozen", False))


def exe_dir():
    """folder of the running .exe (packaged) or of this tools folder (plain Python)"""
    return os.path.dirname(os.path.abspath(sys.executable)) if frozen() else _HERE


def settings_file():
    p = os.environ.get("BW_TOOLS_SETTINGS")
    if p:
        return p
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_DIR_NAME, "settings.json")


def load(refresh=False):
    global _cache
    if _cache is None or refresh:
        try:
            with open(settings_file(), encoding="utf-8-sig") as fh:
                d = json.load(fh)
            _cache = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            _cache = {}
    return _cache


def save(d):
    global _cache
    p = settings_file()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=2)
    os.replace(tmp, p)
    _cache = dict(d)


def _get(key):
    v = os.environ.get("BW_" + key.upper())
    if v:
        return v
    v = load().get(key)
    return v if isinstance(v, str) and v.strip() else None


def normalize_kronos_root(p):
    """accept C:\\BO7 Kronos, ...\\cod25 or ...\\cod25\\kronos and return the folder that holds cod25"""
    if not p:
        return p
    p = os.path.normpath(p)
    low = [s.lower() for s in p.split(os.sep)]
    if len(low) >= 2 and low[-1] == "kronos" and low[-2] == "cod25":
        return os.path.dirname(os.path.dirname(p))
    if low and low[-1] == "cod25":
        return os.path.dirname(p)
    return p


def kronos_root():
    return normalize_kronos_root(_get("kronos_root")) or DEFAULT_KRONOS_ROOT


def cod25():
    return os.path.join(kronos_root(), "cod25")


def kronos():
    return os.path.join(cod25(), "kronos")


def _looks_like_workbench(p):
    return bool(p) and os.path.isdir(os.path.join(p, "data")) and (
        os.path.isdir(os.path.join(p, "lua")) or os.path.isdir(os.path.join(p, "tools")))


def default_workbench():
    """next to the exe (or one folder up when the exe sits in tools\\), else <kronos_root>\\blackwing_bo7_prototype"""
    if not frozen():
        return os.path.dirname(_HERE)
    for c in (exe_dir(), os.path.dirname(exe_dir())):
        if _looks_like_workbench(c):
            return c
    return os.path.join(kronos_root(), "blackwing_bo7_prototype")


def workbench():
    if not frozen():
        # plain Python: the tools folder sits inside the workbench, exactly as before
        return os.environ.get("BW_WORKBENCH") or os.path.dirname(_HERE)
    return _get("workbench") or default_workbench()


def backups():
    v = _get("backups")
    if v:
        return v
    if os.path.isdir("D:\\"):
        return r"D:\zm_bo7_backups"
    return os.path.join(workbench(), "Backups")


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


ACTS_MISSING_NOTE = "checks limited: acts.exe not found (GSC compile check skipped)"


def menu_gsc_src(kronos_dir=None):
    """editable per-file GSC sources of mods\\blackwing_menu (GSC 64 LIMIT, 11-29): <kronos>\\mods\\blackwing_menu\\gsc_src.
    Kronos loads at most 64 custom scripts per match and only reads a mod's scripts\\ folder, so scripts\\ holds just
    the zm_bwb_*.gsc bundles that tools\\gsc_bundle.py builds from these files. Makers read/write here, then run
    gsc_bundle.py install (One-Click Release and the Studio 'GSC Bundler' button run it too)."""
    return os.path.join(kronos_dir or kronos(), "mods", "blackwing_menu", "gsc_src")


def voices():
    return _get("voices") or r"E:\zm_bo7_voices\packs_v2"


def portraits():
    return _get("portraits") or r"E:\zm_bo7_portraits"


def bo3_project():
    return _get("bo3_project") or os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak",
                                               "zm_battlefront_outbreak")


def drive_zip_script():
    return _get("drive_zip_script") or r"D:\zm_bo7_publish\make_drive_zip.py"


# ---------------------------------------------------------------- packaged exe only -------------------------------

def setup_needed():
    d = load()
    return not (d.get("kronos_root") and d.get("workbench"))


def ask_folders(app_title="Blackwing Tools"):
    """first-run window: BO7 Kronos folder + workbench folder. Returns True when saved."""
    import tkinter as tk
    from tkinter import filedialog, messagebox
    d = dict(load())
    kr = d.get("kronos_root") or (DEFAULT_KRONOS_ROOT if os.path.isdir(DEFAULT_KRONOS_ROOT) else "")
    wb = d.get("workbench") or default_workbench()
    BG, CARD, FG, DIM = "#14161c", "#1f232d", "#f2f4f8", "#9aa3b5"
    root = tk.Tk()
    root.title(app_title + " - folders")
    root.configure(bg=BG)
    root.resizable(False, False)
    res = {"ok": False}
    v_kr, v_wb = tk.StringVar(value=kr), tk.StringVar(value=wb)

    def row(label, hint, var, title):
        f = tk.Frame(root, bg=CARD)
        f.pack(fill="x", padx=16, pady=6)
        tk.Label(f, text=label, bg=CARD, fg=FG, font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
        tk.Label(f, text=hint, bg=CARD, fg=DIM, font=("Segoe UI", 9), justify="left").pack(anchor="w", padx=10)
        line = tk.Frame(f, bg=CARD)
        line.pack(fill="x", padx=10, pady=(4, 10))
        tk.Entry(line, textvariable=var, width=62, font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True)

        def browse():
            p = filedialog.askdirectory(parent=root, title=title, initialdir=var.get() or "C:\\")
            if p:
                var.set(os.path.normpath(p))
        tk.Button(line, text="Browse...", command=browse, bg="#3a4056", fg="white", bd=0,
                  font=("Segoe UI", 10, "bold")).pack(side="left", padx=(6, 0), ipadx=6)

    tk.Label(root, text="First run: where are your folders?", bg=BG, fg=FG,
             font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
    tk.Label(root, text="Saved in " + settings_file() + "  (start the tool with --settings to change it later)",
             bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", padx=16)
    row("Where is your BO7 Kronos folder?", "The folder that holds cod25\\kronos (for example C:\\BO7 Kronos).",
        v_kr, "Where is your BO7 Kronos folder?")
    row("Where is the data / workbench folder?",
        "blackwing_bo7_prototype: the folder with data\\, lua\\ and tools\\ inside.", v_wb,
        "Where is the data / workbench folder?")

    def ok():
        k = normalize_kronos_root(v_kr.get().strip())
        w = os.path.normpath(v_wb.get().strip()) if v_wb.get().strip() else ""
        probs = []
        if not k or not os.path.isdir(os.path.join(k, "cod25", "kronos")):
            probs.append("No cod25\\kronos folder inside:\n  %s" % (k or "(empty)"))
        if not w or not os.path.isdir(os.path.join(w, "data")):
            probs.append("No data folder inside:\n  %s" % (w or "(empty)"))
        if probs and not messagebox.askyesno(app_title, "\n\n".join(probs) + "\n\nUse these folders anyway?",
                                             parent=root):
            return
        d.update(kronos_root=k, workbench=w)
        save(d)
        res["ok"] = True
        root.destroy()

    bar = tk.Frame(root, bg=BG)
    bar.pack(fill="x", padx=16, pady=(6, 14))
    tk.Button(bar, text="Save", command=ok, bg="#2a7a4b", fg="white", bd=0, width=12,
              font=("Segoe UI", 11, "bold")).pack(side="right", ipady=4)
    tk.Button(bar, text="Cancel", command=root.destroy, bg="#3a4056", fg="white", bd=0, width=10,
              font=("Segoe UI", 11, "bold")).pack(side="right", padx=8, ipady=4)
    root.bind("<Return>", lambda e: ok())
    auto = os.environ.get("BW_TOOLS_AUTOSAVE_FIRSTRUN")  # automated tests: press Save after N seconds
    if auto:
        root.after(int(float(auto) * 1000), ok)
    root.mainloop()
    return res["ok"]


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
            if (os.environ.get("BW_TOOLS_RUN_BUNDLED") or not os.path.isfile(script)) and os.path.isfile(inner):
                script = inner  # tests: run the copy packed inside this exe
            sys.argv = [script] + args[1:]
            sys.path.insert(0, os.path.dirname(script))
            runpy.run_path(script, run_name="__main__")
    except SystemExit as e:
        c = e.code
        code = c if isinstance(c, int) else (0 if c is None else 1)
        if not isinstance(c, (int, type(None))):
            print(c, file=sys.stderr)
    except BaseException:  # noqa: BLE001
        traceback.print_exc()
        code = 1
    for s in (sys.stdout, sys.stderr):
        try:
            s.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(code)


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
        _run_child(argv[1:])
    _exe_icon_for_windows()
    title = app_title or os.path.splitext(os.path.basename(sys.executable))[0]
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
                messagebox.showinfo(title, "No folders saved. Using the defaults:\n\nBO7 Kronos: %s\nWorkbench: %s"
                                    % (kronos_root(), workbench()), parent=r)
                r.destroy()
            except Exception:  # noqa: BLE001
                pass
    os.environ.setdefault("BW_TOOLS_EXE", sys.executable)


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


if __name__ == "__main__":
    for k in ("kronos_root", "kronos", "workbench", "backups", "acts", "voices", "portraits", "bo3_project",
              "drive_zip_script", "settings_file"):
        print("%-17s %s" % (k, globals()[k]()))
