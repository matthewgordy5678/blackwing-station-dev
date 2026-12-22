r"""Blackwing Class Maker - create-a-class / loadouts for every Call of Duty target (12-01, claude-class-maker).
The window is tools\class_maker.pyw. Data: data\classes\classes.json.

A class = name, icon, primary + secondary gun (Gun Tool keys incl. BO7 rarity + attachments where the game has them),
lethal + tactical, perks (our 215 + stock), field upgrade + ammo mod (our 18 / 10), starting points / armor plates,
optional hero, map restrictions. Options: mode "lock" (the class only sets the FIRST spawn's loadout) or "refill"
(given again on every respawn); spawn_pick = each player may cycle the class (+actionslot 3) for a few seconds at spawn.

    {"version": 1,
     "options": {"mode": "lock" | "refill", "spawn_pick": true, "pick_seconds": 8, "replace_start": true, "equip": false},
     "classes": [{"id", "name", "icon",
                  "primary":   {"gun": "<gun key> | bo7:<stem>", "rarity": 0..4, "attachments": ["reflex", ...]},
                  "secondary": {...},
                  "lethal": "frag|sticky|molotov|knife|mine|c4|", "tactical": "decoy|flash|stun|smoke|emp|trophy|",
                  "perks": ["<our perk id>", ...], "perk_level": 1..6, "stock_perks": ["juggernog", ...],
                  "field_upgrade": 0..18, "ammo_mod": 0..10, "points": 0..100000, "armor": 0..3, "hero": -1 | idx,
                  "maps": {"mode": "all" | "only" | "except", "list": ["mustafar", "zm_tomb", "mp_rust", ...]}}]}

Targets (keys of tools\game_targets.py; data\game_targets.json is read when it exists):
    bo7   Kronos: a block injected into a STAGED copy of zm_blackwing_weapons.gsc (no new script file) + the same
          block as a template patch for tools\bo3_weapons_to_bo7_template.gsc; acts compile (GetZero 0) + GSC pool check.
          Never installs: main Claude copies it (README).
    bo3   T7: scripts\zm\zm_bw_classes.gsc (REGISTER_SYSTEM, on_spawned give) - menu rows = Menu Maker BO3 output
    waw / bo1   maps\_zm_bw_classes.gsc (T4 / T5 zombiemode) - menu rows = Menu Maker WaW / BO1 output
    bo2   Plutonium T6: scripts\zm\bw_classes.gsc (zombies) + scripts\mp\bw_classes.gsc (multiplayer, "+att" names)
    iw4x / iw5   scripts\bw_classes.gsc (multiplayer + survival) + classtable_presets.csv (statsTable style reference)
    cod4  mods\blackwing\maps\mp\gametypes\_bw_classes.gsc + mp\classtable_bw.csv (statsTable style reference)
Every non-BO7 output is UNVERIFIED unless the game is installed (structure lint only, never run by this tool).

CLI:
    py -3.12 tools\class_core.py check
    py -3.12 tools\class_core.py build <game|all> [--no-pool] [--data f.json]    last line "RESULT <json>"
    py -3.12 tools\class_core.py menu [--apply]        CLASSES rows for the F7 Menu Maker layout (apply = write, edit_lock)
Env (tests): BW_CLASS_OUT (output root, default D:\zm_bo7_staging\classes), BW_CLASS_NO_POOL=1, BW_CLASS_NO_COMPILE=1,
BW_CLASS_WEAPONS_GSC (base zm_blackwing_weapons.gsc), BW_CLASS_LAYOUT (menu layout json).
"""
import glob
import copy
import datetime
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
REPO = os.path.dirname(HERE)
DATA_JSON = os.path.join(REPO, "data", "classes", "classes.json")
PERKS_JSON = os.path.join(REPO, "data", "perks", "perks.json")
FIELD_JSON = os.path.join(REPO, "data", "perks", "items_field.json")
AMMO_JSON = os.path.join(REPO, "data", "perks", "items_ammo.json")
HEROES_JSON = os.path.join(REPO, "data", "characters", "characters.json")
WEAPONS_JSON = os.path.join(REPO, "data", "weapons_map.json")
BO3_WMAP = os.path.join(REPO, "data", "bo3_export", "weapon_map.json")
TARGETS_JSON = os.path.join(REPO, "data", "game_targets.json")
LOCK_OWNER = "claude-class-maker"
TEMPLATE_GSC = os.path.join(HERE, "bo3_weapons_to_bo7_template.gsc")
HOOK_AFTER = "    level thread bw_gt_loop();\n"
HOOK_LINE = "    level thread bw_cl_main();   // 12-01 CLASS MAKER (tools\\class_core.py)\n"
BLOCK_BEGIN = "// ===== BEGIN CLASS MAKER (tools\\class_core.py) ====="
BLOCK_END = "// ===== END CLASS MAKER ====="


def out_root():
    return os.environ.get("BW_CLASS_OUT") or r"D:\zm_bo7_staging\classes"


# ------------------------------------------------------------------------------------------------ targets
GAMES = ("bo7", "bo3", "waw", "bo1", "bo2", "iw4x", "iw5", "cod4")
FALLBACK_LABEL = {"bo7": "BO7 (Kronos)", "bo3": "BO3", "waw": "WaW", "bo1": "BO1", "bo2": "BO2 (Plutonium T6)",
                  "iw4x": "MW2 (IW4x)", "iw5": "MW3 (Plutonium IW5)", "cod4": "CoD4"}
KIND = {"bo7": "zm", "bo3": "zm", "waw": "zm", "bo1": "zm", "bo2": "zm+mp", "iw4x": "mp", "iw5": "mp", "cod4": "mp"}
STEAM_DIRS = {"bo3": "Call of Duty Black Ops III", "waw": "Call of Duty World at War", "bo1": "Call of Duty Black Ops",
              "bo2": "Call of Duty Black Ops II", "iw4x": "Call of Duty Modern Warfare 2",
              "iw5": "Call of Duty Modern Warfare 3", "cod4": "Call of Duty 4"}
STEAM_LIBS = [r"C:\Program Files (x86)\Steam\steamapps\common", r"D:\SteamLibrary\steamapps\common",
              r"E:\SteamLibrary\steamapps\common", r"F:\SteamLibrary\steamapps\common"]


def game_targets():
    """data\\game_targets.json (claude-cod-coverage) when it exists -> {key: label}; else the built-in list"""
    out = dict(FALLBACK_LABEL)
    try:
        with open(TARGETS_JSON, encoding="utf-8-sig") as fh:
            d = json.load(fh)
        for k, t in (d.get("targets") or {}).items():
            if k in out and isinstance(t, dict) and t.get("label"):
                out[k] = t["label"]
    except (OSError, ValueError, AttributeError):
        pass
    return out


def installed(game):
    if game == "bo7":
        return os.path.isdir(kronos_dir())
    if game == "bo2" and os.path.isdir(os.path.expandvars(r"%LOCALAPPDATA%\Plutonium")):
        return True
    d = STEAM_DIRS.get(game)
    return bool(d) and any(os.path.isdir(os.path.join(lib, d)) for lib in STEAM_LIBS)


def verified_label(game):
    if game == "bo7":
        return "BO7 Kronos: compiled by acts (GetZero check) + GSC pool check; not run in game by this tool"
    if installed(game):
        return "GAME FOUND on this PC - output still NOT run in game by this tool (copy it in and test)"
    return ("UNVERIFIED (%s is not installed on this PC: written from the public script conventions, structure lint only)"
            % game_targets().get(game, game))


def kronos_dir():
    try:
        import bw_paths
        return bw_paths.kronos()
    except Exception:  # noqa: BLE001
        return os.path.join(os.path.dirname(REPO), "cod25", "kronos")


# ------------------------------------------------------------------------------------------------ catalogues
def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def perks():
    """[{id, name, idx, cat}] our 215 perks"""
    d = load_json(PERKS_JSON, {}) or {}
    return [{"id": p["id"], "name": p["name"], "idx": p.get("idx", i), "cat": p.get("cat", "")}
            for i, p in enumerate(d.get("perks") or []) if p.get("id") and not p.get("hidden")]


def field_upgrades():
    d = load_json(FIELD_JSON, {}) or {}
    return [(0, "None")] + [(int(i["n"]), i["name"]) for i in d.get("items") or [] if "n" in i]


def ammo_mods():
    d = load_json(AMMO_JSON, {}) or {}
    return [(0, "None")] + [(int(i["n"]), i["name"]) for i in d.get("items") or [] if "n" in i]


def heroes():
    d = load_json(HEROES_JSON, {}) or {}
    out = [(-1, "(no hero - keep the player's pick)")]
    for h in d.get("heroes") or []:
        r = h.get("row") or {}
        if "idx" in h and r.get("name"):
            out.append((int(h["idx"]), r["name"]))
    return out


CLS_LETTER = {"ar": "ar", "sm": "smg", "sh": "shotgun", "lm": "lmg", "sn": "sniper", "pi": "pistol", "la": "launcher",
              "dm": "sniper", "sl": "special", "me": "melee", "ww": "wonder"}
BO3_CLASS_WORD = {"rifle": "ar", "smg": "smg", "spread": "shotgun", "shotgun": "shotgun", "mg": "lmg", "lmg": "lmg",
                  "sniper": "sniper", "pistol": "pistol", "launcher": "launcher", "special": "special", "melee": "melee",
                  "ww": "wonder", "box": "ar"}


_GUNS = {}


def guns():
    """cached by the weapons_map.json time (see _guns)"""
    try:
        k = os.path.getmtime(WEAPONS_JSON)
    except OSError:
        k = 0
    if _GUNS.get("k") != k:
        _GUNS["d"] = _guns()
        _GUNS["k"] = k
    return copy.deepcopy(_GUNS["d"])


def _guns():
    """{gun id: {id, name, cls (generic class word), bo3_id, ww, star_wars}} - the Gun Tool catalogue (box_maker_core)
    when it loads, else data\\weapons_map.json"""
    out = {}
    try:
        import box_maker_core as B
        for gid, g in B.catalog().items():
            out[gid] = {"id": gid, "name": g["name"], "cls": CLS_LETTER.get(g.get("cls") or "", "ar"),
                        "bo3_id": g.get("bo3_id", ""), "ww": bool(g.get("is_ww")), "star_wars": bool(g.get("star_wars")),
                        "verified": g.get("verified", "")}
        if out:
            return out
    except Exception:  # noqa: BLE001  (the generator missing: the plain data)
        pass
    d = load_json(WEAPONS_JSON, {}) or {}
    for g in d.get("guns") or []:
        if g.get("status") != "mapped" or "gsc_index" not in g:
            continue
        cls = CLS_LETTER.get(g.get("bo7_class") or "") or BO3_CLASS_WORD.get(g.get("bo3_class") or "", "ar")
        out[g["key"]] = {"id": g["key"], "name": g.get("our_name") or g["key"], "cls": cls, "bo3_id": g.get("bo3_id", ""),
                         "ww": g.get("group") == "ww", "star_wars": g.get("group") in ("sw", "saber"), "verified": ""}
    return out


