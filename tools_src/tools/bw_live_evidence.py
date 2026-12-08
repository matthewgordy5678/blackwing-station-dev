r"""bw_live_evidence.py (Claude 10, TESTER-EVIDENCE-244 / 244b / 244c / 244d / 244e, 2026-12-07): gameplay evidence for a tester PASS.

Owner rule: a tester may only say PASS when files from a REAL BO7 session back it. Everything else is UNVERIFIED (live
claims without good evidence) or STATIC-OK (dry runs, offline/static checks). STATIC-OK never marks anything complete.

Evidence = <folder>/evidence.json, written by the tester at the end of a live run (auto_tester_core) or by the session
collector (bw_probe_session watch): pid, pid_start, run_start, t_end, written, files [{name, kind, sha256, size, mtime, ...}].
A PASS needs ALL of:
  0. the pid is PROVEN to be BO7 (244b):
     - still running: Windows names its image EXACTLY <GAME_ROOT>/cod25-cod.exe (the one BO7 exe; 244e: a renamed or
       planted cod25-cod.exe anywhere else under the install is not BO7) and gives the same start;
     - gone, unknown or unnamed: the json's start is never trusted, and NOTHING inside the evidence folder proves it
       (244c: copies there are content, not proof). Only (a) the pid ledger (data/bo7_pid_ledger.jsonl, appended by the
       tester / watcher while Windows named that pid cod25-cod.exe under the install; a row's own time must lie inside
       its run and not after the ledger file was last written), or (b) the LIVE game logs at their install paths
       (cod25/kronos/Logs/stock_mod_zones.log "HH:MM:SS.mmm ... pid N", cod25/kronos/crash/crash.txt "---- YYYY-MM-DD
       HH:MM:SS pid N") naming that pid with that start. The live logs are rewritten at each BO7 start, so an older
       session needs its ledger row; without one it is UNVERIFIED;
     - 244d: a process that is not running has a PROVEN END too, and t_end may not be later: the exit time Windows
       still gives for an ended process someone holds open, else the ledger's 'gone' row, else the last thing the
       ledger saw of that run (ledger proof) or the live log's own write time (live-log proof);
  1. a pid and that pid's start time; an end time no later than when the record was written;
  2. at least one log that names this pid (poi_reg.log '---- pid N' / stock_mod_zones.log '... pid N'), written inside
     [pid_start, t_end];
  3. at least one file written during THIS run, inside [max(pid_start, run_start), t_end]: a screenshot, a probe or
     collected result, or a log naming the pid;
  4. no listed file that is stale (written outside its window) or names another pid;
  6. 244d: every log and result that counts was recorded in the pid ledger (its sha256) by the tester / collector
     that copied it, during this run or at most CLOSE_GRACE after its end. A file a person wrote into the folder,
     even with a back-dated write time, does not count. So an OK always needs the ledger: the live game logs can
     prove the pid was BO7 (rule 0), never that the folder's content came from it;
  5. a screenshot counts only when it is a real image of a game screen (PNG or JPEG, at least MIN_SHOT_BYTES and
     MIN_SHOT_W x MIN_SHOT_H pixels) AND the tester put its sha256 in the pid ledger when it took it, inside that pid's
     run (244c: generated noise placed in a folder is not a screenshot); anything else is a problem.
check(folder) re-reads evidence.json, re-hashes every listed file (a changed or missing file fails), compares each file's
real write time with the record, re-reads the screenshots and the pid lines from the files, proves the pid again and
re-applies 0-5. The verdict stored in the json is never used.

Limit (said plainly): these are local files. Someone who forges on purpose by hand-editing the pid ledger or the live
game logs at the install path, or by calling note_file() / note_shot() from their own code while a real run is fresh
in the ledger, can still fool any local check. This stops stale, mismatched, copied, edited and
hand-made evidence folders, other programs' pids, invented pids and generated images; it is not proof against
deliberate forgery of the ledger itself.

  py -3.12 tools/bw_live_evidence.py check <folder>      prints LIVE-EVIDENCE-OK or UNVERIFIED: <reasons>; rc 0 / 1
"""
import datetime
import hashlib
import json
import os
import re
import struct
import sys
import time

