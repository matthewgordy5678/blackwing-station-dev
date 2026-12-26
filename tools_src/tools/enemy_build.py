"""Blackwing Enemy Maker: data, checks, GSC writer, Test-in-BO7 switch (main pc helper ENEMY MAKER, 11-29). No window here.
The window is tools\\enemy_maker.pyw. Standard library only (acts.exe does the compile check).

    py -3 enemy_build.py check                     checks of data\\enemies\\enemies.json (nothing written)
    py -3 enemy_build.py build [--stage <dir>]     writes the GSC into a stage folder, compiles it (acts gscc -g bo7
                                                   -p pc), gscd -a must show 0 GetZero, builtin audit vs Forge / Phantom
    py -3 enemy_build.py build --apply             the same, then (all checks passed) backup + copy into
                                                   mods\\blackwing_menu\\scripts\\zm_blackwing_enemies.gsc
    py -3 enemy_build.py switch on|off|status      Test in BO7: the Kronos store file kronos\\blackwing_enemies\\settings.json
    py -3 enemy_build.py preview [--rounds 40]     the round plan as text (which enemies appear in which rounds)
    py -3 enemy_build.py swz on [--pct 100|looks] [--own 1|0] [--wear auto|over|replace]|off|status   STAR WARS ZOMBIES switch (kronos\\blackwing_sw_zombies\\settings.json)
    py -3 enemy_build.py swz map [--map zm_sat_hornet]  BO3 Star Wars zombie type -> BO7 look-alike body per map

SOURCE OF TRUTH: data\\enemies\\enemies.json. The GSC is generated from it (tools\\enemy_gsc_template.gsc + a data
block). The GSC is OFF by default: it does nothing until the switch file exists (or dvar bw_enemies is 1).
The switch file is outside kronos\\mods, so it never ships in the Drive zip.
Assets (AI types, BO7 bodies, FX) come from tools\\asset_index.py (the Asset Browser API), else from the Forge Lua.
The last line printed by build is "RESULT <json>".
"""
import copy
import datetime
import glob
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
except ImportError:
    bw_paths = None
    WORKBENCH = os.path.dirname(HERE)
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    BACKUP_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
WORKBENCH = os.environ.get("BW_ENEMYMAKER_WORKBENCH") or WORKBENCH   # tests: a sandbox copy
KRONOS = os.environ.get("BW_ENEMYMAKER_KRONOS") or KRONOS
BACKUP_ROOT = os.environ.get("BW_ENEMYMAKER_BACKUP") or BACKUP_ROOT

DATA_JSON = os.path.join(WORKBENCH, "data", "enemies", "enemies.json")
TEMPLATE = os.path.join(HERE, "enemy_gsc_template.gsc")
GSC_NAME = "zm_blackwing_enemies.gsc"
# Kronos keeps at most 64 custom scripts: blackwing_menu's sources live in gsc_src and tools\gsc_bundle.py packs them
# into the zm_bwb_*.gsc bundles in scripts\ (GSC 64 LIMIT, 11-29). Write to mod writes the source, then installs.
MOD_SRC_DIR = os.path.join(KRONOS, "mods", "blackwing_menu", "gsc_src")
MOD_GSC = os.path.join(MOD_SRC_DIR, GSC_NAME)
BUNDLER = os.path.join(HERE, "gsc_bundle.py")
NO_BUNDLE = bool(os.environ.get("BW_ENEMYMAKER_NO_BUNDLE"))
SW_STORE_DIR = os.path.join(KRONOS, "blackwing_sw_zombies")
SW_STORE = os.path.join(SW_STORE_DIR, "settings.json")
SW_OUT = os.path.join(KRONOS, "blackwing_sw_zombies_out", "state.json")
STORE_DIR = os.path.join(KRONOS, "blackwing_enemies")
STORE = os.path.join(STORE_DIR, "settings.json")
OUT_STATE = os.path.join(KRONOS, "blackwing_enemies_out", "state.json")
LOG = os.path.join(os.path.dirname(KRONOS), "poi_reg.log")
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingEnemyMaker")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

KINDS = ["variant", "special"]
KIND_HELP = {"variant": "round zombies of this subclass are turned into it (works on every map that spawns that subclass)",
             "special": "spawned by our script on top of the round (only on maps that have its AI type loaded)"}
HEALTH_MODES = ["stock", "bo3", "linear"]
HEALTH_HELP = {"stock": "the zombie's own BO7 health x pct %", "bo3": "BO3 curve (150, +100 a round to 9, then x1.1) x pct %",
               "linear": "base + per_round x (round - 1), x pct %"}
