r"""Blackwing Mystery Box Maker - data, checks and SAVE & BUILD (12-01, claude-box-maker). The window is tools\box_maker.pyw.

What the owner edits: data\box_lists.json, one Mystery Box list per map:
    {"version": 1, "kronos_stock_mode": null | 0 | 1 | 2,
     "maps": {"all":      {"own": true, "keep_bo7_pct": 40, "remove_bo7": false, "use_all": false, "guns": [...]},
              "mustafar": {"own": true, "keep_bo7_pct": 40, "remove_bo7": false, "use_all": true,  "guns": [...]}, ...}}
    gun = {"key": "<our gun key in data\weapons_map.json>", "weight": 1..1000 (0 = taken out), "ww": true/false}
       or {"bo7": "<BO7 stem, e.g. sat_ar_hawk>", "weight": .., "ww": ..}   (a BO7 gun with its own name)
  own false (or no entry) = the map uses the All maps list.  use_all = the All maps guns are in this map's box too (its
  own rows win; weight 0 takes an All maps gun out on this map).  keep_bo7_pct = share of spins where BO7's own box gun
  stays; remove_bo7 = 0 % (only our list).  kronos_stock_mode = Kronos' BO6 box switch (kronos\bo6boxcfg\settings.json:
  0 = BO6 + BO7 guns 50/50, 1 = BO7 only, 2 = BO6 only; null = leave it).

How the game uses it: tools\bo3_weapons_to_bo7.py writes the rows of gsc_rows() into zm_blackwing_weapons.gsc
(bw_wp_boxl_rows); the template's bw_wp_boxl_* functions swap every box gun for a weighted draw from the map's list
(magicbox_purchase callback). No box_lists.json = no rows = the box works exactly as before.

    py -3.12 box_maker_core.py check                     checks of data\box_lists.json (or the suggested lists)
    py -3.12 box_maker_core.py build [--lists f.json]    stage + every check into D:\zm_bo7_staging\box_maker (no game change)
    py -3.12 box_maker_core.py build --install           the same, then (all green, BO7 closed) back up, save, install
    py -3.12 box_maker_core.py bo3 [--lists f.json]      BO3 output: zm_<map>_weapons.csv + weights per map (staging only)
    py -3.12 box_maker_core.py rows                      print the GSC rows
The last line of build / bo3 is "RESULT <json>".
Env (tests): BW_BOXMAKER_WORKBENCH, BW_BOXMAKER_KRONOS, BW_BOXMAKER_STAGE, BW_BOXMAKER_BACKUP, BW_BOXMAKER_NO_POOL=1,
BW_BOXMAKER_NO_BUNDLE=1, BW_BO3_EXPORT_OUT.
"""
import copy
import csv
import datetime
import io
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
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import bw_paths
    WORKBENCH = bw_paths.workbench()
    KRONOS = bw_paths.kronos()
    ACTS = bw_paths.acts()
    STAGING_ROOT = bw_paths.staging()
except Exception:  # noqa: BLE001  (bw_paths missing / not set up: the repo layout)
    bw_paths = None
    WORKBENCH = os.path.dirname(HERE)
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cod25", "kronos")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
    STAGING_ROOT = r"D:\zm_bo7_staging"
WORKBENCH = os.environ.get("BW_BOXMAKER_WORKBENCH") or WORKBENCH
KRONOS = os.environ.get("BW_BOXMAKER_KRONOS") or KRONOS
STAGE = os.environ.get("BW_BOXMAKER_STAGE") or os.path.join(STAGING_ROOT or r"D:\zm_bo7_staging", "box_maker")

