r"""stream_tuner.py - tune the room STREAMING of a Map Maker import pack from real BO7 logs (12-01).

On busy hosts (Ashes: ~515 host entities + zombies) the room loader runs out of entity budget: rooms wait with
"needs 36 entities, 13 free under the work cap 740". This tool reads what really happened in game, compares it with
budget_heatmap's estimate, and proposes per-map stream settings with a predicted headroom.

  1. parse(log_path, key=None)     poi_reg.log status lines 'k1 mod: blackwing status: geo_<key>_dbg|_st = ...'
                                   -> per pack: map-entity time series, free headroom, waits (room, needed, free),
                                      evictions, spawns, idles, min / max headroom, rooms that never fit
  2. calibrate(project, parsed)    real "fixed" load (map entities - live tiles, look-alike props taken out) and the
                                   per-room cost (needs N / plan tiles) vs budget_heatmap.compute(); stored per host in
                                   data\stream_calibration\<host>.json (other packs' entries kept)
  3. recommend(project)            stream radius (600 / 450 / 300), room size limit for splitting, work cap margin,
                                   look-alike live cap, each with the predicted headroom from the calibration;
                                   apply=True writes a COPY data\maps\<map>_st.json (map key <map>_st) - the original
                                   project is never touched
  4. CLI + markdown report

Model (numbers read from map_import / budget_heatmap, not copied):
  overhead(sample)   = map entities - live tiles - look-alike props live then  (host + machines + props + zombies/drops)
  host base (cal)    = lowest overhead - machines - props of the pack           (fewest zombies = the host itself)
  swing              = p90 overhead - lowest overhead                           (zombies / drops / players)
  fixed (cal)        = host base + machines + props + swing
  cell live (cal)    = fixed (cal) + tile ratio * tiles in the stream radius + look-alike pieces in range
  headroom           = work cap (cap - 80 = 740) - cell live

  py -3.12 stream_tuner.py parse [LOG ...] [--key K] [--today]
  py -3.12 stream_tuner.py calibrate PROJECT [...] [--log LOG ...] [--today]
  py -3.12 stream_tuner.py recommend PROJECT [...] [--apply] [--split]
  py -3.12 stream_tuner.py report PROJECT [...] [--log LOG ...] [--today] [--out report.md] [--apply] [--split]
LOG defaults to cod25\poi_reg.log; --today adds today's copies in the logs folder (D:\zm_bo7_logs\poi_MMDD_*.log).
"""
import argparse
import contextlib
import copy
import datetime
import glob
import io
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import map_maker_core as M  # noqa: E402

CAL_DIR = os.path.join(os.path.dirname(M.MAPS_DIR), "stream_calibration")
RADII = (600, 450, 300)          # candidate stream radii, biggest first (300 = map_import.SURVIVAL_RADIUS floor)
STARVED_MAX = 0.05               # a radius is OK when at most 5 % of the map's floor cells would go over the work cap
LOOK_MAX = 200                   # lookalike.budget_for clamps the slice to 1..200
COPY_SUFFIX = "_st"

# Host base reference per BO7 host (host entities at match start, nothing imported), with HOW each number is known.
# Folded in from Muse's host_budgets_measured (12-01) - but the measured numbers win: a host's calibration from real
# logs (data\stream_calibration\<host>.json host_cal.base) always beats this table, and data\maps\host_measured.json
# (map_import.host_base) beats a probe. Status: measured = in-game count; probe_estimate = the geo probe's count from
# the project files (Muse: probe vs in game was 11-16 LOW on Ashes, 0 on Kowakujo - but our Paradox logs show the
# real base 421 BELOW the probe's 437, so no correction is applied either way; a probe base is a label, not a fix).
# Survival: no host has a measured Survival base (lookalike BUDGETS default free 225 is unmeasured).
HOST_REFERENCE = {
    "zm_sat_firefly": {"title": "Ashes of the Damned", "base": 515, "status": "measured",
                       "from": "host_measured.json (11-30 Ashes Farm, stream start); logs 12-01 cal 514; Muse ~519"},
    "zm_sat_hornet": {"title": "Kowakujo", "base": 455, "status": "measured",
                      "from": "host_measured.json (11-30 Harvest on Kowakujo in game; probe v1.1 said 355)"},
    "zm_sat_mantis": {"title": "Paradox Junction", "base": 437, "status": "probe_estimate",
                      "from": "probe base in 4 projects (Muse 12-01); 12-01 logs calibrate 421 - the calibration wins"},
    "zm_sat_ruby": {"title": "Astra Malorum", "base": 497, "status": "probe_estimate",
                    "from": "probe base in 5 projects (Muse 12-01); an old probe quote said 449 - needs one in-game log"},
    "zm_sat_locust": {"title": "Totenreich", "base": 393, "status": "probe_estimate",
                      "from": "probe base in 4 projects (Muse 12-01) - needs one in-game log"},
}


