"""chat_report.py - the overnight report in plain words, posted to the AI helpers' group chat.
(Renamed from test_chat_report.py to avoid unittest discovery collision with tools/tests/test_chat_report.py.)

test_everything_core.py calls post() at the end of an OVERNIGHT run. By hand:
    py -3.12 tools/chat_report.py show [report.json]     print the message of the newest (or this) run
    py -3.12 tools/chat_report.py post [report.json]     add it to the chat now (once per run)

The chat is the file group_chat.md (Settings > Paths > Group chat file, blank = off). We only ever ADD at the bottom.
A run is posted once: the marker "run <folder>" is searched in the chat first. Nothing personal goes in: the Windows
user name, the PC name and e-mail addresses are taken out.
Words: WORKS = the check passed. NEEDS FIXING = red. LOOK AT = yellow. NOT TESTED = skipped. An offline pass is never
called "works in the game": the two parts stay apart.
"""
import datetime
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
TOOLS_FILE = os.path.join(PROTO, "data", "test_everything", "bo7_tools.json")
MAX_LIST = 25


def chat_file():
    try:
        import bw_paths
        return bw_paths.group_chat() or ""
    except Exception:  # noqa: BLE001
        return ""


def clean(text):
    """one line, no personal info"""
    t = re.sub(r"\s+", " ", str(text)).strip()
    t = re.sub(r"(?i)[a-z]:[\\/]users[\\/][^\\/\s\"']+", "<home>", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<mail>", t)
    for v in (os.environ.get("USERNAME"), os.environ.get("COMPUTERNAME")):
        if v and len(v) >= 4:
            t = re.sub(r"(?i)(?<!\w)%s(?!\w)" % re.escape(v), "<pc>", t)
    return t


def short(text, n=150):
    t = clean(text)
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def reason(s, i):
    """what is wrong; for a unit test file the names of the failing tests instead of "rc 1\""""
    if s["id"] == "unit_tests" and i["status"] == "red":
        names = [m.group(1) for e in i["evidence"] for m in [re.match(r"(\w+) \(", e)] if m]
        if names:
            return short("%d of its tests fail: %s" % (len(names), ", ".join(names[:4])))
    return short(i["detail"])


def load_tools():
    """[(registry entry, {"state", "why"})] - what each tool can do in BO7 (data/test_everything/bo7_tools.json)"""
    try:
        with open(TOOLS_FILE, encoding="utf-8") as fh:
            known = json.load(fh)["tools"]
    except (OSError, ValueError, KeyError):
        known = {}
    out = []
    for p in sorted(glob.glob(os.path.join(HERE, "registry", "*.json"))):
        try:
            with open(p, encoding="utf-8-sig") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("id"):
            out.append((d, known.get(d["id"]) or {"state": "bo7", "why": ""}))
    return out


def tool_lines(rep, tools=None):
    """-> {"ok": [names], "bad": [lines], "part": [lines], "files": [lines], "bo3": [names], "unknown": [names]}"""
    rows = {}
    for s in rep.get("suites") or []:
        if s["id"] in ("tool_start", "unit_tests"):
            for i in s["items"]:
                rows[i["name"].lower()] = i
    r = {"ok": [], "bad": [], "part": [], "files": [], "bo3": [], "unknown": []}
    for d, k in (load_tools() if tools is None else tools):
        name = re.sub(r"^Blackwing ", "", d.get("name") or d["id"])
        want = [os.path.basename((d.get("script") or "").replace("\\", "/")).lower()]
        want += [m.lower() for m in re.findall(r"(test_\w+)\.py", str(d.get("tests") or ""))]
        hits = [rows[w] for w in want if w in rows]
        bad = [h for h in hits if h["status"] == "red"]
        if bad:
            r["bad"].append("%s: %s" % (name, short("; ".join("%s %s" % (b["name"], b["detail"]) for b in bad))))
        elif k["state"] == "part":
            r["part"].append("%s: %s" % (name, k["why"]))
        elif k["state"] == "files":
            r["files"].append("%s: %s" % (name, k["why"]))
        elif k["state"] == "bo3":
            r["bo3"].append(name)
        elif hits:
            r["ok"].append(name)
        else:
            r["unknown"].append(name)
    return r


def _split(rep, group):
    o = {"green": [], "yellow": [], "red": [], "skip": []}
    for s in rep.get("suites") or []:
        if s["group"] == group:
            for i in s["items"]:
                o[i["status"]].append((s, i))
    return o


def _reds(rep):
    return {(s["id"], i["name"]) for s in rep.get("suites") or [] for i in s["items"] if i["status"] == "red"}


def _done(rep):
    return {(s["id"], i["name"]) for s in rep.get("suites") or [] for i in s["items"] if i["status"] in ("green", "yellow")}


def _bul(L, rows, why=True, n=MAX_LIST):
    for s, i in rows[:n]:
        L.append("- %s > %s%s" % (re.sub(r"\s*\(.*", "", s["title"]), clean(i["name"]), ": " + reason(s, i) if why else ""))
    if len(rows) > n:
        L.append("- and %d more, see the report" % (len(rows) - n))


def marker(rep):
    f = os.path.normpath(rep["folder"])
    return "run %s/%s" % (os.path.basename(os.path.dirname(f)), os.path.basename(f))


def build(rep, prev=None, tools=None, when=None):
    """report dict (test_everything_core) -> the chat message"""
    when = when or datetime.datetime.now()
    off, ing = _split(rep, "offline"), _split(rep, "ingame")
    red = off["red"] + ing["red"]
    n_ing = sum(len(v) for v in ing.values())
    L = ["", "### overnight tester (%d-%d %s)" % (when.month, when.day, when.strftime("%H:%M"))]
    if rep.get("stopped"):
        L.append("The run was STOPPED early, so this is only part of it.")
    L.append("In BO7: %d work, %d need fixing, %d to look at, %d not tested. Checks without the game: %d pass, %d need fixing, "
             "%d to look at." % (len(ing["green"]), len(ing["red"]), len(ing["yellow"]), len(ing["skip"]), len(off["green"]),
                                 len(off["red"]), len(off["yellow"])))
    if not n_ing or n_ing == len(ing["skip"]):
        L.append("BO7 was not played in this run, so nothing here proves the game part.")
    if prev:
        was, now = _reds(prev), _reds(rep)
        fixed = sorted(was & _done(rep))
        new = sorted(now - was)
        if fixed:
            L.append("Fixed since the last run: " + ", ".join(clean(n) for _s, n in fixed[:12]) + (" ..." if len(fixed) > 12 else ""))
        if new:
            L.append("New problems since the last run: " + ", ".join(clean(n) for _s, n in new[:12]) + (" ..." if len(new) > 12 else ""))
    L += ["", "**NEEDS FIXING (%d)**" % len(red)]
    _bul(L, red)
    if not red:
        L.append("- nothing")
    if ing["green"]:
        L += ["", "**WORKS IN BO7 (%d)**" % len(ing["green"])]
        _bul(L, ing["green"], n=40)
    yel = ing["yellow"] + off["yellow"]
    if yel:
        L += ["", "**LOOK AT (%d)**" % len(yel)]
        _bul(L, yel, n=15)
    ran = {s["id"] for s in rep.get("suites") or []}
    skipped = ing["skip"] + off["skip"]
    L += ["", "**NOT TESTED**"]
    _bul(L, skipped, n=15)
    try:
        import test_everything_core as T
        for sid, _g, title, _f in T.SUITES:
            if sid not in ran:
                L.append("- %s (not part of this run)" % title)
    except ImportError:
        pass
    if L[-1] == "**NOT TESTED**":
        L.append("- everything on the list ran")
    if "tool_start" in ran or "unit_tests" in ran:
        t = tool_lines(rep, tools)
        L += ["", "**OUR TOOLS**"]
        L.append("- Open and pass their checks (%d): %s" % (len(t["ok"]), ", ".join(t["ok"]) or "none"))
        if t["bad"]:
            L.append("- Need fixing: " + " | ".join(t["bad"]))
        if t["part"]:
            L.append("- Only partly work in BO7: " + " | ".join(t["part"]))
        if t["files"]:
            L.append("- Do nothing in BO7 yet, only make files: " + " | ".join(t["files"]))
        if t["bo3"]:
            L.append("- BO3 only: " + ", ".join(t["bo3"]))
        if t["unknown"]:
            L.append("- No automatic check yet: " + ", ".join(t["unknown"]))
    L += ["", "Full report with pictures: %s (%s)" % (clean(os.path.join(rep["folder"], "report.html")), marker(rep)), ""]
    return "\n".join(L)


def previous(rep):
    """the newest finished overnight / all run before this one (for "fixed since")"""
    root = os.path.dirname(os.path.dirname(os.path.normpath(rep["folder"])))
    best = None
    for p in glob.glob(os.path.join(root, "testall_*", "run_*", "report.json")):
        if os.path.normpath(os.path.dirname(p)) == os.path.normpath(rep["folder"]):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        dry = not any(i["status"] in ("green", "red") for s in d.get("suites") or [] for i in s["items"])
        if not dry and d.get("secs") and d.get("started", "") < rep.get("started", "") and len(d.get("suites") or []) >= 5 and (
                best is None or d["started"] > best["started"]):
            best = d
    return best


def post(rep, path=None, log=print, prev=None, tools=None):
    """add the message to the chat once -> True when it was added"""
    path = chat_file() if path is None else path
    if not path:
        log("group chat: off (no file in Settings > Paths)")
        return False
    if not os.path.isfile(path):          # never start a second chat somewhere (Drive not running?)
        log("group chat: %s not found (is Google Drive running?), nothing posted" % path)
        return False
    with open(path, "rb") as fh:
        old = fh.read()
    if marker(rep).encode() + b")" in old:
        log("group chat: this run is already there")
        return False
    text = build(rep, prev if prev is not None else previous(rep), tools)
    nl = b"\r\n" if b"\r\n" in old[-4000:] else b"\n"
    data = text.encode("utf-8").replace(b"\n", nl)
    with open(path, "ab") as fh:
        fh.write((b"" if old.endswith(b"\n") else nl) + data)
    log("group chat: report posted")
    return True


def newest():
    import test_everything_core as T
    c = glob.glob(os.path.join(T.load_config()["logs_root"], "testall_*", "run_*", "report.json"))
    return max(c, key=os.path.getmtime) if c else None


def main(argv):
    if not argv or argv[0] not in ("show", "post"):
        print(__doc__)
        return 2
    p = argv[1] if len(argv) > 1 else newest()
    if not p:
        print("no report yet")
        return 1
    with open(p, encoding="utf-8") as fh:
        rep = json.load(fh)
    if argv[0] == "show":
        sys.stdout.reconfigure(encoding="utf-8")
        print(build(rep, previous(rep)))
        return 0
    return 0 if post(rep) else 1


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    sys.exit(main(sys.argv[1:]))
