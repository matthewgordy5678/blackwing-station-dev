"""Blackwing RELIC MAKER - data side (main pc helper RELIC MAKER, 11-29). The window is relic_maker.pyw.

data\\relics\\relics.json is the one source of truth for the relics the Relic Maker owns. "Write to mod" turns it into
  mods\\blackwing_menu\\scripts\\zm_blackwing_relics.gsc      data-driven effects of the EQUIPPED relics. Always in the mod,
                                                            but it does nothing until it is switched on (see SWITCH).
  data\\relics\\build\\blackwing_relicmaker_post.lua          the picker rows (BLACKWING_RELICMAKER.sections, the
                                                            native-page sharedRows shape). Copied into mods\\...\\lua only
                                                            while the switch is ON ("Test in BO7"), removed when OFF.
What a relic is (BO3 "relics" / holocrons / curses = BO6/BO7-style difficulty modifiers): id, name, map, points
(Grim 1 / Sinister 2 / Wicked 3; an easier one may be 0 = Blessing), description, how to unlock (EE step or challenge;
an EE Maker step id from data\\ee\\ when that folder exists), the effect when equipped (one of EFFECTS below, which the GSC
really does), icon (bare image name from mods\\blackwing_menu\\images), owner-voice video note (later).
Owners: "relic_maker" rows are applied by zm_blackwing_relics.gsc (dvar bw_rm_<id> 1 = equipped). "holocrons" rows are
the 39 Cursed Holocrons, already applied by zm_blackwing_parity_holocrons.gsc (dvar outbreak_relic_<id>): listed here
so the catalog is complete, never generated twice. "modes" rows are the 3 F7 relics in zm_blackwing_modes.gsc.
Owner rule (11-28): nothing is locked. "How to unlock" is the challenge text shown to players; every relic can be
equipped freely.

SWITCH (zm_blackwing_relics.gsc, first that applies): dvar bw_relics "1" on / "0" off (the RELIC MAKER row in BO7
Settings), else the store file cod25\\kronos\\blackwing_relics\\settings.json values.run = 1. Default = OFF.

Command line:
  py -3.12 relic_maker_core.py --seed          (re)make data\\relics\\relics.json from the live catalog (only if missing,
                                               or with --force)
  py -3.12 relic_maker_core.py --check         validate + stage + lupa + acts compile, change nothing
  py -3.12 relic_maker_core.py --write         the same, then back up and write the GSC into the mod
  py -3.12 relic_maker_core.py on|off|status   the in-game switch (store file + picker Lua in the mod)
"""
import copy
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
    BACKUP_ROOT = os.environ.get("BW_RELICMAKER_BACKUP") or bw_paths.backups()
    ACTS = bw_paths.acts()
    BO3 = bw_paths.bo3_project() if hasattr(bw_paths, "bo3_project") else None
except ImportError:  # pragma: no cover
    bw_paths = None
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    WORKBENCH = os.path.dirname(HERE)
    BACKUP_ROOT = os.environ.get("BW_RELICMAKER_BACKUP") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
    BO3 = None
if not BO3:
    BO3 = os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak")

MOD = os.path.join(KRONOS, "mods", "blackwing_menu")
GSC = os.path.join(MOD, "gsc_src", "zm_blackwing_relics.gsc")  # GSC 64 LIMIT: sources, gsc_bundle.py bundles them
LUA_NAME = "blackwing_relicmaker_post.lua"
LUA_LIVE = os.path.join(MOD, "lua", LUA_NAME)
LUA_CATALOG = os.path.join(MOD, "lua", "blackwing_relic_catalog_post.lua")
LUA_MENU = os.path.join(MOD, "lua", "blackwing_menu_post.lua")
LUA_PAGES = os.path.join(MOD, "lua", "blackwing_native_pages_post.lua")
IMAGES = os.path.join(MOD, "images")
RELIC_DIR = os.path.join(WORKBENCH, "data", "relics")
RELICS_JSON = os.path.join(RELIC_DIR, "relics.json")
BUILD_DIR = os.path.join(RELIC_DIR, "build")
LUA_BUILD = os.path.join(BUILD_DIR, LUA_NAME)
EE_DIR = os.path.join(WORKBENCH, "data", "ee")
STORE_DIR = os.path.join(KRONOS, "blackwing_relics")
STORE = os.path.join(STORE_DIR, "settings.json")
LOG = os.path.join(os.path.dirname(KRONOS), "poi_reg.log")
SHARED_GLOBAL = "BLACKWING_RELICMAKER"

TIERS = {0: "Blessing", 1: "Grim", 2: "Sinister", 3: "Wicked"}
OWNERS = ("relic_maker", "holocrons", "modes")
UNLOCK_TYPES = ("challenge", "ee_step", "trial", "free")

# effect type -> what it means. value: "flag" (always 1), "mult" (x, 0.05..5), "int" (lo..hi), "pct" (1..90).
# gsc False = shown in the menu as a preview only (the GSC hook lives in another file / does not exist yet).
EFFECTS = {
    "zombie_damage_mult":   dict(label="Zombies take x damage", value="mult", gsc=True,
                                 help="0.8 = zombies take 20% less damage (harder); 1.25 = 25% more (easier)"),
    "headshot_only":        dict(label="Bullets only hurt on the head", value="flag", gsc=True, help="body shots do nothing"),
    "melee_no_damage":      dict(label="Knife / melee does no damage", value="flag", gsc=True, help=""),
    "explosive_damage_mult": dict(label="Fire + explosions do x damage", value="mult", gsc=True, help="0.5 = half"),
    "points_mult":          dict(label="Points earned x", value="mult", gsc=True,
                                 help="0.75 = 25% fewer (paid back at the next round start); 1.5 = 50% more"),
    "start_no_points":      dict(label="The match starts with no points", value="flag", gsc=True, help=""),
    "bonus_start_points":   dict(label="Extra points at the start", value="int", lo=1, hi=100000, gsc=True,
                                 help="easier: given once at the first round"),
    "max_health_cap":       dict(label="Max health at most", value="int", lo=10, hi=1000, gsc=True,
                                 help="health is held at this number or less"),
    "player_damage_mult":   dict(label="Zombie hits do x damage to you", value="mult", gsc=True,
                                 help="2 = double (harder); 0.5 = half (easier). Measured from health drops."),
    "zombies_sprint":       dict(label="Every zombie sprints", value="flag", gsc=True, help=""),
    "no_powerups":          dict(label="No power-ups", value="flag", gsc=True, help="every dropped power-up is removed"),
    "no_jump":              dict(label="No jumping", value="flag", gsc=True, help="Force Jump (bw_force_jump) wins"),
    "no_mystery_box":       dict(label="No Mystery Box", value="flag", gsc=True, help="boxes hidden at the first round"),
    "extra_ammo_per_shot":  dict(label="Each shot uses n more bullets", value="int", lo=1, hi=5, gsc=True, help=""),
    "round_points_tax":     dict(label="Pay n% of your points each round", value="pct", gsc=True, help=""),
    "max_ammo_each_round":  dict(label="Max Ammo at every round start", value="flag", gsc=True, help="easier"),
    "free_perk_at_start":   dict(label="One free random perk at the start", value="flag", gsc=True, help="easier"),
    "still_health_drain":   dict(label="Standing still costs n health", value="int", lo=1, hi=50, gsc=True,
                                 help="after 2 s still, n health every half second (never below 10)"),
    "move_speed_mult":      dict(label="Move speed x (preview)", value="mult", gsc=False,
                                 help="zm_blackwing_perks.gsc owns move speed; preview until it reads a relic value"),
    "perk_cap":             dict(label="Perks at most (preview)", value="int", lo=1, hi=20, gsc=False,
                                 help="the Augments GSC owns perk counts; preview"),
    "zombie_spawn_rate":    dict(label="Zombies spawn faster (preview)", value="mult", gsc=False,
                                 help="the only spawn-delay hook is used by parity2_qol; preview"),
    "custom":               dict(label="Custom (another script does it)", value="none", gsc=False, help=""),
}

