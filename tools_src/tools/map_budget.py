r"""map_budget.py - Blackwing Map Budget (12-01): what each map already uses and how much can still be added.

One row per map (our imported maps, the Mustafar start room, the stock BO7 hosts):
  Scripts    Kronos 4 MB custom GSC region + 64 script slots, predicted by tools\gsc_pool_check.py for
             "always-loaded mods (menu etc.) + this map's pack". ONE MAP PACK AT A TIME (tools\map_pick.py install):
             the other maps' packs (blackwing_import_* / blackwing_startroom* / blackwing_lookalike_*) count as parked,
             this map's pack is split out of the bundle (map_import.bundle_pack_texts, default the parked v14 bundle)
             into a temp candidate mod named blackwing_import_pick, exactly like map_import.one_map_stage.
             Compiled sizes: gsc_pool_check (gscc / cache / data\gsc_pool_sizes.json by sha1), else the size db BY NAME
             (an earlier one-map compile of the same pack), else gsc_pool_check's 0.90 estimate (--compile measures).
  Entities   host base (owner measurements: Ashes ~552, Paradox ~456, Totenreich ~393; map_import.host_base /
             data\maps\host_measured.json when higher) + our machines / props / streamed tiles / look-alike pieces at the
             worst spot (tools\budget_heatmap.compute). Latest LIVE count ('map entities N' in
             kronos\geo_port_dbg\*.json) is shown too and wins when it is higher. Work cap 740, hard cap ~820.
  Look-alike pieces live / cap (the plan's slice, or 'props live X of cap Y' from game).
  Sounds     Kronos audio is ONE budget for the whole game (tools\sound_budget.py scan) - same on every map.
  BO3        for the maps that also exist in the owner's BO3 project (read only): unique #precache("material") names in
             scripts\zm + the map's own scripts + the menu mod vs BO3's 512, and alias rows per csv (sound_budget).

    py -3.12 map_budget.py --all [--json] [--compile] [--as-installed] [--bundle DIR]
    py -3.12 map_budget.py --map mustafar_full [--add <mod dir>]... [--park <mod name>]... [--add-pack <key>]...
    py -3.12 map_budget.py --list-extras        what the 'what if' box can tick (installed mods, staged mods, packs)

API: budget_all(opts) -> [row]; budget_map(map_id, opts, add=(), park=(), add_packs=()) -> row; format_table(rows)
Read only: never writes under kronos\mods (temp candidate folders only; --compile adds sizes to data\gsc_pool_sizes.json).
"""
import argparse
import contextlib
import glob
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import gsc_pool_check as GP  # noqa: E402

WORKBENCH = os.path.dirname(HERE)
MAPS_DIR = os.path.join(WORKBENCH, "data", "maps")
PARKED_BUNDLE = r"D:\zm_bo7_backups\parked_1201_bundle_v14_for_startroom\blackwing_import_maps_v14_test"
BO3_ROOT = os.path.expanduser(r"~\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak")
ONE_MOD = "blackwing_import_pick"                       # map_import.ONE_MOD
MAP_PACK_PREFIXES = ("blackwing_import_", "blackwing_startroom", "blackwing_lookalike_")

WORK_CAP, HARD_CAP, ZOMBIE_MARGIN = 740, 820, 40
SLOT_CAP = GP.SLOT_CAP
POOL = GP.POOL
BO3_MATERIAL_CAP = 512
BO3_MATERIAL_SAFE = 451                                 # memory 11-12: scripts held 451 and loaded, 499 did not
MEDIUM_FEATURE = 50 * 1024                              # one "medium feature" = ~50 KB compiled GSC + 1 slot
# owner-measured host entity bases (12-01); map_import.host_base / host_measured.json wins when higher
OWNER_BASE = {"zm_sat_firefly": 552, "zm_sat_mantis": 456, "zm_sat_locust": 393, "zm_sat_hornet": 455}
HOST_TITLES = {"zm_sat_firefly": "Ashes of the Damned", "zm_sat_ruby": "Astra Malorum", "zm_sat_hornet": "Kowakujo",
               "zm_sat_mantis": "Paradox Junction", "zm_sat_locust": "Totenreich"}

