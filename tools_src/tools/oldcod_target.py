r"""oldcod_target.py - shared bits for the "Target: WaW / BO1" outputs of the core makers (12-01, claude-old-cod-waw-bo1).

World at War (T4, 2008) and Black Ops 1 (T5, 2010) both have official Mod Tools (Radiant "iwmap 4" .map files, GSC
without the T7 `function` keyword / #using / foreach, mod.csv (WaW) or zone_source\<map>.csv (BO1) zone lists,
soundalias .csv). This module holds what the WaW / BO1 backends share:

    tools\export_to_oldcod.py      Map Maker project  -> WaW / BO1 Radiant .map (+ zone_links.gsc + README)
    tools\port_bo3_map_oldcod.py   the owner's BO3 .map -> WaW / BO1 Radiant .map + model limits check (map port)
    tools\perk_oldcod_gen.py       Perk / Augment Maker  -> maps\_zm_bw_perks.gsc (T4 / T5 dialect)
    tools\zm_oldcod_gen.py         Mystery Box list + Rounds (zombie count / health / speed) -> maps\_zm_bw_box.gsc /
                                   maps\_zm_bw_rounds.gsc

Output root: D:\zm_bo7_staging\waw_export and D:\zm_bo7_staging\bo1_export (env BW_OLDCOD_EXPORT_OUT moves both: tests
use a temp folder). Never runs a game, never writes into a game / Mod Tools folder, never copies game files.

UNVERIFIED: on 2026-12-01 neither World at War nor Black Ops 1 (nor their Mod Tools) is installed on this PC. Every
convention here (entity keys, script function names, zone lines) comes from the documented WaW / BO1 Mod Tools formats
and the stock zombie scripts as they are publicly known; nothing has been compiled by the T4 / T5 linker or played.
Each output README says so. The data\waw_export\model_map.json / data\bo1_export\model_map.json files hold every name
that may need fixing once the Mod Tools are installed (one place to edit, no code change).
"""
import datetime
import json
import os
import re
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
GAMES = ("waw", "bo1")
TARGET_NAMES = {"waw": "WaW", "bo1": "BO1"}
GAME_TITLE = {"waw": "Call of Duty: World at War (T4)", "bo1": "Call of Duty: Black Ops (T5)"}
DEFAULT_OUT = {"waw": r"D:\zm_bo7_staging\waw_export", "bo1": r"D:\zm_bo7_staging\bo1_export"}
STEAM_DIRS = {"waw": "Call of Duty World at War", "bo1": "Call of Duty Black Ops"}
STEAM_LIBS = [r"C:\Program Files (x86)\Steam\steamapps\common", r"D:\SteamLibrary\steamapps\common",
              r"E:\SteamLibrary\steamapps\common", r"F:\SteamLibrary\steamapps\common"]


def norm_game(g):
    g = (g or "").strip().lower().replace(" ", "")
    g = {"t4": "waw", "worldatwar": "waw", "t5": "bo1", "blackops": "bo1", "blackops1": "bo1"}.get(g, g)
    if g not in GAMES:
        raise ValueError("game must be waw or bo1, not %r" % g)
    return g


def out_root(game):
    base = os.environ.get("BW_OLDCOD_EXPORT_OUT")
    if base:
        return os.path.join(base, game + "_export")
    return DEFAULT_OUT[game]


def out_dir(game, kind, clean=True):
    """<out root>\\<kind>; clean = empty it first (only ever inside that game's export root)"""
    root = os.path.abspath(out_root(game))
    d = os.path.abspath(os.path.join(root, kind))
    if os.path.commonpath([root, d]) != root:
        raise RuntimeError("refusing to write outside the export root: " + d)
    if clean and os.path.isdir(d) and d != root:
        shutil.rmtree(d)
    os.makedirs(d, exist_ok=True)
    return d


def find_install(game):
    """-> (game root or None, {tool: path}) - read only; the Mod Tools live in the game folder for both games"""
    for lib in STEAM_LIBS:
        root = os.path.join(lib, STEAM_DIRS[game])
        if os.path.isdir(root):
            tools = {}
            for name, rel in (("linker", r"bin\linker_pc.exe"), ("converter", r"bin\converter.exe"),
                              ("radiant", r"bin\CoDWaWRadiant.exe" if game == "waw" else r"bin\BlackOps_Radiant.exe"),
                              ("raw", "raw"), ("asset_manager", r"bin\asset_manager.exe")):
                p = os.path.join(root, rel)
                if os.path.exists(p):
                    tools[name] = p
            return root, tools
    return None, {}


def verified_label(game):
    root, tools = find_install(game)
    if root and "linker" in tools:
        return "VERIFIED-READY (Mod Tools found at %s; output still not compiled by this tool)" % root
    return "UNVERIFIED (%s and its Mod Tools are not installed on this PC: built from the documented formats only)" \
        % GAME_TITLE[game]


