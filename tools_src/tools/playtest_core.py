r"""playtest_core.py - what the Play Test Helper knows (12-02). Reads BO7's log, never touches the game.

Every automatic check is one of
  PASS      the log PROVES it worked
  FAIL      the log proves it did not
  WARN      worked, but something is odd
  NOT SEEN  nothing in the log about it (this is never counted as a pass)
The rest (does it look right? do zombies reach you?) are questions only the player can answer.

    py -3.12 playtest_core.py [--map mustafar] [--log FILE|live] [--json]     exit 0 = no FAIL, 1 = a FAIL, 2 = no match
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths  # noqa: E402

PASS, FAIL, WARN, NOSEE = "PASS", "FAIL", "WARN", "NOT SEEN"
OURS = re.compile(r"(^|[\\/])(bw_|blackwing|geo_|mustafar|harvest)", re.I)      # our script names


def live_log():
    return os.path.join(os.path.dirname(bw_paths.kronos()), "poi_reg.log")


def checklists():
    with open(os.path.join(bw_paths.workbench(), "data", "playtest", "checklists.json"), encoding="utf-8-sig") as fh:
        return json.load(fh)["checklists"]


def results_dir():
    return os.path.join(bw_paths.workbench(), "data", "playtest", "results")


def read_log(path):
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8", "replace")


def last_match(text):
    """The newest match in a log, or None. {slot, gametype, text, ended}. Text starts at the map's own load line."""
    text = text[max(0, text.rfind("---- pid ")):]
    fin = list(re.finditer(r"gsc: linker finalize [^\n]*?frontend=([01])", text))
    starts = [i for i, m in enumerate(fin) if m.group(1) == "0"]
    if not starts:
        return None
    i = starts[-1]
    while i and fin[i - 1].group(1) == "0":            # client + server side of one load, or a restart
        between = text[fin[i - 1].end():fin[i].start()]
        if "K4 save context slot=" in between:
            break
        i -= 1
    end = next((m.start() for m in fin[i:] if m.group(1) == "1"), None)
    begin = fin[i].start()
    body = text[begin:end]
    ctx = None
    for ctx in re.finditer(r"K4 save context slot=(\S+) gt=(\S+)", text[:begin]):
        pass
    ok = re.search(r"save init ok=1 slot=(\w+)", body)
    return {"slot": (ok or ctx).group(1) if ok or ctx else "", "gametype": ctx.group(2) if ctx else "",
            "loaded": bool(ok), "text": body, "ended": end is not None}


def last(pattern, text):
    m = None
    for m in re.finditer(pattern, text):
        pass
    return m


def evaluate(text, cl):
    """(match or None, [{id, title, status, detail}])"""
    m = last_match(text)
    out = []

    def add(cid, title, status, detail=""):
        out.append({"id": cid, "title": title, "status": status, "detail": detail})
    if not m:
        add("match", "A match was started", NOSEE, "no match in this log yet")
        return None, out
    t = m["text"]
    add("match", "A match was started", PASS if m["loaded"] else NOSEE,
        "%s, %s%s" % (m["slot"] or "?", m["gametype"] or "?", ", match is over" if m["ended"] else ""))
    if cl["slot"]:
        ok = m["slot"] == cl["slot"] and (not cl["gametype"] or not m["gametype"] or m["gametype"] == cl["gametype"])
        add("map", "It is the right map and mode", PASS if ok else FAIL,
            "" if ok else "this is %s (%s), it should be %s (%s)" % (m["slot"], m["gametype"], cl["slot"], cl["gametype"]))
        if not ok:
            return m, out                      # every other check would be about a different map
    if cl["pick"]:
        s = last(r"bw_startroom_st = ([^\r\n]+)", t)
        v = s.group(1) if s else ""
        add("pick", "Our map was switched on", NOSEE if not s else
            PASS if v.startswith("on ") and cl["pick"] in v.split("(")[0] else FAIL, v[:140])
    tm = last(r"testmode: (?:in match: test mode (ON|OFF)|gsc: loaded: switch file (ON|off))", t)
    if tm:
        on = "ON" in (tm.group(1), tm.group(2))
        add("testmode", "Test mode is off (a real play test)", WARN if on else PASS,
            "test mode is ON: you cannot die and have free points, so this does not prove the map is playable" if on else "")
    else:
        add("testmode", "Test mode is off (a real play test)", NOSEE)
    bad = set(re.findall(r"gsc: link (\S+) -> -\d+", t))
    bad |= {n for n in re.findall(r"gsc: (\S+) not linked", t) if OURS.search(n)}
    linked = len(re.findall(r"gsc: link \S+ -> 0", t))
    add("scripts", "All our scripts loaded", FAIL if bad else PASS if linked else NOSEE,
        "broken: " + ", ".join(sorted(bad)) if bad else "%d linked" % linked if linked else "")
    if cl["our_map"]:
        rooms = {}
        for r in re.finditer(r"room\.(r\w+): spawned (\d+) of (\d+) tiles, (\d+) without", t):
            rooms[r.group(1)] = (int(r.group(2)), int(r.group(3)), int(r.group(4)))
        short = sorted(k for k, (a, b, c) in rooms.items() if a < b or c)
        add("rooms", "The map's floors and walls were built", NOSEE if not rooms else FAIL if short else PASS,
            "not complete: " + ", ".join(short) if short else "%d room%s built" % (len(rooms), "" if len(rooms) == 1 else "s") if rooms else "")
        lk = last(r"look (\w*%s\w*): rooms shown (\d+)[^\r\n]*?props live (\d+) of cap (\d+), failed spawns (\d+)"
                  % re.escape(cl["pick"]), t)
        if not lk:
            add("look", "The Mustafar look (scenery) is showing" if cl["pick"] == "mustafar" else "The scenery is showing", NOSEE)
        else:
            live, fails = int(lk.group(3)), int(lk.group(5))
            add("look", "The Mustafar look (scenery) is showing" if cl["pick"] == "mustafar" else "The scenery is showing",
                FAIL if not live else WARN if fails else PASS,
                "%d pieces showing%s" % (live, ", %d failed" % fails if fails else ""))
        moves = re.findall(r"start_move_0: ([^\r\n]+)", t)
        back = [x for x in moves if "put back by the host" in x]
        stay = last(r"start_ok_0: ([^\r\n]+)", t)
        add("stay", "You stayed on the pad", WARN if back else PASS if stay else NOSEE,
            "the game pulled you off the pad %d time%s and our script put you back%s"
            % (len(back), "" if len(back) == 1 else "s", "; after that you stayed" if stay else "") if back else
            stay.group(1)[:120] if stay else "")
        zs = re.findall(r"zspawn \d+: room spawn \d+ \((\d+) from", t)
        add("zspawn", "Zombies come in inside our map", PASS if zs else NOSEE,
            "%d seen, nearest %d, farthest %d units from you" % (len(zs), min(map(int, zs)), max(map(int, zs))) if zs else "")
        un = [int(x) for x in re.findall(r"unstuck (\d+):", t)]
        if un:
            add("stuck", "Zombies got stuck", WARN, "%d had to be moved to you" % len(set(un)))
    rounds = [int(x) for x in re.findall(r"gsc modes: round (\d+)", t)]
    top = max(rounds) if rounds else 0
    add("rounds", "Rounds move on", NOSEE if top < 2 else PASS, "highest round: %d" % top if top else "")
    return m, out