# id, title, project (data\maps), bundle pack key, own mods (besides the pack), live keys, older live keys, BO3 map
MAPS = [
    dict(id="mustafar_start", title="Mustafar start room", project="imp_mustafar_start_zm_sat_mantis", pack=None,
         mods=["blackwing_startroom", "blackwing_startroom_mode", "blackwing_lookalike_mustafar_start_zm_sat_mantis",
               "blackwing_lookalike_mustafar_start_zm_sat_locust"],
         live=["imp_startroom", "look_mustafar_start_zm_sat_mantis"], older=[], bo3="mustafar"),
    dict(id="mustafar_full", title="Mustafar (full)", project="imp_mustafar_m_lf_v2", pack="imp_mustafar_m_lf_v2",
         live=["imp_mustafar_m_lf_v2"], older=["imp_mustafar_m_lf", "imp_mustafar"], bo3="mustafar"),
    dict(id="blackwing", title="Blackwing Station", project="imp_blackwing_ashes_v2", pack="imp_blackwing_ashes_v2",
         live=["imp_blackwing_ashes_v2"], older=["imp_blackwing_lf"], bo3="blackwing"),
    dict(id="harvest", title="Harvest Feast", project="imp_harvest_lf_v2", pack="imp_harvest_lf_v2",
         live=["imp_harvest_lf_v2", "look_harvest_lf_v2"], older=["imp_harvest_lf", "look_harvest_lf"], bo3="harvest"),
    dict(id="harvest_castle", title="Harvest Castle (Survival)", project="imp_harvest_castle", pack="imp_harvest_castle",
         live=["imp_harvest_castle"], older=[], bo3="harvest"),
    dict(id="giant", title="The Giant (Kowakujo)", project="imp_giant_kowa_v2", pack="imp_giant_kowa_v2",
         live=["imp_giant_kowa_v2"], older=[]),
    dict(id="giant_ashes", title="The Giant (Ashes)", project="imp_giant_fb_lf", pack="imp_giant_fb_lf",
         live=["imp_giant_fb_lf", "look_giant_fb_lf"], older=[]),
    dict(id="giant_farm", title="The Giant (Farm, Survival)", project="imp_giant_farm", pack="imp_giant_farm",
         live=["imp_giant_farm"], older=[]),
    dict(id="kino", title="Kino der Toten", project="imp_kino_lf_v2", pack="imp_kino_lf_v2",
         live=["imp_kino_lf_v2"], older=["imp_kino_lf"]),
    dict(id="origins", title="Origins", project="imp_origins_lf_v2_split", pack="imp_origins_lf_v2_split",
         live=["imp_origins_lf_v2_split"], older=["imp_origins_lf"]),
    dict(id="naboo", title="Naboo Jedi Temple", project="imp_naboo_temple_v2", pack="imp_naboo_temple_v2",
         live=["imp_naboo_temple_v2"], older=["imp_naboo_temple"]),
    dict(id="tantive", title="Tantive IV", project="imp_tantive_lf_v2", pack="imp_tantive_lf_v2",
         live=["imp_tantive_lf_v2"], older=["imp_tantive_lf"]),
] + [dict(id="stock_" + h[7:], title="Stock " + t, project=None, pack=None, host=h, live=[], older=[])
     for h, t in HOST_TITLES.items()]
MAP_IDS = [m["id"] for m in MAPS]


def _kronos(opts):
    return (opts or {}).get("kronos") or GP.KRONOS


def _fmt(n):
    return "{:,}".format(int(n))


def _kb(n):
    return "%d KB" % round(n / 1024.0)


def _quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


# ------------------------------------------------------------------------------------------------ scripts (GSC pool)
def find_bundle(opts=None):
    b = (opts or {}).get("bundle")
    if b and os.path.isfile(os.path.join(b, "bundle.json")):
        return b
    if os.path.isfile(os.path.join(PARKED_BUNDLE, "bundle.json")):
        return PARKED_BUNDLE
    try:
        import map_pick
        bp, _live = map_pick.find_bundle(_kronos(opts))
        return os.path.dirname(bp) if bp else None
    except Exception:  # noqa: BLE001
        return None


_PACK_CACHE = {}


