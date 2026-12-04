r"""t6iw_target.py - shared bits for the PRIVATE-SERVER / OFFLINE script-mod targets (12-01, claude-plutonium-iw4x):

    bo2   Black Ops II zombies on Plutonium T6        -> D:\zm_bo7_staging\bo2_plutonium_export
    iw4x  Modern Warfare 2 (2009) on IW4x              -> D:\zm_bo7_staging\iw4x_export
    iw5   Modern Warfare 3 (2011) on Plutonium IW5     -> D:\zm_bo7_staging\plutonium_iw5_export

These clients load plain-text GSC from a scripts folder (no Mod Tools, no linker):
    Plutonium T6 : %LOCALAPPDATA%\Plutonium\storage\t6\scripts\zm\<name>.gsc   (zombies; init() / main() run by the client)
    Plutonium IW5: %LOCALAPPDATA%\Plutonium\storage\iw5\scripts\<name>.gsc     (multiplayer / survival)
    IW4x         : <MW2 folder>\userraw\scripts\<name>.gsc                    (multiplayer)
They are private-server / offline clients with their own servers. NEVER write anything for games with online
anti-cheat (BO4, Cold War, Vanguard, MW2019+, BO6 / BO7 online): GAMES below is the full list and it stays closed.

Backends that use this module:
    tools\menu_t6iw_backend.py   Menu Maker layout -> GSC HUD menu (bo2 / iw4x / iw5)
    tools\perk_t6_gen.py         Perk / Augment Maker -> BO2 zombies perk script (the T5 engine moved to T6)
    tools\zm_t6_gen.py           Mystery Box list + Rounds + map add-ons (wall-buys / perk spots) on stock BO2 maps
    tools\iw_mods_gen.py         MW2 / MW3: perks-as-buffs + a small wave-survival script

Never runs a game, never downloads or installs anything, never writes into a game / Plutonium / IW4x folder.
UNVERIFIED unless find_install() sees the client: on 2026-12-01 neither Plutonium nor IW4x (nor BO2 / MW2 / MW3) is on
this PC, so every script here passed only the structure lint below (no compiler / game run).
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import oldcod_target as OT  # noqa: E402  (write_text / write_json / gsc_str / gsc_num / safe_id / stamp / strip_gsc)

GAMES = ("bo2", "iw4x", "iw5")
TARGET_NAMES = {"bo2": "BO2 (Plutonium T6)", "iw4x": "MW2 (IW4x)", "iw5": "MW3 (Plutonium IW5)"}
GAME_TITLE = {"bo2": "Call of Duty: Black Ops II zombies on Plutonium T6",
              "iw4x": "Call of Duty: Modern Warfare 2 (2009) on IW4x",
              "iw5": "Call of Duty: Modern Warfare 3 (2011) on Plutonium IW5"}
DEFAULT_OUT = {"bo2": r"D:\zm_bo7_staging\bo2_plutonium_export", "iw4x": r"D:\zm_bo7_staging\iw4x_export",
               "iw5": r"D:\zm_bo7_staging\plutonium_iw5_export"}
# where the owner copies the .gsc files (README text only - this tool never writes there)
SCRIPT_DIR = {"bo2": r"%LOCALAPPDATA%\Plutonium\storage\t6\scripts\zm",
              "iw4x": r"<MW2 folder>\userraw\scripts",
              "iw5": r"%LOCALAPPDATA%\Plutonium\storage\iw5\scripts"}
# games this module will never target (online anti-cheat) - a guard for callers that pass free text
BLOCKED = ("bo4", "coldwar", "cw", "vanguard", "vg", "mw2019", "mw19", "mw2022", "mw3_2023", "mw2023", "bo6", "bo7",
           "warzone", "mwii", "mwiii")
ALIASES = {"t6": "bo2", "plutonium_t6": "bo2", "plutoniumt6": "bo2", "blackops2": "bo2", "bo2(plutoniumt6)": "bo2",
           "iw4": "iw4x", "mw2": "iw4x", "mw2(iw4x)": "iw4x", "mw2009": "iw4x",
           "plutonium_iw5": "iw5", "plutoniumiw5": "iw5", "mw3": "iw5", "mw3(plutoniumiw5)": "iw5", "mw32011": "iw5"}


def norm_game(g):
    g = (g or "").strip().lower().replace(" ", "")
    if g in BLOCKED:
        raise ValueError("%r has online anti-cheat: no script mods for it, ever" % g)
    g = ALIASES.get(g, g)
    if g not in GAMES:
        raise ValueError("game must be bo2, iw4x or iw5, not %r" % g)
    return g


def out_root(game):
    base = os.environ.get("BW_T6IW_EXPORT_OUT")
    if base:
        return os.path.join(base, os.path.basename(DEFAULT_OUT[game]))
    return DEFAULT_OUT[game]


def out_dir(game, kind, clean=True):
    """<out root>\\<kind>; clean = empty it first (only ever inside that game's export root)"""
    import shutil
    root = os.path.abspath(out_root(game))
    d = os.path.abspath(os.path.join(root, kind))
    if os.path.commonpath([root, d]) != root or d == root:
        raise RuntimeError("refusing to write outside the export root: " + d)
    if clean and os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d, exist_ok=True)
    return d


