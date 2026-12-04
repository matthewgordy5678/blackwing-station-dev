r"""overnight_tester.py - OVERNIGHT ALL-MAPS TESTER + WALL PIECES ON EVERY HOST (12-01).

Part of the Auto Tester (step type "overnight", scripts data\autotest\overnight_all_maps.json and
data\autotest\wall_pieces_all_hosts.json). No click / process / prompt code of its own: every map is one
tools\bo7_test_runner.py plan (preflight, install = bundle-switch selftest --key K --no-tour, desktop prep, launch +
data\autotest\pack_match.json clicks under the shared auto_tester_core.Safety (idle / foreground / screen / remote
gate, security prompts never touched, STOP / Esc 2 s), match wait with the pid check + one lobby retry, watch +
screenshots, collect, stop BO7, bundle-switch on).

plan "maps"  : every pack of the bundle (default: the one installed in kronos\mods), one after the other. Host row from
               the pack's bo7map (solo: 1 Astra, 2 Ashes, 3 Paradox, 4 Totenreich, 5 Kowakujo); a pack whose project
               has import.arena plays SURVIVAL on the row from "survival_rows" in overnight_all_maps.json
               ("<bo7map>/<arena>": row; none = SKIP). Results per map via map_live_results (summary, named wall
               fails, jump, doorway, badspots, zspawn / unstuck) -> PASS / WARN / FAIL.
plan "walls" : for every distinct host map of the bundle: build tools\wall_piece_check's test mod (staging), back up +
               copy it into kronos\mods, one solo match on that host, wait for its DONE (store kronos\bw_wpc\<map>.json
               or 'bw_wpc_st = R n <map> DONE'), stop BO7, remove the mod (restore what was there), read_results,
               apply (DRY RUN unless apply=1).
plan "both"  : maps, then walls.

Never more than one BO7: before every map it waits (up to wait_free minutes) until no cod25-cod runs, then STOPS the
whole run if one still runs (someone else's test; never touched). Budgets: minutes per map (watch), match_timeout,
hours overall (a map that would not fit is SKIPPED). RESUME: state file <logs>\overnight\state_<bundle>.json; a run
that stopped (crash / reboot / STOP) continues with the next unfinished map; a map that was interrupted twice is FAIL.

Morning report: data\autotest\reports\overnight_<date>.md + .json (written after every map) + one group-chat line.

CLI:  py -3.12 tools\bo7_test_runner.py --overnight [--dry-run] [--maps k1,k2] [--bundle maps_v14_test]
                                          [--plan maps|walls|both] [--minutes 8] [--hours 9] [--apply] [--no-resume]
      py -3.12 tools\overnight_tester.py --parse-log <poi_reg.log> [--keys k1,k2] [--bundle B]   (read-only report)
"""
import datetime
import json
import os
import re
import shutil
import sys
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
import bw_paths  # noqa: E402

WORKBENCH = os.path.dirname(TOOLS)
SCRIPT_FILE = os.path.join(WORKBENCH, "data", "autotest", "overnight_all_maps.json")
REPORTS = os.path.join(WORKBENCH, "data", "autotest", "reports")
SOLO_ROWS = {"zm_sat_ruby": 1, "zm_sat_firefly": 2, "zm_sat_mantis": 3, "zm_sat_locust": 4, "zm_sat_hornet": 5}
LOBBY_FAIL = ("private party down", "party services not ready")
DEFAULTS = {"plan": "maps", "bundle": "", "maps": "", "minutes": 8.0, "match_timeout": 6.0, "hours": 9.0,
            "shots_every": 60, "after": "off", "apply": False, "resume": True, "wait_free": 20.0,
            "wall_minutes": 12.0, "survival_rows": None, "auto_fix": True, "fix_retest": True}
MAP_OVERHEAD_MIN = 4.0       # install, launcher, stop, restore per map (on top of match_timeout + minutes)


