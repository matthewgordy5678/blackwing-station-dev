"""Blackwing EE Maker core (main pc helper EE MAKER, 11-29): Easter egg + boss fight data, checks and the game files.

Data: data\\ee\\<map>.json (one Easter egg per BO7 map; <map> = level.script, e.g. zm_sat_firefly). Format: see SCHEMA
below and docs in the runner header (cod25\\kronos\\mods\\blackwing_menu\\scripts\\zm_blackwing_ee_runner.gsc).
"Write to mod" makes
  mods\\blackwing_menu\\scripts\\zm_blackwing_ee_data.gsc   (generated table, every map; inert without the runner switch)
  kronos\\blackwing_ee\\<map>.json                           (Kronos store copy: the runner reads it first, no recompile)
after the checks (acts gscc -g bo7 -p pc compile, gscd 0 GetZero, every bare builtin seen in a working mod) and a
backup to <backups>\\<MMDD_HHMM>_eemaker\\. It never starts or touches the game.
The runner is OFF unless the switch is on: tools\\ee_switch.py on|off|status (kronos\\blackwing_ee_cfg\\settings.json).

CLI (no window):
  py -3 ee_core.py check [map]        validate (+ navmesh check where a geo probe grid exists)
  py -3 ee_core.py write              checks + write the game files
  py -3 ee_core.py compile            only the compile checks (staged), nothing copied
  py -3 ee_core.py port-harvest       (re)make data\\ee\\zm_sat_firefly.json from the BO3 Harvest quest (read only)
  py -3 ee_core.py port-director      (re)make data\\ee\\zm_sat_ruby.json: the Blackwing Director boss fight
"""
import copy
import datetime
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bw_paths
except ImportError:  # pragma: no cover
    bw_paths = None


def _wb():
    return bw_paths.workbench() if bw_paths else os.path.dirname(HERE)


def _kr():
    return bw_paths.kronos() if bw_paths else os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")


WORKBENCH = _wb()
KRONOS = _kr()
EE_DIR = os.path.join(WORKBENCH, "data", "ee")
MOD_SCRIPTS = os.path.join(KRONOS, "mods", "blackwing_menu", "gsc_src")  # GSC 64 LIMIT: sources, gsc_bundle.py bundles them
RUNNER = os.path.join(MOD_SCRIPTS, "zm_blackwing_ee_runner.gsc")
# 12-25 (antigravity, Job 1): the published menu mod (Workshop PR 71, 3.4) has no gsc_src; the runner is bundled in
# scripts\\zm_bwb_core.gsc. It reads kronos\\blackwing_ee\\<map>.json first, so on such a PC only the JSON is written.
RUNNER_BUNDLE = os.path.join(KRONOS, "mods", "blackwing_menu", "scripts", "zm_bwb_core.gsc")
RUNNER_NS_RE = re.compile(r"^[ \t]*#namespace[ \t]+zm_blackwing_ee_runner[ \t]*;", re.M)
DATA_GSC_NAME = "zm_blackwing_ee_data.gsc"
DATA_GSC = os.path.join(MOD_SCRIPTS, DATA_GSC_NAME)
STORE_DIR = os.path.join(KRONOS, "blackwing_ee")
PROBE_DIR = os.path.join(KRONOS, "geo_port_probe")
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingEEMaker")
STAGE = os.path.join(CACHE, "stage")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

TRIGGERS = {
    "interact": "Hold USE near the spot (seconds = how long, 0 = a press)",
    "shoot": "Shoot at the spot (count = hits needed, radius = how close the aim must be)",
    "kill": "Kill N zombies inside the radius (radius 0 = anywhere)",
    "collect": "Walk over the spot to pick up the item",
    "survive": "Stay alive for seconds (radius > 0: someone must be inside)",
    "round": "Reach round N (count -N = N more rounds from now)",
    "auto": "Finishes by itself after seconds (story text, a pause)",
    "boss": "The boss fight (Boss tab)",
    "song": "Wait until a song Easter egg (Songs tab) has played (song id in 'Song'; empty = every song)",
    "relic": "Relic trial won: wait until the squad won N Relic Hunt trials in this match (count = N)",
}
COLOURS = ["yellow", "red", "green", "blue", "cyan", "purple", "orange", "white"]
COLOUR_HEX = {"yellow": "#ffc83c", "red": "#ff2828", "green": "#3ce65a", "blue": "#4682ff", "cyan": "#3cdcf0",
              "purple": "#b450ff", "orange": "#ff8c1e", "white": "#ffffff"}
REWARDS = {"none": "nothing", "points": "Essence to every player (value = amount)",
           "powerup": "a power-up at the spot (value = full_ammo, insta_kill, double_points, free_perk, full_armor)",
           "perk": "a random free perk for every player", "text": "a message only (value = the text)",
           "wonder": "the map's BO6 wonder weapon for every player (data/box_wonder_weapons.json; needs the menu mod weapons pack)"}
POWERUPS = ["full_ammo", "insta_kill", "double_points", "free_perk", "full_armor"]
ABILITIES = {"none": "only adds", "summon": "adds only (adds type + count)",
             "shockwave": "damage to players within 350 (value = damage)",
             "heal": "boss heals (value = % of max health)", "teleport": "jumps to a random spot in the arena"}
FRAMES = {"world": "positions are BO7 world coordinates",
          "anchor": "positions are offsets (BO3 layout units) from an anchor, turned by the yaw"}
FOLLOWS = {"-": "use the anchor below", "harvest": "the Harvest layout's anchor when it is placed, else the anchor below",
           "host": "where the host stands when the Easter egg starts"}
DEFAULT_BOSS_FALLBACKS = ["sat_spawner_zombie_abom_zm", "sat_spawner_zombie_mangler_zm",
                          "sat_spawner_zombie_amalgam_zm", "sat_spawner_zombie_base_armored_heavy_zm"]


class EEDataError(ValueError):
    """A named, human-readable EE data error: file + field, never a raw
    traceback.  Subclasses ValueError on purpose: ee_maker.pyw open_map()
    already catches (OSError, ValueError) around E.load(m) and shows it in
    its "Cannot read" dialog, so a bad file shows that dialog instead of
    crashing the Maker."""


def _structure_problems(d, source):
    """[str] structural problems in an EE dict: wrong-type values that
    load()/normalize() cannot safely use.  Never raises.  ``source`` is the
    file name (or map key) used in the messages.  JSON null counts as
    missing (ee_core already treats it that way: boss null = no boss,
    (reward or {}) = no reward, (phases or []) = no phases); only non-null
    wrong types are listed, so load() can raise them as one EEDataError
    and normalize() can leave them for problems() to report."""
    out = []
    if not isinstance(d, dict):
        return ["%s: Easter egg data must be an object (map / steps / boss), got %s"
                % (source, type(d).__name__)]
    if "map" in d and d["map"] is not None and not isinstance(d["map"], str):
        out.append("%s: map must be a string (the BO7 map name), got %s"
                   % (source, type(d["map"]).__name__))
    fr = d.get("frame")
    if fr is not None and not isinstance(fr, dict):
        out.append("%s: frame: not an object (must hold mode / anchor / yaw / follow), got %s"
                   % (source, type(fr).__name__))
    steps = d.get("steps")
    if steps is not None and not isinstance(steps, list):
        out.append("%s: steps must be a list of steps, got %s" % (source, type(steps).__name__))
    elif isinstance(steps, list):
        for i, s in enumerate(steps):
            if not isinstance(s, dict):
                out.append("%s: step %d: not a step (must be an object with id / trigger / pos), got %s"
                           % (source, i + 1, type(s).__name__))
            elif s.get("reward") is not None and not isinstance(s.get("reward"), dict):
                out.append("%s: step %d (%s): reward: not an object (must hold kind / value), got %s"
                           % (source, i + 1, s.get("id"), type(s.get("reward")).__name__))
    rw = d.get("reward")
    if rw is not None and not isinstance(rw, dict):
        out.append("%s: reward: not an object (must hold kind / value), got %s"
                   % (source, type(rw).__name__))
    b = d.get("boss")
    if b is not None and not isinstance(b, dict):
        out.append("%s: boss: not an object (must hold ai_type / health / arena / phases), got %s"
                   % (source, type(b).__name__))
    elif isinstance(b, dict):
        brw = b.get("reward")
        if brw is not None and not isinstance(brw, dict):
            out.append("%s: boss reward: not an object (must hold kind / value), got %s"
                       % (source, type(brw).__name__))
        arena = b.get("arena")
        if arena is not None and not isinstance(arena, dict):
            out.append("%s: boss arena: not an object (needs pos + radius), got %s"
                       % (source, type(arena).__name__))
        phs = b.get("phases")
        if phs is not None and not isinstance(phs, list):
            out.append("%s: boss phases must be a list of phases, got %s" % (source, type(phs).__name__))
        elif isinstance(phs, list):
            for k, ph in enumerate(phs):
                if not isinstance(ph, dict):
                    out.append("%s: boss phase %d: not a phase (must be an object with health_pct / ability), got %s"
                               % (source, k + 1, type(ph).__name__))
    return out


# ===================================================================================================== data
def new_step(n=1):
    return {"id": "s%02d" % n, "name": "New step", "hint": "", "trigger": "interact", "pos": [0.0, 0.0, 0.0],
            "radius": 80, "count": 1, "seconds": 0, "item": "", "needs": "", "colour": "yellow",
            "reward": {"kind": "none", "value": ""}, "next": "", "marker": True}


def new_boss():
    return {"name": "THE BOSS", "ai_type": DEFAULT_BOSS_FALLBACKS[0], "fallbacks": DEFAULT_BOSS_FALLBACKS[1:],
            "health_base": 20000, "health_per_player": 10000, "arena": {"pos": [0.0, 0.0, 0.0], "radius": 900},
            "lockdown": True, "scale": 1.0, "reward": {"kind": "points", "value": "5000"},
            "start_text": "The boss is here!", "end_text": "",
            "phases": [{"health_pct": 100, "name": "Phase 1", "ability": "summon", "value": 0, "every_s": 20,
                        "adds_type": "sat_spawner_zombie_base_zm", "adds_count": 3, "text": "It calls for help!"}]}


def new_ee(map_key):
    return {"version": 1, "id": map_key + "_ee", "name": "NEW EASTER EGG", "map": map_key, "map_title": "",
            "frame": {"mode": "world", "anchor": [0.0, 0.0, 0.0], "yaw": 0, "follow": "-"},
            "start_text": "An Easter egg is active on this map.", "end_text": "",
            "reward": {"kind": "none", "value": ""}, "steps": [new_step(1)], "boss": None}


def new_ee_any(map_key):
    """a new Easter egg for ANY map (12-01): on a map with its own quest the coexist block is set and our markers
    are red (yellow = the map's own EE guide). new_ee() itself is unchanged (normalize() fills old files from it)."""
    d = new_ee(map_key)
    if has_stock_ee(map_key):
        d["coexist"] = {"stock_ee": True, "start": "now", "start_round": 0, "stock_flag": ""}
        d["start_text"] = "Our Easter egg runs beside this map's own quest: follow the RED markers."
        for s in d["steps"]:
            s["colour"] = "red"
    return d