def pack_texts(bundle):
    """{key: one-map .gsc text} exactly as map_import.one_map_stage writes it (pack text + map_audio block)"""
    if bundle in _PACK_CACHE:
        return _PACK_CACHE[bundle]
    out = {}
    try:
        import map_import as MI
        texts, audio = MI.bundle_pack_texts(bundle)
    except Exception:  # noqa: BLE001
        texts, audio = {}, ""
    for k, t in texts.items():
        a = audio
        try:
            import map_audio
            a = _quiet(map_audio.gsc_block, [k]) or ""
        except Exception:  # noqa: BLE001
            pass
        out[k] = t + (("\n" + a) if a else "")
    _PACK_CACHE[bundle] = out
    return out


def db_by_name(fn):
    """largest compiled size the size db holds for this file name (an earlier one-map compile), or None"""
    hits = [int(v.get("bytes", 0)) for v in GP._db().values() if v.get("file") == fn]
    return max(hits) if hits else None


def stage_pack(key, text, work, name=ONE_MOD):
    """write a candidate one-map mod into work\\<name> (temp, never kronos). Returns (dir, how)."""
    d = os.path.join(work, name)
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
    fn = "zm_blackwing_import_%s.gsc" % key
    gp = os.path.join(d, "scripts", fn)
    data = text.encode("utf-8")
    with open(gp, "wb") as f:
        f.write(data)
    sha = hashlib.sha1(data).hexdigest()
    if sha in GP._db():
        return d, "measured"
    n = db_by_name(fn)
    if n:   # gsc_pool_check.compiled_size reads this sidecar (same as map_import's pack.json)
        with open(os.path.join(d, "pack.json"), "w", encoding="utf-8") as f:
            json.dump({"key": key, "source_sha1": sha, "compiled_bytes": n, "from": "size db by name"}, f)
        return d, "earlier compile"
    return d, "estimate"


def installed_mods(kronos):
    md = os.path.join(kronos, "mods")
    en = GP._mods_enabled(kronos)
    try:
        names = sorted((m for m in os.listdir(md) if os.path.isdir(os.path.join(md, m))), key=GP.ntfs_key)
    except OSError:
        names = []
    return [(m, en.get(m, True) is not False) for m in names]


def staged_mods():
    try:
        import bw_paths
        st = os.path.join(bw_paths.staging(), "mods")
    except Exception:  # noqa: BLE001
        st = r"D:\zm_bo7_staging\mods"
    try:
        return sorted(os.path.join(st, m) for m in os.listdir(st) if os.path.isdir(os.path.join(st, m, "scripts")))
    except OSError:
        return []


def _find_mod(name, kronos):
    p = os.path.join(kronos, "mods", name)
    if os.path.isdir(p):
        return p, True
    for s in staged_mods():
        if os.path.basename(s) == name:
            return s, False
    return None, False


def is_map_pack(name):
    return name.startswith(MAP_PACK_PREFIXES)


def scripts_for(m, opts=None, add=(), park=(), add_packs=()):
    """GSC pool + slots for map m (dict from MAPS) with what-if extras. Never raises; returns a dict."""
    opts = opts or {}
    kronos = _kronos(opts)
    work = tempfile.mkdtemp(prefix="bw_mapbudget_")
    try:
        own = list(m.get("mods") or [])
        cands, notes, hows = [], [], {}
        park = list(park)
        if not opts.get("as_installed"):
            park += [n for n, _on in installed_mods(kronos) if is_map_pack(n) and n not in own]
        for n in own:
            p, live = _find_mod(n, kronos)
            if p and not live:
                cands.append(p)
            elif not p:
                notes.append("%s not found (kronos\\mods or staging)" % n)
        bundle = find_bundle(opts)
        texts = pack_texts(bundle) if bundle else {}
        for i, k in enumerate(([m["pack"]] if m.get("pack") else []) + list(add_packs)):
            if k not in texts:
                notes.append("pack %s not in bundle %s" % (k, bundle))
                continue
            d, how = stage_pack(k, texts[k], work, ONE_MOD if i == 0 and m.get("pack") else "%s_%s" % (ONE_MOD, k))
            cands.append(d)
            hows[os.path.basename(d)] = how
        cands += [os.path.abspath(a) for a in add]
        r = GP.predict(kronos, cands, park, compile_missing=bool(opts.get("compile")))
        mine = set(own) | set(hows)
        map_bytes = sum(v["bytes"] for k, v in r["per_source"].items() if k in mine)
        map_slots = sum(v["scripts"] for k, v in r["per_source"].items() if k in mine)
        extra = set(os.path.basename(a) for a in add) | set(hows) - {ONE_MOD}
        return {"used": r["used"], "free": r["free"], "pool": POOL, "demand": r["demand"], "status": r["status"],
                "slots": r["placed"], "scripts": r["scripts"], "slot_cap": SLOT_CAP,
                "refused": ["%s\\%s" % (x["source"], x["file"]) for x in r["refused"]],
                "map_bytes": map_bytes, "map_slots": map_slots, "always_bytes": r["demand"] - map_bytes,
                "estimates": r["estimates"], "pack_size": hows.get(ONE_MOD), "parked": sorted(set(park)),
                "extras": sorted(extra), "notes": notes, "bundle": bundle,
                "per_source": {k: v["bytes"] for k, v in r["per_source"].items()}}
    except Exception as e:  # noqa: BLE001
        return {"error": "%s: %s" % (type(e).__name__, e), "used": 0, "free": POOL, "pool": POOL, "slots": 0,
                "slot_cap": SLOT_CAP, "refused": [], "status": "ERROR", "map_bytes": 0, "always_bytes": 0, "notes": []}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ entities