# per-game equipment (generic key -> weapon name). BO7 names are candidates (weaponexists guard in game): UNVERIFIED.
LETHAL_KEYS = ("", "frag", "sticky", "molotov", "knife", "mine", "c4")
TACTICAL_KEYS = ("", "decoy", "flash", "stun", "smoke", "emp", "trophy")
EQUIP = {
    "bo7": {"frag": "frag_grenade_zm,sat_eq_frag_zm,eq_frag_grenade", "sticky": "semtex_zm,sat_eq_semtex_zm",
            "molotov": "molotov_zm,sat_eq_molotov_zm", "knife": "throwing_knife_zm,sat_eq_throwing_knife_zm",
            "mine": "claymore_zm,sat_eq_claymore_zm", "decoy": "decoy_grenade_zm,sat_eq_decoy_zm",
            "stun": "stun_grenade_zm,sat_eq_stun_zm", "smoke": "smoke_grenade_zm", "emp": "emp_grenade_zm"},
    "bo3": {"frag": "frag_grenade", "sticky": "sticky_grenade", "mine": "bouncingbetty", "decoy": "cymbal_monkey",
            "emp": "emp_grenade"},
    "waw": {"frag": "stielhandgranate", "molotov": "molotov"},
    "bo1": {"frag": "frag_grenade_zm", "sticky": "sticky_grenade_zm", "mine": "claymore_zm", "decoy": "zombie_cymbal_monkey"},
    "bo2": {"frag": "frag_grenade_zm", "sticky": "sticky_grenade_zm", "mine": "claymore_zm", "decoy": "cymbal_monkey_zm",
            "emp": "emp_grenade_zm"},
    "bo2mp": {"frag": "frag_grenade_mp", "sticky": "sticky_grenade_mp", "knife": "hatchet_mp", "mine": "claymore_mp",
              "c4": "satchel_charge_mp", "flash": "flash_grenade_mp", "stun": "concussion_grenade_mp",
              "smoke": "willy_pete_mp", "emp": "emp_grenade_mp", "trophy": "trophy_system_mp"},
    "iw4x": {"frag": "frag_grenade_mp", "sticky": "semtex_mp", "knife": "throwingknife_mp", "mine": "claymore_mp",
             "c4": "c4_mp", "flash": "flash_grenade_mp", "stun": "concussion_grenade_mp", "smoke": "smoke_grenade_mp"},
    "iw5": {"frag": "frag_grenade_mp", "sticky": "semtex_mp", "knife": "throwingknife_mp", "mine": "bouncingbetty_mp",
            "c4": "c4_mp", "flash": "flash_grenade_mp", "stun": "concussion_grenade_mp", "smoke": "smoke_grenade_mp",
            "emp": "emp_grenade_mp", "trophy": "trophy_mp"},
    "cod4": {"frag": "frag_grenade_mp", "mine": "claymore_mp", "c4": "c4_mp", "flash": "flash_grenade_mp",
             "stun": "concussion_grenade_mp", "smoke": "smoke_grenade_mp"},
}
# stock perks: generic key -> specialty per game ("" = that game has none)
STOCK_PERKS = {
    "juggernog": {"bo7": "specialty_juggernog", "bo3": "specialty_armorvest", "waw": "specialty_armorvest",
                  "bo1": "specialty_armorvest", "bo2": "specialty_armorvest"},
    "quick_revive": {"bo7": "specialty_quickrevive", "bo3": "specialty_quickrevive", "waw": "specialty_quickrevive",
                     "bo1": "specialty_quickrevive", "bo2": "specialty_quickrevive"},
    "speed_cola": {"bo7": "specialty_speedcola", "bo3": "specialty_fastreload", "waw": "specialty_fastreload",
                   "bo1": "specialty_fastreload", "bo2": "specialty_fastreload", "iw4x": "specialty_fastreload",
                   "iw5": "specialty_fastreload"},
    "double_tap": {"bo3": "specialty_doubletap2", "waw": "specialty_rof", "bo1": "specialty_rof", "bo2": "specialty_rof",
                   "cod4": "specialty_rof"},
    "staminup": {"bo7": "specialty_staminup", "bo3": "specialty_staminup", "bo1": "specialty_longersprint",
                 "bo2": "specialty_longersprint", "iw4x": "specialty_marathon", "iw5": "specialty_longersprint"},
    "deadshot": {"bo7": "specialty_deadshot", "bo3": "specialty_deadshot", "bo1": "specialty_deadshot",
                 "bo2": "specialty_deadshot", "iw4x": "specialty_bulletaccuracy", "iw5": "specialty_bulletaccuracy",
                 "cod4": "specialty_bulletaccuracy"},
    "phd": {"bo7": "specialty_phd_flopper", "bo3": "specialty_phdflopper", "bo1": "specialty_flakjacket",
            "bo2": "specialty_flakjacket", "cod4": "specialty_explosivedamage"},
    "mule_kick": {"bo3": "specialty_additionalprimaryweapon", "bo1": "specialty_additionalprimaryweapon",
                  "bo2": "specialty_additionalprimaryweapon", "iw4x": "specialty_onemanarmy"},
    "electric_cherry": {"bo3": "specialty_electriccherry", "bo2": "specialty_grenadepulldeath"},
    "widows_wine": {"bo3": "specialty_widowswine"},
    "tombstone": {"bo7": "specialty_tombstone", "bo2": "specialty_scavenger"},
    "vulture": {"bo7": "specialty_vulture_aid", "bo2": "specialty_nomotionsensor"},
    "whos_who": {"bo2": "specialty_finalstand"},
    "death_perception": {"bo7": "specialty_death_perception"},
    "elemental_pop": {"bo7": "specialty_elemental_pop"},
    "scavenger": {"iw4x": "specialty_scavenger", "iw5": "specialty_scavenger", "bo2mp": "specialty_scavenger"},
    "lightweight": {"iw4x": "specialty_lightweight", "iw5": "specialty_lightweight", "bo2mp": "specialty_movefaster"},
    "stopping_power": {"iw4x": "specialty_bulletdamage", "cod4": "specialty_bulletdamage"},
    "hardline": {"iw4x": "specialty_hardline", "iw5": "specialty_hardline"},
    "ghost": {"iw4x": "specialty_coldblooded", "iw5": "specialty_coldblooded", "bo2mp": "specialty_nottargetedbyairsupport"},
    "ninja": {"iw4x": "specialty_heartbreaker", "iw5": "specialty_quieter", "bo2mp": "specialty_quieter",
              "cod4": "specialty_quieter"},
    "steady_aim": {"iw4x": "specialty_bulletaccuracy", "iw5": "specialty_steadyaimpro", "bo2mp": "specialty_fastads"},
    "fast_hands": {"iw4x": "specialty_quickdraw", "iw5": "specialty_quickdraw", "bo2mp": "specialty_fastweaponswitch",
                   "cod4": "specialty_fastreload"},
    "juggernaut_mp": {"cod4": "specialty_armorvest"},
}
STOCK_KEYS = tuple(STOCK_PERKS)
ATTACHMENTS = {
    "bo7": [],    # data only: BO7 gives each gun its default attachments (no proven attachment call)
    "bo3": ["reflex", "holo", "acog", "dualoptic", "ir", "extbarrel", "extclip", "fastreload", "fmj", "grip", "quickdraw",
            "rf", "stalker", "steadyaim", "suppressed", "damage", "swayreduc"],
    "waw": [], "bo1": [],
    "bo2": ["reflex", "holo", "acog", "dualoptic", "ir", "extbarrel", "extclip", "fastads", "fmj", "grip", "dualclip", "rf",
            "stalker", "steadyaim", "silencer", "sf", "mms", "vzoom", "rangefinder", "is"],
    "iw4x": ["reflex", "acog", "eotech", "thermal", "silencer", "fmj", "xmags", "heartbeat", "gl", "shotgun", "akimbo", "rof",
             "tactical"],
    "iw5": ["reflex", "acog", "eotech", "thermal", "hybrid", "silencer", "xmags", "heartbeat", "gl", "shotgun", "rof",
            "grip", "akimbo", "tactical", "vzscope", "hamrhybrid"],
    "cod4": ["reflex", "acog", "silencer", "gl", "grip"],
}
MAX_ATT = {"bo3": 5, "bo2": 3, "iw4x": 2, "iw5": 2, "cod4": 1}
RARITY = ["Common", "Uncommon", "Rare", "Epic", "Legendary"]
ICONS = ("assault", "smg", "shotgun", "sniper", "lmg", "support", "medic", "engineer", "jedi", "sith", "trooper", "bounty",
         "harvest", "custom")
# multiplayer gun by generic class (IW games have no zombie guns of ours: the class word picks a stock gun)
MP_GUNS = {
    "bo2mp": {"ar": "an94", "smg": "mp7", "shotgun": "870mcs", "lmg": "hamr", "sniper": "dsr50", "pistol": "fiveseven",
              "launcher": "usrpg", "special": "crossbow", "wonder": "usrpg", "melee": "knife_ballistic"},
    "iw4x": {"ar": "m4", "smg": "mp5k", "shotgun": "spas12", "lmg": "rpd", "sniper": "cheytac", "pistol": "usp",
             "launcher": "rpg", "special": "at4", "wonder": "rpg", "melee": "usp"},
    "iw5": {"ar": "iw5_m4", "smg": "iw5_mp5", "shotgun": "iw5_spas12", "lmg": "iw5_m60", "sniper": "iw5_msr",
            "pistol": "iw5_usp45", "launcher": "rpg", "special": "iw5_smaw", "wonder": "rpg", "melee": "iw5_usp45"},
    "cod4": {"ar": "m16", "smg": "mp5", "shotgun": "m1014", "lmg": "saw", "sniper": "m40a3", "pistol": "colt45",
             "launcher": "rpg", "special": "rpg", "wonder": "rpg", "melee": "colt45"},
}
BO3_BY_CLASS = {"ar": "ar_standard", "smg": "smg_standard", "shotgun": "shotgun_pump", "lmg": "lmg_light",
                "sniper": "sniper_fastbolt", "pistol": "pistol_standard", "launcher": "launcher_standard", "special": "ray_gun",
                "wonder": "ray_gun", "melee": "knife"}


# ------------------------------------------------------------------------------------------------ data
def clean_id(s):
    return re.sub(r"[^a-z0-9_]", "", str(s or "").lower())


def _int(v, d=0, lo=None, hi=None):
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError):
        v = d
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _name(s, d="Class"):
    s = re.sub(r"[|;:\"\\\r\n]", "", str(s or "")).strip()
    return s[:32] or d


def empty_gun():
    return {"gun": "", "rarity": 0, "attachments": []}


def empty_class(name="New Class"):
    return {"id": clean_id(name) or "class", "name": name, "icon": "assault", "primary": empty_gun(),
            "secondary": empty_gun(), "lethal": "frag", "tactical": "", "perks": [], "perk_level": 1, "stock_perks": [],
            "field_upgrade": 0, "ammo_mod": 0, "points": 0, "armor": 0, "hero": -1,
            "maps": {"mode": "all", "list": []}}


def default_options():
    return {"mode": "refill", "spawn_pick": True, "pick_seconds": 8, "replace_start": True, "equip": False}


def default_data():
    def c(name, icon, p, s, lethal, tac, pk, stock, fu, am, pts, arm, maps=None):
        k = empty_class(name)
        k.update({"icon": icon, "primary": {"gun": p, "rarity": 0, "attachments": []},
                  "secondary": {"gun": s, "rarity": 0, "attachments": []}, "lethal": lethal, "tactical": tac,
                  "perks": pk, "stock_perks": stock, "field_upgrade": fu, "ammo_mod": am, "points": pts, "armor": arm})
        if maps:
            k["maps"] = maps
        return k
    return {"version": 1, "options": default_options(), "classes": [
        c("Assault", "assault", "ar_standard", "pistol_standard", "frag", "decoy", ["steady_hands", "iron_skin"],
          ["juggernog"], 1, 0, 500, 1),
        c("Close Quarters", "smg", "smg_fastfire", "shotgun_pump", "frag", "stun", ["second_wind"], ["speed_cola"],
          5, 5, 500, 1),
        c("Marksman", "sniper", "sniper_fastsemi", "pistol_burst", "mine", "smoke", ["headhunter"], ["deadshot"],
          15, 1, 500, 0),
        c("Medic", "medic", "lmg_light", "pistol_standard", "", "decoy", ["second_wind", "fat_wallet"],
          ["quick_revive"], 2, 7, 1000, 2),
        c("Trooper", "trooper", "sw_e11", "sw_dl44", "frag", "flash", ["iron_skin"], ["juggernog", "staminup"], 14, 10, 500,
          1, {"mode": "except", "list": ["harvest"]}),
    ]}


def norm_gun(g):
    g = g if isinstance(g, dict) else {"gun": g}
    att = [clean_id(a) for a in (g.get("attachments") or []) if clean_id(a)]
    return {"gun": str(g.get("gun") or "").strip(), "rarity": _int(g.get("rarity"), 0, 0, 4),
            "attachments": list(dict.fromkeys(att))[:6]}


def normalize(data):
    d = copy.deepcopy(data or {})
    o = dict(default_options())
    o.update({k: v for k, v in (d.get("options") or {}).items() if k in o})
    o["mode"] = "lock" if o.get("mode") == "lock" else "refill"
    o["spawn_pick"] = bool(o["spawn_pick"])
    o["replace_start"] = bool(o["replace_start"])
    o["equip"] = bool(o["equip"])
    o["pick_seconds"] = _int(o["pick_seconds"], 8, 3, 30)
    out = {"version": 1, "options": o, "classes": []}
    seen = set()
    for c in d.get("classes") or []:
        if not isinstance(c, dict):
            continue
        n = empty_class(_name(c.get("name")))
        cid = clean_id(c.get("id")) or clean_id(n["name"]) or "class"
        base, i = cid, 2
        while cid in seen:
            cid = "%s_%d" % (base, i)
            i += 1
        seen.add(cid)
        mp = c.get("maps") or {}
        n.update({"id": cid, "icon": c.get("icon") if c.get("icon") in ICONS else "custom",
                  "primary": norm_gun(c.get("primary")), "secondary": norm_gun(c.get("secondary")),
                  "lethal": c.get("lethal") if c.get("lethal") in LETHAL_KEYS else "",
                  "tactical": c.get("tactical") if c.get("tactical") in TACTICAL_KEYS else "",
                  "perks": list(dict.fromkeys(clean_id(p) for p in c.get("perks") or [] if clean_id(p))),
                  "perk_level": _int(c.get("perk_level"), 1, 1, 6),
                  "stock_perks": list(dict.fromkeys(p for p in c.get("stock_perks") or [] if p in STOCK_PERKS)),
                  "field_upgrade": _int(c.get("field_upgrade"), 0, 0, 18), "ammo_mod": _int(c.get("ammo_mod"), 0, 0, 10),
                  "points": _int(c.get("points"), 0, 0, 100000), "armor": _int(c.get("armor"), 0, 0, 3),
                  "hero": _int(c.get("hero"), -1, -1, 9999),
                  "maps": {"mode": mp.get("mode") if mp.get("mode") in ("all", "only", "except") else "all",
                           "list": list(dict.fromkeys(clean_id(m) for m in mp.get("list") or [] if clean_id(m)))}})
        if c.get("icon") and c.get("icon") not in ICONS:
            n["icon_custom"] = str(c.get("icon"))[:64]
        if not n["icon"]:
            n["icon"] = "custom"
        out["classes"].append(n)
    return out


def load(path=None):
    d = load_json(path or DATA_JSON, None)
    return normalize(d if d is not None else default_data())