def host_reference(host):
    """reference host base + how it is known (HOST_REFERENCE) or None. Never overrides a log calibration."""
    r = HOST_REFERENCE.get(host)
    return dict(r, host=host) if r else None


def _bh():
    import budget_heatmap as BH
    return BH


def _mi():
    import map_import as MI   # heavy: imported on first use
    return MI


def default_logs(today=False):
    out = []
    try:
        import bw_paths
        live = os.path.join(bw_paths.cod25(), "poi_reg.log")
        logs_dir = bw_paths.logs()
    except Exception:  # noqa: BLE001
        live, logs_dir = r"C:\BO7 Kronos\cod25\poi_reg.log", r"D:\zm_bo7_logs"
    if os.path.isfile(live):
        out.append(live)
    if today and logs_dir and os.path.isdir(logs_dir):
        out += sorted(glob.glob(os.path.join(logs_dir, "poi_%s_*.log" % datetime.date.today().strftime("%m%d"))),
                      key=os.path.getmtime)
    return out


# ===================================================================================================== 1. parse
STATUS = re.compile(r"blackwing status: geo_([a-z0-9_]+?)_(dbg|st) = (.*?)\s*(?:\[last line for this dvar\])?\s*$")
HOST = re.compile(r"level\.script '([a-z0-9_]+)'")
RID = r"([A-Za-z0-9_]+)"
P_WAIT = re.compile(r"wait: room " + RID + r"(?: \((\d+) away, radius (\d+)\))? needs (\d+) entities, (-?\d+) free under the "
                    r"work cap (\d+) \(([^)]*)\)")
P_SPAWN = re.compile(r"room\." + RID + r": spawned (\d+) of (\d+) tiles(.*?); live tiles (\d+), map entities (\d+)")
P_EVICT = re.compile(r"evict: room " + RID + r" (?:\(([^)]*)\) )?streamed out (?:to make space for room " + RID +
                     r"|for a nearer room \(([^)]*)\))")
P_IDLE = re.compile(r"idle: no room to build: (\d+) loaded, nearest room " + RID + r" (\d+) away \(radius (\d+)\), "
                    r"player (\d+) at (-?\d+) (-?\d+) \((\d+) from the anchor\)")
P_INIT = re.compile(r"init: (\d+) tile rows in (\d+) rooms, (\d+) doors")
P_STFREE = re.compile(r"selftest: walls, stop (\d+) of (\d+), tested (\d+), (-?\d+) free")
P_DOORW = re.compile(r"selftest: door wait (\d+) s: room " + RID + r" state (-?\d+), needs (\d+), map entities (\d+), "
                     r"live tiles (\d+)")
P_LOOKST = re.compile(r"props live (\d+) of cap (\d+).*?map entities (\d+)")
P_LOOKB = re.compile(r"build: " + RID + r": (\d+) of (\d+) props, (\d+) failed; live (\d+), map entities (\d+)")
P_LOOKE = re.compile(r"evict: " + RID + r" out \(([^)]*)\); live (\d+)")
CAP_DEFAULT, WORK_DEFAULT = 820, 740


def _new_pack(key, kind, host, log):
    return {"key": key, "kind": kind, "host": host, "logs": [log], "init": None, "radius": None, "work_cap": None,
            "series": [], "waits": [], "spawns": [], "evicts": [], "idles": [], "selftest_free": [], "look_live": [],
            "lines": 0}


def _read_lines(src):
    if isinstance(src, (list, tuple)):
        return list(src)
    with open(src, encoding="utf-8", errors="replace") as f:
        return [ln.rstrip("\n") for ln in f]


def _host_at(marks, i, default):
    """host of line i: the last level.script seen before it, else the first one after it (the menu line naming the
    host comes after the packs' init lines)"""
    h = None
    for j, v in marks:
        if j <= i:
            h = v
        elif h is None:
            return v
        else:
            break
    return h or default