RE_ENTS = re.compile(r"map entities (\d+)")
RE_LOOK = re.compile(r"props live (\d+) of cap (\d+)")


def live_measurements(kronos):
    """{key: {"ents": max N, "look": (live, cap) max, "when": newest file time}} from kronos\\geo_port_dbg\\*.json"""
    out = {}
    for p in glob.glob(os.path.join(kronos, "geo_port_dbg", "*.json")):
        try:
            vals = json.load(open(p, encoding="utf-8")).get("values", {})
            mt = os.path.getmtime(p)
        except (OSError, ValueError, AttributeError):
            continue
        for k, v in vals.items():
            key = k.split(".", 1)[0]
            e = out.setdefault(key, {"ents": None, "look": None, "when": 0})
            s = str(v)
            for n in RE_ENTS.findall(s):
                e["ents"] = max(e["ents"] or 0, int(n))
                e["when"] = max(e["when"], mt)
            lk = RE_LOOK.search(s)
            if lk:
                a, b = int(lk.group(1)), int(lk.group(2))
                if e["look"] is None or a > e["look"][0]:
                    e["look"] = (a, b)
    return out


def host_base(host):
    try:
        import map_import as MI
        return int(_quiet(MI.host_base, {"bo7map": host, "budget": {"base": OWNER_BASE.get(host, 0)}}))
    except Exception:  # noqa: BLE001
        return OWNER_BASE.get(host, 0)


def _probe_base(host):
    """a host without an owner number: the probe base saved in a small start-room project for it"""
    for p in sorted(glob.glob(os.path.join(MAPS_DIR, "imp_*_start_%s.json" % host)), key=os.path.getsize):
        try:
            b = int((json.load(open(p, encoding="utf-8")).get("budget") or {}).get("base") or 0)
            if b:
                return b
        except (OSError, ValueError):
            continue
    return 0


