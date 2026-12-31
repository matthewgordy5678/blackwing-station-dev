"""blackwing_launcher.pyw - Blackwing Station desktop launcher. Start with py -3.12 blackwing_launcher.pyw
Pass --create-a-class to open the mounted game picker directly.
Browsing and Review Class leave game files alone. Mount lists, class presets and launcher settings
are saved in the workbench. Send to BO7 has a separate confirmation. Start BO7 opens the Kronos launcher.
py -3.12 blackwing_launcher.pyw --check   runs the dry run without a window (exit code 1 = something failed)"""
import json, os, re, shutil, subprocess, sys, threading, time, queue
import tkinter as tk
import tkinter.font as tkfont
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
import bw_mount_catalog as mount_catalog
import bw_map_intake as intake
import bw_launcher_scan as scanner
import bw_start as starter
import bw_waiting as finished
import bw_launcher_self as own_file
import bw_tool_catalog as catalog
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
    "kronos": "C:/BO7 Kronos/cod25/kronos",
}
CLASS_BASELINE = 738
RENUMBERED = {"LEGO GENERAL GRIEVOUS (FOUR ARMS)": (754, "LEGO GRIEVOUS (FOUR ARMS)")}      # his manifest still says 739, the game gave that to OUTRIDER
CRYSTALS = ("fire", "cryo", "shock", "toxic", "void", "vampiric", "kinetic", "unstable")
EXTINCTION_IDS = ("extinction", "ghosts_extinction", "extinction_preservation")        # all of them open the standalone Extinction menu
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
            badge = card.get("status") or card["pill"][0]
            if card["key"] == "wait":                                     # "Reading your maps ..." stays, whatever is filtered
                cards.append(card)
                continue
            if status == "NOT IN BO7":                                    # every card that is not in the game, the maps too (12-27: only the modes had this word)
                if badge.startswith("IN BO7") or card["pill"][0].startswith("IN BO7"):
                    continue
            elif status not in ("All statuses", badge, card["pill"][0]):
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
        self.on_disk = json.loads(json.dumps(self.config))               # what keep() compares with: only what changed in this window is written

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
        if r and not op.get("newer"):
            return "skeleton checked" if not r.get("issues") else "%d faults in the skeleton" % len(r["issues"])
        return "skeleton checked" if (op.get("frontend") or {}).get("rig_checked") else "skeleton not checked"

    def portrait(self, op):
        n = op.get("hud_portrait")
        p = self.path("portraits") / ("%s.png" % n) if n else None
        if not (p and p.is_file()) and op.get("menu_portrait"): p = self.path("portraits") / ("%s.png" % op["menu_portrait"])          # the name the game's own menu uses
        own = Path(op.get("home", BASE)) / "dds" / "portrait.png" if op.get("id") in self.rigs and not op.get("newer") else None      # a body that is not in the game yet brings its own
        return next((x for x in (p, own) if x and x.is_file()), None)

    def selection(self):
        """the class selection test in a Python that has what it needs -> its answer"""
        interpreter = ["py", "-3.12"] if os.name == "nt" else ["python3"]
        r = subprocess.run(interpreter + ["-B", str(self.path("class_test")), str(self.path("kronos") / "mods")], cwd=BASE, env=starter.child_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            return dict(json.loads(r.stdout.strip().splitlines()[-1]), code=r.returncode)
        except (ValueError, IndexError):
            return {"error": (r.stderr.strip().splitlines() or ["no answer"])[-1][:200]}

    def newer(self, selection=None):
        """operators of the game's menu that the manifest does not know yet"""
        result = selection if selection is not None else self.selection()
        self.renumber(result.get("names", {}))
        have = {(o.get("id"), o.get("name")) for o in self.operators}; pictures = result.get("images", {})
        new = [{"id": int(i), "name": n, "active": True, "home": BASE, "newer": True, "hud_portrait": pictures.get(i)} for i, n in sorted(result.get("names", {}).items(), key=lambda x: int(x[0])) if (int(i), n) not in have]
        self.own_bodies(result, new)
        if result.get("own") and result.get("names"):                    # 12-27: his pack was switched off while the launcher was open, he stayed OWN BODY
            for o in self.operators:
                if (o.get("id") or 0) > CLASS_BASELINE and result["names"].get(str(o["id"])) != o.get("name"): o.update(active=False, newer=False)
        return new

    def own_bodies(self, result, more=()):
        """who really plays with a body of his own: the packs that are switched on in the game say it, not the older manifest. No answer = nothing changes"""
        own, names, pictures = result.get("own"), result.get("names", {}), result.get("images", {})
        for o in self.operators:
            if pictures.get(str(o.get("id"))) and self.first_ones(o): o["menu_portrait"] = pictures[str(o["id"])]
        if not own:
            return
        for o in [*self.operators, *more]:
            i = str(o.get("id"))
            if names.get(i) == o.get("name") or self.first_ones(o):          # a waiting operator does not get the body of the one who has his number
                body = own.get(i); o["active"] = bool(body)
                if body: o["match"] = dict(o.get("match") or {}, body=body[0], pack=body[1])

    def first_ones(self, op):
        return op.get("home") == self.path("operators").parent and 0 < (op.get("id") or 0) <= CLASS_BASELINE

    def renumber(self, names):
        """a waiting operator that is in the game's menu now, under its new number"""
        for o in self.operators:
            number, name = RENUMBERED.get(o.get("name"), (0, ""))
            if number and names.get(str(number)) == name:
                if o.get("id") in self.rigs: self.rigs[number] = self.rigs[o["id"]]
                o.update(id=number, name=name, active=True)

    def playable(self, op):
        """in the game's own menu: its body pack is on, or it is one of the first 738, which play with a stock BO7 body then"""
        return bool(op.get("active") or op.get("newer")) or self.first_ones(op)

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
                data.operators += data.newer(d)
                line(len(d.get("own") or {}) > 0, "operators with a body of their own switched on: %d" % len(d.get("own") or {}), soft=True)
                for i, who, wants in data.clashes(d.get("names", {})):
                    line(False, "number %d is %s in the game, but the manifest gives it to %s: that one needs a new number before it goes in" % (i, who, wants), soft=True)
        except (OSError, subprocess.TimeoutExpired) as e:
            line(False, "class selection test did not finish: %s" % e)
    noface = [o for o in data.operators if data.playable(o) and not data.portrait(o)]
    line(not noface, "portraits of the operators in the game: %d missing" % len(noface), soft=True)
    say("FAIL" if fails else "PASS", "RESULT: %s" % ("%d check(s) failed" % fails if fails else "all checks passed"))
    return fails


SOURCES = {"bo3": "Black Ops III", "bo1": "Black Ops 1", "bo2": "Black Ops 2", "waw": "World at War", "ghosts": "Ghosts", "halo_mcc": "Halo", "generic": "Made by Blackwing", "iw6": "Ghosts", "ttcc": "Toontown", "swbf2_2005": "Battlefront II (2005)", "swbf2": "Battlefront II", "bo7": "Black Ops 7"}
MODE_NAMES = {"zombies": "Zombies", "extinction_preservation": "Extinction", "extinction_to_zombies": "Extinction to Zombies", "ewok_hunt": "Ewok Hunt", "bounty_hunter": "Bounty Hunter"}
STATES = {"in": ("in the game", "good"), "out": ("not on the list", "warn"), "packoff": ("pack is off", "warn"), "ready": ("built, not in", "info"), "converted": ("converted", "info"), "none": ("no pack", "dim")}

# ---- one card per map, with its true state (the list comes from tools/map_port)
# slot of data/host_map_registry.json -> the map One-Click knows; every other slot is "zm_" + its name without "zm_bw_"
SLOT_MAP = {"zm_bw_the_giant": "zm_factory", "zm_bw_kino": "zm_theater", "zm_bw_nacht": "zm_prototype", "zm_bw_harvest": "zm_harvest_feast", "zm_bw_mustafar": "zm_battlefront_mustafar",
            "zm_bw_blackwing": "zm_battlefront_outbreak", "zm_bw_christmas": "zm_yule_market", "zm_bw_ttcc_world": "zm_ttcc_full_map", "zm_bw_mp_alien_town": "zm_mp_alien_town", "zm_bw_mp_alien_town_zm": "zm_mp_alien_town"}
OWN, B3, B3M, B7, GH, TT, CC = "Blackwing's own map", "Black Ops 3", "Black Ops 3 multiplayer", "Black Ops 7 multiplayer", "Ghosts", "Toontown", "Blackwing's own castle map"
KNOWN = {"zm_harvest_feast": ("Harvest Feast", OWN), "zm_battlefront_mustafar": ("Mustafar", OWN), "zm_battlefront_outbreak": ("Blackwing Station", OWN), "zm_yule_market": ("Yuletide of the Dead", OWN),
         "zm_mp_raid": ("Raid", B7), "zm_mp_nuketown": ("Nuketown 2025", B7), "zm_mp_hijacked": ("Hijacked", B7), "zm_mp_shipyard": ("Shipyard", B7), "zm_combine": ("Combine", B3M), "mp_combine": ("Combine", B3M), "mp_sector": ("Sector", B3M),
         "zm_town": ("Point of Contact", GH), "zm_mp_alien_town": ("Point of Contact", GH), "mp_alien_town": ("Point of Contact", GH), "zm_dlc3": ("Awakening", GH), "zm_last": ("Exodus", GH), "zm_beacon": ("Mayday", GH), "zm_armory": ("Nightfall", GH),
         "zm_ttcc_full_map": ("Toontown, the whole world", TT), "zm_ttcc_ttc": ("Toontown Central", TT), "zm_ttcc_dd": ("Donald's Dock", TT), "zm_ttcc_ot": ("Olde Toontown", TT), "zm_ttcc_dg": ("Daffodil Gardens", TT), "zm_ttcc_mm": ("Mezzo Melodyland", TT),
         "zm_ttcc_br": ("The Brrrgh", TT), "zm_ttcc_oz": ("Acorn Acres", TT), "zm_ttcc_dl": ("Drowsy Dreamland", TT), "zm_ttcc_gz": ("Chip 'n Dale's MiniGolf", TT), "zm_ttcc_gs": ("Goofy Speedway", TT),
         "zm_cc_ice_land": ("Ice Land", CC), "zm_cc_volcano": ("Volcano", CC), "zm_cc_barbarian_camp": ("Barbarian Camp", CC), "zm_cc_flower_field": ("Flower Field", CC)}
BO3_MAPS = {"zm_cosmodrome", "zm_castle", "zm_stalingrad", "zm_theater", "zm_moon", "zm_prototype", "zm_tomb", "zm_genesis", "zm_zod", "zm_temple", "zm_sumpf", "zm_factory", "zm_asylum", "zm_island"}
# word: (badge, colour, what the status box calls it, heading, words when the map list gives no reason, buttons)
OPEN = ("open", "Open", "soft"); SEND = ("send", "Send to BO7", "primary"); MAKE = ("send", "Make and send", "primary"); AGAIN = ("send", "Try again", "primary")
MAP_LOOK = {
    "own_level": ("IN BO7, OWN LEVEL", "good", "IN BO7", "In your BO7", "Stands on its own level.", (OPEN,)),
    "over_bo7_map": ("OVER A BO7 MAP", "warn", "IN BO7", "In your BO7", "Stand-in: it plays over one of BO7's maps, not on its own level.", (OPEN,)),
    "in": ("IN BO7", "good", "IN BO7", "In your BO7", "In your BO7.", (OPEN,)),
    "off": ("SWITCHED OFF", "warn", "SWITCHED OFF", "In the game folder, but switched off", "Not in the game right now. Open it, then press Load this map.", (OPEN,)),
    "building": ("BEING BUILT", "info", "BEING BUILT", "Being built now", "It is being built right now. Leave the PC on.", ()),
    "ready": ("FINISHED", "good", "CAN BE SENT", "Finished, can be sent", "Finished. It was not played in BO7 yet.", (SEND,)),
    "stopped": ("BUILD STOPPED", "bad", "BUILD STOPPED", "The last build stopped", "The last build stopped and gave no reason.", (AGAIN,)),
    "built": ("BUILT, NOT IN BO7", "warn", "BUILT, NOT IN BO7", "Built before, but it does not fit the game any more", "Built before, but the game changed since. Make and send builds it again from the start.", (MAKE,)),
    "half": ("PARTLY BUILT", "warn", "PARTLY BUILT", "Partly built", "Converted, but not finished for BO7. Making it can take hours.", (MAKE,)),
    "source": ("NOT CONVERTED", "dim", "NOT CONVERTED", "Not converted yet", "Its files are on this PC. Making it for BO7 can take hours.", (MAKE,)),
    "broken": ("CONVERT AGAIN", "bad", "BUILD STOPPED", "The last build stopped", "Its conversion has a fault. Copy it again with Take Everything.", (("take", "Take Everything", "soft"),)),
    "missing": ("NOT EXPORTED", "dim", "NOT EXPORTED", "Not on this PC yet", "Its files were not taken out of the game yet.", ()),
}
MAP_ORDER = ("own_level", "over_bo7_map", "in", "off", "building", "ready", "stopped", "broken", "built", "half", "source", "missing")
AGAIN_WORDS = "If you send the map here instead, it is made again from the start."          # the map list says it last, and a card cuts the end off


def map_word(m):
    """the state of one row of the map list as one word of MAP_LOOK: its "status" when there is one, else (an older list) out of the sentence in "state" """
    s = str(m.get("state", "")); status = m.get("status") or s
    if s.startswith("converted from") and ", but " in s: return "broken"
    if status in MAP_LOOK and status != "source": return status
    if "switched off" in s: return "off"
    if s.startswith("in Kronos"): return "in"
    if s == "not out of BO3": return "missing"
    if s == "package ready": return "ready"
    if "stopped" in s.lower(): return "stopped"
    if "not converted" in s or "not started" in s or s.startswith("multiplayer map"): return "source"
    return "half"


def map_name(m):
    """-> (title, game): the real name, never a file name when a better one is known"""
    n, title, game = m["map"], str(m.get("title") or ""), str(m.get("game") or m.get("other") or "")
    known = KNOWN.get(n, ("", ""))
    if not title or title == n or title.endswith("(multiplayer)"):
        title = known[0] or title.replace(" (multiplayer)", "") or n
    return title.replace("Bloodgulch", "Blood Gulch"), game or known[1] or (B3 if n in BO3_MAPS else GH if n.startswith("mp_alien_") else "game not known")


def map_line(m):
    """the name with its game behind it, the game only once"""
    title, game = map_name(m); return title if game.lower() in title.lower() else "%s (%s)" % (title, game)


def one_each(rows):
    """a multiplayer map that is being made into a Zombies map is in the list twice (mp_x and zm_x): the one that is further stays"""
    have = {m["map"] for m in rows}; twin = lambda n: n.startswith("mp_") and ("zm_" + n[3:] in have or "zm_" + n in have or KNOWN.get(n) and any(KNOWN.get(h) == KNOWN[n] for h in have if h != n))
    alien = {"mp_alien_armory": "zm_armory", "mp_alien_beacon": "zm_beacon", "mp_alien_dlc3": "zm_dlc3", "mp_alien_last": "zm_last"}
    out, seen = [], set()
    for m in rows:
        if m["map"] in seen or twin(m["map"]) or alien.get(m["map"]) in have: continue
        seen.add(m["map"]); out.append(m)
    return out


def map_cards(rows, slots=(), folder=lambda e: None, picked=None):
    """-> (cards, {map: number of its slot}). rows = the map list, slots = the entries of the registry"""
    rows, at = one_each(rows), {}
    names = [map_name(m) for m in rows]
    have = {m["map"]: game for m, (_title, game) in zip(rows, names)}
    for i, e in enumerate(slots):
        n = slot_map(e)
        if n in have and n not in at and compatible_slot(e, have[n]): at[n] = i
    cards = []
    for m, (title, game) in zip(rows, names):
        n, w = m["map"], map_word(m); badge, colour, status, head, words, buttons = MAP_LOOK[w]
        if n.startswith("zm_mp_") and game.startswith("Black Ops 7") and w in ("over_bo7_map", "in"):          # BO7's own map: nothing of ours stands in for it
            badge, colour, words = "IN BO7", "good", "BO7's own map, made into a Zombies map."
        why = " ".join(str(m.get("why") or "").split()); sub = why or words
        if w == "source" and game.startswith("Own"): sub = sub.replace("Taken out of its game.", "It is one of your own maps.")
        if w == "broken" and not why: why = m["state"].split(", but ", 1)[1]; sub = why[:1].upper() + why[1:] + ". Copy it again with Take Everything."
        if w == "over_bo7_map" and badge == "OVER A BO7 MAP" and "stand-in" not in sub.lower(): sub = "Stand-in: " + sub[:1].lower() + sub[1:]
        if AGAIN_WORDS in sub and w in ("source", "half"):                              # 12-27: an old build that does not fit any more said NOT CONVERTED, and what the button does was cut off
            w = "built"; badge, colour, status, head, _words, buttons = MAP_LOOK[w]
            sub = "Make and send builds it again from the start, and that takes hours. " + " ".join(sub.replace(AGAIN_WORDS, "").split())
        name = title if game.lower() in title.lower() else "%s  (%s)" % (title, game)
        if names.count((title, game)) > 1: name += "  " + n                                # two builds of one map: the file name is all that is different
        if w == "off" and "built again" in why:                                            # a click on Load this map can not help here
            buttons = () if m.get("by_hand") else (MAKE,)
            sub = "Its script part is missing in the game. " + ("One-Click Map can not repair that, because its level was put in by hand. Ask Claude to repair it." if m.get("by_hand") else "It has to be built again. That can take hours.")
        b = [{"id": i, "text": t, "kind": k} for i, t, k in buttons]
        if m.get("package") and w in ("own_level", "over_bo7_map", "in", "off"): b.append({"id": "send", "text": "Put in the newer one", "kind": "primary"})
        if not b: b = [{"id": "none", "text": "Needs a repair" if w == "off" else "Being built" if w == "building" else "Not here yet", "kind": "ghost", "on": False}]
        if n in at and folder(slots[at[n]]): b.insert(0, {"id": "folder", "text": "Open Map Folder", "kind": "neutral"})
        cards.append({"key": "g:" + n, "name": name, "title": title, "sub": sub, "game": game, "word": w, "status": status, "head": head, "lit": w in ("own_level", "over_bo7_map", "in"), "picked": n == picked,
                      "keywords": "%s %s %s" % (n, game, slots[at[n]].get("host_map_id", "") if n in at else ""), "pill": (badge, colour), "buttons": b, "package": m.get("package") or ""})
    return sorted(cards, key=lambda c: (MAP_ORDER.index(c["word"]), c["game"].lower(), c["name"].lower())), at


def slot_map(entry):
    n = str(entry.get("host_map_id", ""))
    return SLOT_MAP.get(n) or "zm_" + n.replace("zm_bw_", "", 1)


_CLASS_SOURCES = {"World at War": "waw", "Black Ops 1": "bo1", "Black Ops 2": "bo2",
                  B3: "bo3", B3M: "bo3", "Black Ops 4": "bo4", GH: "ghosts"}


def compatible_slot(entry, game):
    """Keep older custom slots, but never merge two known, different source games."""
    source = mount_catalog.MAP_GAME.get(entry.get("source_game"))
    actual = _CLASS_SOURCES.get(game)
    return not source or not actual or source == actual


def class_maps(entries, cards):
    """Keep map references portable. Only match a unique source + One-Click key, never a title.

    In particular, WaW and BO3 both have a Shi No Numa. Two Ghosts mode variants
    can also point at one card. Keep ambiguous slots visible as registry-only.
    """
    rows, _ = mount_catalog.maps(entries, None)
    slots, targets = {}, {}
    for row in rows:
        key = slot_map({"host_map_id": row["asset_id"]})
        slots.setdefault((row["source_game"], key), []).append(row)
    keys = {}
    for card in cards:
        keys[card["key"]] = keys.get(card["key"], 0) + 1
    for card in cards:
        game = _CLASS_SOURCES.get(card["game"])
        key = card["key"].removeprefix("g:")
        if not game or keys[card["key"]] != 1 or not re.fullmatch(r"g:[a-zA-Z0-9_][a-zA-Z0-9_.-]*", card["key"]):
            continue
        matches = slots.get((game, key), [])
        direct = "one_click:" + key
        if len(matches) == 1:
            row = matches[0]
        else:
            row = mount_catalog.row("map", game, direct, card["title"], "map:" + direct, "")
            rows.append(row)
        row["state"] = "map_" + card["word"]
        targets[game, row["asset_id"]] = key
        targets[game, direct] = key  # a saved direct pick survives a later registry entry
    return rows, targets


def class_state(row):
    state = row["state"]
    if state in ("map_own_level", "map_over_bo7_map", "map_in"):
        return {"map_own_level": "Own level files", "map_over_bo7_map": "Host map files", "map_in": "Installed files"}[state]
    if state.startswith("map_") and state[4:] in MAP_LOOK:
        return MAP_LOOK[state[4:]][0].capitalize().replace("bo7", "BO7")
    return mounts.STATE_LABEL.get(state, "Custom binding")


def map_sections(cards):
    """the cards under one heading per state, the maps in the game first"""
    out = []
    for w in MAP_ORDER:
        head, some = MAP_LOOK[w][3], [c for c in cards if c["word"] == w]
        if not some: continue
        if out and out[-1]["title"] == head: out[-1]["cards"] += some
        else: out.append({"title": head, "cards": some})
    for s in out:
        n = len(s["cards"]); s["note"] = "%d map%s" % (n, "" if n == 1 else "s")
        own = sum(c["word"] == "own_level" for c in s["cards"])
        if own: s["note"] += ", %d on their own level (BO7 holds 2 at a time)" % own
    return out


# the mode box -> does a map or a mode of the game belong there
EXTINCTION_MAPS = ("point of contact", "nightfall", "mayday", "awakening", "exodus")


def extinction_map(card):
    """one of the five Ghosts Extinction maps (a Ghosts multiplayer map is not one)"""
    return card["game"] == GH and (not card.get("title") or any(n in card["title"].lower() for n in EXTINCTION_MAPS))


def map_in_mode(card, mode):
    """Extinction and Zombies never share a map: the five Extinction maps stand under Extinction only (owner 12-27)"""
    if mode == "All modes": return True
    if mode == "Extinction": return extinction_map(card)
    return mode in ("Zombies", "Extinction to Zombies") and not extinction_map(card) and (mode == "Zombies" or card["game"] == GH)


def mode_in_mode(m, mode):
    return mode == "All modes" or mode.lower() in (m["id"].lower(), m["name"].lower())


# ---- Shortcuts shown first, followed by the discovered studio and registry entries.
TOOLS = (
    ("One click", (
        ("bw_all_tools.pyw", "All Tools", "Every tool in one window, with a search. Several can be open at once."),
        ("bw_take_all.pyw", "Take Everything", "Copies maps, guns, characters and sounds out of your games."),
        ("bw_one_click.pyw", "One-Click Map", "Convert maps, check for missing objects and upgrade lighting, textures and color."),
        ("bw_put_into_bo7.pyw", "Put Into BO7", "Finished updates: put them into BO7 or take them out again."),
        ("kronos_merge.pyw", "Kronos Merge", "Adds a mod that somebody sent you."),
        ("bw_universal_port.pyw", "Universal Port", "Turns a gun, a character or a map of any game into one checked folder."))),
    ("Guns and characters", (
        ("weapon_maker.pyw", "Weapon Tool", "Every gun in one window: look at it, put it in, take it out."),
        ("bw_character_studio.pyw", "Character Studio", "Your own operators and zombies."),
        ("movement_tool.pyw", "Movement Tool", "Transfer animation clips or match a whole cast with All enemies."),
        ("voice_maker.pyw", "Voice Maker", "Voice lines for the operators."),
        ("perk_maker.pyw", "Perk Maker", "Perks, ammo mods and field upgrades."))),
    ("Maps and modes", (
        ("bw_map_studio.pyw", "Map Studio", "All map tools in one window."),
        ("map_maker.pyw", "Map Maker", "Build or change a map room by room."),
        ("mode_maker.pyw", "Mode Maker", "Make and change game modes."),
        ("ee_maker.pyw", "Easter Egg Maker", "Quests and boss fights without code."),
        ("round_maker.pyw", "Round Maker", "How many zombies each round and how strong they are."))),
    ("Look and sound", (
        ("hud_maker.pyw", "HUD Maker", "Move and change the pieces on your screen."),
        ("menu_maker.pyw", "Menu Maker", "Change the mod menu in the game."),
        ("sound_maker.pyw", "Music & Sound Maker", "Music and sounds of the game."),
        ("text_maker.pyw", "Text Maker", "Every name and text the player reads."))),
    ("Look and check", (
        ("model_viewer.pyw", "Model Viewer", "Look at a converted model from all sides."),
        ("playtest_center.pyw", "Playtest Center", "Test packages: put in, play, take out."),
        ("log_doctor.pyw", "Log Doctor", "Reads BO7's log and says in plain words what went wrong."),
        ("backup_manager.pyw", "Backup Manager", "Every backup, and how to go back to it."),
        ("blackwing_studio.pyw", "Blackwing Studio", "All the other tools in one list."))),
)
# windows that can put a map into BO7: they change the menu file of the game, and so do the game modes. Never both at once
MAP_WINDOWS = ("bw_waiting.py", "bw_one_click.pyw", "bw_put_into_bo7.pyw", "bw_map_picker.pyw", "bw_port_game.py put")


def tidy_selftest(base, config):
    """the launcher's own self-test once left a class and a switched-off box behind. Only those are put right: a class with the test's own gun
    'smoke_weapon' moves to exports/logs/selftest (nothing is deleted). -> what changed in the config"""
    presets, name = mounts.presets_dir(base), "Smoke Test"; f = presets / (name + ".json")
    gun = lambda p: (((mounts.read_json(p, {}) or {}).get("loadout") or {}).get("primary_weapon") or {}).get("id")
    if f.is_file() and gun(f) != "smoke_weapon": return {}                   # his own class with that name stays, and so does the rest
    for p in (f, f.with_name(f.name + ".bak")):
        if p.is_file() and gun(p) == "smoke_weapon":
            to = Path(base) / "exports" / "logs" / "selftest"; to.mkdir(parents=True, exist_ok=True); os.replace(p, to / p.name)
    if config.get("last_class_preset") != name: return {}
    changed = {"last_class_preset": ""}; config["last_class_preset"] = ""
    found = (mounts.read_json(Path(base) / "exports" / "logs" / "smoke_mounts.json", {}) or {}).get("found") or []
    g = (config.get("game_mounts") or {}).get(found[0]) if found else None
    if isinstance(g, dict) and g.get("asset_toggles") == {"maps": False, "weapons": True, "operators": True, "hud": True}:      # exactly what the test clicks
        g["asset_toggles"]["maps"] = True; changed["game_mounts"] = config["game_mounts"]
    return changed


def gun_art(path, hologram, size):
    """the picture of one gun for its card (a PIL picture, so it can be made beside the window); blue with lines when the gun is not in the game"""
    from PIL import Image, ImageChops, ImageOps
    with Image.open(path) as im:
        im = im.convert("RGBA")
    box = im.getchannel("A").getbbox()
    im = im.crop(box) if box else im
    im.thumbnail(size, Image.LANCZOS)
    if hologram:
        a = im.getchannel("A"); lines = Image.new("L", (1, im.size[1])); lines.putdata([105 if y % 3 == 0 else 215 for y in range(im.size[1])])
        im = ImageOps.colorize(ImageOps.autocontrast(im.convert("L"), cutoff=1), (22, 74, 136), (196, 238, 255)).convert("RGBA")
        im.putalpha(ImageChops.multiply(a, lines.resize(im.size)))
    return im


def face_art(path, _hologram, size):
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGBA"); im.thumbnail(size); return im


class Launcher:
    """the window, made of the shared Blackwing parts (tools/bw_ui.py) like the other tools"""

    def __init__(self, root):
        self.root, self.data, self.q, self.busy = root, Data(), queue.Queue(), False
        try:
            changed = tidy_selftest(BASE_DIR, self.data.config)
            if changed: validate.save_config(CONFIG, changed)
        except (OSError, ValueError): pass                               # another program has the file: next start
        self.guns, self.entry, self.op, self.gun, self.pics = [], None, None, None, {}
        self.map_pick, self.mode_pick = None, None                      # what Send to BO7 sends besides the gun and the operator
        self.running, self.art_todo, self.art_lock, self.art_on = {}, {}, threading.Lock(), False      # tools that are open | pictures that still have to be made
        self.waiting, self.stamps_seen, self.looked = {}, None, 0.0
        self.gun_word, self.op_word, self.map_word = "", "", ""
        self.search_fields = {}
        self.tool_failures = {}
        self.tool_library = catalog.Library(BASE_DIR / "tools")
        root.bind("<Control-k>", self.find_tool, add="+")
        root.bind("<Control-f>", self.focus_search, add="+")
        c = self.data.config
        self.hud = tk.StringVar(root, c["hud_theme"]); self.crystal = tk.StringVar(root, c.get("elemental_variant", CRYSTALS[0]))
        self.mode, self.gun_show, self.op_show = tk.StringVar(root, "All modes"), tk.StringVar(root, "All guns"), tk.StringVar(root, "Own body")
        self.shell = U.Shell(root, "Launcher", [("games", "Games", self.games_page), ("mounts", "Game Mounts", self.mounts_page), ("cac", "Create-a-Class", self.cac_page), ("maps", "Maps & Modes", self.maps_page), ("armory", "Armory", self.armory_page),
                                                ("operators", "Operators", self.ops_page), ("tools", "Tools", self.tools_page), ("settings", "Settings", self.settings_page),
                                                ("log", "Check log", self.log_page)])
        banner = tk.Frame(self.shell.body, bg=U.SIDE)
        banner.pack(fill="x", before=self.shell.body.pack_slaves()[0])
        self.updates = updates.UpdateBadge(banner, BUILD_VERSION, lambda: c.get("releases_url") or updates.DEFAULT_URL,
                                           self.say, base=BASE_DIR, config=c, built=BUILD_DATE)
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
        self.play_button = U.Button(bar, text="Start BO7", kind="go", command=self.start_game); self.play_button.pack(side="right", padx=(8, 22), pady=10)
        self.game_send_button = U.Button(bar, text="Send to BO7", kind="primary", command=self.game_send); self.game_send_button.pack(side="right", pady=10)
        U.Button(bar, text="Undo Send", kind="ghost", command=self.game_undo).pack(side="right", padx=8, pady=10)
        self.check = U.Button(bar, text="Check files", kind="soft", command=self.run_check); self.check.pack(side="right", pady=10)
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
        self.recall("map"); self.recall("mode"); self.summary(); self.say("Pick a map, a gun or an operator, then press Send to BO7.")
        threading.Thread(target=self.load_live, daemon=True).start()
        root.after(100, self.pump); root.after(300, lambda: self.load_game_maps()); root.after(2500, lambda: self.load_waiting()); root.after(500, self.watch_tools)
        root.bind("<FocusIn>", self.came_back, add="+")
        try:                                                             # the easy side (owner 12-27: a 10 year old has to understand it): Home with five steps, plain words. It never stops the launcher
            import bw_launcher_easy; bw_launcher_easy.attach(self)
        except ImportError: pass
        root.after(1200, self.extinction_files)

    def say(self, text, kind="dim"):
        self.said = text; self.shell.console.say(text, kind)

    def open_releases(self):
        try:
            repo = updates.repository(self.updates.url())
            webbrowser.open("https://github.com/" + repo + "/releases")
        except (ValueError, TypeError, OSError) as exc:
            self.say(str(exc), "bad")

    def summary(self):
        names = [self.map_title(self.map_pick) if self.map_pick else (self.entry or {}).get("display_name") if (self.entry or {}).get("imported_map") else None, self.mode_title(self.mode_pick),
                 next((g["name"] for g in self.guns if g["key"] == self.gun), None), (self.op or {}).get("name")]
        names = [n for n in names if n]
        self.picked.configure(text="Picked:  " + ("   |   ".join(names) or "nothing yet") + "\n" + self.in_bo7())

    def map_title(self, name):
        m = next((m for m in getattr(self, "game_maps", []) if m["map"] == name), {"map": name}); return map_line(m)

    def mode_title(self, key):
        return next((m["name"] for m in self.modes() if m["id"] == key), None) if key else None

    def keep(self):
        try:
            mounts.check_output(BASE_DIR, CONFIG, self.data.config)
            now, old = json.loads(json.dumps(self.data.config)), self.data.on_disk      # 12-27: an older window wrote all its old settings back over the new ones
            changed = {k: v for k, v in now.items() if k not in old or old[k] != v}
            if changed or not CONFIG.is_file(): validate.save_config(CONFIG, changed or now)
            self.data.on_disk = now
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
        self.games = U.CardList(parent, "Games", "Copy & Paste copies everything out of a game and converts it. Your games are never changed.", self.pick_game, right=right)
        self.fill_games()
        return self.games

    def fill_games(self):
        cards, rows = [], getattr(self, "installed", []); at = {self.same(r.get("folder")): r for r in rows if r.get("folder")}; self.browse = {}
        for key, (label, _p, _e) in GAMES.items():
            twin = at.get(self.same(self.data.config["mounted_games"].get(key, "")))
            if twin: self.browse[twin["id"]] = key; continue             # one card per game: the one with the buttons
            folder = self.data.config["mounted_games"].get(key, ""); good, why = mounted(key, folder)
            cards.append({"key": key, "name": label, "sub": "%s   (%s)" % (folder, why) if folder else "No folder chosen yet.", "lit": good, "pill": ("MOUNTED", "good") if good else ("NOT FOUND", "dim"),
                          "buttons": [{"id": "pick", "text": "Browse", "kind": "neutral"}]})
        look = {"ready": ("READY", "good"), "part": ("PARTLY", "good"), "not yet": ("NOT YET", "dim"), "no": ("LEFT ALONE", "dim")}; rest = []
        for r in rows:
            use = bool(r["what"]) and r["reader"] in ("own", "graywolf") and r["state"] in ("ready", "part")
            on = r["id"] not in self.data.config["game_mounts"] or bool(self.data.config["game_mounts"][r["id"]]["enabled"])
            rest.append({"key": "pc:" + r["id"], "name": r["name"], "sub": ("Take out: " + ", ".join(r["what"]) + ("   " if r["why"] else "") if r["what"] else "") + r["why"], "lit": use, "pill": look.get(r["state"], (r["state"], "dim")),
                         "buttons": ([{"id": "pick", "text": "Browse", "kind": "ghost"}] if r["id"] in self.browse else []) + ([{"id": "export", "text": "Export", "kind": "neutral"}, {"id": "all", "text": "Copy & Paste", "kind": "primary", "tip": "Takes everything out of this game and converts it. Big games take hours and a lot of space."}] if use else [])})
            if use and not on: rest[-1].update(pill=("SWITCHED OFF", "warn"), sub="Tick Mount for it on the Game Mounts page first.")
        rest.sort(key=lambda c: c["pill"][0] not in ("READY", "PARTLY", "SWITCHED OFF"))
        wait = self.waiting_cards(); good = sum(bool(c["buttons"]) and c["pill"][0] in ("READY", "PARTLY") for c in rest)
        self.games.set_sections(([{"title": "Finished, waits for your yes", "cards": wait}] if wait else []) +
                                ([{"title": "Your games", "note": "%d can be copied with one click" % good, "cards": rest}] if rest else []) +
                                ([{"title": "Not found on this PC" if rows else "Your games", "note": "" if rows else "looking for more games ...", "cards": cards}] if cards else []))

    @staticmethod
    def same(folder):
        return os.path.normcase(os.path.normpath(str(folder))) if folder else ""

    # ---- finished things that wait for his yes (tools/bw_waiting.py looks, the tool behind the button asks)
    def waiting_out(self):
        """-> the finished updates that can go in now: not in BO7, and not waiting for another one first. The Games card and the button on Maps & Modes count these"""
        return [u for u in (getattr(self, "waiting", None) or {}).get("updates", []) if u.get("state") == "out" and not u.get("blocked")]

    def waiting_cards(self):
        out, new = [], self.waiting_out(); later = [u for u in self.waiting.get("updates", []) if u.get("state") == "out" and u.get("blocked")]
        if new or later:                                                 # 12-27: one that waits for another one was counted as ready
            out.append({"key": "wait:updates", "name": "%d finished update%s not in BO7" % (len(new), " is" if len(new) == 1 else "s are") if new else "Finished, but waits for something else first",
                        "sub": "   |   ".join([u["name"] for u in new] + ["%s waits: %s" % (u["name"], u["blocked"]) for u in later]), "pill": ("NOT IN BO7", "warn") if new else ("WAITS", "dim"),
                        "buttons": [{"id": "look", "text": "Look at them", "kind": "primary" if new else "soft", "tip": "Opens Put Into BO7. It asks before anything changes."}]})
        for m in self.ready_maps():
            out.append({"key": "wait:map:" + m["map"], "name": "Map: " + m["title"], "sub": m.get("why", ""), "pill": ("FINISHED", "good"),
                        "buttons": [{"id": "put", "text": "Put into BO7", "kind": "primary", "tip": "Opens a black window that asks you first. BO7 must be closed."}]})
        return out

    def ready_maps(self):
        """finished maps that are not in the game: what the map list says, else (an older list) the quick look of tools/bw_waiting.py"""
        rows = getattr(self, "game_maps", None) or []
        if any("status" in m for m in rows):
            out = [{"map": m["map"], "title": map_line(m), "why": m.get("why", ""), "package": m["package"]} for m in rows if map_word(m) == "ready" and m.get("package")]
        else: out = [dict(m, title=map_line(m)) for m in self.waiting.get("maps", []) if m.get("state") == "ready" and m.get("map")]
        return sorted(out, key=lambda m: m["title"].lower())              # 12-27: the cards changed places at every look

    def load_waiting(self):
        """asked in the background, changes nothing"""
        tool, python = BASE_DIR / "tools" / "bw_waiting.py", qa_python()
        if getattr(self, "waiting_busy", False): self.waiting_again = True; return      # it is being read right now, maybe the state of before: once more after that
        if not tool.is_file() or python is None: return
        self.waiting_busy, self.waiting_again = True, False

        def look():
            try:
                p = starter.popen(python + ["-B", "-X", "utf8", str(tool), "--json"], cwd=str(BASE_DIR), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                try: out, _ = p.communicate(timeout=300)
                except subprocess.TimeoutExpired: p.kill(); raise
                self.q.put(("waiting", json.loads(out.decode("utf-8", "replace").strip().splitlines()[-1])))
            except (OSError, ValueError, IndexError, subprocess.SubprocessError): self.q.put(("waiting", None))
        threading.Thread(target=look, daemon=True).start()

    def waiting_done(self, found):
        self.waiting_busy = False
        if getattr(self, "waiting_again", False): self.load_waiting()
        if not isinstance(found, dict): return                          # not known: no card, and nothing false either
        self.waiting = found; n = len(self.waiting_out())
        if hasattr(self, "put_button"): self.put_button.configure(text="Put Into BO7 (%d)" % n if n else "Put Into BO7")
        if hasattr(self, "games"): self.fill_games()
        if hasattr(self, "maps"): self.fill_maps()

    def put_map_in(self, name, package):
        """one finished map: a black window asks him, checks every file and makes the backup"""
        return self.open_tool("bw_waiting.py", "Put a Map Into BO7", "put", package, console=True)

    def pick_game(self, key, button):
        if key.startswith("wait:"):
            m = next((m for m in self.ready_maps() if "wait:map:" + m["map"] == key), None)
            if button == "look": self.put_into_bo7()
            elif button == "put" and m: self.put_map_in(m["map"], m["package"])
            elif not button: self.say("%s is finished and not in BO7 yet. Put into BO7 asks you first." % m["title"] if m else "Look at them opens Put Into BO7. It asks before anything changes.")
            return
        if key.startswith("pc:"):
            r = next((r for r in getattr(self, "installed", []) if r["id"] == key[3:]), None)
            if not r: return
            if button == "all" and self.mount_on(r): self.take_everything(r["id"])
            elif button == "export" and r["what"]: self.export_from_game(r)
            elif not button: self.say("%s: %s" % (r["name"], r["why"] or ", ".join(r["what"])))
            if button != "pick" or r["id"] not in getattr(self, "browse", {}): return
            key = self.browse[r["id"]]
        folder = filedialog.askdirectory(parent=self.root, title="Folder of " + GAMES[key][0]) if button else ""
        if folder:
            good, why = mounted(key, folder); own = key in self.data.config["game_mounts"] and mounts.is_mounted(key, folder)
            if own: self.data.config["game_mounts"][key].update(path=folder, install_path=folder)      # the tools read this one: only the game's own folder, never an export (12-27)
            self.data.config["mounted_games"][key] = folder; self.keep(); self.fill_games()
            if good and not own and key in self.data.config["game_mounts"]: why += ". That is an export folder: the game's own folder stays as it is on Game Mounts"
            self.say("%s: %s" % (GAMES[key][0], why), "good" if good else "warn")
            if own and hasattr(self, "mount_rows"): self.fill_mounts()

    def mount_on(self, r):
        """the tools refuse a Call of Duty that is switched off on Game Mounts, so say it before a window opens"""
        if r["reader"] == "graywolf" and not mounts.status(self.data.config).get(r["id"], {}).get("enabled"):
            self.say("Tick Mount for %s on the Game Mounts page first." % r["name"], "warn"); return False
        return True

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
        o, last = self.op or {}, self.data.config.get("last_picks"); last = last if isinstance(last, dict) else {}
        d = {"gun": self.gun or "", "operator": [o["id"], o.get("name")] if o else [], "map": (self.entry or {}).get("host_map_id", "")}
        n = getattr(self, "map_pick", None) or (last.get("map_pick") if not getattr(self, "game_maps", None) and d["map"] == last.get("map", "") else None)
        if n: d["map_pick"] = n                                          # a map card (12-27: it was forgotten); until the map list is read the one of last time stays
        if getattr(self, "mode_pick", None): d["mode"] = self.mode_pick
        self.data.config["last_picks"] = d; self.keep()

    def recall(self, what):
        """puts a pick of last time back when it is still there and nothing else was picked since"""
        last = self.data.config.get("last_picks"); last = last if isinstance(last, dict) else {}
        if what == "gun" and not self.gun: self.gun = next((g["key"] for g in self.guns if g["key"] == last.get("gun") and g.get("state", "in") == "in"), None)
        if what == "operator" and not self.op: self.op = next((o for o in self.data.operators if [o.get("id"), o.get("name")] == last.get("operator") and self.data.playable(o)), None)
        if what == "map" and not self.entry: self.entry = next((e for e in self.data.entries if last.get("map") and e.get("host_map_id") == last["map"]), None)
        if what == "mode" and not self.mode_pick: self.mode_pick = next((m["id"] for m in self.modes() if last.get("mode") and m["id"] == last["mode"]), None)
        if what == "map_pick" and not getattr(self, "map_pick", None) and last.get("map_pick") and (self.entry or {}).get("host_map_id", "") == last.get("map", "") and self.map_card(last["map_pick"]):
            self.map_pick = last["map_pick"]                               # only once the map list is read, and only when that card is still there

    def in_bo7(self):
        try:
            import bw_class_to_game as game
            hero, gun = game.current(self.data.path("kronos"))
        except (OSError, ValueError, KeyError, TypeError, ImportError):
            return ""
        return "In BO7 now:  %s   |   %s" % (next((o.get("name") for o in self.data.operators if o.get("id") == hero and self.data.playable(o)), "operator %s" % hero) if hero else "BO7's own operator",
                                             next((g["name"] for g in self.guns if g["key"] == gun), gun) if gun else "no custom gun")

    # ---- game mounts (read-only: only exists checks inside the game folders)
    def mounts_page(self, parent):
        frame = tk.Frame(parent, bg=U.BG)
        U.PageHead(frame, "Game Mounts", "Choose maps and items to browse. Finding files does not verify ownership.",
                   right=lambda p: U.Button(p, text="Create-a-Class", kind="soft", command=lambda: self.shell.show("cac"))).pack(fill="x")
        top = tk.Frame(frame, bg=U.BG); top.pack(fill="x", padx=16, pady=(4, 8))
        self.mount_scan = updates._action(top, "Scan Installs", self.scan_mounts)
        self.mount_export = updates._action(top, "Save the List of My Games", self.export_mounts)
        self.mount_catalogs = updates._action(top, "Look What Is in My Games", self.scan_catalogs)
        self.mount_lists = updates._action(top, "Refresh Lists", self.refresh_lists)
        self.mount_out = updates._action(top, "Export From a Game…", self.export_from_game)
        self.mount_readout = tk.Label(frame, bg=U.BG, fg=U.DIM, anchor="w", justify="left", wraplength=730)
        self.mount_readout.pack(fill="x", padx=20)
        self.mount_rows = {}
        hold = U.Scroll(frame); hold.pack(fill="both", expand=True); rows = hold.inside; self.mount_view = hold.view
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
        hold.wheel()
        return frame

    def fill_mounts(self):
        from asset_catalog_scanner import READERS as lists
        st = mounts.status(self.data.config)
        manifest = mounts.read_json(BASE_DIR / "mount_manifest.json", {}) or {}
        for gid, r in self.mount_rows.items():
            s = st[gid]; found = s["mounted"]
            n = mounts.catalog(manifest, gid, s["path"]).get("counts") or {}
            r["count"].configure(text="Weapons: %s · Operators: %s · HUDs: %s" % tuple(n.get(k, 0) for k in ("weapons", "operators", "huds")) if n else "" if not (found and s["enabled"]) else "not scanned" if gid in lists else "no name list for this game, use Export From a Game")
            r["badge"].configure(text=("MOUNTED" if s["enabled"] else "FOUND, OFF") if found else "NOT FOUND",
                                 fg=U.GOOD if found and s["enabled"] else U.DIM)
            short = validate.redact(s["path"]) if s["path"] else "no folder"
            r["path"].configure(text=(short if len(short) < 70 else "…" + short[-68:]) + ("   (" + ", ".join(s["markers"]) + ")" if s["markers"] else ""))
            r["open"].state(["!disabled" if s["path"] and os.path.isdir(s["path"]) else "disabled"])
            for b in r["boxes"]:
                b.state(["!disabled" if found and s["enabled"] else "disabled"])
        last = str(manifest.get("generated_at", "never"))[:16].replace("T", " "); kinds = [b.get("kind") for b in manifest.get("asset_bindings") or [] if isinstance(b, dict)]
        n = sum(1 for s in st.values() if s["enabled"] and s["mounted"])
        self.mount_readout.configure(text="%d of %d mounted   ·   list saved: %s   ·   %s\nLists: %d weapons, %d operators, %d map slots" % (n, len(st), last, mounts.mounts_line(self.data.config), kinds.count("weapon"), kinds.count("operator"), kinds.count("map")))

    def scan_mounts(self):
        """looks in the usual places beside the window (12-27: the window stood still for some seconds)"""
        if getattr(self, "mount_scanning", False): return
        self.mount_scanning = True; self.mount_scan.state(["disabled"]); self.say("Scan Installs: looking for your games ...")
        def work():
            try: found = mounts.scan()
            except OSError as exc: found = exc
            self.q.put(("mount_scan", found))
        threading.Thread(target=work, daemon=True).start()

    def mounts_scanned(self, found):
        self.mount_scanning = False; self.mount_scan.state(["!disabled"])
        if isinstance(found, Exception): self.say("Scan Installs did not finish: %s" % validate.redact(str(found)), "bad"); return
        changed = mounts.apply_scan(self.data.config, found)
        if changed or not CONFIG.exists():
            self.keep()
        self.fill_mounts(); self.games_changed()
        self.say("Scan Installs: found %s%s" % (", ".join(mounts.GAMES[g][0] for g in found) or "none", ("; new folder for " + ", ".join(mounts.GAMES[g][0] for g in changed)) if changed else ""), "good" if found else "warn")

    def games_changed(self):
        """the Games page shows Mount and the folders too"""
        if hasattr(self, "games"): self.fill_games()

    def export_from_game(self, row=None):
        """maps, weapons, characters, sounds and pictures of the mounted games: the same panel as in Map Maker (tools/bw_export_panel.py)"""
        import bw_export_panel as panel
        if row and not self.mount_on(row): return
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
        self.catalog_sources = {gid: g["install_path"] for gid, g in config["game_mounts"].items() if gid in mounts.GAMES}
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
        if any(not mounts.same_folder(self.catalog_sources.get(g), self.data.config["game_mounts"].get(g, {}).get("install_path")) for g in found):
            found, why = {}, "a game folder changed during the scan. Scan again."
        if found:
            try: scanner.save(BASE_DIR, self.data.config, found)
            except (OSError, ValueError) as exc: found, why = {}, str(exc)
        self.fill_mounts()
        if not found: self.say("Names not read: %s" % (validate.redact(why) or "nothing found"), "bad"); return
        if self.shell.key == "cac": self.cac_refresh()
        cut = [g for g, c in found.items() if not c["complete"]]
        self.say("Names read: " + ", ".join("%s %d" % (g, sum(c["counts"].values())) for g, c in found.items()) + ("  (time ran out in %s, scan again)" % ", ".join(cut) if cut else ""), "warn" if cut else "good")

    def mount_toggle(self, gid):
        self.data.config["game_mounts"][gid]["enabled"] = self.mount_rows[gid]["on"].get(); self.keep(); self.fill_mounts(); self.games_changed()

    def mount_assets(self, gid):
        self.data.config["game_mounts"][gid]["asset_toggles"] = {a: v.get() for a, v in self.mount_rows[gid]["assets"].items()}
        self.keep(); self.fill_mounts()

    def mount_locate(self, gid):
        folder = filedialog.askdirectory(parent=self.root, title="Install folder of " + mounts.GAMES[gid][0])
        if folder:
            self.data.config["game_mounts"][gid].update(path=folder, install_path=folder); ok = mounts.is_mounted(gid, folder)
            if ok and gid in GAMES: self.data.config["mounted_games"][gid] = folder          # the Games page reads this one: both pages use the same folder (12-27)
            self.keep(); self.fill_mounts(); self.games_changed()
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
                p = subprocess.run(python + ["-B", str(tool), "--write"], cwd=BASE_DIR, env=starter.child_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, encoding="utf-8", errors="replace", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.q.put(("lists", p.returncode == 0, (p.stderr.strip().splitlines() or ["exit code %d" % p.returncode])[-1]))
            except subprocess.TimeoutExpired:
                self.q.put(("lists", False, "stopped after 3 minutes"))
            except Exception as exc:
                self.q.put(("lists", False, str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def lists_done(self, ok, why):
        self.mount_lists.state(["!disabled"]); self.mount_export.state(["!disabled"]); self.fill_mounts()
        if ok and self.shell.key == "cac": self.cac_refresh()
        self.say("Lists refreshed." if ok else "Lists not refreshed: %s" % validate.redact(why), "good" if ok else "bad")

    # ---- Create-a-Class presets (files only, exports/class_presets)
    CAC_SLOTS = (("map", "Map"), ("primary_weapon", "Primary"), ("secondary_weapon", "Secondary"),
                 ("operator", "Operator"), ("hud_theme", "HUD Theme"))

    def cac_page(self, parent):
        frame = tk.Frame(parent, bg=U.BG)
        U.PageHead(frame, "Create-a-Class", "Mix items from mounted games. Review the map, operator and one custom gun before sending.").pack(fill="x")
        hold = U.Scroll(frame); hold.pack(fill="both", expand=True); page, frame = frame, hold.inside
        grid = tk.Frame(frame, bg=U.BG); grid.pack(fill="x", padx=24, pady=6)
        def label(r, text):
            tk.Label(grid, text=text, bg=U.BG, fg=U.DIM, anchor="w", width=12).grid(row=r, column=0, sticky="w", pady=3)
        self.cac_name = tk.StringVar(frame); self.cac_saved = tk.StringVar(frame)
        label(0, "Preset Name")
        saved = tk.Frame(grid, bg=U.BG); saved.grid(row=0, column=1, columnspan=4, sticky="ew", pady=(0, 8))
        ttk.Entry(saved, textvariable=self.cac_name, width=23).pack(side="left")
        tk.Label(saved, text="Saved Presets", bg=U.BG, fg=U.DIM).pack(side="left", padx=(16, 6))
        self.cac_list = ttk.Combobox(saved, textvariable=self.cac_saved, state="readonly", width=23); self.cac_list.pack(side="left")
        self.cac_list.bind("<<ComboboxSelected>>", lambda _e: self.cac_load())
        self.cac_vars, self.cac_games, self.cac_states = {}, {}, {}
        self.cac_library, self.cac_sources = {}, {}
        grid.columnconfigure(2, weight=1)
        for r, (slot, text) in enumerate(self.CAC_SLOTS, start=1):
            label(r, text); gv, iv = tk.StringVar(frame), tk.StringVar(frame)
            gc = ttk.Combobox(grid, textvariable=gv, state="readonly", width=9); gc.grid(row=r, column=1, sticky="w")
            gc.bind("<<ComboboxSelected>>", lambda _e, s=slot: self.cac_change_source(s))
            ic = ttk.Combobox(grid, textvariable=iv, width=26, state="readonly" if slot == "map" else "normal")
            ic.grid(row=r, column=2, sticky="ew", padx=8)
            U.Button(grid, text="Browse", kind="soft", command=lambda s=slot: self.cac_browse(s)).grid(row=r, column=3, pady=2)
            self.cac_states[slot] = tk.Label(grid, bg=U.BG, fg=U.DIM, anchor="w", width=18)
            self.cac_states[slot].grid(row=r, column=4, sticky="w", padx=(10, 0))
            self.cac_vars[slot] = (gv, iv); self.cac_games[slot] = (gc, ic)
            iv.trace_add("write", lambda *_args, s=slot: self.cac_describe(s))
        self.cac_items = {}
        for r, (key, text) in enumerate((("lethal", "Lethal"), ("tactical", "Tactical"), ("perk1", "Perk 1"), ("perk2", "Perk 2"), ("perk3", "Perk 3")), start=len(self.CAC_SLOTS) + 1):
            label(r, text); v = tk.StringVar(frame); ttk.Entry(grid, textvariable=v, width=28).grid(row=r, column=1, columnspan=2, sticky="w"); self.cac_items[key] = v
        bar = tk.Frame(frame, bg=U.BG); bar.pack(fill="x", padx=20, pady=8)
        self.cac_review = updates._action(bar, "Review Class", lambda: self.game_send(review=True), "primary")
        self.cac_export = updates._action(bar, "Export Preset", self.cac_save)
        updates._action(bar, "Open Presets Folder", self.cac_open)
        updates._action(bar, "Game Mounts", lambda: self.shell.show("mounts"))
        self.cac_warn = tk.Label(frame, bg=U.BG, fg=U.WARN, anchor="w", justify="left", wraplength=900); self.cac_warn.pack(fill="x", padx=24)
        self.cac_status = tk.Label(frame, bg=U.BG, fg=U.DIM, anchor="w", justify="left", wraplength=670); self.cac_status.pack(fill="x", padx=24)
        self.cac_refresh(); hold.wheel()
        return page

    def cac_map_rows(self):
        # The manifest can be days older than the One-Click scan. Never take a send target from it.
        cards = [] if getattr(self, "game_maps_problem", False) else getattr(self, "map_card_list", [])
        return class_maps(self.data.entries, cards)

    def cac_refresh(self):
        """Read each source only once, then filter locally as the player types."""
        manifest = mounts.build_manifest(self.data.config, mounts.read_json(BASE_DIR / "mount_manifest.json", {}))
        bindings = manifest.get("asset_bindings")
        maps, targets = self.cac_map_rows()
        other = [b for b in bindings if isinstance(b, dict) and b.get("kind", b.get("asset_type")) != "map"] if isinstance(bindings, list) else []
        manifest["asset_bindings"] = other + maps
        enabled = {s["game_id"]: s["asset_toggles"] for s in manifest["mounts"]}
        self.cac_library = mounts.class_library(manifest, enabled)
        self.cac_bindings = other
        # A direct One-Click pick may have gained a unique registry entry since the last scan.
        game, item = self.cac_vars["map"]
        key = mounts.pick_id(item.get())
        if key.startswith("one_click:"):
            for row in self.cac_library["maps"].get(game.get(), []):
                if targets.get((game.get(), row["id"])) == key.removeprefix("one_click:"):
                    if item.get() != row["label"]:
                        item.set(row["label"])
                    break
        for slot, (gc, _ic) in self.cac_games.items():
            gc.configure(values=[""] + list(self.cac_library[mounts.SLOT_ASSET[slot]]))
            self.cac_ids(slot)
        self.cac_list.configure(values=mounts.list_presets(BASE_DIR))
        note = "Scanned names are for planning. File and map status does not prove gameplay."
        if not any(self.cac_library.values()):
            note = "Enable a game and its categories on Game Mounts to fill these lists."
        elif getattr(self, "game_maps_problem", False):
            note = "Map scan unavailable. Press Look again on Maps & Modes before sending a map."
        elif getattr(self, "game_maps", None) is None or getattr(self, "game_maps_busy", False):
            note = "Reading map status. You can browse the registry while it loads."
        self.cac_status.configure(text=note + "\n" + mounts.presets_line(BASE_DIR, self.data.config))
        browser = getattr(self, "cac_browser", None)
        if browser and browser.winfo_exists():
            browser.refresh()

    def cac_change_source(self, slot):
        if self.cac_vars[slot][0].get() != self.cac_sources.get(slot):
            self.cac_vars[slot][1].set("")  # an id from the previous game must never follow a new source
        self.cac_ids(slot)

    def cac_ids(self, slot):
        game = self.cac_vars[slot][0].get()
        self.cac_sources[slot] = game
        rows = self.cac_library[mounts.SLOT_ASSET[slot]].get(game, [])
        self.cac_games[slot][1].configure(values=[r["label"] for r in rows])
        self.cac_describe(slot)

    def cac_describe(self, slot):
        gv, iv = self.cac_vars[slot]
        game, key = gv.get(), mounts.pick_id(iv.get())
        sources = self.cac_library.get(mounts.SLOT_ASSET[slot], {})
        row = next((r for r in sources.get(game, []) if r["id"] == key), None)
        if game and game not in sources:
            text = "Source off"
        elif not key:
            text = "Pick an item" if game else ""
        elif row:
            text = class_state(row)
        else:
            text = "Unavailable" if slot == "map" else "Unlisted ID"
        self.cac_states[slot].configure(text=text, fg=U.HOLO if row and row["state"] != "scanned" else U.WARN)

    def cac_label(self, slot, pick):
        rows = self.cac_library[mounts.SLOT_ASSET[slot]].get(pick.get("source_game"), [])
        return next((r["label"] for r in rows if r["id"] == pick.get("id")), pick.get("id", ""))

    def cac_browse(self, slot):
        """Search the same lists as the combos, including sources other than the currently selected game."""
        win = self.cac_browser = updates._window(self.root, "Browse · " + dict(self.CAC_SLOTS)[slot], "820x505")
        win.minsize(570, 350)
        bar = tk.Frame(win, bg=U.BG); bar.pack(fill="x", padx=16, pady=14)
        tk.Label(bar, text="Find", bg=U.BG, fg=U.DIM).pack(side="left")
        win.query = tk.StringVar(win)
        search = ttk.Entry(bar, textvariable=win.query)
        search.pack(side="left", fill="x", expand=True, padx=8)
        source = ttk.Combobox(bar, values=["All games"] + list(self.cac_library[mounts.SLOT_ASSET[slot]]),
                              state="readonly", width=12)
        source.current(0); source.pack(side="left", padx=6)
        names = tk.BooleanVar(win, value=True)
        if slot != "map":
            ttk.Checkbutton(bar, text="Include scanned names", variable=names).pack(side="left")
        hint = "Registry only means no matching One-Click map was found. Check the game and ID before choosing." if slot == "map" else (
            "Scanned names can be saved for later. Review Class checks the menu before you send anything.")
        tk.Label(win, text=hint, bg=U.BG, fg=U.DIM, wraplength=760, justify="left", anchor="w").pack(fill="x", padx=16, pady=(0, 10))
        body = tk.Frame(win, bg=U.BG); body.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        tree = win.results = ttk.Treeview(body, columns=("game", "name", "state", "id"), show="headings", selectmode="browse")
        for key, title, width in (("game", "Game", 74), ("name", "Name", 255), ("state", "Status", 162), ("id", "ID", 270)):
            tree.heading(key, text=title, anchor="w")
            tree.column(key, width=width, minwidth=65, stretch=key != "game")
        scroll = ttk.Scrollbar(body, command=tree.yview)
        scroll.pack(side="right", fill="y")
        tree.configure(yscrollcommand=scroll.set); tree.pack(fill="both", expand=True)
        count = tk.Label(win.footer, bg=U.SIDE, fg=U.DIM, anchor="w")
        current = self.cac_vars[slot]

        def choose(row=None):
            current[0].set(row["game"] if row else "")
            self.cac_ids(slot)
            current[1].set(row["label"] if row else "")
            self.cac_warn.configure(text="")
            win.destroy()

        def accept(_event=None):
            sel = tree.selection()
            if sel:
                choose(win.rows[int(sel[0])])

        def refresh(*_args):
            game = source.get() if source.current() > 0 else ""
            selected_key = (current[0].get(), mounts.pick_id(current[1].get()))
            if tree.selection():
                previous = win.rows[int(tree.selection()[0])]
                selected_key = (previous["game"], previous["id"])
            win.rows = mounts.search_library(self.cac_library, slot, win.query.get(), game, names.get())
            tree.delete(*tree.get_children())
            selected = "0"
            for n, row in enumerate(win.rows):
                if (row["game"], row["id"]) == selected_key:
                    selected = str(n)
                tree.insert("", "end", iid=str(n), values=(row["game"].upper(), row["name"], class_state(row), row["id"]))
            if win.rows:
                tree.selection_set(selected); tree.focus(selected); tree.see(selected)
            win.pick.state(["!disabled" if win.rows else "disabled"])
            count.configure(text="%d items" % len(win.rows) if win.rows else "No matches. Check Game Mounts or clear the search.")

        win.pick = updates._action(win.footer, "Use selection", accept, "primary")
        updates._action(win.footer, "Clear slot", choose)
        updates._action(win.footer, "Cancel", win.destroy)
        count.pack(side="left", padx=12, fill="x", expand=True)
        win.refresh = refresh
        win.query.trace_add("write", refresh); names.trace_add("write", refresh)
        source.bind("<<ComboboxSelected>>", refresh)
        tree.bind("<Double-1>", lambda e: accept() if tree.identify_row(e.y) else None)
        tree.bind("<Return>", accept); search.bind("<Return>", accept)
        search.bind("<Down>", lambda _e: tree.focus_set())
        win.bind("<Escape>", lambda _e: win.destroy())
        refresh(); win.grab_set(); search.focus_set()
        return win

    def cac_current(self):
        lo = mounts.empty_loadout()
        for slot, (gv, iv) in self.cac_vars.items():
            if slot == "map" and not (gv.get() or iv.get()):
                continue  # leave maps out of legacy class files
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
        raw = p.get("loadout")
        if mounts.loadout_errors(raw):
            self.cac_warn.configure(text="Invalid class file. Your open class was left alone.")
            return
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
            n = len(self.waiting_out()); self.put_button = updates._action(f, "Put Into BO7 (%d)" % n if n else "Put Into BO7", self.put_into_bo7)      # 12-27: opened after the look, it had no number
            self.port_button = updates._action(f, "One-Click Map", self.port_map)
            updates._action(f, "Take Everything", self.take_everything)
            updates._action(f, "Add a Map Folder", self.import_map)
            return f
        self.maps = U.CardList(parent, "Maps & Modes", "Click a map or a mode to pick it. Send to BO7 always asks before anything changes.", self.pick_map, right=right)
        row = tk.Frame(self.maps, bg=U.BG)
        row.pack(after=self.maps.head, fill="x", padx=18, pady=(0, 6))
        self.search_field(row, "maps", "Find maps or modes (Ctrl+F)", self.search_maps, 25)
        self.choice(row, self.mode, ["All modes"] + [MODE_NAMES[m] for m in MODES] + [m["name"] for m in self.modes() if m["name"] not in MODE_NAMES.values()], self.fill_maps, 18)
        self.map_status = tk.StringVar(self.root, "All statuses")
        self.choice(row, self.map_status, ["All statuses", "IN BO7", "SWITCHED OFF", "CAN BE SENT", "BEING BUILT", "BUILD STOPPED", "BUILT, NOT IN BO7", "PARTLY BUILT", "NOT CONVERTED", "NOT EXPORTED", "NOT IN BO7"], self.fill_maps, 17)
        updates._action(row, "Reset", self.reset_maps)
        updates._action(row, "Look again", self.look_again)
        self.map_count = tk.StringVar(self.root)
        self.count_label = tk.Label(row, bg=U.BG, fg=U.DIM); self.count_row = row; row.bind("<Configure>", lambda _e: self.fit_count())
        self.fill_maps()
        if not getattr(self, "game_maps", None): self.load_game_maps()
        return self.maps

    def fit_count(self):
        """how many maps are shown, at the end of the row; shorter or not at all when there is no room, never cut in half"""
        row, lab, full = self.count_row, self.count_label, self.map_count.get()
        room = row.winfo_width() - sum(w.winfo_reqwidth() + 14 for w in row.pack_slaves() if w is not lab); font = tkfont.Font(root=self.root, font=lab.cget("font"))
        text = next((x for x in (full, full.split(",")[0]) if font.measure(x) + 16 <= room), "")
        if text: lab.configure(text=text); lab.pack(side="right")
        else: lab.pack_forget()

    def import_map(self):
        intake.window(self)
        self.say("This only puts a map into your library. It does not go into BO7 from here.")

    # ---- read again when something changed
    def stamps(self):
        """when the files changed that say what is in the game"""
        k = self.data.path("kronos"); out = []
        for p in (k / "mods.json", k / "mods/blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc", k / "mods/blackwing_menu/lua/blackwing_native_modes_post.lua", k / "mods/bw_class_guns/lua/bw_class_guns_post.lua",
                  k / "bo6/picks.json", BASE_DIR / "data/one_click_receipts", BASE_DIR / "data/modes/modes.json", BASE_DIR / "data/home_ready.json", BASE_DIR / "data/put_into_bo7.json"):
            try: out.append(p.stat().st_mtime_ns)
            except OSError: out.append(0)
        return out

    def came_back(self, _event=None):
        """he comes back to this window: another program may have put something into the game in the meantime"""
        if time.monotonic() - self.looked < 2: return
        self.looked = time.monotonic(); now = self.stamps(); old, self.stamps_seen = self.stamps_seen, now
        if old is not None and now != old: self.look_again(quiet=True)

    def look_again(self, quiet=False):
        """maps, modes, guns, operators and waiting updates are read again beside the window"""
        self.stamps_seen = self.stamps(); self.load_game_maps(); self.load_waiting(); self.summary()
        if hasattr(self, "maps"): self.fill_maps()
        with self.art_lock:                                              # guns and operators: once more when they are being read right now
            self.lists_again = go = getattr(self, "lists_busy", False); self.lists_busy = True
        if not go: threading.Thread(target=self.load_lists, daemon=True).start()
        if not getattr(self, "installed", None): threading.Thread(target=self.load_installed, daemon=True).start()      # a busy PC: the first look was too slow
        if not quiet: self.look_told = True; self.say("Reading what is in your game ...")

    def load_game_maps(self):
        """the maps One-Click knows, asked in the background with Python 3.12 (read only); fill_maps shows them"""
        tool, python = BASE_DIR / "tools" / "bw_one_click.py", qa_python()
        if getattr(self, "game_maps_busy", False): self.game_maps_again = True; return      # something changed while it reads: once more after that
        if not tool.is_file() or python is None:                         # 12-27: "Looking at your maps ..." stood there for ever
            self.game_maps_problem, self.look_told = True, False
            self.say("The list of maps needs %s." % ("Python 3.12" if tool.is_file() else "the tools folder next to the launcher"), "bad"); self.fill_maps(); self.summary(); return
        self.game_maps_busy, self.game_maps_again, out = True, False, []
        if self.stamps_seen is None: self.stamps_seen = self.stamps()      # before the reading, so a change in the meantime is seen
        mods, receipts = self.data.path("kronos") / "mods", BASE_DIR / "data/one_click_receipts"

        if hasattr(self, "map_count") and not getattr(self, "game_maps", None): self.fill_maps()

        def look():
            try:
                r = subprocess.run(python + ["-B", "-X", "utf8", str(tool), "list", "--json"], cwd=BASE_DIR, env=starter.child_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                   encoding="utf-8", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                found = json.loads(r.stdout.strip().splitlines()[-1])
                for m in found if isinstance(found, list) else ():
                    if not isinstance(m, dict): continue
                    if m.get("package"): m["why"] = finished.true_why(m.get("why"), m["package"], mods)
                    if "built again" in str(m.get("why")): m["by_hand"] = finished.by_hand(m.get("map"), receipts)
                out.append(found)
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                out.append(None)

        def wait():
            if not out:
                self.root.after(200, wait); return
            self.game_maps_busy = False
            if not isinstance(out[0], list):
                self.game_maps_problem = True; self.look_told = False; self.say("The list of maps could not be read. Press Look again on Maps & Modes.", "bad")
            else:
                self.game_maps_problem = False; self.game_maps = [m for m in out[0] if isinstance(m, dict) and m.get("map")]; self.maps_read = time.strftime("%H:%M")
                if isinstance(getattr(self.data, "config", None), dict):
                    if not getattr(self, "map_pick", None):
                        self.game_map_sections(); self.recall("map_pick")
                    elif hasattr(self, "cac_games") and not hasattr(self, "map_count"):
                        self.game_map_sections()
                if hasattr(self, "games"): self.fill_games()
                if getattr(self, "look_told", False) and not self.game_maps_again: self.look_told = False; self.say("Read again at %s: %d maps." % (self.maps_read, len(self.game_maps)), "good")
            self.fill_maps(); self.summary()
            if hasattr(self, "cac_games"):
                self.cac_refresh()
            if self.game_maps_again: self.load_game_maps()
        threading.Thread(target=look, daemon=True).start(); self.root.after(200, wait)

    def game_map_sections(self):
        """one card for every map; the slots of the registry that are the same map are not shown a second time"""
        finished = {m["map"]: m for m in self.ready_maps()}; rows = []
        for m in getattr(self, "game_maps", []):
            if "status" in m: rows.append(m); continue
            w = finished.get(m["map"])                                       # a package that lies in another work folder than the list looks in
            rows.append(dict(m, state="ready", why=w.get("why", ""), package=w["package"]) if w and map_word(m) not in ("own_level", "over_bo7_map", "in", "ready") else m)
        self.map_card_list, self.slot_at = map_cards(rows, self.data.entries, self.map_folder, self.map_pick)
        return map_sections([c for c in self.map_card_list if map_in_mode(c, self.mode.get())])

    def port_map(self, name="", go=False):
        """opens One-Click Map as its own program: pick a BO3 map, one button; it asks before anything goes into the game"""
        return self.open_tool("bw_one_click.pyw", "One-Click Map", *([name] if name else []), *(["--go"] if go else []))

    def open_tool(self, file, what, *args, console=False, cwd=None):
        """one of the project's own windows, as its own program (Python 3.12), one of each. It is watched: a tool that does not come up is said in red. -> True = started"""
        key = "%s %s" % (file, args[0]) if file == "bw_port_game.py" and args else file      # bringing a game over works for hours without a window: Put into BO7 is another one
        tool, python = BASE_DIR / "tools" / file, qa_python(); old = self.running.get(key)
        if not hasattr(self, "tool_failures"):
            self.tool_failures = {}
        if not tool.is_file() or python is None:
            self.say("%s needs %s." % (what, "Python 3.12" if tool.is_file() else "tools/%s next to the launcher" % file), "bad"); return False
        if old and old.alive() and key == "bw_port_game.py run": self.say("%s: it works on that already. The page Games shows how far it is." % what, "warn"); return False
        if old and old.alive():
            self.say("%s is open already. Look for it on the taskbar%s." % (what, ", and close it first when you want something else from it" if args else ""), "warn"); return False
        if key in MAP_WINDOWS and getattr(self, "modes_busy", False):
            self.say("The game modes are going into BO7 right now, and %s changes the same menu file. Open it when they are in." % what, "warn"); return False
        try:
            self.running[key] = starter.start(what, python + ["-B", str(tool), *args], cwd or BASE_DIR, console)
        except OSError as exc:
            if file.endswith(".pyw"):
                self.tool_failures[file[:-4]] = validate.redact(str(exc))
                self.mark_tools()
            self.say("%s did not open: %s" % (what, exc), "bad"); return False
        if file.endswith(".pyw"):
            self.tool_failures.pop(file[:-4], None)
            if hasattr(self, "tool_library"):
                try:
                    self.tool_library.opened(file[:-4])
                except OSError as exc:
                    self.say("Could not save recent tool - %s" % exc, "warn")
                self.tool_library.reload()
        self.say("Opening %s \u2026" % what, "info"); self.mark_tools()
        return True

    def extinction_page(self, parent):
        """the Extinction menu of Ghosts, a screen of its own. Its way back is Home; it has no way into another mode"""
        import bw_ghosts_extinction_ui
        self.extinction = bw_ghosts_extinction_ui.Screen(parent, leave=lambda: self.shell.show("home" if "home" in self.shell.pages else "games"), say=self.say,
                                                         store=self.data.path("kronos") / "blackwing_extinction" / "teeth.json")
        return self.extinction

    def extinction_files(self):
        """at the start: are the three Extinction files whole? Only a fault is said"""
        try:
            import bw_ghosts_extinction
            x = bw_ghosts_extinction.Extinction()
            if x.problems: self.say(x.said(), "warn")
        except Exception as exc:
            self.say("The Extinction files could not be read: %s" % exc, "warn")

    def open_extinction(self):
        """every Extinction button of the launcher comes here. A fault is said on this page; nothing else is opened instead"""
        if "extinction" in self.shell.pages:
            try:
                self.shell.show("extinction"); self.extinction.show(self.extinction.at if self.extinction.at != "public" else "online")
                return True
            except Exception as exc:                                     # said, never sent on to another screen
                self.shell.built.pop("extinction", None)
                self.say("Extinction could not be opened: %s" % exc, "bad"); return False
        self.say("Extinction is not in this program.", "bad"); return False

    def quiet_line_page(self, parent):
        """The Quiet Line, Blackwing's own campaign: a screen of its own. Its only way out is the first page"""
        import bw_quiet_line_ui
        self.quiet_line = bw_quiet_line_ui.Screen(parent, leave=lambda: self.shell.show("home" if "home" in self.shell.pages else "games"), say=self.say)
        return self.quiet_line

    def ghosts_campaign_page(self, parent):
        """starts his own Call of Duty: Ghosts through Steam, and his checklist for it. Its only way out is the first page"""
        import bw_ghosts_campaign
        self.ghosts_campaign = bw_ghosts_campaign.Screen(parent, leave=lambda: self.shell.show("home" if "home" in self.shell.pages else "games"), say=self.say)
        return self.ghosts_campaign

    def l4d_page(self, parent):
        """Left 4 Dead 1 & 2: starts his own games through Steam, his campaign list, the Director's preset and the BO7 Remaster export. It knows only its own folder"""
        from l4d_launcher_tab import L4DLauncherTab
        self.l4d = L4DLauncherTab(parent, say=self.say)
        return self.l4d

    def toontown_page(self, parent):
        """Toontown (BO7 4x): larger pictures, relief and BO7's light for the places of Corporate Clash, as files only. It knows only its own folder"""
        from toontown_launcher_tab import ToontownLauncherTab
        self.toontown = ToontownLauncherTab(parent, say=self.say)
        return self.toontown

    def battlefront2_2005_page(self, parent):
        """Battlefront II (2005 -> BO7 4x): maps, classes, 3D LUTs and 4x PBR settings, as files only. It knows only its own folder"""
        from battlefront2_launcher_tab import Battlefront2LauncherTab
        self.battlefront2_2005 = Battlefront2LauncherTab(parent, say=self.say)
        return self.battlefront2_2005

    def battlefront3_2008_page(self, parent):
        """Battlefront III (2008 -> BO7 4x): prototype scanner, planets, 3D LUTs and 4x PBR settings, as files only. It knows only its own folder"""
        from battlefront3_launcher_tab import Battlefront3LauncherTab
        self.battlefront3_2008 = Battlefront3LauncherTab(parent, say=self.say)
        return self.battlefront3_2008

    def lego_star_wars_page(self, parent):
        """LEGO Star Wars (BO7 4x): episodes, minifig rigs, 3D LUTs and ABS plastic 4x PBR settings, as files only. It knows only its own folder"""
        from lego_sw_launcher_tab import LegoStarWarsLauncherTab
        self.lego_star_wars = LegoStarWarsLauncherTab(parent, say=self.say)
        return self.lego_star_wars

    def halo_mcc_page(self, parent):
        """Halo MCC (BO7 4x): 6 MCC games, Firefight rules, 3D LUTs and Mjolnir 4x PBR settings, as files only. It knows only its own folder"""
        from halo_mcc_launcher_tab import HaloMccLauncherTab
        self.halo_mcc = HaloMccLauncherTab(parent, say=self.say)
        return self.halo_mcc

    def stock_zone_tools_page(self, parent):
        """Stock Zone Tools: a brand-new map from a template, own models in it, and complete map files for One-Click Map. It knows only its own folder"""
        from stock_zone_tools_tab import StockZoneToolsTab
        self.stock_zone_tools = StockZoneToolsTab(parent, say=self.say)
        return self.stock_zone_tools

    def ghosts2_page(self, parent):
        """Ghosts 2, the add-on: 18 planned missions and 4 planned co-op maps, their colours and 4x settings, as files only. It knows only its own folder"""
        from ghosts2_launcher_tab import Ghosts2LauncherTab
        self.ghosts2 = Ghosts2LauncherTab(parent, say=self.say)
        return self.ghosts2

    def ghosts_extinction_bo7_page(self, parent):
        """the five Ghosts co-op maps for BO7, 4x: settings and a dry run, as files only. It knows only its own folder"""
        from ghosts_extinction_bo7_tab import GhostsExtinctionBo7Tab
        self.ghosts_extinction_bo7 = GhostsExtinctionBo7Tab(parent, say=self.say)
        return self.ghosts_extinction_bo7

    def map_window(self):
        """-> the name of an open window that can put a map into BO7, else '' """
        return next((t.name for f, t in getattr(self, "running", {}).items() if f in MAP_WINDOWS and t.alive()), "")

    def watch_tools(self):
        """twice a second: did a tool come up, did it stop with a fault, was it closed (then the lists are read again, and modes that wait for the map window go in)"""
        for file, t in list(self.running.items()):
            code = t.code()
            if code is None:
                if not t.told and t.seconds() > 4:
                    t.told = True
                    if str(getattr(self, "said", "")).startswith("Opening " + t.name): self.say("%s is open." % t.name, "good")
                continue
            if file.startswith("bw_port_game.py") and code in (1, 2) or file == "bw_one_click.py" and code == 2:      # an end like any other: something is left over, he stopped it or said no
                del self.running[file]; self.mark_tools(); self.say("%s has ended. The page Games shows how far it is." % t.name, "info")
                if self.stamps_seen is not None and self.stamps() != self.stamps_seen: self.look_again(quiet=True)
                continue
            del self.running[file]; self.mark_tools(); fault = not t.closed_by_him() and code and not (file == "bw_waiting.py" and code == 2)
            if t.closed_by_him(): self.say("%s was closed.%s" % (t.name, " Look at the card to see if the map is in." if file == "bw_waiting.py" else ""))
            elif code and not (file == "bw_waiting.py" and code == 2):                    # 2 = it said why in its own window
                if file.endswith(".pyw"):
                    self.tool_failures[file[:-4]] = validate.redact(t.why())
                    self.mark_tools()
                self.say("%s %s: %s" % (t.name, "did not open" if t.seconds() < 15 else "stopped with a fault", validate.redact(t.why())), "bad")
            elif str(getattr(self, "said", "")).startswith(("Opening " + t.name, t.name + " is open")): self.say("%s was closed." % t.name)
            if file in ("bw_one_click.pyw", "bw_waiting.py", "bw_put_into_bo7.pyw", "bw_map_picker.pyw", "bw_take_all.pyw", "mode_maker.pyw") or self.stamps_seen is not None and self.stamps() != self.stamps_seen: self.look_again(quiet=True)
            if file in MAP_WINDOWS and getattr(self, "after_map", None) and not self.map_window():      # Send to BO7 had a finished map and the modes: now the modes
                go, self.after_map = self.after_map, None
                if fault: self.say(self.said + " The game modes were not sent either. Press Send to BO7 again.", "bad")
                else: go()
        self.root.after(500, self.watch_tools)

    # ---- local tool catalog
    def find_tool(self, event=None):
        if event is not None and event.widget.winfo_toplevel() != self.root:
            return
        self.shell.show("tools")
        self.tool_mode.set("All tools")
        self.search_fields["tools"].clear()
        self.focus_search()
        return "break"

    def quick_tools(self):
        self.tool_library.reload()
        if not self.tool_library.pins and not self.tool_library.recent:
            return []
        if not hasattr(self, "tool_groups"):
            self.tool_groups, self.catalog_errors = catalog.station_groups(BASE_DIR / "tools", TOOLS)
        return self.tool_library.quick(self.tool_groups)

    def quick_open(self, k, name):
        error = catalog.problem(BASE_DIR / "tools", k)
        if error:
            self.tool_failures[k] = error
            return self.say("%s - %s" % (name, error), "bad")
        self.open_tool(k + ".pyw", name)

    def tools_page(self, parent):
        self.tool_dir = getattr(self, "tool_dir", BASE_DIR / "tools")
        self.tool_library = catalog.Library(self.tool_dir)
        self.tool_failures = getattr(self, "tool_failures", {})
        self.tool_mode = tk.StringVar(self.root, value=catalog.FILTERS[0])
        self.tool_query, self.checking = "", False
        self.tool_verified = {}
        self.tool_groups, self.catalog_errors = catalog.station_groups(self.tool_dir, TOOLS)
        self.tool_problems = {k: "Missing %s.pyw" % k for _, _, rows in self.tool_groups
                              for k, *_ in rows if not (self.tool_dir / (k + ".pyw")).is_file()}
        self.tool_list = U.CardList(parent, "Tools", "", self.pick_tool, right=self.tool_controls, card_h=64)
        self.fill_tools()
        return self.tool_list

    def tool_controls(self, parent):
        wrap = tk.Frame(parent, bg=U.BG)
        field = self.search_field(wrap, "tools", "Search tools (Ctrl+F)", self.search_tools, 21)
        field.e.bind("<Return>", self.open_match)
        self.choice(wrap, self.tool_mode, catalog.FILTERS, self.change_tool_filter, 16)
        self.check_button = U.Button(wrap, text="Check tools", kind="soft", command=self.check_tools, padx=10, pady=4)
        self.check_button.pack(side="left")
        return wrap

    def change_tool_filter(self):
        self.tool_library.reload()
        if self.tool_mode.get() == "Needs attention":
            self.check_tools()
        self.search_tools(self.search_fields["tools"].get())

    def search_tools(self, text):
        self.tool_query = text
        self.fill_tools()
        self.tool_list.cv.yview_moveto(0)

    def open_match(self, event):
        self.search_tools(self.search_fields["tools"].get())
        if catalog.words(self.tool_query) and len(self.tool_matches) == 1:
            self.pick_tool(next(iter(self.tool_matches)), "open")
        return "break"

    def check_tools(self):
        if self.checking:
            return
        self.checking = True
        self.check_button.state(["disabled"])
        self.say("Checking local files without opening tools…", "info")
        results = queue.Queue()

        def scan():
            try:
                groups, errors = catalog.station_groups(self.tool_dir, TOOLS)
                problems = catalog.check(self.tool_dir, (r[0] for _, _, rows in groups for r in rows), self.tool_verified)
                results.put((groups, errors, problems))
            except Exception as exc:
                results.put(exc)

        def finish():
            try:
                result = results.get_nowait()
            except queue.Empty:
                self.root.after(80, finish)
                return
            self.checking = False
            self.check_button.state(["!disabled"])
            if isinstance(result, Exception):
                return self.say("Tool check failed - %s" % result, "bad")
            self.tool_groups, self.catalog_errors, self.tool_problems = result
            self.tool_library.reload()
            self.fill_tools()
            for message in self.catalog_errors:
                self.say(message, "warn")
            saved = True
            try:
                catalog.write_manifest(self.tool_dir, self.tool_groups, self.tool_failures | self.tool_problems)
            except OSError as exc:
                saved = False
                self.say("Could not save Station 2 inventory - %s" % exc, "warn")
            if self.tool_problems or self.tool_failures or self.catalog_errors:
                self.say("Review Needs attention or the catalog warnings above.", "warn")
            elif saved:
                self.say("Checked %d tools. No missing files or syntax errors found." % self.tool_count, "good")

        threading.Thread(target=scan, daemon=True).start()
        self.root.after(80, finish)

    def fill_tools(self):
        opened = {f[:-4] for f in self.running if f.endswith(".pyw")}
        issues = self.tool_failures | self.tool_problems
        groups = self.tool_library.select(self.tool_groups, self.tool_query, self.tool_mode.get(), opened, issues)
        self.tool_count = sum(len(rows) for _, _, rows in self.tool_groups)
        self.tool_matches, sections = {}, []
        for title, _, rows in groups:
            cards = []
            for k, name, line, _, _ in rows:
                key, error = "t:" + k + ".pyw", issues.get(k)
                self.tool_matches[key] = (k, name, line)
                cards.append({"key": key, "name": name, "sub": error or line, "lit": not error,
                              "pill": ("CHECK", "bad") if error else ("OPEN", "good") if k in opened else None,
                              "buttons": [{"id": "pin", "text": "Unpin" if k in self.tool_library.pins else "Pin", "kind": "neutral"},
                                          {"id": "open", "text": "Retry" if error else "Open", "kind": "soft", "on": k not in opened, "tip": error or line}]})
            sections.append({"title": title, "cards": cards})
        sub = "%d of %d tools   ·   %d pinned   ·   %d open   ·   %d need attention" % (
            len(self.tool_matches), self.tool_count, len(self.tool_library.pins), len(opened), len(issues))
        self.tool_list.head.set(sub=sub)
        empty = "No matches. Try All tools or clear the search."
        if self.tool_mode.get() == "Needs attention" and not self.tool_query:
            empty = "Checking files…" if self.checking else "No file problems found."
        self.tool_list.set_sections(sections, empty)

    def mark_tools(self):
        if hasattr(self, "tool_list"):
            self.fill_tools()

    def pick_tool(self, key, button):
        if key not in self.tool_matches:
            return
        k, name, line = self.tool_matches[key]
        if button == "pin":
            try:
                self.tool_library.toggle(k)
                self.fill_tools()
            except OSError as exc:
                self.say("Could not save pin - %s" % exc, "warn")
        elif button == "open":
            error = catalog.problem(self.tool_dir, k)
            if error:
                self.tool_problems[k] = error
                self.fill_tools()
                return self.say("%s - %s" % (name, error), "bad")
            self.tool_problems.pop(k, None)
            self.open_tool(k + ".pyw", name)
        else:
            self.say("%s - %s" % (name, self.tool_problems.get(k) or self.tool_failures.get(k) or line))

    def put_into_bo7(self):
        self.open_tool("bw_put_into_bo7.pyw", "Put Into BO7")

    def take_everything(self, game=""):
        self.open_tool("bw_take_all.pyw", "Take Everything", *(["--start", game] if game else []))

    # ---- game modes
    def modes(self):
        try:
            return [m for m in json.loads((BASE_DIR / "data" / "modes" / "modes.json").read_text(encoding="utf-8"))["modes"] if m.get("id") and m.get("name")]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return []

    def mode_sections(self):
        modes = [m for m in self.modes() if mode_in_mode(m, self.mode.get())]
        try:                                       # what the game has now: the names in Mode Maker's own block of the menu file
            kronos = self.data.path("kronos")
            text = (kronos / "mods" / "blackwing_menu" / "lua" / "blackwing_native_modes_post.lua").read_text(encoding="utf-8", errors="replace")
            block = text.split("-- MODE MAKER BEGIN", 1)[1].split("-- MODE MAKER END", 1)[0].lower()
        except (OSError, IndexError):
            block = ""
        cards = []
        for m in modes:
            here = m["name"].lower() in block
            cards.append({"key": "o:" + m["id"], "name": m["name"], "sub": m.get("description", ""), "lit": here, "picked": m["id"] == self.mode_pick, "pill": ("IN BO7", "good") if here else ("NOT IN BO7", "warn"),
                          "buttons": [{"id": "edit", "text": "Edit", "kind": "soft"}, {"id": "send", "text": "Send to BO7", "kind": "primary"}]})
        return [{"title": "Game modes", "note": "%d modes; Send to BO7 puts them all in together" % len(cards), "cards": cards}] if cards else []

    def send_modes(self, ask=True, then=None, lead=""):
        """then = what comes after the modes are in (a map that still has to be made: both change the same menu file, so never at the same time).
        A finished map goes in before them (Send to BO7 waits for its window), so no window that can put a map in may be open now"""
        tool, python = BASE_DIR / "tools" / "mode_build.py", qa_python()
        if not tool.is_file() or python is None:
            self.say("Sending modes needs tools/mode_build.py and Python 3.12.", "bad"); return
        if getattr(self, "modes_busy", False):
            self.say("The modes are already on their way.", "warn"); return
        busy = self.map_window()
        if busy:
            self.say("%s is open, and it changes the same menu file as the game modes. Close it, then send the modes again." % busy, "warn"); return
        if ask and not messagebox.askokcancel("Game modes", "Put all the game modes into BO7?\n\nThey are checked first and the old files are backed up. BO7 must be closed.", parent=self.root):
            return
        self.modes_busy, out = True, []
        self.say(lead + "Checking the game modes and putting them in\u2026 this can take some minutes.")

        def work():
            stage = Path(tempfile.gettempdir()) / "blackwing_modes_send"
            try:
                r = subprocess.run(python + ["-X", "utf8", str(tool), "build", "--stage", str(stage), "--apply"], cwd=BASE_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=1800, env=starter.child_env(BW_MODEMAKER_NO_ZIP="1"), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
                if then: then()
            else:
                why = "; ".join(res.get("errors") or []) or "the checks did not pass"
                self.say("The game modes were not put in: %s" % why, "bad")         # 12-27: the box said nothing was changed, also when the operator and the gun had gone in
                messagebox.showwarning("Game modes", "The game modes were not changed.%s\n\n%s" % (" The map was not started either: it was to come after them." if then else "", why[:900]), parent=self.root)
        threading.Thread(target=work, daemon=True).start(); self.root.after(300, wait)

    def fill_maps(self):
        if not hasattr(self, "map_count"): return                             # the page was not opened yet
        groups = {}
        games = self.game_map_sections()
        sources = {c["key"][2:]: c["game"] for c in self.map_card_list}
        merged = {i for i, e in enumerate(self.data.entries)
                  if slot_map(e) in self.slot_at and compatible_slot(e, sources[slot_map(e)])}
        read = bool(getattr(self, "game_maps", None))
        for i, e in enumerate(self.data.entries):
            if i in merged or not read and not e.get("imported_map"): continue      # its own card above | 12-27: until the map list is read, a finished map stood here as planned
            mode = MODE_NAMES.get(e.get("mode"), str(e.get("mode")))
            if self.mode.get() in ("All modes", mode):
                on = e is self.entry
                folder = self.map_folder(e)
                game = SOURCES.get(e.get("source_game"), str(e.get("source_game"))); title = str(e.get("display_name", "?"))
                groups.setdefault("Your own imports, only in the library" if folder else "Planned, nothing made yet", []).append(
                    {"key": "m%d" % i, "keywords": f"{mode} {e.get('source_game', '')} {e.get('host_map_id', '')}", "name": title if game.lower() in title.lower() else "%s  (%s)" % (title, game), "lit": on, "picked": on,
                     "sub": "%s. %s" % (mode, "Its files are ready to be made into a BO7 map." if folder else "Only a name in the list so far."), "pill": map_state(folder) if folder else ("NOTHING MADE YET", "dim"),
                     "buttons": [{"id": "folder", "text": "Open Map Folder", "kind": "neutral"}] if folder else []})
        if not games and not getattr(self, "game_maps", None):
            text = ("The list of maps could not be read", "Press Look again.") if getattr(self, "game_maps_problem", False) else ("Reading your maps ...", "This takes some seconds.")
            if getattr(self, "game_maps_busy", False) or getattr(self, "game_maps_problem", False): games = [{"title": "In your BO7", "note": "", "cards": [{"key": "wait", "name": text[0], "sub": text[1], "pill": ("PLEASE WAIT", "dim"), "buttons": []}]}]
        sections = games + self.mode_sections() + [{"title": t, "note": "%d" % len(c), "cards": c} for t, c in sorted(groups.items(), reverse=True)]
        shown = filter_maps(sections, self.map_word, self.map_status.get())
        n = sum(c["key"] != "wait" for group in shown for c in group["cards"])
        self.map_count.set("%d shown%s" % (n, ", read at " + self.maps_read if getattr(self, "maps_read", "") else "")); self.fit_count()
        self.maps.set_sections(shown, "No matches. Reset clears the search and filters.")

    def map_folder(self, entry):
        value = entry.get("output_folder")
        folder = BASE / value if value else None
        return folder if folder and folder.is_dir() else None

    def page_changed(self, key):
        self.page_shown_mounts(key)
        if key == "tools" and hasattr(self, "tool_list"):
            self.tool_library.reload()
            self.fill_tools()
        if key == "maps":
            self.refresh_backup_badge()
            if self.data.config.get("kronos_client_dir"): self.kronos_bar.pack(side="bottom", fill="x", after=self.bar)      # only for somebody who set a handoff folder
        else:
            self.kronos_bar.pack_forget()

    def refresh_client_status(self):
        """the BO7 (Kronos) folder the launcher really works with"""
        if not hasattr(self, "client_label"):
            return
        k = self.data.path("kronos"); found = (k / "mods.json").is_file(); exe = self.kronos_exe()
        self.client_status.configure(text="FOUND" if found else "NOT FOUND", fg=U.GOOD if found else U.BAD)
        self.client_label.configure(text=str(k) if found else "No mods.json in %s. Press Locate and choose your BO7 Kronos folder." % k, fg=U.DIM if found else U.WARN)
        if found and not exe.is_file(): self.client_label.configure(text="%s   (KronosLauncher.exe is not there, so Start BO7 can not work)" % k, fg=U.WARN)
        self.client_open.state(["!disabled" if k.is_dir() else "disabled"])

    def open_client_folder(self):
        ok, reason = validate.open_path(self.data.path("kronos"))
        if not ok:
            self.say(reason, "bad")

    def client_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Your BO7 Kronos folder")
        if not path:
            return
        k = next((x for x in (Path(path), Path(path) / "kronos", Path(path) / "cod25" / "kronos") if (x / "mods.json").is_file()), None)
        if k is None:
            self.say("That is not a BO7 Kronos folder: there is no mods.json in it.", "bad"); return
        if os.path.normcase(os.path.realpath(k)) != os.path.normcase(os.path.realpath(PATHS["kronos"])):      # 12-27: only half of the launcher would use the other one
            self.say("That is another folder. Maps and modes always go into %s, so the launcher stays with that one." % PATHS["kronos"], "warn"); return
        self.data.config["paths"]["kronos"] = str(k); self.keep(); self.refresh_client_status(); self.look_again(quiet=True); self.say("Your BO7 is in %s." % k, "good")

    # ---- the game: only from his own click, never from a flag or a test
    def kronos_exe(self):
        return Path(self.data.config.get("bo7_client_exe") or self.data.path("kronos").parent.parent / "KronosLauncher.exe")

    def start_game(self):
        exe = self.kronos_exe()
        if not exe.is_file(): self.say("KronosLauncher.exe is not in %s. Look at Settings." % exe.parent, "bad"); return
        if getattr(self, "modes_busy", False): self.say("Wait until the game modes are in, then start BO7.", "warn"); return
        import bw_put_into_bo7 as put
        why = put.game_open()
        if why: self.say(why.replace(" Close it first.", ""), "warn"); return
        busy = [t.name for f, t in self.running.items() if f in ("bw_one_click.pyw", "bw_put_into_bo7.pyw", "bw_waiting.py", "bw_map_picker.pyw", "bw_port_game.py put", "kronos_merge.pyw") and t.alive()]
        if not messagebox.askokcancel("Start BO7", "Open the Kronos launcher now?" + ("\n\n%s is still open. If it is putting something in, wait until it is done." % " and ".join(busy) if busy else ""), parent=self.root): return
        try: starter.open_program(exe); self.say("The Kronos launcher is opening.", "good")
        except OSError as exc: self.say("The Kronos launcher did not open: %s" % exc, "bad")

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
        """a click beside the buttons only picks (a second one lets go again); only a button starts something"""
        if key == "wait": return
        if key.startswith("o:"):
            if _button == "send": self.send_modes()
            elif key[2:].lower() in EXTINCTION_IDS: self.open_extinction()
            elif _button == "edit": self.open_tool("mode_maker.pyw", "Mode Maker", "--mode", key[2:])
            else:
                old, self.mode_pick = self.mode_pick, None if self.mode_pick == key[2:] else key[2:]
                for k in (old, self.mode_pick): k and self.maps.redo("o:" + k, picked=k == self.mode_pick)
                self.summary(); self.remember(); self.say("Picked the mode %s. Send to BO7 puts all modes in together." % self.mode_title(self.mode_pick) if self.mode_pick else "No mode picked.")
            return
        if key.startswith("g:"):
            n = key[2:]; c = self.map_card(n) or {}
            if _button == "send": self.build_ok(c) and self.send_picked_map(n)
            elif _button == "open": self.port_map(n)
            elif _button == "take": self.take_everything()
            elif _button == "folder": self.open_map_folder(self.data.entries[self.slot_at[n]])
            else:
                old, self.map_pick = self.map_pick, None if self.map_pick == n else n; slot = self.slot_at.get(n) if self.map_pick else None
                self.entry = self.data.entries[slot] if slot is not None else None
                for k in (old, self.map_pick): k and self.maps.redo("g:" + k, picked=k == self.map_pick)
                self.summary(); self.remember(); self.refresh_backup_badge()
                self.say("Picked %s. %s" % (c.get("name", n).replace("  ", " "), c.get("sub", "")) if self.map_pick else "No map picked.")
            return
        if _button == "folder":
            self.open_map_folder(self.data.entries[int(key[1:])])
            return
        self.map_pick, self.entry = None, self.data.entries[int(key[1:])]; self.fill_maps(); self.summary(); self.remember(); self.refresh_backup_badge()
        self.say("%s can not be sent: nothing is made for BO7 yet." % self.entry.get("display_name"), "warn")

    def open_map_folder(self, entry):
        folder = self.map_folder(entry)
        ok, reason = validate.open_path(folder) if folder else (False, "That map has no folder yet.")
        if not ok: self.say(reason, "warn")

    def map_card(self, name):
        if not getattr(self, "map_card_list", None) and getattr(self, "game_maps", None): self.game_map_sections()
        return next((c for c in getattr(self, "map_card_list", []) if c["key"] == "g:" + name), None)

    def send_picked_map(self, name):
        """a finished package goes in through the window that asks; every other map is made by One-Click Map first, which asks at the end. -> True = its window opened"""
        c = self.map_card(name) or {}
        if c.get("package") and os.path.isdir(c["package"]): return self.put_map_in(name, c["package"])
        return self.port_map(name, True)

    def build_ok(self, c):
        """the button on a card that makes a map: that takes hours, so it is asked first (Send to BO7 asks in its own box). -> go on"""
        if c.get("package") and os.path.isdir(c["package"]): return True
        return messagebox.askokcancel("Make and send", "%s is not finished for BO7 yet.\n\nOne-Click Map opens and makes it%s. That can take hours, and the PC is busy while it works. It asks you again before anything goes into BO7." % (
            str(c.get("name") or "This map").replace("  ", " "), " again from the start" if c.get("word") == "built" else ""), parent=self.root)

    def pick_hud(self):
        self.data.config["hud_theme"] = self.hud.get(); self.keep()

    # ---- armory
    def armory_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG)
            self.choice(f, self.gun_show, ("All guns", "Everything OK", "Something missing"), self.fill_guns, 17); self.search_field(f, "armory", "Search guns", self.search_guns, 18); return f
        self.rack = U.Rack(parent, "Armory", "Hands, sound and effects as they really are in your game.", self.pick_gun, right=right); self.fill_guns(); return self.rack

    def search_guns(self, t):
        self.gun_word = t; self.fill_guns()

    # ---- pictures: made beside the window, one after the other; each one is put on its own card, so nothing is drawn again and nothing stutters
    def want_art(self, jobs):
        """jobs = {key in self.pics: (page attribute, card key, maker, path, hologram, size)}, the ones asked for last come first"""
        with self.art_lock:
            for k in jobs: self.art_todo.pop(k, None)
            self.art_todo = {**jobs, **self.art_todo}; start = bool(self.art_todo) and not self.art_on; self.art_on = self.art_on or start
        if start: threading.Thread(target=self.make_art, daemon=True).start()

    def make_art(self):
        while True:
            with self.art_lock:
                if not self.art_todo: self.art_on = False; return
                k = next(iter(self.art_todo)); page, card, maker, path, holo, size = self.art_todo.pop(k)
            while self.q.qsize() > 12: time.sleep(.01)               # never faster than the window can put them on the cards
            try: im = maker(path, holo, size)
            except Exception: im = None                              # no Pillow or a broken picture: the card stays, only without it
            self.q.put(("art", k, page, card, im)); time.sleep(.003)      # a moment for the window

    def art_order(self):
        """the pictures of the cards he looks at now come first, also after scrolling"""
        page = {"armory": "rack", "operators": "ops"}.get(self.shell.key); w = getattr(self, page, None) if page else None
        if w is None or not self.art_todo or time.monotonic() - getattr(self, "art_at", 0) < .15: return
        self.art_at = time.monotonic(); top = w.cv.canvasy(0); end = top + w.cv.winfo_height()
        with self.art_lock:
            here = [k for k, j in self.art_todo.items() if j[0] == page and w.pos.get(j[1], (end, 0))[0] < end and w.pos[j[1]][1] > top]
            if here: self.art_todo = {**{k: self.art_todo[k] for k in here}, **self.art_todo}

    def art_done(self, k, page, card, im):
        if im is not None:
            try:
                from PIL import ImageTk
                im = ImageTk.PhotoImage(im, master=self.root)
            except Exception: im = None
        self.pics[k] = im
        if im is not None and hasattr(self, page): getattr(self, page).set_image(card, im)

    def fill_guns(self):
        if "armory" not in self.shell_pages():
            return
        groups, want, jobs = {}, self.gun_show.get(), {}
        for g in self.guns:
            b = g["badges"]; good = bool(b) and not any(x.startswith("no ") for x in b)
            if (want == "All guns" or good == (want == "Everything OK")) and matches_query(self.gun_word, g["name"], g["key"], g["tab"], *b):
                on, free = g["key"] == self.gun, g["state"] == "in"; k = (g["key"], free)
                if g["image"] and k not in self.pics: jobs[k] = ("rack", g["key"], gun_art, g["image"], not free, U.Rack.PIC)
                groups.setdefault(g["tab"], []).append({"key": g["key"], "name": g["name"], "sub": " · ".join(b) or "nothing to check yet", "image": self.pics.get(k), "lit": free, "picked": on,
                                                        "pill": STATES.get(g["state"], (g["state"], "dim")), "buttons": self.pick_button(on) if free else [{"id": "pick", "text": "Not in BO7", "kind": "ghost", "on": False}]})
        self.want_art(jobs)
        self.rack.set_sections([{"title": t, "note": "%d" % len(c), "cards": c} for t, c in groups.items()], "No gun fits that." if self.guns else getattr(self, "gun_problem", "Reading the guns in your game ..."))

    def pick_gun(self, key, _button):
        g = next((g for g in self.guns if g["key"] == key), {"key": key, "name": key, "state": "in"})
        if g["state"] != "in":
            self.say("%s can not be picked: it is %s. The Weapon Tool on the Tools page can put it in." % (g["name"], STATES.get(g["state"], ("not in BO7",))[0]), "warn"); return
        old, self.gun = self.gun, None if self.gun == key else key
        for k in (old, self.gun): k and self.rack.redo(k, picked=k == self.gun, buttons=self.pick_button(k == self.gun))
        self.summary(); self.remember(); self.say("Picked %s." % g["name"] if self.gun else "No gun picked.")

    def pick_crystal(self):
        self.data.config["elemental_variant"] = self.crystal.get(); self.keep()

    # ---- operators
    def ops_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG); self.choice(f, self.op_show, ("Own body", "All"), self.fill_ops, 12); self.search_field(f, "operators", "Search operators", self.search_ops, 22); return f
        self.ops = U.CardList(parent, "Operators", "Who you play as. All also shows the ones that are still a stand-in: the right name and picture on a normal BO7 body.", self.pick_op, right=right, card_h=84, pic_w=72); self.fill_ops(); return self.ops

    def search_ops(self, t):
        self.op_word = t; self.fill_ops()

    def fill_ops(self):
        if "operators" not in self.shell_pages():
            return
        cards, jobs, known = [], {}, getattr(self, "own_known", "")      # "" = not read yet, "no" = could not be read, "yes"
        for i, o in enumerate(self.data.operators):
            if (o.get("active") or known != "yes" and self.data.playable(o) or self.op_show.get() == "All" or self.op_word) and matches_query(self.op_word, o.get("id"), o.get("name"), o.get("slug"), (o.get("match") or {}).get("body")):
                free, own = self.data.playable(o), bool(o.get("active")); rig = self.data.rig(o)
                body = "plays with a body of its own" if own else "stand-in: a normal BO7 body" if free else "not in the game yet"
                pill = ("NOT IN BO7", "dim") if not free else ("BO7 BODY", "warn") if not own else ("OWN BODY", "warn" if "fault" in rig else "good")
                if known != "yes" and free: own, body, pill = False, "reading what is in your game ..." if not known else "it could not be read if this one has a body of its own", ("NOT KNOWN", "dim")
                cards.append({"key": "o%d" % i, "name": o.get("name", "?"), "sub": "No. %s   |   %s%s" % (o.get("id"), body, "   |   " + rig if own else ""), "image": self.pics.get(("o", i)), "lit": o is self.op, "picked": o is self.op,
                              "pill": pill, "buttons": self.pick_button(o is self.op) if free else [{"id": "pick", "text": "Not in the game", "kind": "ghost", "on": False}]})
                if ("o", i) not in self.pics:
                    p = self.data.portrait(o)
                    if p: jobs[("o", i)] = ("ops", "o%d" % i, face_art, p, False, (72, 72))
                    else: self.pics[("o", i)] = None
        self.ops.set_sections([{"title": self.op_show.get() if not self.op_word else "Found", "note": "%d of %d" % (len(cards), len(self.data.operators)), "cards": cards}], "No operator fits that.")
        self.want_art(jobs)

    def pick_op(self, key, button):
        o = self.data.operators[int(key[1:])]
        if self.data.playable(o):
            old = next(("o%d" % i for i, x in enumerate(self.data.operators) if x is self.op), None); self.op = None if o is self.op else o
            for k in {old, key} - {None}: on = self.op is o and k == key; self.ops.redo(k, picked=on, lit=on, buttons=self.pick_button(on))
            self.summary(); self.remember(); self.say(("Picked %s." % o.get("name") + ("" if o.get("active") else " He is a stand-in: his name and picture on a normal BO7 body.")) if self.op else "No operator picked.")
        else:
            self.say("%s is not active in the game yet." % o.get("name"), "warn")

    # ---- check and stage
    def game_class(self):
        """The class page never inherits a hidden operator or gun, including when only a map is picked."""
        if self.shell.key == "cac":
            return self.cac_current()
        lo = mounts.empty_loadout()
        if self.gun: lo["primary_weapon"] = {"source_game": "", "id": self.gun}
        if self.op: lo["operator"] = {"source_game": "", "id": "%s %s" % (self.op.get("id"), self.op.get("name"))}
        return mounts.make_preset("", lo)

    def game_send(self, review=False):
        """sends everything that is picked: shows what BO7 will get and what not and why, asks once. The operator and the gun go into BO7's saved picks
        (tools/bw_class_to_game.py). The modes and a map change the same menu file: a finished map goes in first, because its files are checked against
        that file as it is now (12-27: modes first made every finished map refuse), and the modes when its window is closed. A map that still has to be made
        comes after the modes; it has a window of its own that asks again before the game is changed"""
        import bw_class_to_game as game
        p = self.game_class(); kronos = self.data.path("kronos")
        if p is None: return
        editing = getattr(getattr(self, "shell", None), "key", "") == "cac"
        if not review and getattr(self, "modes_busy", False): self.say("The game modes are still going in. Wait until they are in, then press Send to BO7 again.", "warn"); return
        simple = getattr(getattr(self, "easy", None), "simple", False)
        if not review and simple and (self.map_pick or self.mode_pick):      # the simple view sends what Home shows: who and which gun. A map picked long ago under Show all pages went along unseen
            self.map_pick = self.mode_pick = self.entry = None; self.summary(); self.remember()
        menu, skipped = p["loadout"], []
        map_pick = self.map_pick
        if editing:
            bad = mounts.check_loadout(menu, self.data.config)
            if bad:
                self.cac_warn.configure(text="Check Game Mounts: " + "; ".join(bad))
                return
            self.cac_warn.configure(text="")
            self.cac_refresh()
            menu, skipped = mounts.menu_loadout(menu, self.cac_library, getattr(self, "cac_bindings", ()))
        wanted = p["loadout"].get("map") or {}
        if wanted.get("id"):
            _, targets = self.cac_map_rows()
            map_pick = targets.get((wanted["source_game"], wanted["id"]))
            if getattr(self, "game_maps_busy", False):
                send_map, why = False, "Map: still reading Maps & Modes. Review again when the scan finishes."
            elif not map_pick:
                send_map, why = False, "Map %s (%s): no matching One-Click map. Check Maps & Modes." % (wanted["id"], wanted["source_game"])
            else:
                send_map, why = self.map_can_go(map_pick)
        elif simple:
            send_map, why = False, ""
        else:
            send_map, why = self.map_can_go()
        picks = dict(p, loadout=menu)
        r = {"ok": False, "says": [], "left_out": game.manual_items(menu), "problems": []}
        if any((menu.get(s) or {}).get("id") for s in ("primary_weapon", "secondary_weapon", "operator")):
            r = game.check(BASE_DIR, picks, kronos)
        modes, busy = bool(self.mode_pick) and not simple, self.map_window()
        gets, nots = list(r["says"]) if r["ok"] else [], skipped + r["left_out"] + r["problems"]
        if busy and modes: modes = False; nots.append("Game modes: %s is open, and it changes the same menu file. Close it, then press Send to BO7 again." % busy)
        if busy and send_map: send_map, why = False, "Map %s: %s is open. Close it, then press Send to BO7 again." % (self.map_title(map_pick), busy)
        c = (self.map_card(map_pick) or {}) if send_map else {}; first = bool(c.get("package")) and os.path.isdir(c["package"])
        if modes: gets.append("Game modes: all of them go in together, %s too%s" % (self.mode_title(self.mode_pick), ". They go in when the map window is closed" if first else ""))
        if send_map:
            label = "Map from Maps & Modes" if editing and not wanted else "Map"
            gets.append("%s: %s\n     %s" % (label, self.map_title(map_pick), why))
        elif why: nots.append(why)
        if review:
            text = "On Send to BO7\n" + ("\n".join(gets) or "Nothing would be sent.")
            if nots:
                text += "\n\nLeft out\n" + "\n".join(nots)
            messagebox.showinfo("Review Class", text + "\n\nOffline check only. Nothing was saved or installed.", parent=self.root)
            return
        if not gets and not nots: self.say("Pick a map, a game mode, a gun or an operator first.", "warn"); return
        if not gets: self.game_told({"ok": False, "says": [], "problems": nots}); return
        text = "BO7 will get:\n" + "\n".join(gets) + ("\n\nNot sent:\n" + "\n".join(nots) if nots else "")
        if not messagebox.askokcancel("Send to BO7", text + "\n\nBO7 must be closed.", parent=self.root): return
        if editing and p.get("preset_name") and not self.cac_save(): return
        if r["ok"]:
            r = game.send(BASE_DIR, picks, kronos); self.game_told(r)
            if not r["ok"]: return
        if first:
            if self.send_picked_map(map_pick) and modes: self.after_map = lambda: self.send_modes(ask=False, lead="The map window was closed. ")
            elif modes: self.send_modes(ask=False)
        elif modes: self.send_modes(ask=False, then=(lambda n=map_pick: self.send_picked_map(n)) if send_map else None)
        elif send_map: self.send_picked_map(map_pick)

    def map_can_go(self, picked=None):
        """-> (can the picked map be sent, what happens then or why not)"""
        if picked is None: picked = self.map_pick
        if not picked:
            e = self.entry or {}
            return False, "Map %s: only in your library. Nothing is made for BO7 yet." % e.get("display_name") if e.get("imported_map") else ""
        c = self.map_card(picked)
        if c is None: return False, "Map: it is not in the list any more. Press Look again on Maps & Modes."
        name, w = c["name"].replace("  ", " "), c["word"]
        if c["package"]:
            off = finished.off_line(finished.goes_off(c["package"], self.data.path("kronos") / "mods"))
            return True, (off + " " if off else "") + "It is finished. A window opens that asks you before it goes in."
        if w in ("own_level", "over_bo7_map", "in"): return False, "Map %s: it is in BO7 already." % name
        if not any(b["id"] == "send" for b in c["buttons"]): return False, "Map %s: %s%s" % (name, c["sub"], " Press Open on its card." if w == "off" and "Load this map" in c["sub"] and "Open it" not in c["sub"] else "")
        return True, "One-Click Map opens and makes it%s. That can take hours. It asks you before it goes in." % (" again from the start" if w == "built" else "")

    def game_undo(self):
        import bw_class_to_game as game
        self.game_told(game.undo(BASE_DIR, self.data.path("kronos")))

    def game_told(self, r):
        self.summary()
        if r["ok"]: self.say(r["says"][-1], "good"); return
        self.say(r["problems"][0], "bad"); messagebox.showwarning("Send to BO7", "Nothing was changed.\n\n" + "\n".join(r["problems"]), parent=self.root)

    def leave_note(self):
        """a program of its own (GPL): started, never imported"""
        self.open_tool("leave_a_note/note.pyw", "Leave a Note", cwd=BASE_DIR / "tools" / "leave_a_note")

    def shell_pages(self):
        return {k for k, w in (("armory", "rack"), ("operators", "ops")) if hasattr(self, w)}

    def settings_page(self, parent):
        page = tk.Frame(parent, bg=U.BG)
        U.PageHead(page, "Settings", "Checking for updates only looks. Nothing is ever installed by itself.").pack(fill="x")
        hold = U.Scroll(page); hold.pack(fill="both", expand=True); frame = hold.inside
        tk.Label(frame, text="Your BO7 (Kronos)", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(6, 2))
        krow = tk.Frame(frame, bg=U.BG)
        krow.pack(fill="x", padx=16, pady=2)
        self.client_status = tk.Label(krow, bg=U.BG, font=("Segoe UI", 9, "bold"), width=11, anchor="w")
        self.client_status.pack(side="left", padx=6)
        updates._action(krow, "Locate…", self.client_folder)
        self.client_open = updates._action(krow, "Open Folder", self.open_client_folder)
        self.client_label = tk.Label(krow, bg=U.BG, fg=U.DIM, anchor="w")
        self.client_label.pack(side="left", padx=8, fill="x", expand=True)
        self.refresh_client_status()
        tk.Label(frame, text="Updates of this launcher", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(14, 0))
        self.updates.settings_row(frame, self.settings_log).pack(fill="x", padx=12, pady=10)
        tk.Label(frame, text="DDS Encoder (makes the pictures for the game)", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(10, 2))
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
        tk.Label(frame, text="Health Check", bg=U.BG, fg=U.FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(12, 2))
        qa = tk.Frame(frame, bg=U.BG)
        qa.pack(fill="x", padx=16)
        self.qa_button = updates._action(qa, "Test This Program", self.run_qa)
        self.qa_latest = updates._action(qa, "Open Latest QA Report", self.open_latest_qa)
        updates._action(qa, "Leave a Note", self.leave_note)
        self.qa_gui = tk.BooleanVar(frame, value=False)
        ttk.Checkbutton(qa, text="With pictures of the window", variable=self.qa_gui).pack(side="left", padx=8)
        self.qa_status = tk.Label(frame, text="", bg=U.BG, fg=U.DIM, anchor="w")
        self.qa_status.pack(fill="x", padx=20)
        self.refresh_qa(); hold.wheel()
        return page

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
                code = subprocess.run(command, cwd=BASE_DIR, env=starter.child_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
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
        self.say("QA " + text, "good" if code == 0 and folder is not None else "bad")      # 12-27: "no report was written" stood there in green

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
        f = tk.Frame(parent, bg=U.BG); U.PageHead(f, "Check log", "Press Check files. It only reads and changes nothing.").pack(fill="x")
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
        try: self.q.put(("games", self.find_games()))
        except Exception: pass                                       # not found is no fault: Browse is still there
        self.load_installed(); self.load_lists()

    def load_installed(self):
        try: self.q.put(("installed", self.list_games()))
        except Exception: pass

    def load_lists(self):
        """guns and operators as they are in the game now; also run again when something changed"""
        self.lists_busy = True
        while True:
            try:
                self.q.put(("guns",) + self.data.guns())
            except Exception as e:                                   # the Armory tool needs the game folder; the rest of the window works without it
                self.q.put(("guns", [], "The guns can not be read: %s" % e))
            try:
                self.q.put(("ops", self.data.selection()))
            except (OSError, subprocess.TimeoutExpired) as e:
                self.q.put(("ops", {"error": str(e)[:200]}))
            with self.art_lock:
                if not getattr(self, "lists_again", False): self.lists_busy = False; return
                self.lists_again = False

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
        """what the work beside the window has ready; at most some hundredths of a second at a time, so the window always answers"""
        end = time.monotonic() + .02
        while time.monotonic() < end:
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
                if "baseline" in m[1] and "wanted" in m[1]:
                    self.updates.class_result = (m[1]["baseline"], m[1]["wanted"])
                self.own_known = "yes" if m[1].get("own") else getattr(self, "own_known", "") or "no"
                if not m[1].get("own"): self.say("The operators in your game could not be read. Press Look again on Maps & Modes.", "warn")
                self.data.operators += self.data.newer(m[1]); self.pics = {k: v for k, v in self.pics.items() if v is not None}; self.recall("operator")
                if self.op and not self.data.playable(self.op): self.op = None
                self.fill_ops(); self.summary()
            elif m[0] == "art":
                self.art_done(*m[1:])
            elif m[0] == "waiting":
                self.waiting_done(m[1])
            elif m[0] == "installed":
                self.games_listed(m[1])
            elif m[0] == "games":
                self.games_found(m[1])
            elif m[0] == "mount_scan":
                self.mounts_scanned(m[1])
            else:
                self.guns, self.gun_problem = m[1], m[2] or "No gun fits that."; self.recall("gun")
                if self.gun and self.guns and not any(g["key"] == self.gun and g["state"] == "in" for g in self.guns): self.gun = None      # it went out of the game
                self.fill_guns(); self.summary()
        self.art_order(); self.root.after(100 if self.q.empty() and not self.art_todo else 10, self.pump)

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


def window_place(saved, screen, all_screens):
    """-> (width, height, x, y) that fits this screen. saved = [w, h, x, y] of last time, screen = (w, h), all_screens = (x, y, w, h) of all screens together"""
    sw, sh = screen; most = (sw - 16, sh - 125)
    try: w, h, x, y = (int(v) for v in saved)
    except (TypeError, ValueError): w, h, x, y = 1240, 780, None, None
    w, h = max(min(w, most[0]), min(1060, most[0])), max(min(h, most[1]), min(600, most[1])); ax, ay, aw, ah = all_screens
    if x is None or not (ax - 40 <= x <= ax + aw - 200 and ay <= y <= ay + ah - 120): x, y = max(0, (sw - w) // 2 - 8), max(0, (sh - h) // 3)
    return w, h, x, y


def place_window(root, app):
    """the size and place of last time, never bigger than the screen, so the bar with Send to BO7 is always there; kept when he closes the window"""
    old = app.data.config.get("window"); old = old if isinstance(old, dict) else {}; screen = (root.winfo_screenwidth(), root.winfo_screenheight())
    try:
        import ctypes
        everything = tuple(ctypes.windll.user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    except (AttributeError, OSError): everything = (0, 0) + screen
    w, h, x, y = window_place(old.get("place"), screen, everything); root.minsize(min(1060, w), min(600, h)); root.geometry("%dx%d+%d+%d" % (w, h, x, y))
    if old.get("full") is True and os.name == "nt": root.state("zoomed")
    seen = {"full": old.get("full") is True, "place": old.get("place")}            # the last size that was not minimized (12-27: closed from the taskbar, it was lost)

    def track(e):
        if e.widget is not root: return
        s = str(root.state())
        if s == "zoomed": seen["full"] = True
        elif s == "normal" and root.winfo_width() > 200 and root.winfo_height() > 200: seen.update(full=False, place=[root.winfo_width(), root.winfo_height(), root.winfo_x(), root.winfo_y()])
    root.bind("<Configure>", track, add="+")

    def close():
        if getattr(app, "modes_busy", False) and not messagebox.askokcancel("Close", "The game modes are going into BO7 right now. If you close the launcher now, that can stop halfway.\n\nClose anyway?", icon="warning", parent=root): return
        if getattr(app, "after_map", None) and not messagebox.askokcancel("Close", "The game modes go in after the map window is closed. If you close the launcher now, they do not go in.\n\nClose anyway?", icon="warning", parent=root): return
        track(type("E", (), {"widget": root})()); now = dict(seen)
        if now != old:
            try:                                                          # only the window: a second launcher may have saved other settings in the meantime (12-27)
                mounts.check_output(BASE_DIR, CONFIG, app.data.config); validate.save_config(CONFIG, {"window": now})
            except (ValueError, OSError): pass
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)


TITLE = "Blackwing Station - Launcher"


def main():
    U.install("Blackwing Launcher")
    os.environ["BW_OWN_WINDOW"] = "1"                                # a black window that we open stays until he has read it (bw_one_click.py allow)
    root = tk.Tk(); root.title(TITLE)
    app = Launcher(root)
    place_window(root, app); root.after_idle(close_splash); root.after(200, lambda: own_file.mark(root))
    return root, app


def close_splash():
    """the picture the EXE shows while it unpacks (tools/build_station.py) goes when the window is drawn"""
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception: pass                                           # not in the EXE, or built without the picture


def under_312():
    """a double-clicked .pyw may start with another Python than 3.12, which lacks what the tools need (12-27: lupa under 3.15). -> True = started again with 3.12.
    Only without arguments: a check run must give its own answer"""
    if getattr(sys, "frozen", False) or sys.version_info[:2] == (3, 12) or sys.argv[1:] or os.environ.get("BW_LAUNCHER_312") or os.name != "nt" or not shutil.which("pyw"):
        return False
    try:
        if subprocess.run(["py", "-3.12", "-c", "pass"], capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode: return False
        subprocess.Popen(["pyw", "-3.12", str(Path(__file__).resolve())], cwd=str(BASE_DIR), env=dict(os.environ, BW_LAUNCHER_312="1"))
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def smoke_tools():
    """Exercise the real controls against the current workspace with a fake launch target."""
    U.install("Blackwing Launcher")
    root = tk.Tk()
    root.withdraw()
    close_splash()
    errors, messages, launches = [], [], []
    root.report_callback_exception = lambda typ, exc, tb: errors.append(str(exc))
    try:
        with tempfile.TemporaryDirectory(prefix="bw-tool-check-") as work:
            app = Launcher.__new__(Launcher)
            app.root, app.running, app.search_fields = root, {}, {}
            app.tool_dir = Path.cwd() / "tools"
            app.say = lambda message, *args: messages.append(message)
            def simulate(file, name):
                launches.append(file)
                app.tool_library.opened(file[:-4])
                return True
            app.open_tool = simulate
            page = app.tools_page(root)
            app.tool_library = catalog.Library(Path(work) / "tools")
            page.pack(fill="both", expand=True)
            root.geometry("1000x700")
            root.update()
            app.check_button.invoke()
            end = time.monotonic() + 20
            while app.checking and time.monotonic() < end and not errors:
                root.update()
                time.sleep(.02)
            field = app.search_fields["tools"]
            field._in(None)
            field.e.insert(0, "all enemies")
            field._key(None)
            app.open_match(None)
            app.pick_tool("t:movement_tool.pyw", "pin")
            for mode in ("Pinned", "Recent"):
                app.tool_mode.set(mode)
                app.change_tool_filter()
                if list(app.tool_matches) != ["t:movement_tool.pyw"]:
                    errors.append(mode)
            root.update()
            if app.checking or launches != ["movement_tool.pyw"] or not messages:
                errors.append("Unexpected check or launch result")
            report = {"tools": app.tool_count, "problems": app.tool_problems, "errors": errors + app.catalog_errors,
                      "messages": messages, "simulated_launch": launches, "frozen": bool(getattr(sys, "frozen", False))}
            dest = Path.cwd() / "exports" / "logs" / "smoke_tools.json"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(report, indent=2), encoding="utf-8")
            return int(bool(report["problems"] or report["errors"]))
    finally:
        root.destroy()


if __name__ == "__main__":
    if under_312(): sys.exit(0)
    open_class = sys.argv[1:] == ["--create-a-class"]
    if not sys.argv[1:] or open_class:
        if own_file.at_home(BASE_DIR): close_splash(); sys.exit(0)
        if not own_file.one_window(TITLE): close_splash(); sys.exit(0)
    if "--smoke-tools" in sys.argv:
        sys.exit(smoke_tools())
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
    if "--smoke-easy" in sys.argv:                                    # walks through Home, Characters, Guns, Maps, Help and both views; result in exports/logs/smoke_easy.json
        sys.argv.append("--smoke-settings")
        import bw_launcher_easy
        sys.exit(bw_launcher_easy.smoke(main, validate.logs_dir(BASE_DIR)))
    if "--smoke-lighttex" in sys.argv:                                # copies and pastes the light and pictures of two small made-up maps in a temp folder; result in exports/logs/smoke_lighttex.json
        import bw_light_texture_panel
        sys.exit(bw_light_texture_panel.smoke_main(main, validate.logs_dir(BASE_DIR)))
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
            next(w for w in panel.winfo_children() if isinstance(w, ttk.Button) and w.cget("text") == "Add This Map").invoke()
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
                app.shell.show("mounts"); root.update(); app.mount_out.invoke(); root.update(); p = app.export_window.panel; p.out = d; end = time.monotonic() + 600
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
        test_files = [q for f in (CONFIG, BASE_DIR / "mount_manifest.json", mounts.presets_dir(BASE_DIR) / "Smoke Test.json") for q in (f, f.with_name(f.name + ".bak"))]
        root, app = main(); r = {"steps": []}
        kept = {q: q.read_bytes() if q.is_file() else None for q in test_files}      # everything the test changes in his settings is put back at the end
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
            app.mount_scan.invoke(); root.update(); end = time.monotonic() + 60
            while getattr(app, "mount_scanning", False) and time.monotonic() < end: root.update(); time.sleep(.02)      # it looks beside the window now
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
            for q, old in kept.items():
                if old is not None: q.write_bytes(old)
                elif q.is_file():
                    to = validate.logs_dir(BASE_DIR) / "selftest"; to.mkdir(parents=True, exist_ok=True); os.replace(q, to / q.name)
            r["settings_put_back"] = all((q.read_bytes() if q.is_file() else None) == old for q, old in kept.items())
        checks = [k for k, v in r.items() if isinstance(v, bool)]
        r["ok"] = "error" not in r and bool(r.get("found")) and all(r[k] for k in checks)
        validate.logs_dir(BASE_DIR).mkdir(parents=True, exist_ok=True)
        (validate.logs_dir(BASE_DIR) / "smoke_mounts.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
        sys.exit(0 if r["ok"] else 1)
    if "--check" in sys.argv:
        sys.exit(bool(dry_run(Data(), lambda k, t: print("%-5s %s" % (k, t)), record=True)))
    root, app = main()
    if open_class:
        app.shell.show("cac")
    root.mainloop()
