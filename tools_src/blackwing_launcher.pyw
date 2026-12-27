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
import bw_map_intake as intake
import bw_launcher_scan as scanner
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
RENUMBERED = {"LEGO GENERAL GRIEVOUS (FOUR ARMS)": (754, "LEGO GRIEVOUS (FOUR ARMS)")}      # his manifest still says 739, the game gave that to OUTRIDER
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


def matches_query(query, *fields):
    """Space-separated terms may match different fields, including parts of asset IDs."""
    def normalize(value):
        return str(value).casefold().replace("_", " ").replace("-", " ")
    haystack = normalize(" ".join(str(v) for v in fields if v is not None))
    return all(term in haystack for term in normalize(query).split())


def filter_maps(sections, query, status):
    result = []
    for section in sections:
        cards = []
        for card in section["cards"]:
            badge = card["pill"][0]
            if status != "All statuses" and status != badge:
                continue
            if matches_query(query, section["title"], card["name"], card["sub"],
                             card["key"], badge, card.get("keywords", "")):
                cards.append(card)
        if cards:
            note = section["note"]
            if len(cards) != len(section["cards"]):
                note = f'{len(cards)} of {len(section["cards"])} shown'
                if section["title"] == "Game modes":
                    note += "  |  Send includes all modes"
            result.append(dict(section, cards=cards, note=note))
    return result