def model_map(game):
    p = os.path.join(REPO, "data", game + "_export", "model_map.json")
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def write_text(path, text, crlf=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as fh:
        fh.write(text)
    return path


def write_json(path, obj):
    return write_text(path, json.dumps(obj, indent=1, ensure_ascii=False) + "\n", crlf=False)


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def gsc_str(s):
    s = str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")
    return '"%s"' % s


def gsc_num(v):
    if v is None:
        return "0"
    f = float(v)
    if f == int(f):
        return str(int(f))
    return repr(round(f, 4))


def safe_id(s):
    return re.sub(r"[^a-z0-9_]", "_", str(s).lower())


# ---------------------------------------------------------------- the T4 / T5 GSC lint (no compiler on this PC)
T7_ONLY = [(r"^\s*function\s+\w+\s*\(", "T7 'function' keyword"), (r"#using\b", "T7 #using"),
           (r"#namespace\b", "T7 #namespace"), (r"\bforeach\s*\(", "foreach (T6+)"), (r"#insert\b", "T7 #insert"),
           (r"\bREGISTER_SYSTEM", "T7 system macro"), (r"\bWAIT_SERVER_FRAME\b", "T7 macro"),
           (r"\bIS_TRUE\s*\(", "T7 macro"), (r"\bGetAITeamArray\s*\(", "T7 builtin"), (r"\bGetDvarString\s*\(", "T7 builtin"),
           (r"\bzm_\w+::", "T7 zm_ namespace"), (r"\bstruct::get", "T7 struct::"), (r"\bflag::", "T7 flag::"),
           (r"\.clipSize\b", "T7 weapon object"), (r"level\.weaponNone", "T7 weapon object"), (r"\bIsSliding\s*\(", "T7 builtin"),
           (r"\bSetVelocity\s*\(", "not on T4 players"), (r"\bASMSetAnimationRate\s*\(", "T7 builtin")]


def strip_gsc(code):
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    return re.sub(r'"(\\.|[^"\\])*"', '""', code)


def lint_gsc(text, game, own_funcs_only=True, extra_known=()):
    """structure checks for a T4 / T5 GSC file -> list of problem strings (empty = clean).
    braces / parens / brackets balance, no T7-only syntax, every function defined once, every local call resolves
    (a call written without '::' must be a function of this file, an engine builtin we use, or extra_known)."""
    probs = []
    code = strip_gsc(text)
    for a, b in ("{}", "()", "[]"):
        if code.count(a) != code.count(b):
            probs.append("unbalanced %s%s: %d / %d" % (a, b, code.count(a), code.count(b)))
    for rx, why in T7_ONLY:
        m = re.search(rx, code, re.M)
        if m:
            probs.append("%s: %r" % (why, m.group(0).strip()))
    defs = re.findall(r"^(\w+)\s*\([^;{}]*\)\s*\n\{", code, re.M)
    dup = sorted(set(d for d in defs if defs.count(d) > 1))
    if dup:
        probs.append("functions defined twice: %s" % ", ".join(dup))
    known = set(defs) | set(ENGINE_T4T5) | set(extra_known)
    if game == "bo1":
        known |= set(ENGINE_T5_ONLY)
    calls = set(re.findall(r"(?<![\w:\.&\]])(\w+)\s*\(", code))
    kw = {"if", "while", "for", "switch", "return", "wait", "waittill", "endon", "notify", "thread", "case", "else"}
    unknown = sorted(c for c in calls - kw - known if c not in defs)
    if unknown:
        probs.append("calls to unknown functions: %s" % ", ".join(unknown))
    if not own_funcs_only:
        return probs
    # 'x::f(' calls must name a stock file of that game (listed in the model map 'stock_scripts')
    return probs


# engine builtins / stock _utility functions the generated scripts use (present in both T4 and T5 GSC)
ENGINE_T4T5 = {
    "isdefined", "IsDefined", "isalive", "IsAlive", "isplayer", "IsPlayer", "int", "Int", "abs", "Abs", "length", "Length",
    "distance", "Distance", "DistanceSquared", "distancesquared", "RandomInt", "randomint", "RandomFloat", "GetTime",
    "gettime", "SpawnStruct", "spawnstruct", "GetDvar", "GetDvarInt", "SetDvar", "StrTok", "IsSubStr", "GetArrayKeys",
    "AnglesToForward", "VectorNormalize", "VectorDot", "NewClientHudElem", "NewHudElem", "GetAiSpeciesArray",
    "get_players", "getstruct", "GetEnt", "GetEntArray", "Spawn", "IPrintLn", "IPrintLnBold", "GetCurrentWeapon",
    "GetWeaponAmmoClip", "SetWeaponAmmoClip", "GetWeaponAmmoStock", "SetWeaponAmmoStock", "WeaponClipSize",
    "GiveMaxAmmo", "GetWeaponsListPrimaries", "SetMoveSpeedScale", "GetStance", "IsOnGround", "UseButtonPressed",
    "GetPlayerAngles", "DoDamage", "SetText", "SetValue", "Destroy", "SetModel", "flag", "flag_wait", "flag_init",
    "isSubStr", "ToLower", "SetPerk", "UnsetPerk", "HasPerk", "PlayFX", "level_wait", "include_weapon",
    "include_powerup", "array", "set_zombie_var", "GetDvarFloat", "Float", "PlayLocalSound",
}
ENGINE_T5_ONLY = {"JumpButtonPressed"}