# ===================================================================================================== config
def _truthy(v):
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def script_defaults():
    try:
        with open(SCRIPT_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def config(d=None, **kw):
    """config dict from a step / vars dict ('' / None = default) + keyword overrides"""
    sc = script_defaults()
    cfg = dict(DEFAULTS)
    cfg["survival_rows"] = dict(sc.get("survival_rows") or {})
    for src in (d or {}, kw):
        for k, v in src.items():
            if k not in DEFAULTS or v in (None, ""):
                continue
            if k in ("minutes", "match_timeout", "hours", "wait_free", "wall_minutes"):
                v = float(v)
            elif k == "shots_every":
                v = int(v)
            elif k in ("apply", "resume", "auto_fix", "fix_retest"):
                v = _truthy(v) if not isinstance(v, bool) else v
            elif k == "survival_rows" and isinstance(v, dict):
                v = dict(cfg["survival_rows"], **v)
            cfg[k] = v
    if cfg["plan"] not in ("maps", "walls", "both"):
        raise ValueError("plan must be maps, walls or both (got %r)" % cfg["plan"])
    if cfg["after"] not in ("off", "restore", "keep"):
        raise ValueError("after must be off, restore or keep")
    if isinstance(cfg["maps"], str):
        cfg["maps"] = [m.strip() for m in cfg["maps"].split(",") if m.strip()]
    return cfg


# ===================================================================================================== bundle
def installed_bundles(mods=None):
    """bundle names whose mod sits in kronos\\mods (blackwing_import_<name>\\bundle.json)"""
    mods = mods or bw_paths.kronos_mods()
    out = []
    for d in sorted(os.listdir(mods)) if os.path.isdir(mods) else []:
        if d.startswith("blackwing_import_") and os.path.isfile(os.path.join(mods, d, "bundle.json")):
            out.append(d[len("blackwing_import_"):])
    return out


def bundle_info(name):
    d = os.path.join(bw_paths.staging(), "mods", "blackwing_import_" + name)
    p = os.path.join(d, "bundle.json")
    if not os.path.isfile(p):
        raise SystemExit("no bundle %s (%s)" % (name, p))
    with open(p, encoding="utf-8") as f:
        info = json.load(f)
    info["_path"] = p
    return info


def pick_bundle(cfg, log=print):
    if cfg["bundle"]:
        return cfg["bundle"]
    inst = installed_bundles()
    if not inst:
        raise SystemExit("no bundle installed in %s; give --bundle" % bw_paths.kronos_mods())
    if len(inst) > 1:
        log("several bundles installed (%s): using %s" % (", ".join(inst), inst[-1]))
    return inst[-1]


def _project(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return {}


def map_entries(info, cfg):
    """-> [{key, title, bo7map, project, mode, row, arena, skip}] in bundle order (filtered by cfg maps)"""
    out = []
    for p in info["packs"]:
        if cfg["maps"] and p["key"] not in cfg["maps"]:
            continue
        proj = _project(p.get("project"))
        arena = ((proj.get("import") or {}).get("arena") or {}).get("name")
        e = {"key": p["key"], "title": p.get("title", p["key"]), "bo7map": p.get("bo7map", ""),
             "host": p.get("bo7_title", ""), "project": p.get("project"), "arena": arena, "skip": None}
        if arena:
            e["mode"] = "survival"
            e["row"] = cfg["survival_rows"].get("%s/%s" % (e["bo7map"], arena))
            if not e["row"]:
                e["skip"] = "Survival arena %s/%s has no row in survival_rows (%s)" % (e["bo7map"], arena, SCRIPT_FILE)
        else:
            e["mode"] = "solo"
            e["row"] = SOLO_ROWS.get(e["bo7map"])
            if not e["row"]:
                e["skip"] = "no solo row for host %s" % e["bo7map"]
        out.append(e)
    missing = [m for m in cfg["maps"] if m not in [p["key"] for p in info["packs"]]]
    for m in missing:
        out.append({"key": m, "title": m, "bo7map": "", "host": "", "project": None, "arena": None, "mode": "solo",
                    "row": None, "skip": "not in the bundle"})
    return out


# ===================================================================================================== log parsing
def parse_map_log(text, key):
    """one map's poi_reg.log text -> {summary, selftest, zspawn, unstuck, crash, lobby_fail, in_match, ...}"""
    import map_live_results as LR
    k = re.escape(key)
    rx = re.compile(r"blackwing status: (?:geo_)?%s_(st|dbg) = (.*)$" % k)
    out = {"pid": None, "in_match": False, "match_ended": False, "selftest": None, "summary": None,
           "zspawn": None, "unstuck": None, "zspawn_lines": 0, "unstuck_lines": 0, "crash": [], "lobby_fail": 0,
           "status_lines": 0, "progress": None}
    for ln in text.splitlines():
        if out["pid"] is None:
            m = re.match(r"---- pid (\d+)", ln)
            if m:
                out["pid"] = int(m.group(1))
        if "in-match loop running" in ln:
            out["in_match"] = True
        if "back from a match" in ln:
            out["match_ended"] = True
        if "CRASH code" in ln:
            out["crash"].append(ln.strip()[:200])
        if any(s in ln for s in LOBBY_FAIL):
            out["lobby_fail"] += 1
        m = rx.search(ln)
        if not m:
            continue
        out["status_lines"] += 1
        val = m.group(2).strip()
        c = LR.RE_COUNT.match(val)
        if c:
            out[c.group(1)] = int(c.group(2))
            out[c.group(1) + "_lines"] += 1
            continue
        if m.group(1) == "st" and val.startswith("selftest:"):
            body = val[len("selftest:"):].strip()
            s = LR.parse_summary(body)
            if s:
                out["selftest"], out["summary"] = body, s
            else:
                out["progress"] = body[:200]
    return out


def judge(entry, res, parsed):
    """-> (verdict PASS / WARN / FAIL / SKIP / STOPPED, [issues])"""
    if entry.get("skip"):
        return "SKIP", [entry["skip"]]
    issues = []
    if res.get("stopped"):
        return "STOPPED", [res.get("error") or "stopped"]
    match, end = res.get("match", "none"), res.get("end") or ""
    crash = match in ("crash", "gone") or end.startswith("CRASH") or parsed["crash"]
    if crash:
        issues.append("crash: %s" % (end if end.startswith("CRASH") else (parsed["crash"][:1] or [match])[0]))
    elif match != "match":
        why = "lobby failed twice (private party down)" if match == "lobby_fail" or parsed["lobby_fail"] else match
        issues.append("no match: %s (attempts %s)" % (why, res.get("attempts")))
    elif parsed["lobby_fail"] and (res.get("attempts") or 1) > 1:
        issues.append("lobby retry needed (%d 'private party down')" % parsed["lobby_fail"])
    s = parsed.get("summary")
    fail = bool(crash)
    warn = match != "match" and not crash
    if match == "match" and not s:
        issues.append("no self-test summary (%s)" % (parsed.get("progress") or "no self-test line"))
        warn = True
    if s:
        if s["walls_blocked"] < s["walls_tested"]:
            names = ", ".join("%s x%d" % kv for kv in sorted(s["fail_boxes"].items())) or "unnamed"
            issues.append("walls %d/%d blocked (fail: %s)" % (s["walls_blocked"], s["walls_tested"], names))
            fail = True
        if s["nav_rooms"] < s["nav_total"]:
            issues.append("nav rooms %d/%d" % (s["nav_rooms"], s["nav_total"]))
            fail = True
        j = s.get("jump")
        if j and j["held"] < j["tried"]:
            issues.append("jump %d/%d held (over: %s)" % (j["held"], j["tried"], " ".join(j["over"]) or "-"))
            warn = True
        dw = s.get("doorway")
        if dw and dw["result"].lower().startswith("fail"):
            issues.append("doorway %s" % dw["text"][:120])
            warn = True
        for part in ("door", "pad"):
            if s[part].lower().startswith("fail"):
                issues.append("%s %s" % (part, s[part]))
                warn = True
    if res.get("error") and not res.get("stopped"):
        issues.append("error: %s" % res["error"][:200])
        warn = True
    return ("FAIL" if fail else "WARN" if warn else "PASS"), issues


def map_row(entry, res, parsed, lr=None):
    """the report row for one map"""
    verdict, issues = judge(entry, res, parsed)
    s = parsed.get("summary") or {}
    row = {"key": entry["key"], "title": entry["title"], "bo7map": entry["bo7map"], "host": entry.get("host"),
           "mode": entry.get("mode"), "row": entry.get("row"), "verdict": verdict, "issues": issues,
           "runner_verdict": res.get("verdict"), "match": res.get("match"), "end": res.get("end"),
           "attempts": res.get("attempts"), "selftest": parsed.get("selftest") or res.get("selftest"),
           "walls": "%d/%d" % (s["walls_blocked"], s["walls_tested"]) if s else None,
           "wall_fails": s.get("fail_boxes") if s else {},
           "jump": ("%d/%d" % (s["jump"]["held"], s["jump"]["tried"])) if s and s.get("jump") else None,
           "doorway": (s["doorway"]["result"] if s and s.get("doorway") else None),
           "door": s.get("door"), "pad": s.get("pad"),
           "nav": "%d/%d" % (s["nav_rooms"], s["nav_total"]) if s else None,
           "zspawn": parsed.get("zspawn"), "unstuck": parsed.get("unstuck"), "crash_lines": parsed.get("crash"),
           "lobby_fail": parsed.get("lobby_fail"), "shots": res.get("shots") or [], "out": res.get("out"),
           "report": res.get("report"), "seconds": res.get("seconds")}
    if lr:
        row["badspots"] = len(lr.get("badspots") or [])
        row["failed_tiles"] = sorted({t.get("wall") or t.get("box") or "?" for t in lr.get("tiles") or []
                                      if t.get("result") == "FAILS"})
    return row


def live_results(entry, log_path, dbg_path=None):
    """map_live_results.collect_results on the copied log (+ dbg json) -> dict or None"""
    if not entry.get("project") or not os.path.isfile(entry["project"]):
        return None
    try:
        import map_live_results as LR
        return LR.collect_results(entry["project"], log_path, dbg_path or os.path.join(
            os.path.dirname(log_path), "no_dbg.json"))
    except Exception:  # noqa: BLE001
        return None


# ===================================================================================================== report
def summary_line(rep):
    rows = rep["maps"]
    n = {v: sum(1 for r in rows if r["verdict"] == v) for v in ("PASS", "WARN", "FAIL", "SKIP", "STOPPED")}
    fixed = sum(1 for r in rows if r.get("before_verdict") in ("FAIL", "WARN") and r["verdict"] == "PASS")
    bad = ["%s %s" % (r["title"].split(" (")[0], (r["issues"] or ["?"])[0].split(" (")[0]) for r in rows
           if r["verdict"] == "FAIL"][:4]
    txt = "Overnight BO7 test %s (%s): %d maps - %d PASS%s, %d WARN, %d FAIL%s%s" % (
        rep["date"], rep["bundle"], len(rows), n["PASS"],
        " (%d auto-fixed)" % fixed if fixed else "",
        n["WARN"], n["FAIL"],
        ", %d skipped" % n["SKIP"] if n["SKIP"] else "", ", %d stopped" % n["STOPPED"] if n["STOPPED"] else "")
    if bad:
        txt += " (%s)" % "; ".join(bad)
    if rep.get("walls"):
        txt += "; wall pieces: %s" % ", ".join("%s %s" % (h, w.get("verdict")) for h, w in rep["walls"].items())
    if rep.get("dry_run"):
        txt += " [DRY RUN: nothing ran]"
    elif not rep.get("finished"):
        txt += " [not finished]"
    return txt


def _link(p):
    return "[%s](file:///%s)" % (os.path.basename(p), p.replace("\\", "/"))


def report_md(rep):
    md = ["# Overnight BO7 test %s" % rep["date"], "",
          "**%s**" % rep["summary_line"], "",
          "- Bundle: %s (%s)" % (rep["bundle"], rep.get("bundle_json", "")),
          "- Run %s, started %s, %s%s" % (rep["run_id"], rep["started"], "finished " + rep["ended"] if rep.get(
              "finished") else "NOT finished (last update %s)" % rep.get("updated"),
              ", DRY RUN" if rep.get("dry_run") else ""),
          "- Budgets: %.0f min watch per map, match wait %.0f min, %.1f h overall" % (
              rep["cfg"]["minutes"], rep["cfg"]["match_timeout"], rep["cfg"]["hours"])]
    tested = [r for r in rep["maps"] if r["verdict"] in ("PASS", "WARN", "FAIL")]
    if tested:
        passed = sum(1 for r in tested if r["verdict"] == "PASS")
        fixed_n = sum(1 for r in tested if r.get("before_verdict") in ("FAIL", "WARN") and r["verdict"] == "PASS")
        attempted_fix = sum(1 for r in tested if r.get("fixes"))
        secs = [r["seconds"] for r in tested if isinstance(r.get("seconds"), (int, float))]
        avg_m = (sum(secs) / len(secs) / 60.0) if secs else 0.0
        md.append("- Health: **%.0f%% pass rate** (%d/%d), auto-fixed **%d/%d** repaired map(s), avg **%.1f min/map**"
                  % (100.0 * passed / len(tested), passed, len(tested), fixed_n, attempted_fix, avg_m))
    md += ["",
           "| Map | Host | Verdict | Walls | Jump | Doorway | Door | Pad | Nav | zspawn | unstuck | Issues |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["maps"]:
        md.append("| %s | %s %s %s | **%s** | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["key"], r.get("host") or r["bo7map"], r.get("mode") or "", r.get("row") or "", r["verdict"],
            r.get("walls") or "-", r.get("jump") or "-", r.get("doorway") or "-", r.get("door") or "-",
            r.get("pad") or "-", r.get("nav") or "-", "-" if r.get("zspawn") is None else r["zspawn"],
            "-" if r.get("unstuck") is None else r["unstuck"], "; ".join(r["issues"]).replace("|", "/") or "-"))
    for r in rep["maps"]:
        md += ["", "## %s - %s" % (r["key"], r["verdict"]), "",
               "- %s on %s (%s row %s)" % (r["title"], r.get("host") or r["bo7map"], r.get("mode"), r.get("row")),
               "- Match: %s, attempts %s, watch end: %s, runner verdict %s" % (
                   r.get("match"), r.get("attempts"), r.get("end"), r.get("runner_verdict")),
               "- Self-test: %s" % (r.get("selftest") or "none")]
        if r.get("wall_fails"):
            md.append("- Wall fails: %s" % ", ".join("%s x%d" % kv for kv in sorted(r["wall_fails"].items())))
        if r.get("failed_tiles"):
            md.append("- Failed tiles (map_live_results): %s; bad spots %s" % (", ".join(r["failed_tiles"]),
                                                                                r.get("badspots")))
        if r.get("crash_lines"):
            md.append("- Crash: %s" % r["crash_lines"][0])
        if r.get("crash_file"):
            md.append("- Crash dump: %s%s" % (_link(r["crash_file"]),
                                              (" (`%s`)" % r["crash_sig"]) if r.get("crash_sig") else ""))
        if r.get("lobby_fail"):
            md.append("- Lobby: %d 'private party down' line(s)" % r["lobby_fail"])
        if r.get("fixes"):
            bf = r.get("before_verdict")
            tag = ("%s -> %s" % (bf, r["verdict"])) if bf else r["verdict"]
            md.append("- Auto-fixes (%s): %s" % (tag, "; ".join(r["fixes"])))
        if r.get("shots"):
            md.append("- Screenshots: " + ", ".join(_link(s) for s in r["shots"]))
        if r.get("report"):
            md.append("- Run report: " + _link(r["report"]))
    pref = rep.get("preflight_fixes") or []
    map_fixes = [r for r in rep["maps"] if r.get("fixes")]
    if pref or map_fixes:
        md += ["", "## Auto-Fixes Applied", ""]
        for pfix in pref:
            md.append("- **Preflight**: %s" % pfix)
        for r in map_fixes:
            bf = r.get("before_verdict")
            chg = ("%s -> **%s**" % (bf, r["verdict"])) if bf else ("**%s**" % r["verdict"])
            md.append("- **%s** (%s): %s" % (r["key"], chg, "; ".join(r["fixes"])))
    if rep.get("walls"):
        md += ["", "## Wall pieces on every host", ""]
        for h, w in rep["walls"].items():
            md.append("- **%s** (%s): %s - %s" % (h, w.get("title", ""), w.get("verdict"), w.get("note", "")))
            for cls, st in sorted((w.get("classes") or {}).items()):
                md.append("    - %s: %s" % (cls, st))
            for ch in w.get("changes") or []:
                md.append("    - %s: %s -> %s%s" % (ch[0], ch[1] or "(default)", ch[2],
                                                    "" if w.get("applied") else " [dry run]"))
    return "\n".join(md) + "\n"


def write_report(rep, folder=None):
    folder = folder or REPORTS
    os.makedirs(folder, exist_ok=True)
    rep["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
    rep["summary_line"] = summary_line(rep)
    base = os.path.join(folder, "overnight_%s" % rep["date"])
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1, default=str)
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write(report_md(rep))
    return base + ".md"


# ===================================================================================================== state (resume)
def state_path(bundle):
    return os.path.join(bw_paths.logs(), "overnight", "state_%s.json" % bundle)


def load_state(bundle, keys, max_age_h=36.0):
    try:
        with open(state_path(bundle), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    if st.get("finished") or st.get("keys") != keys:
        return None
    if time.time() - st.get("started_ts", 0) > max_age_h * 3600:
        return None
    return st


def save_state(st):
    p = state_path(st["bundle"])
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1, default=str)
    os.replace(tmp, p)


class RunLock:
    """one overnight runner at a time (pid file)"""

    def __init__(self):
        self.path = os.path.join(bw_paths.logs(), "overnight", "running.lock")

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        try:
            with open(self.path, encoding="utf-8") as f:
                pid = int(json.load(f).get("pid", 0))
        except (OSError, ValueError, TypeError):
            pid = 0
        if pid and pid != os.getpid() and _pid_alive(pid):
            raise SystemExit("another overnight run is going (pid %d, %s)" % (pid, self.path))
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "since": datetime.datetime.now().isoformat(timespec="seconds")}, f)
        return self

    def __exit__(self, *a):
        try:
            os.remove(self.path)
        except OSError:
            pass