def parse_lines(lines, key=None, log="<lines>", packs=None, seq0=0, host=None):
    """parse one log (a path or a list of str) into packs; returns (packs, last seq, last host)"""
    packs = {} if packs is None else packs
    last = {}
    seq = seq0
    text = _read_lines(lines)
    marks = [(i, m.group(1)) for i, m in ((i, HOST.search(ln)) for i, ln in enumerate(text, 1)) if m]
    for ln_no, ln in enumerate(text, 1):
        host = _host_at(marks, ln_no, host)
        m = STATUS.search(ln)
        if not m:
            continue
        name, which, msg = m.group(1), m.group(2), m.group(3)
        kind = "look" if name.startswith("look_") else "geo"
        k = name[5:] if kind == "look" else name
        if key and k != key and kind == "geo":
            continue
        if (name, which) in last and last[(name, which)] == msg:
            continue                       # the status dvar repeats every 2 s
        last[(name, which)] = msg
        seq += 1
        p = packs.get(k)
        if p is None:
            p = packs[k] = _new_pack(k, kind, host, log)
        elif log not in p["logs"]:
            p["logs"].append(log)
        p["lines"] += 1
        at = {"seq": seq, "log": os.path.basename(log), "line": ln_no, "host": host}
        if kind == "look":
            mm = P_LOOKB.search(msg)
            if mm:
                live, me = int(mm.group(5)), int(mm.group(6))
                p["look_live"].append(dict(at, live=live))
                p["series"].append(dict(at, ev="build", room=mm.group(1), live=live, map_entities=me))
                continue
            mm = P_LOOKE.search(msg)
            if mm:
                p["look_live"].append(dict(at, live=int(mm.group(3))))
                p["evicts"].append(dict(at, room=mm.group(1), why=mm.group(2)))
                continue
            mm = P_LOOKST.search(msg)
            if mm:
                p["look_live"].append(dict(at, live=int(mm.group(1))))
                p["cap"] = int(mm.group(2))
                p["series"].append(dict(at, ev="status", live=int(mm.group(1)), map_entities=int(mm.group(3))))
            continue
        mm = P_WAIT.search(msg)
        if mm:
            w = dict(at, room=mm.group(1), dist=int(mm.group(2)) if mm.group(2) else None,
                     radius=int(mm.group(3)) if mm.group(3) else None, need=int(mm.group(4)), free=int(mm.group(5)),
                     work_cap=int(mm.group(6)), why=mm.group(7))
            p["waits"].append(w)
            p["work_cap"] = w["work_cap"]
            if w["radius"]:
                p["radius"] = w["radius"]
            p["series"].append(dict(at, ev="wait", room=w["room"], free=w["free"],
                                    map_entities=w["work_cap"] - w["free"]))
            continue
        mm = P_SPAWN.search(msg)
        if mm:
            s = dict(at, room=mm.group(1), spawned=int(mm.group(2)), total=int(mm.group(3)),
                     cut="CUT SHORT" in mm.group(4), live_tiles=int(mm.group(5)), map_entities=int(mm.group(6)))
            p["spawns"].append(s)
            p["series"].append(dict(at, ev="spawn", room=s["room"], live_tiles=s["live_tiles"],
                                    map_entities=s["map_entities"]))
            continue
        mm = P_EVICT.search(msg)
        if mm:
            p["evicts"].append(dict(at, room=mm.group(1), why=mm.group(2) or mm.group(4) or "", for_room=mm.group(3)))
            continue
        mm = P_IDLE.search(msg)
        if mm:
            p["radius"] = int(mm.group(4))
            p["idles"].append(dict(at, loaded=int(mm.group(1)), nearest=mm.group(2), dist=int(mm.group(3)),
                                   player=int(mm.group(5)), x=int(mm.group(6)), y=int(mm.group(7)),
                                   from_anchor=int(mm.group(8))))
            continue
        mm = P_INIT.search(msg)
        if mm:
            p["init"] = {"tiles": int(mm.group(1)), "rooms": int(mm.group(2)), "doors": int(mm.group(3))}
            continue
        mm = P_STFREE.search(msg)
        if mm:
            p["selftest_free"].append(dict(at, stop=int(mm.group(1)), free=int(mm.group(4))))
            p["series"].append(dict(at, ev="selftest", free=int(mm.group(4)),
                                    map_entities=(p["work_cap"] or WORK_DEFAULT) - int(mm.group(4))))
            continue
        mm = P_DOORW.search(msg)
        if mm:
            p["series"].append(dict(at, ev="doorwait", room=mm.group(2), live_tiles=int(mm.group(6)),
                                    map_entities=int(mm.group(5))))
    return packs, seq, host


