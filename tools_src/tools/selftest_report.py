"""Blackwing Station BO7 self-test: poi_reg.log -> PASS / FAIL table (markdown).

The self-test (kronos\\mods\\blackwing_menu\\lua\\blackwing_selftest_post.lua + scripts\\zm_blackwing_selftest.gsc) logs
    k1 mod: selftest: FE <item> PASS|FAIL|SKIP|WAIT <detail>      front end (main menu / lobby); the BEST line per item
                                                                   in the session wins (PASS > SKIP > WAIT > FAIL)
    k1 mod: selftest: FE DONE pass=N fail=M skip=K
    k1 mod: selftest: START map=... players=... round=...          one in-match tour
    k1 mod: selftest: <area> <step> PASS|FAIL|SKIP <detail>
    k1 mod: selftest: DONE pass=N fail=M skip=K seconds=S map=...
The GSC also writes cod25\\kronos\\blackwing_selftest_out\\results.json (nengine store: line_001 ... + pass/fail/skip/done);
it is used when the log has no in-match lines (e.g. the Lua side did not drain the ring buffer).

Usage:
    py -3 selftest_report.py                       newest game session that ran the self-test, markdown to stdout
    py -3 selftest_report.py --out report.md       also write the table to a file
    py -3 selftest_report.py --fails               only FAIL (and WAIT) rows
    py -3 selftest_report.py --session all         every session in the log
    py -3 selftest_report.py --log <poi_reg.log> --results <results.json>
Exit code: 0 = no FAIL, 1 = at least one FAIL, 2 = no self-test lines found.
"""
import argparse
import json
import os
import re
import sys
import time

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    ROOT = bw_paths.cod25()
except ImportError:
    ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25")
DEF_LOG = os.path.join(ROOT, "poi_reg.log")
DEF_RESULTS = os.path.join(ROOT, "kronos", "blackwing_selftest_out", "results.json")
ROOMS_DBG = os.path.join(ROOT, "kronos", "blackwing_rooms_dbg", "state.json")

TAG = "k1 mod: selftest: "
VERDICTS = ("PASS", "FAIL", "SKIP", "WAIT")
# FE items: the BEST result of the session wins (a front-end rerun after a match must not turn a PASS into a FAIL)
RANK = {"PASS": 3, "SKIP": 2, "WAIT": 1, "FAIL": 0}
LINE_RE = re.compile(r"^(?P<area>\S+) (?P<step>\S+) (?P<v>PASS|FAIL|SKIP|WAIT)(?: (?P<detail>.*))?$")


def read_sessions(path):
    """Split poi_reg.log into game sessions ('---- pid N' lines). Returns [(pid, [lines])]."""
    sessions = []
    cur_pid, cur = "?", []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.rstrip("\r\n")
            if line.startswith("---- pid "):
                if cur:
                    sessions.append((cur_pid, cur))
                cur_pid, cur = line[9:].strip(), []
                continue
            cur.append(line)
    if cur:
        sessions.append((cur_pid, cur))
    return sessions


def parse_session(lines):
    """-> dict with fe (ordered item -> (verdict, detail)), fe_done, tours [ {start, rows, done} ], notes."""
    fe, fe_order, fe_done, fe_start = {}, [], None, None
    tours, tour = [], None
    notes = []
    for line in lines:
        i = line.find(TAG)
        if i < 0:
            low = line.lower()
            if "selftest" in low and ("err" in low or "unknown" in low or "link" in low):
                notes.append(line.strip())
            continue
        msg = line[i + len(TAG):].strip()
        if msg.startswith("FE "):
            body = msg[3:]
            if body.startswith("START"):
                fe_start = body
                continue
            if body.startswith("DONE"):
                fe_done = body
                continue
            m = LINE_RE.match("FE " + body)
            if m:
                item = m.group("step")
                new = (m.group("v"), m.group("detail") or "")
                if item not in fe:
                    fe_order.append(item)
                    fe[item] = new
                elif RANK.get(new[0], 0) >= RANK.get(fe[item][0], 0):
                    fe[item] = new
            else:
                notes.append("FE " + body)
            continue
        if msg.startswith("START "):
            tour = {"start": msg[6:], "rows": [], "done": None}
            tours.append(tour)
            continue
        if msg.startswith("DONE "):
            if tour is None:
                tour = {"start": "(start line missing)", "rows": [], "done": None}
                tours.append(tour)
            tour["done"] = msg[5:]
            tour = None
            continue
        m = LINE_RE.match(msg)
        if m:
            if tour is None:
                tour = {"start": "(start line missing)", "rows": [], "done": None}
                tours.append(tour)
            tour["rows"].append((m.group("area"), m.group("step"), m.group("v"), m.group("detail") or ""))
        else:
            notes.append(msg)
    return {"fe": fe, "fe_order": fe_order, "fe_done": fe_done, "fe_start": fe_start, "tours": tours, "notes": notes}