def entities_for(m, live_db):
    out = {"work_cap": WORK_CAP, "hard_cap": HARD_CAP, "notes": []}
    host = m.get("host")
    est = None
    if m.get("project"):
        try:
            import budget_heatmap as BH
            r = _quiet(BH.compute, m["project"], 256.0)
            host = r["host"]
            base = max(host_base(host), r["fixed"]["host"])
            est = r["peak"] - r["fixed"]["host"] + base
            lives = sorted(c["live"] for c in r["cells"].values())
            typical = (lives[len(lives) // 2] - r["fixed"]["host"] + base) if lives else est
            over = sum(1 for v in lives if v - r["fixed"]["host"] + base > WORK_CAP)
            out.update(host=host, base=base, machines=r["fixed"]["machines"], props=r["fixed"]["props"],
                       tiles=r["total_tiles"], ours=est - base, estimate=est, typical=typical,
                       over_share=round(100.0 * over / len(lives)) if lives else 0)
            if r.get("lookalike"):
                out["look_plan"] = {"pieces": r["lookalike"].get("pieces"), "slice": r["lookalike"].get("slice")}
            out["notes"] += r.get("notes", [])[:2]
        except Exception as e:  # noqa: BLE001
            out["notes"].append("estimate failed: %s" % e)
    if est is None:
        base = host_base(host) if host else 0
        if host and not base:
            base = _probe_base(host)
        out.update(host=host, base=base, ours=0, estimate=base)
        est = base
    live, src = None, None
    for keys, tag in ((m.get("live") or [], ""), (m.get("older") or [], " (older build)")):
        got = [(live_db[k]["ents"], k) for k in keys if live_db.get(k, {}).get("ents")]
        if got:
            live, src = max(got)
            src += tag
            break
    look = None
    for k in (m.get("live") or []) + (m.get("older") or []):
        if live_db.get(k, {}).get("look"):
            look = live_db[k]["look"] + (k,)
            break
    out.update(live=live, live_from=src, look_live=look)
    out["used"] = max(est, live or 0)
    out["room"] = WORK_CAP - out["used"]
    return out


# ------------------------------------------------------------------------------------------------ sounds / BO3
_SOUND = {}


def sounds():
    if "r" not in _SOUND:
        try:
            import sound_budget as SB
            r = SB.scan(log=None)
            ok, crash = SB._limits()
            used = r["totals"].get("samples") or (ok - r.get("headroom_samples", 0))
            _SOUND["r"] = {"used": used, "limit": ok, "crash": crash, "verdict": r.get("verdict"),
                           "headroom_s": r.get("headroom_samples", 0) / 48000.0, "meter": r.get("meter")}
        except Exception as e:  # noqa: BLE001
            _SOUND["r"] = {"error": str(e)}
    return _SOUND["r"]


RE_PRECACHE = re.compile(r'#precache\(\s*"material"\s*,\s*"([^"]+)"')
BO3_MAP_DIRS = {"blackwing": [], "mustafar": ["map2"], "harvest": ["map3"]}


def bo3_for(which, root=None):
    root = root or BO3_ROOT
    if not which or not os.path.isdir(root):
        return None
    names = set()
    dirs = [os.path.join(root, "scripts", "zm"), os.path.join(root, "companion_mod", "zm_outbreak_menu", "scripts")]
    dirs += [os.path.join(root, d, "scripts") for d in BO3_MAP_DIRS.get(which, [])]
    for d in dirs:
        for dp, _dn, fs in os.walk(d):
            for f in fs:
                if f.endswith((".gsc", ".csc")):
                    try:
                        names.update(RE_PRECACHE.findall(open(os.path.join(dp, f), encoding="utf-8", errors="replace").read()))
                    except OSError:
                        pass
    out = {"materials": len(names), "cap": BO3_MATERIAL_CAP, "safe": BO3_MATERIAL_SAFE}
    try:
        import sound_budget as SB
        csvs = sorted(glob.glob(os.path.join(root, "sound", "aliases", "*.csv")))
        s = SB.bo3_alias_check(csvs)
        big = max(s["files"], key=lambda x: x["rows"]) if s["files"] else None
        out["alias"] = {"total": s["total"], "verdict": s["verdict"], "biggest": big and big["rows"],
                        "biggest_file": big and os.path.basename(big["file"]), "per_csv": SB.BO3_ROWS_PER_CSV}
    except Exception:  # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------------------------------------ one row
def level_of(row):
    s, e = row["scripts"], row["entities"]
    lv = "green"
    if s.get("refused") or s.get("status") == "ERROR":
        return "red"
    if e["used"] > WORK_CAP:
        return "red"
    if s["free"] < GP.HEADROOM_WARN or s["slots"] >= SLOT_CAP - 2 or e["used"] > WORK_CAP - ZOMBIE_MARGIN:
        lv = "yellow"
    b = row.get("bo3")
    if b and b["materials"] > BO3_MATERIAL_SAFE:
        lv = "red" if b["materials"] > BO3_MATERIAL_CAP else "yellow"
    return lv


def can_add(row):
    s, e = row["scripts"], row["entities"]
    free_slots = max(0, SLOT_CAP - s.get("slots", 0))
    feats = min(max(0, s["free"]) // MEDIUM_FEATURE, free_slots)
    props = max(0, WORK_CAP - ZOMBIE_MARGIN - e["used"])
    t = "You can still add: ~%s of scripts (~%d more medium features, %d script slots), ~%d more props" % (
        _kb(max(0, s["free"])), feats, free_slots, props)
    typ = e.get("typical")
    if e["used"] > WORK_CAP:
        t += " - the busiest spot is OVER the 740 work cap by %d (rooms there wait to stream in)" % (e["used"] - WORK_CAP)
        if typ is not None:
            t += "; a typical spot needs %d -> ~%d props there; %d%% of the map is over" % (
                typ, max(0, WORK_CAP - ZOMBIE_MARGIN - typ), e.get("over_share", 0))
    if s.get("refused"):
        t += " - %d script(s) would NOT load" % len(s["refused"])
    return t, feats, props


def budget_map(map_id, opts=None, add=(), park=(), add_packs=(), live_db=None):
    m = next(x for x in MAPS if x["id"] == map_id)
    kronos = _kronos(opts)
    live_db = live_measurements(kronos) if live_db is None else live_db
    row = {"id": m["id"], "title": m["title"], "pack": m.get("pack"), "project": m.get("project")}
    row["scripts"] = scripts_for(m, opts, add, park, add_packs)
    row["entities"] = entities_for(m, live_db)
    e = row["entities"]
    lp, ll = e.get("look_plan"), e.get("look_live")
    if lp or ll:
        cap = (ll[1] if ll else None) or (lp or {}).get("slice")
        used = ll[0] if ll else min((lp or {}).get("pieces") or 0, cap or 0)
        row["lookalike"] = {"used": used, "cap": cap, "plan_pieces": (lp or {}).get("pieces"), "measured": bool(ll)}
    row["sounds"] = sounds()
    row["bo3"] = bo3_for(m.get("bo3"), (opts or {}).get("bo3_root"))
    row["level"] = level_of(row)
    row["can_add"], row["features_left"], row["props_left"] = can_add(row)
    return row


def budget_all(opts=None, ids=None):
    live_db = live_measurements(_kronos(opts))
    return [budget_map(i, opts, live_db=live_db) for i in (ids or MAP_IDS)]


def format_table(rows):
    out = ["%-26s %-7s %-16s %12s %11s %6s %13s %5s %7s %-11s %s" % (
        "MAP", "LEVEL", "HOST", "SCRIPT USED", "FREE", "SLOTS", "ENTITIES", "ROOM", "TYPICAL", "LOOK-ALIKE",
        "BO3 MATERIALS")]
    for r in rows:
        s, e = r["scripts"], r["entities"]
        la = r.get("lookalike")
        b = r.get("bo3")
        ent = "%d/%d%s" % (e["used"], WORK_CAP, "*" if e.get("live") and e["live"] >= e["estimate"] else "")
        out.append("%-26s %-7s %-16s %12s %11s %3d/64 %13s %5d %7s %-11s %s" % (
            r["title"][:26], r["level"].upper(), HOST_TITLES.get(e.get("host"), e.get("host") or "-")[:16],
            _fmt(s["used"]), _fmt(s["free"]), s["slots"], ent, e["room"],
            e["typical"] if e.get("typical") is not None else "-",
            ("%s/%s" % (la["used"], la["cap"])) if la else "-",
            ("%d/512" % b["materials"]) if b else "-"))
    snd = rows[0]["sounds"] if rows else {}
    if snd and "error" not in snd:
        out.append("Sounds (one budget for the whole game): %s, %s of %s decoded samples (%.2f s mono headroom)" % (
            snd["verdict"], _fmt(snd["used"]), _fmt(snd["limit"]), snd["headroom_s"]))
    b = next((r["bo3"] for r in rows if r.get("bo3") and r["bo3"].get("alias")), None)
    if b:
        a = b["alias"]
        out.append("BO3 sound aliases: %s, %s rows; biggest csv %s = %s rows (limit ~%d a csv)" % (
            a["verdict"], _fmt(a["total"]), a["biggest_file"], _fmt(a["biggest"] or 0), a["per_csv"]))
    out.append("Scripts = always-loaded mods + this map's pack (other map packs parked: one map at a time). "
               "ENTITIES = busiest spot (* = live measurement), work cap 740, hard ~820. ROOM = 740 - used. "
               "TYPICAL = median spot.")
    for r in rows:
        if r["scripts"].get("refused") or r["scripts"].get("error"):
            out.append("  %s: %s" % (r["title"], r["scripts"].get("error") or ("NOT LOADED: " + ", ".join(r["scripts"]["refused"][:6]))))
    return "\n".join(out)


def format_row(r):
    s, e = r["scripts"], r["entities"]
    lines = ["%s  [%s]" % (r["title"], r["level"].upper()),
             "  Scripts: %s used of %s (map pack %s, always-loaded %s), free %s; slots %d/64%s" % (
                 _fmt(s["used"]), _fmt(POOL), _fmt(s.get("map_bytes", 0)), _fmt(s.get("always_bytes", 0)),
                 _fmt(s["free"]), s["slots"], (" (pack size: %s)" % s["pack_size"]) if s.get("pack_size") else ""),
             "  Entities: %d of %d at the busiest spot (host base %d + ours %d%s%s), room %d" % (
                 e["used"], WORK_CAP, e.get("base", 0), e.get("ours", 0),
                 (", typical spot %d" % e["typical"]) if e.get("typical") is not None else "",
                 (", live %d from %s" % (e["live"], e["live_from"])) if e.get("live") else "", e["room"])]
    if r.get("lookalike"):
        la = r["lookalike"]
        lines.append("  Look-alike: %s of cap %s%s" % (la["used"], la["cap"], " (live)" if la["measured"] else " (plan)"))
    if r.get("bo3"):
        lines.append("  BO3 HUD materials: %d of 512 (keep under ~451)" % r["bo3"]["materials"])
    if s.get("extras") or s.get("parked"):
        lines.append("  What if: added %s; parked %s" % (", ".join(s.get("extras") or []) or "-", ", ".join(s["parked"]) or "-"))
    for x in s.get("refused") or []:
        lines.append("  NOT LOADED: " + x)
    for n in (s.get("notes") or []) + (e.get("notes") or []):
        lines.append("  note: " + n)
    lines.append("  " + r["can_add"])
    return "\n".join(lines)


def extras(opts=None):
    """what the what-if box can tick: installed mods (untick = park), staged mods (tick = add), bundle packs"""
    k = _kronos(opts)
    b = find_bundle(opts)
    return {"installed": installed_mods(k), "staged": staged_mods(),
            "packs": sorted(pack_texts(b)) if b else []}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Map Budget: what each map uses and how much can be added")
    ap.add_argument("--all", action="store_true", help="every map (default)")
    ap.add_argument("--map", choices=MAP_IDS)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--compile", action="store_true", help="measure unknown GSC sizes with acts.exe (slow, cached)")
    ap.add_argument("--as-installed", action="store_true", help="do not park the other maps' packs")
    ap.add_argument("--bundle", default=None, help="bundle folder (default: the parked v14 bundle)")
    ap.add_argument("--kronos", default=None)
    ap.add_argument("--bo3-root", default=None)
    ap.add_argument("--add", action="append", default=[], help="what if: mod folder added (with --map)")
    ap.add_argument("--park", action="append", default=[], help="what if: mod name parked (with --map)")
    ap.add_argument("--add-pack", action="append", default=[], help="what if: another bundle pack added (with --map)")
    ap.add_argument("--list-extras", action="store_true")
    a = ap.parse_args(argv)
    opts = {"kronos": a.kronos, "compile": a.compile, "as_installed": a.as_installed, "bundle": a.bundle,
            "bo3_root": a.bo3_root}
    if a.list_extras:
        x = extras(opts)
        if a.json:
            print(json.dumps(x, indent=1))
        else:
            print("installed: " + ", ".join(("%s%s" % (n, "" if on else " (off)")) for n, on in x["installed"]))
            print("staged: " + ", ".join(os.path.basename(s) for s in x["staged"]))
            print("bundle packs: " + ", ".join(x["packs"]))
        return 0
    t0 = time.time()
    if a.map:
        rows = [budget_map(a.map, opts, a.add, a.park, a.add_pack)]
    else:
        rows = budget_all(opts)
    if a.json:
        print(json.dumps(rows, indent=1, default=list))
    elif a.map:
        print(format_row(rows[0]))
    else:
        print(format_table(rows))
        print("(%.1f s)" % (time.time() - t0))
    return 1 if any(r["level"] == "red" for r in rows) and a.map else 0


if __name__ == "__main__":
    sys.exit(main())