SPEEDS = ["walk", "run", "sprint", "super"]
THEMES = ["any", "star_wars", "harvest"]
DROPS = ["", "full_ammo", "insta_kill", "double_points", "nuke", "carpenter", "fire_sale", "bonus_points_team", "full_armor"]
# ability code -> (name, a1, a2, a3, a4 labels, GSC verdict)
ABILITIES = {
    "none": (0, [], "-"),
    "explode": (1, ["radius", "damage at centre"], "REAL: on death, FX + damage to players in the radius (scripted, not a BO7 explosion)"),
    "burn_trail": (2, ["drop a pool every (s)", "pool lasts (s)", "pool radius", "damage a second"],
                   "REAL: fire FX pools on the floor that hurt players standing in them; a bigger pool where it dies unless headshot"),
    "shoot": (3, ["cooldown (s)", "range", "damage a hit", "hit chance %"],
              "SCRIPTED: line-of-sight check + shock FX at both ends + damage. No real projectile / gun / aim animation "
              "(BO7 zombie AI cannot be given a weapon from GSC). For real shooting pick an AI type that shoots by itself "
              "(Mangler arm cannon, Endgame soldiers - only where that map loads them)"),
    "shield": (4, ["shield points", "% of each hit it takes", "shield FX every (s)"],
               "REAL: a damage hook takes that share of each hit until the shield points are gone; FX pulse while up. "
               "No bubble model (no new models in Kronos)"),
    "heal_others": (5, ["cooldown (s)", "radius", "heal % of max health"], "REAL: heals nearby zombies (health only), green glow"),
    "teleport": (6, ["cooldown (s)", "only if the target is farther than", "lands this far from the target"],
                 "LIKELY: forceteleport onto the navmesh next to the target (works on Forge friendlies; untested on zombies)"),
}
ABILITY_NAMES = list(ABILITIES)
CAN_DO = [
    ("health per round (stock x %, BO3 curve, linear) + more per player + a cap", "REAL", "maxhealth / health on the AI, used by 6 of our files"),
    ("speed mix by round (walk / run / sprint / super sprint)", "REAL", "zombie_utils speed stack, used by rules / modes / events"),
    ("damage they deal to players (%)", "LIKELY", "wraps the stock player-damage modifier (custom_perks does the same); needs a test"),
    ("which enemies appear in which rounds + spawn weights", "REAL", "our own pick when a round zombie appears"),
    ("max alive per type + zombie cap (56)", "REAL", "counted every 0.5 s from getaiarray"),
    ("extra special enemies spawned by us", "LIKELY", "mp_agent::spawnnewagentaitype (Forge / custom_perks); only types the map loads"),
    ("special round with a boss that must die before the round ends", "LIKELY",
     "level.var_83fdd8a41f82d910 is the stock round-end check (zm_round_logic dump): false = another wave"),
    ("points + power-up drop on kill", "REAL", "currency::add_currency_amount + powerups::powerup_drop, both used by our files"),
    ("glow / tint", "PARTLY", "FX on a tag (j_spine4) or at the feet; a real colour tint is NOT possible (no new materials)"),
    ("body model", "UNPROVEN", "setmodel on a live zombie can lose its head / gibs; off unless settings.allow_body_swap = 1"),
    ("your own characters on zombies (Star Wars)", "UNPROVEN",
     "ZOMBIE LOOKS, map 'my characters': bw_ch_* models of a character pack, on the maps that pack loads on. The game tries 3 first; "
     "'Last match result' says PROVEN once a bullet hurt one"),
    ("new enemy animations", "NOT POSSIBLE", "every enemy walks and hits like the BO7 AI it is; only its look, name and rules are ours"),
    ("frost weakness (Lava Fiends take double frost damage)", "NOT YET", "stored in the data (weak_to) but the GSC cannot tell a frost hit yet"),
    ("Star Wars look on BO7 bodies (maps without your characters)", "LIKELY",
     "ran in a match on Totenreich 12-22 (12 zombies dressed): setmodel + attach of BO7 zombie bodies the map loads (Forge lists); own switch bw_sw_zombies; check the 'k1 swz:' log lines"),
]

BO7_SUBCLASSES = ["zombie_base", "zombie_base_armored_light", "zombie_base_armored_heavy", "zombie_base_armored_agni",
                  "zombie_base_toxic", "zombie_base_luna", "zombie_base_abom_crawler", "zombie_hellhound", "zombie_vermin",
                  "zombie_parasite", "zombie_shade", "zombie_mimic", "zombie_abom", "zombie_amalgam", "zombie_mangler",
                  "zombie_disciple", "zombie_ghoul", "zombie_callisto", "zombie_galileo", "zombie_karkinos", "zombie_loom",
                  "zombie_loom_minion", "zombie_methone", "zombie_orion", "zombie_viper", "zombie_viper_mini"]
DUMP_AITYPES = os.path.join(bw_paths.voices_root(), "gsc_dec", "scripts", "common", "ai", "aitypes") if bw_paths else ""

RESULT = {"ok": False, "steps": [], "warnings": [], "changed": [], "backup": None}


def say(s):
    print(s, flush=True)