def _iw4x_dirs():
    libs = list(OT.STEAM_LIBS)
    cands = [os.path.join(lib, n) for lib in libs for n in ("Call of Duty Modern Warfare 2", "IW4x", "iw4x")]
    cands += [r"C:\Games\IW4x", r"D:\Games\IW4x", r"C:\IW4x", r"D:\IW4x", os.path.join(os.environ.get("LOCALAPPDATA", ""), "IW4x")]
    return cands


def find_install(game):
    """-> (client folder or None, what was found) - READ ONLY (os.path checks, nothing is opened or run)"""
    game = norm_game(game)
    if game in ("bo2", "iw5"):
        root = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Plutonium")
        sub = os.path.join(root, "storage", "t6" if game == "bo2" else "iw5")
        if os.path.isdir(sub):
            return sub, {"plutonium": root, "storage": sub}
        return None, {}
    for d in _iw4x_dirs():
        if os.path.isfile(os.path.join(d, "iw4x.exe")) or os.path.isfile(os.path.join(d, "iw4x.dll")):
            return d, {"iw4x": d}
    return None, {}


def verified_label(game):
    root, _ = find_install(game)
    if root:
        return ("CLIENT FOUND at %s - output still NOT run in game by this tool (copy it there yourself, then test)" % root)
    return ("UNVERIFIED (%s is not installed on this PC: written from the public GSC conventions of that client, "
            "checked by the Blackwing structure lint only)" % GAME_TITLE[game])