def read_results(path):
    """results.json (nengine store) -> tour dict or None."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    vals = data.get("values", data)
    keys = sorted(k for k in vals if k.startswith("line_"))
    tour = {"start": "(from results.json)", "rows": [], "done": None,
            "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))}
    for k in keys:
        msg = str(vals[k])
        if msg.startswith("START "):
            tour["start"] = msg[6:] + " (results.json)"
        elif msg.startswith("DONE "):
            tour["done"] = msg[5:]
        else:
            m = LINE_RE.match(msg)
            if m:
                tour["rows"].append((m.group("area"), m.group("step"), m.group("v"), m.group("detail") or ""))
    if not tour["rows"]:
        return None
    if tour["done"] is None and vals.get("done") not in (1, "1"):
        tour["done"] = "(not finished: the tour stopped or the game closed before DONE)"
    return tour


def md_escape(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def table(rows, fails_only):
    out = ["| Area | Step | Result | Detail |", "|---|---|---|---|"]
    n = 0
    for area, step, v, detail in rows:
        if fails_only and v not in ("FAIL", "WAIT"):
            continue
        mark = {"PASS": "PASS", "FAIL": "**FAIL**", "SKIP": "SKIP", "WAIT": "**WAIT**"}.get(v, v)
        out.append("| %s | %s | %s | %s |" % (md_escape(area), md_escape(step), mark, md_escape(detail)))
        n += 1
    if n == 0:
        out.append("| - | - | - | (none) |")
    return out


def counts(rows):
    c = {v: 0 for v in VERDICTS}
    for r in rows:
        c[r[2]] = c.get(r[2], 0) + 1
    return c


def report_session(pid, parsed, results_tour, fails_only):
    out = ["## Session pid %s" % pid, ""]
    all_fail = 0
    fe = parsed["fe"]
    if fe:
        fe_rows = [("FE", item, fe[item][0], fe[item][1]) for item in parsed["fe_order"]]
        c = counts(fe_rows)
        all_fail += c["FAIL"] + c["WAIT"]
        out.append("### Front end (main menu / lobby): %d pass, %d fail, %d skip, %d wait"
                   % (c["PASS"], c["FAIL"], c["SKIP"], c["WAIT"]))
        if parsed["fe_done"]:
            out.append("Logged summary: `%s`" % parsed["fe_done"])
        else:
            out.append("No FE DONE line (the Lua was reloaded or the game closed before the 120 s deadline): "
                       "WAIT rows were never settled.")
        out.append("")
        out += table(fe_rows, fails_only)
        out.append("")
    tours = list(parsed["tours"])
    if not tours and results_tour:
        tours.append(results_tour)
    for n, tour in enumerate(tours, 1):
        c = counts(tour["rows"])
        all_fail += c["FAIL"]
        out.append("### Match tour %d: %d pass, %d fail, %d skip" % (n, c["PASS"], c["FAIL"], c["SKIP"]))
        out.append("Start: `%s`" % tour["start"])
        out.append("Done: `%s`" % (tour["done"] or "(no DONE line: the tour did not finish)"))
        if tour.get("mtime"):
            out.append("results.json written %s" % tour["mtime"])
        out.append("")
        out += table(tour["rows"], fails_only)
        out.append("")
        hooks = [r for r in tour["rows"] if r[2] == "SKIP" and "needs hook" in r[3].lower()]
        if hooks:
            out.append("Needs a test hook: " + "; ".join("%s %s" % (r[0], r[1]) for r in hooks))
            out.append("")
    if not fe and not tours:
        out.append("(no self-test lines in this session)")
        out.append("")
    if parsed["notes"]:
        out.append("Other self-test lines / errors:")
        for line in parsed["notes"][:40]:
            out.append("- `%s`" % md_escape(line))
        out.append("")
    return out, all_fail


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", default=DEF_LOG)
    ap.add_argument("--results", default=DEF_RESULTS)
    ap.add_argument("--session", default="last", help="'last' (newest session with self-test lines) or 'all'")
    ap.add_argument("--fails", action="store_true", help="only FAIL / WAIT rows")
    ap.add_argument("--out", help="also write the markdown here")
    a = ap.parse_args(argv)

    if not os.path.isfile(a.log):
        print("log not found: %s" % a.log, file=sys.stderr)
        return 2
    sessions = read_sessions(a.log)
    parsed = [(pid, parse_session(lines)) for pid, lines in sessions]
    with_st = [(pid, p) for pid, p in parsed if p["fe"] or p["tours"]]
    results_tour = read_results(a.results)
    if a.session == "all":
        chosen = with_st
    else:
        chosen = with_st[-1:]
    if not chosen and results_tour:
        chosen = [(sessions[-1][0] if sessions else "?", {"fe": {}, "fe_order": [], "fe_done": None, "fe_start": None,
                                                         "tours": [], "notes": []})]
    if not chosen:
        print("# Blackwing self-test report\n\nNo `k1 mod: selftest:` lines in %s and no %s.\n"
              "Switch it on: py -3 selftest_switch.py on (or BO7 Settings > BLACKWING STATION: SELF-TEST)."
              % (a.log, a.results))
        return 2

    out = ["# Blackwing self-test report", "",
           "Log: `%s` (%s)" % (a.log, time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(a.log)))), ""]
    fails = 0
    for i, (pid, p) in enumerate(chosen):
        rt = results_tour if i == len(chosen) - 1 else None
        part, f = report_session(pid, p, rt, a.fails)
        out += part
        fails += f
    if os.path.isfile(ROOMS_DBG):
        try:
            with open(ROOMS_DBG, encoding="utf-8") as fh:
                rv = json.load(fh).get("values", {})
            last = rv.get("bw_blackwing.last")
            if last:
                out += ["Map layout debug (blackwing_rooms_dbg\\state.json, %s): `%s`" % (
                    time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(ROOMS_DBG))), md_escape(last)), ""]
        except (OSError, ValueError):
            pass
    text = "\n".join(out)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