def _summarise(p):
    cnt = {}
    for e in p["series"] + p["waits"] + p["evicts"] + p["idles"]:
        if e.get("host"):
            cnt[e["host"]] = cnt.get(e["host"], 0) + 1
    p["hosts"] = cnt
    if cnt:
        p["host"] = max(cnt, key=lambda h: cnt[h])
    wcap = p["work_cap"] or WORK_DEFAULT
    for s in p["series"]:
        if "free" not in s and s.get("map_entities") is not None:
            s["free"] = wcap - s["map_entities"]
    frees = [s["free"] for s in p["series"] if s.get("free") is not None]
    ents = [s["map_entities"] for s in p["series"] if s.get("map_entities") is not None]
    spawned_after = {}
    for s in p["spawns"]:
        spawned_after[s["room"]] = max(spawned_after.get(s["room"], 0), s["seq"])
    for e in p["evicts"]:              # "streamed out to make space for room rX": rX was built right after
        if e.get("for_room"):
            spawned_after[e["for_room"]] = max(spawned_after.get(e["for_room"], 0), e["seq"])
    never = {}
    for w in p["waits"]:
        if spawned_after.get(w["room"], -1) > w["seq"]:
            continue
        n = never.setdefault(w["room"], {"room": w["room"], "need": w["need"], "max_free": w["free"], "waits": 0})
        n["need"] = max(n["need"], w["need"])
        n["max_free"] = max(n["max_free"], w["free"])
        n["waits"] += 1
    waited = {}
    for w in p["waits"]:
        waited.setdefault(w["room"], []).append(w)
    p["summary"] = {
        "work_cap": wcap, "radius": p["radius"], "samples": len(p["series"]),
        "max_headroom": max(frees) if frees else None, "min_headroom": min(frees) if frees else None,
        "max_entities": max(ents) if ents else None, "min_entities": min(ents) if ents else None,
        "waits": len(p["waits"]), "rooms_waited": len(waited), "evictions": len(p["evicts"]),
        "spawns": len(p["spawns"]), "cut_short": sum(1 for s in p["spawns"] if s["cut"]), "idles": len(p["idles"]),
        "never_fit": sorted(never.values(), key=lambda n: -n["need"]),
        "worst_waits": sorted(({"room": r, "need": max(x["need"] for x in ws), "min_free": min(x["free"] for x in ws),
                                "count": len(ws)} for r, ws in waited.items()), key=lambda d: -d["need"])[:8],
    }
    return p


def parse(log_path=None, key=None):
    """log_path: one path, a list of paths, or None (cod25\\poi_reg.log). -> {"logs": [...], "packs": {key: pack}}"""
    paths = default_logs() if log_path is None else ([log_path] if isinstance(log_path, str) else list(log_path))
    files = []
    for lp in paths:
        if os.path.isdir(lp):
            files += sorted(glob.glob(os.path.join(lp, "*.log")), key=os.path.getmtime)
        else:
            files.append(lp)
    # the logs folder keeps copies of poi_reg.log: one game process ("---- pid N" first line) is read once, the
    # longest file wins
    best, order = {}, []
    for f in files:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                head = fh.readline().strip()
            size = os.path.getsize(f)
        except OSError:
            continue
        tag = head if head.startswith("---- pid") else os.path.normcase(os.path.abspath(f))
        if tag not in best:
            order.append(tag)
            best[tag] = (size, f)
        elif size > best[tag][0]:
            best[tag] = (size, f)
    packs, seq, done = {}, 0, []
    for tag in order:
        f = best[tag][1]
        _, seq, _h = parse_lines(f, key, f, packs, seq)
        done.append(f)
    for p in packs.values():
        _summarise(p)
    return {"logs": done, "packs": packs}


# ===================================================================================================== 2. calibrate
def _load(project):
    return _bh()._load(project)


def _plan(proj, path):
    if path:
        pp = os.path.join(M.MAPS_DIR, proj["map"] + "_plan.json")
        if os.path.isfile(pp) and os.path.getmtime(pp) >= os.path.getmtime(path):
            return M.load_json(pp)
    return M.derive_plan(proj)[0]


def _pct(vals, q):
    if not vals:
        return None
    v = sorted(vals)
    i = min(len(v) - 1, max(0, int(math.ceil(q * len(v))) - 1))
    return v[i]


def _median(vals):
    if not vals:
        return None
    v = sorted(vals)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def _look_live_at(parsed, seq, logname, host):
    """look-alike props live (all look packs on this host) at a moment of the same log"""
    tot = 0
    for p in parsed["packs"].values():
        if p["kind"] != "look":
            continue
        v = 0
        for e in p["look_live"]:
            if e["log"] != logname or (host and e.get("host") not in (host, None)):
                continue
            if e["seq"] > seq:
                break
            v = e["live"]
        tot += v
    return tot


def _estimate(proj, plan, radius=None):
    p2 = proj
    if radius is not None:
        p2 = copy.deepcopy(proj)
        p2.setdefault("budget", {})["radius"] = int(radius)
    return _bh().compute(p2, plan=plan)


def cal_file(host):
    return os.path.join(CAL_DIR, "%s.json" % host)