def path_of(map_key):
    return os.path.join(EE_DIR, map_key + ".json")


def list_maps():
    if not os.path.isdir(EE_DIR):
        return []
    return sorted(os.path.splitext(f)[0] for f in os.listdir(EE_DIR) if f.endswith(".json"))


def load(map_key):
    """Load + normalize one EE file.  Malformed JSON raises EEDataError
    naming the file and the JSON line/column; a structurally wrong file
    (non-dict top level, non-list steps, non-dict step / boss / reward /
    phase) raises EEDataError listing every structural problem, never a
    raw AttributeError.  (EEDataError is a ValueError, so ee_maker.pyw
    open_map() shows it in its "Cannot read" dialog.)"""
    p = path_of(map_key)
    try:
        with open(p, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except json.JSONDecodeError as e:
        raise EEDataError("%s: invalid JSON: %s (line %d, column %d)"
                          % (p, e.msg, e.lineno, e.colno)) from None
    probs = _structure_problems(d, p)
    if probs:
        raise EEDataError("; ".join(probs))
    return normalize(d)


def save(d):
    os.makedirs(EE_DIR, exist_ok=True)
    p = path_of(d["map"])
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)
    return p


def normalize(d, _notes=None):
    """fill missing keys with defaults (older / hand-made files).  Never
    raises on malformed data.  Per field: a null frame / steps / phases
    is coerced to the default (default frame / [] / []) and recorded;
    a non-null wrong-type value (non-dict step / boss / reward / phase,
    non-list steps) is left in place and recorded, so problems() can
    report it (load() raises for it first); a non-dict step reward is
    replaced with {"kind": "none", "value": ""} as before, and recorded.
    ``_notes`` (optional list) collects the recorded problems.  Valid
    data passes through exactly as before (no new keys, no changed
    values: the load -> normalize -> save round trip stays byte-identical
    for the real firefly / ruby files)."""
    notes = _notes if _notes is not None else []
    if not isinstance(d, dict):
        notes.append("top-level Easter egg data must be an object (map / steps / boss)")
        return new_ee("unknown_map")
    if "map" in d and d["map"] is not None and not isinstance(d["map"], str):
        notes.append("map must be a string (the BO7 map name)")
        d["map"] = "unknown_map"
    base = new_ee(d.get("map") if isinstance(d.get("map"), str) and d.get("map") else "unknown_map")
    for k, v in base.items():
        if k not in d:
            d[k] = copy.deepcopy(v) if k != "steps" else []
    fr = d.get("frame")
    if fr is None:
        notes.append("frame: missing (default world frame used)")
        d["frame"] = copy.deepcopy(base["frame"])
    elif isinstance(fr, dict):
        for k, v in base["frame"].items():
            fr.setdefault(k, v)
    else:
        notes.append("frame: not an object (must hold mode / anchor / yaw / follow)")
    steps = d.get("steps")
    if steps is None:
        notes.append("steps: missing (no steps)")
        d["steps"] = []
    elif isinstance(steps, list):
        for i, s in enumerate(steps):
            if not isinstance(s, dict):
                notes.append("step %d: not a step (must be an object with id / trigger / pos)" % (i + 1))
                continue
            for k, v in new_step(i + 1).items():
                s.setdefault(k, copy.deepcopy(v))
            if not isinstance(s.get("reward"), dict):
                notes.append("step %d (%s): reward: not an object (must hold kind / value)"
                             % (i + 1, s.get("id")))
                s["reward"] = {"kind": "none", "value": ""}
    else:
        notes.append("steps must be a list of steps")
    if "reward" in d and d.get("reward") is not None and not isinstance(d.get("reward"), dict):
        notes.append("reward: not an object (must hold kind / value)")
    b = d.get("boss")
    if isinstance(b, dict) and b:
        nb = new_boss()
        for k, v in nb.items():
            b.setdefault(k, copy.deepcopy(v) if k != "phases" else [])
        if b.get("reward") is not None and not isinstance(b.get("reward"), dict):
            notes.append("boss reward: not an object (must hold kind / value)")
        if b.get("arena") is not None and not isinstance(b.get("arena"), dict):
            notes.append("boss arena: not an object (needs pos + radius)")
        phs = b.get("phases")
        if phs is None:
            notes.append("boss phases: missing (no phases)")
            b["phases"] = []
        elif isinstance(phs, list):
            for k, ph in enumerate(phs):
                if not isinstance(ph, dict):
                    notes.append("boss phase %d: not a phase (must be an object with health_pct / ability)"
                                 % (k + 1))
        else:
            notes.append("boss phases must be a list of phases")
    elif isinstance(b, dict):
        pass  # {} means "no boss", exactly as before (problems() skips it)
    elif b is not None:
        notes.append("boss: not an object (must hold ai_type / health / arena / phases)")
    return d


def _reward_problems(rw, tag):
    """[(level, text)] for one reward dict: kind must be in REWARDS, and
    a points reward needs a whole number.  Mirrors the step-reward checks
    in problems().  ``tag`` is "reward" (top-level) or "boss reward".
    A non-dict / null reward is a structural problem, not one of these
    checks, so it is skipped here (never raises)."""
    out = []
    if not isinstance(rw, dict):
        return out
    kind = rw.get("kind", "none")
    if kind not in REWARDS:
        out.append(("error", "%s: unknown reward kind '%s'" % (tag, kind)))
    elif kind == "points" and not str(rw.get("value", "")).strip().isdigit():
        out.append(("error", "%s: points reward needs a whole number" % tag))
    return out


# ===================================================================================================== AI types
_ai_cache = None


def ai_types():
    """BO7 AI type names seen in working mod scripts (swap for tools\\asset_index.py search("ai", ..) when it exists)"""
    global _ai_cache
    if _ai_cache is not None:
        return _ai_cache
    names = set(DEFAULT_BOSS_FALLBACKS) | {"sat_spawner_zombie_base_zm"}
    try:
        import asset_index  # shared Asset Browser API: only the spawner names (the runner spawns by them)
        for a in asset_index.search(kind="ai", text=""):
            n = a.get("name") if isinstance(a, dict) else str(a)
            if n and re.fullmatch(r"(?:sat|t10)_spawner_zombie_[a-z0-9_]+", n):
                names.add(n)
    except Exception:  # noqa: BLE001
        pass
    for p in _ai_scan_files():
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                t = fh.read()
        except OSError:
            continue
        names.update(re.findall(r'"((?:sat|t10)_spawner_zombie_[a-z0-9_]+)"', t))
    _ai_cache = sorted(names)
    return _ai_cache


def _ai_scan_files():
    """mod scripts to read spawner names from. zm_bwb_* bundles are skipped when their mod has gsc_src (same code
    twice); a mod WITHOUT gsc_src (published menu mod on a friend's PC) has its spawner names only in the bundle."""
    files = []
    for mod in glob.glob(os.path.join(KRONOS, "mods", "*")):
        src = glob.glob(os.path.join(mod, "gsc_src", "*.gsc"))
        for p in glob.glob(os.path.join(mod, "scripts", "*.gsc")):
            if src and os.path.basename(p).lower().startswith("zm_bwb_"):
                continue
            files.append(p)
        files += src
    return files


def is_boss_type(t):
    return any(k in t for k in ("boss", "abom", "mangler", "amalgam", "hvt", "mimic", "deathworm", "wither",
                                 "armored_heavy", "virgil", "pops", "karkinos", "loom"))


# ===================================================================================================== positions
def world_xy(d, pos, anchor=None, yaw=None):
    """preview world point of a step / arena position (the anchor in the data, unless given)"""
    fr = d.get("frame") or {}
    if fr.get("mode") != "anchor":
        return (float(pos[0]), float(pos[1]), float(pos[2]))
    a = anchor if anchor is not None else fr.get("anchor", [0, 0, 0])
    y = math.radians(float(yaw if yaw is not None else fr.get("yaw", 0)))
    c, s = math.cos(y), math.sin(y)
    return (a[0] + pos[0] * c - pos[1] * s, a[1] + pos[0] * s + pos[1] * c, a[2] + pos[2])


def local_from_world(d, wx, wy, z=None):
    """inverse of world_xy (for clicks on the map view)"""
    fr = d.get("frame") or {}
    if fr.get("mode") != "anchor":
        return [round(wx, 1), round(wy, 1), z if z is not None else 0.0]
    a = fr.get("anchor", [0, 0, 0])
    y = math.radians(float(fr.get("yaw", 0)))
    c, s = math.cos(y), math.sin(y)
    vx, vy = wx - a[0], wy - a[1]
    return [round(vx * c + vy * s, 1), round(vy * c - vx * s, 1), z if z is not None else 0.0]


# ===================================================================================================== navmesh
_DIG = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"


def nav_grids(map_key):
    """navmesh height grids from the geo probe (kronos\\geo_port_probe\\<map>.json, rows n0.. per spot).
    Returns [{"origin":(x,y,z),"step":s,"n":n,"rows":[...]}], empty when no probe ran on that map."""
    out = []
    cands = [os.path.join(PROBE_DIR, map_key + ".json")] + glob.glob(os.path.join(WORKBENCH, "data", "geo_port",
                                                                                     "probe_" + map_key + ".json"))
    for p in cands:
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8-sig") as fh:
                vals = json.load(fh).get("values", {})
        except (OSError, ValueError):
            continue
        pres = [""] + ["s%d_" % i for i in range(1, 12)]
        for pre in pres:
            if pre + "nav_step" not in vals:
                continue
            try:
                step = float(vals[pre + "nav_step"])
                n = int(vals[pre + "nav_half_cells"])
                org = [float(t) for t in str(vals[pre + "nav_origin"]).split()]
            except (ValueError, KeyError):
                continue
            rows = [str(vals.get("%sn%d" % (pre, j), "." * (2 * n + 1))) for j in range(2 * n + 1)]
            out.append({"pre": pre, "origin": org, "step": step, "n": n, "rows": rows})
        if out:
            break
    return out


def nav_cells(grids):
    """flat list of (x, y, z) navmesh cell centres for drawing"""
    cells = []
    for g in grids:
        ox, oy, oz = g["origin"]
        st, n = g["step"], g["n"]
        for j, row in enumerate(g["rows"]):
            for i, ch in enumerate(row):
                if ch != "." and ch in _DIG:
                    cells.append((ox + (i - n) * st, oy + (j - n) * st, oz + (_DIG.index(ch) - 32) * 16, st))
    return cells


def nav_test(grids, x, y):
    """'on' (cell on the navmesh), 'near' (a neighbour cell is), 'off', or 'nodata' (no grid covers the point)"""
    covered = False
    near = False
    for g in grids:
        ox, oy, _oz = g["origin"]
        st, n = g["step"], g["n"]
        i, j = int(round((x - ox) / st)) + n, int(round((y - oy) / st)) + n
        if not (0 <= i <= 2 * n and 0 <= j <= 2 * n):
            continue
        covered = True
        if g["rows"][j][i] != ".":
            return "on"
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                jj, ii = j + dj, i + di
                if 0 <= ii <= 2 * n and 0 <= jj <= 2 * n and g["rows"][jj][ii] != ".":
                    near = True
    if near:
        return "near"
    return "off" if covered else "nodata"


