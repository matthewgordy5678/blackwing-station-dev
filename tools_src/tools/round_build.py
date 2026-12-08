r"""Blackwing ROUND MAKER core (12-01, claude-round-maker): rounds and difficulty per map, for BO7 (Kronos) and BO3.

SOURCE OF TRUTH: data\rounds\rounds.json  ("all" = every map, "maps" = per-map entries; a map with "use_all": true
plays the All-maps settings). Window: tools\round_maker.pyw. Per map:
    start_points      points each player has at round 1 (0 = leave stock / the menu's Starting Points)
    count             zombies per round: mode bo3 (BO3 formula, scale %) | custom (a solo table + % per extra player) | stock
    health            zombie health: mode bo3 (150, +100 a round to 9, then x1.1) | custom (table) | stock; cap; % per player
    speed             mode bo3 (BO3 move speed: round x mult + 0..34; walk <= 35 < run <= 70 < sprint) | thresholds
                      (run / sprint / super-sprint from round N, blended over B rounds) | stock
    max_alive         zombies alive at once (0 = leave; the menu's Max Zombies always wins over it)
    spawn_delay_pct   time between spawns, % of stock (100 = stock)
    special_rounds    dog / special-enemy / boss rounds (every N rounds) using the Enemy Maker's enemy ids
    replace_enemy_rounds  true = the Enemy Maker's own special rounds are skipped on this map
Difficulty presets: easy, bo3_classic, hard, insane. ONE place: rounds.json "presets" (list, in menu order; each
{"key", "label", start_points, count, health, speed, max_alive, spawn_delay_pct, special_every_pct}); the built-in
BUILTIN_PRESETS only seed it. PRESETS / PRESET_ORDER are filled from the data (refresh_presets) so the Round Maker
window, the BO7 GSC and the BO3 export use the same names and values.
ZOMBIE DIFFICULTY (12-01, claude-zm-difficulty): dvar bw_zm_diff (DIFF_DVAR) 0 = Off (game default / the data decides) |
1..N = PRESET_ORDER | N+1 = Custom (the map's own Round Maker settings). difficulty_names() / difficulty_values() feed
the F7 row (blackwing_menu_post.lua, kronos_bo6_var "bwdiff=N"), the Menu Maker row (difficulty_menu_row) and BO3.
The preset profiles are the All-maps settings with the preset laid over them (difficulty_settings), added to the GSC
data as extra profiles (level.bw_rm_diff[d] -> profile, level.bw_rm_dn[d] -> name); they play even when "enabled" is off.

BO7: the GSC lives in the Enemy Maker's generated file zm_blackwing_enemies.gsc (template tools\enemy_gsc_template.gsc,
the ROUND MAKER section; data from gsc_block() through enemy_build.gen_gsc @RMDATA@). No new script file.
    count   on_ai_killed counts this round's normal zombies; below the target the stock round-end check
            (level.var_83fdd8a41f82d910, the Enemy Maker's "hold") answers false so BO7 sends another wave; at the target
            the round spawner is paused (zm_round_spawning::pause_round_spawning key bw_rm_cnt) and once nothing is
            alive the round is ended with zm_round_logic::function_895fdc21ab019efe (Forge's scr_endround call).
    health  maxhealth / health of each new normal zombie (Enemy Maker 'stock' variants multiply on top of it)
    speed   zombie_utils speed stack, key bw_rm_speed, priority 180 (the Enemy Maker 190 and map floors 185 win)
    cap     level.bw_rm_cap, read by bw_mz_main when the menu's Max Zombies is Default
    delay   level.override_zombie_spawn_delay (chains the hook that was there)
    points  namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e (set points), once per player in round 1
    specials  extra special-round rows in the Enemy Maker engine (it runs in 'specials only' mode when bw_enemies is off)
Switch: data "enabled" (OFF by default) or dvar bw_rounds ("1" on / "0" off / "" = the data). Debug dvar bw_rm_dbg.
BO3: bo3_export() writes a T7 GSC (zm_bw_rounds.gsc) + README to <bo3 export>\rounds (offline, never linked here).

CLI: py -3.12 -I tools\round_build.py list | show KEY | preview KEY [--rounds N] [--players N] | check
                                     | build [--quick] | bo3 | preset KEY NAME
"""
import copy
import datetime
import glob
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
if HERE not in sys.path:
    sys.path.insert(0, HERE)
WORKBENCH = os.environ.get("BW_ROUNDS_WORKBENCH") or os.path.dirname(HERE)
DATA_JSON = os.path.join(WORKBENCH, "data", "rounds", "rounds.json")
ENEMIES_JSON = os.path.join(WORKBENCH, "data", "enemies", "enemies.json")
MZS_JSON = os.path.join(WORKBENCH, "data", "map_zombie_settings.json")
STAGE_ROOT = os.environ.get("BW_ROUNDS_STAGE") or r"D:\zm_bo7_staging\round_maker"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SPEEDS = ("walk", "run", "sprint", "super_sprint")
INT_MAX = 2000000000

# ------------------------------------------------------------------------------------------------ defaults / presets
BO3_EARLY = [25, 30, 50, 70, 90]      # BO3 default_max_zombie_func: rounds 1-5 get this % of the formula


def default_settings():
    return {
        "preset": "bo3_classic",
        "start_points": 500,
        "count": {"mode": "bo3", "base": 24, "per_player": 6, "early_pct": list(BO3_EARLY), "scale_pct": 100, "max": 0,
                  "custom": [], "custom_per_player_pct": 50},
        "health": {"mode": "bo3", "start": 150, "add": 100, "add_until": 9, "mult_pct": 110, "scale_pct": 100,
                   "cap": 0, "per_player_pct": 0, "custom": []},
        "speed": {"mode": "bo3", "bo3_mult": 4, "run_from": 4, "sprint_from": 12, "super_from": 0, "blend": 3},
        "max_alive": 24,
        "spawn_delay_pct": 100,
        "special_rounds": [],
        "special_every_pct": 100,
        "replace_enemy_rounds": False,
        "rows": 60,
    }


# seed only: the live values are rounds.json "presets" (refresh_presets fills PRESETS / PRESET_ORDER from it)
BUILTIN_PRESETS = {
    "easy": {"label": "Easy", "start_points": 1000,
             "count": {"mode": "bo3", "scale_pct": 75}, "health": {"mode": "bo3", "scale_pct": 75},
             "speed": {"mode": "thresholds", "run_from": 6, "sprint_from": 18, "super_from": 0, "blend": 4},
             "max_alive": 24, "spawn_delay_pct": 125, "special_every_pct": 150},
    "bo3_classic": {"label": "BO3 Classic", "start_points": 500,
                    "count": {"mode": "bo3", "scale_pct": 100}, "health": {"mode": "bo3", "scale_pct": 100},
                    "speed": {"mode": "bo3", "bo3_mult": 4}, "max_alive": 24, "spawn_delay_pct": 100,
                    "special_every_pct": 100},
    "hard": {"label": "Hard", "start_points": 500,
             "count": {"mode": "bo3", "scale_pct": 125}, "health": {"mode": "bo3", "scale_pct": 125},
             "speed": {"mode": "thresholds", "run_from": 2, "sprint_from": 8, "super_from": 25, "blend": 3},
             "max_alive": 32, "spawn_delay_pct": 85, "special_every_pct": 75},
    "insane": {"label": "Insane", "start_points": 250,
               "count": {"mode": "bo3", "scale_pct": 150}, "health": {"mode": "bo3", "scale_pct": 160},
               "speed": {"mode": "thresholds", "run_from": 1, "sprint_from": 4, "super_from": 12, "blend": 2},
               "max_alive": 48, "spawn_delay_pct": 70, "special_every_pct": 50},
}
BUILTIN_PRESET_ORDER = ("easy", "bo3_classic", "hard", "insane")
PRESETS = {k: copy.deepcopy(v) for k, v in BUILTIN_PRESETS.items()}
PRESET_ORDER = tuple(BUILTIN_PRESET_ORDER)
DIFF_DVAR = "bw_zm_diff"
DIFF_HANDOFF = "bwdiff"
PRESET_FIELDS = ("start_points", "count", "health", "speed", "max_alive", "spawn_delay_pct", "special_every_pct")

# map keys the GSC can see: level.bw_sr_cur (start rooms) > dvar bw_import_live (imported packs) > "harvest"
# (dvar bw_harvest_feast_play) > level.script (the BO7 map). Longest key that the live name STARTS with wins.
BO7_BASE_MAPS = [("zm_sat_firefly", "BO7 map: Firefly"), ("zm_sat_hornet", "BO7 map: Hornet"),
                 ("zm_sat_locust", "BO7 map: Locust"), ("zm_sat_mantis", "BO7 map: Mantis (Ashes)"),
                 ("zm_sat_ruby", "BO7 map: Ruby"), ("zm_sat_scarab", "BO7 map: Scarab"), ("zm_sat_ztron", "BO7 map: Ztron")]
BO3_MAP_NAMES = {"imp_blackwing": "zm_battlefront_outbreak", "imp_mustafar": "zm_battlefront_mustafar",
                 "imp_harvest": "zm_harvest_feast", "harvest": "zm_harvest_feast"}


