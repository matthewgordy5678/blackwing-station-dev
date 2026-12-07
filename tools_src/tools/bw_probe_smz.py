r"""Stock Mod Zones evidence for a probe run (PROBE-TOOLING-099, Claude 10, 2026-12-07). READ-ONLY.

Stock Mod Zones (SMZ) writes whether a mod zone was served, accepted and loaded ONLY to kronos\Logs\stock_mod_zones.log,
never to poi_reg.log, and BO7 rewrites that log at every start. bw_probe_result.py (Claude 4's) calls add_smz() so the zone
proof shows in the probe result; this module never changes the A-PASS / A-FAIL outcome, it only adds evidence.

Where the log is looked for, first hit wins:
  1. --smz-log (explicit)
  2. <run folder>\stock_mod_zones.log            (the Auto Tester copies it at the end of a run, PROBE-TOOLING-099)
  3. next to the game log                        (a D:\zm_bo7_logs\sessions\<pid>_<time>\ folder from bw_probe_session watch)
  4. the live C:\BO7 Kronos\cod25\kronos\Logs\stock_mod_zones.log
A log whose first line names another pid than the game log's "---- pid N" is never used as evidence. The live log (4) is
used only when its pid equals the game log's pid, because it belongs to whatever BO7 start came last.

    py -3.12 tools\bw_probe_smz.py --smz-log <stock_mod_zones.log> --package bw_coll_probe3b [--pid 12700] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Dict, List, Optional

LIVE_SMZ = r"C:/BO7 Kronos/cod25/kronos/Logs/stock_mod_zones.log"
NAME = "stock_mod_zones.log"
RE_HEAD_PID = re.compile(r"\bpid (\d+)\s*$")
RE_SERVED = re.compile(r"zone (kmod_\S+) served\b")
RE_NOT_SERVED = re.compile(r"^\S+ (\S+): (.*): not served\s*$")
RE_ACCEPTED = re.compile(r"(?<!stream )accepted: ((?:\w+_)?kmod_\S+?)\.ff\b")
RE_LOADED = re.compile(r"\d+ s later: loaded (.*?); NOT loaded (.*?)\s*$")
# SMZ 4.10 writes three tile lines (real probe3b log 12-07 11:54-11:57; PROBE-FOLLOWUP-117):
#   serve time  <pkg>: "collision_tiles_off": collision tile <hash> makes no body when it loads (...)      = DECLARED only
#   hook        the collision tile post-load callback (...) is swapped: N tile(s) switched off as they load = hook armed
#   load time   collision_tiles_off: collision tile <hash> (slot N) switched off as it loaded: no body ... = PROVEN off
RE_TILE_OFF = re.compile(r"collision_tiles_off: collision tile ([0-9a-f]+) \(slot (\d+)\) switched off")
RE_TILE_DECL = re.compile(r'"collision_tiles_off": collision tile ([0-9a-f]+) makes no body when it loads')
RE_TILE_HOOK = re.compile(r"collision tile post-load callback .*is swapped: (\d+) tile\(s\) switched off as they load")
RE_REFUSED = re.compile(r"refused|rejected|not accepted|failed to load", re.I)


def _names(s: str) -> List[str]:
    s = s.strip()
    return [] if s in ("", "none") else [x.strip() for x in s.split(",") if x.strip()]


def head_pid(lines: List[str]) -> Optional[str]:
    if not lines:
        return None
    m = RE_HEAD_PID.search(lines[0].strip())
    return m.group(1) if m else None


def parse(lines: List[str], package: Optional[str] = None) -> Dict[str, object]:
    """served / accepted / loaded facts of one stock_mod_zones.log; package = folder name like bw_coll_probe3b"""
    zone = ("kmod_" + package) if package else None
    served = []
    not_served = {}
    accepted = []
    loaded, not_loaded = [], []
    loaded_line = None
    tiles_off = []
    tiles_declared = []
    tile_hook = None
    refused = []
    for ln in lines:
        m = RE_SERVED.search(ln)
        if m:
            served.append(m.group(1))
        m = RE_NOT_SERVED.match(ln)
        if m:
            not_served[m.group(1)] = m.group(2)
        m = RE_ACCEPTED.search(ln)
        if m and m.group(1) not in accepted:
            accepted.append(m.group(1))
        m = RE_LOADED.search(ln)
        if m:  # the last zone-list check wins (a later map load writes a new one)
            loaded, not_loaded, loaded_line = _names(m.group(1)), _names(m.group(2)), ln.strip()
        m = RE_TILE_OFF.search(ln)
        if m:
            tiles_off.append("%s (slot %s)" % (m.group(1), m.group(2)))
        m = RE_TILE_DECL.search(ln)
        if m and m.group(1) not in tiles_declared:
            tiles_declared.append(m.group(1))
        m = RE_TILE_HOOK.search(ln)
        if m:
            tile_hook = int(m.group(1))
        if zone and zone in ln and RE_REFUSED.search(ln):
            refused.append(ln.strip())
    res = {"pid": head_pid(lines), "served": served, "accepted": accepted, "loaded": loaded, "not_loaded": not_loaded,
           "loaded_line": loaded_line, "tiles_off": tiles_off, "tiles_declared": tiles_declared, "tile_hook": tile_hook,
           "tiles_not_off": [t for t in tiles_declared if not any(x.startswith(t + " ") for x in tiles_off)]}
    if zone:
        if refused:
            st = "REFUSED"
        elif zone in not_loaded:
            st = "NOT-LOADED"
        elif zone in loaded:
            st = "LOADED"
        elif zone in accepted:
            st = "ACCEPTED"   # accepted, but the 45 s zone-list check is not in the log (BO7 closed early?)
        elif zone in served:
            st = "SERVED"     # served, never accepted: the map that lists it was not loaded
        elif package in not_served:
            st = "NOT-SERVED"
        else:
            st = "ABSENT"
        res.update(zone=zone, status=st, refused=refused, not_served_reason=not_served.get(package))
    return res


def find_log(run: Optional[str], log: Optional[str], smz_log: Optional[str] = None,
             live: Optional[str] = None) -> List[tuple]:
    """candidate (path, kind) in order; kind 'live' needs a pid match"""
    out = []
    if smz_log:
        out.append((smz_log, "explicit"))
    if run:
        out.append((os.path.join(run, NAME), "run"))
    if log:
        out.append((os.path.join(os.path.dirname(os.path.abspath(log)), NAME), "beside the game log"))
    out.append((LIVE_SMZ if live is None else live, "live"))
    seen, uniq = set(), []
    for p, k in out:
        key = os.path.normcase(os.path.abspath(p))
        if key not in seen:
            seen.add(key)
            uniq.append((p, k))
    return uniq


def smz_for(run: Optional[str], log: Optional[str], game_pid: Optional[str], package: Optional[str],
            smz_log: Optional[str] = None, live: Optional[str] = None) -> Dict[str, object]:
    """the SMZ evidence for one run: {'path', 'source', 'fresh', 'status', 'evidence': [...], ...}"""
    skipped = []
    for path, kind in find_log(run, log, smz_log, live):
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError as e:
            skipped.append("%s: %s" % (path, e))
            continue
        p = parse(lines, package)
        lp = p["pid"]
        if game_pid and lp and lp != str(game_pid):
            skipped.append("%s names pid %s, the game log pid %s" % (path, lp, game_pid))
            continue
        if kind == "live" and not (game_pid and lp):
            skipped.append("%s: live log, pid not provable" % path)
            continue
        fresh = bool(game_pid and lp)
        ev = ["SMZ %s (%s, pid %s%s)" % (NAME, kind, lp or "?", ", same as the game log" if fresh else ", NOT checked against the game log")]
        if package:
            ev.append("SMZ zone %s: %s" % (p["zone"], p["status"]) + (" - %s" % p["not_served_reason"] if p.get("not_served_reason") else ""))
            for ln in p["refused"][:3]:
                ev.append("SMZ   " + ln)
        ev.append("SMZ served: %s" % (", ".join(p["served"]) or "none"))
        ev.append("SMZ accepted: %s" % (", ".join(a for a in p["accepted"] if a.startswith("kmod_")) or "none"))
        if p["loaded_line"]:
            ev.append("SMZ loaded: %s; NOT loaded: %s" % (", ".join(p["loaded"]) or "none", ", ".join(p["not_loaded"]) or "none"))
        else:
            ev.append("SMZ loaded: no zone-list check line (written ~45 s after the map's zone list; BO7 closed earlier?)")
        if p["tiles_off"]:
            ev.append("SMZ collision_tiles_off: %s" % ", ".join(p["tiles_off"]))
        if p["tiles_declared"]:
            ev.append("SMZ tiles declared off at serve time: %s; post-load hook: %s" % (
                ", ".join(p["tiles_declared"]), "%d tile(s)" % p["tile_hook"] if p["tile_hook"] is not None else "no line"))
            if p["tiles_not_off"]:
                ev.append("SMZ declared but NOT switched off as loaded: %s (the host map's tile did not load, or BO7 closed first)"
                          % ", ".join(p["tiles_not_off"]))
        p.update(path=path, source=kind, fresh=fresh, skipped=skipped, evidence=ev)
        return p
    return {"path": None, "source": None, "fresh": False, "status": "NO-SMZ-LOG" if package else None, "skipped": skipped,
            "evidence": ["SMZ: no usable %s for this run%s" % (NAME, (" (" + "; ".join(skipped) + ")") if skipped else
                                                                 " (runs before PROBE-TOOLING-099 did not copy it)")]}


def add_smz(res: Dict[str, object], smz_log: Optional[str] = None, live: Optional[str] = None) -> Dict[str, object]:
    """bw_probe_result.read_result() output + 'smz' (dict), 'smz_zone' (status) and SMZ evidence lines appended.
    Never raises and never changes 'outcome'."""
    try:
        if res.get("outcome") == "NO-LOG" and not smz_log:
            return res
        s = smz_for(res.get("run"), res.get("log"), res.get("session_pid"), res.get("package"), smz_log, live)
        res["smz"] = {k: v for k, v in s.items() if k != "evidence"}
        res["smz_zone"] = s.get("status")
        res["evidence"] = list(res.get("evidence") or []) + s["evidence"]
    except Exception as e:  # noqa: BLE001 - evidence only, never break the result
        res["smz_zone"] = "ERROR"
        res["evidence"] = list(res.get("evidence") or []) + ["SMZ: could not read the log (%s)" % e]
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--smz-log", default=LIVE_SMZ)
    ap.add_argument("--package")
    ap.add_argument("--pid")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    s = smz_for(None, None, a.pid, a.package, a.smz_log, live=a.smz_log if a.pid else "")
    if a.json:
        print(json.dumps(s, indent=1))
    else:
        for e in s["evidence"]:
            print(e[:220])
    return 0 if s.get("path") else 2


if __name__ == "__main__":
    sys.exit(main())
