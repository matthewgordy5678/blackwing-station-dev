"""Blackwing Mode Maker: data, checks and WRITE TO MOD (main pc helper MODE MAKER, 11-29). No window here.
The window is tools\\mode_maker.pyw. Run the checks with a Python that has lupa (py -3.12, or
the Python 3.12 set in Settings > Paths).

    py -3.12 mode_build.py extract [--force]          data\\modes\\modes.json from the installed Lua (first run only)
    py -3.12 mode_build.py check  [--data <file>]     checks of the mode data only (no files written)
    py -3.12 mode_build.py build --stage <dir> [--data <file>]           CHECK: stage every file, run every check
    py -3.12 mode_build.py build --stage <dir> [--data <file>] --apply   WRITE TO MOD: the same, then (only when all
                                                       checks pass) back up, copy, rebuild the Drive zip
SOURCE OF TRUTH: data\\modes\\modes.json. It writes:
  1 lua\\blackwing_native_modes_post.lua: only the block between "-- MODE MAKER BEGIN" and "-- MODE MAKER END"
    (MODES / MODE_TEMPLATE / PLAIN, all locals). The first write puts the markers in (v1.3 -> v1.4: per-mode
    picture, "plain" flag instead of the index test, log line counts the modes).
  2 scripts\\zm_blackwing_modemaker.gsc (generated): at match load it CREATES every dvar the modes use (with its
    "off" default, only when the dvar does not exist yet), because Lua cannot create a dvar: before this file the
    Select Match modes could not set bw_bf_lockdown / bw_bf_holocron / bw_bf_hunt / bw_bf_teams / bw_game_mode at
    all (no script ever created them). It also runs the TEST switch (tools\\modetest_switch.py): store file
    kronos\\blackwing_modetest\\settings.json = apply that mode's dvars at every match load (OFF by default; when
    the file is removed the next match puts the old values back).
  3 data\\modes\\modes.json
Checks: unique ids / indices / row blocks, value ranges from the rule catalogue, picture exists, template mode is
one BO7 has, text length + characters, GSC support of every rule (a rule no GSC reads = WARNING "GSC can't do it
yet"), lupa runs the whole Lua file (stubs) + makes no new global, the block alone gives back exactly the JSON
modes, acts gscc -g bo7 compiles the GSC + 0 GetZero.
The last line printed is "RESULT <json>".
"""
import copy
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    import bw_paths
    WORKBENCH = bw_paths.workbench()
    KRONOS = bw_paths.kronos()
    BACKUP_ROOT = bw_paths.backups()
    ACTS = bw_paths.acts()
    DRIVE_ZIP = bw_paths.drive_zip_script()
except ImportError:
    bw_paths = None
    WORKBENCH = os.path.dirname(HERE)
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    BACKUP_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
    DRIVE_ZIP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "publish", "make_drive_zip.py")
# tests: a sandbox copy of the workbench + Kronos folder
WORKBENCH = os.environ.get("BW_MODEMAKER_WORKBENCH") or WORKBENCH
KRONOS = os.environ.get("BW_MODEMAKER_KRONOS") or KRONOS
BACKUP_ROOT = os.environ.get("BW_MODEMAKER_BACKUP") or BACKUP_ROOT
NO_ZIP = bool(os.environ.get("BW_MODEMAKER_NO_ZIP"))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

MOD = os.path.join(KRONOS, "mods", "blackwing_menu")
LUA_NAME = "blackwing_native_modes_post.lua"
GSC_NAME = "zm_blackwing_modemaker.gsc"
LUA_PATH = os.path.join(MOD, "lua", LUA_NAME)
GSC_PATH = os.path.join(MOD, "gsc_src", GSC_NAME)  # GSC 64 LIMIT: sources, gsc_bundle.py bundles them
SCRIPTS = os.path.join(MOD, "gsc_src")
IMAGES = os.path.join(MOD, "images")
DATA_JSON = os.path.join(WORKBENCH, "data", "modes", "modes.json")
STORE_NAME = "blackwing_modetest"
BEGIN = "  -- MODE MAKER BEGIN"
END = "  -- MODE MAKER END"

TEMPLATES = {  # BO7 modes our modes can be cloned from (the ones the Lua has source rows for)
    "sat_zm_category_classic": ("Standard", True),
    "sat_zm_category_guided": ("Directed", True),
    "sat_zm_category_survival": ("Survival", False),
    "sat_zm_category_r_mod": ("Cursed", False),
    "sat_zm_category_r_mod_survival": ("Cursed Survival", False),
}
INDEX_LO, INDEX_HI = 1000001100, 1000001199
ROW_BLOCKS = [1000000400, 1000000420, 1000000440, 1000000460, 1000000480] + list(range(1000000600, 1000001000, 20))
CORE_INDICES = {1000001100, 1000001101, 1000001102, 1000001103}  # blackwing_selftest_post.lua checks these four
RULE_GROUPS = ["Mode switch", "Rounds", "Weapons", "Points", "Win / lose", "Enemies", "Timers", "Player", "Hero Assault",
               "Extras", "Label"]
VALUE_RE = re.compile(r"^[A-Za-z0-9._-]{1,24}$")


def B(dvar, label, group, default="0", note=""):
    return {"dvar": dvar, "label": label, "group": group, "kind": "bool", "default": default, "note": note}


def I(dvar, label, group, lo, hi, default="0", note=""):
    return {"dvar": dvar, "label": label, "group": group, "kind": "int", "min": lo, "max": hi, "default": default,
            "note": note}


def C(dvar, label, group, choices, default="0", note=""):
    return {"dvar": dvar, "label": label, "group": group, "kind": "choice", "choices": choices, "default": default,
            "note": note}