def save(data, path=None):
    p = path or DATA_JSON
    os.makedirs(os.path.dirname(p), exist_ok=True)
    n = normalize(data)
    n["note"] = ("Blackwing Class Maker (tools/class_maker.pyw). Build: py -3.12 tools/class_core.py build all -> "
                 "D:/zm_bo7_staging/classes/<game>/")
    with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(n, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(p + ".tmp", p)
    return p


# ------------------------------------------------------------------------------------------------ per-game names
def _box_maps():
    try:
        import box_maker_core as B
        return {m[0]: (m[2], m[3]) for m in B.MAPS}
    except Exception:  # noqa: BLE001
        return {}


def gun_name(game, gid, cat=None, mp=False):
    """-> (weapon name for that game, how) ; ('', why) when nothing fits"""
    if not gid:
        return "", "empty"
    cat = cat if cat is not None else guns()
    g = cat.get(gid) or {}
    cls = g.get("cls")
    if not cls and gid.startswith("bo7:"):
        cls = CLS_LETTER.get((gid[4:].split("_") + ["", ""])[1], "ar")
    cls = cls or "ar"
    if game == "bo7":
        return (gid, "our gun") if g else ("", "not in the Gun Tool catalogue")
    if game == "bo3":
        wm = (load_json(BO3_WMAP, {}) or {})
        ov = (wm.get("overrides") or {}).get(gid)
        b = ov or ((wm.get("guns") or {}).get(gid) or {}).get("bo3") or g.get("bo3_id") or ""
        return (b, "bo3 map") if b else (BO3_BY_CLASS.get(cls, "ar_standard"), "stand-in (%s)" % cls)
    if game in ("waw", "bo1"):
        try:
            import oldcod_target as OT
            import zm_oldcod_gen as ZO
            mm = OT.model_map(game)
            info = ZO.gun_info()
            return ZO.to_old(gid, g.get("ww", False), info, mm)
        except Exception as e:  # noqa: BLE001
            return "", "old-cod map failed: %s" % e
    if game == "bo2" and not mp:
        try:
            import t6iw_target as TT
            mm = TT.model_map("bo2")
            b = mm.get("weapons_by_bo3_id", {}).get(g.get("bo3_id") or "")
            if b:
                return b, "exact"
            wc = mm.get("weapons_by_class", {})
            return wc.get(cls) or wc.get("ar", "m14_zm"), "stand-in (%s)" % cls
        except Exception as e:  # noqa: BLE001
            return "", "bo2 map failed: %s" % e
    key = "bo2mp" if game == "bo2" else game
    t = MP_GUNS.get(key, {})
    return t.get(cls) or t.get("ar", ""), "stand-in (%s)" % cls


def mp_weapon(game, base, atts):
    """multiplayer weapon name with attachments in that game's naming"""
    allowed = ATTACHMENTS.get("iw4x" if game == "iw4x" else game, [])
    a = [x for x in atts if x in allowed][:MAX_ATT.get(game, 0)]
    if game == "bo2":
        return base + "_mp" + "".join("+" + x for x in a)
    if game == "iw4x":
        return base + "".join("_" + x for x in sorted(a)) + "_mp"
    if game == "iw5":
        if base.startswith("iw5_"):
            name = base + "_mp" + "".join("_" + x for x in sorted(a))
            if base in ("iw5_msr", "iw5_l96a1", "iw5_barrett", "iw5_as50", "iw5_rsass", "iw5_dragunov") and \
                    not any(x in ("acog", "thermal", "vzscope") for x in a):
                name += "_" + base[4:] + "scope"
            return name
        return base + "_mp"
    if game == "cod4":
        return base + ("_" + a[0] if a else "") + "_mp"
    return base


def equip_name(game, key, mp=False):
    if not key:
        return ""
    t = EQUIP.get("bo2mp" if (game == "bo2" and mp) else game, {})
    return t.get(key, "")


def stock_name(game, key, mp=False):
    row = STOCK_PERKS.get(key) or {}
    if game == "bo2" and mp:
        return row.get("bo2mp", "")
    return row.get(game, "")


# ------------------------------------------------------------------------------------------------ checks
def check(data, cat=None):
    """-> (errors, warnings)"""
    d = normalize(data)
    cat = cat if cat is not None else guns()
    pk = {p["id"] for p in perks()}
    errs, warns = [], []
    if not d["classes"]:
        warns.append("no classes yet: the game gets nothing until you add one")
    if len(d["classes"]) > 30:
        errs.append("%d classes: the F7 pick row has room for 30" % len(d["classes"]))
    names = [c["name"].lower() for c in d["classes"]]
    for n in sorted(set(x for x in names if names.count(x) > 1)):
        warns.append("two classes are called '%s'" % n)
    for c in d["classes"]:
        t = "class '%s'" % c["name"]
        if not c["primary"]["gun"] and not c["secondary"]["gun"]:
            warns.append("%s: no gun - players keep the start pistol" % t)
        for slot in ("primary", "secondary"):
            gid = c[slot]["gun"]
            if gid and gid not in cat:
                errs.append("%s: %s gun '%s' is not in the Gun Tool catalogue" % (t, slot, gid))
            elif gid and cat[gid].get("verified") in ("unverified",):
                warns.append("%s: %s '%s' has no verified BO7 gun (it may not be given on BO7)" % (t, slot, gid))
            if c[slot]["attachments"]:
                warns.append("%s: %s attachments are given in BO3 / BO2 MP / MW2 / MW3 / CoD4 only (BO7 keeps its "
                             "default attachments, WaW / BO1 / BO2 zombies have fixed guns)" % (t, slot))
        bad = [p for p in c["perks"] if p not in pk]
        if bad:
            errs.append("%s: unknown perk ids %s" % (t, ", ".join(bad)))
        if len(c["perks"]) > 12:
            warns.append("%s: %d perks - the perk limit may stop some of them on BO7" % (t, len(c["perks"])))
        if c["primary"]["gun"] and c["primary"]["gun"] == c["secondary"]["gun"]:
            warns.append("%s: primary and secondary are the same gun" % t)
        sw = [s for s in ("primary", "secondary") if cat.get(c[s]["gun"], {}).get("star_wars")]
        if sw and "harvest" not in c["maps"]["list"] and c["maps"]["mode"] != "only":
            warns.append("%s: Star Wars gun but Harvest Feast is not excluded (owner rule: no Star Wars there)" % t)
        if c["maps"]["mode"] != "all" and not c["maps"]["list"]:
            warns.append("%s: map rule '%s' with no maps" % (t, c["maps"]["mode"]))
    if d["options"]["equip"]:
        warns.append("BO7 lethal / tactical give is ON: the BO7 equipment names are UNVERIFIED (weaponexists guard)")
    return errs, warns


def map_matches(c):
    """BO7: (our match texts, stock match texts) for the class' map list"""
    bm = _box_maps()
    our, stock = [], []
    for m in c["maps"]["list"]:
        if m in bm:
            sc, words = bm[m]
            (our if sc == "our" else stock).extend(words)
        elif m.startswith("zm_") or m.startswith("mp_"):
            stock.append(m)
        else:
            our.append(m)
    return "/".join(dict.fromkeys(our)), "/".join(dict.fromkeys(stock))


# ------------------------------------------------------------------------------------------------ BO7 GSC
# start with a wonder weapon (owner, 12-04): the dvar bw_cl_ww / the F7 row "Wonder Weapon" picks one of these
# (label, our gun key or "", BO7 stem or ""). BO7's own come first; ours carry the BO7 gun they sit on in [ ].
BO7_WONDER = [("Ray Gun", "sat_ww_raygun_mp"), ("Ray Gun Mark II", "sat_ww_raygunmark2_mp"),
              ("Necrofluid Gauntlet", "sat_ww_firefly_zm"), ("Nekomancer", "sat_ww_hornet_zm"),
              ("Jotunn Star", "sat_ww_locust_zm"), ("Blundergat", "sat_ww_mantis_zm"), ("LGM-1", "sat_ww_ruby_zm"),
              ("Warden's Blight", "sat_ww_scarab_zm"),
              ("Thunder Gun (real BO3 model)", "@tg")]    # @tg = zm_blackwing_thundergun.gsc, level.bw_tg_give
WONDER_SAME = {"ray_gun", "raygun_mark2"}          # only another name for a gun already in BO7_WONDER
WONDER_SKIP = "bo6_"                               # BO6 names never seen in a match: they would only be a Ray Gun Mark II


STEM_NAME = dict((s, n) for n, s in BO7_WONDER)
STEM_NAME["sat_lm_zeus"] = "an LMG"


def real_guns(mods=None):
    """the original BO3 guns whose pack (bo3_weapon_pack.py) is installed: start with any of them. Empty without a pack"""
    out = []
    for p in sorted(glob.glob(os.path.join(mods or os.path.join(kronos_dir(), "mods"), "bw_guns_*", "guns.json"))):
        out += [("%s (real BO3 model)" % g["shown"], "", "@g:" + k) for k, g in (load_json(p, {}) or {}).items() if k != "thundergun"]
    return out


def wonder_list():
    out = [(n, "", s) for n, s in BO7_WONDER] + real_guns()
    for g in (load_json(WEAPONS_JSON, {}) or {}).get("guns") or []:
        if g.get("group") != "ww" or g.get("key") in WONDER_SAME or g["key"].startswith(WONDER_SKIP) or not g.get("bo7_stems"):
            continue
        what = g.get("bo7_name") or g["bo7_stems"][0]
        if "(ztron4)" in what:                     # that gun is only in Dead Ops; everywhere else the next one in the list
            what = what.replace(" (ztron4)", "") + " in Dead Ops, else " + STEM_NAME.get((g["bo7_stems"] + [""])[1], "other")
        out.append(("%s [%s]" % (g.get("our_name"), what), g["key"], ""))
    return out


def wonder_rows():
    return ["|".join(x.replace("|", "").replace('"', "'") or "-" for x in r) for r in wonder_list()]


def _gs(s):
    return '"%s"' % str(s).replace("\\", "\\\\").replace('"', "'")


def bo7_rows(data, cat=None):
    """the row strings: id|name|pkey|pstem|prar|skey|sstem|srar|lethal|tactical|perks|plv|stock|fu|am|pts|armor|hero|
    mode|ourmatch|stockmatch"""
    d = normalize(data)
    cat = cat if cat is not None else guns()
    pmap = {p["id"]: p["name"] for p in perks()}
    rows = []
    for c in d["classes"]:
        f = [c["id"], c["name"]]
        for slot in ("primary", "secondary"):
            gid = c[slot]["gun"] if c[slot]["gun"] in cat else ""
            f += [gid if gid and not gid.startswith("bo7:") else "-", gid[4:] if gid.startswith("bo7:") else "-",
                  str(c[slot]["rarity"])]
        f.append(EQUIP["bo7"].get(c["lethal"], "") or "-")
        f.append(EQUIP["bo7"].get(c["tactical"], "") or "-")
        f.append(";".join(pmap[p] for p in c["perks"] if p in pmap) or "-")
        f.append(str(c["perk_level"]))
        f.append(";".join(s for s in (stock_name("bo7", k) for k in c["stock_perks"]) if s) or "-")
        f += [str(c["field_upgrade"]), str(c["ammo_mod"]), str(c["points"]), str(c["armor"]), str(c["hero"])]
        our, stock = map_matches(c)
        f += [c["maps"]["mode"], our or "-", stock or "-"]
        rows.append("|".join(x.replace("|", "") for x in f))
    return rows


BO7_BLOCK = r"""
@@BEGIN@@
// CREATE-A-CLASS for BO7 Kronos, generated @@STAMP@@ from data\classes\classes.json (@@N@@ classes). Edit the classes in
// the Blackwing Class Maker, not here. Lives inside zm_blackwing_weapons.gsc (no new script file) and uses only what this
// file already proves: bw_wp_give / bw_sw_plain_give (guns), bw_gt_set_rarity (rarity), bw_gt_addpts (Essence),
// zm_armor::give_armor + armor::external_setarmorplates (plates), bw_gt_here (map match) - plus the pointers other
// files publish: level.bw_buyfor (our perks, paid = 1 = free) and level.bw_pq_add (BO7 stock perks, battle pass path).
// Dvars: bw_cl_pick "0".."N" (0 = no class; the F7 row), bw_cl_refill 0 = the class sets the first spawn only /
// 1 = given again on every respawn, bw_cl_now (a new value = give the picked class to everyone now), bw_cl_spick 1 =
// each player can cycle the class with +actionslot 3 for bw_cl_secs seconds after spawning, bw_cl_equip 1 = also try
// the (UNVERIFIED) BO7 lethal / tactical names, bw_cl_names (class names for the menu), bw_cl_state (status).
// Field upgrade / ammo mod / hero are match-wide dvars (bw_fu_pick / bw_am_pick / bw_hero): set from the host's class.
// Kronos rules: no literal 0 (level.bw_wz), arrays by append, state on level / entity fields only, no cross-file calls.
bw_cl_rows()
{
@@ROWS@@
}

// start with a wonder weapon (label|our key|BO7 stem): dvar bw_cl_ww "0" = none, "1".."N" = row
bw_cl_wrows()
{
@@WROWS@@
}

bw_cl_main()
{
    level.bw_cl_wd = [];
    bw_cl_wrows();
    bw_sw_dv("bw_cl_ww", "0");
    level.bw_cl_def = [];
    bw_cl_rows();
    level.bw_cl_f = [];
    for (level.bw_cl_i = level.bw_wz; level.bw_cl_i < level.bw_cl_def.size; level.bw_cl_i++)
    {
        level.bw_cl_t = strtok(level.bw_cl_def[level.bw_cl_i], "|");
        if (level.bw_cl_t.size >= 21)
        {
            level.bw_cl_f[level.bw_cl_f.size] = level.bw_cl_t;
        }
    }
    level.bw_cl_n = level.bw_cl_f.size;
    level.bw_cl_def = undefined;
    bw_sw_dv("bw_cl_pick", "0");
    bw_sw_dv("bw_cl_refill", "@@REFILL@@");
    bw_sw_dv("bw_cl_spick", "@@SPICK@@");
    bw_sw_dv("bw_cl_secs", "@@SECS@@");
    bw_sw_dv("bw_cl_equip", "@@EQUIP@@");
    bw_sw_dv("bw_cl_replace", "@@REPLACE@@");
    setdvar("bw_cl_names", "@@NAMES@@");
    setdvar("bw_cl_state", "classes " + level.bw_cl_n);
    level.bw_cl_now_last = getdvar("bw_cl_now");
    level callback::add(#"player_spawned", &bw_cl_on_spawned);
    for (;;)
    {
        wait 0.5;
        bw_cl_scan();
        level.bw_cl_now_v = getdvar("bw_cl_now");
        if (isdefined(level.bw_cl_now_v) && isdefined(level.bw_cl_now_last) && level.bw_cl_now_v != level.bw_cl_now_last)
        {
            level.bw_cl_now_last = level.bw_cl_now_v;
            bw_cl_give_all();
        }
    }
}

// players already in the match when the main thread started (their spawn callback ran before it was added)
bw_cl_scan()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_cs_i = level.bw_wz; level.bw_cs_i < level.players.size; level.bw_cs_i++)
    {
        level.bw_cs_p = level.players[level.bw_cs_i];
        if (isdefined(level.bw_cs_p) && isplayer(level.bw_cs_p) && !isbot(level.bw_cs_p) && !isdefined(level.bw_cs_p.bw_is_bot)
            && isalive(level.bw_cs_p) && !isdefined(level.bw_cs_p.bw_cl_seen))
        {
            level.bw_cs_p.bw_cl_seen = 1;
            level.bw_cs_p thread bw_cl_spawn();
        }
    }
}

bw_cl_on_spawned(params)
{
    if (!isdefined(level.bw_cl_n) || !isplayer(self) || isbot(self) || isdefined(self.bw_is_bot))
    {
        return;
    }
    self.bw_cl_seen = 1;
    self thread bw_cl_spawn();
}

bw_cl_give_all()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_ca_i = level.bw_wz; level.bw_ca_i < level.players.size; level.bw_ca_i++)
    {
        level.bw_ca_p = level.players[level.bw_ca_i];
        if (isdefined(level.bw_ca_p) && isplayer(level.bw_ca_p) && !isbot(level.bw_ca_p) && !isdefined(level.bw_ca_p.bw_is_bot)
            && isalive(level.bw_ca_p))
        {
            level.bw_ca_p.bw_cl_force = 1;
            level.bw_ca_p thread bw_cl_spawn();
        }
    }
}

// self = player: the class this player gets (own pick from the spawn window, else the host's F7 pick), 0 = none
bw_cl_which()
{
    self.bw_cw_c = getdvarint("bw_cl_pick", level.bw_wz);
    if (isdefined(self.bw_cl_mine) && self.bw_cl_mine >= 1)
    {
        self.bw_cw_c = self.bw_cl_mine;
    }
    if (self.bw_cw_c < 1 || self.bw_cw_c > level.bw_cl_n)
    {
        return level.bw_wz;
    }
    return self.bw_cw_c;
}

bw_cl_spawn()
{
    self endon(#"disconnect");
    if (isdefined(self.bw_cl_busy))
    {
        return;
    }
    self.bw_cl_busy = 1;
    wait 1.5;
    if (getdvarint("bw_cl_spick", level.bw_wz) >= 1 && level.bw_cl_n >= 2 && !isdefined(self.bw_cl_force))
    {
        self bw_cl_pick_window();
    }
    self.bw_cl_c = self bw_cl_which();
    self.bw_cl_w = getdvarint("bw_cl_ww", level.bw_wz);
    if (self.bw_cl_w > level.bw_cl_wd.size)
    {
        self.bw_cl_w = level.bw_wz;
    }
    if (self.bw_cl_c < 1 && self.bw_cl_w < 1)
    {
        self.bw_cl_busy = undefined;
        self.bw_cl_force = undefined;
        return;
    }
    if (isdefined(self.bw_cl_given) && getdvarint("bw_cl_refill", 1) < 1 && !isdefined(self.bw_cl_force))
    {
        self.bw_cl_busy = undefined;
        return;
    }
    self.bw_cl_force = undefined;
    if (self.bw_cl_c >= 1)
    {
        if (self bw_cl_map_ok(self.bw_cl_c))
        {
            self bw_cl_give(self.bw_cl_c);
        }
        else
        {
            self iprintlnbold("^3Class " + level.bw_cl_f[self.bw_cl_c - 1][1] + " is not allowed on this map");
        }
    }
    if (self.bw_cl_w >= 1)
    {
        self bw_cl_wonder(self.bw_cl_w);
    }
    self.bw_cl_given = 1;
    self.bw_cl_busy = undefined;
}

// self = player: the picked wonder weapon on top of the start guns / the class; tells the truth when the map has no such gun
bw_cl_wonder(w)
{
    self endon(#"disconnect");
    self.bw_cww_f = strtok(level.bw_cl_wd[w - 1], "|");
    self.bw_cww_s = self.bw_cww_f[2];
    if (self.bw_cww_s == "@tg")
    {
        if (isdefined(level.bw_tg_give))
        {
            self thread [[ level.bw_tg_give ]]();
            setdvar("bw_cl_wstate", "gave the Thunder Gun");
            return;
        }
        self.bw_cww_s = "-";
    }
    if (getsubstr(self.bw_cww_s, level.bw_wz, 3) == "@g:")
    {
        if (isdefined(level.bw_rg_give))
        {
            self.bw_rg_ask = getsubstr(self.bw_cww_s, 3);
            self thread [[ level.bw_rg_give ]]();
            setdvar("bw_cl_wstate", "gave " + self.bw_cww_f[level.bw_wz]);
            return;
        }
        self.bw_cww_s = "-";
    }
    if (self.bw_cww_f[1] != "-")
    {
        self.bw_cww_s = "-";
        if (isdefined(level.bw_wp_idx) && isdefined(level.bw_wp_idx[self.bw_cww_f[1]]))
        {
            self.bw_cww_s = bw_wp_resolve(level.bw_wp_idx[self.bw_cww_f[1]]);
        }
    }
    if (!isdefined(self.bw_cww_s) || self.bw_cww_s == "-" || !isdefined(bw_sw_real(self.bw_cww_s)))
    {
        self iprintlnbold("^3" + self.bw_cww_f[level.bw_wz] + " is not on this map");
        setdvar("bw_cl_wstate", "no gun on this map: " + self.bw_cww_f[level.bw_wz]);
        return;
    }
    self bw_cl_gun(self.bw_cww_f[1], self.bw_cww_f[2], level.bw_wz);
    wait 0.5;
    self.bw_cww_w = self getcurrentweapon();
    if (self bw_sw_stem(self.bw_cww_w) == bw_wp_short(self.bw_cww_s))
    {
        setdvar("bw_cl_wstate", "gave " + self.bw_cww_f[level.bw_wz] + " = " + self.bw_cww_s);
        return;
    }
    setdvar("bw_cl_wstate", "NOT in hand " + self.bw_cww_f[level.bw_wz] + " = " + self.bw_cww_s);
}

// self = player: +actionslot 3 cycles the class for bw_cl_secs seconds
bw_cl_pick_window()
{
    if (!isdefined(self.bw_cl_bound))
    {
        self.bw_cl_bound = 1;
        self notifyonplayercommand("bw_cl_next", "+actionslot 3");
    }
    self.bw_cl_mine = self bw_cl_which();
    self.bw_cl_win = 1;
    self thread bw_cl_wait_next();
    self.bw_cl_lab = "OFF";
    if (self.bw_cl_mine >= 1)
    {
        self.bw_cl_lab = level.bw_cl_f[self.bw_cl_mine - 1][1];
    }
    self iprintlnbold("CLASS: ^3" + self.bw_cl_lab + "^7  (D-pad left = next class)");
    self.bw_cl_secs = getdvarint("bw_cl_secs", 8);
    for (self.bw_cl_k = level.bw_wz; self.bw_cl_k < self.bw_cl_secs * 2; self.bw_cl_k++)
    {
        wait 0.5;
    }
    self.bw_cl_win = undefined;
    self notify("bw_cl_pick_end");
}

bw_cl_wait_next()
{
    self endon(#"disconnect");
    self endon("bw_cl_pick_end");
    for (;;)
    {
        self waittill("bw_cl_next");
        if (!isdefined(self.bw_cl_win))
        {
            return;
        }
        self.bw_cl_mine = self.bw_cl_mine + 1;
        if (self.bw_cl_mine > level.bw_cl_n)
        {
            self.bw_cl_mine = 1;
        }
        self iprintlnbold("CLASS: ^3" + level.bw_cl_f[self.bw_cl_mine - 1][1]);
    }
}

// 1 when class c may be used on the map that runs now
bw_cl_map_ok(c)
{
    self.bw_cm_f = level.bw_cl_f[c - 1];
    if (self.bw_cm_f[18] == "all")
    {
        return 1;
    }
    self.bw_cm_hit = level.bw_wz;
    if (self.bw_cm_f[19] != "-" && bw_gt_here(self.bw_cm_f[19], "our"))
    {
        self.bw_cm_hit = 1;
    }
    if (self.bw_cm_f[20] != "-" && bw_gt_here(self.bw_cm_f[20], "stock"))
    {
        self.bw_cm_hit = 1;
    }
    if (self.bw_cm_f[18] == "only")
    {
        return self.bw_cm_hit;
    }
    return !self.bw_cm_hit;
}

// self = player: the whole class
bw_cl_give(c)
{
    self endon(#"disconnect");
    self.bw_cg_f = level.bw_cl_f[c - 1];
    setdvar("bw_cl_state", "giving " + self.bw_cg_f[1]);
    if (getdvarint("bw_cl_replace", 1) >= 1)
    {
        self bw_cl_strip();
    }
    self bw_cl_gun(self.bw_cg_f[2], self.bw_cg_f[3], int(self.bw_cg_f[4]));
    self bw_cl_gun(self.bw_cg_f[5], self.bw_cg_f[6], int(self.bw_cg_f[7]));
    if (getdvarint("bw_cl_equip", level.bw_wz) >= 1)
    {
        self bw_cl_equip(self.bw_cg_f[8]);
        self bw_cl_equip(self.bw_cg_f[9]);
    }
    self bw_cl_perks(self.bw_cg_f[10], int(self.bw_cg_f[11]));
    self bw_cl_stock(self.bw_cg_f[12]);
    if (self == level.players[level.bw_wz])
    {
        if (self.bw_cg_f[13] != "0")
        {
            setdvar("bw_fu_pick", self.bw_cg_f[13]);
        }
        if (self.bw_cg_f[14] != "0")
        {
            setdvar("bw_am_pick", self.bw_cg_f[14]);
        }
        if (int(self.bw_cg_f[17]) >= 1)
        {
            setdvar("bw_class_hero_request", self.bw_cg_f[17]);
        }
    }
    if (!isdefined(self.bw_cl_paid) && int(self.bw_cg_f[15]) >= 1)
    {
        self.bw_cl_paid = 1;
        self bw_gt_addpts(int(self.bw_cg_f[15]));
    }
    if (int(self.bw_cg_f[16]) >= 1)
    {
        self zm_armor::give_armor(1);
        if (isdefined(self.maxarmorhealth))
        {
            self armor::setarmorhealth(self.maxarmorhealth);
        }
        self armor::external_setarmorplates(int(self.bw_cg_f[16]));
    }
    self iprintlnbold("CLASS: ^2" + self.bw_cg_f[1]);
    setdvar("bw_cl_state", "gave " + self.bw_cg_f[1]);
}

// take the start guns (melee stays)
bw_cl_strip()
{
    self.bw_cst_l = self getweaponslistprimaries();
    if (!isdefined(self.bw_cst_l))
    {
        return;
    }
    for (self.bw_cst_i = level.bw_wz; self.bw_cst_i < self.bw_cst_l.size; self.bw_cst_i++)
    {
        self.bw_cst_w = self.bw_cst_l[self.bw_cst_i];
        if (isdefined(self.bw_cst_w) && isdefined(self.bw_cst_w.basename) && !issubstr("" + self.bw_cst_w.basename, "_me_"))
        {
            self takeweapon(self.bw_cst_w);
        }
    }
}

// one gun: our key (bw_wp_give: our name + effects) or a BO7 stem (plain give); rarity 1..4 by bw_gt_set_rarity
bw_cl_gun(key, stem, rar)
{
    self endon(#"disconnect");
    self.bw_cgn_k = key;
    self.bw_cgn_s = stem;
    self.bw_cgn_r = rar;
    self.bw_cgn_want = undefined;
    if (self.bw_cgn_k != "-" && isdefined(level.bw_wp_idx) && isdefined(level.bw_wp_idx[self.bw_cgn_k]))
    {
        self.bw_cgn_i = level.bw_wp_idx[self.bw_cgn_k];
        self.bw_cgn_want = bw_wp_resolve(self.bw_cgn_i);
        self bw_wp_give(self.bw_cgn_i);
    }
    else if (self.bw_cgn_s != "-")
    {
        self.bw_cgn_want = self.bw_cgn_s;
        self.bw_sw_pg_stem = self.bw_cgn_s;
        if (isdefined(self.bw_sw_pg_busy))
        {
            self.bw_sw_pg_again = 1;
        }
        else
        {
            self thread bw_sw_plain_give();
        }
    }
    else
    {
        return;
    }
    // one give at a time: plain give keeps one stem (wait up to 6 s)
    wait 0.3;
    for (self.bw_cgn_t = level.bw_wz; self.bw_cgn_t < 60; self.bw_cgn_t++)
    {
        if (!isdefined(self.bw_sw_pg_busy))
        {
            break;
        }
        wait 0.1;
    }
    if (self.bw_cgn_r >= 1 && isdefined(self.bw_cgn_want))
    {
        wait 0.3;
        self.bw_cgn_w = self getcurrentweapon();
        if (self bw_sw_stem(self.bw_cgn_w) == bw_wp_short(self.bw_cgn_want))
        {
            self bw_gt_set_rarity(self.bw_cgn_w, self.bw_cgn_r);
            wait 0.3;
        }
    }
}

// UNVERIFIED BO7 equipment names: the first one this map knows is given (weaponexists guard, nothing when none)
bw_cl_equip(list)
{
    if (list == "-")
    {
        return;
    }
    self.bw_ce_l = strtok(list, ",");
    for (self.bw_ce_i = level.bw_wz; self.bw_ce_i < self.bw_ce_l.size; self.bw_ce_i++)
    {
        self.bw_ce_n = bw_sw_real(self.bw_ce_l[self.bw_ce_i]);
        if (isdefined(self.bw_ce_n))
        {
            self.bw_ce_w = weapon::buildweapon(self.bw_ce_n, getweapondefaultattachments(self.bw_ce_n));
            if (isdefined(self.bw_ce_w) && !isnullweapon(self.bw_ce_w))
            {
                self giveweapon(self.bw_ce_w);
                self givemaxammo(self.bw_ce_w);
                setdvar("bw_cl_state", "equipment " + self.bw_ce_n);
            }
            return;
        }
    }
}

// our perks by name (zm_blackwing_perks.gsc table, level.bw_buyfor paid = 1), each up to level lv
bw_cl_perks(list, lv)
{
    if (list == "-" || !isdefined(level.bw_buyfor) || !isdefined(level.bw_p_name) || !isdefined(level.bw_p_count))
    {
        return;
    }
    self.bw_cp_l = strtok(list, ";");
    self.bw_cp_lv = lv;
    for (self.bw_cp_i = level.bw_wz; self.bw_cp_i < self.bw_cp_l.size; self.bw_cp_i++)
    {
        self.bw_cp_x = undefined;
        for (self.bw_cp_j = level.bw_wz; self.bw_cp_j < level.bw_p_count; self.bw_cp_j++)
        {
            if (isdefined(level.bw_p_name[self.bw_cp_j]) && level.bw_p_name[self.bw_cp_j] == self.bw_cp_l[self.bw_cp_i])
            {
                self.bw_cp_x = self.bw_cp_j;
                break;
            }
        }
        if (!isdefined(self.bw_cp_x))
        {
            continue;
        }
        self.bw_cp_have = level.bw_wz;
        if (isdefined(self.bw_p_lv) && isdefined(self.bw_p_lv[self.bw_cp_x]))
        {
            self.bw_cp_have = self.bw_p_lv[self.bw_cp_x];
        }
        while (self.bw_cp_have < self.bw_cp_lv)
        {
            self.bw_cp_ok = self [[ level.bw_buyfor ]](self.bw_cp_x, 1);
            if (!isdefined(self.bw_cp_ok) || !self.bw_cp_ok)
            {
                break;
            }
            self.bw_cp_have = self.bw_cp_have + 1;
        }
    }
}

// BO7 stock perks through the perk queue (the battle pass path), only when it is there
bw_cl_stock(list)
{
    if (list == "-" || !isdefined(level.bw_pq_add))
    {
        return;
    }
    self.bw_ck_l = strtok(list, ";");
    for (self.bw_ck_i = level.bw_wz; self.bw_ck_i < self.bw_ck_l.size; self.bw_ck_i++)
    {
        self [[ level.bw_pq_add ]](self.bw_ck_l[self.bw_ck_i], "zgive", "class");
    }
}
@@END@@
"""


def bo7_block(data, cat=None):
    d = normalize(data)
    rows = bo7_rows(d, cat)
    lines = ["    level.bw_cl_def[level.bw_cl_def.size] = %s;" % _gs(r) for r in rows]
    names = ",".join(c["name"].replace(",", " ") for c in d["classes"])
    o = d["options"]
    blk = (BO7_BLOCK.replace("@@BEGIN@@", BLOCK_BEGIN).replace("@@END@@", BLOCK_END)
           .replace("@@STAMP@@", datetime.datetime.now().strftime("%Y-%m-%d %H:%M")).replace("@@N@@", str(len(rows)))
           .replace("@@WROWS@@", "\n".join("    level.bw_cl_wd[level.bw_cl_wd.size] = %s;" % _gs(r) for r in wonder_rows()))
           .replace("@@ROWS@@", "\n".join(lines) if lines else "    level.bw_cl_none = 1;")
           .replace("@@REFILL@@", "1" if o["mode"] == "refill" else "0").replace("@@SPICK@@", "1" if o["spawn_pick"] else "0")
           .replace("@@SECS@@", str(o["pick_seconds"])).replace("@@EQUIP@@", "1" if o["equip"] else "0")
           .replace("@@REPLACE@@", "1" if o["replace_start"] else "0").replace("@@NAMES@@", names.replace('"', "'")))
    return blk


def inject(base_gsc, block):
    """base zm_blackwing_weapons.gsc (or the template) + the class block + the one hook line; replaces an older block"""
    txt = base_gsc
    if BLOCK_BEGIN in txt:
        a = txt.index(BLOCK_BEGIN)
        b = txt.index(BLOCK_END, a) + len(BLOCK_END)
        txt = txt[:a].rstrip("\n") + "\n" + txt[b:].lstrip("\n")
    if HOOK_LINE not in txt:
        if HOOK_AFTER not in txt:
            raise ValueError("hook point not found: '%s' (bw_sw_main changed?)" % HOOK_AFTER.strip())
        txt = txt.replace(HOOK_AFTER, HOOK_AFTER + HOOK_LINE, 1)
    return txt.rstrip("\n") + "\n" + block.strip("\n") + "\n"


def literal_zero_lines(gsc_block):
    """lines of the block with a bare 0 literal outside strings / comments (Kronos GetZero rule)"""
    bad = []
    for i, line in enumerate(gsc_block.splitlines(), 1):
        code = re.sub(r"//.*", "", line)
        code = re.sub(r'"(\\.|[^"\\])*"', '""', code)
        if re.search(r"(?<![\w.])0(?![\w.])", code):
            bad.append("%d: %s" % (i, line.strip()))
    return bad


def brace_problems(text):
    code = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    code = re.sub(r'"(\\.|[^"\\])*"', '""', code)
    return ["unbalanced %s%s: %d / %d" % (a, b, code.count(a), code.count(b))
            for a, b in ("{}", "()", "[]") if code.count(a) != code.count(b)]


def base_weapons_gsc():
    p = os.environ.get("BW_CLASS_WEAPONS_GSC") or os.path.join(kronos_dir(), "mods", "blackwing_menu", "gsc_src",
                                                                  "zm_blackwing_weapons.gsc")
    with open(p, encoding="utf-8") as fh:
        return p, fh.read()


def build_bo7(data, out, log=None, pool=True):
    res = {"game": "bo7", "ok": False, "files": [], "checks": [], "errors": [], "verified": verified_label("bo7")}
    blk = bo7_block(data)
    z = literal_zero_lines(blk)
    res["checks"].append(("no literal 0 in the class block", not z, "; ".join(z[:5])))
    src, base = base_weapons_gsc()
    gsc = inject(base, blk)
    bp = brace_problems(gsc)
    res["checks"].append(("braces balance", not bp, "; ".join(bp)))
    staged = os.path.join(out, "gsc_src", "zm_blackwing_weapons.gsc")
    _write(staged, gsc)
    res["files"].append(staged)
    _write(os.path.join(out, "class_block.gsc"), blk)
    res["files"].append(os.path.join(out, "class_block.gsc"))
    if os.path.isfile(TEMPLATE_GSC):
        with open(TEMPLATE_GSC, encoding="utf-8") as fh:
            tpl = inject(fh.read(), blk)
        tp = os.path.join(out, "template_patch", "bo3_weapons_to_bo7_template.gsc")
        _write(tp, tpl)
        res["files"].append(tp)
    if not os.environ.get("BW_CLASS_NO_COMPILE"):
        try:
            import box_maker_core as B
            ok, det, _zero = B.compile_check(staged, os.path.join(out, "compiled"), log)
            res["checks"].append(("acts compile, GetZero 0", ok, det))
            if ok and pool and not os.environ.get("BW_CLASS_NO_POOL"):
                pok, pdet = B.pool_check(staged, out, log)
                res["checks"].append(("GSC pool check", pok, pdet))
        except Exception as e:  # noqa: BLE001
            res["checks"].append(("acts compile", False, "compile step failed: %s" % e))
    _write(os.path.join(out, "README.txt"), README_BO7.format(stamp=_stamp(), src=src, n=len(normalize(data)["classes"]),
                                                             checks=_checks_txt(res["checks"])))
    res["ok"] = all(c[1] is not False for c in res["checks"])
    return res


README_BO7 = """BLACKWING CLASS MAKER - BO7 (Kronos) - staged {stamp}, {n} classes
NOT INSTALLED. Main Claude installs (the Class Maker never writes into kronos\\mods).

Files:
  gsc_src\\zm_blackwing_weapons.gsc    = {src}
                                         + the class block + one line in bw_sw_main ("level thread bw_cl_main();")
  class_block.gsc                      the block alone
  template_patch\\bo3_weapons_to_bo7_template.gsc
                                       the generator's template with the same block: copy it over
                                       tools\\bo3_weapons_to_bo7_template.gsc so the next weapons build keeps the classes
                                       (otherwise a Gun Tool / Box Maker build drops them again)
Install (BO7 closed): back up, copy gsc_src\\zm_blackwing_weapons.gsc into kronos\\mods\\blackwing_menu\\gsc_src\\,
then py -3.12 tools\\gsc_bundle.py install (Kronos only loads the bundles).

In game: F7 > MATCH SETUP > Class (dvar bw_cl_pick), Class Mode (bw_cl_refill 0 = first spawn only, 1 = every respawn),
Give Class Now (bw_cl_now). Spawn pick: bw_cl_spick 1 = D-pad left (+actionslot 3) cycles the class for bw_cl_secs s.
Status dvar bw_cl_state. Field upgrade / ammo mod / hero are match-wide (the host's class sets them).
UNVERIFIED parts: lethal / tactical (bw_cl_equip, off by default: BO7 equipment names unproven), BO7 attachments (data
only), hero (sets bw_hero only).

Checks:
{checks}
"""


# ------------------------------------------------------------------------------------------------ BO3 (T7)
def _q(s):
    return '"%s"' % str(s).replace("\\", "\\\\").replace('"', "'")


def build_bo3(data, out, log=None):
    d = normalize(data)
    cat = guns()
    pk = {p["id"] for p in perks()}
    res = {"game": "bo3", "ok": False, "files": [], "checks": [], "errors": [], "verified": verified_label("bo3"),
           "notes": []}
    L = []
    for i, c in enumerate(d["classes"], 1):
        L.append("function give_%d()" % i)
        L.append("{")
        for slot in ("primary", "secondary"):
            gid = c[slot]["gun"]
            if gid:
                n, how = gun_name("bo3", gid, cat)
                atts = [a for a in c[slot]["attachments"] if a in ATTACHMENTS["bo3"]][:MAX_ATT["bo3"]]
                if n:
                    L.append("    self give_w(GetWeapon(%s));   // %s (%s)" % (", ".join(_q(x) for x in [n] + atts), gid, how))
        for k in (c["lethal"], c["tactical"]):
            e = equip_name("bo3", k)
            if e:
                L.append("    self give_w(GetWeapon(%s));" % _q(e))
        for p in c["stock_perks"]:
            s = stock_name("bo3", p)
            if s:
                L.append("    self give_stock_perk(%s);" % _q(s))
        for p in c["perks"]:
            if p in pk:
                for _ in range(c["perk_level"]):
                    L.append("    self give_our_perk(%s);" % _q(p))
        if c["points"]:
            L.append("    self give_points(%d);" % c["points"])
        if c["field_upgrade"]:
            L.append("    SetDvar(\"bw_fu_pick\", \"%d\");   // Outbreak field upgrade script (if loaded)" % c["field_upgrade"])
        if c["ammo_mod"]:
            L.append("    SetDvar(\"bw_am_pick\", \"%d\");" % c["ammo_mod"])
        L.append('    self IPrintLnBold("CLASS: ^2" + %s);' % _q(c["name"]))
        L.append("}")
        L.append("")
    disp = ["function give_class(c)", "{"]
    for i, c in enumerate(d["classes"], 1):
        disp.append("    if(c == %d && map_ok(%s, %s)) { self give_%d(); return true; }"
                    % (i, _q(c["maps"]["mode"]), _q(",".join(c["maps"]["list"])), i))
    disp += ["    return false;", "}", ""]
    o = d["options"]
    gsc = BO3_GSC.replace("@@STAMP@@", _stamp()).replace("@@N@@", str(len(d["classes"]))) \
        .replace("@@REFILL@@", "1" if o["mode"] == "refill" else "0").replace("@@SPICK@@", "1" if o["spawn_pick"] else "0") \
        .replace("@@SECS@@", str(o["pick_seconds"])).replace("@@REPLACE@@", "1" if o["replace_start"] else "0") \
        .replace("@@NAMES@@", ",".join(c["name"].replace(",", " ") for c in d["classes"])) \
        .replace("@@CLASSES@@", "\n".join(disp + L))
    if not any(c["perks"] for c in d["classes"]):
        gsc = gsc.replace("#using scripts\\zm\\zm_bw_perks;\n", "").replace(
            "    self zm_bw_perks::give_id(id);\n", "    // (no class uses our perks: zm_bw_perks not linked)\n")
    p = os.path.join(out, "scripts", "zm", "zm_bw_classes.gsc")
    _write(p, gsc)
    res["files"].append(p)
    bp = brace_problems(gsc)
    res["checks"].append(("braces balance", not bp, "; ".join(bp)))
    res["checks"].append(("REGISTER_SYSTEM present", "REGISTER_SYSTEM_EX" in gsc, ""))
    _write(os.path.join(out, "README.txt"), README_BO3.format(stamp=_stamp(), verified=res["verified"],
                                                             checks=_checks_txt(res["checks"])))
    res["ok"] = all(c[1] for c in res["checks"])
    return res


BO3_GSC = r"""// zm_bw_classes.gsc - Blackwing CREATE-A-CLASS for BLACK OPS III zombies (T7). Generated @@STAMP@@ by
// tools\class_core.py from data\classes\classes.json (@@N@@ classes). Edit in the Blackwing Class Maker, not here.
// Pick: dvar bw_cl_pick "0".."N" (the Menu Maker BO3 menu row 'Class'), bw_cl_refill 0 = first spawn only / 1 = every
// spawn, bw_cl_spick 1 = +actionslot 3 cycles the class for bw_cl_secs s after a spawn. Our perks: zm_bw_perks::give_id
// (Perk Maker BO3 output). UNVERIFIED unless BO3 is installed and the map was built + played.
#using scripts\codescripts\struct;
#using scripts\shared\callbacks_shared;
#using scripts\shared\system_shared;
#using scripts\shared\util_shared;
#using scripts\zm\_zm_perks;
#using scripts\zm\_zm_score;
#using scripts\zm\_zm_utility;
#using scripts\zm\_zm_weapons;
#using scripts\zm\zm_bw_perks;
#insert scripts\shared\shared.gsh;
#namespace zm_bw_classes;

REGISTER_SYSTEM_EX( "zm_bw_classes", &__init__, &__main__, undefined )

function __init__()
{
    if(GetDvarString("bw_cl_pick") == "") SetDvar("bw_cl_pick", "0");
    if(GetDvarString("bw_cl_refill") == "") SetDvar("bw_cl_refill", "@@REFILL@@");
    if(GetDvarString("bw_cl_spick") == "") SetDvar("bw_cl_spick", "@@SPICK@@");
    if(GetDvarString("bw_cl_secs") == "") SetDvar("bw_cl_secs", "@@SECS@@");
    if(GetDvarString("bw_cl_replace") == "") SetDvar("bw_cl_replace", "@@REPLACE@@");
    SetDvar("bw_cl_names", "@@NAMES@@");
    callback::on_spawned(&on_spawned);
}

function __main__()
{
}

function on_spawned()
{
    self endon("disconnect");
    self notify("bw_cl_spawned");
    self endon("bw_cl_spawned");
    wait 1.5;
    if(GetDvarInt("bw_cl_spick") >= 1)
        self pick_window();
    c = GetDvarInt("bw_cl_pick");
    if(isdefined(self.bw_cl_mine) && self.bw_cl_mine >= 1)
        c = self.bw_cl_mine;
    if(c < 1)
        return;
    if(IS_TRUE(self.bw_cl_given) && GetDvarInt("bw_cl_refill") < 1)
        return;
    if(GetDvarInt("bw_cl_replace") >= 1)
        self strip();
    if(self give_class(c))
        self.bw_cl_given = true;
}

function pick_window()
{
    names = StrTok(GetDvarString("bw_cl_names"), ",");
    if(names.size < 2)
        return;
    if(!isdefined(self.bw_cl_mine) || self.bw_cl_mine < 1)
        self.bw_cl_mine = Int(Max(1, GetDvarInt("bw_cl_pick")));
    self notifyOnPlayerCommand("bw_cl_next", "+actionslot 3");
    self IPrintLnBold("CLASS: ^3" + names[self.bw_cl_mine - 1] + "^7  (D-pad left = next)");
    self thread pick_listen(names);
    wait Max(3, GetDvarInt("bw_cl_secs"));
    self notify("bw_cl_pick_end");
}

function pick_listen(names)
{
    self endon("disconnect");
    self endon("bw_cl_pick_end");
    while(true)
    {
        self waittill("bw_cl_next");
        self.bw_cl_mine++;
        if(self.bw_cl_mine > names.size)
            self.bw_cl_mine = 1;
        self IPrintLnBold("CLASS: ^3" + names[self.bw_cl_mine - 1]);
    }
}

function map_ok(mode, list)
{
    if(mode == "all")
        return true;
    hit = false;
    m = GetDvarString("mapname");
    foreach(x in StrTok(list, ","))
        if(IsSubStr(m, x))
            hit = true;
    return (mode == "only" ? hit : !hit);
}

function strip()
{
    foreach(w in self GetWeaponsListPrimaries())
        self TakeWeapon(w);
}

function give_w(w)
{
    if(!isdefined(w) || w == level.weaponNone)
        return;
    self zm_weapons::weapon_give(w, false, false, true);
}

function give_stock_perk(perk)
{
    if(!self HasPerk(perk))
        self zm_perks::give_perk(perk, false);
}

function give_our_perk(id)
{
    self zm_bw_perks::give_id(id);
}

function give_points(n)
{
    self zm_score::add_to_player_score(n);
}

@@CLASSES@@
"""

README_BO3 = """BLACKWING CLASS MAKER - BLACK OPS III (T7) zombies - generated {stamp}
{verified}

scripts\\zm\\zm_bw_classes.gsc
Install: copy scripts\\zm\\zm_bw_classes.gsc to <BO3>\\usermaps\\<map>\\scripts\\zm\\ ; in the map's zm_<map>.gsc add
    #using scripts\\zm\\zm_bw_classes;
and in zone_source\\<map>.zone:  scriptparsetree,scripts/zm/zm_bw_classes.gsc
Our perks come from the Perk Maker's BO3 output (scripts\\zm\\zm_bw_perks.gsc) - link it too, or no class may use our
perks (the generator then leaves zm_bw_perks out).
Menu: the Blackwing Menu Maker's BO3 output carries the CLASSES rows (Class / Class Mode / Give Class Now) - dvars
bw_cl_pick / bw_cl_refill / bw_cl_now. Spawn pick: D-pad left for bw_cl_secs s. No rarity / armor in BO3.

Checks:
{checks}
"""


# ------------------------------------------------------------------------------------------------ WaW / BO1 (T4 / T5)
def build_old(game, data, out, log=None):
    """WaW / BO1 zombies: maps\\_zm_bw_classes.gsc"""
    d = normalize(data)
    cat = guns()
    pk = {p["id"] for p in perks()}
    res = {"game": game, "ok": False, "files": [], "checks": [], "errors": [], "verified": verified_label(game), "notes": []}
    score = "maps\\_zombiemode_score::add_to_player_score"
    fns = []
    for i, c in enumerate(d["classes"], 1):
        fns += ["bw_cl_give_%d()" % i, "{"]
        for slot in ("primary", "secondary"):
            if c[slot]["gun"]:
                n, how = gun_name(game, c[slot]["gun"], cat)
                if n:
                    fns.append("    self bw_cl_gun(%s);   // %s (%s)" % (_q(n), c[slot]["gun"], how))
        for k in (c["lethal"], c["tactical"]):
            e = equip_name(game, k)
            if e:
                fns.append("    self bw_cl_gun(%s);" % _q(e))
        for p in c["stock_perks"]:
            s = stock_name(game, p)
            if s:
                fns.append("    self bw_cl_stock(%s);" % _q(s))
        if c["perks"]:
            fns.append("    if(GetDvar(\"bw_cl_ourperks\") != \"0\")")
            fns.append("    {")
            for p in c["perks"]:
                if p in pk:
                    fns.append("        self maps\\_zm_bw_perks::bw_give(%s);" % _q(p))
            fns.append("    }")
        if c["points"]:
            fns.append("    if(!isdefined(self.bw_cl_paid))")
            fns.append("    {")
            fns.append("        self.bw_cl_paid = true;")
            fns.append("        self %s(%d);" % (score, c["points"]))
            fns.append("    }")
        fns.append('    self IPrintLnBold("CLASS: ^2" + %s);' % _q(c["name"]))
        fns += ["}", ""]
    disp = ["bw_cl_give_class(c)", "{"]
    for i, c in enumerate(d["classes"], 1):
        disp.append("    if(c == %d)" % i)
        disp.append("    {")
        disp.append("        if(!bw_cl_map_ok(%s, %s))" % (_q(c["maps"]["mode"]), _q(",".join(c["maps"]["list"]))))
        disp.append("            return false;")
        disp.append("        self bw_cl_give_%d();" % i)
        disp.append("        return true;")
        disp.append("    }")
    disp += ["    return false;", "}", ""]
    o = d["options"]
    gsc = (OLD_GSC.replace("@@TITLE@@", game_targets().get(game, game)).replace("@@STAMP@@", _stamp())
           .replace("@@N@@", str(len(d["classes"]))).replace("@@REFILL@@", "1" if o["mode"] == "refill" else "0")
           .replace("@@SPICK@@", "1" if o["spawn_pick"] else "0").replace("@@SECS@@", str(o["pick_seconds"]))
           .replace("@@REPLACE@@", "1" if o["replace_start"] else "0")
           .replace("@@NAMES@@", ",".join(c["name"].replace(",", " ") for c in d["classes"]))
           .replace("@@CLASSES@@", "\n".join(disp + fns)))
    gsc = gsc.replace("@@STOCKGIVE@@", OLD_STOCK[game])
    p = os.path.join(out, "maps", "_zm_bw_classes.gsc")
    _write(p, gsc, crlf=True)
    res["files"].append(p)
    try:
        import oldcod_target as OT
        lint = OT.lint_gsc(gsc, game, extra_known=OLD_KNOWN)
    except Exception as e:  # noqa: BLE001
        lint = ["lint failed: %s" % e]
    res["checks"].append(("T4/T5 structure lint", not lint, "; ".join(lint)))
    zone = "rawfile,maps/_zm_bw_classes.gsc"
    _write(os.path.join(out, "zone_lines.txt"), zone + "\n")
    _write(os.path.join(out, "README.txt"), README_OLD.format(title=game_targets().get(game, game), stamp=_stamp(),
                                                             verified=res["verified"], zone=zone,
                                                             checks=_checks_txt(res["checks"])), crlf=True)
    res["ok"] = all(c[1] for c in res["checks"])
    return res


OLD_KNOWN = {"GiveWeapon", "TakeWeapon", "SwitchToWeapon", "HasWeapon", "NotifyOnPlayerCommand", "GetWeaponsListPrimaries",
             "Max", "WeaponClass", "bw_give", "add_to_player_score", "give_perk", "perk_hud_create"}
OLD_STOCK = {
    "waw": "    self SetPerk(perk);   // WaW: the perk works; the perk HUD icon is the machine's job (UNVERIFIED)",
    "bo1": "    self maps\\_zombiemode_perks::give_perk(perk, false);   // BO1 _zombiemode_perks (UNVERIFIED)",
}
OLD_GSC = r"""// _zm_bw_classes.gsc - Blackwing CREATE-A-CLASS for @@TITLE@@ zombies. Generated @@STAMP@@ by tools/class_core.py
// (@@N@@ classes). Edit in the Blackwing Class Maker. Install: README.txt. Call maps\_zm_bw_classes::init(); after
// maps\_zombiemode::main(); in maps\<map>.gsc. Dvars: bw_cl_pick "0".."N" (menu row 'Class'), bw_cl_refill 0 / 1,
// bw_cl_spick 1 (+actionslot 3 cycles the class at spawn), bw_cl_ourperks 0 = skip our perks.
// UNVERIFIED: written from the documented T4 / T5 zombiemode scripts; not compiled or played on this PC.
#include maps\_utility;
#include common_scripts\utility;

init()
{
    if(GetDvar("bw_cl_pick") == "")
        SetDvar("bw_cl_pick", "0");
    if(GetDvar("bw_cl_refill") == "")
        SetDvar("bw_cl_refill", "@@REFILL@@");
    if(GetDvar("bw_cl_spick") == "")
        SetDvar("bw_cl_spick", "@@SPICK@@");
    if(GetDvar("bw_cl_secs") == "")
        SetDvar("bw_cl_secs", "@@SECS@@");
    if(GetDvar("bw_cl_replace") == "")
        SetDvar("bw_cl_replace", "@@REPLACE@@");
    SetDvar("bw_cl_names", "@@NAMES@@");
    level thread bw_cl_connect();
}

bw_cl_connect()
{
    while(true)
    {
        level waittill("connected", p);
        p thread bw_cl_player();
    }
}

bw_cl_player()
{
    self endon("disconnect");
    while(true)
    {
        self waittill("spawned_player");
        self thread bw_cl_spawn();
    }
}

bw_cl_spawn()
{
    self endon("disconnect");
    wait(1.5);
    if(GetDvarInt("bw_cl_spick") >= 1)
        self bw_cl_pick_window();
    c = GetDvarInt("bw_cl_pick");
    if(isdefined(self.bw_cl_mine) && self.bw_cl_mine >= 1)
        c = self.bw_cl_mine;
    if(c < 1)
        return;
    if(isdefined(self.bw_cl_given) && GetDvarInt("bw_cl_refill") < 1)
        return;
    if(GetDvarInt("bw_cl_replace") >= 1)
        self bw_cl_strip();
    if(self bw_cl_give_class(c))
        self.bw_cl_given = true;
}

bw_cl_pick_window()
{
    names = StrTok(GetDvar("bw_cl_names"), ",");
    if(names.size < 2)
        return;
    if(!isdefined(self.bw_cl_mine) || self.bw_cl_mine < 1)
        self.bw_cl_mine = GetDvarInt("bw_cl_pick");
    if(self.bw_cl_mine < 1)
        self.bw_cl_mine = 1;
    self NotifyOnPlayerCommand("bw_cl_next", "+actionslot 3");
    self IPrintLnBold("CLASS: ^3" + names[self.bw_cl_mine - 1] + "^7  (D-pad left = next)");
    self thread bw_cl_pick_listen(names);
    secs = GetDvarInt("bw_cl_secs");
    if(secs < 3)
        secs = 3;
    wait(secs);
    self notify("bw_cl_pick_end");
}

bw_cl_pick_listen(names)
{
    self endon("disconnect");
    self endon("bw_cl_pick_end");
    while(true)
    {
        self waittill("bw_cl_next");
        self.bw_cl_mine++;
        if(self.bw_cl_mine > names.size)
            self.bw_cl_mine = 1;
        self IPrintLnBold("CLASS: ^3" + names[self.bw_cl_mine - 1]);
    }
}

bw_cl_map_ok(mode, list)
{
    if(mode == "all")
        return true;
    hit = false;
    m = GetDvar("mapname");
    l = StrTok(list, ",");
    for(i = 0; i < l.size; i++)
    {
        if(IsSubStr(m, l[i]))
            hit = true;
    }
    if(mode == "only")
        return hit;
    return !hit;
}

bw_cl_strip()
{
    w = self GetWeaponsListPrimaries();
    for(i = 0; i < w.size; i++)
        self TakeWeapon(w[i]);
}

bw_cl_gun(name)
{
    if(self HasWeapon(name))
    {
        self GiveMaxAmmo(name);
        return;
    }
    self GiveWeapon(name);
    self GiveMaxAmmo(name);
    self SwitchToWeapon(name);
}

bw_cl_stock(perk)
{
    if(self HasPerk(perk))
        return;
@@STOCKGIVE@@
}

@@CLASSES@@
"""

README_OLD = """BLACKWING CLASS MAKER - {title} zombies - generated {stamp}
{verified}

maps\\_zm_bw_classes.gsc
Install: copy maps\\_zm_bw_classes.gsc into your mod's maps\\ folder; in maps\\<map>.gsc, after maps\\_zombiemode::main();
add   maps\\_zm_bw_classes::init();
Zone / mod.csv line: {zone}
Our perks: maps\\_zm_bw_perks::bw_give(id) - the Perk Maker's WaW / BO1 output must be in the same mod (set dvar
bw_cl_ourperks 0 or remove those lines if it is not; a missing file stops the link).
Menu: the Blackwing Menu Maker's WaW / BO1 output carries the CLASSES rows (dvars bw_cl_pick / bw_cl_refill / bw_cl_now).
No rarity / armor / attachments in these games (zombie guns have fixed attachments).

Checks:
{checks}
"""


# ------------------------------------------------------------------------------------------------ BO2 / IW4x / IW5 / CoD4
def _mp_class_fn(game, i, c, cat, mp):
    pk = {p["id"] for p in perks()}
    L = ["bw_cl_give_%d()" % i, "{"]
    for slot in ("primary", "secondary"):
        if c[slot]["gun"]:
            base, how = gun_name(game, c[slot]["gun"], cat, mp=mp)
            if base:
                n = mp_weapon(game, base, c[slot]["attachments"]) if mp else base
                L.append("    self bw_cl_gun(%s);   // %s (%s)" % (_q(n), c[slot]["gun"], how))
    for k, slot in ((c["lethal"], "lethal"), (c["tactical"], "tactical")):
        e = equip_name(game, k, mp=mp)
        if e:
            L.append("    self bw_cl_equip(%s, %s);" % (_q(e), _q(slot)))
    for p in c["stock_perks"]:
        s = stock_name(game, p, mp=mp)
        if s:
            L.append("    self bw_cl_stock(%s);" % _q(s))
    if c["perks"] and game == "bo2" and not mp:
        L.append("    if(GetDvar(\"bw_cl_ourperks\") != \"0\")")
        L.append("    {")
        for p in c["perks"]:
            if p in pk:
                L.append("        self scripts\\zm\\bw_perks::bw_give(%s);" % _q(p))
        L.append("    }")
    elif c["perks"] and game in ("iw4x", "iw5"):
        for p in c["perks"]:
            if p in pk:
                L.append("    self bw_cl_buff(%s);" % _q(p))
    if c["points"] and game == "bo2" and not mp:
        L.append("    if(!isdefined(self.bw_cl_paid))")
        L.append("    {")
        L.append("        self.bw_cl_paid = true;")
        L.append("        self maps\\mp\\zombies\\_zm_score::add_to_player_score(%d);" % c["points"])
        L.append("    }")
    L.append('    self IPrintLnBold("CLASS: ^2" + %s);' % _q(c["name"]))
    L += ["}", ""]
    return L


MP_GSC = r"""// @@FILE@@ - Blackwing CREATE-A-CLASS for @@TITLE@@ (@@MODE@@). Generated @@STAMP@@ by tools/class_core.py
// (@@N@@ classes). Edit in the Blackwing Class Maker. @@HOWTO@@
// Dvars: bw_cl_pick "0".."N" (menu row 'Class'), bw_cl_refill 0 = first spawn only / 1 = every spawn, bw_cl_spick 1 =
// +actionslot 3 cycles the class for bw_cl_secs s after a spawn. UNVERIFIED unless the game is installed and tested.
@@INCLUDES@@

init()
{
    if(GetDvar("bw_cl_pick") == "")
        SetDvar("bw_cl_pick", "0");
    if(GetDvar("bw_cl_refill") == "")
        SetDvar("bw_cl_refill", "@@REFILL@@");
    if(GetDvar("bw_cl_spick") == "")
        SetDvar("bw_cl_spick", "@@SPICK@@");
    if(GetDvar("bw_cl_secs") == "")
        SetDvar("bw_cl_secs", "@@SECS@@");
    if(GetDvar("bw_cl_replace") == "")
        SetDvar("bw_cl_replace", "@@REPLACE@@");
    SetDvar("bw_cl_names", "@@NAMES@@");
    level thread bw_cl_connect();
}

bw_cl_connect()
{
    while(true)
    {
        level waittill("connected", p);
        p thread bw_cl_player();
    }
}

bw_cl_player()
{
    self endon("disconnect");
    while(true)
    {
        self waittill("spawned_player");
        self thread bw_cl_spawn();
    }
}

bw_cl_spawn()
{
    self endon("disconnect");
    self endon("death");
    wait(@@DELAY@@);
    if(GetDvarInt("bw_cl_spick") >= 1)
        self bw_cl_pick_window();
    c = GetDvarInt("bw_cl_pick");
    if(isdefined(self.bw_cl_mine) && self.bw_cl_mine >= 1)
        c = self.bw_cl_mine;
    if(c < 1)
        return;
    if(isdefined(self.bw_cl_given) && GetDvarInt("bw_cl_refill") < 1)
        return;
    if(GetDvarInt("bw_cl_replace") >= 1)
        self bw_cl_strip();
    if(self bw_cl_give_class(c))
        self.bw_cl_given = true;
}

bw_cl_pick_window()
{
    names = StrTok(GetDvar("bw_cl_names"), ",");
    if(names.size < 2)
        return;
    if(!isdefined(self.bw_cl_mine) || self.bw_cl_mine < 1)
        self.bw_cl_mine = GetDvarInt("bw_cl_pick");
    if(self.bw_cl_mine < 1)
        self.bw_cl_mine = 1;
    if(!isdefined(self.bw_cl_bound))
    {
        self.bw_cl_bound = true;
        self NotifyOnPlayerCommand("bw_cl_next", "+actionslot 3");
    }
    self IPrintLnBold("CLASS: ^3" + names[self.bw_cl_mine - 1] + "^7  (D-pad left = next)");
    self thread bw_cl_pick_listen(names);
    secs = GetDvarInt("bw_cl_secs");
    if(secs < 3)
        secs = 3;
    wait(secs);
    self notify("bw_cl_pick_end");
}

bw_cl_pick_listen(names)
{
    self endon("disconnect");
    self endon("bw_cl_pick_end");
    while(true)
    {
        self waittill("bw_cl_next");
        self.bw_cl_mine++;
        if(self.bw_cl_mine > names.size)
            self.bw_cl_mine = 1;
        self IPrintLnBold("CLASS: ^3" + names[self.bw_cl_mine - 1]);
    }
}

bw_cl_map_ok(mode, list)
{
    if(mode == "all")
        return true;
    hit = false;
    m = GetDvar("mapname");
    l = StrTok(list, ",");
    for(i = 0; i < l.size; i++)
    {
        if(IsSubStr(m, l[i]))
            hit = true;
    }
    if(mode == "only")
        return hit;
    return !hit;
}

bw_cl_strip()
{
@@STRIP@@
}

bw_cl_gun(name)
{
@@GIVE@@
}

bw_cl_equip(name, slot)
{
@@EQUIP@@
}

bw_cl_stock(perk)
{
@@PERK@@
}
@@BUFF@@
@@CLASSES@@
"""

MP_PARTS = {
    "bo2zm": {
        "file": "scripts\\zm\\bw_classes.gsc", "mode": "zombies", "delay": "1.5",
        "includes": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;\n#include maps\\mp\\zombies\\_zm_utility;",
        "howto": "Plutonium T6 runs init() from storage\\t6\\scripts\\zm\\ by itself.",
        "strip": "    w = self GetWeaponsListPrimaries();\n    for(i = 0; i < w.size; i++)\n        self TakeWeapon(w[i]);",
        "give": ("    if(self HasWeapon(name))\n    {\n        self GiveMaxAmmo(name);\n        return;\n    }\n"
                 "    self maps\\mp\\zombies\\_zm_weapons::weapon_give(name, false, false, true);\n"
                 "    self SwitchToWeapon(name);"),
        "equip": ("    self GiveWeapon(name);\n    self GiveMaxAmmo(name);\n    if(slot == \"lethal\")\n"
                  "        self maps\\mp\\zombies\\_zm_utility::set_player_lethal_grenade(name);\n    else\n"
                  "        self maps\\mp\\zombies\\_zm_utility::set_player_tactical_grenade(name);"),
        "perk": "    if(!self HasPerk(perk))\n        self maps\\mp\\zombies\\_zm_perks::give_perk(perk, false);",
    },
    "bo2mp": {
        "file": "scripts\\mp\\bw_classes.gsc", "mode": "multiplayer", "delay": "0.1",
        "includes": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;",
        "howto": "Plutonium T6 runs init() from storage\\t6\\scripts\\mp\\ by itself.",
        "strip": "    self TakeAllWeapons();\n    self GiveWeapon(\"knife_mp\");",
        "give": "    self GiveWeapon(name);\n    self GiveMaxAmmo(name);\n    self SwitchToWeapon(name);",
        "equip": ("    self GiveWeapon(name);\n    self SetWeaponAmmoClip(name, 2);\n    if(slot == \"lethal\")\n"
                  "        self SetOffhandPrimaryClass(name);\n    else\n        self SetOffhandSecondaryClass(name);"),
        "perk": "    self SetPerk(perk);",
    },
    "iw4x": {
        "file": "scripts\\bw_classes.gsc", "mode": "multiplayer + survival", "delay": "0.1",
        "includes": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;",
        "howto": "IW4x runs init() from <MW2>\\userraw\\scripts\\ by itself.",
        "strip": "    self TakeAllWeapons();",
        "give": "    self GiveWeapon(name);\n    self GiveMaxAmmo(name);\n    self SwitchToWeapon(name);",
        "equip": ("    self GiveWeapon(name);\n    self SetWeaponAmmoClip(name, 2);\n    if(slot == \"lethal\")\n"
                  "        self SetOffhandPrimaryClass(\"frag\");\n    else\n        self SetOffhandSecondaryClass(\"flash\");"),
        "perk": "    self maps\\mp\\perks\\_perks::givePerk(perk);",
    },
    "iw5": {
        "file": "scripts\\bw_classes.gsc", "mode": "multiplayer + survival", "delay": "0.1",
        "includes": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;",
        "howto": "Plutonium IW5 runs init() from storage\\iw5\\scripts\\ by itself.",
        "strip": "    self TakeAllWeapons();",
        "give": "    self GiveWeapon(name);\n    self GiveMaxAmmo(name);\n    self SwitchToWeapon(name);",
        "equip": ("    self GiveWeapon(name);\n    self SetWeaponAmmoClip(name, 2);\n    if(slot == \"lethal\")\n"
                  "        self SetOffhandPrimaryClass(\"frag\");\n    else\n        self SetOffhandSecondaryClass(\"flash\");"),
        "perk": "    self GivePerk(perk, false);",
    },
    "cod4": {
        "file": "maps\\mp\\gametypes\\_bw_classes.gsc", "mode": "multiplayer", "delay": "0.1",
        "includes": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;",
        "howto": "Add  thread maps\\mp\\gametypes\\_bw_classes::init();  to your mod's _rank.gsc / gametype init().",
        "strip": "    self TakeAllWeapons();",
        "give": "    self GiveWeapon(name);\n    self GiveMaxAmmo(name);\n    self SwitchToWeapon(name);",
        "equip": ("    self GiveWeapon(name);\n    self SetWeaponAmmoClip(name, 1);\n    if(slot == \"tactical\")\n"
                  "        self SetOffhandSecondaryClass(\"flash\");"),
        "perk": "    self SetPerk(perk);",
    },
}
IW_BUFF = r"""
// our perks as Blackwing buffs (iw_mods_gen.py bw_buffs.gsc listens for "bw_buff_give"); free for a class
bw_cl_buff(id)
{
    if(!isdefined(self.bw_credits))
        self.bw_credits = 0;
    self.bw_credits = self.bw_credits + 100000;
    self notify("bw_buff_give", id);
    wait(0.05);
}
"""
MP_KNOWN = {"TakeAllWeapons", "SetOffhandPrimaryClass", "SetOffhandSecondaryClass", "GivePerk", "givePerk",
            "weapon_give", "set_player_lethal_grenade", "set_player_tactical_grenade", "give_perk", "add_to_player_score",
            "bw_give", "NotifyOnPlayerCommand", "TakeWeapon", "GiveWeapon", "SwitchToWeapon", "HasWeapon"}


def mp_script(game, d, mp, cat=None):
    cat = cat if cat is not None else guns()
    key = ("bo2mp" if mp else "bo2zm") if game == "bo2" else game
    P = MP_PARTS[key]
    fns = []
    for i, c in enumerate(d["classes"], 1):
        fns += _mp_class_fn(game, i, c, cat, mp)
    disp = ["bw_cl_give_class(c)", "{"]
    for i, c in enumerate(d["classes"], 1):
        disp += ["    if(c == %d)" % i, "    {",
                 "        if(!bw_cl_map_ok(%s, %s))" % (_q(c["maps"]["mode"]), _q(",".join(c["maps"]["list"]))),
                 "            return false;", "        self bw_cl_give_%d();" % i, "        return true;", "    }"]
    disp += ["    return false;", "}", ""]
    o = d["options"]
    gsc = (MP_GSC.replace("@@FILE@@", os.path.basename(P["file"])).replace("@@TITLE@@", game_targets().get(game, game))
           .replace("@@MODE@@", P["mode"]).replace("@@STAMP@@", _stamp()).replace("@@N@@", str(len(d["classes"])))
           .replace("@@HOWTO@@", P["howto"]).replace("@@INCLUDES@@", P["includes"]).replace("@@DELAY@@", P["delay"])
           .replace("@@REFILL@@", "1" if o["mode"] == "refill" else "0").replace("@@SPICK@@", "1" if o["spawn_pick"] else "0")
           .replace("@@SECS@@", str(o["pick_seconds"])).replace("@@REPLACE@@", "1" if o["replace_start"] else "0")
           .replace("@@NAMES@@", ",".join(c["name"].replace(",", " ") for c in d["classes"]))
           .replace("@@STRIP@@", P["strip"]).replace("@@GIVE@@", P["give"]).replace("@@EQUIP@@", P["equip"])
           .replace("@@PERK@@", P["perk"]).replace("@@BUFF@@", IW_BUFF if game in ("iw4x", "iw5") else "")
           .replace("@@CLASSES@@", "\n".join(disp + fns)))
    return P["file"], gsc


def classtable_csv(game, d, cat=None):
    """statsTable / classTable style preset rows (reference for a mod's custom-class table: UNVERIFIED columns)"""
    cat = cat if cat is not None else guns()
    rows = ["# Blackwing Class Maker presets for %s - statsTable / classTable STYLE (UNVERIFIED column layout:" % game,
            "# match it to your mod's mp/classTable.csv). index,name,primary,primary_attachments,secondary,lethal,tactical,"
            "perk1,perk2,perk3"]
    for i, c in enumerate(d["classes"], 1):
        base, _ = gun_name(game, c["primary"]["gun"], cat, mp=True)
        sec, _ = gun_name(game, c["secondary"]["gun"], cat, mp=True)
        st = [s for s in (stock_name(game, p, mp=True) for p in c["stock_perks"]) if s][:3]
        st += [""] * (3 - len(st))
        rows.append(",".join([str(i), c["name"].replace(",", " "), mp_weapon(game, base, c["primary"]["attachments"]) if base else "",
                              "+".join(c["primary"]["attachments"]), mp_weapon(game, sec, []) if sec else "",
                              equip_name(game, c["lethal"], mp=True), equip_name(game, c["tactical"], mp=True)] + st))
    return "\n".join(rows) + "\n"


def build_mp(game, data, out, log=None):
    d = normalize(data)
    cat = guns()
    res = {"game": game, "ok": False, "files": [], "checks": [], "errors": [], "verified": verified_label(game), "notes": []}
    variants = [(False, "zombies"), (True, "multiplayer")] if game == "bo2" else [(True, "multiplayer")]
    try:
        import t6iw_target as TT
    except Exception:  # noqa: BLE001
        TT = None
    for mp, word in variants:
        rel, gsc = mp_script(game, d, mp, cat)
        if game == "cod4":
            rel = os.path.join("mods", "blackwing", rel)
        p = os.path.join(out, rel)
        _write(p, gsc, crlf=True)
        res["files"].append(p)
        if TT is not None:
            lint = TT.lint_gsc(gsc, "iw4x" if game == "cod4" else game, extra_known=MP_KNOWN)
        else:
            lint = brace_problems(gsc)
        res["checks"].append(("%s structure lint (%s)" % (game, word), not lint, "; ".join(lint)))
    if True:
        csvp = os.path.join(out, "mods", "blackwing", "mp", "classtable_bw.csv") if game == "cod4" else \
            os.path.join(out, "classtable_presets.csv")
        _write(csvp, classtable_csv(game, d, cat))
        res["files"].append(csvp)
    _write(os.path.join(out, "README.txt"), README_MP.format(
        title=game_targets().get(game, game), stamp=_stamp(), verified=res["verified"],
        files="\n".join("  " + os.path.relpath(f, out) for f in res["files"]), how=MP_HOWTO[game],
        checks=_checks_txt(res["checks"])), crlf=True)
    res["ok"] = all(c[1] for c in res["checks"])
    return res


MP_HOWTO = {
    "bo2": ("Zombies: copy scripts\\zm\\bw_classes.gsc to %LOCALAPPDATA%\\Plutonium\\storage\\t6\\scripts\\zm\\ (our perks:\n"
            "the Perk Maker's BO2 bw_perks.gsc must be there too, or set bw_cl_ourperks 0). Multiplayer: copy\n"
            "scripts\\mp\\bw_classes.gsc to ...\\storage\\t6\\scripts\\mp\\ (gives the class after the game's own loadout).\n"
            "BO2 MP custom classes live in the player's stats (no moddable class table on Plutonium): this script is the\n"
            "loadout path; classtable_presets.csv is a reference."),
    "iw4x": ("Copy scripts\\bw_classes.gsc to <MW2>\\userraw\\scripts\\. Our perks become Blackwing buffs when the\n"
             "MW2 bw_buffs.gsc (iw_mods_gen.py) runs too. classtable_presets.csv = mp/classTable.csv style reference for\n"
             "a mod's default classes (UNVERIFIED column layout)."),
    "iw5": ("Copy scripts\\bw_classes.gsc to %LOCALAPPDATA%\\Plutonium\\storage\\iw5\\scripts\\. Our perks become buffs\n"
            "with the MW3 bw_buffs.gsc. Survival: the same script gives the class at each spawn (the wave script from\n"
            "iw_mods_gen.py). classtable_presets.csv = classTable style reference."),
    "cod4": ("CoD4 mod (mods\\blackwing): copy mods\\blackwing into <CoD4>\\Mods\\, add\n"
             "  thread maps\\mp\\gametypes\\_bw_classes::init();\n"
             "to the mod's copy of maps\\mp\\gametypes\\_rank.gsc init(), and mp\\classtable_bw.csv is the statsTable-style\n"
             "preset reference for the mod's own mp\\classtable.csv (merge by hand: UNVERIFIED columns)."),
}
README_MP = """BLACKWING CLASS MAKER - {title} - generated {stamp}
{verified}

Files:
{files}

{how}

Menu: the Blackwing Menu Maker's output for this game carries the CLASSES rows (dvars bw_cl_pick / bw_cl_refill /
bw_cl_now) where that backend exists; otherwise set the dvar from the console: /set bw_cl_pick 2
No rarity / armor / field upgrades in these games. Attachments: as the game names them (max per gun differs).

Checks:
{checks}
"""


# ------------------------------------------------------------------------------------------------ menu rows (F7)
def menu_rows(data):
    d = normalize(data)
    names = [c["name"] for c in d["classes"]][:30]
    ww = [w[0] for w in wonder_list()]
    return [
        {"key": "CLASSES/Wonder Weapon", "label": "Wonder Weapon",
         "desc": "Start with this wonder weapon. [ ] = the BO7 gun it uses. Works with or without a class.",
         "kind": "cycle", "hidden": False, "needs": "", "custom": True,
         "export": {"dvar": "bw_cl_ww", "values": [str(i) for i in range(len(ww) + 1)], "labels": ["OFF"] + ww}},
        {"key": "CLASSES/Class", "label": "Class", "desc": "Loadout everyone spawns with (D-pad left at spawn = own pick).",
         "kind": "cycle", "hidden": False, "needs": "", "custom": True,
         "export": {"dvar": "bw_cl_pick", "values": [str(i) for i in range(len(names) + 1)], "labels": ["OFF"] + names}},
        {"key": "CLASSES/Class Mode", "label": "Class Mode", "desc": "First spawn only, or the class again on every respawn.",
         "kind": "cycle", "hidden": False, "needs": "", "custom": True,
         "export": {"dvar": "bw_cl_refill", "values": ["0", "1"], "labels": ["Start Loadout Only", "Refill On Respawn"]}},
        {"key": "CLASSES/Give Class Now", "label": "Give Class Now", "desc": "Gives the picked class to every player now.",
         "kind": "cycle", "hidden": False, "needs": "", "custom": True,
         "export": {"dvar": "bw_cl_now", "values": ["0", "1"], "labels": ["-", "GIVE"]}},
    ]


def layout_path():
    return os.environ.get("BW_CLASS_LAYOUT") or os.path.join(REPO, "data", "menu_layout.json")


def apply_menu(data, tab_id="setup", path=None):
    """put / refresh the CLASSES rows in the F7 Menu Maker layout (the 6-tab strip is full: they join MATCH SETUP).
    Uses edit_lock on the layout (claude-menu-redesign / claude-menu-features edit it too). -> (ok, message)"""
    import edit_lock
    p = path or layout_path()
    if not edit_lock.acquire(p, LOCK_OWNER, ttl=600, wait=30, note="Class Maker CLASSES rows"):
        who = edit_lock.who_has(p) or {}
        return False, "menu layout is locked by %s - try again later" % who.get("owner", "?")
    try:
        with open(p, encoding="utf-8") as fh:
            L = json.load(fh)
        rows = menu_rows(data)
        keys = {r["key"] for r in rows}
        where = None
        for t in L.get("tabs") or []:
            old = [r for r in t.get("rows") or [] if r.get("key") in keys]
            if old:
                where = t
            t["rows"] = [r for r in t.get("rows") or [] if r.get("key") not in keys]
        if where is None:
            where = next((t for t in L.get("tabs") or [] if t.get("id") == tab_id), None) or (L.get("tabs") or [None])[0]
        if where is None:
            return False, "the layout has no tabs"
        where["rows"].extend(rows)
        L["stamp"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(L, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.replace(p + ".tmp", p)
        return True, "CLASSES rows (%d) in tab '%s' of %s - rebuild the menu in the Menu Maker" % (len(rows),
                                                                                                  where.get("title"), p)
    finally:
        edit_lock.release(p, LOCK_OWNER)


# ------------------------------------------------------------------------------------------------ build
def _stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def _write(path, text, crlf=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as fh:
        fh.write(text)
    return path


def _checks_txt(checks):
    return "\n".join("  [%s] %s%s" % ({True: "OK", False: "FAIL", None: "SKIP"}[ok], name, (" - " + det) if det else "")
                     for name, ok, det in checks) or "  (none)"


def build(game, data=None, log=None, pool=True):
    """one game -> result dict; output D:\\zm_bo7_staging\\classes\\<game>\\ (cleaned first)"""
    data = load() if data is None else normalize(data)
    if game not in GAMES:
        raise ValueError("unknown game %r (known: %s)" % (game, ", ".join(GAMES)))
    out = os.path.join(out_root(), game)
    if os.path.isdir(out):
        shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    errs, _w = check(data)
    if game == "bo7":
        r = build_bo7(data, out, log, pool=pool)
    elif game == "bo3":
        r = build_bo3(data, out, log)
    elif game in ("waw", "bo1"):
        r = build_old(game, data, out, log)
    else:
        r = build_mp(game, data, out, log)
    r["errors"] = errs + r.get("errors", [])
    r["out"] = out
    r["ok"] = r["ok"] and not errs
    write_root_readme()
    return r


def build_all(data=None, log=None, pool=True):
    return {g: build(g, data, log, pool=(pool and g == "bo7")) for g in GAMES}


def write_root_readme():
    lab = game_targets()
    lines = ["BLACKWING CLASS MAKER - staged outputs (%s)" % _stamp(),
             "Made by tools\\class_maker.pyw / tools\\class_core.py from data\\classes\\classes.json.", ""]
    for g in GAMES:
        lines.append("  %-5s %-22s %s" % (g, lab.get(g, g), verified_label(g)))
    lines += ["", "Each folder has its own README.txt (install steps, checks). BO7 is staged only: main Claude installs."]
    _write(os.path.join(out_root(), "README.txt"), "\n".join(lines) + "\n")


def install_bo7(data=None, log=print):
    """Build Class Maker for BO7, back up live gsc_src\\zm_blackwing_weapons.gsc, install, and compile bundles."""
    import subprocess
    data = data or load()
    r = build("bo7", data, log=log, pool=False)
    if not r.get("ok"):
        return False, "BO7 class build failed: " + "; ".join(r.get("errors") or [])
    staged = os.path.join(r["out"], "gsc_src", "zm_blackwing_weapons.gsc")
    if not os.path.isfile(staged):
        return False, "Missing staged zm_blackwing_weapons.gsc at " + staged
    live = os.path.join(kronos_dir(), "mods", "blackwing_menu", "gsc_src", "zm_blackwing_weapons.gsc")
    if os.path.isfile(live):
        shutil.copy2(live, live + ".bak_class_maker")
    shutil.copy2(staged, live)
    p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "gsc_bundle.py"), "install"],
                       capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        return False, "gsc_bundle install failed: " + ((p.stdout or "") + (p.stderr or ""))[-400:]
    return True, "Installed Class Maker live into " + live + " and rebuilt BO7 bundles."


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    dp = None
    if "--data" in argv:
        dp = argv[argv.index("--data") + 1]
    data = load(dp)
    if argv[0] == "install":
        ok, msg = install_bo7(data)
        print(msg)
        return 0 if ok else 1
    if argv[0] == "check":
        e, w = check(data)
        for x in e:
            print("ERROR", x)
        for x in w:
            print("WARN ", x)
        print("RESULT " + json.dumps({"errors": len(e), "warnings": len(w), "classes": len(data["classes"])}))
        return 1 if e else 0
    if argv[0] == "build":
        g = argv[1] if len(argv) > 1 and not argv[1].startswith("-") else "all"
        pool = "--no-pool" not in argv
        rs = build_all(data, pool=pool) if g == "all" else {g: build(g, data, pool=pool)}
        for k, r in rs.items():
            print("%-5s %s  %s" % (k, "OK  " if r["ok"] else "FAIL", r["out"]))
            for name, ok, det in r["checks"]:
                print("      [%s] %s %s" % ({True: "OK", False: "FAIL", None: "SKIP"}[ok], name, det or ""))
            for e in r["errors"]:
                print("      ERROR", e)
        print("RESULT " + json.dumps({k: {"ok": r["ok"], "out": r["out"]} for k, r in rs.items()}))
        return 0 if all(r["ok"] for r in rs.values()) else 1
    if argv[0] == "menu":
        if "--apply" in argv:
            ok, msg = apply_menu(data)
            print(msg)
            return 0 if ok else 1
        print(json.dumps(menu_rows(data), indent=1))
        return 0
    if argv[0] == "save-default":
        print(save(default_data(), dp))
        return 0
    print("unknown command %s" % argv[0])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