def verdict(checks, answers):
    """one plain line. Never 'works' while something is unanswered or not seen."""
    f = [c for c in checks if c["status"] == FAIL]
    no = [a for a in answers.values() if a.get("answer") == "no"]
    if f or no:
        return "PROBLEMS: %d" % (len(f) + len(no))
    if checks and checks[0]["status"] != PASS:
        return "NOT TESTED"
    if any(c["id"] == "testmode" and c["status"] == WARN for c in checks):
        return "NOT A REAL TEST (test mode was on)"
    open_ = sum(c["status"] == NOSEE for c in checks) + sum(a.get("answer") not in ("yes", "no") for a in answers.values())
    if open_:
        return "NOT FINISHED: %d not checked yet" % open_
    return "WORKS" + (" (with warnings)" if any(c["status"] == WARN for c in checks) else "")


def make_result(cl, checks, answers, log, match=None):
    ans = {q["id"]: dict({"answer": "", "note": ""}, **answers.get(q["id"], {})) for q in cl["questions"]}
    return {"version": 1, "checklist": cl["id"], "name": cl["name"],
            "saved": datetime.datetime.now().isoformat(timespec="seconds"), "log": os.path.basename(log),
            "map": match["slot"] if match else "", "gametype": match["gametype"] if match else "",
            "verdict": verdict(checks, ans), "checks": checks, "answers": ans}


def save_result(res, folder=None):
    d = folder or results_dir()
    os.makedirs(d, exist_ok=True)
    base = os.path.join(d, "%s_%s" % (res["checklist"], re.sub(r"\D", "", res["saved"])))
    p, n = base + ".json", 2
    while os.path.exists(p):
        p, n = "%s_%d.json" % (base, n), n + 1
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, ensure_ascii=False)
    return p


def history(folder=None):
    d, out = folder or results_dir(), []
    for n in os.listdir(d) if os.path.isdir(d) else []:
        if n.endswith(".json"):
            try:
                with open(os.path.join(d, n), encoding="utf-8") as fh:
                    r = json.load(fh)
                out.append((r["saved"], r["name"], r["verdict"]))
            except (OSError, ValueError, KeyError):
                continue
    return sorted(out, reverse=True)


def report(res, cl):
    o = ["PLAY TEST - %s" % res["name"], "%s   log: %s" % (res["saved"].replace("T", " "), res["log"]),
         "Result: %s" % res["verdict"], "", "From the log:"]
    o += ["  %-8s  %s%s" % (c["status"], c["title"], " - " + c["detail"] if c["detail"] else "") for c in res["checks"]]
    o += ["", "From the player:"]
    for q in cl["questions"]:
        a = res["answers"][q["id"]]
        o.append("  %-11s  %s%s" % ((a["answer"] or "not checked").upper(), q["ask"], "  [%s]" % a["note"] if a["note"] else ""))
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check a play test from BO7's log (read only).")
    ap.add_argument("--map", default="mustafar")
    ap.add_argument("--log", default="live")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cl = next((c for c in checklists() if c["id"] == a.map), None)
    if not cl:
        ap.error("unknown map, use one of: " + ", ".join(c["id"] for c in checklists()))
    path = live_log() if a.log == "live" else a.log
    try:
        m, checks = evaluate(read_log(path), cl)
    except OSError as e:
        print("cannot read the log: %s" % e)
        return 2
    res = make_result(cl, checks, {}, path, m)
    print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else report(res, cl))
    return 2 if not m else 1 if any(c["status"] == FAIL for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
