"""blackwing_launcher.pyw - Blackwing Station desktop launcher, milestone 1.   Start: py -3.12 blackwing_launcher.pyw
Files only. It reads the registry and the manifests and never writes to them. It writes two files of its own:
launcher_config.json and exports/staged_launch_config.json (the previous one is kept as .bak). It does not start BO7 yet.
py -3.12 blackwing_launcher.pyw --check   runs the dry run without a window (exit code 1 = something failed)"""
import json, os, shutil, subprocess, sys, threading, queue
import tkinter as tk
import datetime
import tempfile
import webbrowser
from pathlib import Path
from tkinter import ttk, filedialog
from tkinter import messagebox

BASE_DIR = BASE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
if sys.platform == "darwin" and BASE.name == "MacOS" and BASE.parent.name == "Contents":
    BASE_DIR = BASE = BASE.parents[2]
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(BASE / "tools"))
import bw_launcher_updates as updates
import blackwing_validate as validate
import bw_launcher_handoff as handoff
import bw_game_mounts as mounts
if getattr(sys, "frozen", False):
    from build_info import BUILD_VERSION, BUILD_DATE, GIT_COMMIT
else:
    BUILD_VERSION, BUILD_DATE, GIT_COMMIT = "dev (unfrozen)", "", ""
import bw_ui as U                                                    # the one shared look of the Blackwing tools
CONFIG = BASE / "launcher_config.json"
STAGED = BASE / "exports" / "staged_launch_config.json"
# where the lists live in this project; launcher_config.json "paths" can point somewhere else
PATHS = {
    "registry": "data/host_map_registry.json",
    "operators": "staged/dev_error_1224/operator_check/operator_manifest.json",
    "extra_operators": "staged/quad_grievous_1224/operator_manifest.json",
    "rig_results": "staged/quad_grievous_1224/rig-results.json",
    "saber": "staged/saber_crystals_1224/work/m1/zm_outbreak_saber_held_cyan/weapon_manifest.json",
    "class_test": "tools/bw_launcher_selection.py",
    "portraits": "H:/BO7 Kronos/cod25/kronos/mods/blackwing_menu/images",
}
CLASS_BASELINE = 738
CRYSTALS = ("fire", "cryo", "shock", "toxic", "void", "vampiric", "kinetic", "unstable")
MODES = ("zombies", "extinction_preservation", "extinction_to_zombies", "ewok_hunt", "bounty_hunter")
# key: (label, files that prove an install, file endings that prove an export folder)
GAMES = {
    "bo3": ("Call of Duty: Black Ops III", ("BlackOps3.exe", "bin/modtools.exe", "map_source"), ()),
    "ghosts": ("Call of Duty: Ghosts", ("iw6sp64_ship.exe", "iw6mp64_ship.exe"), (".cast", ".semodel", ".xmodel_bin", ".gltf", ".obj", ".map")),
    "halo_mcc": ("Halo: The Master Chief Collection", ("MCCLauncher.exe", "mcclauncher.exe"), (".gltf", ".glb", ".obj")),
    "ttcc": ("Toontown: Corporate Clash", ("CorporateClash.exe",), (".bam", ".egg", ".mf", ".gltf", ".glb", ".obj")),
    "star_wars": ("Star Wars (Battlefront II / LEGO)", ("GameData/BattlefrontII.exe", "BattlefrontII.exe", "LEGOStarWarsSaga.exe"), (".lvl", ".msh", ".gltf", ".glb", ".obj", ".cast")),
}


def load(path, fallback):
    """-> (data, error text)"""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig")), ""
    except FileNotFoundError:
        return fallback, "not found: %s" % path
    except (OSError, ValueError) as e:
        return fallback, "can not be read: %s (%s)" % (path, e)


def save(path, data):
    """whole or not at all"""
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + ".new")
    new.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(new, path)


def mounted(key, folder):
    """-> (state, why): the folder must hold the game's own files or an export, not only exist"""
    if not folder or not os.path.isdir(folder):
        return False, "no folder chosen" if not folder else "folder is gone"
    _label, proofs, ends = GAMES[key]
    for p in proofs:
        if os.path.exists(os.path.join(folder, p)):
            return True, "found " + p
    root, seen = Path(folder), 0
    for a, dirs, files in os.walk(folder):
        if len(Path(a).relative_to(root).parts) >= 5:
            dirs[:] = []
        for f in files:
            seen += 1
            if ends and f.lower().endswith(ends):
                return True, "found export " + f
        if seen > 20000:
            break
    return False, "none of its files are in there"