def map_state(folder):
    """the badge of a map: its tour summary has to be there and not older than the staged registry or, without one, than the map's own files"""
    if not folder:
        return "NOT EXPORTED", "dim"
    try:
        tour = (folder / "tour_summary.json").stat().st_mtime
        registry = BASE / "staged_registry.json"
        newest = registry.stat().st_mtime if registry.is_file() else max((p.stat().st_mtime for p in folder.iterdir() if p.is_file() and p.name != "tour_summary.json"), default=0)
    except OSError:
        return "OUT OF DATE", "warn"
    return ("STAGED", "good") if tour >= newest else ("OUT OF DATE", "warn")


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
        self.entries.extend(intake.saved(BASE))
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
        result = selection if selection is not None else self.selection()
        self.renumber(result.get("names", {}))
        have = {(o.get("id"), o.get("name")) for o in self.operators}
        return [{"id": int(i), "name": n, "active": True, "home": BASE, "newer": True} for i, n in sorted(result.get("names", {}).items(), key=lambda x: int(x[0])) if (int(i), n) not in have]

    def renumber(self, names):
        """a waiting operator that is in the game's menu now, under its new number"""
        for o in self.operators:
            number, name = RENUMBERED.get(o.get("name"), (0, ""))
            if number and names.get(str(number)) == name:
                if o.get("id") in self.rigs: self.rigs[number] = self.rigs[o["id"]]
                o.update(id=number, name=name, active=True)

    def playable(self, op):
        """in the game's own menu: its body pack is on, or it is one of the first 738, which play with a stock BO7 body then"""
        return bool(op.get("active")) or (op.get("home") == self.path("operators").parent and 0 < (op.get("id") or 0) <= CLASS_BASELINE)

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
                data.renumber(d.get("names", {}))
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
        self.gun_word, self.op_word, self.map_word = "", "", ""
        self.search_fields = {}
        root.bind("<Control-f>", self.focus_search, add="+")
        c = self.data.config
        self.hud = tk.StringVar(root, c["hud_theme"]); self.crystal = tk.StringVar(root, c.get("elemental_variant", CRYSTALS[0]))
        self.mode, self.gun_show, self.op_show = tk.StringVar(root, "All modes"), tk.StringVar(root, "All guns"), tk.StringVar(root, "Own body")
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
        self.bar = bar = tk.Frame(self.shell.body, bg=U.SIDE); bar.pack(side="bottom", fill="x", before=self.shell.body.pack_slaves()[0])
        self.check = U.Button(bar, text="Dry-Run / Validate", kind="primary", command=self.run_check); self.check.pack(side="right", padx=(8, 22), pady=10)
        U.Button(bar, text="Stage config", kind="soft", command=self.stage).pack(side="right", pady=10)
        self.game_send_button = U.Button(bar, text="Send to BO7", kind="soft", command=self.game_send); self.game_send_button.pack(side="right", padx=8, pady=10)
        U.Button(bar, text="Undo Send", kind="ghost", command=self.game_undo).pack(side="right", pady=10)
        self.picked = tk.Label(bar, bg=U.SIDE, fg=U.DIM, anchor="w", justify="left"); self.picked.pack(side="left", fill="x", expand=True, padx=26)
        self.kronos_bar = tk.Frame(self.shell.body, bg=U.SIDE)
        self.send_button = U.Button(self.kronos_bar, text="Send to Kronos", kind="soft", command=self.send_map)
        self.send_button.pack(side="left", padx=(26, 8), pady=6)
        self.kronos_dry_run = tk.BooleanVar(root, False)
        self.kronos_dry_check = ttk.Checkbutton(self.kronos_bar, text="Dry-Run (check only)", variable=self.kronos_dry_run)
        self.kronos_dry_check.pack(side="left", padx=(0, 14), pady=6)
        self.restore_button = U.Button(self.kronos_bar, text="Restore Backup (.bak)", kind="soft", command=self.restore_map_backup)
        self.restore_button.pack(side="left", padx=(0, 8), pady=6)
        self.backup_label = tk.Label(self.kronos_bar, text="No backup", bg=U.SIDE, fg=U.DIM, anchor="w")
        self.backup_label.pack(side="left", padx=(4, 16), pady=6, fill="x", expand=True)
        self.dry_run_window = None
        self.refresh_backup_badge()
        self.shell.on_show = self.page_changed
        self.recall("map"); self.summary(); self.say("Pick an operator and a gun, then press Send to BO7. Start BO7 the way you always do.")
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
        self.picked.configure(text="Picked:  " + "   |   ".join(names) + "\n" + self.in_bo7())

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
        def right(parent):
            row = tk.Frame(parent, bg=U.BG)
            updates._action(row, "Copy & Paste All Games", lambda: self.take_everything("--all-games"), "primary")
            updates._action(row, "Results", self.take_everything)
            return row
        self.games = U.CardList(parent, "Games", "Auto-convert to the offline library. Large games can take hours and hundreds of GB. No game files change.", self.pick_game, right=right)
        self.fill_games()
        return self.games

    def fill_games(self):
        cards = []
        for key, (label, _p, _e) in GAMES.items():
            folder = self.data.config["mounted_games"].get(key, ""); good, why = mounted(key, folder)
            cards.append({"key": key, "name": label, "sub": "%s   (%s)" % (folder, why) if folder else "No folder chosen yet.", "lit": good, "pill": ("MOUNTED", "good") if good else ("NOT FOUND", "dim"),
                          "buttons": [{"id": "pick", "text": "Browse", "kind": "neutral"}]})
        look = {"ready": ("READY", "good"), "part": ("PARTLY", "good"), "not yet": ("NOT YET", "dim"), "no": ("LEFT ALONE", "dim")}; rest = []
        for r in getattr(self, "installed", []):
            use = bool(r["what"]) and r["reader"] in ("own", "graywolf") and r["state"] in ("ready", "part")
            rest.append({"key": "pc:" + r["id"], "name": r["name"], "sub": ("Take out: " + ", ".join(r["what"]) + ("   " if r["why"] else "") if r["what"] else "") + r["why"], "lit": use, "pill": look.get(r["state"], (r["state"], "dim")),
                         "buttons": [{"id": "all", "text": "Copy & Paste", "kind": "primary", "on": use}, {"id": "export", "text": "Export", "kind": "neutral", "on": use}]})
        self.games.set_sections([{"title": "", "cards": cards}] + ([{"title": "EVERY GAME ON THIS PC", "cards": rest}] if rest else []))

    def pick_game(self, key, button):
        if key.startswith("pc:"):
            r = next((r for r in getattr(self, "installed", []) if r["id"] == key[3:]), None)
            if button == "all" and r: self.take_everything(r["id"])
            elif button and r and r["what"]: self.export_from_game(r)
            return
        folder = filedialog.askdirectory(parent=self.root, title="Folder of " + GAMES[key][0]) if button else ""
        if folder:
            self.data.config["mounted_games"][key] = folder; self.keep(); self.fill_games(); good, why = mounted(key, folder)
            self.say("%s: %s" % (GAMES[key][0], why), "good" if good else "warn")

    def find_games(self):
        """-> {key: folder} of the games whose place is not known yet; looks only, runs beside the window"""
        have = self.data.config["mounted_games"]; lost = [k for k in GAMES if not mounted(k, have.get(k, ""))[0]]
        if not lost: return {}
        found = scanner.scan_games(scanner.load_adapters(BASE / "adapters.json")[0], {}).games
        return {k: found[k].path for k in lost if k in found and found[k].mounted and mounted(k, found[k].path)[0]}

    def list_games(self):
        """every game on this PC and what can be taken out of it (tools/bw_any_game.py); runs beside the window"""
        import bw_export_panel as panel
        return panel.installed(BASE_DIR)

    def games_listed(self, rows):
        self.installed = rows
        if rows and hasattr(self, "games"): self.fill_games()

    def games_found(self, found):
        have = self.data.config["mounted_games"]; new = {k: f for k, f in found.items() if not mounted(k, have.get(k, ""))[0]}      # a folder chosen in the meantime stays
        if new:
            have.update(new); self.keep()
            if hasattr(self, "games"): self.fill_games()

    # ---- the picks of last time, and what BO7 has now
    def remember(self):
        o = self.op or {}
        self.data.config["last_picks"] = {"gun": self.gun or "", "operator": [o["id"], o.get("name")] if o else [], "map": (self.entry or {}).get("host_map_id", "")}; self.keep()

    def recall(self, what):
        """puts a pick of last time back when it is still there and nothing else was picked since"""
        last = self.data.config.get("last_picks"); last = last if isinstance(last, dict) else {}
        if what == "gun" and not self.gun: self.gun = next((g["key"] for g in self.guns if g["key"] == last.get("gun")), None)
        if what == "operator" and not self.op: self.op = next((o for o in self.data.operators if [o.get("id"), o.get("name")] == last.get("operator") and self.data.playable(o)), None)
        if what == "map" and not self.entry: self.entry = next((e for e in self.data.entries if last.get("map") and e.get("host_map_id") == last["map"]), None)

    def in_bo7(self):
        try:
            import bw_class_to_game as game
            hero, gun = game.current()
        except (OSError, ValueError, KeyError, TypeError, ImportError):
            return ""
        return "In BO7 now:  %s   |   %s" % (next((o.get("name") for o in self.data.operators if o.get("id") == hero and self.data.playable(o)), "operator %s" % hero) if hero else "BO7's own operator",
                                             next((g["name"] for g in self.guns if g["key"] == gun), gun) if gun else "no custom gun")

    # ---- game mounts (read-only: only exists checks inside the game folders)
    def mounts_page(self, parent):
        frame = tk.Frame(parent, bg=U.BG)
        U.PageHead(frame, "Game Mounts", "Your own installed games, read-only. Nothing inside a game folder is ever changed.").pack(fill="x")
        top = tk.Frame(frame, bg=U.BG); top.pack(fill="x", padx=16, pady=(4, 8))
        self.mount_scan = updates._action(top, "Scan Installs", self.scan_mounts)
        self.mount_export = updates._action(top, "Export mount_manifest.json", self.export_mounts)
        self.mount_catalogs = updates._action(top, "Scan Asset Catalogs", self.scan_catalogs)
        self.mount_lists = updates._action(top, "Refresh Lists", self.refresh_lists)
        self.mount_out = updates._action(top, "Export From a Game…", self.export_from_game)
        self.mount_readout = tk.Label(frame, bg=U.BG, fg=U.DIM, anchor="w", justify="left", wraplength=730)
        self.mount_readout.pack(fill="x", padx=20)
        self.mount_rows = {}
        hold = tk.Frame(frame, bg=U.BG); hold.pack(fill="both", expand=True); view = tk.Canvas(hold, bg=U.BG, highlightthickness=0, bd=0); bar = ttk.Scrollbar(hold, orient="vertical", command=view.yview)
        rows = tk.Frame(view, bg=U.BG); inner = view.create_window(0, 0, window=rows, anchor="nw"); view.configure(yscrollcommand=bar.set); view.pack(side="left", fill="both", expand=True)
        def fit(_e=None):                                             # the bar only shows when the rows do not fit
            view.itemconfigure(inner, width=view.winfo_width()); view.configure(scrollregion=(0, 0, 0, rows.winfo_reqheight())); more = rows.winfo_reqheight() > view.winfo_height()
            if more and not bar.winfo_manager(): bar.pack(side="right", fill="y", before=view)
            elif not more and bar.winfo_manager(): bar.pack_forget(); view.yview_moveto(0)
        def wheel(e):
            if bar.winfo_manager(): view.yview_scroll(-1 if e.delta > 0 else 1, "units")
        view.configure(yscrollincrement=40); view.bind("<Configure>", fit); rows.bind("<Configure>", fit); self.mount_view = view
        for gid, (label, _n, _m, _b) in mounts.GAMES.items():
            g = self.data.config["game_mounts"][gid]
            row = tk.Frame(rows, bg=U.CARD); row.pack(fill="x", padx=20, pady=2)
            line1 = tk.Frame(row, bg=U.CARD); line1.pack(fill="x", padx=10, pady=(3, 0))
            on = tk.BooleanVar(frame, value=bool(g["enabled"]))
            ttk.Checkbutton(line1, text="Mount", variable=on, command=lambda k=gid: self.mount_toggle(k)).pack(side="left")
            tk.Label(line1, text=label, bg=U.CARD, fg=U.FG, font=("Segoe UI", 10, "bold"), width=28, anchor="w").pack(side="left", padx=8)
            badge = tk.Label(line1, bg=U.CARD, width=11); badge.pack(side="left")
            path = tk.Label(line1, bg=U.CARD, fg=U.DIM, anchor="w")
            opener = updates._action(line1, "Open Folder", lambda k=gid: self.mount_open(k))
            updates._action(line1, "Locate…", lambda k=gid: self.mount_locate(k))
            path.pack(side="left", padx=8, fill="x", expand=True)        # last, so a long path is cut and not the buttons
            line2 = tk.Frame(row, bg=U.CARD); line2.pack(fill="x", padx=36, pady=(0, 3))
            boxes, vars_ = [], {}
            for a in mounts.ASSETS:
                v = tk.BooleanVar(frame, value=bool(g["asset_toggles"][a])); vars_[a] = v
                b = ttk.Checkbutton(line2, text=a.title() if a != "hud" else "HUD", variable=v, command=lambda k=gid: self.mount_assets(k)); b.pack(side="left", padx=(0, 14)); boxes.append(b)
            count = tk.Label(line2, bg=U.CARD, fg=U.DIM, anchor="e"); count.pack(side="right", padx=8)
            self.mount_rows[gid] = {"count": count, "on": on, "badge": badge, "path": path, "open": opener, "boxes": boxes, "assets": vars_}
        self.fill_mounts()
        todo = [view]
        while todo: w = todo.pop(); w.bind("<MouseWheel>", wheel, add="+"); todo += w.winfo_children()
        return frame

    def fill_mounts(self):
        st = mounts.status(self.data.config)
        manifest = mounts.read_json(BASE_DIR / "mount_manifest.json", {}) or {}
        for gid, r in self.mount_rows.items():
            s = st[gid]; found = s["mounted"]
            n = mounts.catalog(manifest, gid).get("counts") or {}
            r["count"].configure(text="Weapons: %s · Operators: %s · HUDs: %s" % tuple(n.get(k, 0) for k in ("weapons", "operators", "huds")) if n else "not scanned" if found and s["enabled"] else "")
            r["badge"].configure(text="MOUNTED" if found else "NOT FOUND", fg=U.GOOD if found else U.DIM)
            short = validate.redact(s["path"]) if s["path"] else "no folder"
            r["path"].configure(text=(short if len(short) < 70 else "…" + short[-68:]) + ("   (" + ", ".join(s["markers"]) + ")" if s["markers"] else ""))
            r["open"].state(["!disabled" if s["path"] and os.path.isdir(s["path"]) else "disabled"])
            for b in r["boxes"]:
                b.state(["!disabled" if found and s["enabled"] else "disabled"])
        last = manifest.get("generated_at", "never"); kinds = [b.get("kind") for b in manifest.get("asset_bindings") or [] if isinstance(b, dict)]
        n = sum(1 for s in st.values() if s["enabled"] and s["mounted"])
        self.mount_readout.configure(text="%d of %d mounted   ·   last manifest: %s   ·   %s\nLists: %d weapons, %d operators, %d map slots" % (n, len(st), last, mounts.mounts_line(self.data.config), kinds.count("weapon"), kinds.count("operator"), kinds.count("map")))

    def scan_mounts(self):
        found = mounts.scan()
        changed = mounts.apply_scan(self.data.config, found)
        if changed or not CONFIG.exists():
            self.keep()
        self.fill_mounts()
        self.say("Scan Installs: found %s%s" % (", ".join(found) or "none", ("; new paths for " + ", ".join(changed)) if changed else ""), "good" if found else "warn")

    def export_from_game(self, row=None):
        """maps, weapons, characters, sounds and pictures of the mounted games: the same panel as in Map Maker (tools/bw_export_panel.py)"""
        import bw_export_panel as panel
        if row and row["reader"] == "graywolf" and not mounts.status(self.data.config).get(row["id"], {}).get("enabled"): self.say("Tick Mount for %s on the Game Mounts page first." % row["name"], "warn"); return
        self.export_window = panel.window(self.root, BASE_DIR, more=getattr(self, "installed", None) or None)
        if row and self.export_window.panel.proc is None:
            p = self.export_window.panel; name = next((n for n, g in p.games.items() if g == row["id"]), None)
            if name: p.game.set(name); p.changed()

    def scan_catalogs(self):
        """names of weapons, operators and HUDs out of the mounted games (tools/asset_catalog_scanner.py, read only), beside the window"""
        import asset_catalog_scanner as scanner
        if not any(g in scanner.READERS for g in mounts.active(self.data.config)):
            self.say("Tick Mount for your games first, then scan.", "warn"); return
        self.mount_catalogs.state(["disabled"]); self.mount_export.state(["disabled"]); self.shell.console.progress(-1); self.say("Reading names from your games ...")
        config = json.loads(json.dumps(self.data.config)); self.catalog_run = run = object()
        def work():
            try: found, why = scanner.scan(config), ""
            except Exception as exc: found, why = {}, str(exc)
            self.q.put(("catalogs", run, found, why))
        threading.Thread(target=work, daemon=True).start()
        self.root.after((scanner.TIMEOUT + 10) * 1000, lambda: self.q.put(("catalogs", run, {}, "stopped, a drive did not answer in time")))      # a drive that hangs never holds the window

    def catalogs_done(self, run, found, why):
        if run is not self.catalog_run: return
        import asset_catalog_scanner as scanner
        self.catalog_run = None; self.mount_catalogs.state(["!disabled"]); self.mount_export.state(["!disabled"]); self.shell.console.progress(None)
        if found:
            try: scanner.save(BASE_DIR, self.data.config, found)
            except (OSError, ValueError) as exc: found, why = {}, str(exc)
        self.fill_mounts()
        if not found: self.say("Names not read: %s" % (validate.redact(why) or "nothing found"), "bad"); return
        cut = [g for g, c in found.items() if not c["complete"]]
        self.say("Names read: " + ", ".join("%s %d" % (g, sum(c["counts"].values())) for g, c in found.items()) + ("  (time ran out in %s, scan again)" % ", ".join(cut) if cut else ""), "warn" if cut else "good")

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

    def refresh_lists(self):
        """the converted guns, operators and map slots into mount_manifest.json; runs beside the window like the QA button, the EXE does not hold the lists"""
        tool, python = BASE_DIR / "tools" / "bw_mount_catalog.py", qa_python()
        if not tool.is_file() or python is None:
            self.say("Refresh Lists needs %s." % ("Python 3.12" if tool.is_file() else "tools/bw_mount_catalog.py next to the launcher"), "bad"); return
        self.mount_lists.state(["disabled"]); self.mount_export.state(["disabled"]); self.say("Refresh Lists: reading\u2026")
        def work():
            try:
                p = subprocess.run(python + ["-B", str(tool), "--write"], cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, encoding="utf-8", errors="replace", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.q.put(("lists", p.returncode == 0, (p.stderr.strip().splitlines() or ["exit code %d" % p.returncode])[-1]))
            except subprocess.TimeoutExpired:
                self.q.put(("lists", False, "stopped after 3 minutes"))
            except Exception as exc:
                self.q.put(("lists", False, str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def lists_done(self, ok, why):
        self.mount_lists.state(["!disabled"]); self.mount_export.state(["!disabled"]); self.fill_mounts()
        self.say("Lists refreshed." if ok else "Lists not refreshed: %s" % validate.redact(why), "good" if ok else "bad")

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
            ic = ttk.Combobox(grid, textvariable=iv, width=40); ic.grid(row=r, column=2, columnspan=2, sticky="w", padx=(16, 0))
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
        none = not any(mounts.games_for(self.data.config, a) for a in set(mounts.SLOT_ASSET.values()))
        self.cac_status.configure(text=("No game is switched on, so the lists are empty: tick your games on Game Mounts.   |   " if none else "") + mounts.presets_line(BASE_DIR, self.data.config))

    def cac_ids(self, slot):
        """ids already bound in mount_manifest.json for that game; anything else can be typed in"""
        game = self.cac_vars[slot][0].get(); kind = mounts.SLOT_ASSET[slot].rstrip("s")
        self.cac_games[slot][1].configure(values=mounts.choices(mounts.read_json(BASE_DIR / "mount_manifest.json", {}), game, kind))

    def cac_label(self, slot, pick):
        names = mounts.choices(mounts.read_json(BASE_DIR / "mount_manifest.json", {}), pick.get("source_game", ""), mounts.SLOT_ASSET[slot].rstrip("s"))
        return next((n for n in names if mounts.pick_id(n) == pick.get("id")), pick.get("id", ""))

    def cac_current(self):
        lo = mounts.empty_loadout()
        for slot, (gv, iv) in self.cac_vars.items():
            lo[slot] = {"source_game": gv.get().strip(), "id": mounts.pick_id(iv.get())}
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
        return True

    def cac_load(self):
        p = mounts.load_preset(BASE_DIR, self.cac_saved.get())
        if not p:
            self.say("That preset can not be read.", "bad"); return
        lo = dict(mounts.empty_loadout(), **(p.get("loadout") or {}))
        self.cac_name.set(p.get("preset_name", ""))
        for slot, (gv, iv) in self.cac_vars.items():
            pick = lo.get(slot) or {}; gv.set(pick.get("source_game", "")); iv.set(self.cac_label(slot, pick))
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
    def focus_search(self, event=None):
        field = self.search_fields.get(self.shell.key)
        if field and (event is None or event.widget.winfo_toplevel() == self.root):
            field.e.focus_set()
            field.e.selection_range(0, "end")
            return "break"

    def search_field(self, parent, page, hint, callback, width):
        field = U.Search(parent, hint, callback, width=width)
        self.search_fields[page] = field
        field.pack(side="left", padx=(0, 10))
        return field

    def search_maps(self, query):
        self.map_word = query
        self.fill_maps()
        self.maps.cv.yview_moveto(0)

    def reset_maps(self):
        self.mode.set("All modes")
        self.map_status.set("All statuses")
        field = self.search_fields["maps"]
        field.e.focus_set()
        field.clear()

    def maps_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG)
            updates._action(f, "Any Game", self.import_map)
            self.port_button = updates._action(f, "Port a BO3 Map", self.port_map)
            updates._action(f, "Put Into BO7", self.put_into_bo7)
            updates._action(f, "Take Everything", self.take_everything)
            return f
        self.maps = U.CardList(parent, "Maps & Modes", "Search by name, game or ID. Send to BO7 asks before changing files.", self.pick_map, right=right)
        row = tk.Frame(self.maps, bg=U.BG)
        row.pack(after=self.maps.head, fill="x", padx=18, pady=(0, 6))
        self.search_field(row, "maps", "Find maps or modes (Ctrl+F)", self.search_maps, 25)
        self.choice(row, self.mode, ["All modes"] + [MODE_NAMES[m] for m in MODES], self.fill_maps, 17)
        self.map_status = tk.StringVar(self.root, "All statuses")
        self.choice(row, self.map_status, ["All statuses", "IN BO7", "CAN BE SENT", "NOT EXPORTED",
                                           "STAGED", "OUT OF DATE", "NOT IN BO7"], self.fill_maps, 16)
        updates._action(row, "Reset", self.reset_maps)
        self.words(row, "HUD")
        self.choice(row, self.hud, ("default", "lego"), self.pick_hud, 9)
        self.map_count = tk.StringVar(self.root)
        tk.Label(row, textvariable=self.map_count, bg=U.BG, fg=U.DIM).pack(side="right")
        self.fill_maps()
        self.load_game_maps()
        return self.maps

    def import_map(self):
        intake.window(self)

    def load_game_maps(self):
        """the maps One-Click knows, asked in the background with Python 3.12 (read only); fill_maps shows them"""
        tool, python = BASE_DIR / "tools" / "bw_one_click.py", qa_python()
        if getattr(self, "game_maps_busy", False) or not tool.is_file() or python is None:
            return
        self.game_maps_busy, out = True, []

        def look():
            try:
                r = subprocess.run(python + ["-X", "utf8", str(tool), "list", "--json"], cwd=BASE_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                   encoding="utf-8", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                out.append(json.loads(r.stdout.strip().splitlines()[-1]))
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                out.append(None)

        def wait():
            if not out:
                self.root.after(200, wait); return
            self.game_maps_busy = False
            if out[0] is None:
                self.say("The list of maps for BO7 could not be read. Press Port a BO3 Map.", "warn")
            else:
                self.game_maps = out[0]; self.fill_maps()
        threading.Thread(target=look, daemon=True).start(); self.root.after(200, wait)

    def game_map_sections(self):
        inside, ready, later = [], [], []
        for m in getattr(self, "game_maps", []):
            state = str(m.get("state", ""))
            here, out = state.startswith("in Kronos"), state == "not out of BO3"
            card = {"key": "g:" + m["map"], "name": m.get("title", m["map"]), "sub": state.replace("Kronos", "BO7"), "lit": here,
                    "pill": ("IN BO7", "good") if here else ("NOT EXPORTED", "dim") if out else ("CAN BE SENT", "warn"),
                    "buttons": [{"id": "open", "text": "Open", "kind": "soft"} if here else {"id": "send", "text": "Send to BO7", "kind": "primary", "on": not out}]}
            (inside if here else later if out else ready).append(card)
        return [{"title": t, "note": "%d maps" % len(c), "cards": c} for t, c in (("In your BO7", inside), ("Can be sent to BO7", ready), ("Not exported yet", later)) if c]

    def port_map(self, name="", go=False):
        """opens One-Click Map as its own program: pick a BO3 map, one button; it asks before anything goes into the game"""
        tool, python = BASE_DIR / "tools" / "bw_one_click.pyw", qa_python()
        if not tool.is_file() or python is None:
            self.say("Port a BO3 Map needs %s." % ("Python 3.12" if tool.is_file() else "tools/bw_one_click.pyw next to the launcher"), "bad"); return
        try:
            subprocess.Popen(python + [str(tool)] + ([name] if name else []) + (["--go"] if go else []), cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            self.say("One-Click Map did not open: %s" % exc, "bad"); return
        self.say("One-Click Map is opening. It makes the map, then asks before it goes into BO7." if go else "Opening One-Click Map\u2026 pick a map there and press its button.", "good")

    def open_tool(self, file, what, *args):
        """one of the project's own windows, as its own program (Python 3.12)"""
        tool, python = BASE_DIR / "tools" / file, qa_python()
        if not tool.is_file() or python is None:
            self.say("%s needs %s." % (what, "Python 3.12" if tool.is_file() else "tools/%s next to the launcher" % file), "bad"); return
        try:
            subprocess.Popen(python + [str(tool), *args], cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            self.say("%s did not open: %s" % (what, exc), "bad"); return
        self.say("Opening %s\u2026" % what, "good")

    def put_into_bo7(self):
        self.open_tool("bw_put_into_bo7.pyw", "Put Into BO7")

    def take_everything(self, game=""):
        self.open_tool("bw_take_all.pyw", "Take Everything", *(["--start", game] if game else []))

    # ---- game modes
    def mode_sections(self):
        try:
            modes = json.loads((BASE_DIR / "data" / "modes" / "modes.json").read_text(encoding="utf-8"))["modes"]
        except (OSError, ValueError, KeyError):
            return []
        try:                                       # what the game has now: the names in Mode Maker's own block of the menu file
            kronos = Path(self.data.config.get("kronos_client_dir") or "C:/BO7 Kronos/cod25/kronos")
            text = (kronos / "mods" / "blackwing_menu" / "lua" / "blackwing_native_modes_post.lua").read_text(encoding="utf-8", errors="replace")
            block = text.split("-- MODE MAKER BEGIN", 1)[1].split("-- MODE MAKER END", 1)[0].lower()
        except (OSError, IndexError):
            block = ""
        cards = []
        for m in modes:
            here = m["name"].lower() in block
            cards.append({"key": "o:" + m["id"], "name": m["name"], "sub": m.get("description", ""), "lit": here, "pill": ("IN BO7", "good") if here else ("NOT IN BO7", "warn"),
                          "buttons": [{"id": "edit", "text": "Edit", "kind": "soft"}, {"id": "send", "text": "Send to BO7", "kind": "primary"}]})
        return [{"title": "Game modes", "note": "%d modes; Send to BO7 puts them all in together" % len(cards), "cards": cards}]

    def send_modes(self):
        tool, python = BASE_DIR / "tools" / "mode_build.py", qa_python()
        if not tool.is_file() or python is None:
            self.say("Sending modes needs tools/mode_build.py and Python 3.12.", "bad"); return
        if getattr(self, "modes_busy", False):
            self.say("The modes are already on their way.", "warn"); return
        if not messagebox.askokcancel("Game modes", "Put all the game modes into BO7?\n\nThey are checked first and the old files are backed up. BO7 must be closed.", parent=self.root):
            return
        self.modes_busy, out = True, []
        self.say("Checking the game modes and putting them in\u2026 this can take some minutes.")

        def work():
            stage = Path(tempfile.gettempdir()) / "blackwing_modes_send"
            try:
                r = subprocess.run(python + ["-X", "utf8", str(tool), "build", "--stage", str(stage), "--apply"], cwd=BASE_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=1800, env=dict(os.environ, BW_MODEMAKER_NO_ZIP="1"), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                out.append(json.loads([ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1][7:]))
            except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
                out.append({"errors": [str(exc)]})

        def wait():
            if not out:
                self.root.after(300, wait); return
            self.modes_busy = False
            res = out[0]
            if res.get("applied"):
                self.say("The game modes are in BO7." if res.get("changed") else "BO7 already had these game modes.", "good"); self.fill_maps()
            else:
                why = "; ".join(res.get("errors") or []) or "the checks did not pass"
                self.say("The game modes were not put in: %s" % why, "bad")
                messagebox.showwarning("Game modes", "Nothing was changed.\n\n%s" % why[:900], parent=self.root)
        threading.Thread(target=work, daemon=True).start(); self.root.after(300, wait)

    def fill_maps(self):
        groups = {}
        for i, e in enumerate(self.data.entries):
            mode = MODE_NAMES.get(e.get("mode"), str(e.get("mode")))
            if self.mode.get() in ("All modes", mode):
                on = e is self.entry
                folder = self.map_folder(e)
                state = map_state(folder)
                groups.setdefault((SOURCES.get(e.get("source_game"), str(e.get("source_game"))), mode), []).append(
                    {"key": "m%d" % i, "keywords": f"{mode} {e.get('source_game', '')}", "name": e.get("display_name", "?"), "sub": "   |   ".join(str(e.get(k, "?")) for k in ("host_map_id", "zone_prefix", "worldspawn_id")), "lit": on,
                     "pill": state,
                     "buttons": [{"id":"folder", "text":"Open Map Folder", "kind":"neutral", "on":bool(folder)}] + self.pick_button(on)})
        sections = self.game_map_sections() + self.mode_sections() if self.mode.get() == "All modes" else []
        sections += [
            {"title": g, "note": "%s, %d" % (m, len(c)), "cards": c} for (g, m), c in sorted(groups.items())]
        shown = filter_maps(sections, self.map_word, self.map_status.get())
        self.map_count.set("%d shown" % sum(len(group["cards"]) for group in shown))
        self.maps.set_sections(shown, "No matches. Reset clears the search and filters.")

    def map_folder(self, entry):
        value = entry.get("output_folder")
        folder = BASE / value if value else None
        return folder if folder and folder.is_dir() else None

    def page_changed(self, key):
        self.page_shown_mounts(key)
        if key == "maps":
            self.refresh_backup_badge()
            self.kronos_bar.pack(side="bottom", fill="x", after=self.bar)
        else:
            self.kronos_bar.pack_forget()

    def refresh_client_status(self):
        if not hasattr(self, "client_label"):
            return
        client = self.data.config.get("kronos_client_dir") or ""
        if not client:
            self.client_status.configure(text="NOT SET", fg=U.WARN)
            self.client_label.configure(text="Kronos handoff folder not set", fg=U.DIM)
            self.client_open.state(["disabled"])
            return
        blocked, reason = handoff.is_retail_bo7_path(client)
        if blocked:
            self.client_status.configure(text="BLOCKED", fg=U.BAD)
            self.client_label.configure(text=reason, fg=U.BAD)
            self.client_open.state(["disabled"])
        elif Path(client).is_dir():
            self.client_status.configure(text="READY", fg=U.GOOD)
            self.client_label.configure(text=client, fg=U.DIM)
            self.client_open.state(["!disabled"])
        else:
            self.client_status.configure(text="MISSING", fg=U.WARN)
            self.client_label.configure(text=client + "  (folder not found)", fg=U.WARN)
            self.client_open.state(["disabled"])

    def open_client_folder(self):
        client = self.data.config.get("kronos_client_dir") or ""
        if not client or not Path(client).is_dir():
            self.refresh_client_status()
            return
        ok, reason = validate.open_path(client)
        if not ok:
            self.say(reason, "bad")

    def client_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Select a non-retail Kronos handoff folder")
        if not path:
            return
        blocked, reason = handoff.is_retail_bo7_path(path)
        if blocked:
            self.say(reason, "bad")
        elif self.updates._save("kronos_client_dir", path):
            self.data.config["kronos_client_dir"] = path
            self.refresh_client_status()
            self.refresh_backup_badge()

    def refresh_backup_badge(self):
        if not hasattr(self, "backup_label"):
            return
        client = self.data.config.get("kronos_client_dir") or ""
        slot = (self.entry or {}).get("host_map_id") or ""
        status = handoff.backup_status(client, slot)
        if status["exists"]:
            self.backup_label.configure(text=status["label"], fg=U.GOOD)
            self.restore_button.state(["disabled" if self.busy else "!disabled"])
        else:
            self.backup_label.configure(text="No backup", fg=U.DIM)
            self.restore_button.state(["disabled"])

    def show_dry_run_report(self, result):
        report_text = handoff.format_dry_run_report(result)
        win = updates._window(self.root, f"Dry-Run Report — {result.slot_id}", "680x460")
        win.minsize(540, 320)
        head = tk.Frame(win, bg=U.BG)
        head.pack(fill="x", padx=16, pady=(12, 6))
        status_text = "PASS — Ready to copy" if result.ok else "FAIL — Blocked"
        tk.Label(head, text=status_text, bg=U.BG, fg=U.GOOD if result.ok else U.WARN,
                 font=("Segoe UI", 11, "bold")).pack(side="left")
        tk.Label(head, text=f"{len(result.files_copied)} file(s) · {handoff.format_bytes(result.total_bytes)}",
                 bg=U.BG, fg=U.DIM, font=("Segoe UI", 9)).pack(side="right")
        body = tk.Frame(win, bg=U.BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        box = tk.Text(body, bg=U.CARD, fg=U.FG, relief="flat", bd=0, highlightthickness=0,
                      font=("Consolas", 10), wrap="word", padx=10, pady=8)
        scroll = ttk.Scrollbar(body, command=box.yview)
        scroll.pack(side="right", fill="y")
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True)
        box.tag_configure("PASS", foreground=U.GOOD)
        box.tag_configure("FAIL", foreground=U.BAD)
        for line in report_text.splitlines():
            tag = "PASS" if line.startswith("  PASS") else "FAIL" if line.startswith("  FAIL") else ()
            box.insert("end", line + "\n", tag)
        box.configure(state="disabled")
        win.copy_btn = updates._action(win.footer, "Copy Report", lambda: updates.copy(win, win.copy_btn, report_text))
        updates._action(win.footer, "Close", win.destroy)
        self.dry_run_window = win
        return win

    def send_map(self):
        if self.busy:
            return
        entry = self.entry or {}
        slot = entry.get("host_map_id") or ""
        if not slot:
            self.say("Select a map slot first.", "warn")
            return
        folder = self.map_folder(entry)
        client = self.data.config.get("kronos_client_dir", "")
        dry = bool(self.kronos_dry_run.get())
        if dry:
            if not folder:
                self.say("Select a staged map folder first.", "warn")
                return
        else:
            blocked, reason = handoff.is_retail_bo7_path(client)
            if blocked or not Path(client).is_dir():
                self.say(reason or "Choose a Kronos client folder in Settings.", "warn")
                return
            if not folder or not (folder / "tour_summary.json").is_file():
                self.say("Select a staged map with a tour summary first.", "warn")
                return
            if not messagebox.askyesno("Send to Kronos", f"Copy {slot} to {client}/blackwing_handoff? An existing slot will be backed up.", parent=self.root):
                return
        self.busy = True
        self.send_button.state(["disabled"])
        self.restore_button.state(["disabled"])
        def work():
            try:
                result = handoff.send_to_kronos(slot, folder, client, base=BASE, dry_run=dry)
            except Exception as exc:
                result = handoff.HandoffResult(False, slot, message=str(exc), errors=[str(exc)], dry_run=dry)
            self.q.put(("handoff", result))
        threading.Thread(target=work, daemon=True).start()

    def restore_map_backup(self):
        if self.busy:
            return
        entry = self.entry or {}
        slot = entry.get("host_map_id") or ""
        client = self.data.config.get("kronos_client_dir") or ""
        if not slot or not client:
            self.refresh_backup_badge()
            return
        blocked, reason = handoff.is_retail_bo7_path(client)
        if blocked:
            self.say(reason, "bad")
            return
        status = handoff.backup_status(client, slot)
        if not status["exists"]:
            self.refresh_backup_badge()
            self.say("No backup found for %s." % slot, "warn")
            return
        if not messagebox.askyesno("Restore Backup (.bak)", status["confirm_message"], parent=self.root):
            return
        self.busy = True
        self.send_button.state(["disabled"])
        self.restore_button.state(["disabled"])
        def work():
            try:
                result = handoff.restore_kronos_backup(slot, client, base=BASE)
            except Exception as exc:
                result = handoff.HandoffResult(False, slot, message=str(exc), errors=[str(exc)])
            self.q.put(("restore", result))
        threading.Thread(target=work, daemon=True).start()

    def pick_map(self, key, _button):
        if key.startswith("o:"):
            if _button == "send":
                self.send_modes()
            else:
                self.open_tool("mode_maker.pyw", "Mode Maker")
            return
        if key.startswith("g:"):
            self.port_map(key[2:], _button == "send")
            return
        if _button == "folder":
            folder = self.map_folder(self.data.entries[int(key[1:])])
            if folder:
                ok, reason = validate.open_path(folder)
                if not ok:
                    self.say(reason, "warn")
            return
        self.entry = self.data.entries[int(key[1:])]; self.fill_maps(); self.summary(); self.remember(); self.refresh_backup_badge(); self.say("Picked %s." % self.entry.get("display_name"))

    def pick_hud(self):
        self.data.config["hud_theme"] = self.hud.get(); self.keep()

    # ---- armory
    def armory_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG); self.words(f, "Saber crystal"); self.choice(f, self.crystal, CRYSTALS, self.pick_crystal, 10)
            self.choice(f, self.gun_show, ("All guns", "Everything OK", "Something missing"), self.fill_guns, 17); self.search_field(f, "armory", "Search guns", self.search_guns, 18); return f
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
            if (want == "All guns" or good == (want == "Everything OK")) and matches_query(self.gun_word, g["name"], g["key"], g["tab"], *b):
                on = g["key"] == self.gun
                groups.setdefault(g["tab"], []).append({"key": g["key"], "name": g["name"], "sub": " · ".join(b) or "nothing to check yet", "image": self.gun_picture(g), "lit": g["state"] == "in",
                                                        "pill": STATES.get(g["state"], (g["state"], "dim")), "buttons": self.pick_button(on)})
        self.rack.set_sections([{"title": t, "note": "%d" % len(c), "cards": c} for t, c in groups.items()], "No gun fits that." if self.guns else getattr(self, "gun_problem", "Reading the guns in your game ..."))

    def pick_gun(self, key, _button):
        self.gun = key; self.fill_guns(); self.summary(); self.remember(); self.say("Picked %s." % next((g["name"] for g in self.guns if g["key"] == key), key))

    def pick_crystal(self):
        self.data.config["elemental_variant"] = self.crystal.get(); self.keep()

    # ---- operators
    def ops_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG); self.choice(f, self.op_show, ("Own body", "All"), self.fill_ops, 12); self.search_field(f, "operators", "Search operators", self.search_ops, 22); return f
        self.ops = U.CardList(parent, "Operators", "Who you play as. All shows every operator of the menu; one with a stock body has the name, picture and perk, but a normal BO7 body.", self.pick_op, right=right, card_h=84, pic_w=72); self.fill_ops(); return self.ops

    def search_ops(self, t):
        self.op_word = t; self.fill_ops()

    def fill_ops(self):
        if "operators" not in self.shell_pages():
            return
        cards, self.faces = [], []
        for i, o in enumerate(self.data.operators):
            if (o.get("active") or self.op_show.get() == "All" or self.op_word) and matches_query(self.op_word, o.get("id"), o.get("name"), o.get("slug"), (o.get("match") or {}).get("body")):
                r = {} if o.get("newer") else self.data.rigs.get(o.get("id")) or {}
                body = (o.get("match") or {}).get("body") or ("not in the manifest yet" if o.get("newer") else "BO7 look")
                more = "   |   %s bones, %s missing weights" % (r.get("bones"), r.get("missing_weights")) if r else ""
                text, free = self.data.rig(o) if o.get("active") else "stock body", self.data.playable(o)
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
        if self.data.playable(o):
            self.op = o; self.fill_ops(); self.summary(); self.remember(); self.say("Picked %s." % o.get("name"))
        else:
            self.say("%s is not active in the game yet." % o.get("name"), "warn")

    # ---- check and stage
    def game_class(self):
        """-> what Send to BO7 sends: the open class on Create-a-Class, else the gun and operator picked in the bar. None = it could not be saved"""
        if self.shell.key == "cac":
            p = self.cac_current()
            if any((p["loadout"].get(s) or {}).get("id") for s in ("primary_weapon", "secondary_weapon", "operator")):
                return p if not p["preset_name"] or self.cac_save() else None
        lo = mounts.empty_loadout()
        if self.gun: lo["primary_weapon"] = {"source_game": "", "id": self.gun}
        if self.op: lo["operator"] = {"source_game": "", "id": "%s %s" % (self.op.get("id"), self.op.get("name"))}
        return mounts.make_preset("", lo)

    def game_send(self):
        """shows what BO7 will get, then puts it into BO7's saved picks (tools/bw_class_to_game.py). BO7 must be closed"""
        import bw_class_to_game as game
        p = self.game_class()
        if p is None: return
        if not any((p["loadout"].get(s) or {}).get("id") for s in ("primary_weapon", "secondary_weapon", "operator")):
            self.say("Pick a gun in the Armory or an operator first.", "warn"); return
        r = game.check(BASE_DIR, p)
        if r["ok"]:
            text = "BO7 will get:\n" + "\n".join(r["says"]) + ("\n\nNot sent:\n" + "\n".join(r["left_out"]) if r["left_out"] else "")
            if not messagebox.askokcancel("Send to BO7", text + "\n\nBO7 must be closed.", parent=self.root): return
            r = game.send(BASE_DIR, p)
        self.game_told(r)

    def game_undo(self):
        import bw_class_to_game as game
        self.game_told(game.undo(BASE_DIR))

    def game_told(self, r):
        self.summary()
        if r["ok"]: self.say(r["says"][-1], "good"); return
        self.say(r["problems"][0], "bad"); messagebox.showwarning("Send to BO7", "Nothing was changed.\n\n" + "\n".join(r["problems"]), parent=self.root)

    def leave_note(self):
        """a program of its own (GPL): started, never imported"""
        tool, python = BASE_DIR / "tools" / "leave_a_note" / "note.pyw", qa_python()
        if not tool.is_file() or python is None: self.say("Leave a Note needs Python 3.12 and tools/leave_a_note.", "bad"); return
        try: subprocess.Popen(python + [str(tool)], cwd=str(tool.parent), stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc: self.say("Leave a Note did not start: %s" % exc, "bad")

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
        updates._action(actions, "Clear Old Logs", lambda: self.settings_log("Removed %d older logs, keeping the latest 25." % len(validate.rotate_logs(BASE))))
        tk.Label(frame, text="Kronos Client (Handoff Target)", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        krow = tk.Frame(frame, bg=U.BG)
        krow.pack(fill="x", padx=16, pady=2)
        self.client_status = tk.Label(krow, bg=U.BG, font=("Segoe UI", 9, "bold"), width=9, anchor="w")
        self.client_status.pack(side="left", padx=6)
        updates._action(krow, "Locate…", self.client_folder)
        self.client_open = updates._action(krow, "Open Folder", self.open_client_folder)
        self.client_label = tk.Label(krow, bg=U.BG, fg=U.DIM, anchor="w")
        self.client_label.pack(side="left", padx=8, fill="x", expand=True)
        self.refresh_client_status()
        tk.Label(frame, text="Health Check", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        qa = tk.Frame(frame, bg=U.BG)
        qa.pack(fill="x", padx=16)
        self.qa_button = updates._action(qa, "Run Unattended QA", self.run_qa)
        self.qa_latest = updates._action(qa, "Open Latest QA Report", self.open_latest_qa)
        updates._action(qa, "Leave a Note", self.leave_note)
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
            self.q.put(("games", self.find_games()))
            self.q.put(("installed", self.list_games()))
        except Exception:                                            # not found is no fault: Browse is still there
            pass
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
                result = m[1]
                self.busy = False
                self.send_button.state(["!disabled"])
                self.refresh_backup_badge()
                if result.dry_run:
                    self.say(result.message, "good" if result.ok else "warn")
                    self.show_dry_run_report(result)
                else:
                    self.say(result.message, "good" if result.ok else "bad")
                    if result.ok:
                        messagebox.showinfo(
                            "Send to Kronos",
                            f"Slot: {result.slot_id}\n"
                            f"Copied: {len(result.files_copied)} file(s) ({handoff.format_bytes(result.total_bytes)})\n"
                            f"Target: {result.target_dir}\n"
                            f"Log: {result.log_path or '(none)'}",
                            parent=self.root,
                        )
                    else:
                        messagebox.showerror("Send to Kronos — Blocked", result.message, parent=self.root)
            elif m[0] == "restore":
                result = m[1]
                self.busy = False
                self.send_button.state(["!disabled"])
                self.refresh_backup_badge()
                self.say(result.message, "good" if result.ok else "bad")
                if result.ok:
                    messagebox.showinfo("Restore Backup (.bak)", f"{result.message}\nLog: {result.log_path or '(none)'}", parent=self.root)
                else:
                    messagebox.showerror("Restore Backup (.bak) — Blocked", result.message, parent=self.root)
            elif m[0] == "qa":
                self.qa_done(m[1], m[2])
            elif m[0] == "lists":
                self.lists_done(m[1], m[2])
            elif m[0] == "encoder":
                self.encoder_result(m[1])
            elif m[0] == "line":
                self.write(m[1], m[2])
            elif m[0] == "done":
                self.busy = False; self.check.configure(state="normal"); self.shell.console.progress(None)
                self.say("FAIL: %d check(s), see the log" % m[1] if m[1] else "PASS: all checks", "bad" if m[1] else "good")
            elif m[0] == "catalogs":
                self.catalogs_done(*m[1:])
            elif m[0] == "ops":
                if "baseline" in m[2] and "wanted" in m[2]:
                    self.updates.class_result = (m[2]["baseline"], m[2]["wanted"])
                self.data.operators += m[1]; self.recall("operator"); self.fill_ops(); self.summary()
            elif m[0] == "installed":
                self.games_listed(m[1])
            elif m[0] == "games":
                self.games_found(m[1])
            else:
                self.guns, self.gun_problem = m[1], m[2] or "No gun fits that."; self.recall("gun"); self.fill_guns(); self.summary()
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
    if "--smoke-find" in sys.argv:
        sys.argv.append("--smoke-settings")  # keep the test offline
        root, app = main()
        root.withdraw()
        try:
            app.load_game_maps = lambda: None
            app.game_maps = [{"map": "zm_find_test", "title": "Search fixture", "state": "not out of BO3"}]
            app.shell.show("maps")
            app.search_maps("fixture zm-find")
            if not app.maps.card("g:zm_find_test") or app.map_count.get() != "1 shown":
                sys.exit(1)
            app.map_status.set("STAGED")
            app.fill_maps()
            if app.maps.sections:
                sys.exit(2)
            app.reset_maps()
            if not app.maps.card("g:zm_find_test"):
                sys.exit(3)
            for key in ("maps", "armory", "operators"):
                app.shell.show(key)
                if app.focus_search() != "break":
                    sys.exit(4)
        finally:
            root.destroy()
        sys.exit(0)
    if "--smoke-map-intake" in sys.argv:
        import time
        if [(g, m) for _, g, m in intake.available(BASE)] != [("sample", "plaza")]:
            sys.exit(2)
        root, app = main()
        try:
            app.shell.show("maps")
            root.update()
            panel = intake.window(app)
            root.update()
            next(w for w in panel.winfo_children() if isinstance(w, ttk.Button) and w.cget("text") == "Stage Map").invoke()
            deadline = time.monotonic() + 15
            while panel.winfo_exists() and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
            sys.exit(0 if app.entry and app.entry.get("imported_map") and app.entry in list(intake.saved(BASE)) else 1)
        finally:
            root.destroy()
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
    if "--smoke-catalogs" in sys.argv:                                # clicks Scan Asset Catalogs; the mounted games keep their files, result in exports/logs/smoke_catalogs.json
        import time
        root, app = main()
        try:
            def snap():
                return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for g in mounts.status(app.data.config).values() if g["enabled"] and g["mounted"]
                        for p in Path(g["path"]).rglob("*") if p.is_file() or p.is_dir()}
            app.shell.show("mounts"); root.update(); before = snap(); start = time.monotonic(); app.mount_catalogs.invoke(); ticks = 0
            while getattr(app, "catalog_run", None) and time.monotonic() < start + 70:
                root.update(); ticks += 1; time.sleep(.01)
            took = round(time.monotonic() - start, 1); m = mounts.read_json(BASE_DIR / "mount_manifest.json", {}); app.shell.show("cac"); root.update(); offered = {}
            for gid in mounts.active(app.data.config):
                for slot in ("primary_weapon", "operator", "hud_theme"):
                    app.cac_vars[slot][0].set(gid); app.cac_ids(slot); offered[gid + " " + slot] = len(app.cac_games[slot][1].cget("values"))
            r = {"counts": {g: mounts.catalog(m, g).get("counts") for g in mounts.active(app.data.config)}, "offered": offered, "seconds": took, "window_ticks": ticks,
                 "bak": (BASE_DIR / "mount_manifest.json.bak").is_file(), "game_files_checked": len(before), "game_files_unchanged": before == snap(), "said": app.said}
            r["ok"] = bool(r["counts"]) and any(r["counts"].values()) and r["bak"] and r["game_files_unchanged"]
            (validate.logs_dir(BASE_DIR) / "smoke_catalogs.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
            sys.exit(0 if r["ok"] else 1)
        finally:
            root.destroy()
    if "--smoke-export" in sys.argv:                                  # exports one BO1 gun through the panel into a temp folder; result in exports/logs/smoke_export.json
        import time
        root, app = main()
        try:
            with tempfile.TemporaryDirectory() as d:
                app.shell.show("mounts"); root.update(); app.mount_out.invoke(); root.update(); p = app.export_window.panel; p.out = d; end = time.monotonic() + 150
                def wait():
                    while p.proc and time.monotonic() < end: root.update(); time.sleep(.02)
                    return p.say_label.cget("text")
                p.game.set(mounts.GAMES["bo1"][0]); p.kind.set("Weapons"); p.changed(); p.text.set("galil"); p.find_button.invoke(); found = wait(); p.list.selection_set(0); p.state(); p.go.invoke(); said = wait(); folder = p.folder
                rows = validate.full_map_report(folder) if folder else []; r = {"found": found, "said": said, "summary": p.sum_label.cget("text"), "checks": rows}
                r["ok"] = bool(rows) and not any(x[1] == "FAIL" for x in rows) and p.open_button.instate(["!disabled"])
            (validate.logs_dir(BASE_DIR) / "smoke_export.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
            sys.exit(0 if r["ok"] else 1)
        finally:
            root.destroy()
    if "--smoke-send" in sys.argv:                                    # works out a class for BO7 and writes nothing in the game; exit 0 = it can be sent
        import bw_class_to_game as game
        r = game.check(BASE_DIR, mounts.make_preset("", {"operator": {"id": "1 Luke Skywalker"}, "primary_weapon": {"id": "raygun"}}))
        (validate.logs_dir(BASE_DIR) / "smoke_send.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
        sys.exit(0 if r["ok"] and len(r["says"]) == 2 else 1)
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