EVIDENCE_FILE = "evidence.json"
OK = "LIVE-EVIDENCE-OK"
UNVERIFIED = "UNVERIFIED"
STATIC_OK = "STATIC-OK"
SLACK = 2.0            # seconds: file system time rounding / clock steps
START_LAG = 180.0      # s: the game's own start line (SMZ / crash.txt) is written at most this long after the process start
END_LAG = 30.0         # s: the tester / watcher notices an exit at most this long after Windows' exit time (polls)
CLOSE_GRACE = 900.0    # s: the tester / collector records copied logs and results at most this long after the run ended
LOG_KINDS = ("poi", "smz")
ART_KINDS = ("shot", "result")
HERE = os.path.dirname(os.path.abspath(__file__))
GAME_ROOT = os.environ.get("BW_GAME_ROOT", r"C:/BO7 Kronos/cod25")
BO7_EXE = "cod25-cod.exe"
LEDGER = os.environ.get("BW_PID_LEDGER", os.path.join(os.path.dirname(HERE), "data", "bo7_pid_ledger.jsonl"))
MIN_SHOT_BYTES = 8192
MIN_SHOT_W, MIN_SHOT_H = 1280, 720   # the tester grabs the game monitor; a game screen is at least 1280x720
RE_SMZ_HEAD = re.compile(r"^(\d\d):(\d\d):(\d\d)(?:\.\d+)?\s.*\bpid (\d+)\s*$")
RE_CRASH_HEAD = re.compile(r"^---- (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) pid (\d+)\s*$", re.M)


# ---------------------------------------------------------------- the process (read-only Windows queries)
def proc_start_time(pid):
    """the process's real start time (epoch s) from Windows; None when unknown (gone, no access, not Windows)"""
    try:
        from bw_probe_session import proc_start_time as pst   # one implementation (COLLECTOR-POI-144)
    except Exception:  # noqa: BLE001 - a copy outside tools/
        return None
    return pst(pid)


def proc_image(pid):
    """the full path of the process's image from Windows (QueryFullProcessImageNameW, read-only); None when unknown"""
    if os.name != "nt" or not pid:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD))
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(len(buf))
            if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return None
            return buf.value
        finally:
            k.CloseHandle(h)
    except Exception:  # noqa: BLE001
        return None


def proc_exit_time(pid):
    """244d: when an ENDED process still known to Windows (someone holds it open) exited (epoch s, GetProcessTimes);
    None while it runs, when Windows does not know the pid, or off Windows. Read-only."""
    if os.name != "nt" or not pid:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            code = wintypes.DWORD()
            if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value == 259:   # STILL_ACTIVE
                return None
            ft = [wintypes.FILETIME() for _ in range(4)]
            if not k.GetProcessTimes(h, *[ctypes.byref(x) for x in ft]):
                return None
            t = (ft[1].dwHighDateTime << 32) | ft[1].dwLowDateTime
            return None if t == 0 else t / 1e7 - 11644473600.0
        finally:
            k.CloseHandle(h)
    except Exception:  # noqa: BLE001
        return None


def bo7_exe_path():
    """the one BO7 exe: <GAME_ROOT>/cod25-cod.exe"""
    return os.path.join(GAME_ROOT, BO7_EXE)