LISTS_JSON = os.path.join(WORKBENCH, "data", "box_lists.json")
WEAPONS_JSON = os.path.join(WORKBENCH, "data", "weapons_map.json")
BOX_WW_JSON = os.path.join(WORKBENCH, "data", "box_wonder_weapons.json")
BO3_MAP_JSON = os.path.join(WORKBENCH, "data", "bo3_export", "weapon_map.json")   # claude-bo3-hud-snd-wpn's mapping
MOD = os.path.join(KRONOS, "mods", "blackwing_menu")
GSC_NAME = "zm_blackwing_weapons.gsc"
STOCK_CFG = os.path.join(KRONOS, "bo6boxcfg", "settings.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK_OWNER = "box_maker"

# ------------------------------------------------------------------------------------------------ maps
# (id, title, scope, match texts). scope our = part of OUR map key in game (bw_wp_map_now: start room / import pack /
# Map Maker key / bw_<map>_play), stock = part of the BO7 map name (level.script) when no map of ours runs, all = default.
MAPS = [
    ("all", "All maps (default)", "all", ["all"]),
    ("mustafar", "Mustafar", "our", ["mustafar", "swbf_mus1"]),
    ("blackwing", "Blackwing Station", "our", ["blackwing"]),
    ("harvest", "Harvest Feast (Thanksgiving)", "our", ["harvest"]),
    ("giant", "The Giant", "our", ["giant"]),
    ("kino", "Kino der Toten", "our", ["kino"]),
    ("origins", "Origins", "our", ["origins"]),
    ("naboo", "Naboo", "our", ["naboo"]),
    ("tantive", "Tantive IV", "our", ["tantive", "swbf_tan1"]),
    ("zm_sat_firefly", "BO7: Ashes of the Damned", "stock", ["zm_sat_firefly"]),
    ("zm_sat_ruby", "BO7: Astra Malorum", "stock", ["zm_sat_ruby"]),
    ("zm_sat_hornet", "BO7: Kowakujo", "stock", ["zm_sat_hornet"]),
    ("zm_sat_locust", "BO7: Totenreich", "stock", ["zm_sat_locust"]),
    ("zm_sat_mantis", "BO7: Paradox Junction", "stock", ["zm_sat_mantis"]),
    ("zm_sat_scarab", "BO7: Rex Infernus", "stock", ["zm_sat_scarab"]),
    ("zm_sat_ztron4", "BO7: Dead Ops (ztron4)", "stock", ["zm_sat_ztron4"]),
]
MAP_IDS = [m[0] for m in MAPS]
MAP_TITLE = {m[0]: m[1] for m in MAPS}
MAP_SCOPE = {m[0]: m[2] for m in MAPS}
MAP_MATCH = {m[0]: m[3] for m in MAPS}
STAR_WARS_MAPS = ("mustafar", "blackwing", "naboo", "tantive")
NO_STAR_WARS = ("harvest",)          # owner 11-08: zm_harvest_feast has zero Star Wars assets (guns included)
STOCK_MODES = {None: "leave Kronos' setting", 0: "BO6 + BO7 guns (50/50)", 1: "BO7 guns only", 2: "BO6 guns only"}

CLASS_WORDS = {"ar": "Assault rifle", "sm": "SMG", "sh": "Shotgun", "lm": "LMG", "sn": "Sniper", "pi": "Pistol",
               "la": "Launcher", "dm": "Marksman", "sl": "Special", "me": "Melee", "ww": "Wonder weapon", "": "?"}
GROUP_WORDS = {"sw": "Star Wars", "ww": "Wonder weapon", "hol": "Holiday", "cl1": "Classic rifle/LMG/sniper",
               "cl2": "Classic SMG/shotgun/pistol", "saber": "Lightsaber", "bo7": "BO7 gun"}
BO3_CLASS = {"ar": "rifle", "sm": "smg", "sh": "spread", "lm": "mg", "sn": "sniper", "pi": "pistol", "la": "launcher",
             "dm": "rifle", "sl": "launcher", "me": "melee", "ww": "special"}
BO3_HEADER = ["weapon_name", "upgrade_name", "hint", "cost", "weaponVO", "weaponVOresp", "ammo_cost", "create_vox",
              "obsolete_false", "in_box", "upgrade_in_box", "is_limited", "limit", "upgrade_limit", "obsolete2_false",
              "wallbuy_autospawn", "class", "is_aat_exempt", "is_wonder_weapon", "force_attachments"]


def _gen():
    import bo3_weapons_to_bo7 as W
    return W


def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def clean_id(s):
    return re.sub(r"[^a-z0-9_]", "", str(s or "").lower())


# ------------------------------------------------------------------------------------------------ gun catalogue
def weapons_data(path=None):
    """weapons_map.json with the BO6 wonder weapons merged the way the generator merges them (in memory)"""
    d = load_json(path or WEAPONS_JSON, None)
    if not isinstance(d, dict) or "guns" not in d:
        raise SystemExit("cannot read %s" % (path or WEAPONS_JSON))
    d = copy.deepcopy(d)
    try:
        _gen().merge_box_ww(d)
    except Exception:  # noqa: BLE001
        pass
    return d


def verified_names():
    """(proven, known): BO7 names our scripts already gave (proven) / names in the generator's BO7 table (known)"""
    W = _gen()
    proven, known = set(), set()
    for s, v in W.BO7.items():
        known.add(s)
        if v[3]:
            proven.add(s)
    bw = load_json(BOX_WW_JSON, {}) or {}
    for w in (bw.get("weapons") or {}).values():
        for n in w.get("verified", []):
            n = clean_id(str(n).split(" ")[0])
            if n:
                proven.add(n)
                known.add(n)
    for s in list(proven):
        if s.endswith("_mp") or s.endswith("_zm"):
            proven.add(s[:-3])
    return proven, known


def _stem_state(stem, proven, known):
    s = clean_id(stem)
    if s in proven or s + "_mp" in proven:
        return "verified"
    if s in known:
        return "known"
    return "unverified"


def map_only(stem):
    """the one BO7 map a stem loads on, or None"""
    W = _gen()
    try:
        import weapon_build
        return weapon_build.MAP_ONLY.get(W.short(stem))
    except Exception:  # noqa: BLE001
        return {"sat_ww_firefly": "zm_sat_firefly", "sat_ww_hornet": "zm_sat_hornet", "sat_ww_locust": "zm_sat_locust",
                "sat_ww_mantis": "zm_sat_mantis", "sat_ww_ruby": "zm_sat_ruby", "sat_ww_scarab": "zm_sat_scarab"}.get(W.short(stem))


def is_star_wars(g):
    if "star_wars" in g:
        return bool(g["star_wars"])
    if str(g.get("source", "")).startswith("data/box_wonder"):
        return False
    if g.get("group") in ("sw", "saber"):
        return True
    return g.get("group") == "ww" and g.get("map") == "all"


def catalog(data=None):
    """every gun the box can give: {id: info}. id = our gun key, or 'bo7:<stem>' for a BO7 gun with its own name."""
    data = data or weapons_data()
    proven, known = verified_names()
    W = _gen()
    out = {}
    for g in data["guns"]:
        if "gsc_index" not in g or g.get("status") != "mapped":
            continue
        stems = [clean_id(s) for s in g.get("bo7_stems") or [] if clean_id(s)]
        states = [_stem_state(s, proven, known) for s in stems]
        first_ok = next((s for s, st in zip(stems, states) if st == "verified" and not map_only(s)), None) or             next((s for s, st in zip(stems, states) if st == "verified"), None)
        if states and states[0] == "verified":
            ver, note = "verified", "BO7 gun %s" % stems[0]
        elif first_ok:
            ver, note = "fallback", "first name %s not verified; falls back to %s" % (stems[0], first_ok)
        elif "known" in states:
            ver, note = "known", "BO7 name %s known but never given by our scripts" % stems[states.index("known")]
        else:
            ver, note = "unverified", "no verified BO7 name (%s)" % ", ".join(stems[:3])
        cls = g.get("bo7_class") or (W.BO7.get(stems[0], ("", ""))[1] if stems else "")
        out[g["key"]] = {"id": g["key"], "kind": "ours", "key": g["key"], "name": g.get("our_name") or g["key"],
                         "cls": cls, "cls_word": CLASS_WORDS.get(cls, cls or "?"), "group": g.get("group", ""),
                         "group_word": GROUP_WORDS.get(g.get("group", ""), g.get("group", "")),
                         "bo7_name": g.get("bo7_name", ""), "stems": stems, "verified": ver, "note": note,
                         "star_wars": is_star_wars(g), "rarity": int(g.get("rarity", 0) or 0),
                         "map_only": map_only(stems[0]) if stems else None, "box_sw": int(g.get("box_sw", 0) or 0),
                         "box_hv": int(g.get("box_hv", 0) or 0), "bo3_id": g.get("bo3_id", ""),
                         "is_ww": g.get("group") == "ww"}
    seen = set()
    for s, v in sorted(W.BO7.items()):
        if v[1] == "me" or "unverified name" in v[0]:
            continue
        base = s[:-3] if s.endswith("_mp") or s.endswith("_zm") else s
        if base in seen:
            continue
        if base != s and base in W.BO7:
            continue
        seen.add(base)
        st = _stem_state(s, proven, known)
        out["bo7:" + s] = {"id": "bo7:" + s, "kind": "bo7", "stem": s, "name": v[0], "cls": v[1],
                           "cls_word": CLASS_WORDS.get(v[1], v[1]), "group": "bo7", "group_word": "BO7 gun (own name)",
                           "bo7_name": v[0], "stems": [s], "verified": "verified" if st == "verified" else "known",
                           "note": "BO7's own %s (%s)" % (v[0], s) + ("" if st == "verified" else ", never given by our scripts yet"),
                           "star_wars": False, "rarity": 5 if v[1] == "ww" else 1, "map_only": map_only(s),
                           "box_sw": 0, "box_hv": 0, "bo3_id": "", "is_ww": v[1] == "ww"}
    return out


def entry_id(e):
    if e.get("bo7"):
        return "bo7:" + clean_id(e["bo7"])
    return clean_id(e.get("key"))


def make_entry(gid, weight, ww):
    w = max(0, min(1000, int(weight)))
    if gid.startswith("bo7:"):
        return {"bo7": gid[4:], "weight": w, "ww": bool(ww)}
    return {"key": gid, "weight": w, "ww": bool(ww)}


# ------------------------------------------------------------------------------------------------ lists
def empty_map(own=True, use_all=False):
    return {"own": own, "keep_bo7_pct": 40, "remove_bo7": False, "use_all": use_all, "guns": []}


def default_lists(cat=None):
    """suggested lists: All maps = the Star Wars theme box weights (box_sw), Harvest = the Harvest weights (box_hv, no Star
    Wars), every map with a BO6 wonder weapon row (data/box_wonder_weapons.json) = All maps + its wonder weapons at the
    same chance the old roll had. Nothing is written."""
    cat = cat or catalog()
    lists = {"version": 1, "kronos_stock_mode": None, "maps": {}}
    a = empty_map(True, False)
    for gid, g in cat.items():
        if g["kind"] == "ours" and g["box_sw"] > 0:
            a["guns"].append(make_entry(gid, g["box_sw"], g["is_ww"]))
    lists["maps"]["all"] = a
    total_all = sum(e["weight"] for e in a["guns"])
    h = empty_map(True, False)
    for gid, g in cat.items():
        if g["kind"] == "ours" and g["box_hv"] > 0 and not g["star_wars"]:
            h["guns"].append(make_entry(gid, g["box_hv"], g["is_ww"] or g["group"] == "ww"))
    lists["maps"]["harvest"] = h
    bw = load_json(BOX_WW_JSON, {}) or {}
    for row in bw.get("maps", []):
        if int(row.get("box", 1)) != 1:
            continue
        ww = [k for k in row.get("ww", []) if k in cat]
        p = max(0, min(500, int(row.get("chance_permille", 40)))) / 1000.0
        for m in row.get("match", []):
            mid = next((i for i in MAP_IDS if i != "all" and (clean_id(m) == i or clean_id(m) in MAP_MATCH[i])), None)
            if not mid or not ww:
                continue
            ml = lists["maps"].setdefault(mid, empty_map(True, mid != "harvest"))
            base = sum(e["weight"] for e in ml["guns"]) + (total_all if ml["use_all"] else 0)
            each = max(1, int(round(base * p / (1 - p) / len(ww)))) if p < 1 else 50
            have = {entry_id(e) for e in ml["guns"]}
            for k in ww:
                if k not in have:
                    ml["guns"].append(make_entry(k, each, True))
    return lists


def normalize(lists):
    """a clean copy: known map ids, entries with id / weight / ww, no duplicates (the last one wins)"""
    out = {"version": 1, "kronos_stock_mode": None, "maps": {}}
    m = (lists or {}).get("kronos_stock_mode")
    out["kronos_stock_mode"] = int(m) if m in (0, 1, 2, "0", "1", "2") else None
    for mid, ml in ((lists or {}).get("maps") or {}).items():
        mid = clean_id(mid)
        if mid not in MAP_TITLE or not isinstance(ml, dict):
            continue
        n = {"own": bool(ml.get("own", True)), "keep_bo7_pct": max(0, min(100, int(ml.get("keep_bo7_pct", 40) or 0))),
             "remove_bo7": bool(ml.get("remove_bo7", False)), "use_all": bool(ml.get("use_all", False)) and mid != "all",
             "guns": []}
        if mid == "all":
            n["use_all"] = False
        pos = {}
        for e in ml.get("guns") or []:
            gid = entry_id(e)
            if not gid or gid == "bo7:":
                continue
            ne = make_entry(gid, e.get("weight", 1) if e.get("weight") is not None else 1, e.get("ww", False))
            if gid in pos:
                n["guns"][pos[gid]] = ne
            else:
                pos[gid] = len(n["guns"])
                n["guns"].append(ne)
        out["maps"][mid] = n
    return out


def load_lists(path=None, default_if_missing=True):
    """data/box_lists.json, or the suggested lists when it does not exist (default_if_missing) / None"""
    d = load_json(path or LISTS_JSON, None)
    if d is None:
        return default_lists() if default_if_missing else None
    return normalize(d)


def save_lists(lists, path=None):
    p = path or LISTS_JSON
    os.makedirs(os.path.dirname(p), exist_ok=True)
    n = normalize(lists)
    n["note"] = ("Mystery Box lists per map (tools/box_maker.pyw). Read by tools/bo3_weapons_to_bo7.py -> zm_blackwing_weapons.gsc "
                 "bw_wp_boxl_rows. own false = the map uses the All maps list; use_all = All maps guns too; weight 0 = taken "
                 "out; keep_bo7_pct = share of spins BO7's own gun stays (remove_bo7 = 0).")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(n, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)
    return p


def active_list_id(lists, mid):
    """which list the game uses on map mid: mid itself (own list), else 'all' (when it has guns), else None"""
    maps = lists.get("maps", {})
    a = maps.get("all")
    all_ok = bool(a and a.get("own", True) and any(e["weight"] > 0 for e in a["guns"]))
    ml = maps.get(mid)
    if ml and ml.get("own") and (any(e["weight"] > 0 for e in ml["guns"]) or (ml.get("use_all") and all_ok and mid != "all")):
        return mid
    return "all" if all_ok else None


def effective(lists, mid):
    """[(gun id, weight, ww, source)] the box draws from on map mid (weight > 0 only); source = list id"""
    lid = active_list_id(lists, mid)
    if not lid:
        return []
    maps = lists["maps"]
    ml = maps[lid]
    out, seen = [], set()
    for e in ml["guns"]:
        gid = entry_id(e)
        seen.add(gid)
        if e["weight"] > 0:
            out.append((gid, e["weight"], bool(e["ww"]), lid))
    if lid != "all" and ml.get("use_all") and "all" in maps and maps["all"].get("own", True):
        for e in maps["all"]["guns"]:
            gid = entry_id(e)
            if gid not in seen and e["weight"] > 0:
                out.append((gid, e["weight"], bool(e["ww"]), "all"))
    return out


def keep_share(lists, mid):
    lid = active_list_id(lists, mid)
    if not lid:
        return 100
    ml = lists["maps"][lid]
    return 0 if ml.get("remove_bo7") else int(ml.get("keep_bo7_pct", 40))


def chances(lists, mid):
    """{gun id: % chance per box spin} on map mid, plus '_bo7' (BO7's own gun) and '_ww' (any wonder weapon of ours)"""
    eff = effective(lists, mid)
    keep = keep_share(lists, mid) / 100.0
    tot = sum(w for _g, w, _ww, _s in eff)
    out = {"_bo7": round(keep * 100.0 if tot else 100.0, 2), "_ww": 0.0}
    for gid, w, ww, _s in eff:
        p = (1 - keep) * w / tot * 100.0 if tot else 0.0
        out[gid] = round(p, 3)
        if ww:
            out["_ww"] += p
    out["_ww"] = round(out["_ww"], 2)
    return out


def gsc_rows(lists):
    """rows for bw_wp_boxl_rows(): L|list|match|scope|keep per 1000|all 1/0, E|list|gun key|weight|ww, B|list|stem|weight|ww"""
    lists = normalize(lists)
    rows = []
    maps = lists["maps"]
    order = [m for m in MAP_IDS if m in maps]
    for mid in order:
        ml = maps[mid]
        if active_list_id(lists, mid) != mid:
            continue
        keep = 0 if ml.get("remove_bo7") else int(ml.get("keep_bo7_pct", 40)) * 10
        for m in MAP_MATCH[mid]:
            rows.append("L|%s|%s|%s|%d|%d" % (mid, clean_id(m), MAP_SCOPE[mid], keep, 1 if ml.get("use_all") else 0))
    for mid in order:
        ml = maps[mid]
        if not ml.get("own"):
            continue
        for e in ml["guns"]:
            gid = entry_id(e)
            if gid.startswith("bo7:"):
                rows.append("B|%s|%s|%d|%d" % (mid, gid[4:], e["weight"], 1 if e["ww"] else 0))
            else:
                rows.append("E|%s|%s|%d|%d" % (mid, gid, e["weight"], 1 if e["ww"] else 0))
    return rows


# ------------------------------------------------------------------------------------------------ checks
def check(lists, cat=None, data=None):
    """[(level, map id, text)] level ERROR (stops a build) / WARN / NOTE"""
    cat = cat or catalog(data)
    lists = normalize(lists)
    out = []
    maps = lists["maps"]
    if not any(ml.get("own") and ml["guns"] for ml in maps.values()):
        out.append(("NOTE", "all", "no map has a list: the Mystery Box stays as before (BO7's own guns)"))
    for mid in [m for m in MAP_IDS if m in maps]:
        ml = maps[mid]
        if not ml.get("own") and mid != "all":
            continue
        t = MAP_TITLE[mid]
        if mid == "all" and not ml.get("own"):
            continue
        eff = effective(lists, mid) if active_list_id(lists, mid) == mid else [
            (entry_id(e), e["weight"], e["ww"], mid) for e in ml["guns"] if e["weight"] > 0]
        if not eff:
            if ml.get("remove_bo7"):
                out.append(("WARN", mid, "%s: 'remove BO7 guns' is on but the list has no gun with a weight: the box keeps BO7's guns" % t))
            elif ml["guns"]:
                out.append(("NOTE", mid, "%s: every gun has weight 0" % t))
            continue
        for e in ml["guns"]:
            gid = entry_id(e)
            g = cat.get(gid)
            if g is None:
                if gid.startswith("bo7:"):
                    out.append(("WARN", mid, "%s: %s is not a BO7 name we know: the game skips it when the map cannot build it" % (t, gid[4:])))
                else:
                    out.append(("ERROR", mid, "%s: unknown gun '%s' (not in data\\weapons_map.json with a give row)" % (t, gid)))
                continue
            if not 0 <= e["weight"] <= 1000:
                out.append(("ERROR", mid, "%s: %s weight %d (0..1000)" % (t, g["name"], e["weight"])))
            if mid in NO_STAR_WARS and g["star_wars"] and e["weight"] > 0:
                out.append(("ERROR", mid, "%s: %s is a Star Wars gun - the Harvest map has no Star Wars (owner 11-08)" % (t, g["name"])))
            if e["weight"] <= 0:
                continue
            if g["verified"] == "unverified":
                out.append(("WARN", mid, "%s: %s - %s (the box keeps BO7's gun when the map cannot build it)" % (t, g["name"], g["note"])))
            elif g["verified"] == "fallback":
                out.append(("WARN", mid, "%s: %s - %s" % (t, g["name"], g["note"])))
            elif g["verified"] == "known":
                out.append(("NOTE", mid, "%s: %s - %s" % (t, g["name"], g["note"])))
            mo = g.get("map_only")
            if mo and (MAP_SCOPE[mid] != "stock" or mid != mo):
                rest = [s for s in g["stems"][1:] if not map_only(s)]
                out.append(("WARN", mid, "%s: %s is a %s-only BO7 gun; elsewhere %s" % (
                    t, g["name"], mo, ("it falls back to " + rest[0]) if rest else "the draw is skipped")))
            if g["is_ww"] and not e["ww"]:
                out.append(("NOTE", mid, "%s: %s is a wonder weapon but not flagged 'wonder weapon' (two players could hold it)" % (t, g["name"])))
        if mid in NO_STAR_WARS and ml.get("use_all") and "all" in maps:
            sw = [cat[entry_id(e)]["name"] for e in maps["all"]["guns"] if entry_id(e) in cat and cat[entry_id(e)]["star_wars"]
                  and e["weight"] > 0 and entry_id(e) not in {entry_id(x) for x in ml["guns"]}]
            if sw:
                out.append(("ERROR", mid, "%s uses the All maps guns, which brings Star Wars guns in: %s" % (t, ", ".join(sw[:6]))))
        ch = chances(lists, mid) if active_list_id(lists, mid) == mid else None
        if ch and ch["_ww"] > 15:
            out.append(("WARN", mid, "%s: wonder weapons come out on %.1f %% of spins (BO3 is about 3-4 %%)" % (t, ch["_ww"])))
    m = lists.get("kronos_stock_mode")
    if m is not None and m not in (0, 1, 2):
        out.append(("ERROR", "all", "Kronos stock box mode must be 0, 1 or 2"))
    return out


# ------------------------------------------------------------------------------------------------ build
RESULT = {}


def _reset():
    RESULT.clear()
    RESULT.update({"ok": False, "steps": [], "errors": [], "warnings": [], "changed": [], "backup": None, "stage": None})


def say(msg, log=None):
    (log or print)(msg)


def step(name, ok, detail="", log=None):
    RESULT["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
    if not ok:
        RESULT["errors"].append("%s: %s" % (name, detail))
    say("%s %s%s" % ("OK  " if ok else "FAIL", name, (" - " + detail) if detail else ""), log)


def run(cmd, cwd=None, timeout=900, env=None):
    p = _acts_run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=NOWIN, env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def bo7_running():
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, creationflags=NOWIN,
                             timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in out.splitlines():
        name = line.split(",")[0].strip('"').lower()
        if name.startswith("cod25") or name in ("cod.exe", "cod24.exe", "cod26.exe"):
            found.append(name)
    return sorted(set(found))


def generate(lists, out_dir, data=None, gt_parts=None):
    """the generator's own writers with these lists (+ the Gun Tool / Economy / Workbench data in gt_parts; missing parts
    = their saved files) -> <out_dir>\\staged\\weapons\\{scripts,lua}. Returns the GSC path."""
    W = _gen()
    d = copy.deepcopy(data) if data is not None else load_json(WEAPONS_JSON)
    old_here, old_lists, old_gt = W.HERE, W.BOX_LISTS_DATA, getattr(W, "GT_DATA", None)
    try:
        W.HERE = out_dir
        W.BOX_LISTS_DATA = normalize(lists)
        W.GT_DATA = gt_parts
        W.stage(d)
    finally:
        W.HERE, W.BOX_LISTS_DATA, W.GT_DATA = old_here, old_lists, old_gt
    return os.path.join(out_dir, "staged", "weapons", "scripts", GSC_NAME)


def compile_check(gsc, work, log=None):
    """acts gscc -g bo7 -p pc + gscd -a: (ok, detail, GetZero count)"""
    if not ACTS or not os.path.isfile(ACTS):
        return None, "acts.exe not found - GSC not compiled on this PC", None
    base = os.path.join(work, "zm_blackwing_weapons")
    os.makedirs(work, exist_ok=True)
    code, txt = run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, gsc], cwd=os.path.dirname(ACTS))
    if code != 0 or not os.path.isfile(base + ".gscc"):
        return False, txt.strip()[-800:], None
    asm = base + "_asm"
    shutil.rmtree(asm, ignore_errors=True)
    run([ACTS, "-t", "gscd", "-a", "-o", asm, base + ".gscc"], cwd=os.path.dirname(ACTS))
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    if not files:
        return False, "gscd wrote nothing to read", None
    return zero == 0, "%d bytes compiled, GetZero = %d" % (os.path.getsize(base + ".gscc"), zero), zero


