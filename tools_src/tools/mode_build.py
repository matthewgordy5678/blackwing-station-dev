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
12-25: what a value REALLY does comes from mode_checks.py (field, why, fix; also as RESULT["problems"]), what a write
changes from mode_diff.py (RESULT["diff"]), and a write that has no room left in the game's script memory, whose GSC
could not be compiled, or whose stage folder is not ours is refused.
    py -3.12 mode_build.py templates                  every wizard template through the checks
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
import mode_checks as MC  # noqa: E402  12-25: what the scripts really do with a value
import mode_diff as MD  # noqa: E402  12-25: what a write changes, in plain lines
import modetest_switch as SW  # noqa: E402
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
TEST_MAX = 80                    # the test switch sets at most so many dvars (a mode has about 20)
STAGE_MARK = "MODE_MAKER_STAGE.txt"  # only a folder with this file in it is ever emptied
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
# Select Match reserves both solo and squad IDs even when a map slot is hidden.
# 500..599 belong to the game sections. The launcher starts at 1000.
ROWS_PER_MODE = 24
ROW_BLOCKS = [b for lo, end in ((1000000400, 1000000500), (1000000600, 1000001000))
              for b in range(lo, end - ROWS_PER_MODE + 1, ROWS_PER_MODE)]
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

# 12-25: what an Extinction card sets (CONTRACT.md section 3). Written by mode_blocks.ext_rules from the Extinction page, never by hand
EXT_CATALOGUE = [
    B("bw_ext", "EXTINCTION", "Mode switch"),
    I("bw_ext_diff", "Extinction difficulty (1 casual, 2 regular, 3 hardcore)", "Mode switch", 1, 3, "2"),
    B("bw_ext_chaos", "Extinction: Chaos mode", "Mode switch"),
    I("bw_ext_prof", "Extinction map (0 auto, 1 Ghosts places only, 2 any map)", "Mode switch", 0, 2),
    I("bw_ext_relics", "Extinction relics (sum of their numbers)", "Mode switch", 0, 1023),
    {"dvar": "bw_ext_load", "label": "Extinction loadout (seven numbers)", "group": "Mode switch", "kind": "text", "default": "0", "note": ""},
]

# "New mode" wizard starting points
WIZARD_TEMPLATES = [
    ("gun_gauntlet", "Gun Gauntlet", "Kills move you up the Star Wars gun ladder.",
     {"plain": False, "rules": {"bw_xp_mult": "3", "bw_speed": "1.15", "bw_force_jump": "0", "bw_godmode": "0",
                                "bw_inf_ammo": "0", "bw_gungame": "0", "bw_sw_gauntlet": "1", "bw_start_points": "0",
                                "bw_fast_regen": "1"}}),
    # 12-25: the bw_bf_purge rules are read by no script, so the template is a RULE SET now (boss waves do the same today)
    ("purge", "Purge", "Every 5th round is a PURGE: the round only ends when the Tactical Droid is found and killed.",
     {"plain": True, "rules": {}, "ruleset": "purge"}),
    ("hero_assault", "Hero Assault", "Every player is their hero with a kit of 3 powers; villains from round 2.",
     {"plain": True, "rules": {"bw_game_mode": "hero_assault", "bw_hero_assault": "1", "bw_ha_villain_from": "2",
                               "bw_ha_villain_hp": "4000", "bw_ha_villain_pts": "1000"}}),
    ("extinction", "Extinction", "Call of Duty: Ghosts Extinction: plant the drill, clear the hives, beat the boss, escape in time.",
     {"plain": True, "rules": {}, "ruleset": "extinction"}),
    ("custom", "Custom (blank)", "Plain rules; add your own settings on the Rules tab.",
     {"plain": True, "rules": {}}),
]

