# owner: Claude 4 (TOOL-UPGRADE-103, 2026-12-07); extend via a new module
"""Log Doctor: Stock Mod Zones section. READ-ONLY.

Stock Mod Zones writes served / accepted / loaded per kmod zone ONLY to kronos\\Logs\\stock_mod_zones.log (never to
poi_reg.log), and BO7 rewrites it at every start. For one analysed game log this finds the SMZ log (a copy next to the
game log first: Auto Tester run folders and bw_probe_session session folders keep one; then the live log) and reports
every kmod zone with its status, using bw_probe_smz.parse (PROBE-TOOLING-099).

Freshness: the SMZ log's first line names the BO7 pid. It is used as evidence for the analysed session only when that pid
equals the game log's pid ("fresh"); another pid = "stale" (rows still listed, marked not this session); no pid = "unknown".
"""
import os

try:
    import bw_probe_smz as SMZ
except ImportError:  # pragma: no cover - the packaged exe bundles it (registry helpers)
    SMZ = None

LIVE_SMZ = r"C:/BO7 Kronos/cod25/kronos/Logs/stock_mod_zones.log"
NAME = "stock_mod_zones.log"


def find_smz(game_log, live=LIVE_SMZ):
    beside = os.path.join(os.path.dirname(os.path.abspath(game_log)), NAME)
    if os.path.isfile(beside):
        return beside, "copy next to the game log"
    if live and os.path.isfile(live):
        return live, "live kronos\\Logs (rewritten at every BO7 start)"
    return None, None


def zone_rows(info):
    """[(zone, status)] for every kmod zone the SMZ log mentions."""
    zones = []
    for z in info["served"] + info["accepted"] + info["loaded"] + info["not_loaded"]:
        z = z[:-3] if z.endswith(".ff") else z
        if z.startswith("kmod_") and z not in zones:
            zones.append(z)
    rows = []
    for z in zones:
        if z in info["not_loaded"]:
            st = "NOT-LOADED"
        elif z in info["loaded"]:
            st = "LOADED"
        elif z in info["accepted"]:
            st = "ACCEPTED"
        else:
            st = "SERVED"
        rows.append((z, st))
    return rows


def smz_section(game_log, game_pid, live=LIVE_SMZ):
    """dict for Log Doctor's res["smz"]; never raises."""
    if SMZ is None:
        return {"found": False, "why": "bw_probe_smz.py missing"}
    path, where = find_smz(game_log, live)
    if not path:
        return {"found": False, "why": "no stock_mod_zones.log next to the log or in kronos\\Logs"}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        return {"found": False, "why": "cannot read %s: %s" % (path, e)}
    info = SMZ.parse(lines)
    pid = info.get("pid")
    if pid and game_pid and str(pid) == str(game_pid):
        fresh = "fresh"
    elif pid and game_pid:
        fresh = "stale"
    else:
        fresh = "unknown"
    return {"found": True, "path": path, "where": where, "pid": pid, "freshness": fresh, "zones": zone_rows(info),
            "tiles_off": info.get("tiles_off", []), "loaded_line": info.get("loaded_line")}


def report_lines(s):
    """lines for the text report (## Stock Mod Zones)."""
    out = ["## Stock Mod Zones (kronos\\Logs\\stock_mod_zones.log)"]
    if not s or not s.get("found"):
        out.append("- not available: %s" % ((s or {}).get("why") or "?"))
        return out
    note = {"fresh": "same pid as this game log", "stale": "ANOTHER BO7 start - not evidence for this session",
            "unknown": "pid unknown - freshness not proven"}[s["freshness"]]
    out.append("- %s (%s); SMZ pid %s: %s" % (s["path"], s["where"], s["pid"] or "?", note))
    for z, st in s["zones"] or [("(no kmod zones)", "-")]:
        out.append("- %-40s %s" % (z, st))
    if s["tiles_off"]:
        out.append("- collision tiles switched off: %s" % ", ".join(s["tiles_off"]))
    return out