class Data:
    def __init__(self):
        self.config, _ = load(CONFIG, {})
        if not isinstance(self.config, dict):
            self.config = {}
        self.config.setdefault("mounted_games", {}); self.config.setdefault("hud_theme", "default")
        self.config.setdefault("bo7_client_exe", ""); self.config.setdefault("paths", {})
        mounts.merge_defaults(self.config)
        self.problems = []
        self.registry = self.read("registry", {"entries": []})
        self.entries = [e for e in self.registry.get("entries", []) if isinstance(e, dict)]
        self.operators, have = [], set()
        for name in ("operators", "extra_operators"):                 # each manifest names its pictures from its own folder
            for o in self.read(name, {"operators": []}).get("operators", []):
                if o.get("id") not in have:
                    have.add(o.get("id")); self.operators.append(dict(o, home=self.path(name).parent))
        self.rig_rows = self.read("rig_results", {"results": []}).get("results", [])      # the body has an id, the four sabers only a name
        self.rigs = {r["id"]: r for r in self.rig_rows if r.get("id") is not None}
        self.saber = self.read("saber", {})

    def path(self, name):
        p = Path(self.config["paths"].get(name) or PATHS[name])
        return p if p.is_absolute() else BASE / p

    def read(self, name, fallback):
        d, err = load(self.path(name), fallback)
        if err:
            self.problems.append("%s %s" % (name, err))
        return d if isinstance(d, dict) else fallback

    def guns(self):
        """the Armory tool's own answer per gun: hands, sound and effects as they really are"""
        import bw_armory_core as A
        arm = A.Armory()
        out = []
        for g in arm.refresh():
            out.append({"key": g["key"], "name": g["name"], "tab": g["tab"], "state": g["state"], "image": g["image"], "badges": arm.has(g["key"])})
        return out, arm.problem

    def rig(self, op):
        r = self.rigs.get(op.get("id"))
        if op.get("newer"):
            return "not in manifest"
        if r:
            return "rig OK" if not r.get("issues") else "%d rig issue(s)" % len(r["issues"])
        return "rig checked" if (op.get("frontend") or {}).get("rig_checked") else "no rig result"

    def portrait(self, op):
        n = op.get("hud_portrait")
        p = self.path("portraits") / ("%s.png" % n) if n else None
        own = Path(op.get("home", BASE)) / "dds" / "portrait.png" if op.get("id") in self.rigs and not op.get("newer") else None      # a body that is not in the game yet brings its own
        return next((x for x in (p, own) if x and x.is_file()), None)

    def selection(self):
        """the class selection test in a Python that has what it needs -> its answer"""
        interpreter = ["py", "-3.12"] if os.name == "nt" else ["python3"]
        r = subprocess.run(interpreter + ["-B", str(self.path("class_test"))], cwd=BASE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            return dict(json.loads(r.stdout.strip().splitlines()[-1]), code=r.returncode)
        except (ValueError, IndexError):
            return {"error": (r.stderr.strip().splitlines() or ["no answer"])[-1][:200]}

    def newer(self, selection=None):
        """operators of the game's menu that the manifest does not know yet"""
        have = {(o.get("id"), o.get("name")) for o in self.operators}
        result = selection if selection is not None else self.selection()
        return [{"id": int(i), "name": n, "active": True, "home": BASE, "newer": True} for i, n in sorted(result.get("names", {}).items(), key=lambda x: int(x[0])) if (int(i), n) not in have]

    def clashes(self, names):
        """[(number, who has it in the game, who wants it)]: a waiting operator whose number the game gave to somebody else"""
        return [(o["id"], names[str(o["id"])], o.get("name")) for o in self.operators if not o.get("newer") and str(o.get("id")) in names and names[str(o["id"])] != o.get("name")]


def record_selection(base, result):
    """Persist only measured counts, never names, config or installation paths."""
    base = Path(base).resolve()
    logs = base / "exports" / "logs"
    if logs.resolve() != logs:
        raise OSError("Linked log folders are not supported")
    record = {"passed": result["baseline"], "total": CLASS_BASELINE,
              "newer": len(result["added"]), "ok": result["code"] == 0 and result["baseline"] == CLASS_BASELINE,
              "when": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=logs, delete=False) as temp:
        temp.write((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    try:
        os.replace(temp.name, logs / "last_class_selection.json")
    finally:
        Path(temp.name).unlink(missing_ok=True)


def qa_reports_dir():
    return BASE_DIR / "exports" / "qa_reports"


def get_latest_qa_report_dir():
    """-> the newest folder in exports/qa_reports that holds a report.md, or None. Reads only."""
    try:
        found = [(d.stat().st_mtime_ns, d.name, d) for d in qa_reports_dir().iterdir() if (d / "report.md").is_file()]
    except OSError:
        return None
    return max(found)[2] if found else None


def qa_python():
    """the Python that runs the QA runner: the built exe is not one"""
    if not getattr(sys, "frozen", False):
        return [sys.executable]
    if os.name == "nt" and shutil.which("py"):
        return ["py", "-3.12"]
    found = shutil.which("python3") or shutil.which("python")
    return [found] if found else None


def dry_run(data, say, *, record=False):
    """say(kind, text), kind = PASS FAIL WARN INFO. -> number of FAILs"""
    fails = 0
    def line(good, text, soft=False):
        nonlocal fails
        fails += not good and not soft
        say("PASS" if good else "WARN" if soft else "FAIL", text)
    for p in data.problems:
        line(False, p)
    try:
        import bw_host_registry as R
        errs = R.validate_registry(data.path("registry"))
        line(not errs, "registry: %d map slots, no doubled ids" % len(data.entries) if not errs else "registry: %d problem(s)" % len(errs))
        for e in errs[:20]:
            say("FAIL", "   " + e)
    except ImportError as e:
        line(False, "registry check can not run: %s" % e)
    built = sum((BASE / e.get("output_folder", "?")).is_dir() for e in data.entries)
    say("INFO", "map output folders on disk: %d of %d (a slot without one is only registered)" % (built, len(data.entries)))
    missing, wrong, n = [], [], 0
    for o in data.operators:
        for f in ("hud_portrait_dds", "scorecard_icon_dds"):
            d = o.get(f)
            if not isinstance(d, dict) or not d.get("file"):
                continue
            n += 1
            p = o["home"] / d["file"]
            if not p.is_file():
                missing.append(d["file"])
            else:
                with open(p, "rb") as h:
                    if h.read(4) != b"DDS ":
                        wrong.append(d["file"])
    line(not missing and not wrong, "DDS pictures: %d checked, %d missing, %d not a DDS file" % (n, len(missing), len(wrong)))
    for x in (missing + wrong)[:8]:
        say("FAIL", "   " + x)
    noface = [o for o in data.operators if o.get("active") and o.get("hud_portrait") and not data.portrait(o)]
    line(not noface, "portraits of switched-on operators: %d missing" % len(noface), soft=True)
    bad = [r for r in data.rig_rows if r.get("issues")]
    line(bool(data.rig_rows) and not bad, "rig results: %d models, %d with issues" % (len(data.rig_rows), len(bad)))
    presets = ((data.saber.get("elemental_variant") or {}).get("presets") or {})
    gone = [c for c in CRYSTALS if c not in presets]
    line(not gone, "lightsaber crystals: all 8 there" if not gone else "lightsaber crystals missing: " + ", ".join(gone))
    t = data.path("class_test")
    if not t.is_file():
        line(False, "class selection test not found: %s" % t)
    else:
        say("INFO", "class selection test runs, this takes a moment...")
        try:
            d = data.selection()
            if d.get("error"):
                line(False, "class selections: %s" % d["error"])
            else:
                line(d["code"] == 0 and d["baseline"] == CLASS_BASELINE, "class selections: %d/%d, %d newer operators" % (d["baseline"], CLASS_BASELINE, len(d["added"])))
                if record:
                    try:
                        record_selection(BASE_DIR, d)
                    except OSError as exc:
                        say("WARN", "Class result could not be saved: %s" % exc)
                for i, who, wants in data.clashes(d.get("names", {})):
                    line(False, "number %d is %s in the game, but the manifest gives it to %s: that one needs a new number before it goes in" % (i, who, wants), soft=True)
        except (OSError, subprocess.TimeoutExpired) as e:
            line(False, "class selection test did not finish: %s" % e)
    say("FAIL" if fails else "PASS", "RESULT: %s" % ("%d check(s) failed" % fails if fails else "all checks passed"))
    return fails


SOURCES = {"bo3": "Black Ops III", "iw6": "Ghosts", "ttcc": "Toontown", "swbf2_2005": "Battlefront II (2005)", "swbf2": "Battlefront II", "bo7": "Black Ops 7"}
MODE_NAMES = {"zombies": "Zombies", "extinction_preservation": "Extinction", "extinction_to_zombies": "Extinction to Zombies", "ewok_hunt": "Ewok Hunt", "bounty_hunter": "Bounty Hunter"}
STATES = {"in": ("in the game", "good"), "out": ("not on the list", "warn"), "packoff": ("pack is off", "warn"), "ready": ("built, not in", "info"), "converted": ("converted", "info"), "none": ("no pack", "dim")}


class Launcher:
    """the window, made of the shared Blackwing parts (tools/bw_ui.py) like the other tools"""

    def __init__(self, root):
        self.root, self.data, self.q, self.busy = root, Data(), queue.Queue(), False
        self.guns, self.entry, self.op, self.gun, self.pics, self.faces = [], None, None, None, {}, []
        self.gun_word, self.op_word = "", ""
        c = self.data.config
        self.hud = tk.StringVar(root, c["hud_theme"]); self.crystal = tk.StringVar(root, c.get("elemental_variant", CRYSTALS[0]))
        self.mode, self.gun_show, self.op_show = tk.StringVar(root, "All modes"), tk.StringVar(root, "All guns"), tk.StringVar(root, "In the game")
        self.shell = U.Shell(root, "Launcher", [("games", "Games", self.games_page), ("mounts", "Game Mounts", self.mounts_page), ("cac", "Create-a-Class", self.cac_page), ("maps", "Maps & Modes", self.maps_page), ("armory", "Armory", self.armory_page),
                                                ("operators", "Operators", self.ops_page), ("settings", "Settings", self.settings_page),
                                                ("log", "Check log", self.log_page)])
        banner = tk.Frame(self.shell.body, bg=U.SIDE)
        banner.pack(fill="x", before=self.shell.body.pack_slaves()[0])
        self.updates = updates.UpdateBadge(banner, BUILD_VERSION, lambda: c.get("releases_url") or updates.DEFAULT_URL,
                                           self.say, base=BASE_DIR, config=c)
        self.updates.pack(side="right", padx=8, pady=4)
        self._dismissed_update_tags = self.updates._dismissed_update_tags
        U.Button(banner, text="Latest Log", kind="ghost", command=self.latest_log).pack(side="right")
        U.Button(banner, text="Releases", kind="ghost", command=self.open_releases).pack(side="right")
        stamp = f"Blackwing Station  ·  {BUILD_VERSION}"
        if BUILD_DATE:
            stamp += f"  ·  {BUILD_DATE} ({GIT_COMMIT})"
        tk.Label(banner, text=stamp, bg=U.SIDE, fg=U.DIM, anchor="w").pack(side="left", padx=16, fill="x", expand=True)
        if c.get("check_updates_on_startup", False) is True and "--smoke-settings" not in sys.argv:
            root.after_idle(self.updates.check)
        bar = tk.Frame(self.shell.body, bg=U.SIDE); bar.pack(side="bottom", fill="x", before=self.shell.body.pack_slaves()[0])
        self.check = U.Button(bar, text="Dry-Run / Validate", kind="primary", command=self.run_check); self.check.pack(side="right", padx=(8, 22), pady=10)
        U.Button(bar, text="Stage config", kind="soft", command=self.stage).pack(side="right", pady=10)
        self.picked = tk.Label(bar, bg=U.SIDE, fg=U.DIM, anchor="w"); self.picked.pack(side="left", fill="x", expand=True, padx=26)
        self.send_button = U.Button(bar, text="Send to Kronos", kind="soft", command=self.send_map)
        self.shell.on_show = self.page_changed
        self.summary(); self.say("Files only. BO7 is not started from here yet.")
        threading.Thread(target=self.load_live, daemon=True).start()
        root.after(100, self.pump)

    def say(self, text, kind="dim"):
        self.said = text; self.shell.console.say(text, kind)

    def open_releases(self):
        try:
            repo = updates.repository(self.updates.url())
            webbrowser.open("https://github.com/" + repo + "/releases")
        except (ValueError, TypeError, OSError) as exc:
            self.say(str(exc), "bad")

    def summary(self):
        names = [(self.entry or {}).get("display_name") or "no map", next((g["name"] for g in self.guns if g["key"] == self.gun), "no gun"), (self.op or {}).get("name") or "no operator"]
        self.picked.configure(text="Picked:  " + "   |   ".join(names))

    def keep(self):
        try:
            mounts.check_output(BASE_DIR, CONFIG, self.data.config)
            validate.save_config(CONFIG, self.data.config)
        except (ValueError, OSError) as e:
            self.say("Not saved: %s" % e, "bad")

    def choice(self, parent, var, values, run, width):
        c = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=width); c.pack(side="left", padx=(0, 10)); c.bind("<<ComboboxSelected>>", lambda _e: run()); return c

    def words(self, parent, text):
        tk.Label(parent, text=text, bg=U.BG, fg=U.DIM).pack(side="left", padx=(0, 6))

    def pick_button(self, on, free=True):
        return [{"id": "pick", "text": "Picked" if on else "Pick", "kind": "on" if on else "soft", "on": free}]

    # ---- games
    def games_page(self, parent):
        self.games = U.CardList(parent, "Games", "Show the launcher where your own games are. A folder only counts when the game's files or exports are really in it.", self.pick_game); self.fill_games(); return self.games

    def fill_games(self):
        cards = []
        for key, (label, _p, _e) in GAMES.items():
            folder = self.data.config["mounted_games"].get(key, ""); good, why = mounted(key, folder)
            cards.append({"key": key, "name": label, "sub": "%s   (%s)" % (folder, why) if folder else "No folder chosen yet.", "lit": good, "pill": ("MOUNTED", "good") if good else ("NOT FOUND", "dim"),
                          "buttons": [{"id": "pick", "text": "Browse", "kind": "neutral"}]})
        self.games.set_sections([{"title": "", "cards": cards}])

    def pick_game(self, key, button):
        folder = filedialog.askdirectory(parent=self.root, title="Folder of " + GAMES[key][0]) if button else ""
        if folder:
            self.data.config["mounted_games"][key] = folder; self.keep(); self.fill_games(); good, why = mounted(key, folder)
            self.say("%s: %s" % (GAMES[key][0], why), "good" if good else "warn")

    # ---- game mounts (read-only: only exists checks inside the game folders)
    def mounts_page(self, parent):
        frame = tk.Frame(parent, bg=U.BG)
        U.PageHead(frame, "Game Mounts", "Your own installed games, read-only. Nothing inside a game folder is ever changed.").pack(fill="x")
        top = tk.Frame(frame, bg=U.BG); top.pack(fill="x", padx=16, pady=(4, 8))
        self.mount_scan = updates._action(top, "Scan Installs", self.scan_mounts)
        self.mount_export = updates._action(top, "Export mount_manifest.json", self.export_mounts)
        self.mount_readout = tk.Label(frame, bg=U.BG, fg=U.DIM, anchor="w", justify="left", wraplength=730)
        self.mount_readout.pack(fill="x", padx=20)
        self.mount_rows = {}
        for gid, (label, _n, _m, _b) in mounts.GAMES.items():
            g = self.data.config["game_mounts"][gid]
            row = tk.Frame(frame, bg=U.CARD); row.pack(fill="x", padx=20, pady=4)
            line1 = tk.Frame(row, bg=U.CARD); line1.pack(fill="x", padx=10, pady=(8, 2))
            on = tk.BooleanVar(frame, value=bool(g["enabled"]))
            ttk.Checkbutton(line1, text="Mount", variable=on, command=lambda k=gid: self.mount_toggle(k)).pack(side="left")
            tk.Label(line1, text=label, bg=U.CARD, fg=U.FG, font=("Segoe UI", 10, "bold"), width=28, anchor="w").pack(side="left", padx=8)
            badge = tk.Label(line1, bg=U.CARD, width=11); badge.pack(side="left")
            path = tk.Label(line1, bg=U.CARD, fg=U.DIM, anchor="w"); path.pack(side="left", padx=8, fill="x", expand=True)
            opener = updates._action(line1, "Open Folder", lambda k=gid: self.mount_open(k))
            updates._action(line1, "Locate…", lambda k=gid: self.mount_locate(k))
            line2 = tk.Frame(row, bg=U.CARD); line2.pack(fill="x", padx=36, pady=(0, 3))
            boxes, vars_ = [], {}
            for a in mounts.ASSETS:
                v = tk.BooleanVar(frame, value=bool(g["asset_toggles"][a])); vars_[a] = v
                b = ttk.Checkbutton(line2, text=a.title() if a != "hud" else "HUD", variable=v, command=lambda k=gid: self.mount_assets(k)); b.pack(side="left", padx=(0, 14)); boxes.append(b)
            self.mount_rows[gid] = {"on": on, "badge": badge, "path": path, "open": opener, "boxes": boxes, "assets": vars_}
        self.fill_mounts()
        return frame

    def fill_mounts(self):
        st = mounts.status(self.data.config)
        for gid, r in self.mount_rows.items():
            s = st[gid]; found = s["mounted"]
            r["badge"].configure(text="MOUNTED" if found else "NOT FOUND", fg=U.GOOD if found else U.DIM)
            short = validate.redact(s["path"]) if s["path"] else "no folder"
            r["path"].configure(text=(short if len(short) < 70 else "…" + short[-68:]) + ("   (" + ", ".join(s["markers"]) + ")" if s["markers"] else ""))
            r["open"].state(["!disabled" if s["path"] and os.path.isdir(s["path"]) else "disabled"])
            for b in r["boxes"]:
                b.state(["!disabled" if found and s["enabled"] else "disabled"])
        last = (mounts.read_json(BASE_DIR / "mount_manifest.json", {}) or {}).get("generated_at", "never")
        n = sum(1 for s in st.values() if s["enabled"] and s["mounted"])
        self.mount_readout.configure(text="%d of %d mounted   ·   last manifest: %s   ·   %s" % (n, len(st), last, mounts.mounts_line(self.data.config)))

    def scan_mounts(self):
        found = mounts.scan()
        changed = mounts.apply_scan(self.data.config, found)
        if changed or not CONFIG.exists():
            self.keep()
        self.fill_mounts()
        self.say("Scan Installs: found %s%s" % (", ".join(found) or "none", ("; new paths for " + ", ".join(changed)) if changed else ""), "good" if found else "warn")

    def mount_toggle(self, gid):
        self.data.config["game_mounts"][gid]["enabled"] = self.mount_rows[gid]["on"].get(); self.keep(); self.fill_mounts()

    def mount_assets(self, gid):
        self.data.config["game_mounts"][gid]["asset_toggles"] = {a: v.get() for a, v in self.mount_rows[gid]["assets"].items()}
        self.keep(); self.fill_mounts()

    def mount_locate(self, gid):
        folder = filedialog.askdirectory(parent=self.root, title="Install folder of " + mounts.GAMES[gid][0])
        if folder:
            self.data.config["game_mounts"][gid].update(path=folder, install_path=folder)
            self.keep(); self.fill_mounts()
            ok = mounts.is_mounted(gid, folder)
            self.say("%s: %s" % (mounts.GAMES[gid][0], "MOUNTED" if ok else "NOT FOUND, none of its files are in that folder"), "good" if ok else "warn")

    def mount_open(self, gid):
        ok, why = validate.open_path(self.data.config["game_mounts"][gid]["path"])
        if not ok:
            self.say(why, "warn")

    def export_mounts(self):
        try:
            path, m = mounts.write_manifest(BASE_DIR, self.data.config)
        except (OSError, ValueError) as exc:
            self.say("mount_manifest.json not written: %s" % exc, "bad"); return
        self.fill_mounts()
        self.say("Wrote %s (%d mounted). %s" % (path.name, len(m["mounts"]), mounts.mounts_line(self.data.config)), "good")

    # ---- Create-a-Class presets (files only, exports/class_presets)
    CAC_SLOTS = (("primary_weapon", "Primary"), ("secondary_weapon", "Secondary"), ("operator", "Operator"), ("hud_theme", "HUD Theme"))

    def cac_page(self, parent):
        frame = tk.Frame(parent, bg=U.BG)
        U.PageHead(frame, "Create-a-Class", "Mix-and-match presets from your mounted games. Saved as JSON in exports/class_presets.").pack(fill="x")
        grid = tk.Frame(frame, bg=U.BG); grid.pack(fill="x", padx=24, pady=6)
        def label(r, text):
            tk.Label(grid, text=text, bg=U.BG, fg=U.DIM, anchor="w", width=12).grid(row=r, column=0, sticky="w", pady=3)
        self.cac_name = tk.StringVar(frame); self.cac_saved = tk.StringVar(frame)
        label(0, "Preset Name"); ttk.Entry(grid, textvariable=self.cac_name, width=28).grid(row=0, column=1, sticky="w")
        tk.Label(grid, text="Saved Presets", bg=U.BG, fg=U.DIM).grid(row=0, column=2, padx=(16, 6))
        self.cac_list = ttk.Combobox(grid, textvariable=self.cac_saved, state="readonly", width=26); self.cac_list.grid(row=0, column=3, sticky="w")
        self.cac_list.bind("<<ComboboxSelected>>", lambda _e: self.cac_load())
        self.cac_vars, self.cac_games = {}, {}
        for r, (slot, text) in enumerate(self.CAC_SLOTS, start=1):
            label(r, text); gv, iv = tk.StringVar(frame), tk.StringVar(frame)
            gc = ttk.Combobox(grid, textvariable=gv, state="readonly", width=12); gc.grid(row=r, column=1, sticky="w")
            gc.bind("<<ComboboxSelected>>", lambda _e, s=slot: self.cac_ids(s))
            ic = ttk.Combobox(grid, textvariable=iv, width=26); ic.grid(row=r, column=2, columnspan=2, sticky="w", padx=(16, 0))
            self.cac_vars[slot] = (gv, iv); self.cac_games[slot] = (gc, ic)
        self.cac_items = {}
        for r, (key, text) in enumerate((("lethal", "Lethal"), ("tactical", "Tactical"), ("perk1", "Perk 1"), ("perk2", "Perk 2"), ("perk3", "Perk 3")), start=5):
            label(r, text); v = tk.StringVar(frame); ttk.Entry(grid, textvariable=v, width=28).grid(row=r, column=1, columnspan=2, sticky="w"); self.cac_items[key] = v
        bar = tk.Frame(frame, bg=U.BG); bar.pack(fill="x", padx=20, pady=8)
        self.cac_export = updates._action(bar, "Export Preset", self.cac_save)
        updates._action(bar, "Open Presets Folder", self.cac_open)
        self.cac_warn = tk.Label(frame, bg=U.BG, fg=U.WARN, anchor="w", justify="left", wraplength=900); self.cac_warn.pack(fill="x", padx=24)
        self.cac_status = tk.Label(frame, bg=U.BG, fg=U.DIM, anchor="w"); self.cac_status.pack(fill="x", padx=24)
        self.cac_refresh()
        return frame

    def cac_refresh(self):
        """only mounted, switched-on games with that slot's asset toggle on are offered"""
        for slot, (gc, _ic) in self.cac_games.items():
            allowed = mounts.games_for(self.data.config, mounts.SLOT_ASSET[slot])
            gc.configure(values=[""] + allowed)                          # a switched-off game is never offered
            self.cac_ids(slot)
        self.cac_list.configure(values=mounts.list_presets(BASE_DIR))
        self.cac_status.configure(text=mounts.presets_line(BASE_DIR, self.data.config))

    def cac_ids(self, slot):
        """ids already bound in mount_manifest.json for that game; anything else can be typed in"""
        game = self.cac_vars[slot][0].get(); kind = mounts.SLOT_ASSET[slot].rstrip("s")
        binds = (mounts.read_json(BASE_DIR / "mount_manifest.json", {}) or {}).get("asset_bindings") or []
        self.cac_games[slot][1].configure(values=sorted({str(b.get("asset_id") or b.get("id")) for b in binds if isinstance(b, dict) and b.get("source_game") == game and b.get("kind", b.get("asset_type")) == kind and (b.get("asset_id") or b.get("id"))}))

    def cac_current(self):
        lo = mounts.empty_loadout()
        for slot, (gv, iv) in self.cac_vars.items():
            lo[slot] = {"source_game": gv.get().strip(), "id": iv.get().strip()}
        lo["lethal"], lo["tactical"] = self.cac_items["lethal"].get().strip(), self.cac_items["tactical"].get().strip()
        lo["perks"] = [self.cac_items[k].get().strip() for k in ("perk1", "perk2", "perk3")]
        return mounts.make_preset(self.cac_name.get().strip(), lo)

    def cac_save(self):
        preset = self.cac_current()
        try:
            path = mounts.save_preset(BASE_DIR, preset, self.data.config)
        except (OSError, ValueError) as exc:
            self.cac_warn.configure(text="Not exported: %s" % exc); self.say("Preset not exported: %s" % exc, "bad"); return
        self.data.config["last_class_preset"] = preset["preset_name"]; self.keep()
        self.cac_warn.configure(text=""); self.cac_saved.set(preset["preset_name"]); self.cac_refresh()
        self.say("Exported preset %s" % path.name, "good")

    def cac_load(self):
        p = mounts.load_preset(BASE_DIR, self.cac_saved.get())
        if not p:
            self.say("That preset can not be read.", "bad"); return
        lo = dict(mounts.empty_loadout(), **(p.get("loadout") or {}))
        self.cac_name.set(p.get("preset_name", ""))
        for slot, (gv, iv) in self.cac_vars.items():
            pick = lo.get(slot) or {}; gv.set(pick.get("source_game", "")); iv.set(pick.get("id", ""))
        self.cac_items["lethal"].set(lo.get("lethal", "")); self.cac_items["tactical"].set(lo.get("tactical", ""))
        perks = (lo.get("perks") or []) + ["", "", ""]
        for i, k in enumerate(("perk1", "perk2", "perk3")):
            self.cac_items[k].set(perks[i])
        bad = mounts.check_preset(p, self.data.config)
        self.cac_warn.configure(text=("Warning: " + "; ".join(bad)) if bad else "")
        self.cac_refresh()

    def cac_open(self):
        folder = mounts.presets_dir(BASE_DIR)
        try:
            mounts.check_output(BASE_DIR, folder / "preset.json", self.data.config)
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError) as exc:
            self.say(str(exc), "bad"); return
        ok, why = validate.open_path(folder)
        if not ok:
            self.say(why, "bad")

    def page_shown_mounts(self, key):
        if key == "mounts" and hasattr(self, "mount_rows"):
            self.fill_mounts()
        if key == "cac" and hasattr(self, "cac_games"):
            self.cac_refresh()
            bad = mounts.check_preset(self.cac_current(), self.data.config) if self.cac_name.get() else []
            self.cac_warn.configure(text=("Warning: " + "; ".join(bad)) if bad else "")

    # ---- maps
    def maps_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG); self.choice(f, self.mode, ["All modes"] + [MODE_NAMES[m] for m in MODES], self.fill_maps, 20)
            self.words(f, "HUD"); self.choice(f, self.hud, ("default", "lego"), self.pick_hud, 9); return f
        self.maps = U.CardList(parent, "Maps & Modes", "Every map slot of its own. The small line is host map, zone prefix and worldspawn.", self.pick_map, right=right); self.fill_maps(); return self.maps

    def fill_maps(self):
        groups = {}
        for i, e in enumerate(self.data.entries):
            mode = MODE_NAMES.get(e.get("mode"), str(e.get("mode")))
            if self.mode.get() in ("All modes", mode):
                on = e is self.entry
                folder = self.map_folder(e)
                tour = folder / "tour_summary.json" if folder else None
                registry = BASE / "staged_registry.json"
                try:
                    fresh = tour and tour.is_file() and registry.is_file() and tour.stat().st_mtime >= registry.stat().st_mtime
                except OSError:
                    fresh = False
                groups.setdefault((SOURCES.get(e.get("source_game"), str(e.get("source_game"))), mode), []).append(
                    {"key": "m%d" % i, "name": e.get("display_name", "?"), "sub": "   |   ".join(str(e.get(k, "?")) for k in ("host_map_id", "zone_prefix", "worldspawn_id")), "lit": on,
                     "pill": ("STAGED", "good") if fresh else ("OUT OF DATE", "warn"),
                     "buttons": [{"id":"folder", "text":"Open Map Folder", "kind":"neutral", "on":bool(folder)}] + self.pick_button(on)})
        self.maps.set_sections([{"title": g, "note": "%s, %d" % (m, len(c)), "cards": c} for (g, m), c in sorted(groups.items())], "No map slot has this mode yet.")

    def map_folder(self, entry):
        value = entry.get("output_folder")
        folder = BASE / value if value else None
        return folder if folder and folder.is_dir() else None

    def page_changed(self, key):
        self.page_shown_mounts(key)
        if key == "maps":
            self.send_button.pack(side="right", padx=6, before=self.picked)
        else:
            self.send_button.pack_forget()

    def client_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Select a non-retail Kronos handoff folder")
        if not path:
            return
        blocked, reason = handoff.is_retail_bo7_path(path)
        if blocked:
            self.say(reason, "bad")
        elif self.updates._save("kronos_client_dir", path):
            self.client_label.configure(text=path)

    def send_map(self):
        if self.busy:
            return
        entry = self.entry or {}
        folder = self.map_folder(entry)
        client = self.data.config.get("kronos_client_dir", "")
        blocked, reason = handoff.is_retail_bo7_path(client)
        if blocked or not Path(client).is_dir():
            self.say(reason or "Choose a Kronos client folder in Settings.", "warn")
            return
        if not folder or not (folder / "tour_summary.json").is_file():
            self.say("Select a staged map with a tour summary first.", "warn")
            return
        slot = entry["host_map_id"]
        if not messagebox.askyesno("Send to Kronos", f"Copy {slot} to {client}/blackwing_handoff? An existing slot will be backed up.", parent=self.root):
            return
        self.busy = True
        self.send_button.state(["disabled"])
        def work():
            try:
                result = handoff.send_to_kronos(slot, folder, client, base=BASE)
                self.q.put(("handoff", result.ok, result.message))
            except Exception as exc:
                self.q.put(("handoff", False, str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def pick_map(self, key, _button):
        if _button == "folder":
            folder = self.map_folder(self.data.entries[int(key[1:])])
            if folder:
                ok, reason = validate.open_path(folder)
                if not ok:
                    self.say(reason, "warn")
            return
        self.entry = self.data.entries[int(key[1:])]; self.fill_maps(); self.summary(); self.say("Picked %s." % self.entry.get("display_name"))

    def pick_hud(self):
        self.data.config["hud_theme"] = self.hud.get(); self.keep()

    # ---- armory
    def armory_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG); self.words(f, "Saber crystal"); self.choice(f, self.crystal, CRYSTALS, self.pick_crystal, 10)
            self.choice(f, self.gun_show, ("All guns", "Everything OK", "Something missing"), self.fill_guns, 17); U.Search(f, "Search guns", self.search_guns, width=18).pack(side="left"); return f
        self.rack = U.Rack(parent, "Armory", "Hands, sound and effects as they really are in your game.", self.pick_gun, right=right); self.fill_guns(); return self.rack

    def search_guns(self, t):
        self.gun_word = t; self.fill_guns()

    def gun_picture(self, g):
        if not g["image"]:
            return None
        k = (g["key"], g["state"] == "in")
        if k not in self.pics:
            try:
                from bw_armory_ui import picture
                self.pics[k] = picture(self.root, g["image"], not k[1], U.Rack.PIC)
            except Exception:                                       # no Pillow or a broken picture: the tile stays, only without it
                self.pics[k] = None
        return self.pics[k]

    def fill_guns(self):
        if "armory" not in self.shell_pages():
            return
        groups, want = {}, self.gun_show.get()
        for g in self.guns:
            b = g["badges"]; good = bool(b) and not any(x.startswith("no ") for x in b)
            if (want == "All guns" or good == (want == "Everything OK")) and all(w in ("%s %s %s" % (g["name"], g["key"], g["tab"])).lower() for w in self.gun_word.lower().split()):
                on = g["key"] == self.gun
                groups.setdefault(g["tab"], []).append({"key": g["key"], "name": g["name"], "sub": " · ".join(b) or "nothing to check yet", "image": self.gun_picture(g), "lit": g["state"] == "in",
                                                        "pill": STATES.get(g["state"], (g["state"], "dim")), "buttons": self.pick_button(on)})
        self.rack.set_sections([{"title": t, "note": "%d" % len(c), "cards": c} for t, c in groups.items()], "No gun fits that." if self.guns else getattr(self, "gun_problem", "Reading the guns in your game ..."))

    def pick_gun(self, key, _button):
        self.gun = key; self.fill_guns(); self.summary(); self.say("Picked %s." % next((g["name"] for g in self.guns if g["key"] == key), key))

    def pick_crystal(self):
        self.data.config["elemental_variant"] = self.crystal.get(); self.keep()

    # ---- operators
    def ops_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG); self.choice(f, self.op_show, ("In the game", "All"), self.fill_ops, 12); U.Search(f, "Search operators", self.search_ops, width=22).pack(side="left"); return f
        self.ops = U.CardList(parent, "Operators", "Who you play as, with the result of the rig check.", self.pick_op, right=right, card_h=84, pic_w=72); self.fill_ops(); return self.ops

    def search_ops(self, t):
        self.op_word = t; self.fill_ops()

    def fill_ops(self):
        if "operators" not in self.shell_pages():
            return
        cards, self.faces = [], []
        for i, o in enumerate(self.data.operators):
            if (o.get("active") or self.op_show.get() == "All" or self.op_word) and all(w in ("%s %s %s" % (o.get("id"), o.get("name"), o.get("slug"))).lower() for w in self.op_word.lower().split()):
                r = {} if o.get("newer") else self.data.rigs.get(o.get("id")) or {}
                body = (o.get("match") or {}).get("body") or ("not in the manifest yet" if o.get("newer") else "BO7 look")
                more = "   |   %s bones, %s missing weights" % (r.get("bones"), r.get("missing_weights")) if r else ""
                text, free = self.data.rig(o), bool(o.get("active"))
                cards.append({"key": "o%d" % i, "name": o.get("name", "?"), "sub": "No. %s   |   %s%s" % (o.get("id"), body, more), "image": self.pics.get(("o", i)), "lit": o is self.op,
                              "pill": (text, "good" if text in ("rig OK", "rig checked") else "warn" if "issue" in text else "dim"), "buttons": self.pick_button(o is self.op, free) if free else [{"id": "pick", "text": "Not in the game", "kind": "ghost", "on": False}]})
                if ("o", i) not in self.pics:
                    self.faces.append(i)
        self.ops.set_sections([{"title": self.op_show.get() if not self.op_word else "Found", "note": "%d of %d" % (len(cards), len(self.data.operators)), "cards": cards}], "No operator fits that.")
        if self.faces and not getattr(self, "face_job", None):
            self.face_job = self.root.after(20, self.load_faces)

    def load_faces(self):
        """portraits come in small groups, so the window never stands still"""
        self.face_job = None
        for i in self.faces[:25]:
            p, im = self.data.portrait(self.data.operators[i]), None
            if p:
                try:
                    from PIL import Image, ImageTk
                    with Image.open(p) as x:
                        x = x.convert("RGBA"); x.thumbnail((72, 72)); im = ImageTk.PhotoImage(x, master=self.root)
                except Exception:                                   # no Pillow or a broken picture
                    im = None
            self.pics[("o", i)] = im; c = self.ops.card("o%d" % i)
            if c:
                c["image"] = im
        del self.faces[:25]; self.ops.refresh()
        if self.faces:
            self.face_job = self.root.after(20, self.load_faces)

    def pick_op(self, key, button):
        o = self.data.operators[int(key[1:])]
        if o.get("active"):
            self.op = o; self.fill_ops(); self.summary(); self.say("Picked %s." % o.get("name"))
        else:
            self.say("%s is not active in the game yet." % o.get("name"), "warn")

    # ---- check and stage
    def shell_pages(self):
        return {k for k, w in (("armory", "rack"), ("operators", "ops")) if hasattr(self, w)}

    def settings_page(self, parent):
        frame = tk.Frame(parent, bg=U.BG)
        U.PageHead(frame, "Settings", "Release checks read GitHub metadata only. Updates are never installed automatically.").pack(fill="x")
        self.updates.settings_row(frame, self.settings_log).pack(fill="x", padx=12, pady=10)
        self.settings_status = tk.Label(frame, text="", bg=U.BG, fg=U.DIM, anchor="w")
        self.settings_status.pack(fill="x", padx=20)
        tk.Label(frame, text="DDS Encoder (BC1/BC3/BC5/BC7)", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        self.encoder_hint = tk.Label(frame, bg=U.BG, fg=U.DIM)
        self.encoder_hint.pack(anchor="w", padx=20)
        row = tk.Frame(frame, bg=U.BG)
        row.pack(fill="x", padx=16, pady=6)
        self.encoder_status = tk.Label(row, bg=U.BG)
        self.encoder_status.pack(side="left", padx=6)
        updates._action(row, "Re-check", self.check_encoder)
        updates._action(row, "Locate…", self.locate_encoder)
        self.encoder_test = updates._action(row, "Test Convert", self.test_encoder)
        updates._action(row, "Open tools/", self.open_tools)
        self.get_encoder = U.Button(row, text="Get texconv", command=lambda: webbrowser.open(validate.GET_TEXCONV))
        self.check_encoder()
        actions = tk.Frame(frame, bg=U.BG)
        actions.pack(fill="x", padx=16)
        updates._action(actions, "Open Exports", self.open_exports)
        updates._action(actions, "Kronos Client Folder…", self.client_folder)
        updates._action(actions, "Clear Old Logs", lambda: self.settings_log("Removed %d older logs, keeping the latest 25." % len(validate.rotate_logs(BASE))))
        self.client_label = tk.Label(frame, text=self.data.config.get("kronos_client_dir") or "Kronos handoff folder not set",
                                     bg=U.BG, fg=U.DIM, anchor="w")
        self.client_label.pack(fill="x", padx=20)
        tk.Label(frame, text="Health Check", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        qa = tk.Frame(frame, bg=U.BG)
        qa.pack(fill="x", padx=16)
        self.qa_button = updates._action(qa, "Run Unattended QA", self.run_qa)
        self.qa_latest = updates._action(qa, "Open Latest QA Report", self.open_latest_qa)
        self.qa_gui = tk.BooleanVar(frame, value=False)
        ttk.Checkbutton(qa, text="Include GUI screenshots (--gui)", variable=self.qa_gui).pack(side="left", padx=8)
        self.qa_status = tk.Label(frame, text="", bg=U.BG, fg=U.DIM, anchor="w")
        self.qa_status.pack(fill="x", padx=20)
        self.refresh_qa()
        return frame

    def refresh_qa(self):
        self.qa_latest.state(["!disabled" if get_latest_qa_report_dir() else "disabled"])

    def open_latest_qa(self):
        folder = get_latest_qa_report_dir()
        if folder is None:
            self.refresh_qa(); return
        ok, why = validate.open_path(folder)
        if not ok:
            self.say(why, "bad")

    def run_qa(self):
        runner = BASE_DIR / "launcher_qa_runner.py"
        python = qa_python()
        if not runner.is_file():
            messagebox.showerror("Run Unattended QA", "launcher_qa_runner.py is missing. It belongs next to the launcher:\n%s" % BASE_DIR, parent=self.root)
            return
        if python is None:
            messagebox.showerror("Run Unattended QA", "Python 3.12 was not found. The QA runner needs it.", parent=self.root)
            return
        command = python + ["-B", str(runner)] + (["--gui"] if self.qa_gui.get() else [])
        self.qa_button.state(["disabled"])
        self.qa_status.configure(text="Running QA\u2026", fg=U.DIM)
        def work():
            try:
                before = set(qa_reports_dir().glob("*"))
                code = subprocess.run(command, cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      timeout=900, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
                new = [d for d in set(qa_reports_dir().glob("*")) - before if (d / "report.md").is_file()]
                self.q.put(("qa", code, max(new, key=lambda d: d.stat().st_mtime_ns) if new else None))
            except subprocess.TimeoutExpired:
                self.q.put(("qa", "stopped after 15 minutes", None))
            except Exception as exc:
                self.q.put(("qa", str(exc), None))
        threading.Thread(target=work, daemon=True).start()

    def qa_done(self, code, folder):
        self.qa_button.state(["!disabled"])
        self.refresh_qa()
        if folder is None:
            text, colour = "FAIL: no report was written (%s)" % code, U.WARN
        else:
            text, colour = ("PASS" if code == 0 else "FAIL") + " (exit code %s)  \u00b7  %s" % (code, folder.name), U.GOOD if code == 0 else U.WARN
            ok, why = validate.open_path(folder)
            if not ok:
                self.say(why, "bad")
        self.qa_status.configure(text=text, fg=colour)
        self.say("QA " + text, "good" if code == 0 else "bad")

    def open_exports(self):
        try:
            folder = BASE / "exports"
            folder.mkdir(exist_ok=True)
            ok, reason = validate.open_path(folder)
            if not ok:
                self.say(reason, "bad")
        except OSError as exc:
            self.say(str(exc), "bad")

    def check_encoder(self):
        self.encoder = validate.detect_dds_encoder(BASE, self.data.config)
        ready = self.encoder["ready"]
        self.encoder_status.configure(text="READY" if ready else "MISSING", fg=U.GOOD if ready else U.WARN)
        self.encoder_hint.configure(text=self.encoder["hint"])
        if ready:
            self.get_encoder.pack_forget()
        else:
            self.get_encoder.pack(side="left", padx=4)

    def open_tools(self):
        ok, reason, _ = validate.open_tools_folder(BASE)
        if not ok:
            self.say(reason, "bad")

    def locate_encoder(self):
        path = filedialog.askopenfilename(parent=self.root, title="Choose a DDS encoder")
        if path and self.updates._save("dds_encoder", path):
            self.check_encoder()

    def test_encoder(self):
        self.check_encoder()
        encoder = self.encoder
        self.encoder_test.state(["disabled"])
        def work():
            try:
                self.q.put(("encoder", validate.test_dds_encoder(encoder)))
            except Exception as exc:
                self.q.put(("encoder", str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def encoder_result(self, result):
        self.encoder_test.state(["!disabled"])
        if isinstance(result, str):
            self.say(result, "bad")
            return
        self.updates.conversion = result
        win = updates._window(self.root, "DDS Test Convert", "460x230")
        for fmt, item in result["results"].items():
            status = "PASS" if item["ok"] else "FAIL"
            tk.Label(win, text=f"{fmt}    {status}    {item['size']:,} bytes", bg=U.BG,
                     fg=U.GOOD if item["ok"] else U.WARN).pack(anchor="w", padx=18, pady=6)
        updates._action(win.footer, "Close", win.destroy)
        self.settings_log(validate.test_line(result))

    def settings_log(self, text):
        self.settings_status.configure(text=text)
        self.shell.page("log")
        self.write("INFO", text)
        self.say(text)

    def latest_log(self):
        try:
            logs = BASE_DIR / "exports/logs"
            path = max((p for p in logs.glob("*") if p.suffix.lower() in (".log", ".txt") and p.is_file()),
                       key=lambda p: p.stat().st_mtime_ns, default=None)
            if path is None:
                self.say("No logs yet. Export a summary in Settings.", "warn")
                return
            ok, why = validate.open_path(path)
            if not ok:
                self.say(why, "bad")
        except OSError as exc:
            self.say(str(exc), "bad")

    def log_page(self, parent):
        f = tk.Frame(parent, bg=U.BG); U.PageHead(f, "Check log", "Press Dry-Run / Validate. It reads files only and changes nothing.").pack(fill="x")
        p = U.Panel(f, "Results", stretch=True); p.pack(fill="both", expand=True, padx=26, pady=(4, 16))
        self.log = tk.Text(p.inside, bg=U.CARD, fg=U.FG, relief="flat", bd=0, highlightthickness=0, font=("Consolas", 10), state="disabled", wrap="word", height=5); self.log.pack(fill="both", expand=True)
        for k, c in (("PASS", U.GOOD), ("FAIL", U.BAD), ("WARN", U.WARN), ("INFO", U.DIM)):
            self.log.tag_configure(k, foreground=c)
        return f

    def write(self, kind=None, text=""):
        self.log.configure(state="normal")
        if kind:
            self.log.insert("end", "%-5s %s\n" % (kind, text), kind); self.log.see("end")
        else:
            self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def load_live(self):
        try:
            self.q.put(("guns",) + self.data.guns())
        except Exception as e:                                       # the Armory tool needs the game folder; the rest of the window works without it
            self.q.put(("guns", [], "The guns can not be read: %s" % e))
        try:
            selection = self.data.selection()
            self.q.put(("ops", self.data.newer(selection), selection))
        except (OSError, subprocess.TimeoutExpired):
            pass

    def run_check(self):
        if self.busy:
            return
        self.busy = True; self.check.configure(state="disabled"); self.shell.show("log"); self.say("Checking ..."); self.shell.console.progress(-1); self.write()
        def work():
            try:
                n = dry_run(Data(), lambda k, t: self.q.put(("line", k, t)))
            except Exception as e:
                n = 1; self.q.put(("line", "FAIL", "the check itself stopped: %r" % e))
            self.q.put(("done", n))
        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        while True:
            try:
                m = self.q.get_nowait()
            except queue.Empty:
                break
            if m[0] == "handoff":
                self.busy = False
                self.send_button.state(["!disabled"])
                self.say(m[2], "good" if m[1] else "bad")
            elif m[0] == "qa":
                self.qa_done(m[1], m[2])
            elif m[0] == "encoder":
                self.encoder_result(m[1])
            elif m[0] == "line":
                self.write(m[1], m[2])
            elif m[0] == "done":
                self.busy = False; self.check.configure(state="normal"); self.shell.console.progress(None)
                self.say("FAIL: %d check(s), see the log" % m[1] if m[1] else "PASS: all checks", "bad" if m[1] else "good")
            elif m[0] == "ops":
                if "baseline" in m[2] and "wanted" in m[2]:
                    self.updates.class_result = (m[2]["baseline"], m[2]["wanted"])
                self.data.operators += m[1]; self.fill_ops()
            else:
                self.guns, self.gun_problem = m[1], m[2] or "No gun fits that."; self.fill_guns()
        self.root.after(100, self.pump)

    def stage(self):
        if not self.entry:
            self.shell.show("maps"); self.say("Pick a map first.", "warn"); return
        o = self.op
        out = {"schema": "blackwing.staged_launch/1", "selected_map": self.entry, "hud_theme": self.hud.get(), "weapon": self.gun, "elemental_variant": self.crystal.get(),
               "operator": {"id": o.get("id"), "name": o.get("name"), "slug": o.get("slug")} if o else None, "mounted_games": self.data.config["mounted_games"]}
        try:
            if STAGED.is_file():
                shutil.copy2(STAGED, str(STAGED) + ".bak")
            save(STAGED, out)
        except OSError as e:
            self.say("Not staged: %s" % e, "bad"); return
        self.say("Staged %s in %s" % (self.entry.get("host_map_id"), STAGED.relative_to(BASE)), "good")


def main():
    U.install("Blackwing Launcher")
    root = tk.Tk(); root.title("Blackwing Station - Launcher"); root.geometry("1240x780"); root.minsize(1060, 600)
    app = Launcher(root)
    return root, app


if __name__ == "__main__":
    if "--smoke-updates" in sys.argv:
        sys.exit(updates.smoke(BASE_DIR))
    if "--smoke-qa" in sys.argv:                                     # clicks Run Unattended QA once; exit 0 = it worked
        import time
        root, app = main()
        try:
            app.shell.show("settings"); root.update()
            had = set(qa_reports_dir().glob("*/report.md"))
            app.qa_button.invoke(); root.update()
            busy, ticks, end = app.qa_button.instate(["disabled"]), 0, time.monotonic() + 960
            while app.qa_button.instate(["disabled"]) and time.monotonic() < end:
                root.update(); ticks += 1; time.sleep(.05)
            new = set(qa_reports_dir().glob("*/report.md")) - had
            sys.exit(0 if busy and ticks > 5 and new and app.qa_latest.instate(["!disabled"]) else 1)
        finally:
            root.destroy()
    if "--smoke-settings" in sys.argv:
        import time
        root, app = main()
        try:
            app.shell.show("settings")
            root.update()
            deadline = time.monotonic() + 12
            while not hasattr(app.updates, "class_result") and time.monotonic() < deadline:
                root.update()
                time.sleep(.05)
            app.updates.export.invoke()
            dialog = app.updates.dialog
            root.update()
            dialog.copy.invoke()
            saved = dialog.path.read_text(encoding="utf-8")
            expected = updates.build_summary_clipboard_text(saved, dialog.paths.value.get(), dialog.wrap.value.get())
            if "--open-summary" in sys.argv:
                dialog.open.invoke()
            dialog.close.invoke()
            root.update()
            sys.exit(int(root.clipboard_get() != expected or dialog.winfo_exists()))
        finally:
            root.destroy()
    if "--smoke-mounts" in sys.argv:                                  # clicks through Game Mounts and Create-a-Class; result in exports/logs/smoke_mounts.json
        import hashlib
        root, app = main(); r = {"steps": []}
        def snap():
            out = {}
            for gid, g in app.data.config["game_mounts"].items():
                for m in mounts.markers(gid, g["path"]):
                    p = Path(g["path"]) / m; st = p.stat(); out[str(p)] = (st.st_mtime_ns, st.st_size)
                if g["path"] and os.path.isdir(g["path"]):
                    st = os.stat(g["path"]); out[g["path"]] = (st.st_mtime_ns, len(os.listdir(g["path"])))
            return out
        try:
            app.shell.show("mounts"); root.update()
            mounts.apply_scan(app.data.config, mounts.scan())
            before = snap()
            app.mount_scan.invoke(); root.update()
            st = mounts.status(app.data.config); found = [g for g, s in st.items() if s["mounted"]]
            r["found"] = found
            off = [g for g in mounts.GAMES if g not in found]
            r["not_found_boxes_disabled"] = all(all(b.instate(["disabled"]) for b in app.mount_rows[g]["boxes"]) for g in off)
            if found:
                g = found[0]; row = app.mount_rows[g]
                row["on"].set(False); app.mount_toggle(g); root.update()
                r["off_boxes_disabled"] = all(b.instate(["disabled"]) for b in row["boxes"])
                row["on"].set(True); app.mount_toggle(g); root.update()
                r["enabled_boxes_live"] = all(b.instate(["!disabled"]) for b in row["boxes"])
                for asset, want in dict(maps=False, weapons=True, operators=True, hud=True).items():
                    if row["assets"][asset].get() != want:
                        row["boxes"][mounts.ASSETS.index(asset)].invoke()
                saved = mounts.read_json(CONFIG)["game_mounts"][g]
                r["config_saved"] = saved["install_path"] == st[g]["path"] and saved["asset_toggles"] == dict(maps=False, weapons=True, operators=True, hud=True)
                r["config_backup"] = CONFIG.with_name(CONFIG.name + ".bak").is_file()
                app.mount_export.invoke(); app.mount_export.invoke(); root.update()
                m = json.loads((BASE_DIR / "mount_manifest.json").read_text(encoding="utf-8"))
                mine = [x for x in m["mounts"] if x["game_id"] == g]
                r["manifest_toggles_exact"] = bool(mine) and mine[0]["asset_toggles"] == {"maps": False, "weapons": True, "operators": True, "hud": True}
                r["manifest_bak"] = (BASE_DIR / "mount_manifest.json.bak").is_file()
                app.shell.show("cac"); root.update()
                offered = list(app.cac_games["primary_weapon"][0].cget("values"))
                r["dropdown_only_enabled"] = set(offered) - {""} == set(mounts.games_for(app.data.config, "weapons"))
                app.cac_name.set("Smoke Test"); app.cac_vars["primary_weapon"][0].set(g); app.cac_vars["primary_weapon"][1].set("smoke_weapon")
                app.cac_items["perk1"].set("smoke_perk")
                app.cac_export.invoke(); app.cac_export.invoke(); root.update()
                pp = mounts.presets_dir(BASE_DIR) / "Smoke Test.json"
                r["preset_written"] = pp.is_file() and json.loads(pp.read_text(encoding="utf-8"))["loadout"]["primary_weapon"] == {"source_game": g, "id": "smoke_weapon"}
                r["preset_bak"] = pp.with_name(pp.name + ".bak").is_file()
                app.shell.show("mounts")
                row["boxes"][1].invoke()
                app.shell.show("cac"); app.cac_load(); root.update()
                r["disabled_weapon_excluded"] = g not in app.cac_games["primary_weapon"][0].cget("values")
                r["saved_warning"] = "switched off" in app.cac_warn.cget("text")
                row["boxes"][1].invoke()
            r["game_folders_unchanged"] = before == snap()
            r["summary_lines"] = [l for l in updates.summary(BASE_DIR).splitlines() if l.startswith(("Game Mounts:", "Create-a-Class"))]
        except Exception as exc:
            r["error"] = repr(exc)
        finally:
            root.destroy()
        checks = [k for k, v in r.items() if isinstance(v, bool)]
        r["ok"] = "error" not in r and bool(r.get("found")) and all(r[k] for k in checks)
        validate.logs_dir(BASE_DIR).mkdir(parents=True, exist_ok=True)
        (validate.logs_dir(BASE_DIR) / "smoke_mounts.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
        sys.exit(0 if r["ok"] else 1)
    if "--check" in sys.argv:
        sys.exit(bool(dry_run(Data(), lambda k, t: print("%-5s %s" % (k, t)), record=True)))
    main()[0].mainloop()