def model_map(game):
    import json
    with open(os.path.join(REPO, "data", "%s_export" % ("bo2_plutonium" if game == "bo2" else game), "model_map.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


write_text, write_json, gsc_str, gsc_num, safe_id, stamp = (OT.write_text, OT.write_json, OT.gsc_str, OT.gsc_num,
                                                           OT.safe_id, OT.stamp)

# ---------------------------------------------------------------- structure lint (no T6 / IW4 / IW5 compiler on this PC)
T7_ONLY = [(r"^\s*function\s+\w+\s*\(", "T7 'function' keyword"), (r"#using\b", "T7 #using"),
           (r"#namespace\b", "T7 #namespace"), (r"#insert\b", "T7 #insert"), (r"\bREGISTER_SYSTEM", "T7 system macro"),
           (r"\bIS_TRUE\s*\(", "T7 macro"), (r"\bzm_\w+::", "T7 zm_ namespace"), (r"\bstruct::get", "T7 struct::"),
           (r"\bflag::", "T7 flag::"), (r"level\.weaponNone", "T7 weapon object")]
OLD_ZM = [(r"maps[\\/]_zombiemode", "T4/T5 zombiemode path (T6 is maps\\mp\\zombies\\_zm*)"),
          (r"maps[\\/]_laststand", "T4/T5 laststand path"), (r"#include\s+maps[\\/]_utility", "SP maps\\_utility (use maps\\mp\\_utility)")]

BUILTINS = {
    "isdefined", "isalive", "isplayer", "int", "abs", "length", "distance", "distancesquared", "randomint", "randomfloat",
    "gettime", "spawnstruct", "getdvar", "getdvarint", "getdvarfloat", "setdvar", "strtok", "issubstr", "getarraykeys",
    "anglestoforward", "vectornormalize", "vectordot", "newclienthudelem", "newhudelem", "getentarray", "getent", "spawn",
    "iprintln", "iprintlnbold", "getcurrentweapon", "getweaponammoclip", "setweaponammoclip", "getweaponammostock",
    "setweaponammostock", "weaponclipsize", "givemaxammo", "getweaponslistprimaries", "setmovespeedscale", "getstance",
    "isonground", "usebuttonpressed", "attackbuttonpressed", "adsbuttonpressed", "meleebuttonpressed", "getplayerangles",
    "dodamage", "settext", "setvalue", "destroy", "setmodel", "setperk", "unsetperk", "hasperk", "playfx", "array",
    "float", "playlocalsound", "giveweapon", "takeweapon", "switchtoweapon", "hasweapon", "fadeovertime", "moveovertime",
    "setshader", "sethintstring", "setcursorhint", "clearalltextafterhudelem", "tolower", "getweaponslist", "bullettrace",
    "getplayers", "get_players", "getstruct", "getstructarray", "flag", "flag_wait", "flag_init", "flag_set", "setpoint",
    "freezecontrols", "disableweapons", "enableweapons", "suicide", "jumpbuttonpressed", "getaispeciesarray",
    "include_weapon", "set_zombie_var", "notifyonplayercommand", "addtestclient", "isai", "gettagorigin", "getentnum",
    "setclientdvar", "allclientsprint", "stopmovingonground", "wait_network_frame", "getweaponmodel", "ceil", "floor",
    "setcursorhint", "triggerenable", "enableinvulnerability", "disableinvulnerability", "getteamscore",
    "maps", "level_wait", "actionslotonebuttonpressed", "actionslottwobuttonpressed", "actionslotthreebuttonpressed",
    "actionslotfourbuttonpressed", "stancebuttonpressed", "secondaryoffhandbuttonpressed", "fragbuttonpressed",
    "isbot", "gettime", "logprint", "setlowermessage", "hidepart", "precacheshader", "precachestring", "precachemodel",
}


def lint_gsc(text, game, extra_known=()):
    """structure checks for a T6 / IW4 / IW5 GSC file -> problem strings (empty = clean): balanced {} () [],
    no T7-only syntax, (bo2) no T4/T5 zombiemode paths, (iw4x / iw5) no foreach (IW4 / IW5 GSC has none),
    every function defined once, every bare call resolves, every #include is a maps\\mp\\... or common_scripts\\... file."""
    game = norm_game(game)
    probs = []
    code = OT.strip_gsc(text)
    for a, b in ("{}", "()", "[]"):
        if code.count(a) != code.count(b):
            probs.append("unbalanced %s%s: %d / %d" % (a, b, code.count(a), code.count(b)))
    rules = list(T7_ONLY) + (OLD_ZM if game == "bo2" else [])
    if game in ("iw4x", "iw5"):
        rules.append((r"\bforeach\s*\(", "foreach is T6+ (IW4 / IW5 GSC has none)"))
        rules.append((r"maps[\\/]mp[\\/]zombies", "zombie script path in an IW game"))
    for rx, why in rules:
        m = re.search(rx, code, re.M)
        if m:
            probs.append("%s: %r" % (why, m.group(0).strip()))
    for inc in re.findall(r"#include\s+([^;\s]+)\s*;", code):
        if not re.match(r"(maps[\\/]mp[\\/]|common_scripts[\\/])", inc):
            probs.append("include outside maps\\mp\\ / common_scripts\\: %s" % inc)
    defs = re.findall(r"^(\w+)\s*\([^;{}]*\)\s*\n\{", code, re.M)
    dup = sorted(set(d for d in defs if defs.count(d) > 1))
    if dup:
        probs.append("functions defined twice: %s" % ", ".join(dup))
    known = {d.lower() for d in defs} | BUILTINS | {k.lower() for k in extra_known}
    calls = set(re.findall(r"(?<![\w:\.&\]])(\w+)\s*\(", code))
    kw = {"if", "while", "for", "foreach", "switch", "return", "wait", "waittill", "endon", "notify", "thread", "case",
          "else", "waittillframeend"}
    unknown = sorted(c for c in calls if c.lower() not in kw and c.lower() not in known)
    if unknown:
        probs.append("calls to unknown functions: %s" % ", ".join(unknown))
    if not re.search(r"^init\s*\(\s*\)\s*\n\{", code, re.M) and not re.search(r"^main\s*\(\s*\)\s*\n\{", code, re.M):
        probs.append("no init() / main(): the client would never start this script")
    return probs