# ===================================================================================================== checks
def problems(d, grids=None):
    """[(level, text)] level = 'error' (blocks Write to mod) or 'warn'.
    Never raises on malformed data: a bad field is reported as an error, so
    the Maker's Check can list what is wrong instead of dying with a
    traceback (the gate for Write to mod must not crash on the data it gates)."""
    out = []
    add = lambda lv, t: out.append((lv, t))  # noqa: E731
    if not isinstance(d, dict):
        add("error", "Easter egg data must be an object (map / steps / boss)")
        return out
    if not re.fullmatch(r"[a-z0-9_]+", d.get("map") or ""):
        add("error", "map key must be the BO7 map name (level.script), letters / digits / _ only")
    steps = d.get("steps") or []
    if not isinstance(steps, list):
        add("error", "steps must be a list of steps")
        steps = []
    if not steps and not songs_of(d):
        add("error", "no steps (and no song Easter egg)")
    ids = [s.get("id") if isinstance(s, dict) else None for s in steps]
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            add("error", "step %d: not a step (must be an object with id / trigger / pos)" % (i + 1))
            continue
        tag = "step %d (%s)" % (i + 1, s.get("id"))
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", s.get("id") or ""):
            add("error", tag + ": id must be letters / digits / _ . -")
        if ids.count(s.get("id")) > 1:
            add("error", tag + ": id used twice")
        if s.get("trigger") not in TRIGGERS:
            add("error", tag + ": unknown trigger '%s'" % s.get("trigger"))
        if s.get("colour") not in COLOURS:
            add("warn", tag + ": unknown marker colour (yellow used)")
        rk = (s.get("reward") or {}).get("kind", "none")
        if rk not in REWARDS:
            add("error", tag + ": unknown reward kind '%s'" % rk)
        if rk == "points" and not str((s.get("reward") or {}).get("value", "")).strip().isdigit():
            add("error", tag + ": points reward needs a whole number")
        if rk == "powerup" and (s.get("reward") or {}).get("value") not in POWERUPS:
            add("warn", tag + ": power-up name not in the known list")
        nx = s.get("next") or ""
        if nx and nx != "end" and nx not in ids:
            add("error", tag + ": next step '%s' does not exist" % nx)
        tr = s.get("trigger")
        try:
            cnt, secs, rad = int(s.get("count", 1)), float(s.get("seconds", 0)), float(s.get("radius", 0))
        except (TypeError, ValueError):
            add("error", tag + ": count / seconds / radius must be numbers")
            continue
        if tr in ("kill", "shoot", "relic") and cnt < 1:
            add("error", tag + ": count must be 1 or more")
        if tr == "round" and cnt == 0:
            add("error", tag + ": round needs a round number (or -N for N more rounds)")
        if tr in ("survive", "auto") and secs <= 0:
            add("error", tag + ": seconds must be more than 0")
        if tr == "interact" and secs > 30:
            add("warn", tag + ": holding USE more than 30 s is long")
        if tr == "boss" and not d.get("boss"):
            add("error", tag + ": boss step but the Boss tab is empty")
        if tr == "song":
            _sids = [g.get("id") for g in songs_of(d) if isinstance(g, dict)]
            if not _sids:
                add("warn", tag + ": song step but the Easter egg has no song (Songs tab): it finishes at once")
            elif s.get("song") and s.get("song") not in _sids:
                add("error", tag + ": song '%s' does not exist (songs: %s)" % (s.get("song"), ", ".join(map(str, _sids))))
        if tr in ("collect", "interact", "shoot") and rad > 600:
            add("warn", tag + ": radius %d is very large for this trigger" % rad)
        # needs is NOT checked here: it is checked below, in PLAY order (the
        # reachability walk), not list order -- a step's `next` can jump
        # ahead, so a giver listed after the needer may still play first
        # (and a giver listed before it may play after it). See
        # ee_item_chain.py.
        for k in ("name", "hint"):
            if len(str(s.get(k, ""))) > 200:
                add("warn", tag + ": %s is long (over 200 letters)" % k)
    # reachability: follow the chain from step 1 (skipped when a step is not a
    # dict: that is already reported above, and the walk indexes step fields)
    if steps and all(isinstance(s, dict) for s in steps):
        seen, i, guard = [], 0, 0
        while 0 <= i < len(steps) and guard < 1000:
            guard += 1
            if i in seen:
                add("error", "loop: step %d (%s) is reached twice; the Easter egg would never end" % (i + 1, steps[i]["id"]))
                break
            seen.append(i)
            nx = steps[i].get("next") or ""
            if nx == "end":
                break
            i = ids.index(nx) if nx in ids else i + 1
        for k, s in enumerate(steps):
            if k not in seen:
                add("error", "step %d (%s) can never be reached from step 1 (check the 'next' fields)" % (k + 1, s["id"]))
    # needs / item chain, in PLAY order (not list order). The runner NEVER
    # enforces `needs`: zm_blackwing_ee_runner.gsc never reads
    # level.bwe_items (set at :135, appended at :483-485) and the word
    # `needs` never appears in it; ee_core.rows_of() drops the field, so
    # the runner never sees it. Warn, not error: existing EEs must still
    # write, and a step with needs still completes in game without the
    # item. (The walk below re-follows the `next` chain instead of reusing
    # `seen`, so this block also works on the ee_problems_crash version,
    # where the reachability walk is skipped for malformed steps.)
    if steps:
        _needs = [(k, s) for k, s in enumerate(steps)
                  if isinstance(s, dict) and s.get("needs")]
        if _needs:
            add("warn", "needs is not enforced by the runner: "
                        "zm_blackwing_ee_runner.gsc never reads level.bwe_items "
                        "(set at :135, appended at :483-485) and the word 'needs' never "
                        "appears in it; ee_core.rows_of() drops the field, so the runner "
                        "never sees it -- a step with needs still completes in game "
                        "without the item")
            _order, _i, _guard = [], 0, 0
            while 0 <= _i < len(steps) and _guard < 1000:
                _guard += 1
                if _i in _order:
                    break
                _order.append(_i)
                _nx = (steps[_i].get("next") or "") if isinstance(steps[_i], dict) else ""
                if not isinstance(_nx, str):
                    _nx = ""
                if _nx == "end":
                    break
                _i = ids.index(_nx) if _nx in ids else _i + 1
            _pos = {k: p for p, k in enumerate(_order)}
            _given = {}
            for _p, _k in enumerate(_order):
                _it = steps[_k].get("item") if isinstance(steps[_k], dict) else ""
                if _it and _it not in _given:
                    _given[_it] = _k
            for _k, _s in _needs:
                if _k not in _pos:
                    continue  # unreachable: already reported as an error above
                _tag = "step %d (%s)" % (_k + 1, _s.get("id"))
                _nd = _s.get("needs")
                if not isinstance(_nd, str):
                    add("error", _tag + ": needs must be an item name (text)")
                    continue
                if _nd not in _given:
                    add("warn", _tag + ": needs item '%s' that no earlier step gives" % _nd)
                elif _given[_nd] == _k:
                    add("warn", _tag + ": needs item '%s' that this step itself gives" % _nd)
                elif _pos[_given[_nd]] > _pos[_k]:
                    _g = _given[_nd]
                    add("warn", _tag + ": needs item '%s' that step %d (%s) gives, but that step plays after this one"
                        % (_nd, _g + 1, steps[_g].get("id")))
    b = d.get("boss")
    if b and not isinstance(b, dict):
        add("error", "boss: not an object (must hold ai_type / health / arena / phases)")
        b = None
    if b:
        if not b.get("ai_type"):
            add("error", "boss: no AI type")
        elif b["ai_type"] not in ai_types():
            add("warn", "boss: AI type '%s' not seen in any working script (it may not exist)" % b["ai_type"])
        if not any(s.get("trigger") == "boss" for s in steps if isinstance(s, dict)):
            add("warn", "boss: no step has the 'boss' trigger, so the fight never starts")
        arena = b.get("arena") if isinstance(b.get("arena"), dict) else None
        try:
            if int(b.get("health_base", 0)) < 100:
                add("error", "boss: base health must be 100 or more")
            int(b.get("health_per_player", 0))
            if arena is None:
                add("error", "boss: arena is missing (needs pos + radius)")
            elif float(arena.get("radius", 0)) < 64 and b.get("lockdown"):
                add("error", "boss: lockdown needs an arena radius of 64 or more")
        except (TypeError, ValueError, KeyError):
            add("error", "boss: health / radius must be numbers")
        last = 101
        for k, ph in enumerate(b.get("phases") or []):
            tag = "boss phase %d" % (k + 1)
            if not isinstance(ph, dict):
                add("error", tag + ": not a phase (must be an object with health_pct / ability)")
                continue
            try:
                pct = float(ph.get("health_pct", 0))
            except (TypeError, ValueError):
                add("error", tag + ": health % must be a number")
                continue
            if not 0 < pct <= 100:
                add("error", tag + ": health % must be 1..100")
            if pct >= last:
                add("error", tag + ": phases must go down in health % (100, 66, 33 ...)")
            last = pct
            if ph.get("ability") not in ABILITIES:
                add("error", tag + ": unknown ability '%s'" % ph.get("ability"))
            # rows_of() does float() on every_s and value: a non-number
            # passes problems() silently today, then crashes rows_of().
            try:
                float(ph.get("every_s", 10))
            except (TypeError, ValueError):
                add("error", tag + ": every_s must be a number")
            try:
                float(ph.get("value", 0))
            except (TypeError, ValueError):
                add("error", tag + ": value must be a number")
            try:
                adds = int(ph.get("adds_count", 0) or 0)
            except (TypeError, ValueError):
                add("error", tag + ": adds count must be a whole number")
                adds = 0
            if adds > 12:
                add("warn", tag + ": more than 12 adds at once is heavy at 30 Hz")
            if ph.get("adds_type") and ph["adds_type"] not in ai_types():
                add("warn", tag + ": adds type '%s' not seen in any working script" % ph["adds_type"])
        # rows_of() does float() on scale: a non-number passes problems()
        # silently today, then crashes rows_of().
        try:
            float(b.get("scale", 1))
        except (TypeError, ValueError):
            add("error", "boss: scale must be a number")
        # The runner pays the boss reward on boss defeat (bwe_reward at
        # runner.gsc:1090): an unknown kind falls through bwe_reward()
        # silently (nothing happens), a non-numeric points value pays 0.
        # Mirrors the step-reward checks above.
        brw = b.get("reward")
        if brw is not None and not isinstance(brw, dict):
            add("error", "boss reward: not an object (must hold kind / value)")
        else:
            for lv, t in _reward_problems(brw, "boss reward"):
                add(lv, t)
        if not b.get("phases"):
            add("warn", "boss: no phases (it only stands there)")
    fr = d.get("frame") if isinstance(d.get("frame"), dict) else {}
    if fr.get("mode") not in FRAMES:
        add("error", "frame mode must be world or anchor")
    if fr.get("follow", "-") not in FOLLOWS:
        add("error", "frame follow must be -, harvest or host")
    # The runner pays the top-level reward on EE complete (bwe_reward at
    # runner.gsc:166): same silent fall-through / pays-0 as the boss
    # reward.  Mirrors the step-reward checks above.
    trw = d.get("reward")
    if trw is not None and not isinstance(trw, dict):
        add("error", "reward: not an object (must hold kind / value)")
    else:
        for lv, t in _reward_problems(trw, "reward"):
            add(lv, t)
    # navmesh (preview anchor)
    if grids is None:
        grids = nav_grids(d.get("map", ""))
    if grids and not (fr.get("mode") == "anchor" and fr.get("follow") == "host"):
        bad = []
        for i, s in enumerate(steps):
            if not isinstance(s, dict):
                continue  # already reported above
            try:
                rad = float(s.get("radius", 0))
            except (TypeError, ValueError):
                continue  # the step loop above already reported the bad radius
            if s.get("trigger") in ("round", "auto", "boss", "song", "relic") or (s.get("trigger") in ("kill", "survive") and rad < 8):
                continue
            try:
                x, y, _z = world_xy(d, s["pos"])
            except (TypeError, ValueError, IndexError, KeyError):
                add("error", "step %d (%s): position must be three numbers" % (i + 1, s.get("id")))
                continue
            r = nav_test(grids, x, y)
            if r in ("off", "nodata"):
                bad.append("%d %s (%s)" % (i + 1, s["id"], "off the navmesh" if r == "off" else "outside the probed area"))
        if b:
            arena = b.get("arena") if isinstance(b.get("arena"), dict) else None
            if arena is not None:
                try:
                    x, y, _z = world_xy(d, arena["pos"])
                except (TypeError, ValueError, IndexError, KeyError):
                    add("error", "boss: arena position must be three numbers")
                else:
                    if nav_test(grids, x, y) in ("off", "nodata"):
                        bad.append("boss arena centre")
        for t in bad:
            add("warn", "navmesh: step " + t + " (at the preview anchor; the in-game anchor may differ)")
    elif not grids:
        add("warn", "navmesh: no geo probe grid for %s (positions not checked; run the Wall test there)" % d.get("map"))
    # 12-01 any map + song Easter eggs (the map's own quest is never touched; songs run beside the steps)
    try:
        out.extend(song_problems(d, grids))
        out.extend(coexist_problems(d))
    except Exception as e:  # noqa: BLE001  (the gate must never crash on the data it gates)
        add("error", "songs / any-map checks could not run: %s" % e)
    return out