RESULT = {"ok": False, "steps": [], "errors": [], "warnings": [], "changed": [], "backup": None, "would_change": [],
          "problems": [], "diff": [], "compiled": None}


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
        data = json.load(fh)
    # Old exports used 20 IDs per mode. Preserve the menu's fixed slots even
    # when an older project has reordered its cards. Never rewrite on open.
    modes = data.get("modes") or []
    old = list(range(1000000400, 1000000480, 20)) + list(range(1000000600, 1000001000, 20))
    bases = [m.get("row_base") for m in modes]
    if (any(b not in ROW_BLOCKS for b in bases) and all(b in old or b == 1000000480 for b in bases)
            and len(set(bases)) == len(bases) <= len(ROW_BLOCKS)):
        # The fifth early slot (480) no longer fits. Move it and any overflow
        # only after reserving the regular cards, including sparse projects.
        mapping = dict(zip(old, ROW_BLOCKS))
        if any(m.get("id") == "extinction" and m["row_base"] == 1000000720 for m in modes):
            mapping[1000000720] = 1000000720
            mapping.pop(1000000700)
        reserved = {mapping[b] for b in bases if b in mapping}
        available = iter(b for b in ROW_BLOCKS if b not in reserved)
        for m in modes:
            b = m["row_base"]
            m["row_base"] = mapping[b] if b in mapping else next(available)
    return data