def is_bo7_image(path):
    """True only for exactly <GAME_ROOT>/cod25-cod.exe (normalized full path, case-insensitive on Windows). 244e: a
    cod25-cod.exe anywhere else, also in a subfolder of the install, is not BO7 (Claude 8: planted, renamed exe)."""
    if not path:
        return False
    try:
        return os.path.normcase(os.path.normpath(os.path.abspath(path))) == \
            os.path.normcase(os.path.normpath(os.path.abspath(bo7_exe_path())))
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------- the pid ledger (written while BO7 runs)
def _ledger_add(row):
    try:
        os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
        with open(LEDGER, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError:
        pass


def note_live(pid, by):
    """call while the pid runs -> (start, image) from Windows. Only a cod25-cod.exe under GAME_ROOT goes into the ledger."""
    start, image = proc_start_time(pid), proc_image(pid)
    if start is not None and is_bo7_image(image):
        _ledger_add({"pid": int(pid), "start": start, "image": image, "seen": time.time(), "by": by})
    return start, image


def note_gone(pid, start, by, t=None):
    """the tester / watcher saw that BO7 end: the ledger keeps the end, so a record can not claim a later one.
    Written only for a start the ledger already holds as a real cod25-cod.exe (nothing for other or unknown pids)."""
    if pid and start is not None and _live_row(pid, start) is not None:
        _ledger_add({"pid": int(pid), "start": start, "gone": time.time() if t is None else t, "by": by})


def ledger_rows(pid):
    try:
        with open(LEDGER, encoding="utf-8") as fh:
            rows = [json.loads(ln) for ln in fh if ln.strip()]
    except (OSError, ValueError):
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("pid") == pid]


def _ledger_mtime():
    try:
        return os.path.getmtime(LEDGER)
    except OSError:
        return None


def _live_row(pid, start):
    """the ledger's 'running' row for this BO7 start, when its own time is plausible (inside the run, not after the
    ledger file was last written); None otherwise"""
    lm = _ledger_mtime()
    rows = ledger_rows(int(pid))
    gone = [r["gone"] for r in rows if r.get("gone") is not None and abs((r.get("start") or 0) - start) <= SLACK]
    for r in rows:
        if "image" not in r or not is_bo7_image(r.get("image")) or abs((r.get("start") or 0) - start) > SLACK:
            continue
        seen = r.get("seen")
        if seen is None or seen < start - SLACK or (lm is not None and seen > lm + SLACK):
            continue
        if gone and seen > max(gone) + SLACK:
            continue
        return r
    return None


def note_shot(pid, start, path, by):
    """the tester just took this screenshot of that BO7: its sha256 goes into the ledger (only for a start the ledger
    holds as a real cod25-cod.exe). A picture that is not in the ledger is not counted as a screenshot."""
    if pid and start is not None and os.path.isfile(path) and _live_row(pid, start) is not None:
        _ledger_add({"pid": int(pid), "start": start, "shot_sha256": sha256(path), "name": os.path.basename(path),
                     "seen": time.time(), "by": by})


def note_file(pid, start, path, by, kind=None):
    """244d: the tester / collector just copied this log or result for that BO7 run: its sha256 goes into the ledger
    (only for a start the ledger holds as a real cod25-cod.exe). A log or result not in the ledger does not count."""
    if pid and start is not None and os.path.isfile(path) and _live_row(pid, start) is not None:
        _ledger_add({"pid": int(pid), "start": start, "sha256": sha256(path), "name": os.path.basename(path),
                     "kind": kind, "seen": time.time(), "by": by})


def note_files(pid, start, folder, files, by):
    """note_file() for [(name in folder, kind)]; screenshots are noted when they are taken (note_shot), not here"""
    for name, kind in files:
        if kind != "shot":
            note_file(pid, start, os.path.join(folder, name), by, kind)


def _shot_in_ledger(pid, start, sha, lo, hi, key="shot_sha256"):
    lm = _ledger_mtime()
    for r in ledger_rows(int(pid)):
        if r.get(key) != sha or abs((r.get("start") or 0) - start) > SLACK:
            continue
        seen = r.get("seen")
        if seen is not None and lo - SLACK <= seen <= hi + SLACK and (lm is None or seen <= lm + SLACK):
            return True
    return False