# ===================================================================================================== any map + songs
# 12-01 EE ANY-MAP (claude-ee-anymap): our steps on ANY map, also maps with their own Easter egg (BO7 stock main
# quests, BO3 stock + custom maps, our maps), and BO3-style SONG Easter eggs.
#  * Alongside, never instead: the runner only reads players / kills / shots and its own level.bwe_* / level.bwg_*
#    fields, never a stock flag, trigger or entity. Our markers are RED on maps with their own quest (yellow = the
#    map's own EE guide, owner 11-21), and checks warn when one of our spots sits on a known stock quest spot.
#  * "coexist" (optional, top level): {"stock_ee": bool, "start": now|round|after_stock, "start_round": N,
#    "stock_flag": "<BO3 level flag>"}. after_stock = BO7: dvar bw_ee_stock_done 1 (BO7 scripts expose no main
#    quest done flag we can read) or the start_round fallback; BO3: level flag stock_flag (flag::exists + get).
#  * "songs" (optional, top level): song Easter eggs that run from the match start, beside the steps (BO3 style):
#    find + activate N hidden items (hold USE / shoot / melee) -> per item sound + effect -> all found = the song.
#    A step with trigger "song" waits for one (or every) song.
START_MODES = {"now": "our steps start with the match (beside the map's own quest)",
               "round": "our steps start at round 'start round'",
               "after_stock": "after the map's own Easter egg: BO7 = dvar bw_ee_stock_done 1 (or the start round "
                              "fallback); BO3 = the level flag named in 'stock flag'"}
SONG_ACTIVATE = {"use": "hold USE near the item (hold seconds; 0 = a press)",
                 "shoot": "shoot the item (the shot line passes within radius)",
                 "melee": "melee / knife the item up close (within radius)"}
SONG_RESET = {"none": "found items stay found",
              "wrong_order": "ordered songs: a wrong item resets every item of this song",
              "round": "unfinished progress resets when a new round starts"}
SONG_FX = {"glow": "a soft glow every 1.5 s (findable)", "sparkle": "a small spark every 4 s (harder to find)",
           "none": "no effect (the model alone)"}
SONG_MUSIC = {"on": "the song plays for everyone", "off": "no song (items + reward only; also dvar bw_ee_music 0)"}
# BO7 music / sound aliases that exist in the game (tools\bo3_voices_to_bo7.py slot list + forge_tool's list):
# playing one costs no sound budget (nothing is installed). map "all" = loaded on every Zombies map.
BO7_SONG_ALIASES = [
    ("mus_scarab_phonography_sams_dream", "zm_sat_scarab", "the map's own song Easter egg music"),
    ("mus_ruby_rocket", "zm_sat_ruby", "ee_rocket music"),
    ("mus_mq_evidence_room", "zm_sat_hornet", "main quest music"),
    ("mus_constellation_loop", "zm_sat_locust", "quest music loop"),
    ("mus_constellation_stinger", "zm_sat_locust", "quest_ww stinger"),
    ("mus_diegetic_prison_pa", "zm_sat_locust", "diegetic PA music"),
    ("eqp_fug_mus_mary_paris_dance_mix_17s", "all", "field upgrade dance music (17 s, every map)"),
]
BO7_FEEDBACK_ALIASES = [
    ("evt_ee_unlock_relic_stinger", "all", "relic unlocked stinger"),
    ("evt_m_mod_augment_bell", "all", "augment bell"),
    ("ui_zm_core_purchase_success", "all", "purchase ding"),
    ("evt_item_placed_generic", "zm_sat_ruby", "item placed"),
    ("evt_mantis_piano_a_high", "zm_sat_mantis", "piano note"),
]
# BO3 (owner's style: maps\sheets\song.json + scripts\zm\outbreak_song.gsc, read only): a handheld radio on a
# crate, a chime per relay, the song by PlayLocalSound for everybody, "Now playing: <credit>", 1000 points.
BO3_SONG_ALIAS = "zmb_outbreak_song"
BO3_FEEDBACK_ALIAS = "zmb_outbreak_log_chime"
BO3_SONG_MODEL = "p7_zm_der_handheld_radio"
BO3_SONG_STAND = "p7_crate_plastic_tech_02"
BO3_STOCK_EE_MAPS = ("zm_zod", "zm_factory", "zm_castle", "zm_island", "zm_stalingrad", "zm_genesis", "zm_tomb",
                     "zm_prototype", "zm_asylum", "zm_sumpf", "zm_theater", "zm_cosmodrome", "zm_temple", "zm_moon")
OUR_MAPS = ("zm_battlefront_outbreak", "zm_mustafar", "zm_harvest_feast")
OVERLAP_R = 160          # our spot this close to a stock quest spot = warn
SONG_ITEM_MAX = 12
STOCK_SPOTS_FILE = os.path.join(WORKBENCH, "data", "ee_stock_spots.json")
_STOCK_RE = re.compile(r"(^|_)(mq|ee|quest|sq|song|easter|relic|artifact|ritual)(_|\d|$)", re.I)
_SMALL_RE = re.compile(r"radio|teddy|bear|meteor|skull|doll|toy|phone|walkie|gramophone|record|tape|speaker|"
                       r"lantern|mug|bottle|figur|plush|duck|book|clock|candle|bell", re.I)


def has_stock_ee(map_key):
    """True when the map has its own Easter egg / main quest that ours must run beside"""
    m = str(map_key or "")
    return m.startswith("zm_sat_") or m in BO3_STOCK_EE_MAPS or m in OUR_MAPS


def map_kind(map_key):
    m = str(map_key or "")
    if m.startswith("zm_sat_"):
        return "BO7 stock map (its own main quest runs too)"
    if m in BO3_STOCK_EE_MAPS:
        return "BO3 stock map (its own Easter egg runs too; Target BO3)"
    if m in OUR_MAPS:
        return "our map (its own quest runs too)"
    return "custom / other map"


def songs_of(d):
    sg = d.get("songs") if isinstance(d, dict) else None
    return sg if isinstance(sg, list) else []


def coexist_of(d):
    c = d.get("coexist") if isinstance(d, dict) else None
    out = {"stock_ee": has_stock_ee(d.get("map") if isinstance(d, dict) else ""), "start": "now", "start_round": 0,
           "stock_flag": ""}
    if isinstance(c, dict):
        out.update(c)
    return out


def default_song_alias(map_key):
    for a, m, _w in BO7_SONG_ALIASES:
        if m == map_key:
            return a
    return "eqp_fug_mus_mary_paris_dance_mix_17s"


def new_song_item(pos=None):
    return {"pos": [float(v) for v in (list(pos or [0, 0, 0]) + [0, 0, 0])[:3]], "yaw": 0, "model": "",
            "fx": "glow", "bo3_model": ""}


def new_song(n=1, map_key="", pos=None):
    p = list(pos or [0.0, 0.0, 0.0])
    return {"id": "song%d" % n, "name": "THE HIDDEN SONG", "activate": "use", "hold_s": 1, "radius": 60,
            "ordered": False, "reset": "none", "repeat": False, "cooldown_s": 120, "hide_found": True,
            "alias": default_song_alias(map_key), "music": "on", "feedback_alias": "evt_ee_unlock_relic_stinger",
            "done_alias": "", "audio_file": "", "credit": "",
            "bo3_alias": BO3_SONG_ALIAS, "bo3_feedback_alias": BO3_FEEDBACK_ALIAS,
            "reward": {"kind": "points", "value": "1000"}, "found_text": "Found",
            "done_text": "Something starts to play...",
            "items": [new_song_item([p[0] + dx, p[1], p[2]]) for dx in (-200.0, 0.0, 200.0)]}


def song_aliases(map_key):
    """[(alias, where, what)] usable on that map first (its own + every-map ones), then the rest"""
    own = [a for a in BO7_SONG_ALIASES if a[1] in (map_key, "all")]
    return own + [a for a in BO7_SONG_ALIASES if a not in own]


_bo7_index = None


def _bo7_models():
    global _bo7_index
    if _bo7_index is None:
        try:
            with open(os.path.join(WORKBENCH, "data", "asset_hub_bo7_index.json"), encoding="utf-8") as fh:
                _bo7_index = {m["name"]: m for m in json.load(fh).get("models", []) if isinstance(m, dict) and m.get("name")}
        except (OSError, ValueError, KeyError):
            _bo7_index = {}
    return _bo7_index