def json_text(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def catalogue(data):
    out = {r["dvar"]: r for r in data.get("rules_catalogue") or DEFAULT_CATALOGUE}
    for r in DEFAULT_CATALOGUE:  # 12-01: rules added after the data was extracted (bw_rs_mode)
        out.setdefault(r["dvar"], r)
    if "bw_ext" in (data.get("plain_rules") or {}) or any("bw_ext" in (m.get("rules") or {}) for m in data.get("modes") or []):
        for r in EXT_CATALOGUE:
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
    return MC.safe_id(s)  # 12-25: always an id the checks take (a letter first, at most 24)


def new_mode(data, tpl_key, name, mode_id=None, desc=None):
    """a new mode from a wizard template. Its id and its name are always free ones, so it passes the checks as it is"""
    tpl = {t[0]: t for t in WIZARD_TEMPLATES}[tpl_key]
    used = {m["id"] for m in data["modes"]}
    mid = MC.safe_id(mode_id or name, used)
    rules = dict(tpl[3]["rules"])
    if tpl[3]["plain"] and "bw_game_mode" not in rules:
        rules = dict([("bw_game_mode", mid)] + list(rules.items()))
    if tpl[3].get("ruleset"):
        import mode_blocks
        rules = mode_blocks.card_mode(data, mode_blocks.template_ruleset(tpl[3]["ruleset"], mid, name, desc or tpl[2]), set(), set())["rules"]
    return {"id": mid, "name": MC.safe_name(name, [m.get("name") for m in data["modes"]]), "description": desc or tpl[2],
            "image": "", "template": "sat_zm_category_classic",
            "plain": tpl[3]["plain"], "index": free_index(data), "row_base": free_block(data), "rules": rules,
            "made_by": "mode_maker", "from_template": tpl_key}


def new_ruleset_for(mode, tpl_key):
    """the rule set a template needs beside its mode (same id), or None"""
    kind = {t[0]: t for t in WIZARD_TEMPLATES}[tpl_key][3].get("ruleset")
    if not kind:
        return None
    import mode_blocks
    return mode_blocks.template_ruleset(kind, mode["id"], mode["name"], mode["description"])


def copy_mode(data, src_id, name, mode_id=None, desc=None):
    """a copy of a mode with a free id, name, index and row block"""
    src = next(m for m in data["modes"] if m["id"] == src_id)
    m = copy.deepcopy(src)
    m.pop("sets_dvars", None)
    m.update(id=MC.safe_id(mode_id or name, {x["id"] for x in data["modes"]}),
             name=MC.safe_name(name, [x.get("name") for x in data["modes"]]), index=free_index(data), row_base=free_block(data),
             made_by="mode_maker", from_template="copy of " + src_id)
    if desc:
        m["description"] = desc
    if (m.get("rules") or {}).get("bw_game_mode") == src_id:
        m["rules"]["bw_game_mode"] = m["id"]
    return m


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
        # a rule that only stands in a comment is not read (12-25)
        t = re.sub(r"/\*.*?\*/", "", "\n".join(ln for ln in t.split("\n") if not ln.lstrip().startswith("//")), flags=re.S)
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
        if not MC.NUMBER_RE.match(v):  # 12-25: 1e0, inf and nan are numbers for Python, not for the game
            return "must be a number like 1.15"
        f = float(v)
        if not rule["min"] <= f <= rule["max"]:
            return "must be %s..%s" % (rule["min"], rule["max"])
    if k == "choice" and v not in [c[0] for c in rule["choices"]]:
        return "must be one of " + ", ".join("%s (%s)" % (c[0], c[1]) for c in rule["choices"])
    return None


def ruleset_info():
    """{id: ship} of the saved rule sets (a mode that names one needs it)"""
    try:
        import mode_blocks
        return {r.get("id"): bool(r.get("ship")) for r in mode_blocks.load_rulesets().get("rulesets") or []}
    except (ImportError, OSError, ValueError):
        return {}


def validate(data, support=None, rulesets=None):
    """[(level, mode id, message)] level ERROR (blocks a write) or WARN. Every entry also has .field .why .fix .repair
    (mode_checks.Problem). rulesets = {id: goes into the game}, None = read the saved ones."""
    probs = []
    cat = catalogue(data)
    sup = gsc_support() if support is None else support
    pictures = MC.picture_files(IMAGES)
    known = None
    seen_id, seen_idx, seen_base, seen_name = {}, {}, {}, {}

    def add(level, where, field, message, why="", fix="", repair=None):
        probs.append(MC.Problem(level, where, message, field, why or message, fix, repair))

    if not data.get("modes"):
        add("ERROR", "-", "modes", "no modes", fix="add a mode with New mode")
    for k, v in (data.get("plain_rules") or {}).items():
        if k not in cat:
            add("ERROR", "plain rules", k, "%s is not in the rule catalogue" % k)
        else:
            e = check_value(cat[k], v)
            if e:
                add("ERROR", "plain rules", k, "%s: %s" % (k, e), e)
    all_names = [m.get("name") for m in data.get("modes") or []]
    for m in data.get("modes") or []:
        mid = m.get("id") or "?"
        probs += MC.check_id(mid, mid)
        for store, key, what, field in ((seen_id, mid, "id", "id"), (seen_idx, m.get("index"), "mode index", "index"),
                                        (seen_base, m.get("row_base"), "row block", "row_base"),
                                        (seen_name, (m.get("name") or "").strip().lower(), "name", "name")):
            if key in store:
                fix, repair = "", None
                if field == "name":
                    free = MC.safe_name(m.get("name"), all_names)
                    fix, repair = "for example '%s'" % free, {"name": free}
                elif field == "index":
                    fix, repair = "take a free one", {"index": free_index(data)}
                elif field == "row_base" and free_block(data) is not None:
                    fix, repair = "take a free one", {"row_base": free_block(data)}
                add("ERROR", mid, field, "%s %s is also used by %s" % (what, key, store[key]), fix=fix, repair=repair)
            store[key] = mid
        idx = m.get("index")
        if not isinstance(idx, int) or not INDEX_LO <= idx <= INDEX_HI:
            add("ERROR", mid, "index", "mode index must be %d..%d" % (INDEX_LO, INDEX_HI), fix="take a free one",
                repair={"index": free_index(data)})
        if m.get("row_base") not in ROW_BLOCKS:
            free = free_block(data)
            add("ERROR", mid, "row_base", "Select Match needs a full block of %d rows" % ROWS_PER_MODE,
                fix="take a free one" if free is not None else "no room left, move a mode to a separate project",
                repair={"row_base": free} if free is not None else None)
        probs += MC.check_texts(mid, m.get("name"), m.get("description"))
        tpl = m.get("template")
        if tpl not in TEMPLATES:
            add("ERROR", mid, "template", "template mode must be one of " + ", ".join(TEMPLATES), fix="Standard",
                repair={"template": "sat_zm_category_classic"})
        elif not TEMPLATES[tpl][1]:
            add("WARN", mid, "template", "template %s (%s) is not tried in Select Match yet" % (tpl, TEMPLATES[tpl][0]))
        probs += MC.check_picture(mid, m.get("image") or "", pictures)
        rules = m.get("rules") or {}
        if not rules and not m.get("plain"):
            add("WARN", mid, "rules", "sets no rules (it plays like Standard)", fix="tick a rule on the Rules page")
        bad_value = False
        for k, v in rules.items():
            if k == "bw_enabled":
                add("ERROR", mid, k, "bw_enabled is set by every mode already", fix="take it out", repair={"drop": [k]})
                continue
            r = cat.get(k)
            if r is None:
                add("ERROR", mid, k, "%s is not in the rule catalogue (add it there first)" % k, fix="take it out", repair={"drop": [k]})
                continue
            e = check_value(r, v)
            if e:
                bad_value = True
                add("ERROR", mid, k, "%s (%s): %s" % (r["label"], k, e), "'%s' is refused: %s" % (v, e),
                    "the value for off is %s" % r.get("default", "0"), {"rules": {k: str(r.get("default", "0"))}})
            if not r.get("label_only") and not r.get("runtime") and k not in sup:
                add("WARN", mid, k, "GSC CAN'T DO IT YET: %s (%s) - no script reads it, so it does nothing in "
                                    "the game" % (r["label"], k), "no script reads it, so it does nothing in the game",
                    "take it out", {"drop": [k]})
        rid = str(rules.get("bw_rs_mode") or "0")
        if rid != "0" and m.get("made_by") != "ruleset":
            if known is None:
                known = ruleset_info() if rulesets is None else dict(rulesets)
            if rid not in known:
                add("ERROR", mid, "bw_rs_mode", "there is no rule set '%s' (Rule sets page): the mode would play like Standard" % rid,
                    fix="pick one of: %s" % (", ".join(sorted(k for k in known if k)) or "none yet, make one first"))
            elif not known[rid]:
                add("WARN", mid, "bw_rs_mode", "rule set '%s' is not marked to go into the game: this mode would play like Standard" % rid,
                    fix="Rule sets > Card > 'Goes into the game with Put it in the game'")
        if not bad_value:
            probs += MC.check_rules(effective(data, m), rules, mid, cat, tpl, m.get("plain"))
    for i in CORE_INDICES:
        if i not in seen_idx:
            add("WARN", "-", "index", "mode index %d is gone: the self-test checks modes 1000001100..1103" % i)
    return probs


def repair(data, prob):
    """do what a problem's fix says (one click); True when something changed"""
    r = getattr(prob, "repair", None)
    m = next((x for x in data.get("modes") or [] if x.get("id") == prob[1]), None)
    if not r or not m:
        return False
    for k, v in (r.get("rules") or {}).items():
        m.setdefault("rules", {})[k] = v
    for k in r.get("drop") or []:
        (m.get("rules") or {}).pop(k, None)
    for k in ("name", "image", "template", "index", "row_base"):
        if k in r:
            m[k] = r[k]
    if "id" in r:
        new = MC.safe_id(r["id"], {x["id"] for x in data["modes"] if x is not m})
        if (m.get("rules") or {}).get("bw_game_mode") == m["id"]:
            m["rules"]["bw_game_mode"] = new
        m["id"] = new
    return any(k in r for k in ("rules", "drop", "name", "image", "template", "index", "row_base", "id"))


# ===================================================================================================== generate
def gen_block(data):
    L = [BEGIN + " (generated %s by tools\\mode_maker.pyw from data\\modes\\modes.json: edit there, not here)"
         % datetime.datetime.now().strftime("%m-%d %H:%M"),
         "  -- our modes: index = Select Match mode, base = first of %d reserved rows (base + map slot * 2 + squad);" % ROWS_PER_MODE,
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
          "    level.bw_mm_fs = nengine_store_load(\"%s\", \"settings\");" % STORE_NAME,
          "    level.bw_mm_id = undefined;",
          "    level.bw_mm_n = undefined;",
          "    if (isdefined(level.bw_mm_fs) && level.bw_mm_fs)", "    {",
          "        level.bw_mm_id = nengine_store_get(\"%s\", \"mode\");" % STORE_NAME,
          "        level.bw_mm_n = nengine_store_get(\"%s\", \"n\");" % STORE_NAME, "    }",
          "    // an earlier test match changed dvars this game session: they go back first, also from test A to test B",
          "    level.bw_mm_items = strtok(getdvar(\"bw_mm_prev\", \"\"), \";\");",
          "    for (level.bw_mm_i = level.bw_mm_z; level.bw_mm_i < level.bw_mm_items.size; level.bw_mm_i++)", "    {",
          "        level.bw_mm_p = strtok(level.bw_mm_items[level.bw_mm_i] + \"|\", \"|\");",
          "        level.bw_mm_old = \"\";",
          "        if (level.bw_mm_p.size > 1)", "        {", "            level.bw_mm_old = level.bw_mm_p[1];", "        }",
          "        setdvar(level.bw_mm_p[level.bw_mm_z], level.bw_mm_old);", "    }",
          "    level.bw_mm_save = \"\";",
          "    level.bw_mm_act = \"\";",
          "    if (isdefined(level.bw_mm_id) && isdefined(level.bw_mm_n))", "    {",
          "        level.bw_mm_act = \"\" + level.bw_mm_id;",
          "        level.bw_mm_n = int(\"\" + level.bw_mm_n);",
          "        for (level.bw_mm_i = 1; level.bw_mm_i <= level.bw_mm_n && level.bw_mm_i <= %d; level.bw_mm_i++)" % TEST_MAX, "        {",
          "            level.bw_mm_k = nengine_store_get(\"%s\", \"k\" + level.bw_mm_i);" % STORE_NAME,
          "            level.bw_mm_v = nengine_store_get(\"%s\", \"v\" + level.bw_mm_i);" % STORE_NAME,
          "            // only our own dvars, whatever stands in the file",
          "            if (isdefined(level.bw_mm_v) && issubstr(\"|\" + level.bw_mm_k, \"|bw_\"))", "            {",
          "                level.bw_mm_save = level.bw_mm_save + level.bw_mm_k + \"|\" + getdvar(level.bw_mm_k, \"\") + \";\";",
          "                setdvar(level.bw_mm_k, \"\" + level.bw_mm_v);",
          "                level.bw_mm_set = level.bw_mm_set + 1;", "            }", "        }", "    }",
          "    setdvar(\"bw_mm_prev\", level.bw_mm_save);",
          "    setdvar(\"bw_mm_active\", level.bw_mm_act);",
          "    setdvar(\"bw_mm_dbg\", \"made \" + level.bw_mm_made + \", put back \" + level.bw_mm_items.size + \", TEST mode '\" + level.bw_mm_act + \"': set \" + level.bw_mm_set + \" dvars\");",
          "}", ""]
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


def stage_is_ours(st):
    """may this folder be emptied? only when we made it: our mark is in it, or it holds nothing but the old stage's own folders"""
    if not os.path.isdir(st):
        return True
    names = set(os.listdir(st))
    return not names or STAGE_MARK in names or names <= {"lua", "scripts", "data", "compiled"}


def menu_data(data):
    """Keep draft Extinction cards editable without publishing a timer-only mode."""
    if SW.has_extinction_script(KRONOS):
        return data
    modes = [m for m in data["modes"] if str(effective(data, m).get("bw_ext")) != "1"]
    if len(modes) == len(data["modes"]):
        return data
    if not modes:
        raise SystemExit("No playable cards remain. Extinction needs the compiled game script.")
    plain = dict(data.get("plain_rules") or {})
    plain.pop("bw_ext", None)
    return dict(data, modes=modes, plain_rules=plain)


def stage(data, st, project=None):
    if not stage_is_ours(st):
        raise SystemExit("the stage folder %s holds other files (%s ...). Nothing was deleted: give an empty folder"
                         % (st, ", ".join(sorted(os.listdir(st))[:3])))
    if os.path.isdir(st):
        shutil.rmtree(st)
    os.makedirs(st)
    write_text(os.path.join(st, STAGE_MARK), "Mode Maker stage folder: emptied at every check. Keep nothing here.\n")
    lua = patch_lua(read_text(LUA_PATH), gen_block(data))
    write_text(os.path.join(st, "lua", LUA_NAME), lua)
    if SHIPPED:
        import mode_blocks
        write_text(os.path.join(st, "scripts", GSC_NAME), mode_blocks.gen_gsc(data, SHIPPED))
        write_text(os.path.join(st, "lua", SHOP_LUA), mode_blocks.gen_shop_lua(SHIPPED))
    else:
        write_text(os.path.join(st, "scripts", GSC_NAME), gen_gsc(data))
    write_text(os.path.join(st, "data", "modes.json"), json_text(normalize(modes_only(project if project is not None else data))))


def check_data(data):
    n_err = n_warn = 0
    probs = validate(data) + MC.release_problems("mod", KRONOS)
    RESULT["problems"] = [p.row() for p in probs]
    for lvl, k, msg in probs:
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
        RESULT["compiled"] = False
        return
    base = os.path.join(st, "compiled", "zm_blackwing_modemaker")
    os.makedirs(os.path.dirname(base), exist_ok=True)
    code, txt = run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, p], cwd=os.path.dirname(ACTS))
    gscc = base + ".gscc"
    if code != 0 or not os.path.isfile(gscc):
        step("GSC compiles: " + GSC_NAME, False, txt.strip()[-800:])
        return
    step("GSC compiles: " + GSC_NAME + " (acts gscc -g bo7 -p pc)", True, "%d bytes" % os.path.getsize(gscc))
    RESULT["compiled"] = os.path.getsize(gscc)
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


