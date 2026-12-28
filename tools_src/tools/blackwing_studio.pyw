"""BLACKWING STUDIO - one window with every Blackwing BO7 tool (main pc helper BLACKWING STUDIO, 11-29).

Double-click. tkinter only (standard library).
- Left: every tool from tools\\registry\\*.json, grouped into shared workspaces. A new registry
  file shows up by itself (the folder is re-read every few seconds); no code change needed.
  Click a tool = it opens as its OWN program (a crash there never closes the Studio):
    packaged:  the tool's own .exe next to this .exe (exe_name), else its .pyw from the workbench run by this exe
    from source: the tool's .pyw with Python 3.12 (pythonw, no console)
- Top: BO7 running or not (process cod25-cod; read only, this window never starts or stops the game), every test
  switch with ON / OFF, Release check, Open Backups.
- Switches page: the old Control Panel (options per switch, last test results, game log folder).
Switch scripts are run as  py -3 -I <script> on|off|status  (the packaged exe runs them inside itself).

    blackwing_studio.pyw [--page workspaces|switches|games] [--list]
    --list prints the registry as the Studio sees it
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import contextlib
import io
import json
import os
import re
import runpy
import subprocess
import sys
import threading
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, TOOLS)
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
except Exception:  # noqa: BLE001
    bw_paths = None
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    WORKBENCH = os.path.dirname(TOOLS)
FROZEN = bool(getattr(sys, "frozen", False))
LIVE_TOOLS = os.path.join(WORKBENCH, "tools")
LOGDIR = os.path.join(KRONOS, "logs")
NOFLAGS = 0x08000000 if os.name == "nt" else 0
BO7_PROCESS = "cod25-cod"
CATEGORIES = [("maps", "MAPS"), ("content", "CONTENT"), ("test", "TEST"), ("release", "RELEASE")]
APP = "Blackwing Studio"

# Similar tools are presented as one Studio workspace while keeping their existing
# registry IDs, source files, and standalone launch paths intact.
WORKSPACE_GROUPS = [
    {
        "id": "maps", "title": "Maps & Rooms",
        "description": "Create or import a map, edit it in the shared map project, resolve props, inspect readiness, then prepare a test.",
        "categories": ["maps"],
        "ids": ["map_maker", "studio_2d3d", "map_import_wizard", "room_kits", "map_budget",
                "map_port_readiness", "map_pick", "door_debris_maker", "bo3_map_checker",
                "bo3_project_fixes", "harvest_barn_comparison", "harvest_prop_preview",
                "harvest_prop_validator", "harvest_prop_writer"],
        "flow": ["map_import_wizard", "map_maker", "asset_hub", "map_port_readiness", "map_test_tools"],
    },
    {
        "id": "assets", "title": "Assets & Materials",
        "description": "Find, import, inspect, prepare, and organize models, textures, materials, audio, and skin packages.",
        "ids": ["asset_browser", "asset_hub", "texture_tool", "bo3_asset_port", "model_viewer", "bo3_model_emit"],
        "flow": ["asset_browser", "asset_hub", "texture_tool", "model_viewer", "bo3_asset_port"],
    },
    {
        "id": "transfer", "title": "Copy, Paste & Port",
        "description": "Choose source and destination games, copy supported content, resolve dependencies, and prepare the destination package.",
        "ids": ["cod_clipboard", "cross_porter", "bo3_to_bo7_offline_converter", "export_to_bo3"],
        "flow": ["cod_clipboard", "cross_porter", "bo3_to_bo7_offline_converter", "export_to_bo3"],
    },
    {
        "id": "build", "title": "Build & Runtime",
        "description": "Use the existing asset, world, and gameplay build stages, then check backend capability before any launch action.",
        "ids": ["blackwing_client_builder", "custom_ff_maker", "bo7_asset_compiler", "bo7_world_compiler",
                "bo7_gameplay_compiler", "bo7_runtime_loader", "bo7_model_loader_bridge",
                "native_asset_bridge", "loader_handoff"],
        "flow": ["bo7_asset_compiler", "bo7_world_compiler", "bo7_gameplay_compiler",
                 "bo7_runtime_loader", "blackwing_client_builder"],
    },
    {
        "id": "create", "title": "Creators & Gameplay",
        "description": "Open the existing focused editors for weapons, characters, enemies, perks, menus, sounds, and Zombies gameplay.",
        "categories": ["content", "weapons"],
        "flow": ["weapon_maker", "character_maker", "enemy_maker", "ee_maker", "round_maker"],
    },
    {
        "id": "quality", "title": "Testing, Recovery & Release",
        "description": "Run the existing checks, inspect logs, preserve backups, review project history, and prepare releases.",
        "categories": ["test", "release"],
        "ids": ["visual_fidelity"],
        "flow": ["visual_fidelity", "bo3_map_checker", "bo3_project_fixes", "test_everything", "log_doctor", "backup_manager"],
    },
]


def tool_dirs():
    """live workbench tools first (newest scripts + registry), then the copies packed inside the exe"""
    out = []
    for d in (LIVE_TOOLS, TOOLS):
        if os.path.isdir(d) and os.path.normcase(d) not in [os.path.normcase(x) for x in out]:
            out.append(d)
    return out


# ------------------------------------------------------------------ registry
def _lenient_json(text):
    """registry files are hand-written: accept single backslashes in paths (double or single backslash both work)"""
    try:
        d = json.loads(text)
        if not _has_ctrl(d):
            return d
    except ValueError:
        pass
    fixed = re.sub(r'\\\\|\\"|\\u[0-9a-fA-F]{4}|\\', lambda m: m.group(0) if len(m.group(0)) > 1 else "\\\\", text)
    return json.loads(fixed)


def _has_ctrl(d):
    """a path written with a single backslash before r / t / b / f parses as valid JSON with a carriage return in it: reparse those leniently"""
    if isinstance(d, dict):
        return any(_has_ctrl(v) for v in d.values())
    if isinstance(d, list):
        return any(_has_ctrl(v) for v in d)
    return isinstance(d, str) and any(c in d for c in "\r\t\b\f")


def norm_path(p):
    return (p or "").replace("/", os.sep).replace("\\", os.sep)


def registry_dirs():
    return [os.path.join(d, "registry") for d in tool_dirs() if os.path.isdir(os.path.join(d, "registry"))]


def load_registry():
    """-> (entries sorted by category + name, problems). The first folder that has an id wins."""
    seen, out, problems = set(), [], []
    for rd in registry_dirs():
        for fn in sorted(os.listdir(rd)):
            if not fn.lower().endswith(".json"):
                continue
            p = os.path.join(rd, fn)
            try:
                with open(p, encoding="utf-8-sig") as fh:
                    d = _lenient_json(fh.read())
            except (OSError, ValueError) as e:
                problems.append("%s: %s" % (fn, e))
                continue
            if not isinstance(d, dict):
                problems.append("%s: not a JSON object" % fn)
                continue
            tid = str(d.get("id") or fn[:-5])
            if tid in seen:
                continue
            seen.add(tid)
            d["id"] = tid
            d.setdefault("name", tid)
            d["category"] = str(d.get("category") or "other").lower()
            d["_file"] = p
            d["script"] = norm_path(d.get("script"))
            if d.get("icon"):
                d["icon"] = norm_path(d["icon"])
            out.append(d)
    order = {c: i for i, (c, _t) in enumerate(CATEGORIES)}
    out.sort(key=lambda d: (order.get(d["category"], 99), d["category"], d["name"].lower()))
    return out, problems


def registry_stamp():
    st = []
    for rd in registry_dirs():
        try:
            for fn in os.listdir(rd):
                if fn.lower().endswith(".json"):
                    st.append((rd, fn, os.path.getmtime(os.path.join(rd, fn))))
        except OSError:
            pass
    return tuple(sorted(st))


def script_path(entry):
    s = entry.get("script") or ""
    if not s:
        return None
    cands = [s] if os.path.isabs(s) else [os.path.join(WORKBENCH, s)]
    if not os.path.isabs(s):
        cands += [os.path.join(d, os.path.basename(s)) for d in tool_dirs()]
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


GUIDES = os.path.join(WORKBENCH, "docs", "tool_guides")   # 12-01: Muse's how-to pages (docs\tool_guides\pages\*.md)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")


def guide_path(entry):
    """the how-to page for a registry entry: its "guide" key, else a page named after the tool (name / id slug)"""
    cands = []
    if entry.get("guide"):
        g = entry["guide"]
        cands.append(g if os.path.isabs(g) else os.path.join(WORKBENCH, g))
    name = re.sub(r"\(.*?\)", "", str(entry.get("name") or ""))
    alias = {"perk_maker": "augments-maker", "gum_maker": "gobble-gum-maker",
             "harvest_prop_validator": "harvest-barrel-validator"}.get(entry.get("id"))
    for s in (alias, _slug(name), _slug(re.sub(r"(?i)^blackwing\s+", "", name)), _slug(entry.get("id"))):
        if s:
            cands.append(os.path.join(GUIDES, "pages", s + ".md"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def exe_dirs():
    out = []
    if FROZEN:
        out.append(os.path.dirname(os.path.abspath(sys.executable)))
    return out


def exe_path(entry):
    name = entry.get("exe_name")
    if not name:
        return None
    for d in exe_dirs():
        p = os.path.join(d, name + ".exe")
        if os.path.isfile(p) and os.path.normcase(p) != os.path.normcase(os.path.abspath(sys.executable)):
            return p
    return None


_PYW = {}


def pythonw312():
    """Python 3.12 (the tools need its Pillow + lupa) without a console window"""
    if "p" in _PYW:
        return _PYW["p"]
    p = None
    if sys.version_info[:2] == (3, 12):
        p = sys.executable
    else:
        try:
            r = subprocess.run(["py", "-3.12", "-c", "import sys; print(sys.executable)"], capture_output=True,
                               text=True, timeout=20, creationflags=NOFLAGS)
            if r.returncode == 0 and r.stdout.strip():
                p = r.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            p = None
    if p:
        w = os.path.join(os.path.dirname(p), "pythonw.exe")
        p = w if os.path.isfile(w) else p
    _PYW["p"] = p or sys.executable
    return _PYW["p"]


def launch_command(entry):
    """-> (argv, cwd, how) or (None, None, why)"""
    sp = script_path(entry)
    if FROZEN:
        ex = exe_path(entry)
        if ex:
            return [ex], os.path.dirname(ex), "its own exe: %s" % ex
        if sp:
            return [sys.executable, "--bw-run", sp], os.path.dirname(sp), "script inside the Studio exe: %s" % sp
        return None, None, "no %s.exe next to the Studio and no script %s" % (entry.get("exe_name"), entry.get("script"))
    if sp:
        return [pythonw312(), sp], os.path.dirname(sp), "Python 3.12: %s" % sp
    return None, None, "script not there yet: %s" % entry.get("script")


def launch(entry, target=None):
    """target = a game label (WaW, CoD4 ...): the tool opens with that Target preselected (env BW_TARGET, read by
    tools\\game_targets.initial_target; 12-01 claude-cod-coverage)"""
    argv, cwd, how = launch_command(entry)
    if not argv:
        return None, how
    env = dict(os.environ)
    env.pop("BW_TARGET", None)
    if target:
        env["BW_TARGET"] = target
        how += "  [Target %s]" % target
    try:
        p = subprocess.Popen(argv, cwd=cwd, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, env=env)
        return p, how
    except OSError as e:
        return None, "could not start (%s): %s" % (how, e)


# ------------------------------------------------------------------ switches
# key, title, description, script candidates, on args, options (name, label, default, kind)
BUILTIN_SWITCHES = [
    dict(key="testmode", title="Test Mode", description="God mode + 500k points", scripts=["testmode_switch.py"]),
    dict(key="selftest", title="Self-test", description="Menu checks + in-match tour", scripts=["selftest_switch.py"],
         options=[("noclaim", "no pass claim (--no-pass-claim)", True, "flag:--no-pass-claim")]),
    dict(key="perktest", title="Perk test", description="Tests every perk", scripts=["perktest_switch.py"],
         options=[("mode", ("quick", "full"), "quick", "choice:--")]),
    dict(key="weapontest", title="Weapon test", description="Weapon Maker test match", scripts=["weapontest_switch.py"]),
    dict(key="geoprobe", title="Wall test (geo probe)", description="Probes map walls/geometry",
         scripts=["geoprobe_switch.py"]),
    dict(key="harvest", title="Harvest test map", description="Harvest Feast test pack (Map Maker)",
         scripts=["harvest_pack.py", "harvest_pack_switch.py", "harvestpack_switch.py", "harvest_switch.py"],
         options=[("debug", "on-screen progress lines (--debug)", False, "flag:--debug")]),
    dict(key="modetest", title="Mode test", description="Next match plays the Mode Maker mode tested last",
         scripts=["modetest_switch.py"], on_args=["on", "--last"]),
    dict(key="eetest", title="Easter egg test", description="Next match runs the map's EE from step 1 with markers",
         scripts=["ee_switch.py"]),
    dict(key="relics", title="Relic test", description="Relic Maker picker rows + store run=1",
         scripts=["relic_maker_core.py"]),
    dict(key="gums", title="GobbleGum test", description="Gums on at the next match start (+actionslot 4)",
         scripts=["gum_core.py"], on_args=["--test", "on"], off_args=["--test", "off"],
         status_args=["--test", "status"]),
    dict(key="enemies", title="Enemy test", description="Enemy Maker zombie types + special rounds next match",
         scripts=["enemy_build.py"], on_args=["switch", "on"], off_args=["switch", "off"],
         status_args=["switch", "status"]),
    dict(key="soundhooks", title="Sound hooks", description="Sound Maker GSC hooks (round / boss / box sounds)",
         scripts=["sound_maker_core.py"], on_args=["hooks", "on"], off_args=["hooks", "off"],
         status_args=["hooks", "status"]),
]


def parse_switch_text(text):
    """'py -3 tools\\gum_core.py --test on [--key 4] | --test off | --test status (store ...)' -> switch dict"""
    m = re.search(r"([^\s\"']+\.pyw?)\s+(.*)", text or "")
    if not m:
        return None
    rest = re.sub(r"\[[^\]]*\]|\([^)]*\)|<[^>]*>", " ", m.group(2))
    parts = [p.split() for p in rest.split("|")]
    prefix, got = [], {}
    for toks in parts:
        for word in ("on", "off", "status"):
            if word in toks:
                i = toks.index(word)
                if word == "on" and i:
                    prefix = toks[:i]
                got[word] = (toks[:i] or prefix) + [word]
                break
    if "on" not in got or "off" not in got:
        return None
    return dict(script=m.group(1), on_args=got["on"], off_args=got["off"],
                status_args=got.get("status", prefix + ["status"]))


def switches_from(entries):
    """built-ins, then every registry "switch": {key, title, description, script, on_args, off_args, status_args}
    (a switch written as one command line, "py -3 tools\\x.py on|off|status", works too)"""
    out = [dict(s) for s in BUILTIN_SWITCHES]
    by = {s["key"]: s for s in out}
    for e in entries:
        sw = e.get("switch")
        if isinstance(sw, str):
            sw = parse_switch_text(sw)
        if not isinstance(sw, dict) or not sw.get("script"):
            continue
        key = str(sw.get("key") or e["id"])
        scr0 = os.path.basename(norm_path(sw["script"])).lower()
        same = [s for s in out if scr0 in [x.lower() for x in s.get("scripts", [])]]
        cur = by.get(key) or (same[0] if same else None)
        if cur is None:
            cur = dict(key=key, title=sw.get("title") or e["name"], description=sw.get("description") or "",
                       scripts=[])
            out.append(cur)
            by[key] = cur
        scr = os.path.basename(norm_path(sw["script"]))
        cur["scripts"] = [scr] + [x for x in cur.get("scripts", []) if x != scr]
        for k in ("title", "description"):
            if sw.get(k):
                cur[k] = sw[k]
        for k in ("on_args", "off_args", "status_args"):
            if isinstance(sw.get(k), list):
                cur[k] = [str(a) for a in sw[k]]
        cur["tool"] = e["name"]
    for s in out:
        s.setdefault("options", [])
        s.setdefault("on_args", ["on"])
        s.setdefault("off_args", ["off"])
        s.setdefault("status_args", ["status"])
    return out


def find_script(cands):
    for d in tool_dirs():
        for c in cands:
            p = os.path.join(d, c)
            if os.path.isfile(p):
                return p
    return None


def run_script(path, args, timeout=90):
    try:
        r = subprocess.run(["py", "-3", "-I", path] + list(args), capture_output=True, text=True,
                           timeout=timeout, creationflags=NOFLAGS, errors="replace", cwd=os.path.dirname(path))
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:  # noqa: BLE001
        return 99, "could not run: %s" % e


_INPROC = threading.Lock()


def run_inprocess(path, args):
    """status calls run inside this process (fast; the packaged exe would unpack itself for every call)"""
    with _INPROC:
        buf = io.StringIO()
        old_argv, old_path = sys.argv, list(sys.path)
        code = 0
        try:
            sys.argv = [path] + list(args)
            sys.path.insert(0, os.path.dirname(path))
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    runpy.run_path(path, run_name="__main__")
                except SystemExit as e:
                    code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        except BaseException as e:  # noqa: BLE001
            code = 98
            buf.write("\nstatus failed: %r" % e)
        finally:
            sys.argv = old_argv
            sys.path[:] = old_path
        return code, buf.getvalue()


def parse_status(text):
    """Return 'ON', 'OFF' or '?'. Any ON line (main trigger or leftover file) means ON."""
    states = []
    for m in re.finditer(r"""['"](on|run)['"]\s*:\s*['"]?(\d)""", text):  # {'on': '0', ...} printed by a core
        states.append("ON" if m.group(2) != "0" else "OFF")
    for line in text.splitlines():
        l = line.strip()
        if re.search(r"(results?|last)\b", l, re.I) and not re.search(r"(:|=)\s*(ON|OFF)\b", l):
            continue
        if re.match(r"^(dvar|in the game|log|progress|loader dbg|picker lua|gsc)\b", l, re.I):
            continue
        m = re.search(r"(?::|=)\s*(ON|OFF|ENABLED|DISABLED|ACTIVE|INACTIVE)\b", l, re.I)
        if not m:
            m = re.match(r"^(?:\w[\w ./-]*?\s+)?(ON|OFF)\b", l)
        if m:
            v = m.group(1).upper()
            states.append("ON" if v in ("ON", "ENABLED", "ACTIVE") else "OFF")
    if not states:
        return "?"
    return "ON" if "ON" in states else "OFF"


def get_status(sw):
    p = find_script(sw["scripts"])
    if not p:
        return "MISSING", ""
    rc, out = run_inprocess(p, sw["status_args"])
    if rc == 98:  # could not run inside: try a separate Python
        rc, out = run_script(p, sw["status_args"])
    return parse_status(out), out


def on_args(sw, optvals):
    a = list(sw["on_args"])
    for name, label, default, kind in sw.get("options", []):
        v = optvals.get(name, default)
        if kind.startswith("flag:") and v:
            a.append(kind[5:])
        elif kind.startswith("choice:"):
            a.append(kind[7:] + str(v))
    return a


def set_switch(sw, on, optvals):
    p = find_script(sw["scripts"])
    if not p:
        return 1, "not ready: none of %s" % ", ".join(sw["scripts"])
    return run_script(p, on_args(sw, optvals) if on else sw["off_args"])


def results_markdown():
    parts = []
    for n in ("selftest_report.py", "perktest_report.py"):
        p = find_script([n])
        if p:
            rc, out = run_script(p, [])
            parts.append("=== %s ===\n%s" % (n, out.strip() or "(no output)"))
    return "\n\n".join(parts) or "No report scripts found yet."


def release_check():
    p = find_script(["release_check.py"])
    if not p:
        return None, "release_check.py is not there yet."
    return run_script(p, [], 300)


def bo7_running():
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15,
                           creationflags=NOFLAGS, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    for line in r.stdout.splitlines():
        name = line.split(",")[0].strip('"').lower()
        if name.startswith(BO7_PROCESS):
            return True
    return False


def backups_dir():
    if bw_paths is not None:
        try:
            return bw_paths.backups()
        except Exception:  # noqa: BLE001
            pass
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")


# ------------------------------------------------------------------ window
def main(page=None):
    import tkinter as tk
    from tkinter import ttk
    BG, SIDE, CARD, FG, DIM = "#14161c", "#101217", "#1f232d", "#f2f4f8", "#9aa3b5"
    GREEN, RED, AMB, BTN = "#2ecc71", "#e74c3c", "#f0b429", "#3a4056"
    root = tk.Tk()
    root.title(APP)
    root.geometry("1280x860")
    root.minsize(980, 640)
    root.configure(bg=BG)

    def F(s, b=False):
        return ("Segoe UI", s, "bold") if b else ("Segoe UI", s)

    st = dict(entries=[], problems=[], stamp=None, switches=[], sw_state={}, polling=False, busy=False,
              last_launch={}, bo7=None)
    st["entries"], st["problems"] = load_registry()
    st["stamp"] = registry_stamp()
    st["switches"] = switches_from(st["entries"])
    optvars = {}

    # ---------------- top bar
    top = tk.Frame(root, bg=BG)
    top.pack(fill="x", padx=12, pady=(10, 4))
    tk.Label(top, text="BLACKWING STUDIO", bg=BG, fg=FG, font=F(20, True)).pack(side="left")
    bo7_lab = tk.Label(top, text="BO7: ...", bg=CARD, fg=DIM, font=F(12, True), padx=10, pady=4)
    bo7_lab.pack(side="left", padx=14)
    bk_btn = tk.Button(top, text="Open Backups", font=F(11, True), bd=0, bg=BTN, fg="white", padx=10)
    bk_btn.pack(side="right", padx=4, ipady=3)
    rel_btn = tk.Button(top, text="Release check", font=F(11, True), bd=0, bg=BTN, fg="white", padx=10)
    rel_btn.pack(side="right", padx=4, ipady=3)
    games_btn = tk.Button(top, text="Games (per CoD)", font=F(11, True), bd=0, bg="#2a5a8a", fg="white", padx=10)
    games_btn.pack(side="right", padx=4, ipady=3)
    workspaces_btn = tk.Button(top, text="Workspaces", font=F(11, True), bd=0, bg="#465478", fg="white", padx=10)
    workspaces_btn.pack(side="right", padx=4, ipady=3)

    def open_build_and_play():
        from tkinter import filedialog, messagebox
        mp = filedialog.askopenfilename(title="Pick Editable Radiant .map (Mustafar / Blackwing Station)",
                                        filetypes=[("Radiant Map", "*.map"), ("All", "*.*")])
        if not mp:
            return
        try:
            from bo7_native.full_pipeline import run_full_pipeline
            name = os.path.splitext(os.path.basename(mp))[0]
            out = os.path.join(r"D:\zm_bo7_staging\bo7_native_runs", name)
            rep = run_full_pipeline(name, mp, out, src_game="bo3", dst_game="bo7")
            show(json.dumps(rep, indent=2))
            if rep.get("build_and_play_ready"):
                messagebox.showinfo(APP, "Build & Play READY for %s!\nLaunch the target game manually to play." % name)
            else:
                messagebox.showwarning(
                    APP,
                    "Offline 6-stage build finished -> %s\n\n"
                    "Build & Play is LOCKED (%s): BO7 native runtime registration is not yet verified.\n"
                    "Host-map routing is NOT treated as custom map launching."
                    % (out, rep.get("stages", {}).get("runtime_status", "blocked")),
                )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP, "Unified Pipeline failed:\n%s" % exc)

    tk.Button(top, text="Build & Play", font=F(11, True), bd=0, bg="#2a7a4b", fg="white", padx=10,
              command=open_build_and_play).pack(side="right", padx=4, ipady=3)

    def open_standalone_godot():
        from tkinter import messagebox
        godot_exe = r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64.exe"
        launcher = r"D:\zm_bo7_staging\standalone_godot\blackwing_launcher"
        if not os.path.isfile(godot_exe):
            messagebox.showwarning(APP, "Godot 4.3 portable not found at:\n" + godot_exe)
            return
        subprocess.Popen([godot_exe, "--path", launcher])
        show("Launched Blackwing Standalone Galaxy Selector (Godot 4.3).")

    tk.Button(top, text="Play Standalone", font=F(11, True), bd=0, bg="#6b3fa0", fg="white", padx=10,
              command=open_standalone_godot).pack(side="right", padx=4, ipady=3)
    sw_btn = tk.Button(top, text="Switches", font=F(11, True), bd=0, bg=BTN, fg="white", padx=10)
    sw_btn.pack(side="right", padx=4, ipady=3)

    def open_paths():  # PORTABLE TOOLS 11-30: Settings > Paths (every folder the tools use, one config file)
        if bw_paths is None:
            return
        if bw_paths.paths_dialog(root, APP):
            show("Paths saved in %s.\nRestart the Studio (and open tools) to use them." % bw_paths.settings_file())
    tk.Button(top, text="Settings > Paths", font=F(11, True), bd=0, bg=BTN, fg="white", padx=10,
              command=open_paths).pack(side="right", padx=4, ipady=3)
    if bw_paths is not None and not FROZEN and bw_paths.setup_needed():
        root.after(400, lambda: bw_paths.ask_folders(APP, parent=root))  # from source: first-run setup here
    warn = tk.Label(top, text="", bg=BG, fg=DIM, font=F(11, True))
    warn.pack(side="right", padx=10)
    chips_box = tk.Frame(root, bg=BG)
    chips_box.pack(fill="x", padx=12, pady=(0, 6))
    chips = {}

    # ---------------- body: sidebar + page + output
    body = tk.Frame(root, bg=BG)
    body.pack(fill="both", expand=True, padx=12, pady=(0, 10))
    side = tk.Frame(body, bg=SIDE, width=280)
    side.pack(side="left", fill="y")
    side.pack_propagate(False)
    tk.Label(side, text="TOOLS", bg=SIDE, fg=DIM, font=F(10, True)).pack(anchor="w", padx=10, pady=(8, 0))
    sty = ttk.Style(root)
    try:
        sty.theme_use("clam")
    except tk.TclError:
        pass
    sty.configure("BW.Treeview", background=SIDE, fieldbackground=SIDE, foreground=FG, rowheight=24,
                  font=F(11), borderwidth=0)
    sty.map("BW.Treeview", background=[("selected", "#2a3550")], foreground=[("selected", "white")])
    tree = ttk.Treeview(side, style="BW.Treeview", show="tree", selectmode="browse")
    tree.tag_configure("cat", foreground=AMB, font=F(10, True))
    tree.tag_configure("missing", foreground="#5d6475")
    tree.pack(fill="both", expand=True, padx=4, pady=4)
    side_note = tk.Label(side, text="", bg=SIDE, fg=DIM, font=F(9), wraplength=260, justify="left")
    side_note.pack(fill="x", padx=8, pady=(0, 6))

    right = tk.Frame(body, bg=BG)
    right.pack(side="left", fill="both", expand=True, padx=(10, 0))
    page_box = tk.Frame(right, bg=BG)
    page_box.pack(fill="both", expand=True)
    out_txt = tk.Text(right, bg="#0d0f14", fg=FG, font=("Consolas", 10), wrap="word", bd=0, height=9)
    out_txt.pack(fill="x", pady=(6, 0))

    def show(s):
        out_txt.delete("1.0", "end")
        out_txt.insert("end", s)

    # ---------------- pages
    pages = {}

    def page_frame(name):
        for k, f in pages.items():
            f.pack_forget()
        f = pages.get(name)
        if f is None:
            f = tk.Frame(page_box, bg=BG)
            pages[name] = f
        f.pack(fill="both", expand=True)
        return f

    rows = {}

    def build_switch_page():
        f = page_frame("switches")
        for w in f.winfo_children():
            w.destroy()
        rows.clear()
        tk.Label(f, text="TEST SWITCHES", bg=BG, fg=FG, font=F(18, True)).pack(anchor="w")
        tk.Label(f, text="Switches take effect the next time the game starts. Nothing here touches a running game.",
                 bg=BG, fg=DIM, font=F(10)).pack(anchor="w")
        canvas = tk.Canvas(f, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(f, command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True, pady=6)
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units")
                        if pages.get("switches") is not None and pages["switches"].winfo_ismapped() else None)
        for sw in st["switches"]:
            card = tk.Frame(inner, bg=CARD)
            card.pack(fill="x", pady=3)
            left = tk.Frame(card, bg=CARD)
            left.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            tk.Label(left, text=sw["title"], bg=CARD, fg=FG, font=F(14, True), anchor="w").pack(anchor="w")
            desc = sw["description"] + (("   (" + sw["tool"] + ")") if sw.get("tool") else "")
            tk.Label(left, text=desc, bg=CARD, fg=DIM, font=F(10), anchor="w").pack(anchor="w")
            for name, label, default, kind in sw.get("options", []):
                vkey = sw["key"] + "." + name
                if isinstance(label, tuple):
                    v = optvars.setdefault(vkey, tk.StringVar(value=default))
                    fr = tk.Frame(left, bg=CARD)
                    fr.pack(anchor="w")
                    for ch in label:
                        tk.Radiobutton(fr, text=ch, value=ch, variable=v, bg=CARD, fg=FG, selectcolor=BG,
                                       activebackground=CARD, activeforeground=FG, font=F(10)).pack(side="left")
                else:
                    v = optvars.setdefault(vkey, tk.BooleanVar(value=default))
                    tk.Checkbutton(left, text=label, variable=v, bg=CARD, fg=FG, selectcolor=BG,
                                   activebackground=CARD, activeforeground=FG, font=F(10)).pack(anchor="w")
            lab = tk.Label(card, text="...", width=9, bg=CARD, fg=DIM, font=F(16, True))
            lab.pack(side="left", padx=6)
            btn = tk.Button(card, text="...", width=10, font=F(12, True), bd=0, fg="white", bg="#444",
                            command=lambda s=sw: toggle(s))
            btn.pack(side="right", padx=12, pady=8)
            rows[sw["key"]] = dict(card=card, lab=lab, btn=btn)
        bar = tk.Frame(f, bg=BG)
        bar.pack(fill="x")
        tk.Button(bar, text="Show last test results", font=F(11, True), bd=0, bg=BTN, fg="white",
                  command=lambda: show(results_markdown())).pack(side="left", padx=(0, 8), ipady=4)
        tk.Button(bar, text="Open game log folder", font=F(11, True), bd=0, bg=BTN, fg="white",
                  command=open_logs).pack(side="left", padx=8, ipady=4)
        paint()

    def opts_for(sw):
        return {name: optvars[sw["key"] + "." + name].get() if (sw["key"] + "." + name) in optvars else default
                for name, label, default, kind in sw.get("options", [])}

    def build_tool_page(e):
        f = page_frame("tool")
        for w in f.winfo_children():
            w.destroy()
        tk.Label(f, text=e["name"], bg=BG, fg=FG, font=F(20, True), anchor="w").pack(anchor="w")
        tk.Label(f, text=e["category"].upper(), bg=BG, fg=AMB, font=F(10, True)).pack(anchor="w")
        tk.Label(f, text=e.get("description") or "", bg=BG, fg=FG, font=F(11), wraplength=860, justify="left",
                 anchor="w").pack(anchor="w", pady=(6, 10), fill="x")
        argv, cwd, how = launch_command(e)
        info = [("Opens as", how)]
        for k in ("script", "core", "data", "cli", "needs", "runner"):
            if e.get(k):
                info.append((k, e[k] if isinstance(e[k], str) else ", ".join(map(str, e[k]))))
        if isinstance(e.get("switch"), dict):
            info.append(("switch", "%s (%s); shown in the top bar" % (e["switch"].get("title", ""),
                                                                    e["switch"].get("script", ""))))
        elif isinstance(e.get("switch"), str):
            info.append(("switch", e["switch"]))
        info.append(("registry", e["_file"]))
        grid = tk.Frame(f, bg=BG)
        grid.pack(anchor="w", fill="x")
        for i, (k, v) in enumerate(info):
            tk.Label(grid, text=k, bg=BG, fg=DIM, font=F(10, True), anchor="nw").grid(row=i, column=0, sticky="nw",
                                                                                     padx=(0, 10))
            tk.Label(grid, text=v, bg=BG, fg=FG, font=F(10), anchor="w", wraplength=760,
                     justify="left").grid(row=i, column=1, sticky="w")
        bar = tk.Frame(f, bg=BG)
        bar.pack(anchor="w", pady=12)
        tk.Button(bar, text="Open " + e["name"], font=F(12, True), bd=0, bg="#2a7a4b", fg="white", padx=14,
                  state=("normal" if argv else "disabled"),
                  command=lambda: open_tool(e, force=True)).pack(side="left", ipady=5)
        sp = script_path(e)
        if sp:
            tk.Button(bar, text="Show script folder", font=F(11), bd=0, bg=BTN, fg="white", padx=10,
                      command=lambda: startfile(os.path.dirname(sp))).pack(side="left", padx=8, ipady=5)
        gp = guide_path(e)   # 12-01: how-to page (docs\tool_guides)
        if gp:
            tk.Button(bar, text="How-to guide", font=F(11), bd=0, bg=BTN, fg="white", padx=10,
                      command=lambda: startfile(gp)).pack(side="left", padx=8, ipady=5)
        if os.path.isfile(os.path.join(GUIDES, "index.md")):
            tk.Button(bar, text="All tool guides", font=F(11), bd=0, bg=BTN, fg="white", padx=10,
                      command=lambda: startfile(os.path.join(GUIDES, "index.md"))).pack(side="left", padx=8, ipady=5)

    # ---------------- GAMES page: one tab per Call of Duty game (12-01 claude-cod-coverage, data\game_targets.json)
    def build_games_page():
        f = page_frame("games")
        for w in f.winfo_children():
            w.destroy()
        tk.Label(f, text="GAMES", bg=BG, fg=FG, font=F(18, True)).pack(anchor="w")
        tk.Label(f, text="One tab per game: only the tools that can write for it. 'Open' starts the tool with that Target "
                         "already picked. Offline / private modding only - never games with online anti-cheat.",
                 bg=BG, fg=DIM, font=F(10), wraplength=900, justify="left").pack(anchor="w")
        try:
            import game_targets as GT
        except Exception as ex:  # noqa: BLE001
            tk.Label(f, text="game_targets.py not found: %s" % ex, bg=BG, fg=RED, font=F(11)).pack(anchor="w")
            return
        by_id = {e["id"]: e for e in st["entries"]}
        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True, pady=6)
        for g in GT.ORDER:
            t = GT.targets()[g]
            tab = tk.Frame(nb, bg=BG)
            nb.add(tab, text=" %s " % t["label"])
            try:
                s = GT.status(g)
            except Exception as ex:  # noqa: BLE001
                s = {"label": "status unknown (%s)" % ex, "verified": False, "installed": False, "where": ""}
            tk.Label(tab, text=t["title"], bg=BG, fg=FG, font=F(14, True), anchor="w").pack(anchor="w", padx=6, pady=(6, 0))
            col = GREEN if s.get("verified") else (AMB if s.get("installed") else DIM)
            tk.Label(tab, text="Status: %s%s" % (s["label"], ("   (" + s["where"] + ")") if s.get("where") else ""),
                     bg=BG, fg=col, font=F(10, True), anchor="w").pack(anchor="w", padx=6)
            tk.Label(tab, text="How: %s   |   output: %s   |   zombies: %s" % (
                t["how"], t["out"], "yes" if t["zombies"] else ("wave survival" if t.get("survival") else "no (MP)")),
                bg=BG, fg=DIM, font=F(9), anchor="w", wraplength=900, justify="left").pack(anchor="w", padx=6, pady=(0, 6))
            box = tk.Frame(tab, bg=BG)
            box.pack(fill="both", expand=True, padx=4)
            for tool, stv in GT.tools_for(g):
                e = by_id.get(tool)
                row = tk.Frame(box, bg=CARD)
                row.pack(fill="x", pady=2)
                name = re.sub(r"^Blackwing ", "", e["name"]) if e else tool
                tk.Label(row, text=name, bg=CARD, fg=FG, font=F(11, True), width=26, anchor="w").pack(side="left", padx=8, pady=4)
                tk.Label(row, text="YES" if stv == "done" else "partial", bg=CARD, fg=GREEN if stv == "done" else AMB,
                         font=F(10, True), width=7).pack(side="left")
                nt = GT.note(tool, g) or GT.backend(tool, g)
                tk.Label(row, text=nt, bg=CARD, fg=DIM, font=F(9), anchor="w", wraplength=430, justify="left").pack(
                    side="left", fill="x", expand=True)
                if g not in ("bo7", "bo3") and (tool in ("ee_maker",)):
                    tk.Button(row, text="Export now", font=F(10, True), bd=0, bg=BTN, fg="white",
                              command=lambda tl=tool, lab=t["label"]: export_now(tl, lab)).pack(side="right", padx=4, pady=3)
                if e:
                    tk.Button(row, text="Open (%s)" % t["label"], font=F(10, True), bd=0, bg="#2a7a4b", fg="white",
                              command=lambda en=e, lab=t["label"]: open_for_game(en, lab)).pack(side="right", padx=6, pady=3)
                else:
                    tk.Label(row, text="CLI only", bg=CARD, fg=DIM, font=F(9)).pack(side="right", padx=8)
            gaps = [k for k, row in GT.load()["tools"].items() if row.get(g) == "gap"]
            if gaps:
                tk.Label(tab, text="Not built yet for %s (sensible): %s" % (t["label"], ", ".join(gaps)), bg=BG, fg=DIM,
                         font=F(9), wraplength=900, justify="left").pack(anchor="w", padx=6, pady=4)

    def open_for_game(e, label):
        p, how = launch(e, target=label if label != "BO7" else None)
        show(("%s: NOT started. %s" % (e["name"], how)) if p is None else
             "%s: started (pid %s) as %s" % (e["name"], p.pid, how))

    def export_now(tool, label):
        show("%s export for %s ..." % (tool, label))

        def work():
            lines = []
            try:
                import game_targets as GT
                r = GT.export(tool, label, log=lines.append)
                msg = "\n".join(lines) + "\n\nWritten to %s\n%s" % (r.get("out"), r.get("verified", ""))
            except Exception as ex:  # noqa: BLE001
                msg = "\n".join(lines) + "\nFAILED: %s" % ex
            root.after(0, lambda: show(msg))
        threading.Thread(target=work, daemon=True).start()

    def startfile(d):
        try:
            os.startfile(d)
        except Exception as ex:  # noqa: BLE001
            show("Could not open %s: %s" % (d, ex))

    def open_logs():
        startfile(LOGDIR if os.path.isdir(LOGDIR) else KRONOS)

    def open_tool(e, force=False):
        if e.get("studio_page") == "switches":
            build_switch_page()
            return
        build_tool_page(e)
        now = time.time()
        if not force and now - st["last_launch"].get(e["id"], 0) < 4:
            return  # a double click opens it once
        st["last_launch"][e["id"]] = now
        p, how = launch(e)
        if p is None:
            show("%s: NOT started. %s" % (e["name"], how))
        else:
            show("%s: started (pid %s) as %s\nIt runs as its own program; closing it never closes the Studio."
                 % (e["name"], p.pid, how))

    def workspace_catalog():
        """Return workspace definitions with live registry entries; keep every tool reachable once."""
        by_id = {e["id"]: e for e in st["entries"]}
        assigned = set()
        groups = [(definition, []) for definition in WORKSPACE_GROUPS]
        # Reserve all explicitly assigned tools first so a broad category such as "maps"
        # cannot capture a compiler that belongs to the Build & Runtime workspace.
        for definition, rows in groups:
            for tool_id in definition.get("ids", []):
                entry = by_id.get(tool_id)
                if entry and tool_id not in assigned:
                    rows.append(entry)
                    assigned.add(tool_id)
        for definition, rows in groups:
            categories = set(definition.get("categories", []))
            if categories:
                for entry in st["entries"]:
                    if entry.get("category") in categories and entry["id"] not in assigned:
                        rows.append(entry)
                        assigned.add(entry["id"])
        remaining = [e for e in st["entries"] if e["id"] not in assigned]
        if remaining:
            groups.append(({
                "id": "more", "title": "More Tools",
                "description": "Additional registered tools remain available here and from the sidebar.",
                "flow": [],
            }, remaining))
        return groups, by_id

    def build_workspaces_page():
        f = page_frame("workspaces")
        for w in f.winfo_children():
            w.destroy()
        tk.Label(f, text="BLACKWING WORKSPACES", bg=BG, fg=FG, font=F(18, True)).pack(anchor="w")
        tk.Label(
            f,
            text="Related tools are grouped into one Studio workspace. Existing specialist editors and project formats are preserved; selecting a specialist opens its existing editor.",
            bg=BG, fg=DIM, font=F(10), wraplength=920, justify="left",
        ).pack(anchor="w", pady=(2, 8))
        groups, by_id = workspace_catalog()
        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True, pady=4)
        for definition, entries in groups:
            tab = tk.Frame(nb, bg=BG)
            nb.add(tab, text=" %s " % definition["title"])
            tk.Label(tab, text=definition["description"], bg=BG, fg=DIM, font=F(10),
                     wraplength=900, justify="left").pack(anchor="w", padx=8, pady=(8, 6))

            flow_ids = [tool_id for tool_id in definition.get("flow", []) if tool_id in by_id]
            if flow_ids:
                flow_box = tk.Frame(tab, bg=CARD)
                flow_box.pack(fill="x", padx=6, pady=(0, 8))
                tk.Label(flow_box, text="WORKFLOW", bg=CARD, fg=AMB, font=F(9, True)).pack(anchor="w", padx=8, pady=(6, 2))
                row = tk.Frame(flow_box, bg=CARD)
                row.pack(fill="x", padx=4, pady=(0, 6))
                for index, tool_id in enumerate(flow_ids):
                    entry = by_id[tool_id]
                    tk.Button(
                        row, text="%d. %s" % (index + 1, re.sub(r"^Blackwing ", "", entry["name"])),
                        font=F(9, True), bd=0, bg=BTN, fg="white", padx=6, pady=5,
                        wraplength=130, justify="center",
                        command=lambda en=entry: open_tool(en, force=True),
                    ).pack(side="left", fill="x", expand=True, padx=3)
                    if index < len(flow_ids) - 1:
                        tk.Label(row, text="›", bg=CARD, fg=AMB, font=F(16, True)).pack(side="left")

            canvas_wrap = tk.Frame(tab, bg=BG)
            canvas_wrap.pack(fill="both", expand=True, padx=4, pady=(0, 4))
            canvas = tk.Canvas(canvas_wrap, bg=BG, highlightthickness=0)
            scrollbar = tk.Scrollbar(canvas_wrap, orient="vertical", command=canvas.yview)
            body = tk.Frame(canvas, bg=BG)
            body.bind("<Configure>", lambda _event, c=canvas: c.configure(scrollregion=c.bbox("all")))
            body_window = canvas.create_window((0, 0), window=body, anchor="nw")
            canvas.bind("<Configure>", lambda event, c=canvas, win=body_window: c.itemconfigure(win, width=event.width))
            canvas.configure(yscrollcommand=scrollbar.set)
            canvas.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")
            for col in range(2):
                body.grid_columnconfigure(col, weight=1)
            for index, entry in enumerate(entries):
                card = tk.Frame(body, bg=CARD, padx=9, pady=7)
                card.grid(row=index // 2, column=index % 2, sticky="nsew", padx=4, pady=4)
                tk.Label(card, text=re.sub(r"^Blackwing ", "", entry["name"]), bg=CARD, fg=FG,
                         font=F(11, True), anchor="w").pack(fill="x")
                desc = re.sub(r"\s+", " ", str(entry.get("description") or ""))
                if len(desc) > 210:
                    desc = desc[:207].rsplit(" ", 1)[0] + "..."
                tk.Label(card, text=desc or "No description recorded.", bg=CARD, fg=DIM,
                         font=F(9), wraplength=390, justify="left", anchor="w").pack(fill="x", pady=(3, 5))
                argv, _cwd, _how = launch_command(entry)
                tk.Button(card, text="Open editor" if argv else "Source unavailable",
                          state="normal" if argv else "disabled", font=F(9, True), bd=0,
                          bg="#2a7a4b" if argv else BTN, fg="white", padx=8,
                          command=lambda en=entry: open_tool(en, force=True)).pack(anchor="e")

        show("Unified Studio workspace ready. Choose a workspace tab, then open the relevant specialist editor.\n"
             "The existing tools, projects, and launch paths remain available; this update groups them without claiming their separate editors have been rewritten into one codebase.")

    # ---------------- sidebar
    item_entry = {}

    def fill_tree():
        sel = None
        cur = tree.selection()
        if cur and cur[0] in item_entry:
            sel = item_entry[cur[0]]["id"]
        tree.delete(*tree.get_children())
        item_entry.clear()
        groups, _by_id = workspace_catalog()
        for definition, es in groups:
            if not es:
                continue
            cid = tree.insert("", "end", text=definition["title"].upper(), open=True, tags=("cat",))
            for e in es:
                ready = bool(launch_command(e)[0]) or e.get("studio_page")
                iid = tree.insert(cid, "end", text="  " + re.sub(r"^Blackwing ", "", e["name"]) + ("" if ready else "  (not there yet)"),
                                  tags=(() if ready else ("missing",)))
                item_entry[iid] = e
                if e["id"] == sel:
                    tree.selection_set(iid)
        note = "%d tools from %s" % (len(st["entries"]), "; ".join(registry_dirs()) or "(no registry folder)")
        if st["problems"]:
            note += "\nUnreadable registry files: " + "; ".join(st["problems"])
        side_note.config(text=note)

    def on_click(event):
        iid = tree.identify_row(event.y)
        if iid in item_entry:
            tree.selection_set(iid)
            open_tool(item_entry[iid])

    tree.bind("<ButtonRelease-1>", on_click)
    tree.bind("<Return>", lambda e: [open_tool(item_entry[i], force=True) for i in tree.selection()
                                     if i in item_entry])

    # ---------------- switch chips (top bar)
    def build_chips():
        for w in chips_box.winfo_children():
            w.destroy()
        chips.clear()
        per_row = 4
        for i, sw in enumerate(st["switches"]):
            c = tk.Frame(chips_box, bg=CARD)
            c.grid(row=i // per_row, column=i % per_row, sticky="we", padx=3, pady=3)
            tk.Label(c, text=sw["title"], bg=CARD, fg=FG, font=F(10, True), width=17, anchor="w").pack(
                side="left", padx=(8, 2))
            lab = tk.Label(c, text="...", bg=CARD, fg=DIM, font=F(10, True), width=7)
            lab.pack(side="left")
            b_on = tk.Button(c, text="ON", font=F(9, True), bd=0, bg="#2a7a4b", fg="white", width=4,
                             command=lambda s=sw: set_and_refresh(s, True))
            b_on.pack(side="left", padx=2, pady=3)
            b_off = tk.Button(c, text="OFF", font=F(9, True), bd=0, bg="#7a2a2a", fg="white", width=4,
                              command=lambda s=sw: set_and_refresh(s, False))
            b_off.pack(side="left", padx=(2, 6), pady=3)
            chips[sw["key"]] = dict(frame=c, lab=lab, on=b_on, off=b_off)
        for col in range(per_row):
            chips_box.grid_columnconfigure(col, weight=1)

    def paint():
        on_list = []
        for sw in st["switches"]:
            s = st["sw_state"].get(sw["key"], "...")
            if s == "ON":
                on_list.append(sw["title"])
            col = GREEN if s == "ON" else (DIM if s == "OFF" else AMB)
            ch = chips.get(sw["key"])
            if ch:
                ch["lab"].config(text={"MISSING": "absent"}.get(s, s), fg=col)
                for b in (ch["on"], ch["off"]):
                    b.config(state=("disabled" if s == "MISSING" else "normal"))
            r = rows.get(sw["key"])
            if r:
                if s == "MISSING":
                    r["card"].pack_forget()
                    continue
                if not r["card"].winfo_ismapped():
                    r["card"].pack(fill="x", pady=3)
                r["lab"].config(text=s, fg=col)
                r["btn"].config(text="Turn OFF" if s == "ON" else "Turn ON", bg="#a33" if s == "ON" else "#2a7a4b")
        if on_list:
            warn.config(text="ON: " + ", ".join(on_list) + "  (all OFF before sharing)", fg=RED)
            rel_btn.config(bg=RED)
        else:
            warn.config(text="All switches OFF" if st["sw_state"] else "", fg=GREEN)
            rel_btn.config(bg=BTN)
        b = st["bo7"]
        bo7_lab.config(text="BO7: RUNNING" if b else ("BO7: not running" if b is False else "BO7: ?"),
                       fg=(GREEN if b else DIM))

    def poll_async():
        if st["polling"] or st["busy"]:
            return
        st["polling"] = True
        sws = list(st["switches"])

        def work():
            res = {}
            for sw in sws:
                try:
                    res[sw["key"]] = get_status(sw)[0]
                except Exception:  # noqa: BLE001
                    res[sw["key"]] = "?"
            b = bo7_running()

            def done():
                st["polling"] = False
                st["sw_state"].update(res)
                st["bo7"] = b
                paint()
            root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def set_and_refresh(sw, on):
        st["busy"] = True
        ov = opts_for(sw)
        show("%s %s ..." % (sw["title"], "ON" if on else "OFF"))

        def work():
            rc, out = set_switch(sw, on, ov)
            s = get_status(sw)[0]

            def done():
                st["busy"] = False
                st["sw_state"][sw["key"]] = s
                paint()
                show(("%s -> %s (exit %s)\n\n" % (sw["title"], s, rc)) + (out.strip() or "done"))
            root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def toggle(sw):
        set_and_refresh(sw, st["sw_state"].get(sw["key"]) != "ON")

    def do_release():
        show("Running release check...")

        def work():
            rc, out = release_check()

            def done():
                on = [sw["title"] for sw in st["switches"] if st["sw_state"].get(sw["key"]) == "ON"]
                msg = out
                if on:
                    msg = "WARNING: switches still ON: %s\n\n%s" % (", ".join(on), msg)
                rel_btn.config(bg=RED if (rc or on) else "#2a7a4b")
                show(msg)
            root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    rel_btn.config(command=do_release)
    bk_btn.config(command=lambda: startfile(backups_dir()))
    games_btn.config(command=build_games_page)
    sw_btn.config(command=build_switch_page)
    workspaces_btn.config(command=build_workspaces_page)

    def rescan():
        s = registry_stamp()
        if s != st["stamp"]:
            st["stamp"] = s
            st["entries"], st["problems"] = load_registry()
            old = [x["key"] for x in st["switches"]]
            st["switches"] = switches_from(st["entries"])
            fill_tree()
            if old != [x["key"] for x in st["switches"]]:
                build_chips()
                if pages.get("switches") is not None and pages["switches"].winfo_ismapped():
                    build_switch_page()
            paint()

    def tick():
        rescan()
        poll_async()
        root.after(6000, tick)

    fill_tree()
    build_chips()
    if page == "games":
        build_games_page()
    elif page == "switches":
        build_switch_page()
    else:
        build_workspaces_page()
    show("Blackwing Studio workspaces group related tools in one place. Choose a workspace or a tool in the sidebar.\n"
         "Workbench: %s\nKronos: %s%s" % (WORKBENCH, KRONOS, "\n(packaged exe)" if FROZEN else ""))
    tick()
    from shared_asset_review import attach
    attach(root, skeleton=False)
    start_change_guard(root, show)
    root.mainloop()


def start_change_guard(root, show):
    """In the background: has finished work gone missing? Then an automatic snapshot (12-02). Never stops Studio."""
    found = []

    def work():
        try:
            import change_guard
            found.append(change_guard.auto_snapshot())
        except Exception as e:  # noqa: BLE001
            found.append(e)

    def look():
        if not found:
            root.after(500, look)
        elif isinstance(found[0], Exception):
            show("Change Guard could not check the files: %s" % found[0])
        elif found[0]["lost"]:
            rows = found[0]["lost"]
            show("CHANGE GUARD: %d thing(s) may be LOST. Open Blackwing Change Guard.\n%s" % (
                len(rows), "\n".join("  %s: %s" % (r["file"], r["why"]) for r in rows[:8])))
    threading.Thread(target=work, daemon=True).start()
    root.after(500, look)


def cli(argv):
    if "--list" in argv:
        entries, problems = load_registry()
        for e in entries:
            argv_, cwd, how = launch_command(e)
            print("%-8s %-30s %-28s %s" % (e["category"], e["name"], e.get("exe_name") or "-",
                                           how if argv_ else "NOT READY: " + how))
        for p in problems:
            print("PROBLEM", p)
        for sw in switches_from(entries):
            print("switch %-11s %-24s %s" % (sw["key"], sw["title"], find_script(sw["scripts"]) or "absent"))
        return 0
    if "--status" in argv:
        entries, _p = load_registry()
        for sw in switches_from(entries):
            print("%-11s %s" % (sw["key"], get_status(sw)[0]))
        print("bo7        ", "RUNNING" if bo7_running() else "not running")
        return 0
    page = None
    if "--page" in argv and argv.index("--page") + 1 < len(argv):
        page = argv[argv.index("--page") + 1]
    main(page)
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