def model_on_map(name, map_key):
    """'zone' (loaded with that map = safe to spawn), 'known' (proven spawnable somewhere / every zm map), 'forge'
    (only in a Forge pool), 'unknown' (not in the Asset Hub index), '' (no model)"""
    if not name:
        return ""
    m = _bo7_models().get(name)
    if not m:
        return "unknown"
    h = m.get("hosts") or {}
    if h.get(map_key) == "zone":
        return "zone"
    if m.get("known_spawnable") and ("zm_all" in h or "ingame_zm" in h):
        return "known"
    return "forge" if h else "unknown"


def song_props(map_key, limit=40):
    """small BO7 props loaded on that map (Asset Hub BO7 index: hosts[map] == zone) that fit a hidden item:
    [(name, size text)], smallest first"""
    out = []
    for n, m in _bo7_models().items():
        if model_on_map(n, map_key) not in ("zone", "known") or not _SMALL_RE.search(n):
            continue
        if re.search(r"_(destr|dmg|s\d_f\d|fxanim|dyn|rig)(_|$)", n):
            continue
        sz = m.get("size") or []
        dim = max(sz) if sz else 999
        if dim < 2:
            continue
        out.append((dim, n, ("%d units" % dim) if sz else "size ?"))
    out.sort()
    return [(n, t) for _d, n, t in out[:limit]]


_stock_cache = {}


def stock_spots(map_key, refresh=False):
    """the map's own quest spots, shown as 'occupied' on the map view: entities whose targetname looks like a quest
    part (mq_ / ee_ / sq_ / quest / song / relic ...) in the host dump + geo probe of that map, plus the hand-made
    list data\\ee_stock_spots.json {"<map>": [{"name", "pos": [x, y, z], "note"}]}. [{"name", "pos", "src"}]"""
    if map_key in _stock_cache and not refresh:
        return _stock_cache[map_key]
    out, seen = [], set()
    for src in (os.path.join(KRONOS, "bw_host_dump", map_key + ".json"), os.path.join(PROBE_DIR, map_key + ".json")):
        try:
            with open(src, encoding="utf-8-sig") as fh:
                vals = json.load(fh).get("values", {})
        except (OSError, ValueError, AttributeError):
            continue
        for k, v in vals.items():
            f = str(v).split("|")
            if re.fullmatch(r"e\d+", k) and len(f) >= 5:
                nm, xyz = f[1], f[4]
            elif re.fullmatch(r"b\d+", k) and len(f) >= 2:
                nm, xyz = f[0], f[1]
            else:
                continue
            if not nm or nm == "-" or not _STOCK_RE.search(nm):
                continue
            try:
                p = [float(t) for t in xyz.split()][:3]
            except ValueError:
                continue
            if len(p) < 3 or (nm, round(p[0]), round(p[1])) in seen:
                continue
            seen.add((nm, round(p[0]), round(p[1])))
            out.append({"name": nm, "pos": p, "src": os.path.basename(os.path.dirname(src))})
    try:
        with open(STOCK_SPOTS_FILE, encoding="utf-8-sig") as fh:
            hand = json.load(fh).get(map_key) or []
    except (OSError, ValueError, AttributeError):
        hand = []
    for h in hand:
        try:
            out.append({"name": str(h.get("name") or "stock quest spot"), "pos": [float(c) for c in h["pos"]][:3],
                        "src": "ee_stock_spots.json", "note": h.get("note", "")})
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    _stock_cache[map_key] = out
    return out


def add_stock_spot(map_key, name, pos, note=""):
    """add one hand-placed stock quest spot (the map's own EE) to data\\ee_stock_spots.json"""
    try:
        with open(STOCK_SPOTS_FILE, encoding="utf-8-sig") as fh:
            allm = json.load(fh)
    except (OSError, ValueError):
        allm = {"_about": "the map's OWN Easter egg spots (stock quests), shown as 'occupied' in the EE Maker so our "
                          "steps / song items do not overlap them. World coordinates of that map."}
    allm.setdefault(map_key, []).append({"name": name, "pos": [round(float(c), 1) for c in pos][:3], "note": note})
    os.makedirs(os.path.dirname(STOCK_SPOTS_FILE), exist_ok=True)
    tmp = STOCK_SPOTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(allm, fh, indent=1)
        fh.write("\n")
    os.replace(tmp, STOCK_SPOTS_FILE)
    _stock_cache.pop(map_key, None)
    return STOCK_SPOTS_FILE


def song_world_points(d):
    """[(song index, item index, (x, y, z))] at the preview anchor"""
    pts = []
    for gi, g in enumerate(songs_of(d)):
        if not isinstance(g, dict):
            continue
        for ii, it in enumerate(g.get("items") or []):
            try:
                pts.append((gi, ii, world_xy(d, it["pos"])))
            except (TypeError, ValueError, IndexError, KeyError):
                continue
    return pts


def _budget_note(path):
    """(level, text) for an own replacement audio file: sound_budget.check() verdict"""
    if not os.path.exists(path):
        return "warn", "own audio %s not found: the song plays the alias" % path
    try:
        import sound_budget
        r = sound_budget.check([path], log=lambda *_a: None)
        v = str(r.get("verdict", "?"))
    except Exception as e:  # noqa: BLE001
        return "warn", "own audio %s not measured (%s): the song uses the alias" % (os.path.basename(path), e)
    if v.upper().startswith("SAFE"):
        return "warn", "own audio %s fits the sound budget (%s) - install it as the alias' replacement by hand" % (
            os.path.basename(path), v)
    return "warn", ("own audio %s does NOT fit: sound budget %s (about 0.24 s left of the calibrated limit, "
                    "tools\\sound_budget.py) - the song plays the existing BO7 alias instead" % (os.path.basename(path), v))


def song_problems(d, grids=None):
    out = []
    add = lambda lv, t: out.append((lv, t))  # noqa: E731
    raw = d.get("songs") if isinstance(d, dict) else None
    if raw is not None and not isinstance(raw, list):
        return [("error", "songs must be a list of song Easter eggs")]
    m = d.get("map") or ""
    ids = []
    spots = stock_spots(m) if m else []
    for gi, g in enumerate(songs_of(d)):
        tag = "song %d" % (gi + 1)
        if not isinstance(g, dict):
            add("error", tag + ": not a song (must be an object with id / items / alias)")
            continue
        tag = "song %d (%s)" % (gi + 1, g.get("id"))
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", str(g.get("id") or "")):
            add("error", tag + ": id must be letters / digits / _ . -")
        if g.get("id") in ids:
            add("error", tag + ": id used twice")
        ids.append(g.get("id"))
        if g.get("activate", "use") not in SONG_ACTIVATE:
            add("error", tag + ": activate must be one of " + ", ".join(SONG_ACTIVATE))
        if g.get("reset", "none") not in SONG_RESET:
            add("error", tag + ": reset must be one of " + ", ".join(SONG_RESET))
        if g.get("reset") == "wrong_order" and not g.get("ordered"):
            add("warn", tag + ": reset 'wrong_order' only works when 'in order' is on")
        if g.get("music", "on") not in SONG_MUSIC:
            add("error", tag + ": music must be on or off")
        try:
            hold, rad, cool = float(g.get("hold_s", 0) or 0), float(g.get("radius", 0) or 0), float(g.get("cooldown_s", 0) or 0)
        except (TypeError, ValueError):
            add("error", tag + ": hold seconds / radius / cooldown must be numbers")
            hold, rad, cool = 0, 60, 120
        if hold < 0 or hold > 30:
            add("error", tag + ": hold seconds must be 0..30")
        if rad > 400:
            add("warn", tag + ": radius %d is very large for a hidden item" % rad)
        if g.get("repeat") and cool < 10:
            add("warn", tag + ": repeatable with a cooldown under 10 s can play over itself")
        if g.get("music", "on") == "on":
            al = str(g.get("alias") or "")
            if not al:
                add("error", tag + ": music on but no song alias")
            else:
                where = {a: w for a, w, _t in BO7_SONG_ALIASES}.get(al)
                if where and where not in ("all", m) and m.startswith("zm_sat_"):
                    add("warn", tag + ": alias %s is only loaded on %s - on %s it may be silent (pick one from the "
                                      "list for this map)" % (al, where, m))
                elif not where and m.startswith("zm_sat_"):
                    add("warn", tag + ": alias %s is not in the known BO7 song list (check it plays)" % al)
        if g.get("audio_file"):
            add(*_budget_note(str(g["audio_file"])))
        for lv, t in _reward_problems(g.get("reward"), tag + " reward"):
            add(lv, t)
        items = g.get("items")
        if not isinstance(items, list) or not items:
            add("error", tag + ": needs at least one item to find")
            continue
        if len(items) > SONG_ITEM_MAX:
            add("warn", tag + ": %d items (more than %d is a lot to poll at 5 Hz)" % (len(items), SONG_ITEM_MAX))
        for ii, it in enumerate(items):
            itag = "%s item %d" % (tag, ii + 1)
            if not isinstance(it, dict):
                add("error", itag + ": not an item (must hold pos / model / fx)")
                continue
            try:
                x, y, _z = world_xy(d, it["pos"])
            except (TypeError, ValueError, IndexError, KeyError):
                add("error", itag + ": position must be three numbers")
                continue
            if it.get("fx", "glow") not in SONG_FX:
                add("error", itag + ": fx must be one of " + ", ".join(SONG_FX))
            mdl = str(it.get("model") or "")
            if not mdl and it.get("fx", "glow") == "none":
                add("warn", itag + ": no model and no effect - nothing to find")
            if mdl and m.startswith("zm_sat_"):
                how = model_on_map(mdl, m)
                if how in ("forge", "unknown"):
                    add("warn", itag + ": model %s is not loaded with %s (Asset Hub: %s) - it may not show; pick a "
                                       "prop from the list or use the glow" % (mdl, m, how))
            if grids and nav_test(grids, x, y) in ("off", "nodata"):
                add("warn", "navmesh: %s is off the probed navmesh (an item on a shelf is fine if a player can "
                            "reach it)" % itag)
            for sp in spots:
                if math.hypot(sp["pos"][0] - x, sp["pos"][1] - y) < OVERLAP_R:
                    add("warn", itag + ": within %d units of the map's own quest spot '%s' - move it so the stock "
                                       "Easter egg's prompt / shot is never shared" % (OVERLAP_R, sp["name"]))
                    break
    return out