# ---------------------------------------------------------------- the game's own start lines
def _log_start_matches(path, kind, pid, ps):
    """True when this SMZ log / crash.txt has the game's start line for pid within [ps - SLACK, ps + START_LAG]"""
    try:
        with open(path, "rb") as fh:
            text = fh.read(4 << 20).decode("utf-8", "replace")
    except OSError:
        return False
    if kind == "smz":
        m = RE_SMZ_HEAD.match(text.split("\n", 1)[0].strip())
        if not m or int(m.group(4)) != pid:
            return False
        day = datetime.datetime.fromtimestamp(ps).date()
        for d in (day - datetime.timedelta(days=1), day, day + datetime.timedelta(days=1)):
            t = datetime.datetime(d.year, d.month, d.day, int(m.group(1)), int(m.group(2)), int(m.group(3))).timestamp()
            if ps - SLACK <= t <= ps + START_LAG:
                return True
        return False
    for when, p in RE_CRASH_HEAD.findall(text):
        if int(p) == pid:
            t = time.mktime(time.strptime(when, "%Y-%m-%d %H:%M:%S"))
            if ps - SLACK <= t <= ps + START_LAG:
                return True
    return False


def pid_proof(ev, folder):
    """(proof, problems): is ev's pid really BO7, with that start? (rule 0, 244b)"""
    pid, ps, te = ev.get("pid"), ev.get("pid_start"), ev.get("t_end")
    if not pid or ps is None:
        return None, []                     # judge() says what is missing
    live = proc_start_time(pid)
    if live is not None:
        if abs(live - ps) > SLACK:
            return None, ["pid %s now belongs to a process started %s, not the recorded %s" % (pid, _t(live), _t(ps))]
        img = proc_image(pid)
        ended = proc_exit_time(pid)
        if img is not None and not is_bo7_image(img):
            return None, ["pid %s is %s, not the BO7 exe %s" % (pid, img, bo7_exe_path())]
        if img is not None and ended is None:
            return "live (%s)" % img, []
        # Windows gives the start but will not name the image, or the process has ended and someone still holds it
        # open (the 12-07 Run B pid 9092, Claude 8's pid 3956): not proven running, so it needs an independent record
        # like a closed one, and Windows' exit time bounds the run (244d)
    else:
        ended = None
    ends = []                                   # (time the run ended at the latest, what says so, lag allowed)
    if ended is not None:
        ends.append((ended, "Windows", END_LAG))
    if _live_row(pid, ps) is not None:
        proof = "ledger"
        rows = [r for r in ledger_rows(pid) if abs((r.get("start") or 0) - ps) <= SLACK]
        gone = [r["gone"] for r in rows if r.get("gone") is not None]
        if gone:
            ends.append((max(gone), "the ledger", SLACK))
        elif not ends:                          # no recorded end: the last thing the ledger saw of this run
            seen = [r["seen"] for r in rows if r.get("seen") is not None]
            ends.append((max(seen), "the ledger (last seen)", END_LAG))
    else:
        # 244c: only the LIVE game logs at their install paths; files inside the evidence folder are content, never proof
        proof = None
        for path, kind in ((os.path.join(GAME_ROOT, "kronos", "Logs", "stock_mod_zones.log"), "smz"),
                           (os.path.join(GAME_ROOT, "kronos", "crash", "crash.txt"), "crash")):
            if _log_start_matches(path, kind, pid, ps):
                proof = "live %s start line (%s)" % (kind, path)
                if not ends:
                    ends.append((os.path.getmtime(path), "the live %s log (last written)" % kind, END_LAG))
                break
        if proof is None:
            return None, ["pid %s is not running and no independent record gives its start %s (the pid ledger, or the "
                          "live game logs at the install path; files in the evidence folder never count)" % (pid, _t(ps))]
    if te is not None:
        for end, who, lag in ends:
            if te > end + lag:
                return None, ["end %s is after %s saw pid %s end at %s" % (_t(te), who, pid, _t(end))]
    return proof, []