def script_room():
    """(free bytes in the game's script memory, bytes the script in the mod takes now) or None when it can not be told"""
    try:
        import gsc_pool_check as GP
        if not os.path.isdir(os.path.join(KRONOS, "mods")) or not os.path.isfile(GSC_PATH):
            return None
        free = GP.predict(kronos=KRONOS).get("free")
        now, how = GP.compiled_size(GSC_PATH, compile_missing=bool(ACTS and os.path.isfile(ACTS)))
        return (int(free), int(now), how) if free is not None else None
    except Exception:  # noqa: BLE001 - a missing helper must not stop the checks
        return None


def check_room():
    """a script that does not fit is left out by the game: then every Blackwing mode is dead"""
    if not RESULT["compiled"]:
        return
    room = script_room()
    if not room:
        say("script memory: could not be measured here")
        return
    free, now, how = room
    more = int(RESULT["compiled"]) - now
    step("room in the game's script memory", more <= free, "%d bytes more than now (%s), %d free%s" % (
        more, how, free, "" if more <= free else ". Take another script out of the game first, or switch 'goes into the game' off at a rule set"))


def mtime(p):
    return os.path.getmtime(p) if os.path.exists(p) else None


import bw_put_in_game  # noqa: E402


@bw_put_in_game.guard("Mode Maker", shape=lambda t: step("put in the game", False, t), good=lambda _r: all(x["ok"] for x in RESULT["steps"]))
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
    """undo the newest Mode Maker write; returns (backup dir, files restored). 12-25: through the same guard as a write, so
    it never runs while BO7 is open and the game's script bundle is packed again (before, only the source went back)"""
    RESULT["refused"] = ""
    out = _restore_last(root or BACKUP_ROOT)
    if RESULT["refused"]:
        raise RuntimeError(RESULT["refused"])
    return out or (None, 0)