def pool_check(gsc, st, log=None):
    """bundle the mod's GSC sources with our new zm_blackwing_weapons.gsc in a sandbox copy (gsc_bundle stage), then
    gsc_pool_check --candidate <that blackwing_menu> -> (ok, detail)"""
    src = os.path.join(MOD, "gsc_src")
    if not os.path.isdir(src):
        return None, "no %s (pool check skipped)" % src
    sand = tempfile.mkdtemp(prefix="boxmaker_pool_")
    try:
        k = os.path.join(sand, "kronos")
        wb = os.path.join(sand, "wb")
        shutil.copytree(src, os.path.join(k, "mods", "blackwing_menu", "gsc_src"))
        if os.path.isdir(os.path.join(MOD, "scripts")):
            shutil.copytree(os.path.join(MOD, "scripts"), os.path.join(k, "mods", "blackwing_menu", "scripts"))
        shutil.copy2(gsc, os.path.join(k, "mods", "blackwing_menu", "gsc_src", GSC_NAME))
        for f in ("mods.json",):
            if os.path.isfile(os.path.join(KRONOS, f)):
                shutil.copy2(os.path.join(KRONOS, f), os.path.join(k, f))
        real_data = os.path.join(WORKBENCH, "data", "gsc_bundles")
        os.makedirs(os.path.join(wb, "data", "gsc_bundles"), exist_ok=True)
        for f in ("bundles.json", "state.json"):
            if os.path.isfile(os.path.join(real_data, f)):
                shutil.copy2(os.path.join(real_data, f), os.path.join(wb, "data", "gsc_bundles", f))
        env = dict(os.environ, BW_GSCBUNDLE_KRONOS=k, BW_GSCBUNDLE_WORKBENCH=wb)
        code, txt = run([sys.executable, "-I", os.path.join(HERE, "gsc_bundle.py"), "stage"], env=env, timeout=1800)
        staged = os.path.join(wb, "staged", "gsc_bundle", "scripts")
        if code != 0 or not os.path.isdir(staged):
            return False, "gsc_bundle stage failed: " + txt.strip()[-600:]
        cand = os.path.join(st, "pool_candidate", "blackwing_menu")
        shutil.rmtree(cand, ignore_errors=True)
        shutil.copytree(staged, os.path.join(cand, "scripts"))
        # cached bundles keep their old .gscc time: make every cache newer than its .gsc so the size is read, not guessed
        cdir = os.path.join(cand, "scripts", "compiled")
        if os.path.isdir(cdir):
            for f in os.listdir(cdir):
                os.utime(os.path.join(cdir, f), None)
        code, txt = run([sys.executable, "-I", os.path.join(HERE, "gsc_pool_check.py"), "--candidate", cand, "--json"],
                        timeout=900)
        try:
            r = json.loads(txt[txt.index("{"):])
        except ValueError:
            return False, "gsc_pool_check gave no JSON: " + txt.strip()[-400:]
        det = "%s: %s of %s bytes used, %s free, %d scripts placed of %d%s" % (
            r.get("status"), "{:,}".format(r.get("used", 0)), "{:,}".format(r.get("pool", 0)), "{:,}".format(r.get("free", 0)),
            r.get("placed", 0), r.get("scripts", 0), (", %d sizes estimated" % r["estimates"]) if r.get("estimates") else "")
        return (not r.get("refused")), det
    finally:
        shutil.rmtree(sand, ignore_errors=True)