def coexist_problems(d):
    out = []
    add = lambda lv, t: out.append((lv, t))  # noqa: E731
    c = d.get("coexist") if isinstance(d, dict) else None
    if c is not None and not isinstance(c, dict):
        return [("error", "coexist: not an object (stock_ee / start / start_round / stock_flag)")]
    co = coexist_of(d)
    if co.get("start") not in START_MODES:
        add("error", "coexist: start must be one of " + ", ".join(START_MODES))
    try:
        sr = int(co.get("start_round") or 0)
    except (TypeError, ValueError):
        add("error", "coexist: start round must be a whole number")
        sr = 0
    if co.get("start") == "round" and sr < 1:
        add("error", "coexist: start 'round' needs a start round of 1 or more")
    if co.get("start") == "after_stock":
        add("warn", "coexist: after_stock - BO7 has no readable 'main quest done' flag: our steps start on dvar "
                    "bw_ee_stock_done 1%s; BO3 export waits for level flag '%s'" % (
                        (" or at round %d" % sr) if sr >= 1 else " (no round fallback set: it may never start)",
                        co.get("stock_flag") or "-"))
        if not co.get("stock_flag"):
            add("warn", "coexist: after_stock without a stock flag - the BO3 export then starts at the round fallback")
    if not co.get("stock_ee"):
        return out
    steps = [s for s in (d.get("steps") or []) if isinstance(s, dict)] if isinstance(d.get("steps"), list) else []
    b = d.get("boss") if isinstance(d.get("boss"), dict) else None
    if b and b.get("lockdown"):
        add("warn", "coexist: boss lockdown puts players back in the arena - it can pull them away from the map's own "
                    "quest; fine if the fight is short")
    if any(s.get("colour") == "yellow" and s.get("marker", True) for s in steps):
        add("warn", "coexist: yellow markers are the map's OWN Easter egg guide (owner 11-21): make ours red")
    spots = stock_spots(d.get("map") or "")
    for i, s in enumerate(steps):
        if s.get("trigger") in ("round", "auto", "boss", "song", "relic"):
            continue
        try:
            x, y, _z = world_xy(d, s["pos"])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        for sp in spots:
            if math.hypot(sp["pos"][0] - x, sp["pos"][1] - y) < OVERLAP_R:
                add("warn", "coexist: step %d (%s) is within %d units of the map's own quest spot '%s' - move it"
                    % (i + 1, s.get("id"), OVERLAP_R, sp["name"]))
                break
    return out


def song_rows(d):
    """runner rows for the any-map + song parts (empty for an Easter egg that has neither: old data unchanged)"""
    r = {}
    c = d.get("coexist") if isinstance(d, dict) else None
    if isinstance(c, dict) and c:
        co = coexist_of(d)
        r["co"] = "|".join([clean(co.get("start", "now")), str(int(co.get("start_round") or 0)),
                            clean(co.get("stock_flag")), "1" if co.get("stock_ee") else "0"])
    gs = [g for g in songs_of(d) if isinstance(g, dict)]
    if gs:
        r["ng"] = str(len(gs))
    for gi, g in enumerate(gs):
        rw = g.get("reward") or {}
        items = [it for it in (g.get("items") or []) if isinstance(it, dict)]
        r["g%d" % (gi + 1)] = "|".join([
            clean(g.get("id")), clean(g.get("name")), clean(g.get("activate", "use")), num(g.get("hold_s", 0)),
            num(g.get("radius", 0)), "1" if g.get("ordered") else "0", clean(g.get("reset", "none")),
            "1" if g.get("repeat") else "0", num(g.get("cooldown_s", 120)), "1" if g.get("hide_found", True) else "0",
            clean(g.get("alias")), clean(g.get("music", "on")), clean(g.get("feedback_alias")),
            clean(g.get("done_alias")), clean(rw.get("kind", "none")), clean(rw.get("value")),
            clean(g.get("found_text")), clean(g.get("done_text")), clean(g.get("credit")), str(len(items))])
        for ii, it in enumerate(items):
            r["g%di%d" % (gi + 1, ii + 1)] = "|".join([vec(it.get("pos") or [0, 0, 0]), num(it.get("yaw", 0)),
                                                       clean(it.get("model")), clean(it.get("fx", "glow"))])
    return r


# ===================================================================================================== rows
def clean(s, dash=True):
    s = str(s if s is not None else "")
    s = s.replace("|", "/").replace('"', "'").replace("\\", "/").replace("\n", " ").replace("\r", " ")
    s = s.encode("ascii", "replace").decode("ascii").replace("?", "?").strip()
    return s if s or not dash else "-"


def num(v):
    v = float(v or 0)
    return ("%d" % v) if v == int(v) else ("%.2f" % v).rstrip("0")


def vec(p):
    return " ".join(num(c) for c in (list(p) + [0, 0, 0])[:3])


# 12-03 "relic trial won": the runner in the game has no such trigger. It gets an "auto" step that never ends by itself
# with the word relic in the song field; the Relic Hunt script (relic_hunt_gsc.txt, bw_rt_eestep) ends it.
RELIC_SECS = 999999


def rows_of(d):
    fr = d["frame"]
    rw = d.get("reward") or {}
    r = {"head": "|".join(["1", clean(d["id"]), clean(d["name"]), clean(d["map"]), clean(fr.get("mode", "world")),
                           vec(fr.get("anchor", [0, 0, 0])), num(fr.get("yaw", 0)), clean(fr.get("follow", "-")),
                           clean(d.get("start_text")), clean(d.get("end_text")), clean(rw.get("kind", "none")),
                           clean(rw.get("value"))])}
    r["ns"] = str(len(d["steps"]))
    for i, s in enumerate(d["steps"]):
        rw = s.get("reward") or {}
        r["s%d" % (i + 1)] = "|".join([clean(s["id"]), clean(s["name"]), clean(s.get("hint")),
                                       "auto" if s["trigger"] == "relic" else clean(s["trigger"]),
                                       vec(s["pos"]), num(s.get("radius", 0)), str(int(s.get("count", 1) or 0)),
                                       num(RELIC_SECS if s["trigger"] == "relic" else s.get("seconds", 0)), clean(s.get("item")), clean(s.get("colour", "yellow")),
                                       clean(rw.get("kind", "none")), clean(rw.get("value")), clean(s.get("next")),
                                       "1" if s.get("marker", True) else "0",
                                       "relic" if s["trigger"] == "relic" else clean(s.get("song"))])
    r.update(song_rows(d))
    b = d.get("boss")
    if b:
        rw = b.get("reward") or {}
        r["boss"] = "|".join([clean(b["name"]), clean(b["ai_type"]), clean(",".join(b.get("fallbacks") or [])),
                              str(int(b["health_base"])), str(int(b.get("health_per_player", 0))),
                              vec(b["arena"]["pos"]), num(b["arena"].get("radius", 0)),
                              "1" if b.get("lockdown") else "0", clean(rw.get("kind", "none")), clean(rw.get("value")),
                              clean(b.get("start_text")), clean(b.get("end_text")), num(b.get("scale", 1))])
        r["np"] = str(len(b.get("phases") or []))
        for i, ph in enumerate(b.get("phases") or []):
            r["p%d" % (i + 1)] = "|".join([num(ph["health_pct"]), clean(ph.get("name")), clean(ph.get("ability", "none")),
                                           num(ph.get("value", 0)), num(ph.get("every_s", 10)), clean(ph.get("adds_type")),
                                           str(int(ph.get("adds_count", 0) or 0)), clean(ph.get("text"))])
    return r


def gsc_str(s):
    """a GSC string literal; acts refuses one constant over ~255 letters, so long text becomes "a" + "b" + ..."""
    s = s.replace("\\", "/").replace('"', "'")
    parts = [s[i:i + 180] for i in range(0, len(s), 180)] or [""]
    return " + ".join('"' + p + '"' for p in parts)