@bw_put_in_game.guard("Mode Maker undo", shape=lambda t: RESULT.update(refused=t), good=lambda _r: True)
def _restore_last(root):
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
    held = MC.release_problems("release", KRONOS)
    if held:  # 12-25: nothing goes out while every match plays a test mode
        RESULT["warnings"].append("Drive zip NOT made: " + held[0].why)
        say("Drive zip NOT made: " + held[0].why)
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
        script = SW.extinction_script(KRONOS)
        seen[script] = mtime(script)
        src = argv[argv.index("--data") + 1] if "--data" in argv else None
        say("1/4 reading " + (src or DATA_JSON))
        data = load_data(src)
        data, SHIPPED[:] = with_shipped_rulesets(data)
        if SHIPPED:
            say("rule sets shipped with this write: " + ", ".join(r["id"] for r in SHIPPED))
            for d, _r in targets():
                if d not in seen:
                    seen[d] = mtime(d)
        say("2/4 checks")
        check_data(data)
        project = data
        data = menu_data(project)
        if data is not project:
            msg = "Extinction will stay in the project only. Its compiled game script is missing."
            RESULT["warnings"].append(msg)
            say("WARN " + msg)
        say("3/4 staging into " + st)
        stage(data, st, project)
        step("staged", True, "%d modes, %d mode dvars" % (len(data["modes"]), len(gsc_dvars(data))))
        say("4/4 Lua + GSC checks")
        check_lua(data, st)
        check_gsc(data, st)
        check_room()
        RESULT["would_change"] = [d for d, r in targets() if not os.path.isfile(d) or sha(d) != sha(os.path.join(st, r))]
        RESULT["diff"] = MD.plan([(d, os.path.join(st, r)) for d, r in targets()])
        say("files that change: %d" % len(RESULT["would_change"]))
        for ln in MD.report(RESULT["diff"]):
            say("  " + ln)
        if do_apply and RESULT["compiled"] is False:
            step("the game script was compiled", False, "no compiler (acts.exe) on this PC: a script nobody compiled is not put in the game")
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
    good = "ALL CHECKS PASSED" if RESULT["compiled"] is not False else "CHECKS PASSED, BUT THE GAME SCRIPT WAS NOT COMPILED (no acts.exe)"
    say((good if RESULT["ok"] else "CHECKS FAILED - nothing was copied")
        if not RESULT.get("applied") or not RESULT["ok"] else "ALL CHECKS PASSED - written to the mod")
    print("RESULT " + json.dumps(RESULT), flush=True)
    return 0 if RESULT["ok"] else 1