def stage_build(lists, st=None, log=None, pool=True, gt_parts=None, extra_checks=None):
    """CHECK: checks + GSC into the stage folder + compile + pool. Fills RESULT; returns it."""
    _reset()
    st = st or STAGE
    RESULT["stage"] = st
    lists = normalize(lists)
    try:
        data = weapons_data()
        cat = catalog(data)
        say("1/4 checks", log)
        probs = check(lists, cat) + list(extra_checks or [])
        for lvl, _m, txt in probs:
            if lvl == "ERROR":
                RESULT["errors"].append(txt)
            elif lvl == "WARN":
                RESULT["warnings"].append(txt)
        n_err = len([p for p in probs if p[0] == "ERROR"])
        step("box list checks", n_err == 0, "%d problems, %d warnings" % (n_err, len(RESULT["warnings"])), log)
        say("2/4 writing the game files into " + st, log)
        os.makedirs(st, exist_ok=True)
        gen_dir = os.path.join(st, "gen")
        shutil.rmtree(gen_dir, ignore_errors=True)
        gsc = generate(lists, gen_dir, load_json(WEAPONS_JSON), gt_parts)
        shutil.copy2(gsc, os.path.join(st, GSC_NAME))
        with open(os.path.join(st, "box_lists.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(lists, fh, indent=1, ensure_ascii=False)
        rows = gsc_rows(lists)
        with open(gsc, encoding="utf-8") as fh:
            text = fh.read()
        got = re.findall(r'level\.bw_wp_bxl\[level\.bw_wp_bxl\.size\] = "([^"]*)";', text)
        step("GSC box rows", got == rows, "%d rows (%d lists)" % (len(got), len({r.split('|')[1] for r in rows if r.startswith('L|')})), log)
        try:
            import gun_tool_core
            grows = gun_tool_core.all_rows(gt_parts)
        except ImportError:
            grows = []
        ggot = re.findall(r'level\.bw_gt_rows\[level\.bw_gt_rows\.size\] = "([^"]*)";', text)
        step("GSC Gun Tool / Economy / Workbench rows", ggot == grows, "%d rows" % len(ggot), log)
        step("GSC box code present", "bw_wp_boxl_swap()" in text and "bw_wp_boxl_build();" in text,
             "template has the box list functions" if "bw_wp_boxl_swap()" in text else "template tools\\bo3_weapons_to_bo7_template.gsc is old", log)
        live = os.path.join(MOD, "gsc_src", GSC_NAME)
        RESULT["gsc"] = os.path.join(st, GSC_NAME)
        RESULT["gsc_changes"] = (not os.path.isfile(live)) or _read(live) != text
        lua_s = os.path.join(gen_dir, "staged", "weapons", "lua", "blackwing_weapons_post.lua")
        lua_l = os.path.join(MOD, "lua", "blackwing_weapons_post.lua")
        RESULT["lua_differs"] = os.path.isfile(lua_l) and _read(lua_l) != _read(lua_s)
        if RESULT["lua_differs"]:
            RESULT["warnings"].append("blackwing_weapons_post.lua differs from the installed one (weapons_map.json changed since "
                                      "the last Weapon Maker build); the Box Maker only installs the GSC")
        say("3/4 compile (acts gscc -g bo7 -p pc, no literal zero)", log)
        ok, det, _z = compile_check(gsc, os.path.join(st, "compiled"), log)
        if ok is None:
            RESULT["warnings"].append(det)
            say("SKIP " + det, log)
        else:
            step("GSC compiles, GetZero 0: " + GSC_NAME, ok, det, log)
        if pool and not os.environ.get("BW_BOXMAKER_NO_POOL") and ok:
            say("4/4 GSC byte pool (gsc_bundle stage in a sandbox + gsc_pool_check --candidate) - can take a few minutes", log)
            pok, pdet = pool_check(gsc, st, log)
            if pok is None:
                RESULT["warnings"].append(pdet)
                say("SKIP " + pdet, log)
            else:
                step("gsc_pool_check --candidate", pok, pdet, log)
        else:
            say("4/4 pool check skipped", log)
        RESULT["ok"] = not RESULT["errors"]
    except SystemExit as e:
        RESULT["errors"].append(str(e))
    except Exception as e:  # noqa: BLE001
        import traceback
        RESULT["errors"].append("%s: %s" % (type(e).__name__, e))
        say(traceback.format_exc(), log)
    RESULT["ok"] = not RESULT["errors"]
    say("ALL CHECKS PASSED (nothing in the game changed yet)" if RESULT["ok"] else "CHECKS FAILED - nothing was copied", log)
    return RESULT


import bw_put_in_game  # noqa: E402


def _not_in(text):
    for k in ("steps", "errors", "warnings", "changed"):
        RESULT.setdefault(k, [])
    step("put in the game", False, text)
    RESULT["ok"] = False
    return RESULT


@bw_put_in_game.guard("Box, economy and workbench", shape=lambda t: _not_in(t))
def install(lists, log=None, bundle=True, files=None):
    """after a green stage_build: BO7 closed -> backup, save data\\box_lists.json, copy the GSC into gsc_src + the
    workbench stage, Kronos stock mode, then gsc_bundle install. Returns RESULT."""
    if not RESULT.get("ok") or not RESULT.get("gsc"):
        RESULT["errors"].append("run the checks first (they must all pass)")
        return RESULT
    running = bo7_running()
    if running:
        step("BO7 is closed", False, "BO7 is running (%s): close it, then Save & Build again" % ", ".join(running), log)
        RESULT["ok"] = False
        return RESULT
    # files {path: object}: the data files to save (Gun Tool / Economy / Workbench / start room); lists = the box lists
    files = dict(files or {})
    if lists is not None:
        files[LISTS_JSON] = normalize(lists)
    lists = normalize(files.get(LISTS_JSON) or {"maps": {}})
    try:   # cooperative lock (docs\EDIT_LOCKS.md): another tool / AI editing the lists or the weapon GSC stops us
        import edit_lock
        for p in list(files) + [os.path.join(MOD, "gsc_src", GSC_NAME)]:
            info = edit_lock.who_has(p)
            if info and not info.get("stale") and info.get("owner") not in (LOCK_OWNER, "claude-box-maker"):
                step("edit lock", False, "%s is locked by %s until %s" % (os.path.basename(p), info.get("owner"), info.get("expires")), log)
                RESULT["ok"] = False
                return RESULT
    except ImportError:
        pass
    gsc_targets = [os.path.join(MOD, "gsc_src", GSC_NAME), os.path.join(WORKBENCH, "staged", "weapons", "scripts", GSC_NAME)]
    targets = list(files) + gsc_targets
    mode = lists.get("kronos_stock_mode") if LISTS_JSON in files else None
    if mode is not None:
        targets.append(STOCK_CFG)
    try:
        import bw_backup
        root = os.environ.get("BW_BOXMAKER_BACKUP")
        RESULT["backup"] = bw_backup.backup(targets, "box_maker", tool="box_maker", note="before Mystery Box Maker Save & Build",
                                            backup_root=root)
        say("backup: " + str(RESULT["backup"]), log)
    except Exception as e:  # noqa: BLE001
        step("backup", False, str(e), log)
        RESULT["ok"] = False
        return RESULT
    for fp, obj in files.items():
        if fp == LISTS_JSON:
            save_lists(obj)
        else:
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with open(fp + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
                json.dump(obj, fh, indent=1, ensure_ascii=False)
                fh.write("\n")
            os.replace(fp + ".tmp", fp)
        RESULT["changed"].append(fp)
    for dst in gsc_targets:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(RESULT["gsc"], dst)
        RESULT["changed"].append(dst)
    if mode is not None:
        cfg = load_json(STOCK_CFG, None) or {"dvars": {}, "values": {}, "version": 1}
        cfg.setdefault("values", {})["mode"] = int(mode)
        os.makedirs(os.path.dirname(STOCK_CFG), exist_ok=True)
        with open(STOCK_CFG, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=4, sort_keys=True)
        RESULT["changed"].append(STOCK_CFG)
        RESULT["warnings"].append("Kronos stock box mode %d saved; a zm_box_weapons dvar set in this game session still wins" % mode)
    step("saved + copied", True, "%d files (backup %s)" % (len(RESULT["changed"]), RESULT["backup"]), log)
    if bundle and not os.environ.get("BW_BOXMAKER_NO_BUNDLE"):
        say("gsc_bundle install (Kronos only loads the bundles) ...", log)
        code, txt = run([sys.executable, "-I", os.path.join(HERE, "gsc_bundle.py"), "install"], timeout=1800)
        tail = txt.strip().splitlines()[-1] if txt.strip() else ""
        step("gsc_bundle install", code == 0, tail[-300:], log)
    RESULT["ok"] = not RESULT["errors"]
    RESULT["applied"] = RESULT["ok"]
    return RESULT


# ------------------------------------------------------------------------------------------------ BO3 output
def bo3_names():
    """our gun id -> BO3 weapon name. data\\bo3_export\\weapon_map.json (claude-bo3-hud-snd-wpn) wins; else the gun's
    own bo3_id from weapons_map.json when it is a plain BO3 weapon name."""
    out = {}
    m = load_json(BO3_MAP_JSON, None)

    def take(k, v):
        if isinstance(v, str):
            n = v
        elif isinstance(v, dict):
            n = next((v[f] for f in ("bo3", "bo3_name", "bo3_weapon", "weapon_name", "bo3_id", "name") if isinstance(v.get(f), str)), None)
        else:
            n = None
        if k and n and re.fullmatch(r"[a-z0-9_]+", n):
            out[str(k)] = n
    if isinstance(m, dict):
        body = m.get("weapons") or m.get("guns") or m.get("map") or m
        if isinstance(body, dict):
            for k, v in body.items():
                take(k, v)
        elif isinstance(body, list):
            for v in body:
                if isinstance(v, dict):
                    take(v.get("key") or v.get("id"), v)
    elif isinstance(m, list):
        for v in m:
            if isinstance(v, dict):
                take(v.get("key") or v.get("id"), v)
    return out, m is not None


def bo3_export(lists, out=None, log=None):
    """BO3: per map with a list, <out>\\<map>\\zm_<map>_weapons.csv (in_box TRUE rows, wonder weapons limited to 1) +
    box_weights.json. Offline only: never written into the BO3 project."""
    _reset()
    lists = normalize(lists)
    cat = catalog()
    names, have_map = bo3_names()
    try:
        import bo3_target
        root = out or os.path.join(bo3_target.out_root(), "box")
    except Exception:  # noqa: BLE001
        root = out or os.path.join(os.environ.get("BW_BO3_EXPORT_OUT") or os.path.join(STAGING_ROOT, "bo3_export"), "box")
    if os.path.isdir(root):
        shutil.rmtree(root)
    os.makedirs(root)
    RESULT["stage"] = root
    if not have_map:
        RESULT["warnings"].append("data\\bo3_export\\weapon_map.json not there yet: BO3 names come from weapons_map.json bo3_id")
    for mid in [m for m in MAP_IDS if m in lists["maps"]]:
        if active_list_id(lists, mid) != mid:
            continue
        eff = effective(lists, mid)
        rows, weights, skipped = [], {}, []
        for gid, w, ww, _src in eff:
            g = cat.get(gid, {})
            n = names.get(gid)
            if not n and g.get("kind") == "ours" and re.fullmatch(r"[a-z0-9_]+", g.get("bo3_id") or ""):
                n = g["bo3_id"]
            if not n:
                skipped.append(g.get("name", gid))
                continue
            if n in weights:
                weights[n] += w
                continue
            weights[n] = w
            rows.append([n, n + "_upgraded", "", "950", "", "", "", "", "", "TRUE", "FALSE", "TRUE" if ww else "FALSE",
                         "1" if ww else "", "", "FALSE", "FALSE", BO3_CLASS.get(g.get("cls", ""), "rifle"),
                         "TRUE" if ww else "", "TRUE" if ww else "", ""])
        d = os.path.join(root, mid)
        os.makedirs(d)
        buf = io.StringIO()
        wr = csv.writer(buf, lineterminator="\r\n")
        wr.writerow(BO3_HEADER)
        wr.writerows(rows)
        name = "zm_%s_weapons.csv" % mid
        with open(os.path.join(d, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(buf.getvalue())
        with open(os.path.join(d, "box_weights.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"map": mid, "title": MAP_TITLE[mid], "weights": weights,
                       "keep_stock_pct": keep_share(lists, mid),
                       "note": "in_box rows for the map's weapon table; weights for a level.customRandomWeaponWeights "
                               "function (BO3 has no weight column). Offline: not linked or tested in BO3."}, fh, indent=1)
        if skipped:
            RESULT["warnings"].append("%s: no BO3 name for %s" % (MAP_TITLE[mid], ", ".join(skipped[:8])))
        RESULT["changed"].append(os.path.join(d, name))
        say("%s: %d box guns -> %s" % (MAP_TITLE[mid], len(rows), os.path.join(d, name)), log)
    RESULT["ok"] = True
    return RESULT


# ------------------------------------------------------------------------------------------------ CLI
def main(argv):
    # Help is deliberately handled before loading project lists or entering any build/install path.
    if any(arg in ("-h", "--help") for arg in argv):
        print(__doc__)
        return 0
    cmd = argv[1] if len(argv) > 1 else "check"
    lp = argv[argv.index("--lists") + 1] if "--lists" in argv else None
    lists = normalize(load_json(lp, None)) if lp else load_lists()
    if cmd == "rows":
        print("\n".join(gsc_rows(lists)))
        return 0
    if cmd == "check":
        probs = check(lists)
        for lvl, mid, txt in probs:
            print("%-5s %s" % (lvl, txt))
        print("%d errors, %d warnings" % (len([p for p in probs if p[0] == "ERROR"]), len([p for p in probs if p[0] == "WARN"])))
        return 1 if any(p[0] == "ERROR" for p in probs) else 0
    if cmd == "build":
        stage_build(lists, pool="--no-pool" not in argv)
        if "--install" in argv and RESULT.get("ok"):
            install(lists)
        print("RESULT " + json.dumps(RESULT, default=str))
        return 0 if RESULT.get("ok") else 1
    if cmd == "bo3":
        bo3_export(lists)
        print("RESULT " + json.dumps(RESULT, default=str))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