# every setting a mode can set: the dvar, what it does (from the GSC headers), allowed values, its "off" default
DEFAULT_CATALOGUE = [
    {"dvar": "bw_game_mode", "label": "Mode name for logs / HUD", "group": "Label", "kind": "text", "default": "0",
     "label_only": True, "note": "only a label: no script reads it"},
    {"dvar": "bw_rs_mode", "label": "RULE SET (Mode Maker blocks): rule-set id", "group": "Mode switch", "kind": "text",
     "default": "0", "runtime": True,
     "note": "12-01: read by the rule-set runtime inside zm_blackwing_modemaker.gsc (tools mode_blocks.py)"},
    B("bw_bf_lockdown", "LOCKDOWN: no door can be bought", "Mode switch"),
    I("bw_bf_teams", "Lockdown teams: players a team (0 all together)", "Mode switch", 0, 18),
    B("bw_bf_holocron", "CAPTURE THE HOLOCRON (one-flag CTF)", "Mode switch"),
    B("bw_bf_hunt", "HUNT: a Hunter every 5th round from round 5", "Enemies"),
    I("bw_bf_hunt_scale", "Hunter size % (160 = 1.6x, untested)", "Enemies", 0, 300),
    B("bw_bf_purge", "PURGE round: droid waves (planned)", "Mode switch",
      note="planned (owner 11-16): droids shoot, tactical droid must be found and killed"),
    I("bw_bf_purge_every", "Purge round every N rounds (planned)", "Rounds", 0, 50),
    B("bw_bf_purge_droid", "Tactical droid must die to end the round (planned)", "Win / lose"),
    B("bw_hero_assault", "HERO ASSAULT: every player is a hero with a kit", "Mode switch"),
    I("bw_ha_villain_from", "Villains from round", "Hero Assault", 1, 100, "2"),
    I("bw_ha_villain_hp", "Villain health (x players x rounds)", "Hero Assault", 100, 100000, "4000"),
    I("bw_ha_villain_pts", "Villain kill pays", "Hero Assault", 0, 100000, "1000"),
    I("bw_ha_ult_kill", "Ultimate charge a kill (100 = full)", "Hero Assault", 1, 100, "3"),
    I("bw_rule_start_round", "Start at round (0 = 1)", "Rounds", 0, 100),
    B("bw_p2_checkpoints", "CHECKPOINTS: a wipe restarts the round", "Rounds"),
    B("bw_sw_gauntlet", "Star Wars Gun Gauntlet ladder (19 guns)", "Weapons"),
    C("bw_gungame", "BO7 Gun Gauntlet", "Weapons", [["0", "off"], ["1", "standard (10 kills)"], ["2", "reverse (5 kills)"]]),
    B("bw_inf_ammo", "Infinite ammo", "Weapons"),
    B("bw_round_ammo", "Ammo refill every round", "Weapons"),
    B("bw_knife_only", "Knife only", "Weapons"),
    C("bw_p2_prices", "Box + Pack-a-Punch prices", "Weapons", [["0", "stock"], ["1", "half"], ["2", "double"]]),
    I("bw_start_points", "Start points", "Points", 0, 1000000),
    I("bw_xp_mult", "XP multiplier", "Points", 1, 10, "2"),
    B("bw_p2_nuke", "Nuke pays more", "Points"),
    C("bw_p2_goal", "TEAM GOAL", "Win / lose", [["0", "none"], ["1", "50,000 Essence"], ["2", "100,000 Essence"],
                                                ["3", "250,000 Essence"], ["4", "round 20"], ["5", "round 30"],
                                                ["6", "round 50"]]),
    B("bw_p2_ending", "TEAM ENDING: match ends 15 s after the goal", "Win / lose"),
    B("bw_rule_hardcore", "Hardcore: 100 health, no regen", "Win / lose"),
    C("bw_rule_zspeed", "Zombie speed", "Enemies", [["0", "stock"], ["1", "walkers"], ["2", "runners"],
                                                     ["3", "sprinters"], ["4", "super sprinters"]]),
    C("bw_rule_difficulty", "Difficulty", "Enemies", [["0", "normal"], ["1", "easy"], ["2", "hard"], ["3", "extreme"],
                                                       ["4", "expert"], ["5", "random"]]),
    B("bw_rule_headshots", "Headshots only", "Enemies"),
    I("bw_p2_maxz", "Zombies at once (0 stock, 8..24)", "Enemies", 0, 24),
    C("bw_p2_spawn", "Spawn delay", "Enemies", [["0", "stock"], ["1", "fast"], ["2", "none"], ["3", "slow"]]),
    C("bw_par_mutators", "Mutators", "Enemies", [["0", "none"], ["1", "CHAOS"], ["2", "faster every kill"],
                                                  ["3", "both"], ["9", "random"]]),
    C("bw_par_roundmods", "Round modifiers", "Enemies", [["0", "off"], ["1", "good only"], ["2", "mixed"],
                                                          ["3", "bad only"]]),
    I("bw_par_chaos_s", "Seconds between CHAOS events", "Timers", 10, 300, "30"),
    B("bw_p2_timebomb", "TIME BOMB", "Timers"),
    {"dvar": "bw_speed", "label": "Move speed (1.0 normal)", "group": "Player", "kind": "float", "min": 0.5, "max": 3.0,
     "default": "1.0", "note": ""},
    B("bw_fast_regen", "Fast health regen", "Player"),
    B("bw_force_jump", "Force jump", "Player"),
    B("bw_godmode", "God mode", "Player"),
    B("bw_rule_vampire", "Vampire: health drains, kills heal", "Player"),
    C("bw_p2_turned", "TURNED infection", "Player", [["0", "off"], ["1", "on"], ["2", "fast"]]),
    B("bw_relic_broke", "Relic: start broke", "Player"),
    B("bw_relic_lowhp", "Relic: glass cannon (75 HP)", "Player"),
    B("bw_relic_slow", "Relic: heavy boots", "Player"),
    C("bw_rule_drops", "Extra power-up drops", "Extras", [["0", "stock"], ["1", "more"], ["2", "lots"]]),
    B("bw_par_gumgame", "GUM GAME: free gum every round", "Extras"),
    I("bw_par_pu_round", "Power-up at every round start (0..10)", "Extras", 0, 10),
    B("bw_p2_lucky", "LUCKY DOORS", "Extras"),
    B("bw_p2_gamble", "GAMBLE power-ups", "Extras"),
    B("bw_p2_maxclip", "Max Ammo fills clips", "Extras"),
    C("bw_p2_puset", "Power-up set", "Extras", [["0", "stock"], ["1", "World at War"], ["2", "Black Ops"],
                                                 ["3", "Black Ops II"], ["4", "Black Ops III"], ["9", "random"]]),
]

# "New mode" wizard starting points
WIZARD_TEMPLATES = [
    ("gun_gauntlet", "Gun Gauntlet", "Kills move you up the Star Wars gun ladder.",
     {"plain": False, "rules": {"bw_xp_mult": "3", "bw_speed": "1.15", "bw_force_jump": "0", "bw_godmode": "0",
                                "bw_inf_ammo": "0", "bw_gungame": "0", "bw_sw_gauntlet": "1", "bw_start_points": "0",
                                "bw_fast_regen": "1"}}),
    ("purge", "Purge", "Every 5th round is a PURGE: droid waves, and the tactical droid must be found and killed.",
     {"plain": True, "rules": {"bw_game_mode": "purge", "bw_bf_purge": "1", "bw_bf_purge_every": "5",
                               "bw_bf_purge_droid": "1"}}),
    ("hero_assault", "Hero Assault", "Every player is their hero with a kit of 3 powers; villains from round 2.",
     {"plain": True, "rules": {"bw_game_mode": "hero_assault", "bw_hero_assault": "1", "bw_ha_villain_from": "2",
                               "bw_ha_villain_hp": "4000", "bw_ha_villain_pts": "1000"}}),
    ("custom", "Custom (blank)", "Plain rules; add your own settings on the Rules tab.",
     {"plain": True, "rules": {}}),
]

