"""Blackwing Log Doctor - reads Black Ops 7's poi_reg.log (Kronos) and explains in plain English what happened.

Double-click it (or the Control Panel button). main pc helper LOG DOCTOR, 11-29.

What it shows for one game session (one "---- pid N" block of the log):
  Summary    start time, pid, mods, menus opened, matches/maps, how the session ended (normal / crash / still running)
  Problems   ranked: Com_ERROR, Lua errors (with the stack trace), GSC compile/link errors, missing images,
             our "blackwing ..." FAIL / warn lines, missing "loaded" lines (a Lua file that stopped), each with its log
             line, a plain-English cause, the file most likely responsible and a suggested fix
  Self-test  our self-test (selftest_report.py) and perk sweep (perktest_report.py) results as tables
  Diff       new problems and problems now gone, against the previous session's log
  Copy report  text to paste to Claude / ChatGPT

The patterns live in data\\log_doctor\\rules.json (re-read on every Analyze, so new lessons need no code change).
Logs: cod25\\poi_reg.log (live, overwritten each launch) and the copies in the logs folder (Settings > Paths).
Crash info: cod25\\kronos\\crash\\crash.txt (Kronos writes "CRASH code ..." there per pid).

Command line (for the Auto Tester and other tools; never opens a window):
  py -3 log_doctor.pyw --report <log>            plain-text report to stdout (use "live" for cod25\\poi_reg.log)
  py -3 log_doctor.pyw --report <log> --json     the same as JSON
  py -3 log_doctor.pyw --report <log> --prev <older log> | --no-diff
  py -3 log_doctor.pyw --report <log> --out report.txt
Exit code: 0 = no errors, 1 = at least one error (severity >= 70) or a crash, 2 = log missing / unreadable.

Read only: it never launches, closes or changes the game, Kronos or the mod files.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import bw_paths
    COD25 = bw_paths.cod25()
    WORKBENCH = bw_paths.workbench()
except ImportError:  # pragma: no cover
    bw_paths = None
    COD25 = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25")
    WORKBENCH = os.path.dirname(HERE)
try:
    import selftest_report as ST
except Exception:  # noqa: BLE001
    ST = None
try:
    import perktest_report as PT
except Exception:  # noqa: BLE001
    PT = None
try:
    import log_doctor_crash as LDC  # 12-01: crash-code table (rules.json "crash_codes")
except Exception:  # noqa: BLE001
    LDC = None
try:
    import bw_mods_ff_guard as MFFG  # ALLEN-SALVAGE-141: enabled mods' .ff must be real BO7 fastfiles
except Exception:  # noqa: BLE001
    MFFG = None
try:
    import maintenance_recovery as MR  # noqa: E402
except Exception:  # noqa: BLE001
    MR = None

APP = "Blackwing Log Doctor"
VERSION = "1.0"
KRONOS = os.path.join(COD25, "kronos")
MODS = os.path.join(KRONOS, "mods")
LIVE_LOG = os.path.join(COD25, "poi_reg.log")
CRASH_TXT = os.environ.get("BW_CRASH_TXT") or os.path.join(KRONOS, "crash", "crash.txt")
LAUNCHER_LOG = os.path.join(KRONOS, "launcher.log")
MODS_JSON = os.path.join(KRONOS, "mods.json")
LOG_DIRS = [os.environ.get("BW_LOG_DIR") or (bw_paths.logs() if bw_paths else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs"))]
RULES_FILE = os.path.join(WORKBENCH, "data", "log_doctor", "rules.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# Kronos sometimes writes two lines without a newline between them ("...sections 1)images: bw_face_x texture 1f").
GLUE_RE = re.compile(r"(?<=\S)(?=(?:k1 mods?: |images: \S+ texture |audio: \S+ -> |lobby: |lua: (?:zm hud|perk icons|theme)))")


def sev_label(s):
    if s >= 95:
        return "FATAL"
    if s >= 70:
        return "ERROR"
    if s >= 30:
        return "WARN"
    return "NOTE"


# ================================================================================================ reading
def load_rules(path=RULES_FILE):
    with open(path, encoding="utf-8-sig") as fh:
        r = json.load(fh)
    for rule in r.get("problem_rules", []):
        rule["_re"] = re.compile(rule["pattern"])
        rule["_unless"] = re.compile(rule["unless"]) if rule.get("unless") else None
    r["_ignore"] = [re.compile(p) for p in r.get("ignore", [])]
    for m in r.get("menus", []):
        m["_re"] = re.compile(m["pattern"])
    for e in r.get("expected_loads", []):
        e["_re"] = re.compile(e["pattern"])
    mm = r.get("match_markers", {})
    mm["_start"] = re.compile(mm.get("start", "gsc: linker finalize .* frontend=0"))
    mm["_map"] = [re.compile(p) for p in mm.get("map", [])]
    mm["_mode"] = [re.compile(p) for p in mm.get("mode", [])]
    for e in mm.get("events", []):
        e["_re"] = re.compile(e["pattern"])
    for h in r.get("test_fail_hints", []) + r.get("lua_message_hints", []):
        h["_re"] = re.compile(h["pattern"])
    return r


def read_sessions(path):
    """-> [(pid, [(lineno, clean_text, had_ctrl)])]. lineno is the real line in the file (1-based)."""
    sessions = []
    pid, cur = "?", []
    with open(path, "rb") as fh:
        data = fh.read()
    text = data.decode("utf-8", errors="replace")
    for n, raw in enumerate(text.split("\n"), 1):
        raw = raw.rstrip("\r")
        if raw.startswith("---- pid "):
            if cur:
                sessions.append((pid, cur))
            pid, cur = raw[9:].strip(), []
            continue
        had = bool(CTRL_RE.search(raw.replace("\t", "")))
        clean = CTRL_RE.sub("", raw) if had else raw
        parts = GLUE_RE.split(clean) if ("k1 mod" in clean[1:] or "images: " in clean[1:] or "audio: " in clean[1:]
                                         or "lobby: " in clean[1:] or "lua: " in clean[1:]) else [clean]
        for p in parts:
            if p:
                cur.append((n, p, had))
            elif len(parts) == 1:
                cur.append((n, "", had))
    if cur:
        sessions.append((pid, cur))
    return sessions


def crash_index(path=CRASH_TXT):
    """kronos\\crash\\crash.txt -> {pid: {"start": "2026-11-29 15:04:58", "lines": [...], "crash": [...]}}"""
    out = {}
    if not os.path.isfile(path):
        return out
    cur = None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.rstrip("\r\n")
            m = re.match(r"^---- (\S+ \S+) pid (\d+)", line)
            if m:
                cur = {"start": m.group(1), "lines": [], "crash": []}
                out[m.group(2)] = cur  # a reused pid: the newest entry wins
                continue
            if cur is not None and line.strip():
                cur["lines"].append(line)
                if line.startswith("CRASH") or (cur["crash"] and line.startswith("  ")):
                    cur["crash"].append(line)
    return out


def pid_running(pid):
    try:
        out = subprocess.run(["tasklist", "/FI", "PID eq %s" % pid, "/NH", "/FO", "CSV"], capture_output=True,
                             text=True, timeout=10, creationflags=NOWIN).stdout
        return "cod25" in out.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def file_times(path):
    st = os.stat(path)
    birth = getattr(st, "st_birthtime", None) or st.st_ctime
    return datetime.datetime.fromtimestamp(birth), datetime.datetime.fromtimestamp(st.st_mtime)


def list_logs():
    """newest first: [(path, label)]"""
    items = []
    if os.path.isfile(LIVE_LOG):
        items.append(LIVE_LOG)
    for d in LOG_DIRS:
        items += glob.glob(os.path.join(d, "*.log"))
    seen, out = set(), []
    for p in sorted(items, key=lambda p: os.path.getmtime(p), reverse=True):
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def first_pid(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for _ in range(5):
                line = fh.readline()
                if line.startswith("---- pid "):
                    return line[9:].strip()
    except OSError:
        pass
    return "?"


def find_previous(path, pid):
    """the newest other log (different pid) written before this one"""
    try:
        mine = os.path.getmtime(path)
    except OSError:
        return None
    best = None
    for p in list_logs():
        if os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(path)):
            continue
        t = os.path.getmtime(p)
        if t >= mine or first_pid(p) == pid:
            continue
        if best is None or t > os.path.getmtime(best):
            best = p
    return best


# ================================================================================================ files
class FileIndex:
    """basename -> full paths of every script / Lua file Kronos can load"""

    def __init__(self, rules):
        self.by_name = {}
        self.our_mods = set(rules.get("our_mods", []))
        roots = glob.glob(os.path.join(MODS, "*", "lua")) + glob.glob(os.path.join(MODS, "*", "gsc_src")) + \
            glob.glob(os.path.join(MODS, "*", "scripts")) + [os.path.join(KRONOS, "custom_scripts")]
        # gsc_src first (GSC 64 LIMIT 11-29): blackwing_menu's per-file sources, bundled into scripts\zm_bwb_*.gsc
        for r in roots:
            for dp, _dn, fns in os.walk(r):
                for f in fns:
                    if f.lower().endswith((".lua", ".gsc", ".gscc", ".csc")):
                        self.by_name.setdefault(f.lower(), []).append(os.path.join(dp, f))

    def locate(self, name):
        if not name:
            return ""
        if os.path.isabs(name) and os.path.exists(name):
            return name
        if os.path.exists(os.path.join(MODS, name)):
            return os.path.join(MODS, name)
        if os.path.exists(os.path.join(WORKBENCH, name)):
            return os.path.join(WORKBENCH, name)
        base = os.path.basename(name.replace("/", "\\")).lower()
        cands = list(self.by_name.get(base, []))
        if base.endswith(".gscc"):  # prefer the .gsc source next to compiled\
            cands = self.by_name.get(base[:-1], []) + cands
        elif base.endswith(".gsc"):
            cands += self.by_name.get(base + "c", [])
        if not cands:
            return ""
        cands.sort(key=lambda p: ("\\compiled\\" in p.lower(), not self.is_ours(p)))
        return cands[0]

    def is_ours(self, path):
        if not path:
            return False
        low = os.path.normcase(path)
        if os.path.normcase(WORKBENCH) in low:
            return True
        for m in self.our_mods:
            if os.path.normcase(os.path.join(MODS, m)) + os.sep in low + os.sep:
                return True
        return False


def fmt(template, groups):
    if not template:
        return ""

    class D(dict):
        def __missing__(self, k):
            return "?"
    try:
        return template.format_map(D({k: ("" if v is None else v) for k, v in groups.items()}))
    except (ValueError, IndexError):
        return template


def norm_sig(s):
    s = re.sub(r"0x[0-9a-fA-F]+|#x[0-9a-fA-F]+|[0-9a-fA-F]{8,}", "H", s or "")
    return re.sub(r"\d+", "N", s).strip()


# ================================================================================================ analysis
def analyze(path, rules=None, prev_path="auto", session=-1, _depth=0, crash_path=None):
    rules = rules or load_rules()
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    sessions = read_sessions(path)
    if not sessions:
        raise ValueError("empty log: %s" % path)
    pid, lines = sessions[session]
    fidx = FileIndex(rules)
    crashes = crash_index(crash_path or CRASH_TXT)
    birth, mtime = file_times(path)
    is_live = os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(LIVE_LOG))
    res = {"tool": APP, "version": VERSION, "log": path, "pid": pid, "is_live": is_live,
           "sessions_in_file": len(sessions), "line_count": lines[-1][0] if lines else 0,
           "size_kb": round(os.path.getsize(path) / 1024), "last_write": mtime.strftime("%Y-%m-%d %H:%M:%S")}
    ce = crashes.get(pid)
    res["start"] = ce["start"] if ce else birth.strftime("%Y-%m-%d %H:%M:%S")
    res["start_source"] = "kronos\\crash\\crash.txt" if ce else "file creation time"

    # ---- summary -------------------------------------------------------------------------------------------
    texts = [t for _n, t, _c in lines]
    mods_scripts, mods_line = [], ""
    for t in texts:
        m = re.match(r"^gsc: custom scripts from .*\\mods\\([^\\]+)\\scripts", t)
        if m and m.group(1) not in mods_scripts:
            mods_scripts.append(m.group(1))
        if not mods_line and re.match(r"^mods: \d+ installed, \d+ enabled", t):
            mods_line = t[6:]
    try:
        with open(MODS_JSON, encoding="utf-8-sig") as fh:
            mj = json.load(fh).get("enabled", {})
    except (OSError, ValueError):
        mj = {}
    custom = any(re.match(r"^gsc: custom scripts from .*\\kronos\\custom_scripts", t) for t in texts)
    res["mods"] = {"summary": mods_line, "with_scripts": mods_scripts, "custom_scripts_folder": custom,
                   "enabled_now_mods_json": sorted(k for k, v in mj.items() if v),
                   "disabled_now_mods_json": sorted(k for k, v in mj.items() if not v)}
    enabled = set(mods_scripts) or {k for k, v in mj.items() if v}
    if mods_scripts:  # Lua-only mods do not show up in the gsc list
        enabled |= {k for k, v in mj.items() if v}

    menus, seen_menu = [], set()
    for n, t, _c in lines:
        if "k1 mod" not in t:
            continue
        for m in rules.get("menus", []):
            mm = m["_re"].search(t)
            if mm:
                label = fmt(m["label"], mm.groupdict()).strip()
                if label not in seen_menu:
                    seen_menu.add(label)
                    menus.append({"label": label, "line": n})
    res["menus"] = menus

    mk = rules.get("match_markers", {})
    matches, cur = [], None
    last_finalize = None
    for n, t, _c in lines:
        if t.startswith("gsc: linker finalize"):
            last_finalize = ("match" if "frontend=0" in t else "menus", n)
        if mk["_start"].search(t):
            cur = {"line": n, "map": "", "mode": "", "events": []}
            # the save context line comes just BEFORE the finalize line
            for pm in mk["_mode"]:
                for _n2, t2, _c2 in reversed([x for x in lines if n - 400 < x[0] < n]):
                    g = pm.search(t2)
                    if g:
                        cur["mode"] = g.group("mode")
                        break
            matches.append(cur)
            continue
        if cur is None:
            continue
        if not cur["map"]:
            for pm in mk["_map"]:
                g = pm.search(t)
                if g:
                    cur["map"] = g.group("map")
                    break
        for e in mk.get("events", []):
            g = e["_re"].search(t)
            if g:
                lab = fmt(e["label"], g.groupdict())
                if lab not in [x["label"] for x in cur["events"]]:
                    cur["events"].append({"label": lab, "line": n})
    maps = rules.get("maps", {})
    for m in matches:
        m["map_label"] = maps.get(m["map"], m["map"] or "(map not logged)")
    res["matches"] = matches

    # ---- problems ------------------------------------------------------------------------------------------
    probs = {}   # sig -> problem

    def add(rule_id, kind, severity, line_no, line, cause, fix, file_hint="", lesson="", key="", extra=None,
            title=""):
        fpath = fidx.locate(file_hint) if file_hint else ""
        ours = fidx.is_ours(fpath) if fpath else None
        sev = severity
        if ours is False and severity >= 30:
            sev = max(30, severity - 25)  # third-party file: still shown, ranked below ours
        sig = rule_id + "|" + norm_sig(key or line)
        p = probs.get(sig)
        if p:
            p["count"] += 1
            if len(p["more_lines"]) < 5 and line_no not in p["more_lines"]:
                p["more_lines"].append(line_no)
            return p
        les = rules.get("lessons", {}).get(lesson) if lesson else None
        p = {"id": rule_id, "kind": kind, "severity": sev, "level": sev_label(sev), "line_no": line_no,
             "line": line[:600], "cause": cause, "fix": fix, "file": fpath or file_hint, "file_found": bool(fpath),
             "ours": ours, "lesson": lesson, "lesson_title": les["title"] if les else "",
             "lesson_text": les["text"] if les else "", "lesson_fix": les["fix"] if les else "",
             "count": 1, "more_lines": [], "sig": sig, "extra": extra or [],
             "title": title or ("%s: %s" % (kind, (line.strip()[:110] or "(empty)")))}
        probs[sig] = p
        return p

    mod_files = rules.get("modules", {})

    def module_file(t):
        m = re.match(r"^k1 mods?: ([\w .-]+?):", t)
        if not m:
            return ""
        tag = m.group(1)
        if tag in mod_files:
            return mod_files[tag]
        for k in sorted(mod_files, key=len, reverse=True):
            if tag.startswith(k):
                return mod_files[k]
        return ""

    counts = {}
    for idx, (n, t, _c) in enumerate(lines):
        if not t or any(r.search(t) for r in rules["_ignore"]):
            continue
        for rule in rules.get("problem_rules", []):
            m = rule["_re"].search(t)
            if not m:
                continue
            if rule["_unless"] and rule["_unless"].search(t):
                continue
            g = {k: v for k, v in m.groupdict().items() if v is not None}
            for k in ("name2", "name3"):
                if k in g and "name" not in g:
                    g["name"] = g[k]
            g.setdefault("msg", t)
            if "file" not in g:
                fm = re.search(r'\[string "([^"]+)"\]:(\d+)', t)
                if fm:
                    g["file"], g["line"] = fm.group(1), fm.group(2)
            if rule.get("min_count"):
                counts.setdefault(rule["id"], [n, t, 0])[2] += 1
                break
            file_hint = fmt(rule.get("file", ""), g) if rule.get("file") else (g.get("file") or module_file(t))
            extra = []
            if rule.get("traceback"):
                j = idx + 1
                while j < len(lines) and j < idx + 40 and (lines[j][1].startswith("\t") or
                                                           lines[j][1].startswith("stack traceback")):
                    extra.append(lines[j][1].strip())
                    j += 1
                ours_frame = None
                for fr in extra:
                    fm = re.search(r'\[string "([^"]+)"\]:(\d+)', fr)
                    if fm and ("\\mods\\" in fm.group(1) or fm.group(1).lower().endswith(".lua")):
                        ours_frame = (fm.group(1), fm.group(2))
                        break
                if ours_frame:
                    file_hint = ours_frame[0]
                    g["file"], g["line"] = ours_frame
            grp = rule.get("group", "line")
            key = rule["id"] if grp == "rule" else (g.get(grp) or t)
            cause = fmt(rule.get("cause", ""), g)
            fix = fmt(rule.get("fix", ""), g)
            lesson = rule.get("lesson", "")
            for h in rules.get("lua_message_hints", []) if rule["kind"] == "Lua error" else []:
                if h["_re"].search(g.get("msg", t)):
                    cause += " " + h["cause"]
                    fix = h["fix"] + (" " + fix if fix else "")
                    lesson = lesson or h.get("lesson", "")
                    break
            if rule.get("traceback") and extra and g.get("file"):
                cause += " The first of our files on the stack is %s line %s." % (os.path.basename(g["file"]),
                                                                                 g.get("line", "?"))
                if re.search(r"#x[0-9a-f]+:\d+:", g.get("msg", "")):
                    lesson = lesson or "lua_error_in_bo7_code"
            add(rule["id"], rule["kind"], rule["severity"], n, t, cause, fix, file_hint, lesson, key, extra)
            break
    for rule in rules.get("problem_rules", []):
        if rule.get("min_count") and rule["id"] in counts and counts[rule["id"]][2] >= rule["min_count"]:
            n, t, c = counts[rule["id"]]
            p = add(rule["id"], rule["kind"], rule["severity"], n, t, fmt(rule.get("cause", ""), {"count": c}),
                    fmt(rule.get("fix", ""), {"count": c}), rule.get("file", "") or module_file(t),
                    rule.get("lesson", ""), rule["id"])
            p["count"] = c

    # structural checks ----------------------------------------------------------------------------------------
    reached_menu = any("k1 mod" in t for t in texts)
    if reached_menu:
        for e in rules.get("expected_loads", []):
            if e.get("mod") and e["mod"] not in enabled:
                continue
            if not os.path.isfile(os.path.join(MODS, e["file"])) and os.path.isdir(MODS):
                continue  # the file is gone today: nothing to expect
            if not any(e["_re"].search(t) for t in texts):
                add("missing_loaded_line", "Lua file stopped", 75, 0, "(no line: '%s' never appeared)" % e["pattern"],
                    "%s (%s) never logged its 'loaded' line, so that file stopped before its end or never ran."
                    % (os.path.basename(e["file"]), e.get("label", "")),
                    "Look for a Lua error naming that file above; if there is none, look for a new global or an "
                    "error at the top level of the file.", e["file"], "lua_no_globals", e["file"],
                    title="Lua file stopped: %s (%s)" % (os.path.basename(e["file"]), e.get("label", "")))
    in_match = bool(matches)
    for e in rules.get("expected_links", []):
        if e.get("mod") and e["mod"] not in enabled:
            continue
        if not in_match:
            continue
        alts = [e["script"]] + list(e.get("or", []))  # GSC 64 LIMIT: the bundle or the old per-file name
        pat = re.compile(r"^gsc: link (%s) -> 0$" % "|".join(re.escape(a) for a in alts))
        if not any(pat.search(t) for t in texts):
            add("missing_link_line", "GSC link error", 85, matches[0]["line"],
                "(no 'gsc: link %s -> 0' line in the match)" % e["script"],
                "%s (%s) was never linked in the match, so it does not run." % (e["script"], e.get("label", "")),
                "Look for 'not linked' / 'unknown builtin' / compile errors for that file.", e["script"],
                "gsc_cross_file", e["script"], title="GSC not linked: %s" % e["script"])

    # GSC 64 LIMIT (11-29): Kronos places at most 64 custom scripts per session (fixed table in XINPUT9_1_0.dll)
    # and drops every later one WITHOUT a log line: "links stopped" after the 64th 'placed' line of a match.
    cap = int((rules.get("gsc_slot_cap") or {}).get("cap", 64))
    starts = [m["line"] for m in matches]
    for i, s0 in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else float("inf")
        seg = [(n, t) for n, t, _c in lines if s0 <= n < end]
        placed = []
        for n, t in seg:
            mm = re.match(r"^gsc: (\S+) -> [0-9a-fA-F]+ placed", t)
            if mm:
                placed.append((n, mm.group(1)))
        if len(placed) < cap:
            continue
        got = {f.lower() for _n, f in placed}
        dropped = []
        for _n, t in seg:
            if not t.startswith("gsc: custom scripts from "):
                continue
            d = t[len("gsc: custom scripts from "):].strip()
            if not os.path.isdir(d):
                continue
            fs = sorted((f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))), key=str.lower)
            cc = {os.path.splitext(f)[0].lower() for f in fs if f.lower().endswith(".gscc")}
            src = os.path.basename(os.path.dirname(d)) if os.path.basename(d).lower() == "scripts" else os.path.basename(d)
            for f in fs:
                lo = f.lower()
                if (lo.endswith(".gscc") or (lo.endswith(".gsc") and os.path.splitext(lo)[0] not in cc)) and lo not in got:
                    dropped.append("%s\\%s" % (src, f))
        n_last, f_last = placed[-1]
        add("gsc_slot_cap", "GSC slot cap", 93, n_last,
            "%d scripts placed, the last one %s; nothing after it was loaded" % (len(placed), f_last),
            "Kronos keeps at most %d custom GSC scripts per match and drops the rest silently. %d script(s) did "
            "NOT load (folders as they are now): %s" % (cap, len(dropped), ", ".join(dropped[:40]) or "(none found on disk)"),
            "Use fewer slots: our blackwing_menu GSC goes through tools\\gsc_bundle.py install (bundles zm_bwb_*.gsc); "
            "park test mods (geo probe / harvest test) or turn off a mod in mods.json. Check: gsc_bundle.py status.",
            "", "gsc_slot_cap", "cap%d" % i, extra=dropped[:60],
            title="GSC slot cap: links stopped at %d, %d script(s) not loaded" % (len(placed), len(dropped)))

    compiling = [(n, t[len("gsc: compiling "):].strip()) for n, t, _c in lines if t.startswith("gsc: compiling ")]
    for n, f in compiling:
        done = re.compile(r"^acts: Done into .*\\%sc\b" % re.escape(f))
        if not any(done.search(t) for n2, t, _c in lines if n2 >= n):
            add("compile_no_done", "GSC compile error", 88, n, "gsc: compiling " + f,
                "Kronos started compiling %s but acts never said 'Done into ... .gscc': the compile failed." % f,
                "Run 'acts gscc -g bo7_19' on %s and fix the line it names (release_check.py does this)." % f, f,
                "gsc_cross_file", f, title="GSC compile failed: %s" % f)

    ctrl = [(n, t) for n, t, c in lines if c]
    if ctrl:
        n0 = ctrl[0][0]
        raw_example = ""
        try:
            with open(path, "rb") as fh:
                for k, raw in enumerate(fh, 1):
                    if k == n0:
                        raw_example = raw.decode("utf-8", "replace").rstrip("\r\n")
                        break
        except OSError:
            pass
        shown = CTRL_RE.sub(lambda m: "\\%d" % ord(m.group(0)), raw_example)[:200]
        add("control_bytes", "Lesson", 6, n0, shown or ctrl[0][1],
            "%d lines carry hidden control bytes (shown as \\31 etc.). BO7 puts them in front of tab and category "
            "names, so a plain compare fails." % len(ctrl),
            "Any code that matches BO7 names must strip them first (gsub('%c','')).", "", "control_byte",
            "control_bytes", title="Hidden control bytes in BO7 names (%d lines)" % len(ctrl))

    first_img = next((n for n, t, _c in lines if t.startswith("images: bw_")), None)
    if first_img:
        early = [(n, t) for n, t, _c in lines if n < first_img and re.search(r"blackwing pass: picture \S+ -> resolved", t)]
        if early:
            add("images_early", "Missing image", 30, early[0][0], early[0][1],
                "%d pictures were asked for before Kronos made our textures (first 'images: bw_' line is %d), so "
                "they show grey/white." % (len(early), first_img),
                "Ask for pictures only after the images are ready.", mod_files.get("blackwing pass", ""),
                "images_too_early", "images_early")

    # image files of our mods that never loaded (compared with today's folders)
    loaded = set()
    if MFFG and os.path.isdir(MODS):  # ALLEN-SALVAGE-141: the mods folder NOW (not as it was in an old log)
        try:
            ffres = MFFG.scan(MODS, MODS_JSON)
        except Exception:  # noqa: BLE001 - the check never breaks an analysis
            ffres = None
        res["mods_ff"] = {"result": ffres["result"], "files": ffres["files"], "fail": ffres["fail"]} if ffres else None
        if ffres and ffres["fail"]:
            bad = [r for r in ffres["rows"] if r["result"] == "FAIL"]
            p = add("mods_ff_not_fastfile", "Mod file broken", 95, 0, "(mods folder now) " + bad[0]["file"],
                    "%d .ff file(s) in enabled mods are not BO7 fastfiles, so BO7 stops when it loads them: %s" % (
                        len(bad), "; ".join("%s (%s)" % (r["file"], r["detail"]) for r in bad[:4])),
                    "Close BO7. Turn that mod off in mods.json (or move it to F:\\Blackwing_Backups\\holding) and ask its "
                    "author for a real BO7 fastfile. Check: py -3.12 tools\\bw_mods_ff_guard.py",
                    "", "", "mods_ff:" + bad[0]["file"],
                    title="Mod .ff is not a BO7 fastfile: %s" % bad[0]["file"])
            p["extra"] = [r["file"] for r in bad[:60]]

    img_summary = False
    for t in texts:
        m = re.match(r"^images: (\S+) texture ", t)
        if m:
            loaded.add(m.group(1).lower().replace("/", "\\").split("\\")[-1])
        elif re.match(r"^images: \d+ loaded", t):
            img_summary = True
    if img_summary and os.path.isdir(MODS):
        missing, newer = [], []
        started = None
        try:
            started = datetime.datetime.strptime(res["start"], "%Y-%m-%d %H:%M:%S").timestamp()
        except ValueError:
            pass
        for m in sorted(enabled & set(rules.get("our_mods", []))):
            d = os.path.join(MODS, m, "images")
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                stem, ext = os.path.splitext(f)
                if ext.lower() in (".png", ".dds", ".jpg", ".tga") and stem.lower() not in loaded:
                    rel = os.path.join(m, "images", f)
                    if started and os.path.getmtime(os.path.join(d, f)) > started:
                        newer.append(rel)
                    else:
                        missing.append(rel)
        if newer:
            p = add("images_newer", "Kronos note", 7, 0, "(%d image files are newer than this session)" % len(newer),
                    "%d picture files were added/changed after this game started, so this session could not load "
                    "them: %s%s" % (len(newer), ", ".join(os.path.basename(x) for x in newer[:8]),
                                    " ..." if len(newer) > 8 else ""),
                    "Nothing to do: they load on the next launch.", "", "", "images_newer",
                    title="%d image files are newer than this session (load next launch)" % len(newer))
            p["extra"] = newer[:60]
        total = len(missing) + len(newer) + len(loaded)
        if missing and len(missing) > 0.5 * max(1, total):
            add("images_unfinished", "Kronos note", 9, 0, "(%d of our image files not in this log)" % len(missing),
                "Most of our pictures are not in this log: the game stopped before Kronos finished loading images "
                "(or the log was cut).", "Nothing to check here; look at the crash/end of the session instead.", "",
                "", "images_unfinished", title="Image loading not finished in this log (%d files)" % len(missing))
            missing = []
        if missing:
            p = add("images_not_loaded", "Missing image", 40, 0, "(%d image files never logged as 'images: <name> "
                    "texture')" % len(missing),
                    "%d picture files in our mods' images folders were not loaded in this session: %s%s"
                    % (len(missing), ", ".join(os.path.basename(x) for x in missing[:12]),
                       " ..." if len(missing) > 12 else ""),
                    "Added after this game started? Then just relaunch. Otherwise check the file: normal 8-bit "
                    "RGBA PNG, lowercase name, no spaces.", missing[0], "", "images_not_loaded",
                    title="Image files not loaded: %d (compared with today's folders)" % len(missing))
            p["extra"] = missing[:60]

    # ---- self-test + perk test ------------------------------------------------------------------------------
    res["selftest"] = parse_selftest(texts)
    res["perktest"] = parse_perktest(texts)
    hints = rules.get("test_fail_hints", [])

    def hint_for(s):
        for h in hints:
            if h["_re"].search(s):
                return h
        return None
    st = res["selftest"]
    for r in st["fe"] + [row for tour in st["tours"] for row in tour["rows"]]:
        if r["result"] in ("FAIL", "WAIT"):
            h = hint_for(r["detail"]) or {}
            v = r["result"]
            ln = next((n for n, t, _c in lines if "selftest: " in t and (" %s FAIL" % r["step"]) in t), 0) or \
                next((n for n, t, _c in lines if "selftest: " in t and (" %s %s" % (r["step"], v)) in t), 0)
            add("selftest_fail", "Self-test FAIL", 60 if v == "FAIL" else 50, ln,
                "selftest: %s %s %s %s" % (r["area"], r["step"], v, r["detail"]),
                "Self-test check %s/%s %s: %s.%s" % (r["area"], r["step"], "failed" if v == "FAIL" else
                                                    "never settled (still WAIT at the end = not passed)", r["detail"],
                                                    (" Likely: " + h["cause"] + ".") if h else ""),
                h.get("fix", "Rerun the self-test; see selftest_report.py for the check."), h.get("file", ""),
                h.get("lesson", ""), r["area"] + r["step"], title="Self-test FAIL: %s %s" % (r["area"], r["step"]))
    pt = res["perktest"]
    groups = {}
    for r in pt["levels"]:
        if r["verdict"] in ("FAIL",):
            s = "LEVELS FAIL " + r.get("texts", "") + " " + r.get("note", "")
            h = hint_for(s) or hint_for("LEVELS FAIL")
            groups.setdefault(h["pattern"] if h else "?", [h, [], []])
            groups[h["pattern"] if h else "?"][1].append("%s %s" % (r["id"], r["name"]))
            groups[h["pattern"] if h else "?"][2].append("perktest: %s %s L1" % (r["id"], r["name"]))
    for a in pt["augs"]:
        if a["v"] == "FAIL":
            whole = "AUG %s slot%s %s %s FAIL %s -> %s (%s)" % (a["item"], a["slot"], a["label"], a["name"], a["base"],
                                                              a["meas"], a.get("det") or "")
            h = hint_for(whole)
            key = h["pattern"] if h else "aug:" + a["label"]
            g3 = groups.setdefault(key, [h, [], []])
            g3[1].append("%s slot%s %s" % (a["item"], a["slot"], a["name"]))
            g3[2].append("perktest: AUG %s slot%s " % (a["item"], a["slot"]))
    for key, (h, items, needles) in groups.items():
        ln = next((n for n, t, _c in lines if "perktest: " in t and " FAIL" in t and needles[0] in t), 0)
        add("perktest_fail", "Perk test FAIL", 55, ln, next((t for n, t, _c in lines if n == ln), ""),
            "%d perk-sweep checks failed%s. Examples: %s" % (len(items), (": " + h["cause"]) if h else "",
                                                           "; ".join(items[:6]) + (" ..." if len(items) > 6 else "")),
            (h or {}).get("fix", "See perktest_report.py for that row."), (h or {}).get("file", ""),
            (h or {}).get("lesson", ""), "perk:" + key,
            title="Perk test: %d FAIL - %s" % (len(items), (h["cause"][:70] if h else items[0][:70])))

    # ---- how it ended -----------------------------------------------------------------------------------------
    end = {"kind": "normal", "text": ""}
    if ce and ce["crash"]:
        m = re.search(r"CRASH code (\w+) at \S+ \(([^)]+)\)", ce["crash"][0])
        cc = LDC.crash_diagnosis(m.group(1), rules) if (LDC and m) else None  # 12-01: code table, not one text
        tail = [t for _n, t, _c in lines[-400:] if t and not t.startswith(("images:", "audio:"))
                and "input hook installed" not in t][-6:]
        suspect = ""
        for t in reversed(tail):
            mf = module_file(t)
            if mf:
                suspect = mf
                break
        end = {"kind": "crash", "text": "CRASHED: %s" % ce["crash"][0]}
        if cc:
            crash_cause = cc["cause"] + " (exception %s in %s). Last things in the log: %s" % (
                m.group(1), m.group(2), " | ".join(tail[-3:]))
            crash_fix, crash_lesson = cc["fix"], cc["lesson"]
        else:
            crash_cause = "The game crashed (exception %s in %s). Last things in the log: %s" % (
                m.group(1) if m else "?", m.group(2) if m else "?", " | ".join(tail[-3:]))
            crash_fix = ("c0000005 = access violation. If the last lines are ours, start there; a crash right at "
                         "match load is often a script/asset the match could not handle. Compare with the "
                         "previous session (Diff tab).")
            crash_lesson = ""
        add("crash", "CRASH", 100, lines[-1][0], ce["crash"][0], crash_cause, crash_fix,
            suspect, crash_lesson, "crash", ce["crash"], title="Game crashed: %s" % (m.group(1) if m else "CRASH"))
    elif any(p["id"] == "com_error" for p in probs.values()):
        end = {"kind": "error", "text": "ended with an engine error (Com_ERROR / fatal)"}
    elif is_live and pid_running(pid):
        end = {"kind": "running", "text": "still running (BO7 pid %s is open, the log is still being written)" % pid}
    else:
        where = ("inside a match on %s" % (matches[-1]["map"] or "?")) if last_finalize and last_finalize[0] == "match" \
            else "from the menus"
        end = {"kind": "normal", "text": "closed normally %s (no crash recorded in kronos\\crash\\crash.txt; last log "
                                         "write %s)" % (where, res["last_write"])}
    res["ending"] = end

    plist = sorted(probs.values(), key=lambda p: (-p["severity"], 0 if p["ours"] else 1, p["line_no"]))
    for i, p in enumerate(plist, 1):
        p["rank"] = i
    res["problems"] = plist
    res["error_count"] = sum(1 for p in plist if p["severity"] >= 70)
    res["warn_count"] = sum(1 for p in plist if 30 <= p["severity"] < 70)
    try:  # TOOL-UPGRADE-103 (Claude 4): Stock Mod Zones served/accepted/loaded per kmod zone, pid freshness checked
        import log_doctor_smz
        res["smz"] = log_doctor_smz.smz_section(path, pid)
    except Exception as e:  # noqa: BLE001 - never let the SMZ section break the analysis
        res["smz"] = {"found": False, "why": "%s: %s" % (type(e).__name__, e)}

    # ---- diff -----------------------------------------------------------------------------------------------
    res["diff"] = None
    if prev_path == "auto":
        prev_path = None
        if len(sessions) > 1 and session in (-1, len(sessions) - 1):
            prev_path = (path, -2)
        else:
            prev_path = find_previous(path, pid)
    if prev_path and _depth == 0:
        try:
            if isinstance(prev_path, tuple):
                prev = analyze(prev_path[0], rules, prev_path=None, session=prev_path[1], _depth=1)
            else:
                prev = analyze(prev_path, rules, prev_path=None, _depth=1)
            res["diff"] = diff(prev, res)
        except (OSError, ValueError) as e:
            res["diff"] = {"error": str(e)}
    return res


def parse_selftest(texts):
    out = {"fe": [], "fe_done": None, "tours": []}
    if ST is None or not any("selftest: " in t for t in texts):
        return out
    try:
        ps = ST.parse_session(texts)
    except Exception:  # noqa: BLE001
        return out
    for item in ps["fe_order"]:
        v, d = ps["fe"][item]
        out["fe"].append({"area": "FE", "step": item, "result": v, "detail": d})
    out["fe_done"] = ps.get("fe_done")
    for tour in ps["tours"]:
        out["tours"].append({"start": tour["start"], "done": tour["done"],
                             "rows": [{"area": a, "step": s, "result": v, "detail": d} for a, s, v, d in tour["rows"]]})
    return out


def parse_perktest(texts):
    out = {"levels": [], "augs": [], "done": None, "start": None}
    pre = "k1 mod: perktest: "
    msgs = []
    for t in texts:
        i = t.find(pre)
        if i < 0:
            continue
        msg = t[i + len(pre):]
        if msg.startswith("START "):
            msgs = []
            out["start"] = msg
        msgs.append(msg)
    if not msgs:
        return out
    for m in msgs:
        if m.startswith("DONE "):
            out["done"] = m
    if PT is None:
        return out
    try:
        levels, augs, _other = PT.parse(msgs)
    except Exception:  # noqa: BLE001
        return out
    out["levels"] = [{k: d.get(k, "") for k in ("id", "name", "verdict", "effect", "base", "v1", "v2", "v3", "v4", "v5",
                                                "v6", "texts", "note")} for d in levels]
    out["augs"] = [{k: (a.get(k) or "") for k in ("item", "slot", "label", "name", "v", "base", "meas", "det")}
                   for a in augs]
    return out


def diff(prev, cur):
    ps = {p["sig"]: p for p in prev["problems"]}
    cs = {p["sig"]: p for p in cur["problems"]}
    new = [cs[k] for k in cs if k not in ps]
    gone = [ps[k] for k in ps if k not in cs]
    same = [cs[k] for k in cs if k in ps]
    key = lambda p: -p["severity"]  # noqa: E731
    return {"prev_log": prev["log"], "prev_pid": prev["pid"], "prev_start": prev["start"],
            "prev_ending": prev["ending"]["text"],
            "new": [brief(p) for p in sorted(new, key=key)], "gone": [brief(p) for p in sorted(gone, key=key)],
            "same": [brief(p) for p in sorted(same, key=key)]}


def brief(p):
    return {"level": p["level"], "severity": p["severity"], "title": p["title"], "count": p["count"],
            "line_no": p["line_no"], "file": p["file"]}


# ================================================================================================ report text
def report_text(res, max_rows=40):
    o = []
    o.append("BO7 LOG DOCTOR REPORT - Blackwing Station mod, Black Ops 7 under the offline Kronos loader")
    o.append("Context for the AI reading this: Kronos loads only images, audio, Lua and GSC (no new models/materials/"
             "collision). Lua files must not create new globals (one bad global stops the whole file). Lua cannot "
             "create new dvars at load (use a store file read in GSC). GSC compiles at match load and Kronos links "
             "each file on its own (calls into another file = 'not linked'). mapname is empty in BO7 (use "
             "level.script). Pictures asked for before BO7 has loaded show grey.")
    o.append("")
    o.append("## Session")
    o.append("- Log: %s (%s KB, %s lines, last write %s)" % (res["log"], res["size_kb"], res["line_count"],
                                                         res["last_write"]))
    o.append("- pid %s, started %s (%s)" % (res["pid"], res["start"], res["start_source"]))
    md = res["mods"]
    o.append("- Mods: %s; with scripts: %s%s" % (md["summary"] or "?", ", ".join(md["with_scripts"]) or "(none logged)",
                                                 "; + kronos\\custom_scripts" if md["custom_scripts_folder"] else ""))
    if md["disabled_now_mods_json"]:
        o.append("- Disabled in mods.json (today): %s" % ", ".join(md["disabled_now_mods_json"]))
    o.append("- Menus opened: %s" % ("; ".join(m["label"] for m in res["menus"]) or "(none seen)"))
    if res.get("smz") is not None:
        import log_doctor_smz
        o.append("")
        o.extend(log_doctor_smz.report_lines(res["smz"]))
    if res["matches"]:
        for i, m in enumerate(res["matches"], 1):
            o.append("- Match %d (line %d): %s, mode %s%s" % (i, m["line"], m["map_label"], m["mode"] or "?",
                                                             ("; " + "; ".join(e["label"] for e in m["events"]))
                                                             if m["events"] else ""))
    else:
        o.append("- Matches: none (menus only)")
    o.append("- Ended: %s" % res["ending"]["text"])
    o.append("")
    real = [p for p in res["problems"] if p["severity"] >= 30]
    notes = [p for p in res["problems"] if p["severity"] < 30]
    o.append("## Problems, ranked (%d errors, %d warnings, %d notes)" % (res["error_count"], res["warn_count"],
                                                                       len(notes)))
    if not real:
        o.append("No errors or warnings found.")
    for p in real:
        o.append("%d. [%s %d] %s%s" % (p["rank"], p["level"], p["severity"], p["title"],
                                      ("  (x%d)" % p["count"]) if p["count"] > 1 else ""))
        if p["line_no"]:
            o.append("   log line %d: %s" % (p["line_no"], p["line"][:300]))
        else:
            o.append("   %s" % p["line"][:300])
        o.append("   cause: %s" % p["cause"])
        if p["file"]:
            o.append("   file: %s%s" % (p["file"], {True: " (ours)", False: " (third-party)", None: ""}[p["ours"]]
                                        if p["file_found"] else " (not found on disk)"))
        o.append("   fix: %s" % p["fix"])
        if p["lesson"]:
            o.append("   known lesson: %s - %s %s" % (p["lesson_title"], p["lesson_text"], p["lesson_fix"]))
        if p["extra"]:
            o.append("   details: " + " / ".join(p["extra"][:12]))
    if notes:
        o.append("")
        o.append("Notes (normal or informational): " + "; ".join(
            "%s%s" % (p["title"][:90], (" x%d" % p["count"]) if p["count"] > 1 else "") for p in notes))
    o.append("")
    st = res["selftest"]
    o.append("## Self-test")
    if not st["fe"] and not st["tours"]:
        o.append("(no self-test in this session)")
    else:
        if st["fe"]:
            c = _count(st["fe"])
            o.append("Front end: %s%s" % (c, ("; " + st["fe_done"]) if st["fe_done"] else "; no FE DONE line"))
            o += _table(["Area", "Step", "Result", "Detail"], [[r["area"], r["step"], r["result"], r["detail"]]
                                                              for r in _fails_first(st["fe"])], max_rows)
            # (front-end rows are few, so PASS rows stay listed: they show what WAS checked)
        for i, t in enumerate(st["tours"], 1):
            o.append("Match tour %d: %s; start %s; done %s" % (i, _count(t["rows"]), t["start"], t["done"] or "(not finished)"))
            o += _table(["Area", "Step", "Result", "Detail"], [[r["area"], r["step"], r["result"], r["detail"]]
                                                              for r in _fails_first(t["rows"])], max_rows)
    o.append("")
    pt = res["perktest"]
    o.append("## Perk test")
    if not pt["levels"] and not pt["augs"]:
        o.append("(no perk sweep in this session)")
    else:
        o.append("%s | %s" % (pt["start"] or "", pt["done"] or "no DONE line (the sweep did not finish)"))
        # the copy report lists only rows that did not pass (the window shows all of them)
        lv = sorted(pt["levels"], key=lambda r: {"FAIL": 0, "FLAT": 1, "STEP": 2}.get(r["verdict"], 3))
        bad = [r for r in lv if r["verdict"] != "PASS"]
        o.append("Perk levels: %d perks, %d PASS (not listed), %d other" % (len(lv), len(lv) - len(bad), len(bad)))
        if bad:
            o += _table(["Perk", "Result", "Effect", "L1", "L6", "Note"],
                        [["%s %s" % (r["id"], r["name"]), r["verdict"], r["effect"], r["v1"], r["v6"],
                          r["note"] or r["texts"]] for r in bad], max_rows)
        au = [a for a in pt["augs"] if a["v"] != "PASS"]
        if pt["augs"]:
            o.append("Augments: %d checks, %d PASS (not listed), %d FAIL" % (
                len(pt["augs"]), len(pt["augs"]) - len(au), sum(1 for a in au if a["v"] == "FAIL")))
            o += _table(["Item", "Slot", "Augment", "Result", "Base -> measured", "Detail"],
                        [[a["item"], a["slot"], a["name"], a["v"], "%s -> %s" % (a["base"], a["meas"]), a["det"]]
                         for a in sorted(au, key=lambda r: 0 if r["v"] == "FAIL" else 1)], 25)
    o.append("")
    d = res.get("diff")
    o.append("## Compared with the previous session")
    if not d:
        o.append("(no previous log found)")
    elif d.get("error"):
        o.append("(could not read the previous log: %s)" % d["error"])
    else:
        o.append("Previous: %s (pid %s, started %s; %s)" % (d["prev_log"], d["prev_pid"], d["prev_start"],
                                                            d["prev_ending"]))
        o.append("NEW problems (%d): %s" % (len(d["new"]), "; ".join("[%s] %s" % (p["level"], p["title"])
                                                                      for p in d["new"]) or "none"))
        o.append("GONE since then (%d): %s" % (len(d["gone"]), "; ".join("[%s] %s" % (p["level"], p["title"])
                                                                         for p in d["gone"]) or "none"))
        o.append("Still there: %d" % len(d["same"]))
    return "\n".join(o) + "\n"


def _count(rows):
    c = {}
    for r in rows:
        c[r["result"]] = c.get(r["result"], 0) + 1
    return ", ".join("%d %s" % (v, k) for k, v in sorted(c.items()))


def _fails_first(rows):
    return sorted(rows, key=lambda r: {"FAIL": 0, "WAIT": 1, "SKIP": 2}.get(r["result"], 3))


def _table(head, rows, max_rows):
    esc = lambda s: str(s).replace("|", "/").replace("\n", " ")[:160]  # noqa: E731
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows[:max_rows]:
        out.append("| " + " | ".join(esc(x) for x in r) + " |")
    if len(rows) > max_rows:
        out.append("| ... %d more rows |" % (len(rows) - max_rows) + " |" * (len(head) - 1))
    return out


def to_json(res):
    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items() if not k.startswith("_")}
        if isinstance(o, list):
            return [clean(v) for v in o]
        return o
    return json.dumps(clean(res), indent=2)


# ================================================================================================ CLI
def cli(argv):
    ap = argparse.ArgumentParser(prog="log_doctor", description=APP)
    ap.add_argument("--report", metavar="LOG", help="log file ('live' = cod25\\poi_reg.log)")
    ap.add_argument("--prev", metavar="LOG", help="compare with this log instead of the previous one")
    ap.add_argument("--no-diff", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", metavar="FILE")
    ap.add_argument("--rules", metavar="FILE", default=RULES_FILE)
    a = ap.parse_args(argv)
    log = LIVE_LOG if a.report in ("live", "", None) else a.report
    try:
        rules = load_rules(a.rules)
        res = analyze(log, rules, prev_path=None if a.no_diff else (a.prev or "auto"))
    except (OSError, ValueError) as e:
        print("log_doctor: cannot read %s: %s" % (log, e), file=sys.stderr)
        return 2
    text = to_json(res) if a.json else report_text(res)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
        sys.stdout.write(text)
    return 1 if (res["error_count"] or res["ending"]["kind"] == "crash") else 0


# ================================================================================================ window
def gui():
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    BG, PANEL, FG, DIM, ACCENT = "#1b1f27", "#242a35", "#e8edf5", "#9aa5b8", "#38bdf8"
    COL = {"FATAL": "#f87171", "ERROR": "#f87171", "WARN": "#fbbf24", "NOTE": "#9aa5b8",
           "PASS": "#4ade80", "FAIL": "#f87171", "SKIP": "#9aa5b8", "WAIT": "#fbbf24", "FLAT": "#fbbf24",
           "STEP": "#a3e635"}

    root = tk.Tk()
    root.title("%s %s" % (APP, VERSION))
    root.configure(bg=BG)
    root.geometry("1280x820")
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL)
    st.configure("TNotebook", background=BG, borderwidth=0)
    st.configure("TNotebook.Tab", background=PANEL, foreground=FG, padding=(14, 6), font=("Segoe UI", 10, "bold"))
    st.map("TNotebook.Tab", background=[("selected", "#334155")])
    st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24,
                 font=("Segoe UI", 10))
    st.configure("Treeview.Heading", background="#334155", foreground=FG, font=("Segoe UI", 10, "bold"))
    st.map("Treeview", background=[("selected", "#1e40af")])
    st.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG)

    state = {"res": None, "logs": [], "lines": None, "maintenance": None, "maintenance_thread": None}

    def btn(parent, text, cmd, color="#3a4056"):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg="white", bd=0, activebackground="#475569",
                         font=("Segoe UI", 10, "bold"), padx=12, pady=5, cursor="hand2")

    top = tk.Frame(root, bg=BG)
    top.pack(fill="x", padx=12, pady=(10, 4))
    tk.Label(top, text="LOG DOCTOR", bg=BG, fg=ACCENT, font=("Segoe UI", 16, "bold")).pack(side="left")
    tk.Label(top, text="  pick a log:", bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(side="left")
    pick = tk.StringVar()
    combo = ttk.Combobox(top, textvariable=pick, width=70, state="readonly", font=("Segoe UI", 10))
    combo.pack(side="left", padx=6)

    def label_for(p):
        pid = first_pid(p)
        t = datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%m-%d %H:%M")
        tag = "LIVE  poi_reg.log" if os.path.normcase(p) == os.path.normcase(LIVE_LOG) else os.path.basename(p)
        return "%s   (pid %s, last write %s, %d KB)" % (tag, pid, t, os.path.getsize(p) // 1024)

    def fill_logs(select=None):
        state["logs"] = list_logs()
        combo["values"] = [label_for(p) for p in state["logs"]]
        if state["logs"]:
            i = state["logs"].index(select) if select in state["logs"] else 0
            combo.current(i)

    def browse():
        p = filedialog.askopenfilename(title="Pick a poi_reg log", initialdir=LOG_DIRS[0] if os.path.isdir(LOG_DIRS[0])
                                       else COD25, filetypes=[("logs", "*.log"), ("all", "*.*")])
        if p:
            p = os.path.normpath(p)
            if p not in state["logs"]:
                state["logs"].insert(0, p)
                combo["values"] = [label_for(x) for x in state["logs"]]
            combo.current(state["logs"].index(p))
            run()

    status = tk.StringVar(value="Pick a log and press Analyze.")
    btn(top, "Analyze", lambda: run(), "#2a7a4b").pack(side="left", padx=4)
    btn(top, "Browse...", browse).pack(side="left", padx=4)
    btn(top, "Refresh list", lambda: fill_logs()).pack(side="left", padx=4)
    maint_btn = btn(top, "Workspace health", lambda: run_maintenance(), "#334155")
    maint_btn.pack(side="left", padx=4)
    btn(top, "COPY REPORT", lambda: copy_report(), "#1d4ed8").pack(side="right", padx=4)
    btn(top, "Save report...", lambda: save_report()).pack(side="right", padx=4)

    head = tk.Label(root, textvariable=status, bg=BG, fg=DIM, font=("Segoe UI", 10), anchor="w", justify="left")
    head.pack(fill="x", padx=14)

    nb = ttk.Notebook(root)
    nb.pack(fill="both", expand=True, padx=12, pady=8)

    def textbox(parent, height=10):
        f = tk.Frame(parent, bg=BG)
        t = tk.Text(f, bg=PANEL, fg=FG, insertbackground=FG, font=("Consolas", 10), wrap="word", bd=0,
                    height=height, padx=10, pady=8)
        sb = ttk.Scrollbar(f, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        for k, c in COL.items():
            t.tag_configure(k, foreground=c, font=("Consolas", 10, "bold"))
        t.tag_configure("h", foreground=ACCENT, font=("Segoe UI", 12, "bold"))
        t.tag_configure("dim", foreground=DIM)
        t.tag_configure("hl", background="#3f3f1f")
        return f, t

    # summary tab
    f_sum, t_sum = textbox(nb)
    nb.add(f_sum, text="Summary")

    # problems tab
    f_pr = tk.Frame(nb, bg=BG)
    nb.add(f_pr, text="Problems")
    pw = tk.PanedWindow(f_pr, orient="vertical", bg=BG, sashwidth=6, bd=0)
    pw.pack(fill="both", expand=True)
    tf = tk.Frame(pw, bg=BG)
    cols = ("rank", "level", "count", "title", "file", "line")
    tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="browse")
    for c, w, txt in (("rank", 44, "#"), ("level", 64, "Level"), ("count", 54, "Times"), ("title", 640, "Problem"),
                      ("file", 280, "Most likely file"), ("line", 70, "Log line")):
        tree.heading(c, text=txt)
        tree.column(c, width=w, stretch=(c == "title"), anchor="w")
    for k in ("FATAL", "ERROR", "WARN", "NOTE"):
        tree.tag_configure(k, foreground=COL[k])
    sb = ttk.Scrollbar(tf, command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    pw.add(tf, height=330)
    df = tk.Frame(pw, bg=BG)
    bar = tk.Frame(df, bg=BG)
    bar.pack(fill="x", pady=(4, 2))
    btn(bar, "Open the file in Notepad", lambda: open_file()).pack(side="left", padx=2)
    btn(bar, "Copy this problem", lambda: copy_problem()).pack(side="left", padx=6)
    _f_det, t_det = textbox(df, 14)
    _f_det.pack(fill="both", expand=True)
    pw.add(df)

    # tests tab
    f_te = tk.Frame(nb, bg=BG)
    nb.add(f_te, text="Self-test / Perk test")
    t_lab = tk.StringVar()
    tk.Label(f_te, textvariable=t_lab, bg=BG, fg=FG, font=("Segoe UI", 10, "bold"), anchor="w", justify="left").pack(fill="x", pady=4)
    tcols = ("test", "item", "result", "values", "detail")
    ttree = ttk.Treeview(f_te, columns=tcols, show="headings")
    for c, w, txt in (("test", 120, "Test"), ("item", 300, "Item"), ("result", 70, "Result"), ("values", 260, "Values"),
                      ("detail", 520, "Detail")):
        ttree.heading(c, text=txt)
        ttree.column(c, width=w, stretch=(c == "detail"), anchor="w")
    for k in ("PASS", "FAIL", "SKIP", "WAIT", "FLAT", "STEP"):
        ttree.tag_configure(k, foreground=COL[k])
    tsb = ttk.Scrollbar(f_te, command=ttree.yview)
    ttree.configure(yscrollcommand=tsb.set)
    tsb.pack(side="right", fill="y")
    ttree.pack(fill="both", expand=True)

    # diff tab
    f_df, t_df = textbox(nb)
    nb.add(f_df, text="Diff vs previous")
    # report tab
    f_rep, t_rep = textbox(nb)
    nb.add(f_rep, text="Report text")
    f_health, t_health = textbox(nb)
    nb.add(f_health, text="Workspace health")

    def put(t, s, tag=None):
        t.insert("end", s, tag)

    def show(res):
        state["res"] = res
        try:
            with open(res["log"], encoding="utf-8", errors="replace") as fh:
                state["lines"] = fh.read().split("\n")
        except OSError:
            state["lines"] = None
        endk = res["ending"]["kind"]
        status.set("pid %s  |  started %s  |  %d errors, %d warnings  |  %s" % (
            res["pid"], res["start"], res["error_count"], res["warn_count"], res["ending"]["text"]))
        head.configure(fg=COL["ERROR"] if endk == "crash" or res["error_count"] else
                       (COL["WARN"] if res["warn_count"] else COL["PASS"]))
        # summary
        t_sum.delete("1.0", "end")
        put(t_sum, "Session\n", "h")
        put(t_sum, "Log        %s\n" % res["log"])
        put(t_sum, "pid        %s   started %s  (%s)\n" % (res["pid"], res["start"], res["start_source"]))
        put(t_sum, "Size       %s KB, %s lines, last write %s\n" % (res["size_kb"], res["line_count"], res["last_write"]))
        if res.get("smz") is not None:
            import log_doctor_smz
            for ln in log_doctor_smz.report_lines(res["smz"]):
                put(t_sum, ("Stock Mod Zones\n" if ln.startswith("##") else "SMZ        " + ln[2:] + "\n"),
                    "h" if ln.startswith("##") else None)
        put(t_sum, "Ended      ")
        put(t_sum, res["ending"]["text"] + "\n\n", "FAIL" if endk in ("crash", "error") else
            ("WAIT" if endk == "running" else "PASS"))
        put(t_sum, "Mods\n", "h")
        md = res["mods"]
        put(t_sum, "%s\nWith scripts: %s%s\n" % (md["summary"] or "(no 'mods:' line)", ", ".join(md["with_scripts"])
                                                  or "(none logged)", "\n+ kronos\\custom_scripts (third-party scripts)"
                                                  if md["custom_scripts_folder"] else ""))
        if md["disabled_now_mods_json"]:
            put(t_sum, "Disabled in mods.json today: %s\n" % ", ".join(md["disabled_now_mods_json"]), "dim")
        put(t_sum, "\nMenus opened\n", "h")
        for m in res["menus"] or [{"label": "(none seen)", "line": 0}]:
            put(t_sum, "  - %s" % m["label"])
            put(t_sum, ("   (line %d)\n" % m["line"]) if m["line"] else "\n", "dim")
        put(t_sum, "\nMatches\n", "h")
        if not res["matches"]:
            put(t_sum, "  none - this session stayed in the menus\n")
        for i, m in enumerate(res["matches"], 1):
            put(t_sum, "  %d. %s, mode %s" % (i, m["map_label"], m["mode"] or "?"))
            put(t_sum, "   (line %d)\n" % m["line"], "dim")
            for e in m["events"]:
                put(t_sum, "       - %s\n" % e["label"])
        put(t_sum, "\nTop problems\n", "h")
        top5 = [p for p in res["problems"] if p["severity"] >= 30][:8]
        if not top5:
            put(t_sum, "  No errors or warnings.\n", "PASS")
        for p in top5:
            put(t_sum, "  %-5s " % p["level"], p["level"])
            put(t_sum, "%s%s\n" % (p["title"], (" (x%d)" % p["count"]) if p["count"] > 1 else ""))
        d = res.get("diff")
        if d and not d.get("error"):
            put(t_sum, "\nSince the previous session (pid %s): " % d["prev_pid"], "h")
            put(t_sum, "%d new, %d gone, %d still there\n" % (len(d["new"]), len(d["gone"]), len(d["same"])))
        # problems
        tree.delete(*tree.get_children())
        for p in res["problems"]:
            tree.insert("", "end", iid=str(p["rank"]), tags=(p["level"],),
                        values=(p["rank"], p["level"], p["count"], p["title"], os.path.basename(p["file"] or ""),
                                p["line_no"] or "-"))
        t_det.delete("1.0", "end")
        if res["problems"]:
            tree.selection_set("1")
            tree.focus("1")
        nb.tab(1, text="Problems (%d)" % len([p for p in res["problems"] if p["severity"] >= 30]))
        # tests
        ttree.delete(*ttree.get_children())
        stt, ptt = res["selftest"], res["perktest"]
        labs = []
        for r in _fails_first(stt["fe"]):
            ttree.insert("", "end", tags=(r["result"],), values=("self-test FE", r["step"], r["result"], "", r["detail"]))
        if stt["fe"]:
            labs.append("Self-test front end: %s" % _count(stt["fe"]))
        for i, tour in enumerate(stt["tours"], 1):
            for r in _fails_first(tour["rows"]):
                ttree.insert("", "end", tags=(r["result"],), values=("self-test tour %d" % i, "%s %s" % (r["area"], r["step"]),
                                                                    r["result"], "", r["detail"]))
            labs.append("Tour %d: %s" % (i, _count(tour["rows"])))
        lv = sorted(ptt["levels"], key=lambda r: {"FAIL": 0, "FLAT": 1, "STEP": 2}.get(r["verdict"], 3))
        for r in lv:
            ttree.insert("", "end", tags=(r["verdict"],), values=(
                "perk levels", "%s %s" % (r["id"], r["name"]), r["verdict"],
                "%s: base %s L1 %s .. L6 %s" % (r["effect"], r["base"], r["v1"], r["v6"]), r["note"] or r["texts"]))
        for a in sorted(ptt["augs"], key=lambda r: 0 if r["v"] == "FAIL" else 1):
            ttree.insert("", "end", tags=(a["v"],), values=(
                "augment", "%s slot%s %s %s" % (a["item"], a["slot"], a["label"], a["name"]), a["v"],
                "%s -> %s" % (a["base"], a["meas"]), a["det"]))
        if ptt["levels"] or ptt["augs"]:
            labs.append("Perk sweep: %s" % (ptt["done"] or "no DONE line (did not finish)"))
        t_lab.set("   ".join(labs) or "No self-test or perk sweep ran in this session.")
        # diff
        t_df.delete("1.0", "end")
        if not d:
            put(t_df, "No previous log found to compare with.\n")
        elif d.get("error"):
            put(t_df, "Could not read the previous log: %s\n" % d["error"])
        else:
            put(t_df, "Previous session\n", "h")
            put(t_df, "%s\npid %s, started %s\n%s\n\n" % (d["prev_log"], d["prev_pid"], d["prev_start"], d["prev_ending"]))
            for name, items, tag in (("NEW in this session", d["new"], "FAIL"), ("GONE since the previous session",
                                                                                 d["gone"], "PASS"),
                                     ("Still there", d["same"], "dim")):
                put(t_df, "%s (%d)\n" % (name, len(items)), "h")
                for p in items:
                    put(t_df, "  %-5s " % p["level"], p["level"])
                    put(t_df, "%s%s\n" % (p["title"], (" (x%d)" % p["count"]) if p["count"] > 1 else ""),
                        tag if tag == "dim" else None)
                put(t_df, "\n")
        t_rep.delete("1.0", "end")
        put(t_rep, report_text(res))

    def on_select(_e=None):
        res = state["res"]
        sel = tree.selection()
        if not res or not sel:
            return
        p = res["problems"][int(sel[0]) - 1]
        t_det.delete("1.0", "end")
        put(t_det, "%s  %s\n" % (p["level"], p["title"]), p["level"])
        put(t_det, "\nWhat the log says", "h")
        put(t_det, ("  (line %d%s)\n" % (p["line_no"], ", also %s" % ", ".join(map(str, p["more_lines"]))
                                       if p["more_lines"] else "")) if p["line_no"] else "\n", "dim")
        put(t_det, p["line"] + "\n")
        put(t_det, "\nWhat it means\n", "h")
        put(t_det, p["cause"] + "\n")
        put(t_det, "\nMost likely file\n", "h")
        if p["file"]:
            put(t_det, p["file"] + ({True: "   (ours)", False: "   (third-party, not ours)", None: ""}[p["ours"]]
                                    if p["file_found"] else "   (not found on disk)") + "\n")
        else:
            put(t_det, "(no file named - see the lines around it)\n", "dim")
        put(t_det, "\nSuggested fix\n", "h")
        put(t_det, p["fix"] + "\n")
        if p["lesson"]:
            put(t_det, "\nKnown lesson: %s\n" % p["lesson_title"], "h")
            put(t_det, p["lesson_text"] + "\n" + p["lesson_fix"] + "\n")
        if p["extra"]:
            put(t_det, "\nDetails\n", "h")
            put(t_det, "\n".join(p["extra"][:60]) + "\n", "dim")
        lines = state["lines"]
        if lines and p["line_no"]:
            put(t_det, "\nLog around line %d\n" % p["line_no"], "h")
            a, b = max(1, p["line_no"] - 6), min(len(lines), p["line_no"] + 6)
            for k in range(a, b + 1):
                s = CTRL_RE.sub(lambda m: "\\%d" % ord(m.group(0)), lines[k - 1].rstrip("\r"))[:400]
                put(t_det, "%6d  %s\n" % (k, s), "hl" if k == p["line_no"] else "dim")

    tree.bind("<<TreeviewSelect>>", on_select)

    def current_problem():
        sel = tree.selection()
        if state["res"] and sel:
            return state["res"]["problems"][int(sel[0]) - 1]
        return None

    def open_file():
        p = current_problem()
        if not p or not p["file_found"]:
            messagebox.showinfo(APP, "No file on disk for this problem.")
            return
        subprocess.Popen(["notepad.exe", p["file"]])

    def clip(s, what):
        root.clipboard_clear()
        root.clipboard_append(s)
        root.update()
        status.set("%s copied (%d characters) - paste it to Claude or ChatGPT." % (what, len(s)))

    def copy_problem():
        p = current_problem()
        if p:
            s = "BO7 Kronos (Blackwing Station mod) log problem:\n[%s] %s\nlog line %s: %s\ncause: %s\nfile: %s\nfix: %s\n" % (
                p["level"], p["title"], p["line_no"], p["line"], p["cause"], p["file"], p["fix"])
            if p["extra"]:
                s += "details:\n" + "\n".join(p["extra"][:30]) + "\n"
            clip(s, "Problem")

    def copy_report():
        if state["res"]:
            clip(report_text(state["res"]), "Report")
        else:
            messagebox.showinfo(APP, "Analyze a log first.")

    def save_report():
        if not state["res"]:
            messagebox.showinfo(APP, "Analyze a log first.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="log_doctor_pid%s.txt" % state["res"]["pid"],
                                         filetypes=[("text", "*.txt"), ("markdown", "*.md")])
        if p:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(report_text(state["res"]))
            status.set("Saved %s" % p)

    def run_maintenance():
        if MR is None:
            messagebox.showerror(APP, "Shared maintenance helpers are not bundled.")
            return
        worker = state.get("maintenance_thread")
        if worker and worker.is_alive():
            return
        maint_btn.config(state="disabled")
        status.set("Checking workspace health, version compatibility, backups and EXE sync (read-only)...")
        root.config(cursor="watch")

        def work():
            try:
                report = MR.run_maintenance_check(WORKBENCH, run_version_check=True)
                result = {"report": report}
            except Exception as exc:  # noqa: BLE001
                result = {"error": "%s: %s" % (type(exc).__name__, exc)}

            def finish():
                if not root.winfo_exists():
                    return
                maint_btn.config(state="normal")
                root.config(cursor="")
                state["maintenance"] = result
                t_health.delete("1.0", "end")
                if result.get("error"):
                    t_health.insert("end", result["error"])
                    status.set("Workspace maintenance check failed.")
                    return
                rep = result["report"]
                sync = rep.get("exe_drive_sha256") or {}
                compact = {"checked_at": rep.get("checked_at"), "issues": rep.get("issues"),
                           "registered_tools": rep.get("project_health", {}).get("registry_entries"),
                           "exe_sha256": {"built": sync.get("built_local"), "synced": sync.get("synced_exact_sha256_on_drive"),
                                          "expected": sync.get("registered_exes"),
                                          "stale_or_missing": sync.get("stale_or_missing_drive", [])},
                           "version_compatibility": rep.get("version_compatibility"),
                           "native_runtime_gates": rep.get("native_runtime_gates"),
                           "bo7_launched": rep.get("bo7_launched"), "mods_installed": rep.get("mods_installed")}
                t_health.insert("end", json.dumps(compact, indent=2))
                nb.select(f_health)
                status.set("Workspace maintenance complete. BO7 was not launched; see Workspace health tab.")
            root.after(0, finish)

        state["maintenance_thread"] = threading.Thread(target=work, daemon=True)
        state["maintenance_thread"].start()

    def run():
        if not state["logs"]:
            fill_logs()
        i = combo.current()
        if i < 0 or i >= len(state["logs"]):
            messagebox.showinfo(APP, "No log found. Use Browse...")
            return
        path = state["logs"][i]
        status.set("Reading %s ..." % path)
        root.config(cursor="watch")

        def work():
            try:
                res = analyze(path, load_rules())
                root.after(0, lambda: (show(res), root.config(cursor=""), autoclose(res)))
            except Exception as e:  # noqa: BLE001
                msg = "%s: %s" % (type(e).__name__, e)
                root.after(0, lambda: (status.set("Could not read the log: " + msg), root.config(cursor="")))
        threading.Thread(target=work, daemon=True).start()

    def autoclose(res):
        """automated window test: BW_LOG_DOCTOR_AUTOCLOSE=<seconds> copies the report, prints a line and closes"""
        sec = os.environ.get("BW_LOG_DOCTOR_AUTOCLOSE")
        if not sec:
            return
        on_select()
        copy_report()
        got = root.clipboard_get()
        print("GUI OK pid=%s problems=%d tree=%d tests=%d clipboard=%d chars" % (
            res["pid"], len(res["problems"]), len(tree.get_children()), len(ttree.get_children()), len(got)))
        sys.stdout.flush()
        root.after(int(float(sec) * 1000), root.destroy)

    combo.bind("<<ComboboxSelected>>", lambda e: run())
    fill_logs(os.environ.get("BW_LOG_DOCTOR_PICK"))
    root.after(200, run)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(cli(sys.argv[1:]))
    gui()