# the stock catalog's 18 texts -> effect (blackwing_relic_catalog_post.lua)
STOCK_DESC = {
    "Zombies take 10% less damage": ("zombie_damage_mult", 0.9),
    "Zombies take 20% less damage": ("zombie_damage_mult", 0.8),
    "10% fewer points": ("points_mult", 0.9),
    "25% fewer points": ("points_mult", 0.75),
    "You move 5% slower": ("move_speed_mult", 0.95),
    "No power-ups drop from kills": ("no_powerups", 1),
    "Every zombie sprints": ("zombies_sprint", 1),
    "Bullets only hurt zombies on the head": ("headshot_only", 1),
    "Zombie hits do 50% more damage": ("player_damage_mult", 1.5),
    "Zombie hits do 100% more damage": ("player_damage_mult", 2.0),
    "125 max health": ("max_health_cap", 125),
    "75 max health": ("max_health_cap", 75),
    "Your knife does no damage": ("melee_no_damage", 1),
    "The match starts with no points": ("start_no_points", 1),
    "Zombies spawn 40% faster": ("zombie_spawn_rate", 1.4),
    "Zombies spawn 60% faster": ("zombie_spawn_rate", 1.6),
    "4 perks at most": ("perk_cap", 4),
    "2 perks at most": ("perk_cap", 2),
}
# the holocrons the parity GSC applies -> the nearest effect type (documentation only; owner = holocrons)
HOLO_EFFECT = {
    "fracture": ("headshot_only", 1), "dragon_wings": ("no_powerups", 1), "bolt": ("perk_cap", 4),
    "jawa_tax": ("points_mult", 0.9), "blockade": ("no_mystery_box", 1), "bantha": ("move_speed_mult", 0.95),
    "hutt_debt": ("round_points_tax", 10), "tusken": ("zombie_damage_mult", 0.9), "sith_wound": ("max_health_cap", 75),
    "executor": ("zombie_damage_mult", 0.5), "mouse_droid": ("start_no_points", 1),
    "darksaber": ("zombie_damage_mult", 0.75), "starkiller": ("points_mult", 0.5), "dagobah": ("move_speed_mult", 0.85),
    "malachor": ("perk_cap", 2), "rancor": ("melee_no_damage", 1), "sith_eternal": ("zombies_sprint", 1),
    "vader_grip": ("max_health_cap", 50), "burnt_pie": ("explosive_damage_mult", 0.5),
    "frostbite": ("still_health_drain", 3), "full_belly": ("no_jump", 1), "uninvited_guests": ("zombie_spawn_rate", 2.0),
}
BO3_MAP = {1: "Blackwing Station", 2: "Mustafar", 3: "Harvest of the Dead", 4: "Christmas (Yule Market)",
           5: "A later Star Wars map"}


def sha(p):
    try:
        with open(p, "rb") as fh:
            return hashlib.sha1(fh.read()).hexdigest()
    except OSError:
        return None