def _pid_alive(pid):
    import subprocess
    r = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True)
    return str(pid) in r.stdout


# ===================================================================================================== game helpers
def wait_game_free(cfg, safety, log):
    """never two BO7s: wait until no cod25-cod runs (up to wait_free min), else stop the run (never touched)"""
    import auto_tester_core as C
    t0 = time.time()
    said = False
    while C.game_pids():
        if time.time() - t0 > cfg["wait_free"] * 60:
            safety.stop("BO7 is still running after %.0f min (someone else's test?) - not touched, overnight stopped"
                        % cfg["wait_free"])
            raise C.StopRun(safety.reason)
        if not said:
            log("BO7 is running (pid %s): waiting up to %.0f min for it to close; never started twice" % (
                C.game_pids(), cfg["wait_free"]))
            said = True
        safety.sleep(30)


# ===================================================================================================== plan: maps
def _est_minutes(cfg):
    return cfg["match_timeout"] + cfg["minutes"] + MAP_OVERHEAD_MIN


# ===================================================================================================== auto-fix
def _crash_path():
    return os.path.join(bw_paths.kronos(), "crash", "crash.txt")


def _crash_mtime():
    p = _crash_path()
    try:
        return os.path.getmtime(p) if os.path.isfile(p) else 0.0
    except OSError:
        return 0.0