def load_calibration(host):
    f = cal_file(host)
    if os.path.isfile(f):
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def _host_from_packs(cal):
    """merge the per-pack numbers into the host's: base = lowest, swing = biggest, tile ratio = median"""
    ps = [v for v in cal["packs"].values() if v.get("samples")]
    if not ps:
        return None
    return {"base": min(v["host_base_cal"] for v in ps), "swing": max(v["swing"] for v in ps),
            "tile_ratio": round(_median([v["tile_ratio"] for v in ps]), 3),
            "packs": sorted(cal["packs"]), "samples": sum(v["samples"] for v in ps),
            "other_look_max": max(v.get("look_live_max", 0) for v in ps)}


def calibrate(project, parsed, save=True, est=None):
    """real fixed load + per-room cost for this project's pack vs budget_heatmap.compute -> calibration dict
    (data\\stream_calibration\\<host>.json updated when save)"""
    proj, path = _load(project)
    key, host = proj["map"], proj.get("bo7map")
    plan = _plan(proj, path)
    if est is None:
        est = _estimate(proj, plan)
    tiles = _bh().tile_counts(proj, path, plan)
    MI = _mi()
    order = [r["room"] for r in plan["rooms"]]
    pk = parsed["packs"].get(key)
    entry = {"map": key, "updated": M.now() if hasattr(M, "now") else datetime.datetime.now().isoformat(timespec="seconds"),
             "logs": [os.path.basename(x) for x in (pk["logs"] if pk else [])],
             "est": {"host": est["fixed"]["host"], "machines": est["fixed"]["machines"], "props": est["fixed"]["props"],
                     "fixed": est["fixed"]["total"], "probe_base": int(proj["budget"]["base"]),
                     "radius": est["radius"], "work_cap": est["limits"]["work_cap"]},
             "samples": 0}
    if pk:
        def on_host(e):
            return e.get("host") in (host, None)
        over, lk = [], []
        for s in pk["series"]:
            if s.get("live_tiles") is None or s.get("map_entities") is None or not on_host(s):
                continue
            look = _look_live_at(parsed, s["seq"], s["log"], host)
            over.append(s["map_entities"] - s["live_tiles"] - look)
            lk.append(look)
        ratios = []
        for w in pk["waits"]:
            t = tiles.get(w["room"])
            if t and on_host(w):
                ratios.append(w["need"] / float(t))
        for s in pk["spawns"]:
            t = tiles.get(s["room"])
            if t and on_host(s):
                ratios.append(s["total"] / float(t))
        ratio = _median(ratios) or 1.0
        mach, props = est["fixed"]["machines"], est["fixed"]["props"]
        if over:
            lo, p50, p90, hi = min(over), _median(over), _pct(over, 0.9), max(over)
            entry.update({
                "samples": len(over), "overhead": {"min": lo, "p50": p50, "p90": p90, "max": hi},
                "look_live_max": max(lk) if lk else 0, "look_live_p90": _pct(lk, 0.9) if lk else 0,
                "host_base_cal": lo - mach - props, "swing": p90 - lo,
                "fixed_cal": lo + (p90 - lo), "fixed_delta": (lo + (p90 - lo)) - est["fixed"]["total"],
                "host_delta": (lo - mach - props) - est["fixed"]["host"],
            })
        entry["tile_ratio"] = round(ratio, 3)
        entry["tile_ratio_samples"] = len(ratios)
        ev = []
        for e in pk["evicts"]:
            if not on_host(e):
                continue
            rid = e["room"]
            if rid.isdigit() and int(rid) < len(order):
                rid = order[int(rid)]
            ev.append(rid)
        entry["evicted_rooms"] = sorted(set(ev))
        entry["parsed"] = {k: v for k, v in pk["summary"].items() if k != "worst_waits"}
        entry["parsed"]["worst_waits"] = pk["summary"]["worst_waits"]
    cal = load_calibration(host) or {"host": host, "title": getattr(MI, "HOST_TITLES", {}).get(host, host), "packs": {}}
    if entry["samples"] or key not in cal["packs"]:
        cal["packs"][key] = entry
    cal["host_cal"] = _host_from_packs(cal)
    if host_reference(host):
        cal["reference"] = host_reference(host)     # label only: host_cal (from the logs) is what recommend() uses
    cal["updated"] = entry["updated"]
    if save:
        os.makedirs(CAL_DIR, exist_ok=True)
        tmp = cal_file(host) + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cal, f, indent=1)
        os.replace(tmp, cal_file(host))
    return cal


# ===================================================================================================== 3. recommend
def _ceil10(v):
    return int(math.ceil(v / 10.0) * 10)