def data_gsc(all_ee):
    """the generated table for every map (no literal 0, built by assignment, 60 rows a function)"""
    lines = ["// GENERATED by tools\\ee_maker.pyw / ee_core.py (EE MAKER) - do not edit by hand, edit data\\ee\\<map>.json.",
             "// The Easter egg table for zm_blackwing_ee_runner.gsc (level.bw_eed[\"<map>|<row>\"]). Inert on its own:",
             "// nothing runs unless the runner's switch is on (tools\\ee_switch.py). Maps: " +
             ", ".join(d["map"] for d in all_ee),
             "", "autoexec bw_eed_init()", "{", "    level thread bw_eed_fill();", "}", ""]
    funcs, body = [], []
    rows = []
    for d in all_ee:
        for k, v in rows_of(d).items():
            rows.append((d["map"] + "|" + k, v))
    for i in range(0, len(rows), 60):
        name = "bw_eed_part%d" % (i // 60 + 1)
        funcs.append(name)
        body += [name + "()", "{"]
        for k, v in rows[i:i + 60]:
            body.append("    level.bw_eed[%s] = %s;" % (gsc_str(k), gsc_str(v)))
        body += ["}", ""]
    lines += ["bw_eed_fill()", "{", "    waitframe();", "    level.bw_eed = [];",
              "    level.bw_eed_maps = %s;" % gsc_str(" ".join(d["map"] for d in all_ee))]
    lines += ["    %s();" % f for f in funcs]
    lines += ["    level.bw_eed_ready = 1;", "}", ""] + body
    return "\n".join(lines)


def store_json(d):
    return {"dvars": {}, "values": rows_of(d), "version": 1}


# ===================================================================================================== compile checks
def acts_exe():
    if bw_paths:
        return bw_paths.acts()
    p = os.path.join(KRONOS, "tools", "acts.exe")
    return p if os.path.isfile(p) else None


GSC_KEYWORDS = {"if", "for", "while", "return", "switch", "foreach", "waittill", "thread", "wait", "case", "isdefined",
                "else", "notify", "endon"}


def _bare_calls(text):
    code = re.sub(r"//[^\n]*", "", text)
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
    defs = set(re.findall(r"^\s*(?:autoexec\s+)?([A-Za-z_]\w*)\s*\([^;{]*\)\s*$", code, re.M))
    calls = set()
    for m in re.finditer(r"(?<![\w:.&])([A-Za-z_]\w*)\s*\(", code):
        calls.add(m.group(1).lower())
    return sorted(c for c in calls if c not in GSC_KEYWORDS and c not in {x.lower() for x in defs})


_corpus = None


def builtin_audit(text, own=()):
    """bare calls that no working mod script uses (they may not exist in BO7)"""
    global _corpus
    if _corpus is None:
        parts = []
        own_l = {os.path.basename(o).lower() for o in own} | {"zm_blackwing_ee_runner.gsc", DATA_GSC_NAME}
        for p in _ai_scan_files():
            if os.path.basename(p).lower() in own_l:
                continue
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    parts.append(fh.read().lower())
            except OSError:
                pass
        _corpus = "\n".join(parts)
    return [c for c in _bare_calls(text) if not re.search(r"(?<![\w:.])" + re.escape(c) + r"\s*\(", _corpus)]


def compile_check(path, log=print):
    """[(ok, text)] for one GSC file: compile, GetZero, builtin audit"""
    res = []
    acts = acts_exe()
    name = os.path.basename(path)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as e:
        return [(False, "%s: cannot read (%s)" % (name, e))]
    if text.startswith("\ufeff"):
        res.append((False, name + ": starts with a UTF-8 BOM (write it without one)"))
    unknown = builtin_audit(text)
    res.append((not unknown, name + ": every bare builtin is used by a working mod" if not unknown else
                name + ": builtins not seen in any working mod: " + ", ".join(unknown)))
    if not acts:
        msg = getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
        res.append((True, name + ": SKIP compile - " + msg))
        return res
    out = os.path.join(STAGE, "compiled", os.path.splitext(name)[0])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for f in glob.glob(out + ".gscc"):
        os.remove(f)
    r = subprocess.run([acts, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", out, path], capture_output=True,
                       text=True, cwd=os.path.dirname(acts), creationflags=NOWIN, errors="replace")
    gscc = out + ".gscc"
    if r.returncode != 0 or not os.path.isfile(gscc):
        res.append((False, name + ": COMPILE FAILED: " + ((r.stdout or "") + (r.stderr or "")).strip()[-900:]))
        return res
    res.append((True, name + ": compiles (acts gscc -g bo7 -p pc, %d bytes)" % os.path.getsize(gscc)))
    asm = out + "_asm"
    shutil.rmtree(asm, ignore_errors=True)
    subprocess.run([acts, "-t", "gscd", "-a", "-o", asm, gscc], capture_output=True, text=True,
                   cwd=os.path.dirname(acts), creationflags=NOWIN, errors="replace")
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    res.append((zero == 0 and files > 0, name + ": GetZero = %d (no literal zero)" % zero if files else
                name + ": gscd wrote nothing to read"))
    return res


# ===================================================================================================== write to mod
def all_ee():
    return [load(m) for m in list_maps()]


def stage_files(ees):
    os.makedirs(STAGE, exist_ok=True)
    p = os.path.join(STAGE, DATA_GSC_NAME)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(data_gsc(ees))
    stores = {}
    for d in ees:
        sp = os.path.join(STAGE, "store", d["map"] + ".json")
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        with open(sp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(store_json(d), fh, indent=4)
            fh.write("\n")
        stores[d["map"]] = sp
    return p, stores


def _from_bundles():
    """True when gsc_bundle.fill_sources() unpacked gsc_src from a published Workshop menu mod."""
    try:
        with open(os.path.join(WORKBENCH, "data", "gsc_bundles", "state.json"), encoding="utf-8") as fh:
            return bool(json.load(fh).get("from_bundles"))
    except (OSError, ValueError, AttributeError):
        return False


def runner_mode():
    """where the Easter egg runner lives on this PC:
    'source'  mods\\blackwing_menu\\gsc_src\\zm_blackwing_ee_runner.gsc (main PC): compile check + table + JSON
    'bundle'  published menu mod (scripts\\zm_bwb_core.gsc has the runner, either no gsc_src or unpacked by
              gsc_bundle.fill_sources()): JSON only, no compile
    'missing' neither: the Blackwing menu mod is not installed, write nothing"""
    has_src = os.path.isfile(RUNNER)
    if has_src and not _from_bundles():
        return "source"
    try:
        with open(RUNNER_BUNDLE, encoding="utf-8", errors="replace") as fh:
            if RUNNER_NS_RE.search(fh.read()):
                return "bundle"
    except OSError:
        pass
    return "source" if has_src else "missing"


MISSING_MENU_NOTE = ("the Blackwing menu mod is missing: no %s and no runner in %s. Install the Blackwing menu mod "
                     "into Kronos first (or set the right Kronos folder in the tool settings).")


def run_checks(ees, log=print):
    """returns (ok, staged gsc, staged stores, lines). When the checks find an
    error nothing is staged: stage_files() would crash on the same malformed
    data instead of showing the error list, and nothing staged is ever written
    when ok is False (write_to_mod refuses, and the compile command only uses
    ok). Without gsc_src (runner_mode() 'bundle') the data checks still run,
    the compile check is skipped with a plain line; 'missing' fails."""
    lines, ok = [], True
    mode = runner_mode()
    for d in ees:
        for lv, t in problems(d):
            if lv == "error":
                ok = False
            lines.append("%s %s: %s" % ("ERROR" if lv == "error" else "warn ", d.get("map", "?") if isinstance(d, dict) else "?", t))
    if not ok:
        for ln in lines:
            log(ln)
        log("NOT STAGED: fix the errors above first (nothing was staged)")
        return False, None, {}, lines
    if mode == "missing":
        lines.append("FAIL  " + MISSING_MENU_NOTE % (RUNNER, RUNNER_BUNDLE))
        for ln in lines:
            log(ln)
        return False, None, {}, lines
    gsc, stores = stage_files(ees)
    if mode == "bundle":
        lines.append("SKIP  compile check: this Blackwing menu mod has no gsc_src (published version). Its runner in "
                     "scripts\\zm_bwb_core.gsc reads kronos\\blackwing_ee\\<map>.json first, so only those JSON "
                     "files are written; no game script is compiled or changed.")
    else:
        for path in (gsc, RUNNER):
            for good, t in compile_check(path):
                ok = ok and good
                lines.append(("OK    " if good else "FAIL  ") + t)
    for ln in lines:
        log(ln)
    return ok, gsc, stores, lines


def backup_dir():
    base = bw_paths.backups() if bw_paths else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    return os.path.join(base, datetime.datetime.now().strftime("%m%d_%H%M") + "_eemaker")


import bw_put_in_game  # noqa: E402


@bw_put_in_game.guard("Easter Egg Maker", "bool")
def write_to_mod(log=print):
    ees = all_ee()
    if not ees:
        log("nothing to write: data\\ee has no Easter eggs")
        return False
    mode = runner_mode()
    if mode == "missing":
        log("NOT WRITTEN: " + MISSING_MENU_NOTE % (RUNNER, RUNNER_BUNDLE))
        return False
    ok, gsc, stores, _lines = run_checks(ees, log)
    if not ok:
        log("NOT WRITTEN: fix the errors above first")
        return False
    bk = backup_dir()
    os.makedirs(bk, exist_ok=True)
    # 'bundle': never create gsc_src on a PC that has none (the game would not read it anyway)
    targets = ([(gsc, DATA_GSC)] if mode == "source" else []) + \
        [(sp, os.path.join(STORE_DIR, m + ".json")) for m, sp in stores.items()]
    for _src, dst in targets:
        if os.path.isfile(dst):
            rel = os.path.relpath(dst, KRONOS).replace(os.sep, "__")
            shutil.copy2(dst, os.path.join(bk, rel))
    for src, dst in targets:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        log("written  " + dst)
    log("backup   " + bk)
    if mode == "bundle":
        log("note     JSON only (published menu mod without gsc_src): the runner in scripts\\zm_bwb_core.gsc reads it")
    log("DONE: the Easter egg data reaches the game at the next match load (the runner stays OFF until "
        "Test in BO7 / ee_switch.py on)")
    return True


# ===================================================================================================== BO3 ports
def bo3_root():
    return bw_paths.bo3_project() if bw_paths else os.path.join(os.path.expanduser("~"), "Desktop",
                                                                 "zm_battlefront_outbreak", "zm_battlefront_outbreak")


def _rooms_harvest():
    p = os.path.join(WORKBENCH, "data", "geo_port", "harvest_pack_firefly_geo.json")
    rooms = {}
    try:
        with open(p, encoding="utf-8") as fh:
            records = json.load(fh)["rooms"]
        for r in records:
            b = r["bounds"]
            rooms[r["room"]] = ((b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0, b["x0"], b["y0"], b["x1"], b["y1"])
    except (OSError, ValueError, KeyError):
        pass
    return rooms


def _director_boss(bo3_json, name, arena_pos, radius, start_line):
    with open(bo3_json, encoding="utf-8") as fh:
        source_rows = json.load(fh)
    rows = {r["id"]: r for r in source_rows}
    st = rows["settings"]
    base = int(st["base_health"])
    ph1, ph2, ph3 = rows["phase_1"], rows["phase_2"], rows["phase_3"]
    return {
        "name": name, "ai_type": "sat_spawner_zombie_abom_zm",
        "fallbacks": ["sat_spawner_zombie_mangler_zm", "sat_spawner_zombie_amalgam_zm",
                      "sat_spawner_zombie_base_armored_heavy_zm"],
        "health_base": base, "health_per_player": int(round(base * float(st["extra_health_per_player"]))),
        "arena": {"pos": arena_pos, "radius": radius}, "lockdown": True, "scale": 1.0,
        "reward": {"kind": "points", "value": "5000"},
        "start_text": start_line, "end_text": "The fight is won.",
        "phases": [
            {"health_pct": 100, "name": ph1["name"], "ability": "summon", "value": 0,
             "every_s": int(ph1["summon_every_s"]), "adds_type": "sat_spawner_zombie_base_zm",
             "adds_count": int(ph1["summon_count"]), "text": "It calls the horde (%d every %d s)." %
             (int(ph1["summon_count"]), int(ph1["summon_every_s"]))},
            {"health_pct": int(ph2["health_from_percent"]), "name": ph2["name"], "ability": "shockwave",
             "value": int(ph2["pool_damage_per_s"]) * 2, "every_s": int(ph2["attack_every_s"]),
             "adds_type": "sat_spawner_zombie_base_armored_light_zm", "adds_count": 2,
             "text": "Bio-volley! Keep moving. (BO3: %s)" % ph2.get("attack", "")},
            {"health_pct": int(ph3["health_from_percent"]), "name": ph3["name"], "ability": "shockwave",
             "value": int(ph3["shockwave_damage"]), "every_s": int(ph3["attack_every_s"]),
             "adds_type": "sat_spawner_zombie_base_zm", "adds_count": 6,
             "text": "Ground shockwaves every %d s - stay out of %d units!" % (int(ph3["attack_every_s"]),
                                                                              int(ph3["shockwave_range_units"]))},
        ],
        "source": {"bo3": os.path.relpath(bo3_json, bo3_root()), "note":
                   "BO3 numbers kept (health, per-player growth, phase %, timings). BO7 has no Director model: a BO7 "
                   "boss AI wears the health pool. Phase 2's shield/escort and the hazard sectors are not ported "
                   "(no new collision / models); bio-volley pools became a shockwave of 2 s of pool damage."},
    }


def port_harvest():
    """BO3 map3 Harvest quest (map3/sheets/quest_steps.json, read only) -> data/ee/zm_sat_firefly.json.
    Positions are offsets from the Harvest layout anchor (BO3 point -320 -256 0 = the start room), the same frame the
    Harvest test pack uses on Ashes of the Damned; preview anchor + yaw = the survey's best navmesh fit."""
    root = bo3_root()
    with open(os.path.join(root, "map3", "sheets", "quest_steps.json"), encoding="utf-8") as fh:
        q = json.load(fh)
    rooms = _rooms_harvest()
    ax, ay = -320.0, -256.0
    anchor, yaw = [23495.0, 639.0, 318.0], 270
    try:
        with open(os.path.join(WORKBENCH, "data", "geo_port", "survey_zm_sat_firefly_harvest.json"), encoding="utf-8") as fh:
            sv = json.load(fh)
        anchor, yaw = [float(v) for v in sv["fit"]["anchor"]], int(sv["fit"]["yaw"])
    except (OSError, ValueError, KeyError):
        pass

    def off(x, y, z=16.0):
        return [round(x - ax, 1), round(y - ay, 1), float(z)]

    def room_c(name, z=16.0):
        r = rooms.get(name)
        return off(r[0], r[1], z) if r else off(0, 0, z)

    steps = []

    def add(**kw):
        s = new_step(len(steps) + 1)
        s.update(kw)
        steps.append(s)
        return s

    for row in q:
        k = row["kind"]
        sid = row["id"]
        name = row.get("box_title") or row.get("objective")
        hint = row.get("hud") or row.get("objective", "")
        src = "BO3 step %s %s (%s)" % (row["step"], sid, k)
        pts = int(row.get("reward_points") or 0)
        rw = {"kind": "points", "value": str(pts)} if pts else {"kind": "none", "value": ""}
        has_xy = row.get("x") is not None and row.get("y") is not None
        pos = off(row["x"], row["y"], row.get("z") or 16) if has_xy else room_c(row.get("room", "square"))
        if k == "power":
            r = rooms.get("longhouse")
            p = off(r[0], r[5] - 40, 40) if r else pos
            add(id=sid, name=name, hint=hint, trigger="interact", pos=p, radius=90, seconds=1, reward=rw,
                colour="yellow", source=src + "; the switch stands on the Longhouse north wall")
        elif k == "pickup":
            add(id=sid, name=name, hint=hint, trigger="collect", pos=pos, radius=56, item=row.get("item_name") or
                row.get("item_given", ""), reward=rw, colour="cyan", source=src)
        elif k in ("hold_use", "open_door"):
            add(id=sid, name=name, hint=hint, trigger="interact", pos=pos, radius=90,
                seconds=float(row.get("hold_s") or 0) or 1, item=row.get("item_name") or "", needs="", reward=rw,
                colour="yellow", source=src)
        elif k == "kill_sample":
            rad = 600 if row.get("room") not in (None, "any") else 0
            add(id=sid, name=name, hint=hint + " (BO7: any zombie%s counts)" % (" in the room" if rad else ""),
                trigger="kill", pos=pos, radius=rad, count=1, item=row.get("reward", ""), reward=rw, colour="red",
                marker=bool(rad), source=src + "; BO7 has no glowing sample zombie: one kill counts")
        elif k == "defib_parts":
            for n, rn in enumerate(["mill", "fields", "docks"]):
                add(id="%s_%d" % (sid, n + 1), name="%s (%d of 3)" % (name, n + 1),
                    hint="Pick up roasting spit part %d of 3 in the %s (follow the marker)" % (n + 1, rn),
                    trigger="collect", pos=room_c(rn), radius=64, item="Roasting spit part %d" % (n + 1),
                    colour="cyan", source=src + "; BO3 had one step with 3 parts: one step each here")
        elif k == "defib_built":
            add(id=sid, name=name, hint=hint, trigger="interact", pos=off(0, 200, 40), radius=90, seconds=3,
                item="Roasting spit", reward=rw, colour="green", source=src + "; build table in the square (spot chosen by the porter)")
        elif k == "bacta_restart":
            for n, rn in enumerate(["square", "longhouse", "kitchen"]):
                add(id="%s_%d" % (sid, n + 1), name="%s (%d of 3)" % (name, n + 1),
                    hint="Press F at bread oven %d of 3 (%s)" % (n + 1, rn), trigger="interact",
                    pos=room_c(rn, 40), radius=90, seconds=0, colour="orange",
                    source=src + "; BO3 90 s timer not ported: the ovens just need pressing in order")
        elif k == "defend":
            add(id=sid, name=name, hint=hint, trigger="survive", pos=pos, radius=500, seconds=90, reward=rw,
                colour="red", source=src)
        elif k == "door_flag":
            r = rooms.get("way_barn")
            add(id=sid, name=name, hint="Go to the barn door and press F (BO7: no buyable door here)",
                trigger="interact", pos=off(r[0], r[1], 40) if r else pos, radius=110, seconds=1, reward=rw,
                colour="yellow", source=src + "; BO7 has no door of ours: an interact at the doorway instead")
        elif k == "all_in_room":
            add(id=sid, name=name, hint=hint + " (BO7: one player inside is enough)", trigger="survive",
                pos=room_c("barn"), radius=480, seconds=3, reward=rw, colour="green",
                source=src + "; BO7 checks one player, not all")
        elif k == "multi_hold":
            for n, dy in enumerate((-400, 0, 400)):
                add(id="%s_%d" % (sid, n + 1), name="%s (%d of 3)" % (name, n + 1),
                    hint="Press F at vent %d of 3 in the barn" % (n + 1), trigger="interact",
                    pos=off(row["x"], dy, 40), radius=90, seconds=1, colour="orange",
                    item="Reactor coolant" if n == 2 else "", source=src + "; 3 vents along the barn's west wall")
        elif k == "survive_round":
            add(id=sid, name=name, hint=hint, trigger="round", pos=room_c("square"), count=-1, reward=rw,
                marker=False, colour="red", source=src + "; count -1 = survive to the next round")
        elif k == "carry":
            add(id=sid, name=name, hint=hint, trigger="collect", pos=room_c("barn"), radius=220, reward=rw,
                colour="green", source=src + "; BO7: no carried item model, reaching the barn counts")
        elif k == "boss_waves":
            add(id=sid, name=name, hint="Hold the barn: kill 30 zombies inside it", trigger="kill",
                pos=room_c("barn"), radius=600, count=30, reward=rw, colour="red",
                source=src + "; BO3's 6 boss waves (sheets/boss_waves.json) became a 30-kill hold")
        elif k == "boss":
            add(id=sid, name=name, hint=hint, trigger="boss", pos=room_c("barn"), radius=0, colour="red",
                reward={"kind": "powerup", "value": "free_perk"}, source=src)
        else:
            add(id=sid, name=name, hint=hint, trigger="interact", pos=pos, reward=rw, source=src + " (unknown kind)")
    for i, s in enumerate(steps):
        s["id"] = re.sub(r"[^A-Za-z0-9_.-]", "_", s["id"])
    d = new_ee("zm_sat_firefly")
    d.update({
        "id": "harvest_remedy", "name": "THE HARVEST REMEDY", "map_title": "Ashes of the Damned (Harvest Feast layout)",
        "frame": {"mode": "anchor", "anchor": anchor, "yaw": yaw, "follow": "harvest", "bo3_anchor": [ax, ay, 0.0],
                  "note": "positions = BO3 Harvest Feast point minus the BO3 start (-320 -256 0). In game the anchor is the "
                          "Harvest layout's (Harvest Feast test on), else this preview anchor = the survey's best "
                          "navmesh fit (survey_zm_sat_firefly_harvest.json), else dvar bw_ee_anchor."},
        "start_text": "The harvest has spoiled. Follow the yellow markers to brew the remedy.",
        "end_text": "The village is cured. Infection gain halved for the rest of the game (BO3 reward; BO7: points).",
        "reward": {"kind": "points", "value": "2500"},
        "steps": steps,
        "boss": _director_boss(os.path.join(root, "map3", "sheets", "director_boss.json"), "THE GREAT TURKEY",
                               room_c("barn", 0), 480, "THE GREAT TURKEY: This feast is mine."),
        "source": {"bo3": "map3/sheets/quest_steps.json (25 steps) + map3/sheets/director_boss.json",
                   "ported": datetime.date.today().isoformat(), "by": "ee_core.py port-harvest"},
    })
    save(d)
    return d


def port_director():
    """the Blackwing Director (sheets/director_boss.json) as a boss-fight entry on Astra Malorum (zm_sat_ruby):
    a console to call him, a short build-up, then the fight, all placed around where the host starts"""
    root = bo3_root()
    d = new_ee("zm_sat_ruby")
    boss = _director_boss(os.path.join(root, "sheets", "director_boss.json"), "THE DIRECTOR", [0.0, 600.0, 0.0], 900,
                          "THE DIRECTOR: You think you can sanitize this station?")
    d.update({
        "id": "blackwing_director", "name": "THE DIRECTOR", "map_title": "Astra Malorum",
        "frame": {"mode": "anchor", "anchor": [0.0, 0.0, 0.0], "yaw": 0, "follow": "host",
                  "note": "no navmesh grid for zm_sat_ruby yet: every spot is placed around where the host starts"},
        "start_text": "A distress call... the Director is coming.",
        "end_text": "The Director falls. Blackwing is safe - for now.",
        "reward": {"kind": "perk", "value": ""},
        "steps": [
            dict(new_step(1), id="call", name="CALL THE DIRECTOR", hint="Hold F at the marker for 2 seconds",
                 trigger="interact", pos=[200.0, 0.0, 0.0], radius=90, seconds=2, colour="red",
                 source="BO3 quest step 19 (call the Director, call_hold_s 2)"),
            dict(new_step(2), id="vote", name="GET READY", hint="The Director arrives in 10 seconds", trigger="auto",
                 pos=[0.0, 600.0, 0.0], seconds=10, marker=False, source="BO3 vote (25 s) shortened"),
            dict(new_step(3), id="fight", name="DEFEAT THE DIRECTOR", hint="Kill the Director inside the arena",
                 trigger="boss", pos=[0.0, 600.0, 0.0], colour="red", source="BO3 quest step 20"),
        ],
        "boss": boss,
        "source": {"bo3": "sheets/director_boss.json + sheets/quest_steps.json steps 19-20 (Blackwing Station)",
                   "ported": datetime.date.today().isoformat(), "by": "ee_core.py port-director"},
    })
    save(d)
    return d


# ===================================================================================================== CLI
def main(argv):
    cmd = argv[0] if argv else "check"
    if cmd == "port-harvest":
        d = port_harvest()
        print("wrote %s (%d steps, boss %s)" % (path_of(d["map"]), len(d["steps"]), d["boss"]["name"]))
        return 0
    if cmd == "port-director":
        d = port_director()
        print("wrote %s (%d steps, boss %s)" % (path_of(d["map"]), len(d["steps"]), d["boss"]["name"]))
        return 0
    if cmd == "check":
        maps = argv[1:] or list_maps()
        bad = 0
        for m in maps:
            try:
                d = load(m)
            except EEDataError as e:
                print("== %s: cannot load (%s)" % (m, e))
                bad += 1
                continue
            g = nav_grids(m)
            pr = problems(d, g)
            steps = d.get("steps") or []
            onmesh = 0
            for s in steps:
                if not g or not isinstance(s, dict):
                    continue
                try:
                    xy = world_xy(d, s["pos"])[:2]
                except (TypeError, ValueError, IndexError, KeyError):
                    continue  # problems() above already reported the bad position
                if nav_test(g, *xy) in ("on", "near"):
                    onmesh += 1
            boss = d.get("boss") if isinstance(d.get("boss"), dict) else {}
            print("== %s: %d steps, boss %s, navmesh grids %d, steps on/near navmesh %d" %
                  (m, len(steps), boss.get("name", "-"), len(g), onmesh))
            for lv, t in pr:
                print("  %s %s" % ("ERROR" if lv == "error" else "warn ", t))
                bad += lv == "error"
        return 1 if bad else 0
    if cmd == "compile":
        ok, _g, _s, _l = run_checks(all_ee())
        print("ALL CHECKS PASS" if ok else "CHECKS FAILED")
        return 0 if ok else 1
    if cmd == "write":
        return 0 if write_to_mod() else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