def _capture_crash(out_dir, prev_mtime, log):
    """If kronos\\crash\\crash.txt was updated during this map, copy it into out_dir and return (path, signature)."""
    p = _crash_path()
    mt = _crash_mtime()
    if mt <= prev_mtime or not os.path.isfile(p):
        return None, None
    dst = os.path.join(out_dir, "crash.txt")
    sig = None
    try:
        os.makedirs(out_dir, exist_ok=True)
        shutil.copy2(p, dst)
        with open(dst, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                s = ln.strip()
                if any(k in s for k in ("Exception", "EXCEPTION", "0xC000", "cod25-cod.exe+", "Fault", "Address")):
                    sig = s[:160]
                    break
        log("  captured new crash dump -> %s%s" % (dst, (" (%s)" % sig) if sig else ""))
        return dst, sig
    except OSError:
        return None, None


def _backup_file(path, label, log):
    """Backup a file via bw_backup (if available) or beside it as .bak_<stamp>."""
    if not path or not os.path.isfile(path):
        return None
    try:
        import bw_backup
        bdir = bw_backup.backup([path], label=label)
        log("  auto-fix backup: %s" % bdir)
        return bdir
    except Exception:  # noqa: BLE001
        dst = "%s.bak_%s" % (path, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        try:
            shutil.copy2(path, dst)
            return dst
        except OSError:
            return None


def preflight_heal(cfg, rep, dry_run, log):
    """Safe pre-flight repairs before overnight testing: stale GSC bundles + orphaned test mods."""
    if not cfg.get("auto_fix"):
        return []
    actions = []
    # 1. Check GSC bundles (stale bundles or loose scripts burning the 64-slot cap)
    try:
        import gsc_bundle as GB
        st = GB.status() if hasattr(GB, "status") else None
        needs_bundle = False
        if isinstance(st, dict):
            needs_bundle = bool(st.get("stale") or st.get("loose"))
        if needs_bundle:
            if dry_run:
                actions.append("[dry-run] would run gsc_bundle.install() to rebuild stale/loose GSC bundles")
            else:
                log("preflight auto-fix: rebuilding stale/loose GSC bundles via gsc_bundle.install()...")
                rc = GB.install()
                actions.append("rebuilt GSC bundles (rc=%s)" % rc)
    except Exception as ex:  # noqa: BLE001
        log("preflight GSC check skipped: %s" % ex)
    # 2. Clean orphaned wall_piece_check test mods left in kronos\mods from an earlier crash
    mods_dir = bw_paths.kronos_mods()
    if os.path.isdir(mods_dir):
        for name in sorted(os.listdir(mods_dir)):
            if name.startswith("blackwing_wpc_"):
                full = os.path.join(mods_dir, name)
                if dry_run:
                    actions.append("[dry-run] would remove orphaned wall_piece_check mod %s" % name)
                else:
                    try:
                        shutil.rmtree(full)
                        actions.append("removed orphaned wall_piece_check mod %s" % name)
                    except OSError as ex:
                        log("preflight could not remove %s: %s" % (name, ex))
    if actions:
        rep.setdefault("preflight_fixes", []).extend(actions)
        for a in actions:
            log("  PREFLIGHT FIX: %s" % a)
    return actions


def auto_fix_map(entry, row, lr, cfg, rep, dry_run, log):
    """Attempt safe, deterministic repairs for a map that finished FAIL or WARN.
    Returns {"fixes": [str], "retest": bool}."""
    out = {"fixes": [], "retest": False}
    if not cfg.get("auto_fix") or row.get("verdict") not in ("FAIL", "WARN"):
        return out
    key = entry["key"]
    host = entry.get("bo7map") or ""
    proj = entry.get("project")
    # 1. Transient lobby failure ("private party down"): wait and retry once
    if row.get("match") == "lobby_fail" or (row.get("match") != "match" and row.get("lobby_fail")):
        out["fixes"].append("transient BO7 lobby failure detected: queued 1 clean retry after 20s cooldown")
        out["retest"] = True
        if not dry_run:
            time.sleep(20)
        return out
    # 2. Wall / jump / badspot failures -> run map_live_results.fix_walls + wall_piece_check.apply
    has_wall_issue = bool(row.get("wall_fails") or row.get("failed_tiles") or (row.get("badspots") or 0) > 0)
    if row.get("jump"):
        parts = row["jump"].split("/")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() and int(parts[0]) < int(parts[1]):
            has_wall_issue = True
    if has_wall_issue and proj and os.path.isfile(proj):
        try:
            import map_live_results as LR
            import wall_piece_check as WPC
            # First apply any already-proven host brush sources for this pack
            ap = WPC.apply(keys=[key], bo7map=host, write=not dry_run, log=lambda s: log("    [wpc] " + s))
            if ap.get("changes"):
                out["fixes"].append("wall_piece_check applied %d proven brush source(s) on %s" % (len(ap["changes"]), host))
                out["retest"] = True
            # Run map_live_results.fix_walls to diagnose remaining wall/jump failures
            fw = LR.fix_walls(proj, results=lr, dry_run=dry_run, log=lambda s: log("    [fix_walls] " + s))
            if fw.get("wall_piece_check"):
                rep.setdefault("wpc_needed", [])
                if host and host not in rep["wpc_needed"]:
                    rep["wpc_needed"].append(host)
                out["fixes"].append("queued unproven wall class(es) for host %s: %s" % (
                    host, ", ".join(sorted(fw["wall_piece_check"]))))
            # Apply generated _wallfix.json safely over project (after backup) if wall actions were written
            fix_out = fw.get("out")
            wall_acts = [a["kind"] for w in (fw.get("walls") or {}).values() for a in w.get("actions") or []
                         if a.get("kind") in ("raise_top", "swap_class", "switch_source")]
            if wall_acts and fix_out and os.path.isfile(fix_out) and not dry_run:
                _backup_file(proj, "overnight_wallfix_" + key, log)
                shutil.copy2(fix_out, proj)
                out["fixes"].append("applied %d wall fix(es) to %s (%s)" % (
                    len(wall_acts), os.path.basename(proj), ", ".join(sorted(set(wall_acts)))))
                # Try rebuilding the pack so the re-test runs the newly fixed geometry
                try:
                    import bo7_test_runner as TR
                    mi = TR._mi()
                    if hasattr(mi, "build_project"):
                        rc, _ = TR._call(mi.build_project, proj)
                        out["fixes"].append("rebuilt map pack after wall fix (rc=%s)" % rc)
                except Exception as rex:  # noqa: BLE001
                    log("  pack rebuild after wall fix skipped: %s" % rex)
                out["retest"] = True
            elif wall_acts and dry_run:
                out["fixes"].append("[dry-run] would apply %d wall fix(es) to %s" % (len(wall_acts), os.path.basename(proj)))
        except Exception as ex:  # noqa: BLE001
            log("  auto-fix wall repair error on %s: %s" % (key, ex))
    return out


def run_maps(cfg, info, bundle, rep, st, dry_run, log, safety, on_shot, t_run0,
             launch_authorized=False):
    import bo7_test_runner as TR
    entries = map_entries(info, cfg)
    root = os.path.join(bw_paths.logs(), "overnight", rep["run_id"])
    done = {r["key"] for r in rep["maps"]}
    for i, e in enumerate(entries):
        pre = "[dry-run] " if dry_run else ""
        log("%s===== map %d/%d: %s (%s) on %s, %s row %s" % (pre, i + 1, len(entries), e["key"], e["title"],
                                                              e["host"] or e["bo7map"], e["mode"], e["row"]))
        if e["key"] in done:
            log("  already done in this run (resume): %s" % next(r["verdict"] for r in rep["maps"] if r["key"] == e["key"]))
            continue
        if e["skip"]:
            log("  SKIP: %s" % e["skip"])
            rep["maps"].append(map_row(e, {}, parse_map_log("", e["key"])))
            continue
        left = cfg["hours"] * 60 - (time.time() - t_run0) / 60
        if not dry_run and left < _est_minutes(cfg):
            e2 = dict(e, skip="overall time budget: %.0f min left, a map needs ~%.0f" % (left, _est_minutes(cfg)))
            log("  SKIP: %s" % e2["skip"])
            rep["maps"].append(map_row(e2, {}, parse_map_log("", e["key"])))
            continue
        out = os.path.join(root, e["key"])
        plan = TR.make_plan(bundle=bundle, key=e["key"], row=e["row"], mode=e["mode"], minutes=cfg["minutes"],
                            match_timeout=cfg["match_timeout"], shots_every=cfg["shots_every"], after=cfg["after"],
                            out=out)
        plan["final_shot"] = True
        if dry_run:
            res = TR.run(plan, dry_run=True, log=lambda s: log("    " + s))
            log("  -> %s; then: parse %s\\poi_reg.log (status lines geo_%s_st / _dbg, map_live_results), "
                "judge PASS/WARN/FAIL, update the report + state" % (res["verdict"], out, e["key"]))
            continue
        wait_game_free(cfg, safety, log)
        tries = st["attempts"].get(e["key"], 0)
        if st.get("current") == e["key"] and tries >= 2:
            res = {"match": "none", "end": "", "error": "the overnight run stopped twice during this map (crash / "
                   "reboot?) - skipped", "verdict": "ERROR"}
            rep["maps"].append(map_row(e, res, parse_map_log("", e["key"])))
            rep["maps"][-1]["verdict"] = "FAIL"
            st["current"] = None
            save_state(st)
            write_report(rep)
            continue
        st["current"], st["attempts"][e["key"]] = e["key"], tries + 1
        st["current_backup"] = plan["backup"]
        save_state(st)
        t0 = time.time()
        crash_mt0 = _crash_mtime()
        res = TR.run(plan, dry_run=False, log=lambda s: log("  " + s), safety=safety, on_shot=on_shot,
                     launch_authorized=launch_authorized)
        res["seconds"] = int(time.time() - t0)
        res["out"] = out
        if res.get("stopped") or safety.stopped():       # STOP / Esc / prompt: not the map's fault, redo it on resume
            st["attempts"][e["key"]] = tries
            st["current"], st["current_backup"] = None, None
            save_state(st)
            write_report(rep)
            raise _Stopped(res.get("error") or safety.reason)
        logp = os.path.join(out, "poi_reg.log")
        text = TR.read_log(logp)
        parsed = parse_map_log(text, e["key"])
        dbg = os.path.join(out, "geo_port_dbg_%s.json" % e["key"])
        lr = live_results(e, logp, dbg if os.path.isfile(dbg) else None)
        row = map_row(e, res, parsed, lr)
        cfile, csig = _capture_crash(out, crash_mt0, log)
        if cfile:
            row["crash_file"] = cfile
            if csig:
                row["crash_sig"] = csig
        # Auto-fix broken maps + optional 1x re-test when time budget permits
        if cfg.get("auto_fix") and row["verdict"] in ("FAIL", "WARN"):
            fix_res = auto_fix_map(e, row, lr, cfg, rep, dry_run, log)
            if fix_res["fixes"]:
                row["fixes"] = fix_res["fixes"]
                log("  AUTO-FIX %s: %s" % (e["key"], "; ".join(fix_res["fixes"])))
            left_rt = cfg["hours"] * 60 - (time.time() - t_run0) / 60
            if fix_res["retest"] and cfg.get("fix_retest") and left_rt >= _est_minutes(cfg):
                log("  RE-TESTING %s after auto-fix..." % e["key"])
                before_v = row["verdict"]
                out_rt = os.path.join(root, e["key"] + "_retest")
                plan_rt = TR.make_plan(bundle=bundle, key=e["key"], row=e["row"], mode=e["mode"], minutes=cfg["minutes"],
                                       match_timeout=cfg["match_timeout"], shots_every=cfg["shots_every"],
                                       after=cfg["after"], out=out_rt)
                plan_rt["final_shot"] = True
                wait_game_free(cfg, safety, log)
                t_rt = time.time()
                res_rt = TR.run(plan_rt, dry_run=False, log=lambda s: log("  [retest] " + s), safety=safety,
                                on_shot=on_shot, launch_authorized=launch_authorized)
                res_rt["seconds"] = int(time.time() - t_rt)
                res_rt["out"] = out_rt
                if not (res_rt.get("stopped") or safety.stopped()):
                    logp_rt = os.path.join(out_rt, "poi_reg.log")
                    text_rt = TR.read_log(logp_rt)
                    parsed_rt = parse_map_log(text_rt, e["key"])
                    dbg_rt = os.path.join(out_rt, "geo_port_dbg_%s.json" % e["key"])
                    lr_rt = live_results(e, logp_rt, dbg_rt if os.path.isfile(dbg_rt) else None)
                    row_rt = map_row(e, res_rt, parsed_rt, lr_rt)
                    row_rt["fixes"] = fix_res["fixes"]
                    row_rt["before_verdict"] = before_v
                    row_rt["retested"] = True
                    row = row_rt
                    log("  RE-TEST %s: %s -> %s" % (e["key"], before_v, row["verdict"]))
        rep["maps"].append(row)
        st["current"], st["current_backup"] = None, None
        save_state(st)
        write_report(rep)
        log("  MAP %s: %s %s" % (e["key"], row["verdict"], "; ".join(row["issues"])))


class _Stopped(Exception):
    pass


# ===================================================================================================== plan: walls
def wall_hosts(info, cfg):
    hosts = {}
    for p in info["packs"]:
        if cfg["maps"] and p["key"] not in cfg["maps"]:
            continue
        hosts.setdefault(p.get("bo7map", ""), []).append(p["key"])
    return hosts


def _wpc_done(bo7map, t0, log_text):
    import wall_piece_check as WPC
    p = os.path.join(bw_paths.kronos(), WPC.STORE, bo7map + ".json")
    try:
        if os.path.getmtime(p) >= t0:
            with open(p, encoding="utf-8") as f:
                if str(json.load(f).get("values", {}).get("done", "")) == "1":
                    return "store %s done=1" % p
    except (OSError, ValueError):
        pass
    if re.search(r"bw_wpc_st = R \d+ %s DONE" % re.escape(bo7map), log_text):
        return "log: bw_wpc_st DONE"
    return None


def run_walls(cfg, info, rep, st, dry_run, log, safety, on_shot, t_run0):
    import wall_piece_check as WPC
    import bo7_test_runner as TR
    import auto_tester_core as C
    hosts = wall_hosts(info, cfg)
    live = WPC.live_dir()
    stage = WPC.mod_dir()
    root = os.path.join(bw_paths.logs(), "overnight", rep["run_id"], "wall_pieces")
    rep.setdefault("walls", {})
    pre = "[dry-run] " if dry_run else ""
    sl = TR.read_log(TR.paths()["statuslog"])
    if not all(('"%s"' % d) in sl for d in WPC.STATUS_DVARS):
        log("%snote: %s not in the status log lua: results come from the store kronos\\%s\\<map>.json only" % (
            pre, "/".join(WPC.STATUS_DVARS), WPC.STORE))
    log("%swall pieces: build the test mod -> %s (wall_piece_check.build, compile check)" % (pre, stage))
    built = None
    for n, (h, keys) in enumerate(sorted(hosts.items())):
        row = SOLO_ROWS.get(h)
        title = WPC.host_title(h)
        log("%s===== wall pieces %d/%d: host %s (%s), solo row %s, packs %s" % (pre, n + 1, len(hosts), h, title, row,
                                                                               ", ".join(keys)))
        if h in rep["walls"]:
            log("  already done in this run (resume): %s" % rep["walls"][h].get("verdict"))
            continue
        if not row:
            rep["walls"][h] = {"title": title, "verdict": "SKIP", "note": "no solo row for this host"}
            continue
        bk = os.path.join(bw_paths.backups(), "%s_overnight_wpc_%s" % (datetime.datetime.now().strftime(
            "%Y%m%d_%H%M"), h))
        out = os.path.join(root, h)
        steps = ["wait until no BO7 runs (never two)",
                 "backup %s (if there) -> %s" % (live, bk),
                 "copy %s -> %s (scripts\\compiled removed)" % (stage, live),
                 "launch + pack_match clicks: solo row %d (%s), wait for 'in-match loop running' (pid check, one "
                 "lobby retry)" % (row, title),
                 "watch up to %.0f min for DONE (kronos\\%s\\%s.json done=1 or 'bw_wpc_st = R n %s DONE'), "
                 "screenshot every %d s" % (cfg["wall_minutes"], WPC.STORE, h, h, cfg["shots_every"]),
                 "stop BO7; remove %s; put the backup back if there was one" % live,
                 "copy poi_reg.log -> %s; wall_piece_check.read_results(%s) -> data\\wall_sources\\%s.json" % (out, h, h),
                 "wall_piece_check.apply(keys=%s, bo7map=%s, write=%s)%s" % (
                     ",".join(keys), h, cfg["apply"], "" if cfg["apply"] else " = DRY RUN (report lists the changes)")]
        if dry_run:
            for k, s in enumerate(steps):
                log("    step %d: %s" % (k + 1, s))
            continue
        left = cfg["hours"] * 60 - (time.time() - t_run0) / 60
        if left < cfg["match_timeout"] + cfg["wall_minutes"] + MAP_OVERHEAD_MIN:
            rep["walls"][h] = {"title": title, "verdict": "SKIP", "note": "overall time budget"}
            write_report(rep)
            continue
        if built is None:
            b = WPC.build(log=lambda s: log("  " + s))
            built = b["ok"]
            if not built:
                rep["walls"]["_build"] = {"verdict": "FAIL", "note": "wall_piece_check build / compile check failed"}
                write_report(rep)
                return
        wait_game_free(cfg, safety, log)
        os.makedirs(out, exist_ok=True)
        had = os.path.isdir(live)
        if had:
            shutil.copytree(live, os.path.join(bk, os.path.basename(live)))
        st["wpc_installed"] = {"live": live, "backup": bk if had else None}
        save_state(st)
        res = {"verdict": "WARN", "title": title, "note": ""}
        t0 = time.time()
        plan = {"mode": "solo", "row": row, "match_timeout": cfg["match_timeout"], "out": out, "key": "wpc_" + h}
        try:
            if had:
                shutil.rmtree(live)
            shutil.copytree(stage, live, ignore=shutil.ignore_patterns("compiled"))
            log("  installed %s" % live)
            TR.prep_desktop(lambda s: log("  " + s), safety)
            match, pid, att = TR.launch_and_wait(plan, lambda s: log("  " + s), safety, on_shot)
            res.update(match=match, attempts=att)
            if match != "match":
                res["note"] = "no match (%s)" % match
                res["verdict"] = "FAIL" if match in ("crash", "gone") else "WARN"
            else:
                last, shots, why = -1e9, [], None
                while time.time() - t0 < (cfg["match_timeout"] + cfg["wall_minutes"]) * 60:
                    safety.sleep(10)
                    safety.check_security()
                    el = int(time.time() - t0)
                    if el - last >= cfg["shots_every"]:
                        try:
                            shots.append(C.save_screenshot(os.path.join(out, "shot_%04d.png" % el), small_only=True)[0])
                        except Exception:  # noqa: BLE001
                            pass
                        last = el
                    text = TR.read_log(TR.paths()["log"])
                    why = _wpc_done(h, t0, text)
                    if why:
                        break
                    if C.crash_window() or "CRASH code" in text[text.find("in-match loop running"):]:
                        why = "CRASH"
                        break
                    if pid not in C.game_pids():
                        why = "BO7 exited"
                        break
                res["shots"] = shots
                res["end"] = why or "time up"
                if why in ("CRASH", "BO7 exited"):
                    res.update(verdict="FAIL", note=why)
                elif why:
                    res["verdict"] = "PASS"
                else:
                    res.update(verdict="WARN", note="no DONE within %.0f min" % cfg["wall_minutes"])
        except C.StopRun as ex:
            res.update(verdict="STOPPED", note=str(ex))
        except Exception as ex:  # noqa: BLE001
            res.update(verdict="WARN", note="error: %s" % ex)
        finally:
            TR.stop_game(lambda s: log("  " + s))
            try:
                if os.path.isdir(live):
                    shutil.rmtree(live)
                if had:
                    shutil.copytree(os.path.join(bk, os.path.basename(live)), live)
                log("  removed %s%s" % (live, " (backup put back)" if had else ""))
                st["wpc_installed"] = None
                save_state(st)
            except OSError as ex:
                res["note"] += " | REMOVE FAILED: %s (backup %s)" % (ex, bk)
        logp = os.path.join(out, "poi_reg.log")
        try:
            shutil.copy2(TR.paths()["log"], logp)
        except OSError:
            logp = None
        try:
            got = WPC.read_results(bo7map=h, log_path=logp, write=True, log=lambda s: log("  " + s)).get(h)
            if got:
                res["classes"] = {c: v.get("status") for c, v in got["classes"].items()}
                ap = WPC.apply(keys=keys, bo7map=h, write=cfg["apply"], log=lambda s: log("  " + s))
                res["changes"], res["applied"] = ap["changes"], ap["written"]
                if any(v in ("none_block", "missing") for v in res["classes"].values()) and res["verdict"] == "PASS":
                    res["verdict"] = "WARN"
                res["note"] = (res["note"] + " " if res["note"] else "") + "%d class(es), %d change(s)%s" % (
                    len(res["classes"]), len(res["changes"]), "" if res["applied"] else " (dry run)")
            else:
                res["note"] += " no results read"
                if res["verdict"] == "PASS":
                    res["verdict"] = "WARN"
        except Exception as ex:  # noqa: BLE001
            res["note"] += " read/apply failed: %s" % ex
        rep["walls"][h] = res
        save_state(st)
        write_report(rep)
        if res["verdict"] == "STOPPED" or safety.stopped():
            raise _Stopped(res["note"])


# ===================================================================================================== run
def run(cfg, dry_run=True, log=print, safety=None, on_shot=None, report_dir=None,
        launch_authorized=False):
    """the whole overnight -> report dict (summary_line, maps, walls, report path)"""
    if not dry_run and not launch_authorized:
        message = "live overnight BO7 test refused: explicit owner authorization is required"
        log("AUTHORIZATION REQUIRED: " + message)
        return {"run_id": None, "maps": [], "walls": {}, "finished": False, "dry_run": False,
                "authorization_required": True, "error": message, "summary_line": "AUTHORIZATION_REQUIRED"}
    import auto_tester_core as C
    bundle = pick_bundle(cfg, log)
    info = bundle_info(bundle)
    keys = [p["key"] for p in info["packs"] if not cfg["maps"] or p["key"] in cfg["maps"]]
    now = datetime.datetime.now()
    st = None if dry_run or not cfg["resume"] else load_state(bundle, keys)
    if st:
        rep = st["report"]
        budget = lambda r: r.get("verdict") == "SKIP" and "budget" in " ".join(r.get("issues") or [r.get("note", "")])  # noqa: E731
        rep["maps"] = [r for r in rep["maps"] if not budget(r)]       # a resumed run has a new budget
        rep["walls"] = {h: w for h, w in (rep.get("walls") or {}).items()
                        if not budget(w) and w.get("verdict") != "STOPPED"}
        rep.pop("stopped", None)
        log("RESUME run %s: %d map(s) done, %d wall host(s) done%s" % (
            rep["run_id"], len(rep["maps"]), len(rep.get("walls") or {}),
            ", interrupted during %s" % st["current"] if st.get("current") else ""))
    else:
        rep = {"run_id": now.strftime("%Y%m%d_%H%M"), "date": now.strftime("%Y-%m-%d"), "bundle": bundle,
               "bundle_json": info["_path"], "started": now.isoformat(timespec="seconds"), "maps": [],
               "cfg": {k: v for k, v in cfg.items()}, "dry_run": dry_run, "finished": False}
        st = {"bundle": bundle, "keys": keys, "started_ts": time.time(), "attempts": {}, "current": None,
              "report": rep}
    rep["cfg"] = {k: v for k, v in cfg.items()}
    log("%sOVERNIGHT %s: bundle %s (%s), %d pack(s), plan %s, %.0f min per map + %.0f min match wait, %.1f h overall, "
        "after=%s, wall apply=%s" % ("[dry-run] " if dry_run else "", rep["run_id"], bundle, info["_path"], len(keys),
                                     cfg["plan"], cfg["minutes"], cfg["match_timeout"], cfg["hours"], cfg["after"],
                                     cfg["apply"]))
    if dry_run:
        log("[dry-run] state file %s (resume), report %s\\overnight_%s.md/.json, run folder %s" % (
            state_path(bundle), report_dir or REPORTS, rep["date"], os.path.join(bw_paths.logs(), "overnight",
                                                                                   rep["run_id"])))
    own = safety is None
    safety = safety or C.Safety()
    watching = (not dry_run) and own and safety.watch_esc()
    t_run0 = time.time()
    lock = None
    try:
        if not dry_run:
            lock = RunLock().__enter__()
            if st.get("wpc_installed"):                       # a wall run was cut off: take its mod out again
                w = st["wpc_installed"]
                wait_game_free(cfg, safety, log)
                if os.path.isdir(w["live"]):
                    shutil.rmtree(w["live"])
                if w.get("backup"):
                    shutil.copytree(os.path.join(w["backup"], os.path.basename(w["live"])), w["live"])
                log("resume: removed the leftover wall piece check mod %s" % w["live"])
                st["wpc_installed"] = None
            if st.get("current") and st.get("current_backup") and cfg["after"] == "restore" and \
                    os.path.isfile(os.path.join(st["current_backup"], "manifest.json")):
                import bo7_test_runner as TR                  # a map was cut off before its restore
                wait_game_free(cfg, safety, log)
                TR.restore(st["current_backup"], log)
                log("resume: restored %s (map %s was cut off)" % (st["current_backup"], st["current"]))
            save_state(st)
            write_report(rep, report_dir)
        preflight_heal(cfg, rep, dry_run, log)
        if cfg["plan"] in ("maps", "both"):
            run_maps(cfg, info, bundle, rep, st, dry_run, log, safety, on_shot, t_run0,
                     launch_authorized=launch_authorized)
        if cfg["plan"] in ("walls", "both") or (cfg.get("auto_fix") and rep.get("wpc_needed")):
            wall_cfg = dict(cfg, apply=True if cfg.get("auto_fix") else cfg["apply"])
            run_walls(wall_cfg, info, rep, st, dry_run, log, safety, on_shot, t_run0)
        rep["finished"] = not dry_run
        rep["ended"] = datetime.datetime.now().isoformat(timespec="seconds")
    except (_Stopped, C.StopRun) as ex:
        log("OVERNIGHT STOPPED: %s (state kept: the next run resumes)" % ex)
        rep["stopped"] = str(ex)
    finally:
        if watching:
            safety.end_watch()
        if not dry_run:
            if cfg["after"] == "off" and not C.game_pids():
                try:
                    import bo7_test_runner as TR
                    rc, out = TR._call(TR._mi().bundle_switch, "on", bundle)
                    log("end: bundle-switch on (every pack run 0): rc %s" % rc)
                except Exception as ex:  # noqa: BLE001
                    log("end: bundle-switch on failed: %s" % ex)
            st["report"] = rep
            st["finished"] = rep.get("finished", False)
            save_state(st)
            if lock:
                lock.__exit__()
    rep["summary_line"] = summary_line(rep)
    if not dry_run:
        rep["report"] = write_report(rep, report_dir)
        log("REPORT %s" % rep["report"])
    log("GROUP CHAT: " + rep["summary_line"])
    return rep


# ===================================================================================================== read-only report
def report_from_log(log_path, keys=None, bundle=None, cfg=None):
    """read-only: judge the maps of a poi_reg.log as if they ran (no game, no state) -> report dict"""
    import bo7_test_runner as TR
    text = TR.read_log(log_path)
    cfg = cfg or config()
    entries = []
    if bundle:
        entries = map_entries(bundle_info(bundle), dict(cfg, maps=keys or []))
        if not keys:                       # only the packs this log has lines for
            entries = [e for e in entries if parse_map_log(text, e["key"])["status_lines"]]
    else:
        found = sorted(set(re.findall(r"blackwing status: geo_(\S+?)_(?:st|dbg) = ", text)))
        entries = [{"key": k, "title": k, "bo7map": "", "host": "", "project": None, "mode": "?", "row": None,
                    "skip": None} for k in (keys or found)]
    parsed_any = parse_map_log(text, "\0")
    rep = {"run_id": "log", "date": datetime.date.today().isoformat(), "bundle": bundle or "-",
           "bundle_json": "read from %s" % log_path,
           "started": "-", "maps": [], "cfg": cfg, "finished": True, "ended": "-", "source_log": log_path}
    for e in entries:
        p = parse_map_log(text, e["key"])
        res = {"match": "match" if p["in_match"] else ("lobby_fail" if p["lobby_fail"] else "none"),
               "end": "CRASH (log)" if p["crash"] else ("match ended" if p["match_ended"] else "log read"),
               "attempts": 1, "selftest": p["selftest"]}
        if e.get("skip"):
            e = dict(e, skip=None)
        rep["maps"].append(map_row(e, res, p, live_results(e, log_path)))
    rep["summary_line"] = summary_line(rep)
    rep["log_facts"] = {"pid": parsed_any["pid"], "in_match": parsed_any["in_match"],
                        "lobby_fail": parsed_any["lobby_fail"], "crash": parsed_any["crash"]}
    return rep


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--parse-log", help="read-only: judge a poi_reg.log, print the report (writes nothing)")
    ap.add_argument("--keys", default="")
    ap.add_argument("--bundle")
    ap.add_argument("--out", help="with --parse-log: also write the .md/.json into this folder")
    a = ap.parse_args(argv)
    if a.parse_log:
        rep = report_from_log(a.parse_log, [k for k in a.keys.split(",") if k], a.bundle)
        print(json.dumps(rep["log_facts"]))
        print(report_md(rep))
        if a.out:
            print("wrote", write_report(rep, a.out))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