def _int(v, d=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return d


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def builtin_presets_list():
    """the seed for rounds.json "presets" (menu order)"""
    return [dict({"key": k}, **copy.deepcopy(BUILTIN_PRESETS[k])) for k in BUILTIN_PRESET_ORDER]


def presets_from(data):
    """rounds.json "presets" -> (order tuple, {key: preset}); bad / missing data -> the built-in seed"""
    rows = (data or {}).get("presets")
    order, out = [], {}
    if isinstance(rows, list):
        for r in rows:
            if not isinstance(r, dict):
                continue
            k = str(r.get("key") or "").strip()
            if not re.fullmatch(r"[a-z0-9_]{1,24}", k) or k in out:
                continue
            p = {f: copy.deepcopy(r[f]) for f in PRESET_FIELDS if f in r}
            p["label"] = str(r.get("label") or k).strip()[:24] or k
            out[k] = p
            order.append(k)
    if not order:
        return tuple(BUILTIN_PRESET_ORDER), {k: copy.deepcopy(v) for k, v in BUILTIN_PRESETS.items()}
    return tuple(order), out


def refresh_presets(data=None):
    """fill PRESETS / PRESET_ORDER (same objects, so importers see the change) from the data or rounds.json"""
    global PRESET_ORDER
    if data is None:
        try:
            with open(DATA_JSON, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
    order, ps = presets_from(data)
    PRESETS.clear()
    PRESETS.update(ps)
    PRESET_ORDER = order
    return order


# the Round Maker window and the GSC read PRESETS at import: the data's presets, not the seed
refresh_presets()


def difficulty_names(data=None):
    """the in-game choices in dvar order: Off, the presets, Custom"""
    order, ps = presets_from(data) if data is not None else (PRESET_ORDER, PRESETS)
    return ["Off"] + [ps[k]["label"] for k in order] + ["Custom"]


def difficulty_values(data=None):
    return [str(i) for i in range(len(difficulty_names(data)))]


def difficulty_settings(data, name):
    """what preset `name` plays in game: the All-maps settings with the preset over them"""
    _order, ps = presets_from(data)
    p = ps[name]
    out = _merge(data["all"], {k: v for k, v in p.items() if k != "label"})
    out["preset"] = name
    return out


def difficulty_menu_row(data=None):
    r"""the Menu Maker layout row (data\menu_layout.json, MATCH SETUP after Max Zombies). Built-in row of
    blackwing_menu_post.lua (key PLAY/Zombie Difficulty); "export" feeds the BO3 / WaW / BO1 menus."""
    names = difficulty_names(data)
    return {"key": "PLAY/Zombie Difficulty", "label": "Zombie Difficulty",
            "desc": "How tough zombies are: health, speed, numbers. Changes apply from the next round.",
            "kind": "cycle", "hidden": False, "needs": "", "custom": False,
            "export": {"dvar": DIFF_DVAR, "values": difficulty_values(data), "labels": names}}


def apply_preset(s, name):
    """settings s with difficulty preset `name` laid over it (special rounds and tables are kept)"""
    p = PRESETS[name]
    out = _merge(s, {k: v for k, v in p.items() if k != "label"})
    out["preset"] = name
    return out


def seed_data():
    return {
        "version": 1,
        "about": "Blackwing Round Maker (tools/round_maker.pyw, round_build.py, 12-01): rounds + difficulty per map. "
                 "'all' = every map; a map entry with use_all true plays 'all'. enabled = the master switch for BO7 "
                 "(OFF by default; dvar bw_rounds 1/0 overrides). Status: BO7 count/end-round = Forge + Enemy Maker calls, "
                 "not yet seen in game; health/speed/cap = proven calls.",
        "enabled": False,
        "budget": {"entity_limit": 740, "map_base": 300, "per_zombie": 5, "per_player": 8, "players": 4},
        "all": default_settings(),
        "maps": {},
        "presets": builtin_presets_list(),
    }


# ------------------------------------------------------------------------------------------------ data I/O
def load(path=None):
    p = path or DATA_JSON
    if not os.path.isfile(p):
        return seed_data()
    with open(p, encoding="utf-8") as fh:
        d = json.load(fh)
    base = seed_data()
    for k, v in base.items():
        d.setdefault(k, v)
    d["all"] = _merge(default_settings(), d.get("all") or {})
    for k, m in list((d.get("maps") or {}).items()):
        if not m.get("use_all"):
            d["maps"][k] = _merge(default_settings(), m)
    refresh_presets(d)
    return d


def save(data, path=None):
    p = path or DATA_JSON
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)
    return p


def load_enemies(path=None):
    try:
        with open(path or ENEMIES_JSON, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"enemies": [], "special_rounds": []}


def load_mzs(path=None):
    try:
        with open(path or MZS_JSON, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"maps": {}}


def map_choices(data=None):
    """[(key, title)]: '*' (All maps), the per-map zombie settings keys, the BO7 base maps and any key in the data"""
    out, seen = [("*", "All maps")], {"*"}
    mz = load_mzs()
    for k, v in (mz.get("maps") or {}).items():
        if k not in seen:
            seen.add(k)
            out.append((k, v.get("title") or ("= " + v["same_as"] if v.get("same_as") else k)))
    for k, t in BO7_BASE_MAPS:
        if k not in seen:
            seen.add(k)
            out.append((k, t))
    for k, v in ((data or {}).get("maps") or {}).items():
        if k not in seen:
            seen.add(k)
            out.append((k, v.get("title") or k))
    return out


def settings_for(data, key):
    """the settings a map plays ('*' or unknown = All maps)"""
    if key in ("*", "", None):
        return data["all"]
    m = (data.get("maps") or {}).get(key)
    if not m or m.get("use_all"):
        return data["all"]
    return m


def theme_of(key):
    k = (key or "").lower()
    if "harvest" in k:
        return "harvest"
    mz = load_mzs().get("maps") or {}
    e = mz.get(key) or {}
    if e.get("same_as"):
        e = mz.get(e["same_as"]) or {}
    return e.get("theme", "any")


# ------------------------------------------------------------------------------------------------ curves
def _players_count(base_fn, rn, players):
    return base_fn(rn, max(1, players))


def bo3_count(rn, players=1, base=24, per_player=6, early_pct=None, scale_pct=100, cap=0):
    """BO3 _zm.gsc round_spawning + default_max_zombie_func (24 + 6 per player x round mult, rounds 1-5 cut)"""
    early = early_pct or BO3_EARLY
    mult = rn / 5.0
    if mult < 1:
        mult = 1.0
    if rn >= 10:
        mult *= rn * 0.15
    mx = base
    if players == 1:
        mx += int(0.5 * per_player * mult)
    else:
        mx += int((players - 1) * per_player * mult)
    if rn <= len(early):
        mx = int(mx * early[rn - 1] / 100.0)
    mx = int(mx * scale_pct / 100.0)
    if cap and mx > cap:
        mx = cap
    return max(1, mx)


def count_at(s, rn, players=1):
    c = s.get("count") or {}
    mode = c.get("mode", "bo3")
    if mode == "stock":
        return None
    if mode == "custom":
        tab = [max(0, _int(v)) for v in (c.get("custom") or [])]
        if not tab:
            tab = [bo3_count(r, 1) for r in range(1, 31)]
        if rn <= len(tab):
            solo = tab[rn - 1]
        else:
            slope = (tab[-1] - tab[-2]) if len(tab) >= 2 else 0
            solo = tab[-1] + slope * (rn - len(tab))
        n = int(round(solo * (100 + _int(c.get("custom_per_player_pct"), 50) * (players - 1)) / 100.0))
        n = int(n * _int(c.get("scale_pct"), 100) / 100.0)
        cap = _int(c.get("max"))
        if cap and n > cap:
            n = cap
        return max(1, n)
    return bo3_count(rn, players, _int(c.get("base"), 24), _int(c.get("per_player"), 6), c.get("early_pct"),
                     _int(c.get("scale_pct"), 100), _int(c.get("max")))


def health_at(s, rn, players=1):
    h = s.get("health") or {}
    mode = h.get("mode", "bo3")
    if mode == "stock":
        return None
    cap = _int(h.get("cap")) or INT_MAX
    mult = _int(h.get("mult_pct"), 110)
    if mode == "custom" and h.get("custom"):
        tab = [max(1, _int(v, 150)) for v in h["custom"]]
        if rn <= len(tab):
            hp = tab[rn - 1]
        else:
            hp = tab[-1]
            for _ in range(len(tab), rn):
                hp = int(hp * mult / 100.0)
                if hp >= cap:
                    break
    else:
        hp = _int(h.get("start"), 150)
        for i in range(2, rn + 1):
            if i <= _int(h.get("add_until"), 9):
                hp = hp + _int(h.get("add"), 100)
            else:
                hp = hp + int(hp * (mult - 100) / 100.0)
            if hp >= cap:
                break
    hp = int(hp * _int(h.get("scale_pct"), 100) / 100.0)
    hp = int(hp * (100 + _int(h.get("per_player_pct")) * (players - 1)) / 100.0)
    return max(1, min(hp, cap))


def speed_mix(s, rn):
    """(walk, run, sprint, super) weights in % for round rn, or None = stock"""
    sp = s.get("speed") or {}
    mode = sp.get("mode", "bo3")
    if mode == "stock":
        return None
    if mode == "bo3":
        m = rn * max(1, _int(sp.get("bo3_mult"), 4))
        vals = range(m, m + 35)                       # randomintrange(ms, ms + 35)
        w = sum(1 for v in vals if v <= 35)
        r = sum(1 for v in vals if 35 < v <= 70)
        x = 35 - w - r
        out = [round(w * 100 / 35.0), round(r * 100 / 35.0), 0, 0]
        out[2] = 100 - out[0] - out[1]
        _ = x
        return tuple(out)
    blend = max(1, _int(sp.get("blend"), 3))

    def p(t):
        t = _int(t)
        if t < 1:
            return 0.0
        return max(0.0, min(1.0, (rn - t + 1) / float(blend)))
    p1, p2, p3 = p(sp.get("run_from")), p(sp.get("sprint_from")), p(sp.get("super_from"))
    p2 = min(p2, p1) if _int(sp.get("run_from")) >= 1 else p2
    p3 = min(p3, p2) if _int(sp.get("sprint_from")) >= 1 else p3
    walk, run, spr, sup = 1 - max(p1, p2, p3), max(p1, p2, p3) - max(p2, p3), max(p2, p3) - p3, p3
    vals = [int(round(v * 100)) for v in (walk, run, spr, sup)]
    vals[0] = 100 - sum(vals[1:])
    return tuple(max(0, v) for v in vals)


def speed_rows(s, rounds):
    """[(from, w, r, s, x)] only where the mix changes (what the GSC gets)"""
    out, last = [], None
    for rn in range(1, rounds + 1):
        m = speed_mix(s, rn)
        if m is None:
            return []
        if m != last:
            out.append((rn,) + tuple(m))
            last = m
    return out


def stock_delay(rn, players=1):
    d = {1: 1.5, 2: 1.125, 3: 0.6675, 4: 0.5025}.get(players, 0.4125)
    for _ in range(1, min(rn, 60)):
        d *= 0.95
        if d <= 0.1:
            return 0.1
    return d


def special_round_at(s, rn, enemies=None, theme="any", with_enemy_maker=True):
    """the special round that plays on round rn (round maker rows first, then the Enemy Maker's unless replaced)"""
    rows = [dict(r, _src="round maker") for r in (s.get("special_rounds") or []) if r.get("enabled", True)]
    if with_enemy_maker and not s.get("replace_enemy_rounds"):
        rows += [dict(r, _src="enemy maker", zombies_pct=100) for r in (enemies or load_enemies()).get("special_rounds", [])
                 if r.get("enabled", True)]
    spct = max(10, _int(s.get("special_every_pct"), 100))
    for r in rows:
        ev, fi, la = _int(r.get("every"), 5), _int(r.get("first"), 5), _int(r.get("last"))
        if ev >= 1 and spct != 100:
            ev = max(1, (ev * spct + 50) // 100)          # the GSC's int((ev * pct + 50) / 100)
        th = r.get("theme", "any")
        if (th == "star_wars" and theme == "harvest") or (th == "harvest" and theme != "harvest"):
            continue
        if ev >= 1 and rn >= fi and (la < 1 or rn <= la) and (rn - fi) % ev == 0:
            return r
    return None


def table(s, rounds=40, players=1, enemies=None, theme="any"):
    """per round: dict(round, count, health, speed (w,r,s,x), delay, special, boss, target)"""
    enemies = enemies or load_enemies()
    out = []
    for rn in range(1, rounds + 1):
        c = count_at(s, rn, players)
        sr = special_round_at(s, rn, enemies, theme)
        tgt = c
        if c is not None and sr is not None:
            tgt = int(c * _int(sr.get("zombies_pct"), 100) / 100)
        out.append({"round": rn, "count": c, "target": tgt, "health": health_at(s, rn, players),
                    "speed": speed_mix(s, rn), "delay": round(max(0.05, stock_delay(rn, players) * _int(s.get("spawn_delay_pct"), 100) / 100.0), 3),
                    "special": (sr or {}).get("name", ""), "special_src": (sr or {}).get("_src", ""),
                    "boss": (sr or {}).get("boss", ""), "specials": _int((sr or {}).get("specials"))})
    return out


def preview_text(data, key, rounds=30, players=1):
    s = settings_for(data, key)
    L = ["%s  players %d  preset %s  start points %s  max alive %s  delay %d%%" % (
        key, players, s.get("preset", "-"), s.get("start_points") or "stock", s.get("max_alive") or "default",
        _int(s.get("spawn_delay_pct"), 100)),
        "round  zombies  target  health      walk/run/sprint/super   delay   special"]
    for r in table(s, rounds, players, theme=theme_of(key)):
        L.append("%5d  %7s  %6s  %-10s  %-22s  %5.2f   %s%s" % (
            r["round"], r["count"] if r["count"] is not None else "stock", r["target"] if r["target"] is not None else "-",
            r["health"] if r["health"] is not None else "stock",
            "/".join(str(v) for v in r["speed"]) if r["speed"] else "stock", r["delay"],
            r["special"], (" boss " + r["boss"]) if r["boss"] else ""))
    return "\n".join(L)


# ------------------------------------------------------------------------------------------------ checks
def entity_estimate(data, s, players=None):
    b = data.get("budget") or {}
    pl = players or _int(b.get("players"), 4)
    alive = _int(s.get("max_alive")) or 24
    return _int(b.get("map_base"), 300) + alive * _int(b.get("per_zombie"), 5) + pl * _int(b.get("per_player"), 8), \
        _int(b.get("entity_limit"), 740)


def validate(data=None, enemies=None):
    """[(level, where, text)] level error | warn | info"""
    data = data or load()
    enemies = enemies or load_enemies()
    ens = {e["id"]: e for e in enemies.get("enemies", [])}
    mz = (load_mzs().get("maps") or {})
    out = []
    items = [("*", data["all"])] + [(k, v) for k, v in (data.get("maps") or {}).items() if not v.get("use_all")]
    if not re.match(r"^[A-Za-z0-9_]*$", "".join(k for k in (data.get("maps") or {}) if k != "*")):
        out.append(("error", "maps", "map keys may only use letters, digits and _"))
    for key, s in items:
        w = "All maps" if key == "*" else "map " + key
        theme = "any" if key == "*" else theme_of(key)
        pts = _int(s.get("start_points"))
        if pts < 0 or pts > 1000000:
            out.append(("error", w, "start points 0..1,000,000"))
        elif pts > 50000:
            out.append(("warn", w, "start points %d: very high" % pts))
        ma = _int(s.get("max_alive"))
        if ma and not 4 <= ma <= 64:
            out.append(("error", w, "max alive must be 0 (leave) or 4..64 (engine stops at ~64)"))
        elif ma > 56:
            out.append(("warn", w, "max alive %d over 56 (BO3 lesson: practical cap 56)" % ma))
        est, lim = entity_estimate(data, s)
        if est > lim:
            out.append(("error", w, "entity budget: ~%d of %d (max alive %d) - lower max alive" % (est, lim, ma or 24)))
        elif est > lim * 0.9:
            out.append(("warn", w, "entity budget tight: ~%d of %d" % (est, lim)))
        dp = _int(s.get("spawn_delay_pct"), 100)
        if not 25 <= dp <= 400:
            out.append(("error", w, "spawn delay 25..400 %"))
        elif dp < 50:
            out.append(("warn", w, "spawn delay %d%%: zombies flood in" % dp))
        c = s.get("count") or {}
        if c.get("mode") not in ("bo3", "custom", "stock"):
            out.append(("error", w, "count mode must be bo3 / custom / stock"))
        if c.get("mode") == "custom" and not c.get("custom"):
            out.append(("warn", w, "custom zombie table is empty: the BO3 numbers are used"))
        if not 10 <= _int(c.get("scale_pct"), 100) <= 1000:
            out.append(("error", w, "zombie count scale 10..1000 %"))
        h = s.get("health") or {}
        if h.get("mode") not in ("bo3", "custom", "stock"):
            out.append(("error", w, "health mode must be bo3 / custom / stock"))
        if not 100 <= _int(h.get("mult_pct"), 110) <= 200:
            out.append(("error", w, "health growth after the table / round 9: 100..200 %"))
        if not 10 <= _int(h.get("scale_pct"), 100) <= 1000:
            out.append(("error", w, "health scale 10..1000 %"))
        sp = s.get("speed") or {}
        if sp.get("mode") not in ("bo3", "thresholds", "stock"):
            out.append(("error", w, "speed mode must be bo3 / thresholds / stock"))
        if sp.get("mode") == "thresholds":
            th = [_int(sp.get(k)) for k in ("run_from", "sprint_from", "super_from")]
            nz = [t for t in th if t >= 1]
            if nz != sorted(nz):
                out.append(("error", w, "speed rounds must rise: run <= sprint <= super sprint"))
            if 1 <= th[2] < 5:
                out.append(("warn", w, "super sprinters from round %d" % th[2]))
        rows = _int(s.get("rows"), 60)
        if not 10 <= rows <= 150:
            out.append(("error", w, "table rounds 10..150"))
        tab = table(s, 50, 1, enemies, theme)
        if tab[0]["count"] is not None and tab[0]["count"] < 1:
            out.append(("error", w, "round 1 has no zombies"))
        c30 = count_at(s, 30, 4)
        if c30 is not None and c30 > 600:
            out.append(("warn", w, "round 30 with 4 players: %d zombies (long rounds)" % c30))
        h50 = health_at(s, 50, 1)
        if h50 is not None and h50 >= INT_MAX:
            out.append(("warn", w, "health reaches the int limit by round 50 (set a cap)"))
        elif h50 is not None and h50 > 1000000:
            out.append(("warn", w, "round 50 health %d: bullet sponges" % h50))
        h1 = health_at(s, 1, 1)
        if h1 is not None and h1 > 1000:
            out.append(("warn", w, "round 1 health %d (BO3: 150)" % h1))
        ids = set()
        for r in s.get("special_rounds") or []:
            rw = "%s special round %s" % (w, r.get("id") or "?")
            if not re.match(r"^[a-z0-9_]+$", r.get("id") or ""):
                out.append(("error", rw, "id: lowercase letters, digits, _"))
            if r.get("id") in ids:
                out.append(("error", rw, "id used twice"))
            ids.add(r.get("id"))
            if _int(r.get("every"), 5) < 1 or _int(r.get("first"), 5) < 1:
                out.append(("error", rw, "every / first round must be 1+"))
            if not 0 <= _int(r.get("zombies_pct"), 100) <= 300:
                out.append(("error", rw, "normal zombies 0..300 %"))
            if _int(r.get("zombies_pct"), 100) == 0 and _int(r.get("specials")) < 1 and not r.get("boss"):
                out.append(("error", rw, "no zombies, no specials, no boss: an empty round"))
            for eid in list((r.get("mix") or {}).keys()) + ([r["boss"]] if r.get("boss") else []):
                if eid not in ens:
                    out.append(("error", rw, "unknown Enemy Maker id '%s'" % eid))
                    continue
                th = ens[eid].get("theme", "any")
                if theme == "harvest" and th == "star_wars":
                    out.append(("error", rw, "Star Wars enemy '%s' on a Harvest map (owner rule: never)" % eid))
            if r.get("boss") and r["boss"] in ens and ens[r["boss"]].get("kind") != "special":
                out.append(("warn", rw, "boss '%s' is a variant, not a special" % r["boss"]))
            if "|" in (r.get("text") or "") + (r.get("name") or ""):
                out.append(("error", rw, "name / text may not contain |"))
        if key != "*":
            m = mz.get(key) or {}
            if m.get("same_as"):
                m = mz.get(m["same_as"]) or {}
            clash = [n for n, dflt in (("health_pct", 100), ("health_per_round_pct", 0), ("spawn_delay_pct", 100))
                     if _int(m.get(n), dflt) != dflt]
            if clash and (h.get("mode") != "stock" or dp != 100):
                out.append(("warn", w, "map_zombie_settings.json also sets %s for this map: they multiply / race, "
                            "set them back to 100 there" % ", ".join(clash)))
    if not data.get("enabled"):
        out.append(("info", "switch", "Round Maker is OFF in the data (enabled false): BO7 plays stock until dvar bw_rounds 1"
                    " or a player picks a Zombie Difficulty"))
    # the difficulty presets: one place for the window, the GSC, the F7 row and BO3
    raw = data.get("presets")
    if raw is not None and not isinstance(raw, list):
        out.append(("error", "presets", "\"presets\" must be a list of {key, label, ...}"))
    order, ps = presets_from(data)
    if isinstance(raw, list) and raw and len(order) != len(raw):
        out.append(("warn", "presets", "%d preset rows skipped (key must be a-z 0-9 _ and unique)" % (len(raw) - len(order))))
    if len(order) != 4:
        out.append(("warn", "presets", "%d presets: the BO7 F7 Zombie Difficulty row lists 4 (Easy / BO3 Classic / Hard / "
                    "Insane) - change blackwing_menu_post.lua DIFF_NAMES too" % len(order)))
    for k in order:
        p = ps[k]
        if len(p["label"]) > 16:
            out.append(("warn", "presets", "preset %s: label '%s' is long for the menu (16 letters max)" % (k, p["label"])))
        sp = _int(p.get("special_every_pct"), 100)
        if sp < 10 or sp > 400:
            out.append(("warn", "presets", "preset %s: special_every_pct %d (10..400)" % (k, sp)))
    return out


# ------------------------------------------------------------------------------------------------ BO7 GSC data
def _profiles(data, with_diff=False):
    """[(profile settings, [map keys])]: identical settings share one profile; '*' = All maps. with_diff: the
    difficulty presets too, as keys '@<preset>' (after the map profiles, so map profile numbers never move)"""
    profs = []

    def add(key, s):
        js = json.dumps(s, sort_keys=True)
        for p in profs:
            if p[2] == js:
                p[1].append(key)
                return
        profs.append([s, [key], js])
    add("*", data["all"])
    for k, v in sorted((data.get("maps") or {}).items()):
        add(k, settings_for(data, k))
    if with_diff:
        order, _ps = presets_from(data)
        for name in order:
            add("@" + name, difficulty_settings(data, name))
    return [(p[0], p[1]) for p in profs]


def diff_profile_index(profs):
    """{preset key: profile index} from _profiles(data, with_diff=True)"""
    return {k[1:]: pi for pi, (_s, keys) in enumerate(profs) for k in keys if k.startswith("@")}


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', "'") + '"'


def _gi(n):
    n = _int(n)
    return 'int("0")' if n == 0 else str(n)


def _f(v):
    s = str(v if v is not None else "").strip()
    return s if s else "-"


def _mix_text(m):
    return ",".join("%s:%d" % (k, _int(v)) for k, v in (m or {}).items() if _int(v) > 0) or "-"


def gsc_block(data=None):
    """the body of bw_rm_data() (template @RMDATA@). Every number sits inside a string or goes through _gi."""
    data = data or load()
    L = ["    level.bw_rm_on = %s;" % _gi(1 if data.get("enabled") else 0)]
    profs = _profiles(data, with_diff=True)
    for pi, (s, keys) in enumerate(profs):
        for k in keys:
            if k.startswith("@"):
                continue
            L.append("    level.bw_rm_maps[level.bw_rm_maps.size] = %s;" % _q("%s|%d" % (k, pi)))
        rows = max(10, min(150, _int(s.get("rows"), 60)))
        cm = 0 if (s.get("count") or {}).get("mode") == "stock" else 1
        hm = 0 if (s.get("health") or {}).get("mode") == "stock" else 1
        sm = 0 if (s.get("speed") or {}).get("mode") == "stock" else 1
        h = s.get("health") or {}
        L.append("    level.bw_rm_prof[%s] = %s;" % (_gi(pi), _q("|".join(str(v) for v in [
            _int(s.get("start_points")), _int(s.get("max_alive")), _int(s.get("spawn_delay_pct"), 100), cm, hm, sm, rows,
            _int(h.get("mult_pct"), 110), _int(h.get("cap")) or INT_MAX, _int(h.get("per_player_pct")),
            1 if s.get("replace_enemy_rounds") else 0, s.get("preset", "custom"),
            max(10, _int(s.get("special_every_pct"), 100))]))))
        for rn in range(1, rows + 1):
            cs = [count_at(s, rn, p) or 0 for p in (1, 2, 3, 4, 5)] if cm else [0, 0, 0, 0, 0]
            hp = health_at(s, rn, 1) if hm else 0
            # per_player health is applied in the GSC (it knows the players), so the table holds the solo value
            if hm and _int(h.get("per_player_pct")):
                hp = health_at(_merge(s, {"health": {"per_player_pct": 0}}), rn, 1)
            L.append("    level.bw_rm_r[level.bw_rm_r.size] = %s;" % _q("%d|%d|%d|%d|%d|%d|%d|%d" % (
                pi, rn, cs[0], cs[1], cs[2], cs[3], max(0, cs[4] - cs[3]), hp or 0)))
        if sm:
            for fr, w, r, sp, x in speed_rows(s, rows):
                L.append("    level.bw_rm_sp[level.bw_rm_sp.size] = %s;" % _q("%d|%d|%d|%d|%d|%d" % (pi, fr, w, r, sp, x)))
        for r in s.get("special_rounds") or []:
            if not r.get("enabled", True):
                continue
            L.append("    level.bw_rm_srs[level.bw_rm_srs.size] = %s;" % _q("|".join(_f(v) for v in [
                r["id"], r.get("name", ""), _int(r.get("every"), 5), _int(r.get("first"), 5), _int(r.get("last")),
                _mix_text(r.get("mix")), r.get("boss", ""), _int(r.get("boss_count"), 1 if r.get("boss") else 0),
                1 if r.get("hold") else 0, _int(r.get("reinforce_s")), r.get("text", ""), r.get("theme", "any"),
                _int(r.get("specials")), pi, _int(r.get("zombies_pct"), 100)])))
    # ZOMBIE DIFFICULTY: dvar bw_zm_diff d -> level.bw_rm_dn[d] (name), level.bw_rm_diff[d] (profile, -1 = Off / Custom)
    order, _ps = presets_from(data)
    dix = diff_profile_index(profs)
    names = difficulty_names(data)
    for d, nm in enumerate(names):
        pf = dix.get(order[d - 1], -1) if 1 <= d <= len(order) else -1
        L.append("    level.bw_rm_dn[level.bw_rm_dn.size] = %s;" % _q(nm))
        L.append("    level.bw_rm_diff[level.bw_rm_diff.size] = %s;" % _gi(pf))
    return "\n".join(L)


GSC_OFF_BLOCK = '    level.bw_rm_on = int("0");'


# ------------------------------------------------------------------------------------------------ build (stage only)
def _acts():
    try:
        import bw_paths
        return bw_paths.acts()
    except Exception:  # noqa: BLE001
        return os.path.join(r"C:\BO7 Kronos\cod25\kronos", "tools", "acts.exe")


def _kronos():
    try:
        import bw_paths
        return bw_paths.kronos()
    except Exception:  # noqa: BLE001
        return r"C:\BO7 Kronos\cod25\kronos"


def _run(cmd, env=None, timeout=1500, cwd=None):
    try:
        p = _acts_run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN,
                           timeout=timeout, env=env, cwd=cwd)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def compile_one(path, work):
    """acts gscc -g bo7 -p pc + gscd GetZero count -> (ok, detail)"""
    acts = _acts()
    if not acts or not os.path.isfile(acts):
        return None, "acts.exe not found: not compiled"
    os.makedirs(work, exist_ok=True)
    base = os.path.join(work, os.path.splitext(os.path.basename(path))[0] + "_pc")
    if os.path.isfile(base + ".gscc"):
        os.remove(base + ".gscc")
    code, out = _run([acts, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, path], cwd=os.path.dirname(acts))
    if code != 0 or not os.path.isfile(base + ".gscc"):
        return False, "compile failed: " + out.strip()[-1200:]
    asm = base + "_asm"
    if os.path.isdir(asm):
        shutil.rmtree(asm, ignore_errors=True)
    _run([acts, "-t", "gscd", "-a", "-o", asm, base + ".gscc"], cwd=os.path.dirname(acts))
    zero = files = 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    if not files:
        return False, "gscd wrote nothing"
    return zero == 0, "%d bytes, GetZero %d" % (os.path.getsize(base + ".gscc"), zero)


def gen_enemies_gsc():
    """the full zm_blackwing_enemies.gsc as the Enemy Maker would write it now (its data + ours)"""
    import importlib
    import enemy_build
    importlib.reload(enemy_build)
    return enemy_build.gen_gsc(enemy_build.load())


def build(full=True, log=print, stage_root=None):
    """Save & Build: checks -> staged GSC -> compile (GetZero 0) -> gsc_bundle stage on a staged copy of the mod ->
    gsc_pool_check --candidate. Writes only under the stage root (main Claude installs). Returns a result dict."""
    root = stage_root or STAGE_ROOT
    res = {"ok": False, "steps": [], "stage": root, "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}

    def step(name, ok, detail=""):
        res["steps"].append({"step": name, "ok": ok, "detail": detail})
        log(("OK   " if ok else ("SKIP " if ok is None else "FAIL ")) + name + ((" - " + detail) if detail else ""))
        return ok
    data = load()
    errs = [p for p in validate(data) if p[0] == "error"]
    if not step("data checks", not errs, "; ".join("%s: %s" % (w, m) for _l, w, m in errs[:8]) or "no errors"):
        return res
    os.makedirs(root, exist_ok=True)
    src_dir = os.path.join(root, "gsc_src")
    os.makedirs(src_dir, exist_ok=True)
    gsc_path = os.path.join(src_dir, "zm_blackwing_enemies.gsc")
    try:
        text = gen_enemies_gsc()
    except Exception as e:  # noqa: BLE001
        step("generate zm_blackwing_enemies.gsc (enemy_build.gen_gsc)", False, repr(e))
        return res
    if "bw_rm_main" not in text:
        step("template has the ROUND MAKER section", False, "tools\\enemy_gsc_template.gsc has no bw_rm_main")
        return res
    with open(gsc_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    step("staged GSC written", True, gsc_path)
    try:
        import enemy_build
        unknown, banned = enemy_build.builtin_audit(gsc_path)
        step("builtins all seen in working BO7 mods", not unknown and not banned,
             ("unknown: " + ", ".join(unknown) if unknown else "none unknown") + ((" BANNED: " + ", ".join(banned)) if banned else ""))
    except Exception as e:  # noqa: BLE001
        step("builtin audit", None, repr(e))
    ok, det = compile_one(gsc_path, os.path.join(root, "work", "single"))
    if not step("compiles alone (acts bo7), no literal zero", ok if ok is not None else None, det) and ok is False:
        return res
    if full:
        kr = _kronos()
        live_mod = os.path.join(kr, "mods", "blackwing_menu")
        sk = os.path.join(root, "kronos")
        smod = os.path.join(sk, "mods", "blackwing_menu")
        if os.path.isdir(smod):
            shutil.rmtree(smod, ignore_errors=True)
        os.makedirs(os.path.join(smod, "gsc_src"), exist_ok=True)
        os.makedirs(os.path.join(smod, "scripts", "compiled"), exist_ok=True)
        for p in glob.glob(os.path.join(live_mod, "gsc_src", "*.gsc")):
            shutil.copy2(p, os.path.join(smod, "gsc_src"))
        shutil.copy2(gsc_path, os.path.join(smod, "gsc_src", "zm_blackwing_enemies.gsc"))
        for p in glob.glob(os.path.join(live_mod, "scripts", "zm_bwb_*.gsc")):
            shutil.copy2(p, os.path.join(smod, "scripts"))
        for p in glob.glob(os.path.join(live_mod, "scripts", "compiled", "zm_bwb_*.gscc")):
            shutil.copy2(p, os.path.join(smod, "scripts", "compiled"))
        wb = os.path.join(root, "wb")
        os.makedirs(os.path.join(wb, "data", "gsc_bundles"), exist_ok=True)
        for fn in ("bundles.json", "state.json"):
            p = os.path.join(os.path.dirname(HERE), "data", "gsc_bundles", fn)
            if os.path.isfile(p):
                shutil.copy2(p, os.path.join(wb, "data", "gsc_bundles", fn))
        env = dict(os.environ, BW_GSCBUNDLE_KRONOS=sk, BW_GSCBUNDLE_WORKBENCH=wb)
        exe = sys.executable
        if exe.lower().endswith("pythonw.exe"):
            exe = exe[:-len("pythonw.exe")] + "python.exe"
        code, out = _run([exe, "-I", os.path.join(HERE, "gsc_bundle.py"), "stage"], env=env)
        tail = "\n".join(out.strip().splitlines()[-8:])
        bres = {}
        try:
            with open(os.path.join(wb, "staged", "gsc_bundle", "result.json"), encoding="utf-8") as fh:
                bres = json.load(fh)
        except (OSError, ValueError):
            pass
        mk = [b for b, v in (bres.get("bundles") or {}).items() if "zm_blackwing_enemies" in v.get("sources", [])]
        st_ok = code == 0 and bres.get("ok") and bool(mk) and "zm_blackwing_enemies" not in (bres.get("standalone") or [])
        step("gsc_bundle.py stage (bundle %s compiles, GetZero 0, Kronos compile)" % (",".join(mk) or "?"), bool(st_ok), tail)
        if not st_ok:
            return res
        # candidate mod = the staged bundles (what install would put in mods\blackwing_menu\scripts)
        cand = os.path.join(root, "candidate", "blackwing_menu")
        if os.path.isdir(cand):
            shutil.rmtree(cand, ignore_errors=True)
        shutil.copytree(os.path.join(live_mod), cand, ignore=shutil.ignore_patterns("scripts", "gsc_src", "*.orig"))
        shutil.copytree(os.path.join(wb, "staged", "gsc_bundle", "scripts"), os.path.join(cand, "scripts"))
        code, out = _run([exe, "-I", os.path.join(HERE, "gsc_pool_check.py"), "--candidate", cand, "--quiet"], timeout=600)
        step("gsc_pool_check --candidate (64 slots + 4 MB)", code == 0, "\n".join(out.strip().splitlines()[-6:]))
        if code != 0:
            return res
        res["bundle_scripts"] = os.path.join(wb, "staged", "gsc_bundle", "scripts")
    readme = os.path.join(root, "README_INSTALL.txt")
    with open(readme, "w", encoding="utf-8") as fh:
        fh.write("Blackwing Round Maker - staged %s (claude-round-maker)\n\n" % res["time"])
        fh.write("INSTALL (main Claude):\n"
                 "  1. copy gsc_src\\zm_blackwing_enemies.gsc over kronos\\mods\\blackwing_menu\\gsc_src\\zm_blackwing_enemies.gsc\n"
                 "     (the Enemy Maker's file: same text 'Write to mod' would produce with the new template)\n"
                 "  2. py -3.12 -I tools\\gsc_bundle.py install\n"
                 "  3. the Round Maker is OFF until data\\rounds\\rounds.json enabled=true (rebuild) or dvar bw_rounds 1.\n"
                 "     Debug: dvar bw_rm_dbg, poi_reg.log lines 'k1 rounds: ...'\n\n"
                 "The tools side is already live: tools\\enemy_gsc_template.gsc (ROUND MAKER section), tools\\enemy_build.py\n"
                 "(@RMDATA@), tools\\round_build.py, tools\\round_maker.pyw. NOT yet seen in game: the round end at the\n"
                 "target count (Forge's scr_endround call) and the hold (Enemy Maker hook).\n")
    step("README_INSTALL.txt", True, readme)
    res["ok"] = all(s["ok"] is not False for s in res["steps"])
    with open(os.path.join(root, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    return res


# ------------------------------------------------------------------------------------------------ BO3 export
def _bo3_out():
    try:
        import bo3_target
        return os.path.join(bo3_target.out_root(), "rounds")
    except Exception:  # noqa: BLE001
        return os.path.join(os.environ.get("BW_BO3_EXPORT_OUT") or r"D:\zm_bo7_staging\bo3_export", "rounds")


BO3_DOG_IDS = ("ravager_hound",)


def _chunks(vals, n=20):
    vals = list(vals)
    return [vals[i:i + n] for i in range(0, len(vals), n)] or [[]]


def bo3_gsc(data=None):
    """T7 GSC: zm_bw_rounds.gsc (owner style: REGISTER_SYSTEM_EX, start_of_round, level.zombie_vars)"""
    data = data or load()
    profs = _profiles(data, with_diff=True)
    order, _ps = presets_from(data)
    dix = diff_profile_index(profs)
    dnames = difficulty_names(data)
    dprofs = [dix.get(order[d - 1], -1) if 1 <= d <= len(order) else -1 for d in range(len(dnames))]
    L = ["// zm_bw_rounds.gsc - GENERATED by the Blackwing Round Maker (tools\\round_maker.pyw, %s). Do not edit by hand:" % (
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
         "// change data\\rounds\\rounds.json in the Round Maker and export again (Target: BO3).",
         "// Rounds + difficulty per map: starting points (zombie_vars zombie_score_start_<N>p + a round-1 top-up), zombies per",
         "// round (level.max_zombie_func, the stock _zm.gsc hook), zombie health (level.zombie_health at start_of_round), speed",
         "// (BO3 mode: level.zombie_move_speed = round x mult; thresholds: each zombie's set_zombie_run_cycle), zombies at once",
         "// (level.zombie_ai_limit), spawn delay (zombie_vars zombie_spawn_delay x %), dog rounds (level.next_dog_round) and a",
         "// hook for the map's own special / boss rounds (level.bw_rounds_special_func(name, boss, count, zombies_pct)).",
         "// ZOMBIE DIFFICULTY: dvar bw_zm_diff 0 = Off (this map's settings, as before) / %s / %d = Custom (this map's" % (
             " / ".join("%d = %s" % (i, n) for i, n in enumerate(dnames) if 1 <= i < len(dnames) - 1), len(dnames) - 1),
         "// settings). Read at the start and at every start_of_round (a change applies from the next round); a menu sets it",
         "// with SetDvar on the host (Menu Maker row: menu_row.json). The pick is shown once (IPrintLnBold).",
         "// Offline export: not linked or played in BO3 yet. Add it to the zone (scriptparsetree,scripts/zm/zm_bw_rounds.gsc)",
         "// and #using it from the map's main script.",
         "#using scripts\\codescripts\\struct;",
         "#using scripts\\shared\\callbacks_shared;",
         "#using scripts\\shared\\flag_shared;",
         "#using scripts\\shared\\system_shared;",
         "#using scripts\\shared\\spawner_shared;",
         "#using scripts\\shared\\ai\\zombie_utility;",
         "#using scripts\\zm\\_zm_score;",
         "#using scripts\\zm\\_zm_utility;",
         "",
         "#insert scripts\\shared\\shared.gsh;",
         "",
         "#namespace zm_bw_rounds;",
         "",
         'REGISTER_SYSTEM_EX( "zm_bw_rounds", &__init__, &__main__, undefined )',
         "",
         "// map name (GetDvarString(\"mapname\")) -> profile; \"*\" = every other map",
         "function profile_key()",
         "{",
         "    map = GetDvarString(\"mapname\");",
         "    keys = [];"]
    keymap = []
    for pi, (_s, keys) in enumerate(profs):
        for k in keys:
            if k.startswith("@"):
                continue
            names = [k] if k == "*" else sorted({BO3_MAP_NAMES.get(k, k)})
            for n in names:
                keymap.append((n, pi))
    for n, pi in keymap:
        L.append('    keys["%s"] = %d;' % (n, pi))
    L += ["    if(IsDefined(keys[map]))",
          "        return keys[map];",
          "    best = undefined;",
          "    best_len = 0;",
          "    foreach(k, p in keys)",
          "    {",
          "        if(k != \"*\" && k.size > best_len && map.size >= k.size && GetSubStr(map, 0, k.size) == k)",
          "        {",
          "            best = p;",
          "            best_len = k.size;",
          "        }",
          "    }",
          "    if(IsDefined(best))",
          "        return best;",
          "    if(IsDefined(keys[\"*\"]))",
          "        return keys[\"*\"];",
          "    return undefined;",
          "}",
          "",
          "// ZOMBIE DIFFICULTY: names and profiles by bw_zm_diff value (-1 = this map's own settings)",
          "function diff_names()",
          "{",
          "    return array(%s);" % ", ".join('"%s"' % n.replace('"', "'") for n in dnames),
          "}",
          "",
          "function diff_profiles()",
          "{",
          "    return array(%s);" % ", ".join(str(v) for v in dprofs),
          "}",
          "",
          "function diff_now()",
          "{",
          "    d = GetDvarInt(\"bw_zm_diff\");",
          "    if(d < 0 || d >= diff_names().size)",
          "        d = 0;",
          "    return d;",
          "}",
          "",
          "// the profile this match plays: the picked difficulty's, else the map's (undefined = none)",
          "function choose_profile(d)",
          "{",
          "    pr = diff_profiles();",
          "    if(d >= 1 && d < pr.size && pr[d] >= 0)",
          "        return pr[d];",
          "    return profile_key();",
          "}",
          "",
          "function add_ints(arr, text)",
          "{",
          "    foreach(t in StrTok(text, \",\"))",
          "        arr[arr.size] = Int(t);",
          "    return arr;",
          "}",
          "",
          "// one struct per profile: tables are per round (index 0 = round 1)",
          "function profile(i)",
          "{",
          "    p = SpawnStruct();"]
    for pi, (s, keys) in enumerate(profs):
        rows = max(10, min(150, _int(s.get("rows"), 60)))
        c = s.get("count") or {}
        h = s.get("health") or {}
        sp = s.get("speed") or {}
        L.append("    if(i == %d)    // %s" % (pi, ", ".join(keys)))
        L.append("    {")
        L.append("        p.preset = \"%s\";" % str(s.get("preset", "custom")).replace('"', "'"))
        L.append("        p.start_points = %d;" % _int(s.get("start_points")))
        L.append("        p.max_alive = %d;" % _int(s.get("max_alive")))
        L.append("        p.spawn_delay_scale = %s;" % (_int(s.get("spawn_delay_pct"), 100) / 100.0))
        L.append("        p.count_mode = \"%s\";" % c.get("mode", "bo3"))
        L.append("        p.health_mode = \"%s\";" % h.get("mode", "bo3"))
        L.append("        p.speed_mode = \"%s\";" % sp.get("mode", "bo3"))
        L.append("        p.speed_mult = %d;" % max(1, _int(sp.get("bo3_mult"), 4)))
        L.append("        p.health_mult = %s;" % (_int(h.get("mult_pct"), 110) / 100.0))
        L.append("        p.health_cap = %d;" % (_int(h.get("cap")) or INT_MAX))
        L.append("        p.health_per_player = %s;" % (_int(h.get("per_player_pct")) / 100.0))
        for name, idx in (("c1", 1), ("c2", 2), ("c3", 3), ("c4", 4)):
            L.append("        p.%s = [];" % name)
            vals = [count_at(s, rn, idx) or 0 for rn in range(1, rows + 1)]
            for ch in _chunks(vals):
                L.append('        p.%s = add_ints(p.%s, "%s");' % (name, name, ",".join(str(v) for v in ch)))
        L.append("        p.cx = [];")
        vals = [max(0, (count_at(s, rn, 5) or 0) - (count_at(s, rn, 4) or 0)) for rn in range(1, rows + 1)]
        for ch in _chunks(vals):
            L.append('        p.cx = add_ints(p.cx, "%s");' % ",".join(str(v) for v in ch))
        L.append("        p.hp = [];")
        s0 = _merge(s, {"health": {"per_player_pct": 0}})
        vals = [health_at(s0, rn, 1) or 0 for rn in range(1, rows + 1)]
        for ch in _chunks(vals):
            L.append('        p.hp = add_ints(p.hp, "%s");' % ",".join(str(v) for v in ch))
        L.append("        p.speed_rows = [];   // from round, walk, run, sprint, super sprint (weights)")
        for fr, w, r, spd, x in (speed_rows(s, rows) if sp.get("mode") == "thresholds" else []):
            L.append('        p.speed_rows[p.speed_rows.size] = array(%d, %d, %d, %d, %d);' % (fr, w, r, spd, x))
        L.append("        p.specials = [];   // name, every, first, last, boss, specials count, zombies %, dogs (1/0)")
        for r in s.get("special_rounds") or []:
            if not r.get("enabled", True):
                continue
            dogs = 1 if any(k in BO3_DOG_IDS for k in (r.get("mix") or {})) or r.get("boss") in BO3_DOG_IDS else 0
            ev = _int(r.get("every"), 5)
            spct = max(10, _int(s.get("special_every_pct"), 100))
            if ev >= 1 and spct != 100:
                ev = max(1, (ev * spct + 50) // 100)
            L.append('        p.specials[p.specials.size] = array("%s", %d, %d, %d, "%s", %d, %d, %d);' % (
                (r.get("name") or r["id"]).replace('"', "'"), ev, _int(r.get("first"), 5),
                _int(r.get("last")), r.get("boss", ""), _int(r.get("specials")), _int(r.get("zombies_pct"), 100), dogs))
        L.append("    }")
    L += ["    return p;",
          "}",
          "",
          "function __init__()",
          "{",
          "    level.bw_rounds_on = false;     // a test reads it",
          "    if(GetDvarString(\"bw_zm_diff\") == \"\")",
          "        SetDvar(\"bw_zm_diff\", \"0\");",
          "    level.bw_zm_diff = diff_now();",
          "    k = choose_profile(level.bw_zm_diff);",
          "    if(!IsDefined(k))",
          "        return;",
          "    level.bw_rounds = profile(k);",
          "    level.bw_rounds_k = k;",
          "    level.bw_rounds_on = true;",
          "    // both hooks always (a difficulty change in the match can switch the modes); they pass stock through",
          "    level.bw_rounds_prev_max = level.max_zombie_func;",
          "    level.max_zombie_func = &max_zombies;",
          "    spawner::add_archetype_spawn_function(\"zombie\", &zombie_speed);",
          "}",
          "",
          "function __main__()",
          "{",
          "    if(!IS_TRUE(level.bw_rounds_on))",
          "        return;",
          "    level thread start_points_think();",
          "    level thread rounds_think();",
          "    level thread diff_banner_think();",
          "}",
          "",
          "function diff_banner(text)",
          "{",
          "    foreach(player in GetPlayers())",
          "        player IPrintLnBold(text);",
          "}",
          "",
          "// the difficulty, once at the start (only when one is picked)",
          "function diff_banner_think()",
          "{",
          "    level flag::wait_till(\"initial_blackscreen_passed\");",
          "    wait(3);",
          "    if(level.bw_zm_diff >= 1)",
          "        diff_banner(\"Zombie Difficulty: ^3\" + diff_names()[level.bw_zm_diff] + \"^7\");",
          "}",
          "",
          "// start_of_round: a new bw_zm_diff value switches the profile from this round on",
          "function diff_check()",
          "{",
          "    d = diff_now();",
          "    if(d == level.bw_zm_diff)",
          "        return;",
          "    level.bw_zm_diff = d;",
          "    k = choose_profile(d);",
          "    if(IsDefined(k) && k != level.bw_rounds_k)",
          "    {",
          "        level.bw_rounds = profile(k);",
          "        level.bw_rounds_k = k;",
          "    }",
          "    diff_banner(\"Zombie Difficulty: ^3\" + diff_names()[d] + \"^7 (from this round)\");",
          "}",
          "",
          "function row(arr, n_round)",
          "{",
          "    if(!IsDefined(arr) || arr.size < 1)",
          "        return 0;",
          "    if(n_round <= arr.size)",
          "        return arr[n_round - 1];",
          "    if(arr.size < 2)",
          "        return arr[arr.size - 1];",
          "    return arr[arr.size - 1] + (arr[arr.size - 1] - arr[arr.size - 2]) * (n_round - arr.size);",
          "}",
          "",
          "// level.max_zombie_func(max, n_round): the round's zombie total from our table (players 1-4, + per extra player)",
          "function max_zombies(max_num, n_round)",
          "{",
          "    if(!IsDefined(n_round))",
          "        n_round = level.round_number;",
          "    p = level.bw_rounds;",
          "    if(p.count_mode == \"stock\")",
          "    {",
          "        if(IsDefined(level.bw_rounds_prev_max))",
          "            return [[ level.bw_rounds_prev_max ]](max_num, n_round);",
          "        return stock_max(max_num, n_round);",
          "    }",
          "    n = GetPlayers().size;",
          "    if(n <= 1)",
          "        total = row(p.c1, n_round);",
          "    else if(n == 2)",
          "        total = row(p.c2, n_round);",
          "    else if(n == 3)",
          "        total = row(p.c3, n_round);",
          "    else",
          "        total = row(p.c4, n_round) + row(p.cx, n_round) * (n - 4);",
          "    sr = special_now(n_round);",
          "    if(IsDefined(sr))",
          "        total = Int(total * sr[6] / 100);",
          "    if(total < 1)",
          "        total = 1;",
          "    return total;",
          "}",
          "",
          "// BO3 _zm.gsc default_max_zombie_func (a stock-count profile when the map had no hook of its own)",
          "function stock_max(max_num, n_round)",
          "{",
          "    per = 6;",
          "    if(IsDefined(level.zombie_vars) && IsDefined(level.zombie_vars[\"zombie_ai_per_player\"]))",
          "        per = level.zombie_vars[\"zombie_ai_per_player\"];",
          "    mult = n_round / 5;",
          "    if(mult < 1)",
          "        mult = 1;",
          "    if(n_round >= 10)",
          "        mult *= n_round * 0.15;",
          "    n = GetPlayers().size;",
          "    if(n <= 1)",
          "        max_num += Int(0.5 * per * mult);",
          "    else",
          "        max_num += Int((n - 1) * per * mult);",
          "    early = array(0.25, 0.3, 0.5, 0.7, 0.9);",
          "    if(n_round >= 1 && n_round <= 5)",
          "        max_num = Int(max_num * early[n_round - 1]);",
          "    return max_num;",
          "}",
          "",
          "function health_now(n_round)",
          "{",
          "    p = level.bw_rounds;",
          "    if(n_round <= p.hp.size)",
          "        hp = p.hp[n_round - 1];",
          "    else",
          "    {",
          "        hp = p.hp[p.hp.size - 1];",
          "        for(i = p.hp.size; i < n_round && hp < p.health_cap; i++)",
          "            hp = Int(hp * p.health_mult);",
          "    }",
          "    hp = Int(hp * (1 + p.health_per_player * (GetPlayers().size - 1)));",
          "    if(hp > p.health_cap || hp < 1)",
          "        hp = p.health_cap;",
          "    return hp;",
          "}",
          "",
          "// the special round row for n_round, or undefined",
          "function special_now(n_round)",
          "{",
          "    foreach(sr in level.bw_rounds.specials)",
          "    {",
          "        if(sr[1] >= 1 && n_round >= sr[2] && (sr[3] < 1 || n_round <= sr[3]) && (n_round - sr[2]) % sr[1] == 0)",
          "            return sr;",
          "    }",
          "    return undefined;",
          "}",
          "",
          "function next_dog_round(after)",
          "{",
          "    for(r = after + 1; r < after + 200; r++)",
          "    {",
          "        sr = special_now(r);",
          "        if(IsDefined(sr) && sr[7] == 1)",
          "            return r;",
          "    }",
          "    return undefined;",
          "}",
          "",
          "// starting points: the stock per-player-count vars (read when a player first spawns) + a top-up at round 1",
          "function start_points_think()",
          "{",
          "    p = level.bw_rounds;",
          "    if(p.start_points < 1)",
          "        return;",
          "    while(!IsDefined(level.zombie_vars) || !IsDefined(level.zombie_vars[\"zombie_score_start_1p\"]))",
          "        wait(0.05);",
          "    for(i = 1; i <= 8; i++)",
          "        level.zombie_vars[\"zombie_score_start_\" + i + \"p\"] = p.start_points;",
          "    level flag::wait_till(\"initial_blackscreen_passed\");",
          "    wait(2);",
          "    if(level.round_number > 1)",
          "        return;",
          "    foreach(player in GetPlayers())",
          "    {",
          "        if(player.score < p.start_points)",
          "            player zm_score::add_to_player_score(p.start_points - player.score);",
          "        else if(player.score > p.start_points)",
          "            player zm_score::minus_to_player_score(player.score - p.start_points);",
          "    }",
          "}",
          "",
          "// every round: health, speed, zombies at once, spawn delay, dog / special rounds (the stock round start set its own a",
          "// moment before, as outbreak_difficulty scales them)",
          "function rounds_think()",
          "{",
          "    level endon(\"end_game\");",
          "    p = level.bw_rounds;",
          "    if(p.max_alive >= 1)",
          "        level.zombie_ai_limit = p.max_alive;",
          "    if(IsDefined(level.next_dog_round))",
          "    {",
          "        r = next_dog_round(0);",
          "        if(IsDefined(r))",
          "            level.next_dog_round = r;",
          "    }",
          "    while(true)",
          "    {",
          "        level waittill(\"start_of_round\");",
          "        WAIT_SERVER_FRAME;",
          "        diff_check();",
          "        p = level.bw_rounds;",
          "        if(p.health_mode != \"stock\")",
          "            level.zombie_health = health_now(level.round_number);",
          "        if(p.speed_mode == \"bo3\")",
          "            level.zombie_move_speed = level.round_number * p.speed_mult;",
          "        if(p.max_alive >= 1)",
          "            level.zombie_ai_limit = p.max_alive;",
          "        if(p.spawn_delay_scale != 1 && IsDefined(level.zombie_vars) && IsDefined(level.zombie_vars[\"zombie_spawn_delay\"]))",
          "            level.zombie_vars[\"zombie_spawn_delay\"] = level.zombie_vars[\"zombie_spawn_delay\"] * p.spawn_delay_scale;",
          "        if(IsDefined(level.next_dog_round) && level.next_dog_round <= level.round_number)",
          "        {",
          "            r = next_dog_round(level.round_number);",
          "            if(IsDefined(r))",
          "                level.next_dog_round = r;",
          "        }",
          "        sr = special_now(level.round_number);",
          "        if(IsDefined(sr) && sr[7] != 1 && IsDefined(level.bw_rounds_special_func))",
          "            level thread [[ level.bw_rounds_special_func ]](sr[0], sr[4], sr[5], sr[6]);",
          "    }",
          "}",
          "",
          "// thresholds mode: each zombie runs at a speed picked from this round's mix",
          "function zombie_speed()",
          "{",
          "    self endon(\"death\");",
          "    WAIT_SERVER_FRAME;",
          "    rows = level.bw_rounds.speed_rows;",
          "    pick = undefined;",
          "    foreach(r in rows)",
          "    {",
          "        if(r[0] <= level.round_number)",
          "            pick = r;",
          "    }",
          "    if(!IsDefined(pick) || IS_TRUE(self.is_boss))",
          "        return;",
          "    tot = pick[1] + pick[2] + pick[3] + pick[4];",
          "    if(tot < 1)",
          "        return;",
          "    v = RandomInt(tot);",
          "    names = array(\"walk\", \"run\", \"sprint\", \"super_sprint\");",
          "    for(i = 0; i < 4; i++)",
          "    {",
          "        if(v < pick[i + 1])",
          "        {",
          "            self zombie_utility::set_zombie_run_cycle(names[i]);",
          "            return;",
          "        }",
          "        v -= pick[i + 1];",
          "    }",
          "}",
          ""]
    return "\n".join(L)


def bo3_export(data=None, log=print):
    data = data or load()
    out = _bo3_out()
    if os.path.isdir(out):
        shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "scripts", "zm"), exist_ok=True)
    gsc = os.path.join(out, "scripts", "zm", "zm_bw_rounds.gsc")
    with open(gsc, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(bo3_gsc(data))
    with open(os.path.join(out, "zone_lines.txt"), "w", encoding="utf-8") as fh:
        fh.write("scriptparsetree,scripts/zm/zm_bw_rounds.gsc\n")
    # ZOMBIE DIFFICULTY menu option: the Menu Maker row (add to data\menu_layout.json MATCH SETUP for the BO3 menu)
    with open(os.path.join(out, "menu_row.json"), "w", encoding="utf-8") as fh:
        json.dump(difficulty_menu_row(data), fh, indent=1)
        fh.write("\n")
    profs = _profiles(data, with_diff=True)
    dnames = difficulty_names(data)
    L = ["Blackwing Round Maker - BO3 export", "==================================",
         "Made %s by tools\\round_maker.pyw (Target: BO3). OFFLINE: not linked or played in BO3 yet." % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
         "", "Files", "  scripts\\zm\\zm_bw_rounds.gsc   copy to <BO3 mod or map>\\scripts\\zm\\", "  zone_lines.txt               add to the zone file",
         "", "Use", "  #using scripts\\zm\\zm_bw_rounds; in the map's main .gsc (the system registers itself).",
         "  Per map by GetDvarString(\"mapname\"); our maps: imp_blackwing -> zm_battlefront_outbreak, imp_mustafar ->",
         "  zm_battlefront_mustafar, imp_harvest -> zm_harvest_feast. Every other map uses All maps.",
         "", "What it sets (T7 globals)",
         "  starting points   level.zombie_vars[\"zombie_score_start_<N>p\"] (1-8) + a round-1 top-up / cut",
         "  zombies / round   level.max_zombie_func(max, round) - the stock _zm.gsc hook; special rounds scale it",
         "  health            level.zombie_health after \"start_of_round\" (the stock value is replaced)",
         "  speed             bo3: level.zombie_move_speed = round x mult; thresholds: zombie_utility::set_zombie_run_cycle per zombie",
         "  at once           level.zombie_ai_limit",
         "  spawn delay       level.zombie_vars[\"zombie_spawn_delay\"] x scale each round (outbreak_difficulty does the same)",
         "  dog rounds        level.next_dog_round (only where _zm_ai_dogs runs: a special round whose mix has ravager_hound)",
         "  other specials    level.bw_rounds_special_func(name, boss_id, specials, zombies_pct) if the map sets it (ids are",
         "                    the BO7 Enemy Maker's; map them to your own AI, e.g. outbreak_droid_round for Purge)",
         "", "Zombie Difficulty (menu option)",
         "  dvar bw_zm_diff: " + ", ".join("%d = %s" % (i, n) for i, n in enumerate(dnames)),
         "  0 / %d = this map's own settings (as before). Presets come from rounds.json \"presets\" (same as BO7)." % (len(dnames) - 1),
         "  Read at the start and at every start_of_round, so a change in the match applies from the next round.",
         "  menu_row.json = the Menu Maker row (key PLAY/Zombie Difficulty, export dvar bw_zm_diff): add it to the layout and",
         "  the Menu Maker's BO3 menu gets a cycle row that SetDvars it on the host. By hand: any menu doing",
         "  SetDvar(\"bw_zm_diff\", \"<n>\") on the host works.",
         "", "Clashes: outbreak_difficulty.gsc also scales health / speed / delay at start_of_round - use one or the other",
         "per map (or set its row to NORMAL).", "", "Profiles"]
    for pi, (s, keys) in enumerate(profs):
        L.append("  %d  %-40s preset %-12s start %-6s at once %-3s count %s, health %s, speed %s, %d special rounds" % (
            pi, ", ".join(("difficulty " + k[1:]) if k.startswith("@") else k for k in keys)[:40], s.get("preset", "-"), _int(s.get("start_points")), _int(s.get("max_alive")) or "-",
            (s.get("count") or {}).get("mode"), (s.get("health") or {}).get("mode"), (s.get("speed") or {}).get("mode"),
            len([r for r in s.get("special_rounds") or [] if r.get("enabled", True)])))
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    log("BO3 export written: " + out)
    return out


def install_bo7(log=print):
    """Build Round Maker for BO7, back up live gsc_src\\zm_blackwing_enemies.gsc, install, and compile bundles."""
    r = build(full=True)
    if not r.get("ok"):
        return False, "Round Maker BO7 build failed at " + str(r.get("stage"))
    staged = os.path.join(r["stage"], "zm_blackwing_enemies.gsc")
    if not os.path.isfile(staged):
        return False, "Missing staged zm_blackwing_enemies.gsc at " + staged
    live = r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\gsc_src\zm_blackwing_enemies.gsc"
    if os.path.isfile(live):
        shutil.copy2(live, live + ".bak_round_maker")
    shutil.copy2(staged, live)
    p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "gsc_bundle.py"), "install"],
                       capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        return False, "gsc_bundle install failed: " + ((p.stdout or "") + (p.stderr or ""))[-400:]
    log("Installed Round Maker live into " + live + " and rebuilt BO7 bundles.")
    return True, "Installed Round Maker live into " + live


# ------------------------------------------------------------------------------------------------ CLI
def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    data = load()
    cmd = argv[0]
    if cmd == "install":
        ok, msg = install_bo7()
        print(msg)
        return 0 if ok else 1

    def opt(name, d):
        return _int(argv[argv.index(name) + 1], d) if name in argv and argv.index(name) + 1 < len(argv) else d
    if cmd == "list":
        for k, t in map_choices(data):
            s = settings_for(data, k)
            own = k == "*" or (k in data.get("maps", {}) and not data["maps"][k].get("use_all"))
            print("%-26s %-30s %-5s preset %-12s r1 %s r10 %s r20 %s" % (k, t[:30], "own" if own else "all", s.get("preset"),
                                                                       count_at(s, 1), count_at(s, 10), count_at(s, 20)))
        return 0
    if cmd == "show" and len(argv) >= 2:
        print(json.dumps(settings_for(data, argv[1]), indent=2))
        return 0
    if cmd == "preview" and len(argv) >= 2:
        print(preview_text(data, argv[1], opt("--rounds", 30), opt("--players", 1)))
        return 0
    if cmd == "preset" and len(argv) >= 3:
        key, name = argv[1], argv[2]
        if key == "*":
            data["all"] = apply_preset(data["all"], name)
        else:
            data.setdefault("maps", {})[key] = apply_preset(settings_for(data, key), name)
        save(data)
        print("preset %s on %s saved" % (name, key))
        return 0
    if cmd == "check":
        bad = 0
        for lv, w, t in validate(data):
            print("%-5s %s: %s" % (lv.upper(), w, t))
            bad += lv == "error"
        return 1 if bad else 0
    if cmd == "build":
        r = build(full="--quick" not in argv)
        print("RESULT", "OK" if r["ok"] else "FAILED", r["stage"])
        return 0 if r["ok"] else 1
    if cmd == "bo3":
        bo3_export(data)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