# ---------------------------------------------------------------- files
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def image_info(path):
    """(ok, text): a real PNG / JPEG of at least MIN_SHOT_BYTES and MIN_SHOT_W x MIN_SHOT_H"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            head = fh.read(1 << 16)
    except OSError as e:
        return False, "unreadable (%s)" % e.__class__.__name__
    wh = None
    if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
        wh, kind = struct.unpack(">II", head[16:24]), "png"
    elif head[:3] == b"\xff\xd8\xff":
        kind, i = "jpeg", 2
        while i + 9 < len(head):
            if head[i] != 0xFF:
                break
            mk, ln = head[i + 1], struct.unpack(">H", head[i + 2:i + 4])[0]
            if mk in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", head[i + 5:i + 9])
                wh = (w, h)
                break
            i += 2 + ln
    else:
        return False, "not a PNG or JPEG image"
    if wh is None:
        return False, "%s without a readable size" % kind
    if size < MIN_SHOT_BYTES or wh[0] < MIN_SHOT_W or wh[1] < MIN_SHOT_H:
        return False, "%s %dx%d, %d bytes: smaller than a screenshot (%dx%d, %d bytes)" % (
            kind, wh[0], wh[1], size, MIN_SHOT_W, MIN_SHOT_H, MIN_SHOT_BYTES)
    return True, "%s %dx%d" % (kind, wh[0], wh[1])


def log_pid(path, kind):
    """the pid a log names in its first line, or None"""
    try:
        with open(path, "rb") as fh:
            first = fh.readline().decode("utf-8", "replace").strip()
    except OSError:
        return None
    m = re.match(r"---- pid (\d+)", first) if kind == "poi" else re.search(r"\bpid (\d+)\s*$", first)
    return int(m.group(1)) if m else None


def _row(folder, name, kind):
    p = os.path.join(folder, name)
    st = os.stat(p)
    row = {"name": name, "kind": kind, "sha256": sha256(p), "size": st.st_size, "mtime": round(st.st_mtime, 3)}
    if kind in LOG_KINDS:
        row["log_pid"] = log_pid(p, kind)
    if kind == "shot":
        row["image_ok"], row["image"] = image_info(p)
    return row


def _mark_shots(ev):
    """244c: each screenshot row gets in_ledger = its sha256 was recorded by the tester inside this run.
    244d: each log / result row too (recorded by the tester / collector that copied it, up to CLOSE_GRACE after the end)"""
    pid, ps, te = ev.get("pid"), ev.get("pid_start"), ev.get("t_end")
    lo = max(x for x in (ps, ev.get("run_start")) if x is not None) if ps is not None else None
    for f in ev.get("files") or []:
        k = f.get("kind")
        if k not in LOG_KINDS + ART_KINDS:
            continue
        shot = k == "shot"
        f["in_ledger"] = bool(pid and ps is not None and te is not None and _shot_in_ledger(
            pid, ps, f.get("sha256"), lo if shot else ps, te if shot else te + CLOSE_GRACE,
            "shot_sha256" if shot else "sha256"))


# ---------------------------------------------------------------- rules
NOT_NOTED = "%s was not recorded in the pid ledger by the tester / collector that copied it (a hand-made or edited file)"


def judge(ev):
    """rules 1-5 on an evidence dict (no file access) -> list of reasons (empty = OK). Rule 0 is pid_proof()."""
    why = []
    pid, ps, te = ev.get("pid"), ev.get("pid_start"), ev.get("t_end")
    rs = ev.get("run_start") or ps
    if not pid:
        return ["no BO7 pid for this run"]
    if ps is None:
        return ["no start time for BO7 pid %s (process not seen by Windows)" % pid]
    if te is None or te < ps - SLACK:
        return ["no valid end time for BO7 pid %s" % pid]
    if ev.get("written") is not None and te > ev["written"] + SLACK:
        return ["end time %s is after the record was written %s" % (_t(te), _t(ev["written"]))]
    logs = arts = 0
    for f in ev.get("files") or []:
        k, mt = f.get("kind"), f.get("mtime")
        if k in LOG_KINDS:
            if f.get("log_pid") not in (None, pid):
                why.append("%s names pid %s, not %s (another BO7 start)" % (f["name"], f["log_pid"], pid))
                continue
            if mt is None or not ps - SLACK <= mt <= te + SLACK:
                why.append("%s is stale: written %s, outside pid %s's run %s..%s" % (f["name"], _t(mt), pid, _t(ps), _t(te)))
                continue
            if f.get("log_pid") == pid and not f.get("in_ledger"):
                why.append(NOT_NOTED % f["name"])
                continue
            logs += f.get("log_pid") == pid
            arts += f.get("log_pid") == pid and mt >= max(ps, rs) - SLACK
        elif k in ART_KINDS:
            if k == "shot" and not f.get("image_ok"):
                why.append("%s is not a real screenshot: %s" % (f["name"], f.get("image") or "not checked"))
                continue
            if k == "shot" and not f.get("in_ledger"):
                why.append("%s was not recorded in the pid ledger by the tester when it was taken" % f["name"])
                continue
            lo = max(ps, rs)
            if mt is None or not lo - SLACK <= mt <= te + SLACK:
                why.append("%s is stale: written %s, outside this run %s..%s" % (f["name"], _t(mt), _t(lo), _t(te)))
                continue
            if k == "result" and not f.get("in_ledger"):
                why.append(NOT_NOTED % f["name"])
                continue
            arts += 1
    if not logs:
        why.append("no log that names pid %s from its own run" % pid)
    if not arts:
        why.append("no screenshot, result or pid log written during this run")
    return why


def _t(x):
    return "?" if x is None else time.strftime("%H:%M:%S", time.localtime(x))


def write(folder, pid, pid_start, run_start, t_end, files, source, image=None):
    """files: [(name in folder, kind)] (kind poi / smz / shot / result / other). Writes evidence.json, returns (ok, reasons)."""
    rows, missing = [], []
    for name, kind in files:
        if os.path.isfile(os.path.join(folder, name)):
            rows.append(_row(folder, name, kind))
        else:
            missing.append(name)
    ev = {"format": "bw_live_evidence/3", "source": source, "pid": pid, "pid_start": pid_start, "run_start": run_start,
          "t_end": t_end, "written": time.time(), "image": image, "files": rows, "missing": missing}
    _mark_shots(ev)
    proof, pp = pid_proof(ev, folder)
    why = pp + judge(ev)
    ev["pid_proof"] = proof
    ev["verdict"] = OK if not why else UNVERIFIED + ": " + "; ".join(why)
    with open(os.path.join(folder, EVIDENCE_FILE), "w", encoding="utf-8") as fh:
        json.dump(ev, fh, indent=1)
    return not why, why


def check(folder):
    """(ok, reasons) for <folder>/evidence.json: every listed file still there with the same bytes and time, the pid
    proven to be BO7 again, rules 0-5 re-applied on what the files say now (never on the stored verdict)"""
    p = os.path.join(folder, EVIDENCE_FILE)
    try:
        with open(p, encoding="utf-8") as fh:
            ev = json.load(fh)
    except (OSError, ValueError) as e:
        return False, ["no readable %s (%s)" % (EVIDENCE_FILE, e.__class__.__name__)]
    if not isinstance(ev, dict):
        return False, ["%s is not a record" % EVIDENCE_FILE]
    why, rows = [], []
    for f in ev.get("files") or []:
        name = str(f.get("name", ""))
        q = os.path.join(folder, name)
        if not name or os.path.basename(name) != name or not os.path.isfile(q):
            why.append("%s is missing" % name)
            continue
        row = _row(folder, name, f.get("kind"))
        if row["sha256"] != f.get("sha256"):
            why.append("%s changed after the run (sha256 differs)" % name)
        elif f.get("kind") in LOG_KINDS and row["log_pid"] != f.get("log_pid"):
            why.append("%s pid line differs from the record" % name)
        elif f.get("mtime") is None or abs(row["mtime"] - f["mtime"]) > SLACK:
            why.append("%s write time differs from the record" % name)   # a hand-edited mtime in the json
        rows.append(row)
    ev2 = dict(ev, files=rows)                  # judged on what the files say, not on the stored fields
    _mark_shots(ev2)                            # and on the ledger now, not on a stored in_ledger
    _proof, pp = pid_proof(ev2, folder)
    j = judge(ev2)
    return (not why and not pp and not j), why + pp + j


def label(ok, why):
    return OK if ok else UNVERIFIED + ": " + "; ".join(why)


def main(argv):
    if len(argv) == 2 and argv[0] == "check":
        ok, why = check(argv[1])
        print(label(ok, why))
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