RESULT = {"ok": False, "steps": [], "errors": [], "warnings": [], "changed": [], "backup": None, "would_change": []}


def say(msg):
    print(msg, flush=True)


def step(name, ok, detail=""):
    RESULT["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
    say("%s %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""))
    if not ok:
        RESULT["errors"].append("%s: %s" % (name, detail))


def run(cmd, cwd=None, timeout=600):
    r = _acts_run(cmd, capture_output=True, text=True, cwd=cwd, timeout=timeout, creationflags=NOWIN,
                       errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def read_text(p):
    with open(p, encoding="utf-8", newline="") as fh:
        return fh.read()


def write_text(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        fh.write(t)


# ===================================================================================================== data
def load_data(path=None):
    with open(path or DATA_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def json_text(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def catalogue(data):
    out = {r["dvar"]: r for r in data.get("rules_catalogue") or DEFAULT_CATALOGUE}
    for r in DEFAULT_CATALOGUE:  # 12-01: rules added after the data was extracted (bw_rs_mode)
        out.setdefault(r["dvar"], r)
    return out


# 12-01 RULE SETS (tools\mode_blocks.py): the rule sets marked 'ship' in data\modes\rulesets.json go into Write to mod
# (their Select Match card, the runtime in the GSC, lua\blackwing_modeshop_post.lua). None marked = the old output.
SHIPPED = []
SHOP_LUA = "blackwing_modeshop_post.lua"


def with_shipped_rulesets(data):
    """(modes data + the shipped rule-set cards, [shipped rule sets]); unchanged when mode_blocks / the file is missing"""
    try:
        import mode_blocks
        return mode_blocks.merged_modes(data, mode_blocks.load_rulesets(), ship_only=True)
    except (ImportError, OSError, ValueError, KeyError):
        return data, []


def effective(data, m):
    """the dvars the Lua sets when the mode starts, in order (plain base first), later ones win"""
    out = {"bw_enabled": "1"}
    if m.get("plain"):
        out.update(data.get("plain_rules") or {})
    out.update(m.get("rules") or {})
    return out


STORE_INFO = {"test_switch_file": "kronos\\" + STORE_NAME + "\\settings.json",
              "keys": "mode = mode id, n = how many dvars, k1..kn = dvar names, v1..vn = values",
              "written_by": "tools\\modetest_switch.py on --mode <id> (Mode Maker: Test in BO7)",
              "read_by": "scripts\\zm_blackwing_modemaker.gsc at every match load"}


def normalize(data):
    """info fields written with the data (ignored when read): what each mode really sets, the test store keys"""
    data["store"] = STORE_INFO
    for m in data.get("modes") or []:
        m["sets_dvars"] = effective(data, m)
    return data


def lua_str(s):
    s = str(s)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "") + '"'


def free_index(data):
    used = {m.get("index") for m in data["modes"]}
    for i in range(INDEX_LO, INDEX_HI + 1):
        if i not in used:
            return i
    return None


def free_block(data):
    used = {m.get("row_base") for m in data["modes"]}
    for b in ROW_BLOCKS:
        if b not in used:
            return b
    return None


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_")[:24] or "mode"


def new_mode(data, tpl_key, name, mode_id=None, desc=None):
    tpl = {t[0]: t for t in WIZARD_TEMPLATES}[tpl_key]
    mid = mode_id or slug(name)
    base = mid
    n = 2
    while any(m["id"] == mid for m in data["modes"]):
        mid = "%s_%d" % (base, n)
        n += 1
    rules = dict(tpl[3]["rules"])
    if tpl[3]["plain"] and "bw_game_mode" not in rules:
        rules = dict([("bw_game_mode", mid)] + list(rules.items()))
    return {"id": mid, "name": name, "description": desc or tpl[2], "image": "", "template": "sat_zm_category_classic",
            "plain": tpl[3]["plain"], "index": free_index(data), "row_base": free_block(data), "rules": rules,
            "made_by": "mode_maker", "from_template": tpl_key}


# ===================================================================================================== extract
def lua_runtime():
    from lupa import lua51
    return lua51.LuaRuntime(unpack_returned_tuples=True)


def find_block(text):
    """(start, end, legacy) of the MODES data in the Lua file"""
    b = text.find(BEGIN)
    if b >= 0:
        e = text.find(END, b)
        if e < 0:
            raise SystemExit("the Lua file has MODE MAKER BEGIN but no END marker")
        e = text.find("\n", e) + 1
        return b, e, False
    b = text.find("  -- our modes: the first 4")
    e = text.find("  local MODE_IMAGE")
    if b < 0 or e < 0:
        raise SystemExit("cannot find the MODES table in %s (no markers, no v1.3 anchors)" % LUA_NAME)
    return b, e, True


def lua_tables(block):
    """run the MODES block in lupa: (modes list, plain list, template)"""
    L = lua_runtime()
    f = L.execute("return function(src) local f, e = loadstring(src .. '\\nreturn MODES, PLAIN, MODE_TEMPLATE', 'modes'); "
                  "if not f then error(e) end; return f() end")
    modes, plain, tpl = f(block)

    def lst(t):
        return [t[i] for i in range(1, len(t) + 1)] if t is not None else []
    out = []
    for m in lst(modes):
        dv = [(str(d[1]), str(d[2])) for d in lst(m["dv"])]
        out.append({"index": int(m["index"]), "ref": str(m["ref"]), "base": int(m["base"]), "title": str(m["title"]),
                    "desc": str(m["desc"]), "template": str(m["template"]) if m["template"] else None,
                    "image": str(m["image"]) if m["image"] else "", "plain": bool(m["plain"]), "dv": dv})
    return out, [(str(d[1]), str(d[2])) for d in lst(plain)], str(tpl)


def extract(force=False):
    if os.path.isfile(DATA_JSON) and not force:
        raise SystemExit("%s already exists (use --force to overwrite it)" % DATA_JSON)
    text = read_text(LUA_PATH)
    b, e, legacy = find_block(text)
    block = text[b:e]
    modes, plain, tpl = lua_tables(block)
    plain_d = dict(plain)
    data = {"version": 1, "note": "Blackwing Mode Maker data (tools\\mode_maker.pyw). Source of truth for the Select "
                                  "Match modes in lua\\blackwing_native_modes_post.lua (MODE MAKER block) and "
                                  "scripts\\zm_blackwing_modemaker.gsc. Rule values are strings (dvar values).",
            "extracted_from": LUA_PATH, "extracted": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "default_template": tpl, "plain_rules": plain_d, "modes": [], "rules_catalogue": DEFAULT_CATALOGUE}
    for m in modes:
        # v1.3: the BO3 modes (index >= 1000001104) start from PLAIN; their own dv list is what they add on top
        is_plain = m["plain"] or (legacy and m["index"] >= 1000001104)
        mid = m["ref"].replace("bw_zm_category_", "")
        dv = m["dv"]
        if is_plain:  # the block's own loop already put PLAIN in front: keep only the mode's own dvars
            if dv[:len(plain)] != plain:
                raise SystemExit("mode %s: dv does not start with PLAIN" % mid)
            dv = dv[len(plain):]
        rules = dict(dv)
        data["modes"].append({"id": mid, "name": m["title"], "description": m["desc"], "image": m["image"],
                              "template": m["template"] or tpl, "plain": is_plain, "index": m["index"],
                              "row_base": m["base"], "rules": rules, "made_by": "extracted"})
    os.makedirs(os.path.dirname(DATA_JSON), exist_ok=True)
    write_text(DATA_JSON, json_text(normalize(data)))
    return data


# ===================================================================================================== GSC support
def gsc_support(scripts_dir=None):
    """dvar -> [gsc files that read it] (getdvar* with the literal name), our generated file left out"""
    d = scripts_dir or SCRIPTS
    out = {}
    if not os.path.isdir(d):
        return out
    rx = re.compile(r'getdvar\w*\(\s*@?"(bw_[A-Za-z0-9_]+)"')
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".gsc") or fn == GSC_NAME:
            continue
        try:
            t = read_text(os.path.join(d, fn))
        except (OSError, UnicodeDecodeError):
            continue
        for name in set(rx.findall(t)):
            out.setdefault(name, []).append(fn)
    return out


def images():
    try:
        return sorted(os.path.splitext(f)[0] for f in os.listdir(IMAGES) if f.lower().endswith((".png", ".jpg", ".tga")))
    except OSError:
        return []


# ===================================================================================================== checks
def check_value(rule, v):
    """None if fine, else the problem"""
    v = str(v)
    k = rule.get("kind")
    if not VALUE_RE.match(v):
        return "value '%s' must be 1-24 letters / digits / . _ -" % v
    if k == "bool" and v not in ("0", "1"):
        return "must be 0 or 1"
    if k == "int":
        if not re.fullmatch(r"-?\d+", v):
            return "must be a whole number"
        if not rule["min"] <= int(v) <= rule["max"]:
            return "must be %s..%s" % (rule["min"], rule["max"])
    if k == "float":
        try:
            f = float(v)
        except ValueError:
            return "must be a number"
        if not rule["min"] <= f <= rule["max"]:
            return "must be %s..%s" % (rule["min"], rule["max"])
    if k == "choice" and v not in [c[0] for c in rule["choices"]]:
        return "must be one of " + ", ".join("%s (%s)" % (c[0], c[1]) for c in rule["choices"])
    return None


def validate(data, support=None):
    """[(level, mode id, message)] level ERROR (blocks a write) or WARN"""
    probs = []
    cat = catalogue(data)
    sup = gsc_support() if support is None else support
    imgs = set(images())
    seen_id, seen_idx, seen_base, seen_name = {}, {}, {}, {}
    if not data.get("modes"):
        probs.append(("ERROR", "-", "no modes"))
    for k, v in (data.get("plain_rules") or {}).items():
        if k not in cat:
            probs.append(("ERROR", "plain rules", "%s is not in the rule catalogue" % k))
        else:
            e = check_value(cat[k], v)
            if e:
                probs.append(("ERROR", "plain rules", "%s: %s" % (k, e)))
    for m in data.get("modes") or []:
        mid = m.get("id") or "?"
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,23}", mid):
            probs.append(("ERROR", mid, "id must be 2-24 small letters / digits / _ (starting with a letter)"))
        for store, key, what in ((seen_id, mid, "id"), (seen_idx, m.get("index"), "mode index"),
                                 (seen_base, m.get("row_base"), "row block"),
                                 (seen_name, (m.get("name") or "").strip().lower(), "name")):
            if key in store:
                probs.append(("ERROR", mid, "%s %s is also used by %s" % (what, key, store[key])))
            store[key] = mid
        idx = m.get("index")
        if not isinstance(idx, int) or not INDEX_LO <= idx <= INDEX_HI:
            probs.append(("ERROR", mid, "mode index must be %d..%d" % (INDEX_LO, INDEX_HI)))
        if m.get("row_base") not in ROW_BLOCKS:
            probs.append(("ERROR", mid, "row block must be one of 1000000400..480 / 600..980 (step 20)"))
        name = (m.get("name") or "").strip()
        if not 2 <= len(name) <= 32:
            probs.append(("ERROR", mid, "name must be 2-32 characters"))
        desc = (m.get("description") or "").strip()
        if not 10 <= len(desc) <= 220:
            probs.append(("ERROR", mid, "description must be 10-220 characters (now %d)" % len(desc)))
        for s in (name, desc):
            if any(ord(c) < 32 for c in s):
                probs.append(("ERROR", mid, "no line breaks / control characters in the name or description"))
            elif any(ord(c) > 126 for c in s):
                probs.append(("WARN", mid, "non-English characters may show as boxes in BO7"))
        tpl = m.get("template")
        if tpl not in TEMPLATES:
            probs.append(("ERROR", mid, "template mode must be one of " + ", ".join(TEMPLATES)))
        elif not TEMPLATES[tpl][1]:
            probs.append(("WARN", mid, "template %s (%s) is not tried in Select Match yet" % (tpl, TEMPLATES[tpl][0])))
        img = m.get("image") or ""
        if img and img not in imgs:
            probs.append(("ERROR", mid, "picture '%s' is not in mods\\blackwing_menu\\images" % img))
        rules = m.get("rules") or {}
        if not rules and not m.get("plain"):
            probs.append(("WARN", mid, "sets no rules (it plays like Standard)"))
        for k, v in rules.items():
            if k == "bw_enabled":
                probs.append(("ERROR", mid, "bw_enabled is set by every mode already"))
                continue
            r = cat.get(k)
            if r is None:
                probs.append(("ERROR", mid, "%s is not in the rule catalogue (add it there first)" % k))
                continue
            e = check_value(r, v)
            if e:
                probs.append(("ERROR", mid, "%s (%s): %s" % (r["label"], k, e)))
            if not r.get("label_only") and not r.get("runtime") and k not in sup:
                probs.append(("WARN", mid, "GSC CAN'T DO IT YET: %s (%s) - no script reads it, so it does nothing in "
                                           "the game" % (r["label"], k)))
    for i in CORE_INDICES:
        if i not in seen_idx:
            probs.append(("WARN", "-", "mode index %d is gone: the self-test checks modes 1000001100..1103" % i))
    return probs


# ===================================================================================================== generate
def gen_block(data):
    L = [BEGIN + " (generated %s by tools\\mode_maker.pyw from data\\modes\\modes.json: edit there, not here)"
         % datetime.datetime.now().strftime("%m-%d %H:%M"),
         "  -- our modes: index = Select Match mode, base = first of its 18 map rows (base + map slot * 2 + squad);",
         "  -- plain = starts from PLAIN (below), then its own dv; image = its picture (nil = MODE_IMAGE)",
         "  local MODES = {"]
    for m in data["modes"]:
        head = "    { index = %d, ref = %s, base = %d, title = %s," % (
            m["index"], lua_str("bw_zm_category_" + m["id"]), m["row_base"], lua_str(m["name"]))
        L.append(head)
        extra = []
        if m.get("template") and m["template"] != data.get("default_template", "sat_zm_category_classic"):
            extra.append("template = %s" % lua_str(m["template"]))
        if m.get("plain"):
            extra.append("plain = true")
        if m.get("image"):
            extra.append("image = %s" % lua_str(m["image"]))
        if extra:
            L.append("      " + ", ".join(extra) + ",")
        L.append("      desc = %s," % lua_str(m["description"].strip()))
        dv = ["{ %s, %s }" % (lua_str(k), lua_str(v)) for k, v in (m.get("rules") or {}).items()]
        lines, cur = [], "      dv = {"
        for i, d in enumerate(dv):
            piece = " " + d + ("," if i < len(dv) - 1 else "")
            if len(cur) + len(piece) > 118:
                lines.append(cur)
                cur = "       "
            cur += piece
        lines.append(cur + " } },")
        L += lines
    L.append("  }")
    L.append("  local MODE_TEMPLATE = %s" % lua_str(data.get("default_template", "sat_zm_category_classic")))
    L.append("  local MODE_INDEX = {}")
    pl = ["{ %s, %s }" % (lua_str(k), lua_str(v)) for k, v in (data.get("plain_rules") or {}).items()]
    L.append("  -- plain modes start from these rules (their own dvars after these)")
    cur = "  local PLAIN = {"
    for i, d in enumerate(pl):
        piece = " " + d + ("," if i < len(pl) - 1 else "")
        if len(cur) + len(piece) > 118:
            L.append(cur)
            cur = "   "
        cur += piece
    L.append(cur + " }")
    L += ["  for _, m in ipairs(MODES) do",
          "    m.template = m.template or MODE_TEMPLATE; MODE_INDEX[m.index] = true",
          "    if m.plain then",
          "      local dv = {}",
          "      for _, d in ipairs(PLAIN) do dv[#dv + 1] = d end",
          "      for _, d in ipairs(m.dv) do dv[#dv + 1] = d end",
          "      m.dv = dv",
          "    end",
          "  end",
          END, ""]
    return "\n".join(L)


V14_NOTE = ("-- v1.4 (11-29): MODE MAKER (tools\\mode_maker.pyw) writes the MODES block below from data\\modes\\modes.json;\n"
            "--   per-mode picture (m.image), m.plain instead of the index test; scripts\\zm_blackwing_modemaker.gsc creates\n"
            "--   the mode dvars at match load (Lua cannot create a dvar), so the BO3 mode switches can be set.\n")


def patch_lua(text, block):
    """the Lua file with the generated block (first time: markers + the small v1.4 changes)"""
    nl = "\r\n" if "\r\n" in text[:4000] else "\n"
    t = text.replace("\r\n", "\n")
    b, e, legacy = find_block(t)
    t = t[:b] + block + t[e:]
    if legacy:
        reps = [
            ("-- Blackwing Station: NATIVE MODES (mods/blackwing_menu) v1.3\n",
             "-- Blackwing Station: NATIVE MODES (mods/blackwing_menu) v1.4\n" + V14_NOTE),
            ('local A = { version = "1.3",', 'local A = { version = "1.4",'),
            ('elseif f == "image" and own_pictures() then\n            -- keep the value type BO7 uses there (string '
             'picture name); anything else -> keep Standard\'s picture\n            if v == nil or type(v) == "string" '
             'then v = MODE_IMAGE end',
             'elseif f == "image" and own_pictures() then\n            -- keep the value type BO7 uses there (string '
             'picture name); anything else -> keep Standard\'s picture\n            if v == nil or type(v) == "string" '
             'then v = m.image or MODE_IMAGE end'),
            ("local img = own_pictures() and MODE_IMAGE or nil", "local img = own_pictures() and (m.image or MODE_IMAGE) or nil"),
            ('log("v" .. A.version .. " installed (modes 1000001100..1108, rows 1000000400..549 + 600..699,',
             'log("v" .. A.version .. " installed (" .. #MODES .. " modes, rows 1000000400..549 + 600..999,'),
        ]
        for old, new in reps:
            if t.count(old) != 1:
                raise SystemExit("v1.4 patch: expected exactly one '%s' in %s" % (old[:60], LUA_NAME))
            t = t.replace(old, new)
    return t.replace("\n", nl)


def gsc_dvars(data):
    """every dvar a mode may set (plain + all modes) with its off default, bw_enabled left to zm_blackwing_menu.gsc"""
    cat = catalogue(data)
    names = []
    for k in list((data.get("plain_rules") or {}).keys()) + [k for m in data["modes"] for k in (m.get("rules") or {})]:
        if k != "bw_enabled" and k not in names:
            names.append(k)
    return [(k, str(cat.get(k, {}).get("default", "0")) or "0") for k in names]


def gen_gsc(data):
    dv = gsc_dvars(data)
    L = ["#using scripts\\common\\utility;", "",
         "// Blackwing Station: MODE MAKER dvars + mode TEST switch (BO7 Kronos). GENERATED by tools\\mode_maker.pyw",
         "// (tools\\mode_build.py) from data\\modes\\modes.json on %s: edit the data, not this file." %
         datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
         "// 1. Lua cannot CREATE a dvar (blackwing_augments_post.lua 12:15 log), so the Select Match modes",
         "//    (lua\\blackwing_native_modes_post.lua) could only set dvars some script had made. At every match load this",
         "//    makes each of the %d mode dvars below that does not exist yet, with its off value. Nothing changes" % len(dv),
         "//    for a dvar that exists; from then on (this game session) the Lua mode pick can set them.",
         "// 2. TEST switch, OFF by default: Kronos store file kronos\\%s\\settings.json (tools\\modetest_switch.py" % STORE_NAME,
         "//    on --mode <id>, or the Mode Maker's Test in BO7 button) = values mode, n, k1..kn, v1..vn: those dvars are",
         "//    set at every match load (before the mode scripts read them, 1 s later), the old values kept in dvar",
         "//    bw_mm_prev; with the file gone the next match load puts them back. Status: dvars bw_mm_gsc, bw_mm_active,",
         "//    bw_mm_dbg.",
         "// Kronos rules: no literal 0 (level.bw_mm_z = int(\"0\")), arrays by append, state on level fields, no",
         "// cross-file calls.", "",
         "autoexec bw_mm_init()", "{", "    level thread bw_mm_main();", "}", "",
         "bw_mm_main()", "{",
         "    while (!isdefined(level.gamemodebundle))", "    {", "        waitframe();", "    }",
         "    if (!utility::iszm())", "    {", "        return;", "    }",
         "    level.bw_mm_z = int(\"0\");",
         "    level.bw_mm_made = level.bw_mm_z;",
         "    level.bw_mm_set = level.bw_mm_z;",
         "    level.bw_mm_dv = [];"]
    for k, v in dv:
        L.append("    level.bw_mm_dv[level.bw_mm_dv.size] = \"%s|%s\";" % (k, v))
    L += ["    for (level.bw_mm_i = level.bw_mm_z; level.bw_mm_i < level.bw_mm_dv.size; level.bw_mm_i++)", "    {",
          "        level.bw_mm_p = strtok(level.bw_mm_dv[level.bw_mm_i], \"|\");",
          "        level.bw_mm_cur = getdvar(level.bw_mm_p[level.bw_mm_z]);",
          "        if (!isdefined(level.bw_mm_cur) || level.bw_mm_cur == \"\")", "        {",
          "            setdvar(level.bw_mm_p[level.bw_mm_z], level.bw_mm_p[1]);",
          "            level.bw_mm_made = level.bw_mm_made + 1;", "        }", "    }",
          "    setdvar(\"bw_mm_gsc\", \"loaded\");",
          "    level.bw_mm_pv = getdvar(\"bw_mm_prev\");",
          "    if (!isdefined(level.bw_mm_pv))", "    {", "        level.bw_mm_pv = \"\";", "    }",
          "    level.bw_mm_fs = nengine_store_load(\"%s\", \"settings\");" % STORE_NAME,
          "    level.bw_mm_id = undefined;",
          "    level.bw_mm_n = undefined;",
          "    if (isdefined(level.bw_mm_fs) && level.bw_mm_fs)", "    {",
          "        level.bw_mm_id = nengine_store_get(\"%s\", \"mode\");" % STORE_NAME,
          "        level.bw_mm_n = nengine_store_get(\"%s\", \"n\");" % STORE_NAME, "    }",
          "    if (isdefined(level.bw_mm_id) && isdefined(level.bw_mm_n))", "    {",
          "        level.bw_mm_n = int(\"\" + level.bw_mm_n);",
          "        level.bw_mm_save = \"\";",
          "        for (level.bw_mm_i = 1; level.bw_mm_i <= level.bw_mm_n; level.bw_mm_i++)", "        {",
          "            level.bw_mm_k = nengine_store_get(\"%s\", \"k\" + level.bw_mm_i);" % STORE_NAME,
          "            level.bw_mm_v = nengine_store_get(\"%s\", \"v\" + level.bw_mm_i);" % STORE_NAME,
          "            if (isdefined(level.bw_mm_k) && isdefined(level.bw_mm_v))", "            {",
          "                level.bw_mm_k = \"\" + level.bw_mm_k;",
          "                level.bw_mm_old = getdvar(level.bw_mm_k);",
          "                if (!isdefined(level.bw_mm_old) || level.bw_mm_old == \"\")", "                {",
          "                    level.bw_mm_old = \"0\";", "                }",
          "                level.bw_mm_save = level.bw_mm_save + level.bw_mm_k + \"|\" + level.bw_mm_old + \";\";",
          "                setdvar(level.bw_mm_k, \"\" + level.bw_mm_v);",
          "                level.bw_mm_set = level.bw_mm_set + 1;", "            }", "        }",
          "        // keep the values from before the FIRST test match (a later one would save the test values)",
          "        if (level.bw_mm_pv == \"\")", "        {", "            setdvar(\"bw_mm_prev\", level.bw_mm_save);", "        }",
          "        setdvar(\"bw_mm_active\", \"\" + level.bw_mm_id);",
          "        setdvar(\"bw_mm_dbg\", \"TEST mode \" + level.bw_mm_id + \": set \" + level.bw_mm_set + \" dvars, made \" + level.bw_mm_made);",
          "        return;", "    }",
          "    // switch off: an earlier test match changed dvars this game session -> put them back",
          "    if (level.bw_mm_pv != \"\")", "    {",
          "        level.bw_mm_items = strtok(level.bw_mm_pv, \";\");",
          "        for (level.bw_mm_i = level.bw_mm_z; level.bw_mm_i < level.bw_mm_items.size; level.bw_mm_i++)", "        {",
          "            level.bw_mm_p = strtok(level.bw_mm_items[level.bw_mm_i], \"|\");",
          "            if (level.bw_mm_p.size >= 2)", "            {",
          "                setdvar(level.bw_mm_p[level.bw_mm_z], level.bw_mm_p[1]);", "            }", "        }",
          "        setdvar(\"bw_mm_prev\", \"\");",
          "        setdvar(\"bw_mm_active\", \"\");",
          "        setdvar(\"bw_mm_dbg\", \"test off: put back \" + level.bw_mm_items.size + \" dvars, made \" + level.bw_mm_made);",
          "        return;", "    }",
          "    setdvar(\"bw_mm_dbg\", \"made \" + level.bw_mm_made + \" mode dvars, no test\");", "}", ""]
    return "\n".join(L)


# ===================================================================================================== stage + checks
def targets():
    out = [(LUA_PATH, os.path.join("lua", LUA_NAME)), (GSC_PATH, os.path.join("scripts", GSC_NAME)),
           (DATA_JSON, os.path.join("data", "modes.json"))]
    if SHIPPED:
        out.append((os.path.join(MOD, "lua", SHOP_LUA), os.path.join("lua", SHOP_LUA)))
    return out


def modes_only(data):
    """modes.json without the rule-set cards (they live in rulesets.json)"""
    d = copy.deepcopy(data)
    d["modes"] = [m for m in d.get("modes") or [] if m.get("made_by") != "ruleset"]
    return d


def stage(data, st):
    if os.path.isdir(st):
        shutil.rmtree(st)
    os.makedirs(st)
    lua = patch_lua(read_text(LUA_PATH), gen_block(data))
    write_text(os.path.join(st, "lua", LUA_NAME), lua)
    if SHIPPED:
        import mode_blocks
        write_text(os.path.join(st, "scripts", GSC_NAME), mode_blocks.gen_gsc(data, SHIPPED))
        write_text(os.path.join(st, "lua", SHOP_LUA), mode_blocks.gen_shop_lua(SHIPPED))
    else:
        write_text(os.path.join(st, "scripts", GSC_NAME), gen_gsc(data))
    write_text(os.path.join(st, "data", "modes.json"), json_text(normalize(modes_only(data))))


def check_data(data):
    n_err = n_warn = 0
    for lvl, k, msg in validate(data):
        line = "%s: %s" % (k, msg)
        if lvl == "ERROR":
            n_err += 1
            RESULT["errors"].append(line)
        else:
            n_warn += 1
            RESULT["warnings"].append(line)
    step("mode checks", n_err == 0, "%d modes, %d problems, %d notes" % (len(data.get("modes") or []), n_err, n_warn))


GLOBALS_FN = "(function() local t = {} for k in pairs(_G) do t[#t + 1] = tostring(k) end return t end)()"
STUBS = """
CLUA = { PushXHash = function(s) return 'h_' .. tostring(s) end, PushXHashAsset = function(s) return 'a_' .. tostring(s) end,
         PushXHashDvar = function(s) return s end }
KRONOS = { log = function(s) end, onRequire = function(f) end }
Engine = { InFrontend = function() return true end, ExecNow = function() end }
Dvar = { GetDvarString = function() return nil end }
"""


def lua_syntax(src, name="chunk"):
    """None when lupa (Lua 5.1) compiles src, else the error"""
    L = lua_runtime()
    f = L.eval("function(s, n) local f, e = loadstring(s, n); if not f then return e end; return nil end")
    e = f(src, name)
    return None if e is None else str(e)


def check_lua(data, st):
    try:
        L = lua_runtime()
    except ImportError:
        step("Lua check (lupa)", False, "lupa is missing for %s (use py -3.12 or the bw_tools_build venv)" % sys.executable)
        return
    p = os.path.join(st, "lua", LUA_NAME)
    src = read_text(p)
    e = lua_syntax(src, LUA_NAME)
    step("Lua syntax (lupa loadstring): " + LUA_NAME, e is None, e or "%d bytes" % len(src))
    if e:
        return
    L.execute(STUBS)
    before = set(L.eval(GLOBALS_FN).values())
    fn = L.eval("function(s, n) local f, e = loadstring(s, n); if not f then return e end; local ok, e2 = pcall(f); "
                "if not ok then return tostring(e2) end; return nil end")
    e = fn(src, LUA_NAME)
    step("Lua runs (stub game tables)", e is None, "" if e is None else str(e)[:400])
    after = set(L.eval(GLOBALS_FN).values())
    new = sorted(after - before)
    step("Lua makes no new globals", not new, ", ".join(new[:8]))
    # the generated block alone gives back exactly the JSON modes
    t = src.replace("\r\n", "\n")
    b, en, legacy = find_block(t)
    step("MODE MAKER markers in the Lua", not legacy, "")
    try:
        modes, plain, tpl = lua_tables(t[b:en])
    except Exception as ex:  # noqa: BLE001
        step("generated MODES block runs alone", False, str(ex)[:300])
        return
    bad = []
    if len(modes) != len(data["modes"]):
        bad.append("%d modes in Lua, %d in JSON" % (len(modes), len(data["modes"])))
    for lm, jm in zip(modes, data["modes"]):
        want_dv = list((jm.get("rules") or {}).items())
        if jm.get("plain"):
            want_dv = list((data.get("plain_rules") or {}).items()) + want_dv
        got = (lm["index"], lm["ref"], lm["base"], lm["title"], lm["desc"], lm["template"], lm["image"], lm["plain"],
               lm["dv"])
        exp = (jm["index"], "bw_zm_category_" + jm["id"], jm["row_base"], jm["name"], jm["description"].strip(),
               jm["template"], jm.get("image") or "", bool(jm.get("plain")), want_dv)
        if got != exp:
            bad.append(jm["id"])
    step("Lua MODES = modes.json", not bad, ", ".join(bad[:6]) or "%d modes" % len(modes))


def check_gsc(data, st):
    p = os.path.join(st, "scripts", GSC_NAME)
    t = read_text(p)
    n = len(re.findall(r'level\.bw_mm_dv\[level\.bw_mm_dv\.size\] = "', t))
    step("GSC dvar rows", n == len(gsc_dvars(data)), "%d dvars" % n)
    zero_lit = re.findall(r"(?<![\w.\"])0(?![\w.\"])", re.sub(r'"[^"]*"', '""', "\n".join(
        ln for ln in t.splitlines() if not ln.strip().startswith("//"))))
    step("GSC has no bare literal 0", not zero_lit, "%d found" % len(zero_lit))
    if not ACTS or not os.path.isfile(ACTS):
        msg = getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
        say("SKIP GSC compile - " + msg)
        RESULT["steps"].append({"step": "GSC compile", "ok": True, "detail": msg})
        RESULT["warnings"].append(msg + " - the GSC was not compiled on this PC")
        return
    base = os.path.join(st, "compiled", "zm_blackwing_modemaker")
    os.makedirs(os.path.dirname(base), exist_ok=True)
    code, txt = run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, p], cwd=os.path.dirname(ACTS))
    gscc = base + ".gscc"
    if code != 0 or not os.path.isfile(gscc):
        step("GSC compiles: " + GSC_NAME, False, txt.strip()[-800:])
        return
    step("GSC compiles: " + GSC_NAME + " (acts gscc -g bo7 -p pc)", True, "%d bytes" % os.path.getsize(gscc))
    asm = base + "_asm"
    if os.path.isdir(asm):
        shutil.rmtree(asm)
    run([ACTS, "-t", "gscd", "-a", "-o", asm, gscc], cwd=os.path.dirname(ACTS))
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    step("no literal zero (GetZero) in " + GSC_NAME, zero == 0 and files > 0,
         "GetZero = %d" % zero if files else "gscd wrote nothing to read")


def mtime(p):
    return os.path.getmtime(p) if os.path.exists(p) else None


def apply(st, seen):
    moved = [p for p, t in seen.items() if mtime(p) != t]
    if moved:
        step("nobody else changed the files during the build", False, ", ".join(os.path.basename(p) for p in moved)
             + " changed meanwhile - press Write to mod again")
        return
    todo = [(dst, os.path.join(st, rel)) for dst, rel in targets()]
    todo = [(d, s) for d, s in todo if not os.path.isfile(d) or sha(d) != sha(s)]
    if not todo:
        step("copied into the mod", True, "nothing to copy: the files are already identical")
        return
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    bdir = os.path.join(BACKUP_ROOT, stamp + "_modemaker")
    n = 2
    while os.path.exists(bdir):
        bdir = os.path.join(BACKUP_ROOT, "%s_modemaker_%d" % (stamp, n))
        n += 1
    os.makedirs(bdir)
    manifest = []
    for dst, _src in todo:
        if os.path.isfile(dst):
            rel = re.sub(r"[:\\/]+", "_", dst)
            shutil.copy2(dst, os.path.join(bdir, rel))
            manifest.append({"file": dst, "backup": rel, "sha1": sha(dst)})
        else:
            manifest.append({"file": dst, "backup": None})
    with open(os.path.join(bdir, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("Blackwing Mode Maker backup %s. To undo this write: copy each backup file back over 'file'; delete "
                 "the files whose backup is null (they were new). The Mode Maker's Undo button does this for you.\n"
                 % stamp)
        fh.write(json.dumps(manifest, indent=1))
    RESULT["backup"] = bdir
    say("backup: " + bdir)
    for dst, src in todo:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        RESULT["changed"].append(dst)
    bad = [d for d, s in todo if not os.path.isfile(d) or sha(d) != sha(s)]
    step("copied into the mod", not bad, ("%d files changed" % len(todo)) if not bad else "not equal: " + ", ".join(bad))


def restore_last(root=None):
    """undo the newest Mode Maker write; returns (backup dir, files restored)"""
    root = root or BACKUP_ROOT
    dirs = sorted([d for d in os.listdir(root) if re.fullmatch(r"\d{4}_\d{4}_modemaker(_\d+)?", d)],
                  key=lambda d: os.path.getmtime(os.path.join(root, d))) if os.path.isdir(root) else []
    if not dirs:
        return None, 0
    bdir = os.path.join(root, dirs[-1])
    with open(os.path.join(bdir, "RESTORE.txt"), encoding="utf-8") as fh:
        man = json.loads(fh.read().split("\n", 1)[1])
    for m in man:
        if m.get("backup"):
            shutil.copy2(os.path.join(bdir, m["backup"]), m["file"])
        elif os.path.isfile(m["file"]):
            os.remove(m["file"])
    os.rename(bdir, bdir + "_restored")
    return bdir, len(man)


def drive_zip():
    if NO_ZIP:
        say("Drive zip: skipped (test run)")
        return
    if not DRIVE_ZIP or not os.path.isfile(DRIVE_ZIP):
        RESULT["warnings"].append("Drive zip not rebuilt: no %s" % DRIVE_ZIP)
        say("Drive zip: no " + str(DRIVE_ZIP))
        return
    cmd = (["py", "-3"] if shutil.which("py") else [sys.executable]) + [DRIVE_ZIP]
    try:
        code, txt = run(cmd, timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        code, txt = -1, str(e)
    if code == 0:
        RESULT["drive_zip"] = txt.strip().splitlines()[-1] if txt.strip() else "ok"
        say("Drive zip rebuilt: " + RESULT["drive_zip"])
    else:
        RESULT["warnings"].append("Drive zip failed (the mod files ARE installed): " + txt.strip()[-300:])
        say("Drive zip FAILED (the mod files are installed): " + txt.strip()[-300:])


def build(argv):
    st = argv[argv.index("--stage") + 1]
    do_apply = "--apply" in argv
    try:
        seen = {d: mtime(d) for d, _r in targets()}
        src = argv[argv.index("--data") + 1] if "--data" in argv else None
        say("1/4 reading " + (src or DATA_JSON))
        data = load_data(src)
        data, SHIPPED[:] = with_shipped_rulesets(data)
        if SHIPPED:
            say("rule sets shipped with this write: " + ", ".join(r["id"] for r in SHIPPED))
            seen = {d: mtime(d) for d, _r in targets()}
        say("2/4 checks")
        check_data(data)
        say("3/4 staging into " + st)
        stage(data, st)
        step("staged", True, "%d modes, %d mode dvars" % (len(data["modes"]), len(gsc_dvars(data))))
        say("4/4 Lua + GSC checks")
        check_lua(data, st)
        check_gsc(data, st)
        RESULT["would_change"] = [d for d, r in targets() if not os.path.isfile(d) or sha(d) != sha(os.path.join(st, r))]
        say("files that change: %d" % len(RESULT["would_change"]))
        for c in RESULT["would_change"]:
            say("  " + c)
        ok = not RESULT["errors"]
        if do_apply and ok:
            say("backup + copy")
            apply(st, seen)
            ok = not RESULT["errors"]
            if ok and RESULT["changed"]:
                drive_zip()
        RESULT["ok"] = ok
        RESULT["applied"] = bool(do_apply and ok)
    except SystemExit as e:
        RESULT["errors"].append(str(e))
        say("STOPPED: %s" % e)
    except Exception as e:  # noqa: BLE001
        import traceback
        RESULT["errors"].append("%s: %s" % (type(e).__name__, e))
        say(traceback.format_exc())
    say(("ALL CHECKS PASSED" if RESULT["ok"] else "CHECKS FAILED - nothing was copied")
        if not RESULT.get("applied") or not RESULT["ok"] else "ALL CHECKS PASSED - written to the mod")
    print("RESULT " + json.dumps(RESULT), flush=True)
    return 0 if RESULT["ok"] else 1


def main(argv):
    if not argv or argv[0] not in ("extract", "check", "build"):
        print(__doc__)
        return 2
    if argv[0] == "extract":
        d = extract("--force" in argv)
        print("wrote %s: %d modes" % (DATA_JSON, len(d["modes"])))
        return 0
    if argv[0] == "check":
        data = load_data(argv[argv.index("--data") + 1] if "--data" in argv else None)
        probs = validate(data)
        for lvl, k, m in probs:
            print("%-5s %s: %s" % (lvl, k, m))
        e = len([p for p in probs if p[0] == "ERROR"])
        print("%d modes, %d errors, %d notes" % (len(data["modes"]), e, len(probs) - e))
        return 1 if e else 0
    return build(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