def step(name, ok, detail=""):
    RESULT["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
    say(("PASS " if ok else "FAIL ") + name + (("  - " + detail) if detail else ""))
    return ok


# ===================================================================================================== data
def load(path=None):
    with open(path or DATA_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def save(data, path=None):
    p = path or DATA_JSON
    if isinstance(data.get("star_wars_zombies"), dict):
        import sw_zombie_map
        data = dict(data, star_wars_zombies=sw_zombie_map.for_file(data["star_wars_zombies"]))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)


def new_enemy(eid="new_enemy"):
    return {"id": eid, "name": "New Enemy", "kind": "variant", "subclass": "zombie_base", "aitype": "", "fallback": "",
            "body": "", "health": {"mode": "stock", "pct": 100, "base": 150, "per_round": 100, "per_player_pct": 0, "max": 0},
            "speed": [{"from": 1, "walk": 100, "run": 0, "sprint": 0, "super": 0}], "damage_pct": 100,
            "ability": "none", "ability_args": [], "first_round": 1, "last_round": 0, "weight": 10, "max_alive": 0,
            "points": 0, "drop": "", "drop_pct": 0, "fx": "", "fx_tag": "j_spine4", "fx_every": 0, "theme": "any",
            "weak_to": "", "notes": ""}


def enemy_by_id(data, eid):
    for e in data.get("enemies", []):
        if e.get("id") == eid:
            return e
    return None


def _int(v, d=0):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return d


# ===================================================================================================== assets
_AI = None


def _asset_index():
    try:
        import asset_index
        return asset_index
    except Exception:  # noqa: BLE001 - optional module (Asset Browser agent)
        return None


def ai_types():
    """[(name, label, tags)] every BO7 AI spawn type we know (Asset Browser, else the Forge spawn lists)"""
    global _AI
    if _AI is not None:
        return _AI
    out = []
    A = _asset_index()
    if A is not None:
        try:
            for e in A.search(kind="ai", text=""):
                out.append((e["name"], e.get("label", ""), e.get("tags", [])))
        except Exception:  # noqa: BLE001
            out = []
    if not out:
        p = os.path.join(KRONOS, "mods", "forge_tool", "lua", "zm_builder_post.lua")
        try:
            src = open(p, encoding="utf-8", errors="replace").read()
            for lab, name, cat in re.findall(r'\{"([^"]*)","(sat_spawner_[a-z0-9_]+)","([a-z]*)"\}', src):
                out.append((name, lab, [cat] if cat else []))
        except OSError:
            pass
    _AI = sorted(set((n, l, tuple(t)) for n, l, t in out))
    _AI = [(n, l, list(t)) for n, l, t in _AI]
    return _AI


def subclasses():
    """BO7 zombie subclasses (getaitypefromsubclass names): the dump's aitypes folders + our known list"""
    s = set(BO7_SUBCLASSES)
    if os.path.isdir(DUMP_AITYPES):
        s.update(d for d in os.listdir(DUMP_AITYPES) if d.startswith("zombie_"))
    return ["any"] + sorted(s)


def search_assets(kind, text="", limit=400):
    """[(name, label, proven)] for kind 'ai' | 'body' | 'fx'"""
    A = _asset_index()
    words = [w for w in (text or "").lower().split() if w]
    if kind == "ai":
        rows = [(n, l, "zombies" in t or "used_in_mod" in t) for n, l, t in ai_types()]
    elif A is not None:
        try:
            ents = A.search(kind=kind, text="")
            rows = [(e["name"], e.get("label", ""), bool(e.get("proven"))) for e in ents]
            if kind == "body":  # zombie bodies are in the prop pool too
                rows += [(e["name"], e.get("label", ""), bool(e.get("proven"))) for e in A.search(kind="prop", text="zmb")
                         if re.match(r"^(body_)?c_[a-z0-9]+_zmb_", e["name"]) and ("body" in e["name"] or "zombie" in e["name"])]
        except Exception:  # noqa: BLE001
            rows = []
    else:
        rows = []
    if kind == "fx":  # the FX our working files load always come first (proven in game)
        rows = [(n, "used by our working files", True) for n in KNOWN_FX] + rows
    seen, out = set(), []
    for n, l, pr in rows:
        if n in seen:
            continue
        hay = (n + " " + (l or "")).lower()
        if all(w in hay for w in words):
            seen.add(n)
            out.append((n, l, pr))
    out.sort(key=lambda r: (not r[2], r[0]))
    return out[:limit]


KNOWN_FX = ["vfx_jup_ob_gameplay_zm_weapons_perk_pdh_explo_med", "vfx_t10_core_strk_napalm_fire_ground_med_1",
            "vfx_jup_ob_gameplay_zm_tesla_shock_zmb", "vfx_t10_gameplay_zm_powerup_glow_green",
            "vfx_jup_ob_gameplay_zm_rampage_inducer_despawn", "vfx_t10_gameplay_zm_weapons_frost_blast_explo",
            "vfx_sat_gameplay_zm_powerup_glow_yellow_hidewbone", "vfx_t10_gameplay_zm_augment_gas_cloud_concealing",
            "vfx_t10_gameplay_zm_ai_aether_shroud_quickmove", "vfx_t10_gameplay_zm_field_trap_light_green",
            "vfx_t10_gameplay_zm_field_trap_light_yellow", "vfx_t10_gameplay_zm_weapons_fld_frost_blast_ice_slick"]


def fx_proven(name):
    return name in KNOWN_FX


# ===================================================================================================== checks
def validate(data):
    """[(level, where, message)] level = 'error' | 'warn'"""
    out = []
    ens = data.get("enemies", [])
    ids = [e.get("id", "") for e in ens]
    known_ai = {n for n, _l, _t in ai_types()}
    subs = set(subclasses())
    for e in ens:
        w = "enemy " + str(e.get("id") or "?")
        eid = e.get("id", "")
        if not re.match(r"^[a-z][a-z0-9_]{1,30}$", eid or ""):
            out.append(("error", w, "id must be lower case letters, digits, _ (2-31 long)"))
        if ids.count(eid) > 1:
            out.append(("error", w, "the id is used twice"))
        for k in ("name", "body", "fx", "fx_tag", "aitype", "subclass"):
            if "|" in str(e.get(k, "")) or '"' in str(e.get(k, "")) or "\\" in str(e.get(k, "")):
                out.append(("error", w, "%s may not contain | \" or \\" % k))
        if not str(e.get("name", "")).strip():
            out.append(("error", w, "needs a name"))
        if e.get("kind") not in KINDS:
            out.append(("error", w, "kind must be variant or special"))
        sub = e.get("subclass", "")
        if sub and sub not in subs:
            out.append(("warn", w, "subclass %s is not a BO7 zombie subclass we know" % sub))
        if e.get("kind") == "special" and (not sub or sub == "any") and not e.get("aitype"):
            out.append(("error", w, "a special enemy needs a subclass or an AI type to spawn"))
        if e.get("aitype") and e["aitype"] not in known_ai:
            out.append(("warn", w, "AI type %s is not in the Forge / Asset Browser list" % e["aitype"]))
        if e.get("fallback") and e["fallback"] not in ids:
            out.append(("error", w, "fallback %s is not an enemy id" % e["fallback"]))
        if e.get("fallback") == eid:
            out.append(("error", w, "fallback cannot be itself"))
        h = e.get("health") or {}
        if h.get("mode") not in HEALTH_MODES:
            out.append(("error", w, "health mode must be stock, bo3 or linear"))
        if _int(h.get("pct"), 0) < 1:
            out.append(("error", w, "health pct must be 1 or more"))
        if not e.get("speed"):
            out.append(("warn", w, "no speed rows: it keeps the stock speed"))
        for r in e.get("speed") or []:
            if _int(r.get("from"), 0) < 1:
                out.append(("error", w, "speed row 'from' round must be 1 or more"))
            if sum(_int(r.get(s), 0) for s in SPEEDS) < 0:
                out.append(("error", w, "speed weights cannot be negative"))
        if e.get("ability") not in ABILITIES:
            out.append(("error", w, "unknown ability %s" % e.get("ability")))
        else:
            need = len(ABILITIES[e["ability"]][1])
            args = e.get("ability_args") or []
            if len(args) < need:
                out.append(("error", w, "ability %s needs %d numbers (%s)" % (e["ability"], need, ", ".join(ABILITIES[e["ability"]][1]))))
        if e.get("theme") not in THEMES:
            out.append(("error", w, "theme must be any, star_wars or harvest"))
        if e.get("drop") not in DROPS:
            out.append(("error", w, "unknown drop %s" % e.get("drop")))
        if e.get("body") and not data.get("settings", {}).get("allow_body_swap"):
            out.append(("warn", w, "body is set but settings.allow_body_swap is 0, so the AI keeps its own BO7 body"))
        if e.get("fx") and not fx_proven(e["fx"]):
            out.append(("warn", w, "FX %s is in the game files but not used by our working files yet" % e["fx"]))
        if _int(e.get("first_round"), 1) < 1:
            out.append(("error", w, "first round must be 1 or more"))
        if e.get("weak_to"):
            out.append(("warn", w, "weak_to (%s) is stored only: the GSC cannot detect it yet" % e["weak_to"]))
    for r in data.get("round_plan", []):
        w = "round plan %s-%s" % (r.get("from"), r.get("to") or "end")
        for k in (r.get("mix") or {}):
            if k not in ids:
                out.append(("error", w, "mix names %s, which is not an enemy" % k))
        if _int(r.get("from"), 0) < 1:
            out.append(("error", w, "'from' must be 1 or more"))
    sr_ids = []
    for s in data.get("special_rounds", []):
        w = "special round " + str(s.get("id"))
        sr_ids.append(s.get("id"))
        if not re.match(r"^[a-z][a-z0-9_]{1,30}$", s.get("id") or ""):
            out.append(("error", w, "bad id"))
        if _int(s.get("every"), 0) < 1:
            out.append(("error", w, "'every' must be 1 or more"))
        for k in (s.get("mix") or {}):
            if k not in ids:
                out.append(("error", w, "mix names %s, which is not an enemy" % k))
        if s.get("boss") and s["boss"] not in ids:
            out.append(("error", w, "boss %s is not an enemy" % s["boss"]))
        if s.get("hold") and not s.get("boss"):
            out.append(("error", w, "'hold the round' needs a boss"))
        for k in ("name", "text"):
            if "|" in str(s.get(k, "")) or '"' in str(s.get(k, "")):
                out.append(("error", w, "%s may not contain | or \"" % k))
    if len(set(sr_ids)) != len(sr_ids):
        out.append(("error", "special rounds", "an id is used twice"))
    out.extend(sw_validate(data))
    cap = _int(data.get("settings", {}).get("zombie_cap"), 56)
    if not 8 <= cap <= 64:
        out.append(("error", "settings", "zombie cap must be 8..64 (engine max 64, practical 56)"))
    return out


# ===================================================================================================== GSC
def _f(v):
    s = str(v if v is not None else "").strip()
    return s if s else "-"


def _gsc_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', "'") + '"'


def _gsc_int(n):
    n = _int(n, 0)
    return 'int("0")' if n == 0 else str(n)


def mix_text(m):
    return ",".join("%s:%d" % (k, _int(v)) for k, v in (m or {}).items() if _int(v) > 0) or "-"


def enemy_row(e):
    h = e.get("health") or {}
    ab = ABILITIES.get(e.get("ability"), ABILITIES["none"])
    args = [_int(a) for a in (e.get("ability_args") or [])] + [0, 0, 0, 0]
    vals = [e["id"], e.get("name", ""), e.get("kind", "variant"), e.get("subclass", ""), e.get("aitype", ""),
            e.get("fallback", ""), e.get("body", ""), h.get("mode", "stock"), _int(h.get("pct"), 100), _int(h.get("base"), 150),
            _int(h.get("per_round"), 0), _int(h.get("per_player_pct"), 0), _int(h.get("max"), 0), _int(e.get("damage_pct"), 100),
            ab[0], args[0], args[1], args[2], args[3], _int(e.get("first_round"), 1), _int(e.get("last_round"), 0),
            _int(e.get("weight"), 0), _int(e.get("max_alive"), 0), _int(e.get("points"), 0), e.get("drop", ""),
            _int(e.get("drop_pct"), 0), e.get("fx", ""), e.get("fx_tag", ""), _int(e.get("fx_every"), 0), e.get("theme", "any")]
    return "|".join(_f(v) for v in vals)


def data_block(data):
    st = data.get("settings", {})
    L = ["    level.bw_en_cap = %s;" % _gsc_int(st.get("zombie_cap", 56)),
         "    level.bw_en_gap = %s;" % _gsc_int(max(1, _int(st.get("special_gap_s", 8), 8))),
         "    level.bw_en_allow_body = %s;" % _gsc_int(1 if st.get("allow_body_swap") else 0)]
    for e in data.get("enemies", []):
        L.append("    level.bw_en_rows[level.bw_en_rows.size] = %s;" % _gsc_str(enemy_row(e)))
    for e in data.get("enemies", []):
        for r in sorted(e.get("speed") or [], key=lambda r: _int(r.get("from"), 1)):
            L.append("    level.bw_en_spd_rows[level.bw_en_spd_rows.size] = %s;" % _gsc_str(
                "|".join(_f(v) for v in [e["id"], _int(r.get("from"), 1)] + [_int(r.get(s), 0) for s in SPEEDS])))
    for r in sorted(data.get("round_plan", []), key=lambda r: _int(r.get("from"), 1)):
        L.append("    level.bw_en_plan_rows[level.bw_en_plan_rows.size] = %s;" % _gsc_str(
            "|".join(_f(v) for v in [_int(r.get("from"), 1), _int(r.get("to"), 0), _int(r.get("specials"), 0), mix_text(r.get("mix"))])))
    for s in data.get("special_rounds", []):
        if not s.get("enabled", True):
            continue
        L.append("    level.bw_en_sr_rows[level.bw_en_sr_rows.size] = %s;" % _gsc_str("|".join(_f(v) for v in [
            s["id"], s.get("name", ""), _int(s.get("every"), 5), _int(s.get("first"), 5), _int(s.get("last"), 0), mix_text(s.get("mix")),
            s.get("boss", ""), _int(s.get("boss_count"), 1 if s.get("boss") else 0), 1 if s.get("hold") else 0,
            _int(s.get("reinforce_s"), 0), s.get("text", ""), s.get("theme", "any"), _int(s.get("specials"), 0)])))
    # literal zeros never reach the GSC: fields are strings, numbers outside strings go through _gsc_int
    return "\n".join(L)


def rm_block():
    """12-01 ROUND MAKER data (tools\\round_build.py, data\\rounds\\rounds.json) for the template's @RMDATA@; OFF when the
    module or its data cannot be read (the GSC section then does nothing)"""
    try:
        import round_build
        return round_build.gsc_block(round_build.load())
    except Exception as e:  # noqa: BLE001 - the Enemy Maker must still build without the Round Maker
        say("Round Maker data skipped (%s): its GSC section stays OFF" % e)
        return '    level.bw_rm_on = int("0");'


def gen_gsc(data):
    with open(TEMPLATE, encoding="utf-8") as fh:
        t = fh.read()
    return t.replace("@DATA@", data_block(data)).replace("@SWDATA@", sw_block(data)).replace("@RMDATA@", rm_block())


# ===================================================================================================== compile check
def run(cmd, cwd=None, timeout=180):
    try:
        p = _acts_run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=NOWIN, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


_PROVEN = None
# engine functions BO7's own scripts call outside developer-only code (checked 12-22: weapons.gsc, agent_utils.gsc, screens.gsc,
# common_agent_damage.gsc), but no installed mod does yet. gsc_port_core's link check knows them too.
GAME_OWN = ("detach", "getattachsize", "getattachmodelname", "getattachtagname", "getnumparts", "getpartname", "hidepart", "showpart")


def builtin_audit(path):
    """every bare call the file does not define itself must appear in Forge / Phantom / our working scripts"""
    global _PROVEN
    if _PROVEN is None:
        ref = ""
        for d in ("forge_tool", "phantom_menu", "blackwing_menu", "custom_perks"):
            for p in [q for q in glob.glob(os.path.join(KRONOS, "mods", d, "scripts", "*.gsc")) if not os.path.basename(q).lower().startswith("zm_bwb_")] + glob.glob(os.path.join(KRONOS, "mods", d, "gsc_src", "*.gsc")):
                if os.path.basename(p) == GSC_NAME:
                    continue
                with open(p, encoding="utf-8", errors="replace") as fh:
                    ref += fh.read()
        _PROVEN = set(re.findall(r"(?<![\w:.])([A-Za-z_]\w*)\s*\(", ref)) | set(GAME_OWN)
    with open(path, encoding="utf-8") as fh:
        code = fh.read()
    code = re.sub(r'"[^"\n]*"', '""', re.sub(r"//[^\n]*", "", code))
    defs = set(re.findall(r"^(?:autoexec\s+)?([A-Za-z_]\w*)\s*\([^)]*\)\s*$", code, re.M))
    calls = set(re.findall(r"(?<![\w:.])([A-Za-z_]\w*)\s*\(", code))
    unknown = sorted(c for c in calls - defs - {"if", "for", "while", "return", "switch", "foreach", "int", "float"}
                     if c not in _PROVEN)
    banned = [w for w in ("physicstrace", "vectortoangles", "getdvarstring") if re.search(r"\b%s\b" % w, code)]
    return unknown, banned


def compile_check(path, work):
    unknown, banned = builtin_audit(path)
    step("builtins all seen in working BO7 mods", not unknown and not banned,
         ("unknown: " + ", ".join(unknown) if unknown else "none unknown") + ((" BANNED: " + ", ".join(banned)) if banned else ""))
    if not ACTS or not os.path.isfile(ACTS):
        msg = getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
        say("SKIP GSC compile - " + msg)
        RESULT["steps"].append({"step": "GSC compile", "ok": True, "detail": msg})
        RESULT["warnings"].append(msg + " - the GSC was not compiled on this PC")
        return
    base = os.path.join(work, "compiled", os.path.splitext(GSC_NAME)[0])
    os.makedirs(os.path.dirname(base), exist_ok=True)
    for old in (base + ".gscc",):
        if os.path.isfile(old):
            os.remove(old)
    code, txt = run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, path], cwd=os.path.dirname(ACTS))
    gscc = base + ".gscc"
    if code != 0 or not os.path.isfile(gscc):
        step("GSC compiles: " + GSC_NAME, False, txt.strip()[-1500:])
        return
    step("GSC compiles: %s (acts gscc -g bo7 -p pc)" % GSC_NAME, True, "%d bytes" % os.path.getsize(gscc))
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
    RESULT["getzero"] = zero
    step("no literal zero (GetZero) in " + GSC_NAME, zero == 0 and files > 0, "GetZero = %d" % zero if files else "gscd wrote nothing")


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def build(stage=None, apply=False, data=None):
    RESULT.update({"ok": False, "steps": [], "warnings": [], "changed": [], "backup": None})
    stage = stage or os.path.join(CACHE, "stage")
    os.makedirs(stage, exist_ok=True)
    try:
        data = data if data is not None else load()
    except (OSError, ValueError) as e:
        step("read enemies.json", False, str(e))
        return RESULT
    probs = validate(data)
    errs = [p for p in probs if p[0] == "error"]
    for lv, w, m in probs:
        if lv == "warn":
            RESULT["warnings"].append("%s: %s" % (w, m))
    step("data checks", not errs, "%d enemies, %d plan rows, %d special rounds%s" % (
        len(data.get("enemies", [])), len(data.get("round_plan", [])), len(data.get("special_rounds", [])),
        ("; " + "; ".join("%s: %s" % (w, m) for _l, w, m in errs[:6])) if errs else ""))
    if errs:
        return RESULT
    gsc = os.path.join(stage, GSC_NAME)
    with open(gsc, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(gen_gsc(data))
    step("GSC written to the stage folder", True, gsc)
    compile_check(gsc, stage)
    ok = all(s["ok"] for s in RESULT["steps"])
    if ok and apply:
        _apply(gsc)
        ok = all(s["ok"] for s in RESULT["steps"])
    RESULT["ok"] = ok
    RESULT["stage_gsc"] = gsc
    return RESULT


def game_open():
    """is BO7 running? (tests: BW_ENEMYMAKER_KRONOS = a copy, the real game does not matter there)"""
    if os.environ.get("BW_ENEMYMAKER_KRONOS") or os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", creationflags=NOWIN).stdout
    except OSError:
        return False
    return '"cod25' in out.lower()


import bw_put_in_game  # noqa: E402


@bw_put_in_game.guard("Enemy Maker", shape=lambda t: step("put in the game", False, t), good=lambda _r: all(x["ok"] for x in RESULT["steps"]))
def _apply(src):
    """one writer at a time with the Round Maker and the others (bw_put_script.Turn), from the backup to the end of the packing"""
    import bw_put_script
    with bw_put_script.Turn(BACKUP_ROOT, say):
        _apply_now(src)


def _apply_now(src):
    if game_open():
        step("BO7 is closed", False, "Close BO7 first: nothing was written into the mod.")
        return
    if os.path.isfile(MOD_GSC) and sha(MOD_GSC) == sha(src):
        step("copied into the mod", True, "already identical: " + MOD_GSC)
        bundle_install()
        return
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    bdir = os.path.join(BACKUP_ROOT, stamp + "_enemymaker")
    n = 2
    while os.path.exists(bdir):
        bdir = os.path.join(BACKUP_ROOT, "%s_enemymaker_%d" % (stamp, n))
        n += 1
    os.makedirs(bdir)
    man = []
    if os.path.isfile(MOD_GSC):
        shutil.copy2(MOD_GSC, os.path.join(bdir, GSC_NAME))
        man.append({"file": MOD_GSC, "backup": GSC_NAME})
    else:
        man.append({"file": MOD_GSC, "backup": None})
    if os.path.isfile(DATA_JSON):
        shutil.copy2(DATA_JSON, os.path.join(bdir, "enemies.json"))
    with open(os.path.join(bdir, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("Blackwing Enemy Maker backup %s. To undo: copy each backup over 'file'; a null backup means the file was "
                 "new (delete it). enemies.json = the data as it was when this build ran.\n" % stamp)
        fh.write(json.dumps(man, indent=1))
    import bw_put_script
    bw_put_script.record(bdir, GSC_NAME, "enemymaker", src)
    RESULT["backup"] = bdir
    os.makedirs(os.path.dirname(MOD_GSC), exist_ok=True)
    shutil.copy2(src, MOD_GSC)
    RESULT["changed"].append(MOD_GSC)
    step("copied into the mod source folder (backup %s)" % bdir, sha(MOD_GSC) == sha(src), MOD_GSC)
    if bundle_install() is False:
        old = os.path.join(bdir, GSC_NAME)
        if os.path.isfile(old):
            shutil.copy2(old, MOD_GSC)
        elif os.path.isfile(MOD_GSC):
            os.remove(MOD_GSC)
        bw_put_script.undone(bdir, "the bundles could not be packed: the old source came back by itself")
        say("the old script source is back" + ("" if RESULT.get("half") else ", the game loads what it loaded before"))


def bundle_install():
    """gsc_bundle.py install: packs gsc_src into the zm_bwb_*.gsc bundles Kronos loads (its own checks + backup)"""
    if NO_BUNDLE:
        say("SKIP bundle install (BW_ENEMYMAKER_NO_BUNDLE)")
        return
    if not os.path.isfile(BUNDLER):
        RESULT["warnings"].append("tools\\gsc_bundle.py not found: run the GSC Bundler before testing")
        return
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[:-len("pythonw.exe")] + "python.exe"
    say("packing the scripts the game loads: 1 to 6 minutes, longer when another build is running ...")
    code, txt = run([exe, "-I", "-B", BUNDLER, "install"], cwd=HERE, timeout=3600)
    tail = "\n".join(txt.strip().splitlines()[-6:])
    RESULT["half"] = "NOT BACK:" in txt
    return step("GSC bundles rebuilt (gsc_bundle.py install)", code == 0, tail)


def restore_last():
    """undo the last write of this script, by the Enemy Maker or the Round Maker: what was there before comes back (or the script goes when
    it was new) and the bundles are packed again, because the game loads those and not the source. Each press goes one write further back.
    Only while the script in the mod is still the one from that write. (ok, text)"""
    import bw_put_script
    with bw_put_script.Turn(BACKUP_ROOT, say):
        return _restore_now()


def _restore_now():
    if game_open():
        return False, "Close BO7 first: nothing was changed."
    import bw_put_script
    d, why = bw_put_script.last_write(MOD_GSC, GSC_NAME, BACKUP_ROOT)
    if not d:
        return False, why
    b = os.path.join(d, GSC_NAME)
    if os.path.isfile(MOD_GSC):
        shutil.copy2(MOD_GSC, os.path.join(d, "before_undo_" + GSC_NAME))
    if os.path.isfile(b):
        shutil.copy2(b, MOD_GSC)
        said = "The enemies script from before the last write is back (%s)." % os.path.basename(d)
    else:
        if os.path.isfile(MOD_GSC):
            os.remove(MOD_GSC)
        said = "The enemies script was new in the last write (%s) and is out again." % os.path.basename(d)
    RESULT.update({"ok": True, "steps": [], "warnings": [], "changed": [], "backup": None})
    bundle_install()
    ok = all(s["ok"] for s in RESULT["steps"])
    if ok:
        bw_put_script.undone(d)
        return True, said
    keep = os.path.join(d, "before_undo_" + GSC_NAME)                # source and bundles must stay a pair
    if os.path.isfile(keep):
        shutil.copy2(keep, MOD_GSC)
    return False, "Nothing was undone: the scripts could not be packed, so the last write stays in the game. See above."


# ===================================================================================================== Star Wars zombies
def sw_section(data):
    """the ZOMBIE LOOKS data (enemies.json 'star_wars_zombies'), upgraded to per-class % / start round / helmet"""
    import sw_zombie_map
    sec = data.get("star_wars_zombies")
    if not sec:
        sec = sw_zombie_map.section()
    return sw_zombie_map.upgrade(sec)


def sw_block(data):
    sec = sw_section(data)
    tot = sum(max(0, _int(c.get("pct"), 0)) for c in (sec.get("classes") or {}).values())
    L = ["    level.bw_swz_dpct = %s;" % _gsc_int(max(0, min(100, tot))),
         "    level.bw_swz_minmap = %s;" % _gsc_int(max(1, _int(sec.get("min_map_bodies"), 1)))]
    for cid, c in (sec.get("classes") or {}).items():
        # id|name|% of zombies|exact subclasses|prefix subclasses (zombie_base* = every plain zombie)|start round|helmet
        subs = c.get("subclasses") or ["zombie_base*"]
        L.append("    level.bw_swz_crow[level.bw_swz_crow.size] = %s;" % _gsc_str("|".join(_f(v) for v in [
            cid, c.get("name", cid), _int(c.get("pct"), 0), ",".join(x for x in subs if not x.endswith("*")),
            ",".join(x[:-1] for x in subs if x.endswith("*")), max(1, _int(c.get("first_round"), 1)), c.get("attach", "")])))
    for bd in sec.get("bodies") or []:
        L.append("    level.bw_swz_brow[level.bw_swz_brow.size] = %s;" % _gsc_str("|".join(_f(v) for v in [
            bd.get("class"), bd.get("map") or "any", bd.get("body"), 1 if bd.get("full_body") else 0, bd.get("attach", "")])))
    return "\n".join(L)


def sw_validate(data):
    import sw_zombie_map
    sec = data.get("star_wars_zombies")
    if not sec:
        return [("warn", "zombie looks", "no section yet: the default mapping is used")]
    return sw_zombie_map.check_section(sw_zombie_map.upgrade(copy.deepcopy(sec)))


def sw_values():
    try:
        with open(SW_STORE, encoding="utf-8") as fh:
            v = json.load(fh).get("values")
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def sw_switch(on, pct=None, own=None, wear=None):
    """the switch file of the zombie looks. on None = only keep the choices, the switch stays as it is. pct / own / wear left out =
    as they were; pct "" = no number, every look has its own %. OFF keeps the choices too (until 12-22 it threw them away)"""
    old = sw_values()
    if on is None:
        on = str(old.get("on", "")) == "1"
    if not on and not old and pct is None and own is None and wear is None:
        return "Star Wars zombies OFF"
    vals = dict(old, on="1" if on else "0", asked=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    if pct == "":
        vals.pop("pct", None)
    elif pct is not None:
        vals["pct"] = str(max(0, min(100, int(pct))))
    if own is not None:
        vals["own"] = "1" if own else "0"
    if wear is not None:
        vals["wear"] = wear if wear in ("over", "replace") else "auto"
    os.makedirs(SW_STORE_DIR, exist_ok=True)
    tmp = SW_STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"dvars": {}, "values": vals, "version": 1}, fh, indent=4)
    os.replace(tmp, SW_STORE)
    if not on:
        return "Star Wars zombies OFF (your choices are kept)"
    return "Star Wars zombies ON for the next match (%s, %s, %s)" % (
        SW_STORE, vals["pct"] + "% dressed" if "pct" in vals else "the % of each look", "only BO7 bodies" if vals.get("own") == "0" else "your characters first")


YES_NO = {"1": True, "on": True, "yes": True, "true": True, "0": False, "off": False, "no": False, "false": False}


def sw_args(argv):
    """(pct, own, wear) of 'swz on|off [--pct N|looks] [--own 1|0] [--wear auto|over|replace]'; ValueError says what is wrong"""
    got, i = {}, 2
    while i < len(argv):
        k, v = argv[i], (argv[i + 1].lower() if i + 1 < len(argv) else "")
        if k == "--pct" and (v == "looks" or (v.isdigit() and int(v) <= 100)):
            got["pct"] = "" if v == "looks" else int(v)
        elif k == "--own" and v in YES_NO:
            got["own"] = YES_NO[v]
        elif k == "--wear" and v in ("auto", "over", "replace"):
            got["wear"] = v
        else:
            raise ValueError("not understood: %s %s (--pct 0..100 or looks, --own 1 or 0, --wear auto, over or replace)" % (k, v))
        i += 2
    return got.get("pct"), got.get("own"), got.get("wear")


def sw_state():
    try:
        with open(SW_STORE, encoding="utf-8") as fh:
            v = json.load(fh).get("values", {})
        return str(v.get("on", "")) == "1", v.get("pct")
    except (OSError, ValueError):
        return False, None


def sw_last():
    try:
        with open(SW_OUT, encoding="utf-8") as fh:
            st = json.load(fh).get("values", {})
    except (OSError, ValueError):
        st = {}
    lines = []
    try:
        with open(LOG, encoding="utf-8", errors="replace") as fh:
            lines = [ln.rstrip() for ln in fh if "swz:" in ln or "bw_swz" in ln][-40:]
    except OSError:
        pass
    return st, lines


# ===================================================================================================== switch
def switch(on):
    if on:
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8") as fh:
            json.dump({"dvars": {}, "values": {"on": "1", "asked": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")},
                       "version": 1}, fh, indent=4)
        return "Enemies ON for the next match (%s)" % STORE
    if os.path.isfile(STORE):
        os.remove(STORE)
    return "Enemies OFF (switch file removed)"


def switch_state():
    try:
        with open(STORE, encoding="utf-8") as fh:
            return str(json.load(fh).get("values", {}).get("on", "")) == "1"
    except (OSError, ValueError):
        return False


def last_state():
    """what the GSC wrote last (kronos\\blackwing_enemies_out\\state.json) + the poi_reg.log lines that name our file"""
    st = {}
    try:
        with open(OUT_STATE, encoding="utf-8") as fh:
            st = json.load(fh).get("values", {})
    except (OSError, ValueError):
        pass
    lines = []
    try:
        with open(LOG, encoding="utf-8", errors="replace") as fh:
            lines = [ln.rstrip() for ln in fh if "zm_blackwing_enemies" in ln or "bw_en_" in ln][-12:]
    except OSError:
        pass
    return st, lines


# ===================================================================================================== preview
def round_table(data, rounds=40, harvest=False):
    """[(round, special_round_name or '', [(id, name, kind, weight, pct)], specials)] what the GSC will do"""
    ens = data.get("enemies", [])
    out = []
    plans = sorted(data.get("round_plan", []), key=lambda r: _int(r.get("from"), 1))
    for rn in range(1, rounds + 1):
        def theme_ok(th):
            return not ((th == "star_wars" and harvest) or (th == "harvest" and not harvest))
        sr = None
        for s in data.get("special_rounds", []):
            if not s.get("enabled", True) or not theme_ok(s.get("theme", "any")):
                continue
            f, ev, la = _int(s.get("first"), 5), _int(s.get("every"), 5), _int(s.get("last"), 0)
            if ev >= 1 and rn >= f and (la < 1 or rn <= la) and (rn - f) % ev == 0:
                sr = s
                break
        w = {}
        for e in ens:
            if rn >= _int(e.get("first_round"), 1) and (_int(e.get("last_round"), 0) < 1 or rn <= _int(e.get("last_round"), 0)) \
                    and theme_ok(e.get("theme", "any")):
                w[e["id"]] = _int(e.get("weight"), 0)
            else:
                w[e["id"]] = 0
        prow = None
        for r in plans:
            if rn >= _int(r.get("from"), 1) and (_int(r.get("to"), 0) < 1 or rn <= _int(r.get("to"), 0)):
                prow = r
        specials = _int(prow.get("specials"), 0) if prow else 0
        if sr:
            specials = _int(sr.get("specials"), 0)
        mix = (sr.get("mix") if sr else (prow.get("mix") if prow else None)) or {}
        if sr:
            w = {k: 0 for k in w}
        for k, v in mix.items():
            e = enemy_by_id(data, k)
            if e and theme_ok(e.get("theme", "any")):
                w[k] = _int(v)
        # a round zombie picks among the variants of ITS subclass (+ the "any" ones): % is within that group
        tot_s = sum(v for k, v in w.items() if (enemy_by_id(data, k) or {}).get("kind") == "special")
        rows = []
        for e in ens:
            v = w.get(e["id"], 0)
            if v < 1:
                continue
            if e.get("kind") == "variant":
                sub = e.get("subclass") or "any"
                grp = "zombie_base" if sub == "any" else sub
                tot = sum(w.get(o["id"], 0) for o in ens if o.get("kind") == "variant"
                          and (o.get("subclass") or "any") in (grp, "any"))
            else:
                tot = tot_s
            rows.append((e["id"], e.get("name", ""), e.get("kind"), v, 100.0 * v / tot if tot else 0))
        out.append((rn, (sr.get("name") if sr else ""), rows, specials, (sr.get("boss") if sr else "")))
    return out


def health_at(e, rn, players=1, stock=None):
    """the health the GSC gives enemy e in round rn (stock = the BO7 zombie's own health, if known)"""
    h = e.get("health") or {}
    pct = _int(h.get("pct"), 100)
    mode = h.get("mode", "stock")
    if mode == "stock":
        if stock is None:
            return None
        hp = int(stock * pct / 100)
    elif mode == "bo3":
        b = 150
        for r in range(2, min(rn, 200) + 1):
            b = b + 100 if r < 10 else int(b * 1.1)
        hp = int(b * pct / 100)
    else:
        hp = int((_int(h.get("base"), 150) + _int(h.get("per_round"), 0) * (rn - 1)) * pct / 100)
    if players > 1 and _int(h.get("per_player_pct"), 0) >= 1:
        hp = int(hp * (100 + _int(h.get("per_player_pct"), 0) * (players - 1)) / 100)
    mx = _int(h.get("max"), 0)
    if mx >= 1 and hp > mx:
        hp = mx
    return max(1, hp)


def speed_at(e, rn):
    row = None
    for r in sorted(e.get("speed") or [], key=lambda r: _int(r.get("from"), 1)):
        if _int(r.get("from"), 1) <= rn:
            row = r
    if not row or sum(_int(row.get(s), 0) for s in SPEEDS) < 1:
        return "stock"
    tot = sum(_int(row.get(s), 0) for s in SPEEDS)
    return " ".join("%s %d%%" % (s, round(100.0 * _int(row.get(s), 0) / tot)) for s in SPEEDS if _int(row.get(s), 0) > 0)


def preview_text(data, rounds=40, harvest=False):
    L = []
    for rn, srn, rows, specials, boss in round_table(data, rounds, harvest):
        head = "Round %2d" % rn + ("  ** %s **" % srn if srn else "") + (("  boss: " + boss) if boss else "") + \
            (("  +%d specials" % specials) if specials else "")
        L.append(head)
        for eid, name, kind, w, pct in rows:
            e = enemy_by_id(data, eid) or {}
            grp = ("of %s" % (e.get("subclass") or "any")) if kind == "variant" else "of specials"
            L.append("    %-8s %-24s %3d%% %-32s weight %d" % (kind, name, round(pct), grp, w))
    return "\n".join(L)


# ===================================================================================================== CLI
def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "check":
        probs = validate(load())
        for lv, w, m in probs:
            print("%-5s %s: %s" % (lv.upper(), w, m))
        print("%d errors, %d warnings" % (sum(1 for p in probs if p[0] == "error"), sum(1 for p in probs if p[0] == "warn")))
        return 1 if any(p[0] == "error" for p in probs) else 0
    if cmd == "build":
        stage = None
        if "--stage" in argv:
            stage = argv[argv.index("--stage") + 1]
        r = build(stage, apply="--apply" in argv)
        print("RESULT " + json.dumps(r))
        return 0 if r["ok"] else 1
    if cmd == "switch":
        what = argv[1] if len(argv) > 1 else "status"
        if what in ("on", "off"):
            print(switch(what == "on"))
        st, lines = last_state()
        print("switch: %s   GSC installed: %s" % ("ON" if switch_state() else "off", os.path.isfile(MOD_GSC)))
        print("last state: %s" % (json.dumps(st) if st else "(none yet)"))
        for ln in lines:
            print("  log: " + ln)
        return 0
    if cmd == "preview":
        n = int(argv[argv.index("--rounds") + 1]) if "--rounds" in argv else 40
        print(preview_text(load(), n, "--harvest" in argv))
        return 0
    if cmd == "swz":
        what = argv[1] if len(argv) > 1 else "status"
        if what not in ("on", "off", "status", "map"):
            print("swz on, off, status or map, not " + what)
            return 2
        if what in ("on", "off"):
            try:
                print(sw_switch(what == "on", *sw_args(argv)))
            except ValueError as e:
                print(e)
                return 2
        if what == "map":
            import sw_zombie_map
            mp = argv[argv.index("--map") + 1] if "--map" in argv else None
            print(sw_zombie_map.table(sw_section(load()), mp))
            return 0
        on, p = sw_state()
        print("Star Wars zombies switch: %s%s   GSC source installed: %s" % ("ON" if on else "off", (" pct " + str(p)) if p else "",
                                                                         os.path.isfile(MOD_GSC)))
        st, lines = sw_last()
        for k in sorted(st):
            print("  %-34s %s" % (k, st[k]))
        for ln in lines:
            print("  log: " + ln)
        return 0
    if cmd == "restore":
        ok, said = restore_last()
        print(said)
        print("RESULT " + json.dumps({"ok": ok, "undo": said}))
        return 0 if ok else 1
    print("unknown command " + cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