def check_templates(data=None):
    """[(template, mode, rule set or None, problems)]: every wizard template made for real (in memory) and checked"""
    import mode_blocks
    base = load_data() if data is None else data
    out = []
    jobs = [(t[0], None) for t in WIZARD_TEMPLATES] + [("copy", m["id"]) for m in base["modes"]]
    for key, src in jobs:
        d = copy.deepcopy(base)
        if key == "copy":
            m = copy_mode(d, src, next(x["name"] for x in d["modes"] if x["id"] == src))
            rs = None
        else:
            m = new_mode(d, key, {t[0]: t[1] for t in WIZARD_TEMPLATES}[key])
            rs = new_ruleset_for(m, key)
        d["modes"].append(m)
        probs = [p for p in validate(d, rulesets={rs["id"]: True} if rs else None) if p[1] == m["id"]]
        if rs:
            probs += mode_blocks.validate_ruleset(rs)
        out.append((key if key != "copy" else "copy of " + src, m, rs, probs))
    return out


def main(argv):
    if argv and argv[0] == "templates":
        bad = 0
        for key, m, rs, probs in check_templates():
            e = MC.errors(probs)
            bad += len(e)
            print("%-22s %-24s %s%s" % (key, m["id"], "ok" if not probs else "%d errors, %d notes" % (len(e), len(probs) - len(e)),
                                        "  + rule set" if rs else ""))
            for p in probs:
                print("    " + p.line())
        return 1 if bad else 0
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
        for p in probs:
            print("%-5s %s: %s%s" % (p[0], p[1], p[2], "  ->  " + p.fix if p.fix else ""))
        e = len([p for p in probs if p[0] == "ERROR"])
        print("%d modes, %d errors, %d notes" % (len(data["modes"]), e, len(probs) - e))
        return 1 if e else 0
    return build(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
# card_mode(data, new_ruleset_for ...): see new_mode