def read(p):
    with open(p, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def write(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".rmtmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, p)


def run(cmd, cwd=None, timeout=300):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=timeout, errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


# ------------------------------------------------------------------------------------------------ EE Maker link
def ee_steps():
    """[(step_id, label)] from data\\ee\\*.json (EE Maker) if that folder exists; tolerant of its shape"""
    out = []
    if not os.path.isdir(EE_DIR):
        return out

    def walk(o, mapname):
        if isinstance(o, dict):
            sid = o.get("step_id") or o.get("id")
            if sid and any(k in o for k in ("step", "steps_text", "text", "name", "title", "desc", "description")) \
                    and not isinstance(o.get("steps"), list):
                out.append((str(sid), "%s: %s" % (mapname, o.get("name") or o.get("title") or o.get("text") or sid)))
            for k, v in o.items():
                walk(v, o.get("map") or o.get("name") if k == "steps" else mapname)
        elif isinstance(o, list):
            for v in o:
                walk(v, mapname)

    for fn in sorted(os.listdir(EE_DIR)):
        if fn.lower().endswith(".json"):
            try:
                with open(os.path.join(EE_DIR, fn), encoding="utf-8-sig") as fh:
                    walk(json.load(fh), os.path.splitext(fn)[0])
            except (OSError, ValueError):
                pass
    seen, uniq = set(), []
    for sid, lab in out:
        if sid not in seen:
            seen.add(sid)
            uniq.append((sid, lab))
    return uniq


def image_names():
    try:
        return {os.path.splitext(f)[0].lower() for f in os.listdir(IMAGES)}
    except OSError:
        return set()


# ------------------------------------------------------------------------------------------------ seed from the live mod
def seed():
    """the catalog as it is today: 171 stock-map relics (blackwing_relic_catalog_post.lua, preview only until now ->
    owner relic_maker), 39 Cursed Holocrons (owner holocrons) and the 3 F7 relics (owner modes)"""
    relics = []
    cat = read(LUA_CATALOG)
    group = None
    for line in cat.splitlines():
        m = re.match(r'\s*\{ name="([^"]+)", items=\{', line)
        if m:
            group = m.group(1)
            continue
        m = re.match(r'\s*\{ id="([^"]+)", name="([^"]+)", desc="([^"]+)", pts=(\d), deed="([^"]+)", art="([^"]+)" \},', line)
        if not m:
            continue
        rid, name, desc, pts, deed, art = m.groups()
        etype, val = STOCK_DESC.get(desc, ("custom", None))
        ee = "Easter egg" in deed
        relics.append(dict(
            id=rid, name=name.title(), map=group.title() if group != "ANY OTHER MAP" else "Any other map",
            points=int(pts), description=desc,
            unlock=dict(type="ee_step" if ee else "challenge", text=deed, ee_step=""),
            effect=dict(type=etype, value=val), icon="bw_holo_" + art, owner="relic_maker", enabled=True,
            video=dict(status="later", voice="owner", note="")))
    # holocrons: names/descs from the BO7 menu, map from BO3 outbreak_cursed.gsc relics() column 5
    bo3_map = {}
    p = os.path.join(BO3, "scripts", "zm", "outbreak_cursed.gsc")
    if os.path.isfile(p):
        for m in re.finditer(r'array\("([a-z0-9_]+)", "[^"]*", (\d), (\d+), (\d)\)', read(p)):
            bo3_map[m.group(1)] = (int(m.group(3)), int(m.group(4)))
    menu = read(LUA_MENU)
    for m in re.finditer(r'\{ id="([a-z0-9_]+)", name="([^"]+)", desc="([^"]+)", pts=(\d), kind=(\d+) \}', menu):
        rid, name, desc, pts, kind = m.groups()
        kind = int(kind)
        row, mapno = bo3_map.get(rid, (kind, 1))
        trial = (10 * row) if row <= 10 else (10 * (row - 10))
        mapname = BO3_MAP.get(mapno, "Blackwing Station")
        etype, val = HOLO_EFFECT.get(rid, ("custom", None))
        relics.append(dict(
            id=rid, name=name, map=mapname, points=int(pts), description=desc,
            unlock=dict(type="trial", ee_step="",
                        text="Finish the %s Easter egg, then in a CURSED match reach round %d (trial row %d)"
                             % (mapname, trial, row)),
            effect=dict(type=etype, value=val), icon="bw_holo_" + rid, owner="holocrons", enabled=True,
            video=dict(status="later", voice="owner",
                       note="script in BO3 docs\\relic_video_scripts.md" if mapno == 3 else "")))
    for rid, name, desc, et, v in (("broke", "Start Broke", "The match starts with no points", "start_no_points", 1),
                                   ("lowhp", "Glass Cannon", "75 max health", "max_health_cap", 75),
                                   ("slow", "Heavy Boots", "You move at 0.85x speed", "move_speed_mult", 0.85)):
        relics.append(dict(
            id="f7_" + rid, name=name, map="Any map", points=1, description=desc + " (+1x XP)",
            unlock=dict(type="free", text="Always available (F7 > RELICS)", ee_step=""),
            effect=dict(type=et, value=v), icon="", owner="modes", enabled=True,
            video=dict(status="later", voice="owner", note="dvar bw_relic_" + rid)))
    return {"version": 1,
            "note": "Relic Maker data (tools\\relic_maker.pyw). owner relic_maker = applied by zm_blackwing_relics.gsc "
                    "(dvar bw_rm_<id>); holocrons / modes = applied by their own GSC, listed for the catalog only.",
            "relics": relics}


def load():
    with open(RELICS_JSON, encoding="utf-8-sig") as fh:
        return json.load(fh)


def save(D):
    write(RELICS_JSON, json.dumps(D, indent=1, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------------------------------------ validate
def validate(D):
    """-> (errors, warnings)"""
    errs, warns = [], []
    if not isinstance(D, dict) or not isinstance(D.get("relics"), list):
        return ["relics.json has no 'relics' list"], warns
    imgs = image_names()
    steps = {s for s, _l in ee_steps()}
    seen = set()
    for i, r in enumerate(D["relics"]):
        tag = "relic %d (%s)" % (i + 1, r.get("id") or r.get("name") or "?")
        rid = r.get("id")
        if not isinstance(rid, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", rid):
            errs.append(tag + ": id must be 2-31 small letters / digits / _ and start with a letter")
        elif rid in seen:
            errs.append(tag + ": id used twice")
        seen.add(rid)
        for k in ("name", "map", "description"):
            v = r.get(k)
            if not isinstance(v, str) or not v.strip():
                errs.append(tag + ": %s is empty" % k)
            elif '"' in v or "\\" in v or "\n" in v:
                errs.append(tag + ": %s may not hold \" or \\ or a line break" % k)
        if r.get("points") not in (0, 1, 2, 3):
            errs.append(tag + ": points must be 0 (Blessing), 1 (Grim), 2 (Sinister) or 3 (Wicked)")
        if r.get("owner") not in OWNERS:
            errs.append(tag + ": owner must be one of " + ", ".join(OWNERS))
        u = r.get("unlock") or {}
        if u.get("type") not in UNLOCK_TYPES:
            errs.append(tag + ": unlock type must be one of " + ", ".join(UNLOCK_TYPES))
        if u.get("type") == "ee_step" and u.get("ee_step") and steps and u["ee_step"] not in steps:
            warns.append(tag + ": EE step '%s' is not in data\\ee" % u["ee_step"])
        e = r.get("effect") or {}
        spec = EFFECTS.get(e.get("type"))
        if not spec:
            errs.append(tag + ": unknown effect type %r" % e.get("type"))
        else:
            v = e.get("value")
            kind = spec["value"]
            if kind == "flag" and v != 1:
                errs.append(tag + ": %s takes value 1" % e["type"])
            elif kind == "mult" and not (isinstance(v, (int, float)) and 0.05 <= v <= 5 and v != 1):
                errs.append(tag + ": %s needs a multiplier 0.05..5 (not 1)" % e["type"])
            elif kind == "int" and not (isinstance(v, int) and spec["lo"] <= v <= spec["hi"]):
                errs.append(tag + ": %s needs a whole number %d..%d" % (e["type"], spec["lo"], spec["hi"]))
            elif kind == "pct" and not (isinstance(v, int) and 1 <= v <= 90):
                errs.append(tag + ": %s needs a percent 1..90" % e["type"])
            if r.get("owner") == "relic_maker" and r.get("enabled", True) and not spec["gsc"]:
                warns.append(tag + ": effect %s is preview only (no GSC hook yet)" % e["type"])
        icon = r.get("icon") or ""
        if icon and imgs and icon.lower() not in imgs:
            warns.append(tag + ": icon %s is not in mods\\blackwing_menu\\images" % icon)
    return errs, warns


def gsc_relics(D):
    return [r for r in D["relics"] if r.get("owner") == "relic_maker" and r.get("enabled", True)
            and EFFECTS.get((r.get("effect") or {}).get("type"), {}).get("gsc")]


def menu_relics(D):
    return [r for r in D["relics"] if r.get("owner") == "relic_maker" and r.get("enabled", True)]


# ------------------------------------------------------------------------------------------------ GSC
def gnum(v):
    """a GSC number literal that is never a bare 0 (GetZero)"""
    if isinstance(v, bool) or v is None:
        v = 1
    if isinstance(v, int) or (isinstance(v, float) and float(v).is_integer() and abs(v) >= 1):
        v = int(v)
        if v == 0:
            return 'int("0")'
        return str(v)
    s = ("%.4f" % float(v)).rstrip("0")
    if s.endswith("."):
        s += "0"
    return s


def gsc_text(D):
    rows = gsc_relics(D)
    block = ["    // ---- RELIC MAKER DATA (generated by tools\\relic_maker_core.py from data\\relics\\relics.json; %d relics)"
             % len(rows)]
    for r in rows:
        e = r["effect"]
        block.append('    bw_rm_add("%s", "%s", %s, %s);' % (r["id"], e["type"], gnum(e.get("value", 1)),
                                                             gnum(r.get("points", 1))))
    block.append("    // ---- END RELIC MAKER DATA")
    return GSC_TEMPLATE.replace("@@DATA@@", "\n".join(block)).replace("@@COUNT@@", str(len(rows)))


GSC_TEMPLATE = r'''#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\magicbox;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - RELIC MAKER effects (BO7 Kronos), 11-29, main pc helper RELIC MAKER.
// GENERATED by tools\relic_maker_core.py from data\relics\relics.json (edit there with tools\relic_maker.pyw, then
// "Write to mod"). Our own code; the hooks are the ones zm_blackwing_parity_holocrons.gsc already proved.
// A relic is EQUIPPED when dvar bw_rm_<id> is 1 (the RELIC MAKER rows in BO7 Settings, lua blackwing_relicmaker_post.lua).
// OFF BY DEFAULT. SWITCH (first that applies): dvar bw_relics "1" on / "0" off, else the store file
//   cod25\kronos\blackwing_relics\settings.json values.run = 1 (py -3 tools\relic_maker_core.py on|off|status).
// bw_enabled 0 = off too. The 39 Cursed Holocrons stay in zm_blackwing_parity_holocrons.gsc (never here).
// Effects (type, value): zombie_damage_mult x | headshot_only | melee_no_damage | explosive_damage_mult x |
//   points_mult x (less: paid at the next round start, more: added at once) | start_no_points | bonus_start_points n |
//   max_health_cap n | player_damage_mult x (measured from health drops every 0.05 s) | zombies_sprint | no_powerups |
//   no_jump | no_mystery_box | extra_ammo_per_shot n | round_points_tax % | max_ammo_each_round | free_perk_at_start |
//   still_health_drain n. Several relics stack (multipliers multiply, caps take the lowest, n values add).
// Debug dvars: bw_rm_gsc "loaded", bw_rm_status "<on|off> <n> equipped <p> pts", bw_rm_dbg = last step.
// KRONOS RULES: no literal 0 (level.bw_rmz = int("0")), no array literals, state on level / entity fields only,
// index loops, no calls into another mod file.

autoexec bw_rm_init()
{
    level thread bw_rm_main();
}

bw_rm_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;
    if (!utility::iszm())
    {
        return;
    }
    level.bw_rmz = int("0");
    level.bw_rm_ids = [];
    level.bw_rm_type = [];
    level.bw_rm_val = [];
    level.bw_rm_pts = [];
    level.bw_rm_round = level.bw_rmz;
    level.bw_rm_first = undefined;
    level.bw_rm_box_done = undefined;
    level.bw_rm_last_status = "";
@@DATA@@
    level.bw_rm_file_on = level.bw_rmz;
    level.bw_rm_fs = nengine_store_load("blackwing_relics", "settings");
    if (isdefined(level.bw_rm_fs) && level.bw_rm_fs)
    {
        level.bw_rm_fv = nengine_store_get("blackwing_relics", "run");
        if (isdefined(level.bw_rm_fv) && ("" + level.bw_rm_fv) == "1")
        {
            level.bw_rm_file_on = 1;
        }
    }
    bw_rm_refresh();
    setdvar("bw_rm_gsc", "loaded");
    setdvar("bw_rm_dbg", "main: @@COUNT@@ relics, switch file " + level.bw_rm_file_on);
    level zombie_utils::register_zombie_agent_damage_callback(&bw_rm_on_damage);
    level callback::add("currency_add", &bw_rm_on_currency);
    level callback::add(#"player_spawned", &bw_rm_player_spawned);
    level thread bw_rm_drop_watch();
    level thread bw_rm_level_loop();
}

bw_rm_add(id, type, value, pts)
{
    level.bw_rm_ids[level.bw_rm_ids.size] = id;
    level.bw_rm_type[level.bw_rm_type.size] = type;
    level.bw_rm_val[level.bw_rm_val.size] = value;
    level.bw_rm_pts[level.bw_rm_pts.size] = pts;
}

bw_rm_wanted()
{
    if (getdvarint("bw_enabled", 1) < 1)
    {
        return level.bw_rmz;
    }
    level.bw_rm_dv = getdvar("bw_relics");
    if (!isdefined(level.bw_rm_dv))
    {
        level.bw_rm_dv = "";
    }
    if (level.bw_rm_dv == "1")
    {
        return 1;
    }
    if (level.bw_rm_dv == "0")
    {
        return level.bw_rmz;
    }
    return level.bw_rm_file_on;
}

// ---------------------------------------------------------------- equipped relics -> level totals (every 0.5 s)
bw_rm_refresh()
{
    level.bw_rm_live = bw_rm_wanted() >= 1;
    level.bw_rm_n = level.bw_rmz;
    level.bw_rm_p = level.bw_rmz;
    level.bw_rm_zd = 1.0;
    level.bw_rm_ex = 1.0;
    level.bw_rm_pm = 1.0;
    level.bw_rm_pd = 1.0;
    level.bw_rm_hs = level.bw_rmz;
    level.bw_rm_mel = level.bw_rmz;
    level.bw_rm_broke = level.bw_rmz;
    level.bw_rm_bonus = level.bw_rmz;
    level.bw_rm_cap = level.bw_rmz;
    level.bw_rm_spr = level.bw_rmz;
    level.bw_rm_nopu = level.bw_rmz;
    level.bw_rm_nojump = level.bw_rmz;
    level.bw_rm_nobox = level.bw_rmz;
    level.bw_rm_ammo = level.bw_rmz;
    level.bw_rm_tax = level.bw_rmz;
    level.bw_rm_maxammo = level.bw_rmz;
    level.bw_rm_freeperk = level.bw_rmz;
    level.bw_rm_drain = level.bw_rmz;
    if (level.bw_rm_live)
    {
        for (level.bw_rm_i = level.bw_rmz; level.bw_rm_i < level.bw_rm_ids.size; level.bw_rm_i++)
        {
            if (getdvarint("bw_rm_" + level.bw_rm_ids[level.bw_rm_i], level.bw_rmz) < 1)
            {
                continue;
            }
            level.bw_rm_n = level.bw_rm_n + 1;
            level.bw_rm_p = level.bw_rm_p + level.bw_rm_pts[level.bw_rm_i];
            level.bw_rm_t = level.bw_rm_type[level.bw_rm_i];
            level.bw_rm_v = level.bw_rm_val[level.bw_rm_i];
            if (level.bw_rm_t == "zombie_damage_mult")
            {
                level.bw_rm_zd = level.bw_rm_zd * level.bw_rm_v;
            }
            else if (level.bw_rm_t == "explosive_damage_mult")
            {
                level.bw_rm_ex = level.bw_rm_ex * level.bw_rm_v;
            }
            else if (level.bw_rm_t == "points_mult")
            {
                level.bw_rm_pm = level.bw_rm_pm * level.bw_rm_v;
            }
            else if (level.bw_rm_t == "player_damage_mult")
            {
                level.bw_rm_pd = level.bw_rm_pd * level.bw_rm_v;
            }
            else if (level.bw_rm_t == "headshot_only")
            {
                level.bw_rm_hs = 1;
            }
            else if (level.bw_rm_t == "melee_no_damage")
            {
                level.bw_rm_mel = 1;
            }
            else if (level.bw_rm_t == "start_no_points")
            {
                level.bw_rm_broke = 1;
            }
            else if (level.bw_rm_t == "bonus_start_points")
            {
                level.bw_rm_bonus = level.bw_rm_bonus + level.bw_rm_v;
            }
            else if (level.bw_rm_t == "max_health_cap")
            {
                if (level.bw_rm_cap < 1 || level.bw_rm_v < level.bw_rm_cap)
                {
                    level.bw_rm_cap = level.bw_rm_v;
                }
            }
            else if (level.bw_rm_t == "zombies_sprint")
            {
                level.bw_rm_spr = 1;
            }
            else if (level.bw_rm_t == "no_powerups")
            {
                level.bw_rm_nopu = 1;
            }
            else if (level.bw_rm_t == "no_jump")
            {
                level.bw_rm_nojump = 1;
            }
            else if (level.bw_rm_t == "no_mystery_box")
            {
                level.bw_rm_nobox = 1;
            }
            else if (level.bw_rm_t == "extra_ammo_per_shot")
            {
                level.bw_rm_ammo = level.bw_rm_ammo + level.bw_rm_v;
            }
            else if (level.bw_rm_t == "round_points_tax")
            {
                level.bw_rm_tax = level.bw_rm_tax + level.bw_rm_v;
            }
            else if (level.bw_rm_t == "max_ammo_each_round")
            {
                level.bw_rm_maxammo = 1;
            }
            else if (level.bw_rm_t == "free_perk_at_start")
            {
                level.bw_rm_freeperk = 1;
            }
            else if (level.bw_rm_t == "still_health_drain")
            {
                level.bw_rm_drain = level.bw_rm_drain + level.bw_rm_v;
            }
        }
    }
    if (level.bw_rm_tax > 90)
    {
        level.bw_rm_tax = 90;
    }
    level.bw_rm_status = (level.bw_rm_live ? "on " : "off ") + level.bw_rm_n + " equipped " + level.bw_rm_p + " pts";
    if (level.bw_rm_status != level.bw_rm_last_status)
    {
        level.bw_rm_last_status = level.bw_rm_status;
        setdvar("bw_rm_status", level.bw_rm_status);
    }
}

// ---------------------------------------------------------------- level loop: refresh, rounds, players, zombie speed
bw_rm_level_loop()
{
    for (;;)
    {
        wait 0.5;
        bw_rm_refresh();
        if (isdefined(level.players))
        {
            for (level.bw_rm_pi = level.bw_rmz; level.bw_rm_pi < level.players.size; level.bw_rm_pi++)
            {
                level.bw_rm_pp = level.players[level.bw_rm_pi];
                if (isdefined(level.bw_rm_pp) && isplayer(level.bw_rm_pp) && !isdefined(level.bw_rm_pp.bw_rm_running))
                {
                    level.bw_rm_pp.bw_rm_running = 1;
                    level.bw_rm_pp thread bw_rm_player_loop();
                    level.bw_rm_pp thread bw_rm_fire_watch();
                }
            }
        }
        level.bw_rm_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_rm_rn) && level.bw_rm_rn >= 1 && level.bw_rm_rn != level.bw_rm_round)
        {
            level.bw_rm_round = level.bw_rm_rn;
            level bw_rm_round_start();
        }
        level bw_rm_speed();
    }
}

bw_rm_speed()
{
    level.bw_rm_zl = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bw_rm_zl))
    {
        return;
    }
    for (level.bw_rm_zi = level.bw_rmz; level.bw_rm_zi < level.bw_rm_zl.size; level.bw_rm_zi++)
    {
        level.bw_rm_z = level.bw_rm_zl[level.bw_rm_zi];
        if (!isdefined(level.bw_rm_z) || !isalive(level.bw_rm_z) || !(level.bw_rm_z.aicategory === "normal"))
        {
            continue;
        }
        if (level.bw_rm_spr >= 1)
        {
            if (!isdefined(level.bw_rm_z.bw_rm_spd))
            {
                level.bw_rm_z.bw_rm_spd = 1;
                level.bw_rm_z zombie_utils::function_a8ce00e0448cb6f0("sprint", "bw_rm_speed", 190);
            }
        }
        else if (isdefined(level.bw_rm_z.bw_rm_spd))
        {
            level.bw_rm_z.bw_rm_spd = undefined;
            level.bw_rm_z zombie_utils::function_a8ce00e0448cb6f0(undefined, "bw_rm_speed");
        }
    }
}

// no_powerups: every dropped power-up is removed while it is equipped
bw_rm_drop_watch()
{
    for (;;)
    {
        level waittill(#"powerup_dropped", e_pu);
        level.bw_rm_dp = e_pu;
        if (level.bw_rm_live && level.bw_rm_nopu >= 1 && isdefined(level.bw_rm_dp))
        {
            level.bw_rm_dp delete();
            setdvar("bw_rm_dbg", "power-up removed (no_powerups)");
        }
    }
}

// ---------------------------------------------------------------- each new round
bw_rm_round_start()
{
    level.bw_rm_firstround = !isdefined(level.bw_rm_first);
    level.bw_rm_first = 1;
    setdvar("bw_rm_dbg", "round " + level.bw_rm_round + " " + level.bw_rm_status);
    if (!level.bw_rm_live)
    {
        return;
    }
    if (level.bw_rm_nobox >= 1 && !isdefined(level.bw_rm_box_done) && isdefined(level.a_s_magicboxes))
    {
        level.bw_rm_box_done = 1;
        for (level.bw_rm_bi = level.bw_rmz; level.bw_rm_bi < level.a_s_magicboxes.size; level.bw_rm_bi++)
        {
            level.bw_rm_bs = level.a_s_magicboxes[level.bw_rm_bi];
            if (isdefined(level.bw_rm_bs))
            {
                level.bw_rm_bs magicbox::hide_magicbox(1);
            }
        }
    }
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_rm_ri = level.bw_rmz; level.bw_rm_ri < level.players.size; level.bw_rm_ri++)
    {
        level.bw_rm_rp = level.players[level.bw_rm_ri];
        if (isdefined(level.bw_rm_rp) && isplayer(level.bw_rm_rp))
        {
            level.bw_rm_rp bw_rm_player_round();
        }
    }
}

// self = player, at a round start
bw_rm_player_round()
{
    self.bw_rm_have = self currency::get_currency_amount(#"essence");
    if (!isdefined(self.bw_rm_have))
    {
        return;
    }
    if (level.bw_rm_broke >= 1 && level.bw_rm_firstround && !isdefined(self.bw_rm_isbroke))
    {
        self.bw_rm_isbroke = 1;
        self currency::set_currency_amount(#"essence", level.bw_rmz);
        self.bw_rm_have = level.bw_rmz;
        self iprintln("RELICS: you start with no Essence");
    }
    if (level.bw_rm_bonus >= 1 && !isdefined(self.bw_rm_gotbonus))
    {
        self.bw_rm_gotbonus = 1;
        self currency::add_currency_amount(#"essence", int(level.bw_rm_bonus), #"bw_rm_bonus");
        self.bw_rm_have = self.bw_rm_have + int(level.bw_rm_bonus);
        self iprintln("RELICS: +" + int(level.bw_rm_bonus) + " Essence");
    }
    self.bw_rm_pay = level.bw_rmz;
    if (isdefined(self.bw_rm_debt) && self.bw_rm_debt >= 1)
    {
        self.bw_rm_pay = int(self.bw_rm_debt);
    }
    self.bw_rm_debt = level.bw_rmz;
    if (level.bw_rm_tax >= 1)
    {
        self.bw_rm_pay = self.bw_rm_pay + int((self.bw_rm_have - self.bw_rm_pay) * level.bw_rm_tax / 100);
    }
    if (self.bw_rm_pay > self.bw_rm_have)
    {
        self.bw_rm_pay = self.bw_rm_have;
    }
    if (self.bw_rm_pay >= 1)
    {
        self currency::sub_currency_amount(#"essence", self.bw_rm_pay);
        self iprintln("RELICS: -" + self.bw_rm_pay + " Essence");
    }
    if (level.bw_rm_maxammo >= 1 && isalive(self))
    {
        self.bw_rm_wl = self getweaponslistprimaries();
        if (isdefined(self.bw_rm_wl))
        {
            for (self.bw_rm_wi = level.bw_rmz; self.bw_rm_wi < self.bw_rm_wl.size; self.bw_rm_wi++)
            {
                self givemaxammo(self.bw_rm_wl[self.bw_rm_wi]);
            }
        }
    }
    if (level.bw_rm_freeperk >= 1 && !isdefined(self.bw_rm_gotperk) && isalive(self))
    {
        self.bw_rm_gotperk = 1;
        self zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
        self iprintln("RELICS: a free perk");
    }
}

// ---------------------------------------------------------------- damage to zombies (self = zombie)
bw_rm_on_damage(dmg_struct)
{
    self.bw_rm_ds = dmg_struct;
    if (!isdefined(self.bw_rm_ds) || !isdefined(self.bw_rm_ds.idamage))
    {
        return -1;
    }
    if (!level.bw_rm_live)
    {
        return self.bw_rm_ds.idamage;
    }
    self.bw_rm_atk = self.bw_rm_ds.eattacker;
    if (isdefined(self.bw_rm_atk) && !isplayer(self.bw_rm_atk) && isdefined(self.bw_rm_atk.owner) && isplayer(self.bw_rm_atk.owner))
    {
        self.bw_rm_atk = self.bw_rm_atk.owner;
    }
    if (!isdefined(self.bw_rm_atk) || !isplayer(self.bw_rm_atk))
    {
        return self.bw_rm_ds.idamage;
    }
    self.bw_rm_mod = self.bw_rm_ds.smeansofdeath;
    if (!isdefined(self.bw_rm_mod))
    {
        self.bw_rm_mod = "MOD_UNKNOWN";
    }
    if (level.bw_rm_mel >= 1 && self.bw_rm_mod == "MOD_MELEE")
    {
        return level.bw_rmz;
    }
    if (level.bw_rm_hs >= 1 && self.bw_rm_mod != "MOD_MELEE" && utility::isbulletdamage(self.bw_rm_mod))
    {
        self.bw_rm_loc = self.bw_rm_ds.shitloc;
        if (!isdefined(self.bw_rm_loc) || !(self.bw_rm_loc == "head" || self.bw_rm_loc == "helmet" || self.bw_rm_loc == "neck"))
        {
            return level.bw_rmz;
        }
    }
    self.bw_rm_m = level.bw_rm_zd;
    if (level.bw_rm_ex != 1.0 && (self.bw_rm_mod == "MOD_BURNED" || self.bw_rm_mod == "MOD_GRENADE" || self.bw_rm_mod == "MOD_GRENADE_SPLASH" || self.bw_rm_mod == "MOD_EXPLOSIVE" || self.bw_rm_mod == "MOD_PROJECTILE_SPLASH" || self.bw_rm_mod == "MOD_FIRE"))
    {
        self.bw_rm_m = self.bw_rm_m * level.bw_rm_ex;
    }
    if (self.bw_rm_m == 1.0)
    {
        return self.bw_rm_ds.idamage;
    }
    self.bw_rm_out = int(self.bw_rm_ds.idamage * self.bw_rm_m);
    if (self.bw_rm_out < 1)
    {
        self.bw_rm_out = 1;
    }
    return self.bw_rm_out;
}

// ---------------------------------------------------------------- Essence earned (self = player)
bw_rm_on_currency(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1 || !level.bw_rm_live || level.bw_rm_pm == 1.0)
    {
        return;
    }
    if (isdefined(params.reason) && (params.reason == #"bw_rm_bonus" || params.reason == #"bw_ph_bonus" || params.reason == #"bw_pm_bonus"))
    {
        return;
    }
    if (level.bw_rm_pm < 1.0)
    {
        if (!isdefined(self.bw_rm_debt))
        {
            self.bw_rm_debt = level.bw_rmz;
        }
        self.bw_rm_debt = self.bw_rm_debt + params.amount * (1.0 - level.bw_rm_pm);
        return;
    }
    if (!isdefined(self.bw_rm_extra))
    {
        self.bw_rm_extra = level.bw_rmz;
    }
    self.bw_rm_extra = self.bw_rm_extra + params.amount * (level.bw_rm_pm - 1.0);
    if (self.bw_rm_extra >= 1)
    {
        self.bw_rm_give = int(self.bw_rm_extra);
        self.bw_rm_extra = self.bw_rm_extra - self.bw_rm_give;
        self currency::add_currency_amount(#"essence", self.bw_rm_give, #"bw_rm_bonus");
    }
}

// ---------------------------------------------------------------- players
bw_rm_player_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_rm_running))
    {
        return;
    }
    self.bw_rm_running = 1;
    self thread bw_rm_player_loop();
    self thread bw_rm_fire_watch();
}

// extra_ammo_per_shot: every shot costs n more bullets
bw_rm_fire_watch()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill(#"weapon_fired");
        if (!level.bw_rm_live || level.bw_rm_ammo < 1)
        {
            continue;
        }
        self.bw_rm_fw = self getcurrentweapon();
        if (!isdefined(self.bw_rm_fw))
        {
            continue;
        }
        self.bw_rm_fc = self getweaponammoclip(self.bw_rm_fw);
        if (isdefined(self.bw_rm_fc) && self.bw_rm_fc >= 1)
        {
            self.bw_rm_fc = self.bw_rm_fc - int(level.bw_rm_ammo);
            if (self.bw_rm_fc < 1)
            {
                self.bw_rm_fc = level.bw_rmz;
            }
            self setweaponammoclip(self.bw_rm_fw, self.bw_rm_fc);
        }
    }
}

bw_rm_player_loop()
{
    self endon(#"disconnect");
    self.bw_rm_tick = level.bw_rmz;
    self.bw_rm_lh = undefined;
    self.bw_rm_still_at = gettime();
    self.bw_rm_fpos = self.origin;
    self.bw_rm_jmp = undefined;
    for (;;)
    {
        wait 0.05;
        self.bw_rm_tick = self.bw_rm_tick + 1;
        if (self.bw_rm_tick >= 10)
        {
            self.bw_rm_tick = level.bw_rmz;
        }
        // no_jump (Force Jump wins)
        if (level.bw_rm_live && level.bw_rm_nojump >= 1 && getdvarint("bw_force_jump", level.bw_rmz) < 1)
        {
            if (!isdefined(self.bw_rm_jmp))
            {
                self.bw_rm_jmp = 1;
                self setjumpheightscale(0.1);
            }
        }
        else if (isdefined(self.bw_rm_jmp))
        {
            self.bw_rm_jmp = undefined;
            if (getdvarint("bw_force_jump", level.bw_rmz) < 1)
            {
                self setjumpheightscale(1.0);
            }
        }
        if (!level.bw_rm_live || !isalive(self) || !isdefined(self.health) || istrue(self.inlaststand) || getdvarint("bw_godmode", level.bw_rmz) >= 1)
        {
            self.bw_rm_lh = undefined;
            continue;
        }
        // player_damage_mult: a health drop since the last look is a hit; add (or give back) the difference
        if (isdefined(self.bw_rm_lh) && level.bw_rm_pd != 1.0 && self.health < self.bw_rm_lh)
        {
            self.bw_rm_hit = self.bw_rm_lh - self.health;
            if (level.bw_rm_pd > 1.0)
            {
                self.bw_rm_nh = self.health - int(self.bw_rm_hit * (level.bw_rm_pd - 1.0));
                if (self.bw_rm_nh < 1)
                {
                    self.bw_rm_nh = 1;
                }
            }
            else
            {
                self.bw_rm_nh = self.health + int(self.bw_rm_hit * (1.0 - level.bw_rm_pd));
                if (isdefined(self.maxhealth) && self.bw_rm_nh > self.maxhealth)
                {
                    self.bw_rm_nh = self.maxhealth;
                }
            }
            self.health = self.bw_rm_nh;
        }
        // max_health_cap
        if (level.bw_rm_cap >= 1 && self.health > level.bw_rm_cap)
        {
            self.health = int(level.bw_rm_cap);
        }
        // still_health_drain: after 2 s standing still, n health every half second (never below 10)
        if (level.bw_rm_drain >= 1)
        {
            if (distance(self.origin, self.bw_rm_fpos) > 12)
            {
                self.bw_rm_fpos = self.origin;
                self.bw_rm_still_at = gettime();
            }
            else if (gettime() - self.bw_rm_still_at > 2000 && self.bw_rm_tick == 1 && self.health > 10)
            {
                self.health = self.health - int(level.bw_rm_drain);
                if (self.health < 10)
                {
                    self.health = 10;
                }
            }
        }
        self.bw_rm_lh = self.health;
    }
}
'''


# ------------------------------------------------------------------------------------------------ Lua (picker rows)
def lstr(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def effect_text(r):
    e = r.get("effect") or {}
    spec = EFFECTS.get(e.get("type"), {})
    v = e.get("value")
    lab = spec.get("label", e.get("type", ""))
    if spec.get("value") in ("mult", "int", "pct"):
        lab = lab.replace(" x", " x%s" % v).replace(" n%", " %s%%" % v).replace(" n ", " %s " % v)
        if " x" not in lab and str(v) not in lab:
            lab += " (%s)" % v
    return lab


def lua_text(D):
    rows = menu_relics(D)
    maps = []
    by_map = {}
    for r in rows:
        if r["map"] not in by_map:
            by_map[r["map"]] = []
            maps.append(r["map"])
        by_map[r["map"]].append(r)
    out = [
        "-- Blackwing Station: RELIC MAKER picker rows (BO7 Kronos), GENERATED by tools\\relic_maker_core.py from",
        "-- data\\relics\\relics.json - do not edit here. %d relics in %d map sections." % (len(rows), len(maps)),
        "-- Publishes BLACKWING_RELICMAKER.sections for BO7 Settings (blackwing_native_pages_post.lua sharedRows, the same",
        "-- { name, dvar, desc, opts } shape as BLACKWING_QOL.rows). Each row sets dvar bw_rm_<id> 1 = equipped; the first row",
        "-- is the master switch bw_relics. scripts\\zm_blackwing_relics.gsc applies the effects.",
        "-- OFF unless switched: this file is only in mods\\blackwing_menu\\lua while tools\\relic_maker_core.py on is set.",
        "-- Locals only; BLACKWING_RELICMAKER is this file's own shared table (rawset).",
        "do",
        "  local G = _G",
        "  local OFF_ON = { { \"Off\", \"0\" }, { \"Equipped\", \"1\" } }",
        "  local R = { version = \"1.0\", count = %d, sections = {} }" % len(rows),
        "  local function sec(id, name, rows) R.sections[#R.sections + 1] = { id = id, name = name, rows = rows } end",
        "  local function relic(id, name, tier, desc)",
        "    return { name = name .. \" (\" .. tier .. \")\", dvar = \"bw_rm_\" .. id, desc = desc, opts = OFF_ON }",
        "  end",
        "  sec(\"bw_relicmaker\", \"BLACKWING STATION: RELIC MAKER\", {",
        "    { name = \"Relic Maker Relics\", dvar = \"bw_relics\", desc = \"Master switch: the equipped relics below only work"
        " while this is On.\",",
        "      opts = { { \"Off\", \"0\" }, { \"On\", \"1\" } } },",
        "  })",
    ]
    for mi, mname in enumerate(maps):
        out.append("  sec(%s, %s, {" % (lstr("bw_relicmaker_" + (slug(mname) or str(mi + 1))),
                                       lstr("BLACKWING STATION: RELICS - " + mname.upper())))
        for r in by_map[mname]:
            tier = TIERS.get(r.get("points"), "Grim") + (" +%d" % r["points"] if r.get("points") else "")
            desc = "%s. Unlock: %s." % (r["description"].rstrip("."), (r.get("unlock") or {}).get("text", "free").rstrip("."))
            if not EFFECTS.get(r["effect"]["type"], {}).get("gsc"):
                desc += " (preview: no effect yet)"
            out.append("    relic(%s, %s, %s, %s)," % (lstr(r["id"]), lstr(r["name"]), lstr(tier), lstr(desc)))
        out.append("  })")
    out += [
        "  local items = {}",
        "  for _, s in ipairs(R.sections) do for _, row in ipairs(s.rows) do items[#items + 1] = row end end",
        "  R.rows = nil",
        "  R.items = items",
        "  rawset(G, \"%s\", R)" % SHARED_GLOBAL,
        "end",
        "",
    ]
    return "\n".join(out)


def lua_runtime():
    from lupa import lua51
    return lua51.LuaRuntime(unpack_returned_tuples=True)


def lua_proof(text, n_relics):
    """run the Lua in lupa like the game would: -> (ok, detail). Checks: compiles, makes ONLY BLACKWING_RELICMAKER,
    every row is a valid sharedRows row, the relic rows = n_relics, every dvar is bw_rm_<id> or bw_relics"""
    L = lua_runtime()
    fn = L.eval("""function(s)
      local before = {}
      for k in pairs(_G) do before[k] = true end
      local f, e = loadstring(s, 'relicmaker')
      if not f then return 'compile: ' .. tostring(e) end
      local ok, e2 = pcall(f)
      if not ok then return 'run: ' .. tostring(e2) end
      local extra = {}
      for k in pairs(_G) do if not before[k] and k ~= 'BLACKWING_RELICMAKER' then extra[#extra + 1] = tostring(k) end end
      if #extra > 0 then return 'new globals: ' .. table.concat(extra, ',') end
      local R = rawget(_G, 'BLACKWING_RELICMAKER')
      if type(R) ~= 'table' or type(R.sections) ~= 'table' then return 'no sections' end
      local n, secs = 0, 0
      for _, s in ipairs(R.sections) do
        secs = secs + 1
        if type(s.id) ~= 'string' or type(s.name) ~= 'string' or type(s.rows) ~= 'table' then return 'bad section' end
        if s.name:find('BLACKWING STATION', 1, true) ~= 1 then return 'section name ' .. s.name end
        for _, row in ipairs(s.rows) do
          if type(row.dvar) ~= 'string' or type(row.opts) ~= 'table' or #row.opts < 2 or type(row.name) ~= 'string' then
            return 'bad row in ' .. s.id
          end
          if row.dvar:find('bw_rm_', 1, true) == 1 then n = n + 1 elseif row.dvar ~= 'bw_relics' then return 'dvar ' .. row.dvar end
        end
      end
      return 'ok ' .. n .. ' ' .. secs
    end""")
    res = str(fn(text))
    if not res.startswith("ok "):
        return False, res
    _ok, n, secs = res.split()
    return int(n) == n_relics, "%s relic rows in %s sections (want %d), only BLACKWING_RELICMAKER is new" % (n, secs, n_relics)


def lua_compiles(path):
    L = lua_runtime()
    e = L.eval("function(s) local f, e = loadstring(s, 'f'); if not f then return e end; return nil end")(read(path))
    return e is None, "" if e is None else str(e)


# ------------------------------------------------------------------------------------------------ build / write
def compile_gsc(path, outdir):
    """-> (ok|None, detail). None = acts.exe missing"""
    acts = ACTS if ACTS and os.path.isfile(ACTS) else None
    if not acts:
        return None, getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
    base = os.path.join(outdir, "compiled", "zm_blackwing_relics")
    os.makedirs(os.path.dirname(base), exist_ok=True)
    code, txt = run([acts, "-t", "gscc", "-g", "bo7_19", "-p", "pc", "-o", base, path], cwd=os.path.dirname(acts))
    if code != 0 or not os.path.isfile(base + ".gscc"):
        return False, "compile failed: " + txt.strip()[-600:]
    asm = base + "_asm"
    run([acts, "-t", "gscd", "-a", "-o", asm, base + ".gscc"], cwd=os.path.dirname(acts))
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    if files == 0:
        return False, "gscd gave no disassembly"
    if zero:
        return False, "GetZero = %d (a literal 0 in the GSC)" % zero
    return True, "%d bytes, GetZero = 0" % os.path.getsize(base + ".gscc")


def build(D, apply=False, say=print):
    """validate, stage GSC + Lua, lupa + acts checks; apply=True (all passed): back up + write the GSC into the mod and
    the Lua into data\\relics\\build (and into the mod lua folder too while the switch is ON)."""
    D = copy.deepcopy(D)
    R = {"ok": False, "steps": [], "backup": None, "changed": [], "warnings": []}

    def step(ok, name, detail=""):
        R["steps"].append((bool(ok), name, detail))
        say(("PASS  " if ok else "FAIL  ") + name + ("  - " + detail if detail else ""))
        return ok

    errs, warns = validate(D)
    R["warnings"] = warns
    for w in warns[:12]:
        say("note  " + w)
    if len(warns) > 12:
        say("note  ... %d more notes" % (len(warns) - 12))
    if not step(not errs, "relics.json is valid", "; ".join(errs[:6])):
        return R
    gtext, ltext = gsc_text(D), lua_text(D)
    st = tempfile.mkdtemp(prefix="bw_relicmaker_")
    p_gsc = os.path.join(st, "scripts", "zm_blackwing_relics.gsc")
    p_lua = os.path.join(st, "lua", LUA_NAME)
    write(p_gsc, gtext)
    write(p_lua, ltext)
    n_gsc = len(gsc_relics(D))
    step(len(re.findall(r'^    bw_rm_add\("', gtext, re.M)) == n_gsc and "@@" not in gtext,
         "GSC data block: %d relics with a real effect" % n_gsc)
    try:
        ok, det = lua_proof(ltext, len(menu_relics(D)))
        step(ok, "picker Lua runs in lupa (Lua 5.1)", det)
    except Exception as e:  # noqa: BLE001
        step(False, "picker Lua runs in lupa", str(e)[:300])
    ok, det = compile_gsc(p_gsc, st)
    if ok is None:
        say("SKIP  GSC compile - " + det)
        R["warnings"].append(det)
    else:
        step(ok, "GSC compiles (acts gscc -g bo7_19 -p pc) with no literal zero", det)
    R["ok"] = all(s[0] for s in R["steps"])
    R["stage"] = st
    if not apply or not R["ok"]:
        return R
    todo = [(GSC, gtext), (LUA_BUILD, ltext)]
    if os.path.isfile(LUA_LIVE):
        todo.append((LUA_LIVE, ltext))
    todo = [(p, t) for p, t in todo if not os.path.isfile(p) or read(p) != t]
    old = [p for p, _t in todo if os.path.isfile(p)]
    if old:
        R["backup"] = backup(old, "write")
    for p, t in todo:
        write(p, t)
        R["changed"].append(p)
    bad = [p for p, t in todo if read(p) != t]
    step(not bad, "written", ("%d files changed" % len(R["changed"])) if not bad else "not equal: " + ", ".join(bad))
    R["ok"] = not bad
    return R


def backup(paths, why):
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    bdir = os.path.join(BACKUP_ROOT, stamp + "_relicmaker")
    k = 2
    while os.path.exists(bdir):
        bdir = os.path.join(BACKUP_ROOT, "%s_relicmaker_%d" % (stamp, k))
        k += 1
    os.makedirs(bdir)
    man = []
    for p in paths:
        rel = re.sub(r"[:\\/]+", "_", p)
        shutil.copy2(p, os.path.join(bdir, rel))
        man.append({"file": p, "backup": rel})
    with open(os.path.join(bdir, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("Blackwing Relic Maker backup %s (%s). To undo: copy each backup over 'file'.\n" % (stamp, why))
        fh.write(json.dumps(man, indent=1))
    return bdir


# ------------------------------------------------------------------------------------------------ switch
def switch_state():
    return {"store": os.path.isfile(STORE), "lua_live": os.path.isfile(LUA_LIVE), "gsc": os.path.isfile(GSC),
            "lua_built": os.path.isfile(LUA_BUILD)}


def switch(on):
    """ON: store file run=1 + the picker Lua into mods\\...\\lua. OFF: both removed (Lua backed up first)."""
    msgs = []
    if on:
        if not os.path.isfile(GSC) or not os.path.isfile(LUA_BUILD):
            return False, "Write to mod first (the GSC or the built Lua is missing)."
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1}, "version": 1}, fh, indent=4)
            fh.write("\n")
        if not os.path.isfile(LUA_LIVE) or read(LUA_LIVE) != read(LUA_BUILD):
            if os.path.isfile(LUA_LIVE):
                backup([LUA_LIVE], "switch on")
            shutil.copy2(LUA_BUILD, LUA_LIVE)
        msgs.append("Relic Maker ON for the next match load: store file written, picker rows copied into the mod.")
    else:
        if os.path.isfile(LUA_LIVE):
            backup([LUA_LIVE], "switch off")
            os.remove(LUA_LIVE)
        if os.path.isfile(STORE):
            os.remove(STORE)
        try:
            os.rmdir(STORE_DIR)
        except OSError:
            pass
        msgs.append("Relic Maker OFF: store file and picker rows removed (the GSC stays, doing nothing).")
    return True, " ".join(msgs)


def status_text():
    s = switch_state()
    lines = ["switch      : %s" % ("ON" if s["store"] else "OFF") + "  (store file %s)" % STORE,
             "picker Lua  : %s" % ("in the mod" if s["lua_live"] else "not in the mod (data\\relics\\build only)"),
             "GSC         : %s" % ("in the mod" if s["gsc"] else "MISSING - press Write to mod"),
             "dvar        : bw_relics 1 / 0 in the game wins over the file (BO7 Settings, RELIC MAKER row)"]
    try:
        with open(LOG, encoding="utf-8", errors="replace") as fh:
            got = [ln.rstrip() for ln in fh if "relicmaker" in ln.lower() or "bw_rm_" in ln]
        if got:
            lines.append("log         : " + got[-1][:200])
    except OSError:
        pass
    return "\n".join(lines)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "--seed":
        if os.path.isfile(RELICS_JSON) and "--force" not in argv:
            print("relics.json already there (use --force to remake it): " + RELICS_JSON)
            return 1
        if os.path.isfile(RELICS_JSON):
            print("backup: " + backup([RELICS_JSON], "seed --force"))
        D = seed()
        save(D)
        print("wrote %s: %d relics" % (RELICS_JSON, len(D["relics"])))
        return 0
    if cmd in ("--check", "--write"):
        R = build(load(), apply=(cmd == "--write"))
        print("RESULT: " + ("OK" if R["ok"] else "FAILED") + (("  backup " + R["backup"]) if R.get("backup") else ""))
        return 0 if R["ok"] else 1
    if cmd in ("on", "off"):
        ok, msg = switch(cmd == "on")
        print(msg)
        print(status_text())
        return 0 if ok else 1
    if cmd == "status":
        print(status_text())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