def _score(res, fixed_cal, ratio, wcap, margin):
    est_fixed = res["fixed"]["total"]
    heads = []
    for c in res["cells"].values():
        tiles = c["tiles"]
        live = fixed_cal + ratio * tiles + c["look"] if fixed_cal is not None else c["live"]
        heads.append(wcap - live)
    n = max(1, len(heads))
    return {"radius": res["radius"], "cells": len(heads), "est_peak": res["peak"], "est_fixed": est_fixed,
            "starved": sum(1 for h in heads if h < 0) / float(n),
            "tight": sum(1 for h in heads if h < margin) / float(n),
            "p05": round(_pct(heads, 0.05) or 0), "p50": round(_median(heads) or 0), "min": round(min(heads) if heads else 0)}


def recommend(project, calibration=None, radii=RADII, apply=False, split=False, out=None, log=print, out_dir=None):
    """per-map stream settings + predicted headroom; apply=True writes data\\maps\\<map>_st.json (a copy)"""
    proj, path = _load(project)
    MI = _mi()
    host = proj.get("bo7map")
    cal = calibration if calibration is not None else load_calibration(host)
    hc = (cal or {}).get("host_cal")
    plan = _plan(proj, path)
    base_res = _estimate(proj, plan)
    wcap = base_res["limits"]["work_cap"]
    mach, props = base_res["fixed"]["machines"], base_res["fixed"]["props"]
    if hc:
        base_cal, swing, ratio = hc["base"], hc["swing"], hc["tile_ratio"]
        source = "calibration %s (%d samples from %s)" % (os.path.basename(cal_file(host)), hc["samples"], ", ".join(hc["packs"]))
    else:
        base_cal, swing, ratio = base_res["fixed"]["host"], 0, 1.0
        source = "NO calibration for %s yet - budget_heatmap estimate only" % host
        ref = host_reference(host)
        if ref:
            source += " (host base reference %d, %s: %s)" % (ref["base"], ref["status"].replace("_", " "), ref["from"])
    margin = max(MI.WORK_MARGIN - 80, _ceil10(swing))
    fixed_cal = base_cal + mach + props + swing
    rows = []
    for r in sorted(set(list(radii) + [int(base_res["radius"])]), reverse=True):
        res = base_res if r == base_res["radius"] else _estimate(proj, plan, r)
        sc = _score(res, fixed_cal, ratio, wcap, margin)
        sc["asked"] = r
        rows.append(sc)
    cur = int(base_res["radius"])
    # a radius above today's must also keep the margin (a working map is not put at risk for a wider stream)
    ok = [s for s in rows if s["starved"] <= STARVED_MAX and (s["asked"] <= cur or s["tight"] <= STARVED_MAX)]
    pick = max(ok, key=lambda s: s["asked"]) if ok else min(rows, key=lambda s: (s["starved"], -s["asked"]))
    free_room = wcap - margin - fixed_cal
    room_limit = max(8, int(free_room // MI.ROOM_SHARE))
    tiles = _bh().tile_counts(proj, path, plan)
    over = sorted(((rid, t) for rid, t in tiles.items() if t * ratio > room_limit), key=lambda kv: -kv[1])
    never = [(rid, t) for rid, t in tiles.items() if fixed_cal + t * ratio > wcap]
    # look-alike live cap: what is left next to the collision rooms at the chosen radius (p75 of the cells)
    res_pick = base_res if pick["radius"] == base_res["radius"] else _estimate(proj, plan, pick["asked"])
    coll = sorted(ratio * c["tiles"] for c in res_pick["cells"].values())
    p75 = _pct(coll, 0.75) or 0
    look_cap = int(max(0, min(LOOK_MAX, wcap - margin - fixed_cal - p75)))
    lp = _bh()._look_plan(proj, "auto")
    look_now = int((lp.get("budget") or {}).get("slice", 0)) if lp else None
    rec = {
        "map": proj["map"], "title": proj.get("title"), "host": host, "source": source,
        "host_reference": host_reference(host),
        "now": {"radius": int(base_res["radius"]), "room_limit": int(MI.unit_cap(proj)), "work_margin": MI.WORK_MARGIN - 80,
                "look_cap": look_now, "max_room_tiles": base_res["max_room_tiles"], "est_fixed": base_res["fixed"]["total"]},
        "calibrated": {"host_base": base_cal, "machines": mach, "props": props, "swing": swing, "fixed": fixed_cal,
                       "tile_ratio": ratio, "work_cap": wcap, "other_look_max": (hc or {}).get("other_look_max", 0)},
        "radii": rows,
        "settings": {"radius": pick["asked"], "room_limit": room_limit, "work_margin": margin, "look_cap": look_cap},
        "predicted": {k: pick[k] for k in ("starved", "tight", "p05", "p50", "min")},
        "rooms_to_split": [{"room": a, "tiles": b} for a, b in over],
        "rooms_never_fit": [{"room": a, "tiles": b} for a, b in never],
    }
    if apply:
        if out is None and out_dir:
            out = os.path.join(out_dir, proj["map"] + COPY_SUFFIX + ".json")
        rec["applied"] = apply_copy(proj, rec, out=out, split=split, log=log)
    return rec


def apply_copy(proj, rec, out=None, split=False, log=print):
    """write a COPY of the project with the recommended settings (map key <map>_st); the original is untouched"""
    MI = _mi()
    p = copy.deepcopy(proj)
    st = rec["settings"]
    src_key = p["map"]
    p["map"] = src_key + COPY_SUFFIX
    p["title"] = "%s (stream tuned)" % p.get("title", src_key)
    b = p.setdefault("budget", {})
    b["radius"] = int(st["radius"])
    if rec["calibrated"]["host_base"] > int(b.get("base", 0) or 0):
        b["base"] = int(rec["calibrated"]["host_base"])       # map_import.host_base takes the higher one anyway
    b["stream_tuner"] = {"from": src_key, "made": datetime.datetime.now().isoformat(timespec="seconds"),
                         "room_limit": st["room_limit"], "work_margin": st["work_margin"], "look_cap": st["look_cap"],
                         "look_dvar": "bw_look_%s_cap %d" % (p["map"].replace("imp_", "", 1), st["look_cap"]),
                         "predicted": rec["predicted"], "source": rec["source"]}
    split_log = []
    if split and rec["rooms_to_split"]:
        lim = int(st["room_limit"])
        orig = MI.unit_cap
        MI.unit_cap = lambda _p: lim             # fit_rooms splits rooms above unit_cap: use the calibrated limit
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                n0 = len(p["rooms"])
                MI.fit_rooms(p, log=lambda t: split_log.append(t))
            b["stream_tuner"]["split_rooms"] = len(p["rooms"]) - n0
        finally:
            MI.unit_cap = orig
    outp = out or os.path.join(M.MAPS_DIR, p["map"] + ".json")
    if os.path.normcase(os.path.abspath(outp)) == os.path.normcase(os.path.abspath(os.path.join(M.MAPS_DIR, src_key + ".json"))):
        raise SystemExit("refusing to overwrite the original project %s" % outp)
    M.save_project(p, outp)
    log("wrote %s (radius %d, room limit %d%s)" % (outp, st["radius"], st["room_limit"],
                                                  ", %d rooms after splitting" % len(p["rooms"]) if split else ""))
    return {"path": outp, "map": p["map"], "split_log": split_log[-6:], "rooms": len(p["rooms"])}


# ===================================================================================================== 4. report
def md_parsed(parsed, keys=None):
    out = ["## Log: %s" % ", ".join(os.path.basename(x) for x in parsed["logs"]) or "(none)", ""]
    geo = [p for p in parsed["packs"].values() if p["kind"] == "geo" and p["series"] and (not keys or p["key"] in keys)]
    if not geo:
        out.append("No streaming lines (wait / spawn / evict) for these packs in the log(s).")
        return out
    out += ["| pack | host | radius | samples | entities min-max | headroom min-max | waits (rooms) | evictions | spawns (cut) | not seen streaming in |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for p in geo:
        s = p["summary"]
        out.append("| %s | %s | %s | %d | %s-%s | %s-%s | %d (%d) | %d | %d (%d) | %s |" % (
            p["key"], p["host"], s["radius"], s["samples"], s["min_entities"], s["max_entities"], s["min_headroom"],
            s["max_headroom"], s["waits"], s["rooms_waited"], s["evictions"], s["spawns"], s["cut_short"],
            ", ".join("%s (needs %d, best %d free)" % (n["room"], n["need"], n["max_free"]) for n in s["never_fit"][:4]) or "-"))
    return out


def md_rec(rec):
    c, s, pr, now = rec["calibrated"], rec["settings"], rec["predicted"], rec["now"]
    out = ["## %s (%s) on %s" % (rec["map"], rec["title"], rec["host"]), "", "*%s*" % rec["source"], "",
           "Calibrated fixed load **%d** = host %d + machines %d + props %d + zombie/drop swing %d (estimate said %d); "
           "tile cost x%.2f; work cap %d." % (c["fixed"], c["host_base"], c["machines"], c["props"], c["swing"],
                                              now["est_fixed"], c["tile_ratio"], c["work_cap"]), "",
           "| radius | cells over work cap | under margin | headroom p05 | p50 | min | estimate peak |",
           "|---|---|---|---|---|---|---|"]
    for r in rec["radii"]:
        out.append("| %d%s | %.1f %% | %.1f %% | %d | %d | %d | %d |" % (
            r["asked"], " (now)" if r["asked"] == now["radius"] else "", 100 * r["starved"], 100 * r["tight"],
            r["p05"], r["p50"], r["min"], r["est_peak"]))
    out += ["", "| setting | now | recommended |", "|---|---|---|",
            "| stream radius (budget.radius) | %d | **%d** |" % (now["radius"], s["radius"]),
            "| room size limit (split above) | %d | **%d** |" % (now["room_limit"], s["room_limit"]),
            "| work cap margin | %d | **%d** |" % (now["work_margin"], s["work_margin"]),
            "| look-alike live cap | %s | **%d** |" % (now["look_cap"] if now["look_cap"] is not None else "no plan", s["look_cap"]),
            "", "Predicted at the recommended radius: %.1f %% of floor cells over the work cap, headroom p05 %d / p50 %d / min %d."
            % (100 * pr["starved"], pr["p05"], pr["p50"], pr["min"]),
            "Rooms over the room limit (would split): %d%s." % (len(rec["rooms_to_split"]), (" - " + ", ".join(
                "%s %d" % (r["room"], r["tiles"]) for r in rec["rooms_to_split"][:8])) if rec["rooms_to_split"] else ""),
            "Rooms that can never stream in: %s." % (", ".join("%s %d" % (r["room"], r["tiles"]) for r in rec["rooms_never_fit"]) or "none")]
    if c.get("other_look_max"):
        out.append("NOTE: look-alike props of other packs were live next to this host's import packs in the logs (up to %d); "
                   "they are NOT in the fixed load above - turn those look-alikes off for this map or count them against "
                   "the look-alike live cap." % c["other_look_max"])
    if rec.get("applied"):
        out.append("Copy written: `%s` (map key %s, %d rooms)." % (rec["applied"]["path"], rec["applied"]["map"], rec["applied"]["rooms"]))
    return out + [""]


def report(projects, logs=None, apply=False, split=False, save=True, log=print, out_dir=None):
    parsed = parse(logs)
    keys = []
    lines = ["# Stream tuner report (%s)" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), ""]
    recs = []
    for pj in projects:
        proj, _p = _load(pj)
        keys.append(proj["map"])
        calibrate(proj if _p is None else _p, parsed, save=save)
    lines += md_parsed(parsed, keys) + [""]
    for pj in projects:
        rec = recommend(pj, apply=apply, split=split, log=log, out_dir=out_dir)
        recs.append(rec)
        lines += md_rec(rec)
    return "\n".join(lines), parsed, recs


def main(argv=None):
    ap = argparse.ArgumentParser(description="tune import-pack room streaming from real BO7 logs")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("parse", "calibrate", "recommend", "report"):
        sp = sub.add_parser(name)
        if name == "parse":
            sp.add_argument("logs", nargs="*")
            sp.add_argument("--key")
        else:
            sp.add_argument("projects", nargs="+")
            sp.add_argument("--log", action="append", default=[])
        sp.add_argument("--today", action="store_true", help="add today's copies in the logs folder")
        if name in ("recommend", "report"):
            sp.add_argument("--apply", action="store_true", help="write a COPY data\\maps\\<map>_st.json")
            sp.add_argument("--split", action="store_true", help="with --apply: split rooms over the room limit")
            sp.add_argument("--copy-dir", help="with --apply: folder for the copy (default data\\maps)")
        if name == "report":
            sp.add_argument("--out", help="markdown file")
            sp.add_argument("--no-save", action="store_true", help="do not update data\\stream_calibration")
    o = ap.parse_args(argv)
    logs = list(getattr(o, "logs", None) or getattr(o, "log", None) or [])
    if o.today or not logs:
        logs += [x for x in default_logs(o.today) if x not in logs]
    if o.cmd == "parse":
        print("\n".join(md_parsed(parse(logs, o.key))))
    elif o.cmd == "calibrate":
        parsed = parse(logs)
        for pj in o.projects:
            cal = calibrate(pj, parsed)
            print(json.dumps(cal.get("host_cal"), indent=1), "->", cal_file(cal["host"]))
    elif o.cmd == "recommend":
        for pj in o.projects:
            print("\n".join(md_rec(recommend(pj, apply=o.apply, split=o.split, out_dir=o.copy_dir))))
    else:
        text, _parsed, _recs = report(o.projects, logs, o.apply, o.split, save=not o.no_save, out_dir=o.copy_dir)
        if o.out:
            with open(o.out, "w", encoding="utf-8") as f:
                f.write(text)
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
