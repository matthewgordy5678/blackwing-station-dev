"""bw_probe_session.py (Claude 1, 2026-12-06): arm / restore one SMZ test package (collision probes etc.) safely.

Why: on 12-06 a restore copied an old mods.json that had NO key for bw_coll_probe3; Kronos treats a mod folder
without a key as ON, so the owner's next start still served the probe and fataled (DEV ERROR 0x44F14881).
This tool always writes an EXPLICIT true/false for every test package folder present in kronos/mods.

  py -3.12 tools/bw_probe_session.py status
  py -3.12 tools/bw_probe_session.py arm bw_coll_probe4 [--from E:/zm_bo7_custom_ff/bw_coll_probe4] [--helper bw_coll_probe_tp]
  py -3.12 tools/bw_probe_session.py arm bw_coll_probe3b --helper bw_coll_probe_tp --isolate   # also bw_walk_der, bw_giantroom OFF
  py -3.12 tools/bw_probe_session.py restore
  py -3.12 tools/bw_probe_session.py watch          # waits for BO7 to start and exit, saves its logs, then restores

PROBE-TOOLING-099 (Claude 10, 2026-12-07): BO7 rewrites poi_reg.log and kronos/Logs/stock_mod_zones.log at every start, so the
11:46 probe3b session's lines were lost when the owner started BO7 again at 11:54. watch now copies those logs (plus crash.txt
and the probe helpers' result files, when present) into <logs>/sessions/<pid>_<YYYYMMDD_HHMMSS>/ with a manifest BEFORE it
restores. A failed copy never blocks the restore.

COLLECTOR-POI-144 (Claude 10, 2026-12-07): folders 38704 / 17976 / 41972 held the NEXT boot's poi_reg.log (a crashed
cod25-cod.exe stays alive while the next one starts, so watch never saw BO7 close). watch now follows every pid as its own
session (start = the process's real start time), snapshots the files while it runs, and takes a file only when it was
written between that process's start and close: poi_reg.log / stock_mod_zones.log must name the pid, crash.txt must have a
section for it. It waits --grace s after the last close for a restart before it restores.

Rules kept: refuses while BO7 runs; backs mods.json up to F:/Blackwing_Backups first; never deletes a mod folder;
never overwrites an installed package with different bytes; does not launch anything.
"""
import argparse
import hashlib
import json
import re
import os
import shutil
import subprocess
import sys
import time

GAME = os.environ.get("BW_GAME_ROOT", r"C:/BO7 Kronos/cod25")
KRONOS = os.path.join(GAME, "kronos")
MODS_DIR = os.path.join(KRONOS, "mods")
MODS_JSON = os.path.join(KRONOS, "mods.json")
BACKUPS = os.environ.get("BW_BACKUP_DIR", r"F:/Blackwing_Backups")
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.environ.get("BW_PROBE_STATE", os.path.join(os.path.dirname(HERE), "data", "probe_session.json"))
SESSION_LOGS = os.environ.get("BW_SESSION_LOGS", r"D:/zm_bo7_logs/sessions")
# (name in the session folder, path, the pid line to check or None); missing files are listed in the manifest, not an error
SESSION_FILES = (
    ("poi_reg.log", os.path.join(GAME, "poi_reg.log"), "poi"),
    ("stock_mod_zones.log", os.path.join(KRONOS, "Logs", "stock_mod_zones.log"), "smz"),
    ("crash.txt", os.path.join(KRONOS, "crash", "crash.txt"), "crash"),   # 144: append-only, one section per pid
    ("bw_coll_probe_tp_results.json", os.path.join(KRONOS, "bw_coll_probe_tp_out", "results.json"), None),
    ("bw_coll_probe_kino_walk_results.json", os.path.join(KRONOS, "bw_coll_probe_kino_walk_out", "results.json"), None),
    # 12-12: the Giant collision walk helper's verdict (tools/giant_coll_walk_gen.py writes the helper)
    ("bw_giant_coll_walk_results.json", os.path.join(KRONOS, "bw_giant_coll_walk_out", "results.json"), None),
    # PROBE-FOLLOWUP-117 (Claude 10): own_maps' logbook (h_falls holes) for the Run B verdict (bw_runb_result.py)
    ("blackwing_own_maps_results.json", os.path.join(KRONOS, "blackwing_own_maps_out", "results.json"), None),
)

# test packages: always written explicitly, OFF unless armed
TEST_PREFIXES = ("bw_coll_probe", "bw_native_test", "bw_own_theater_coll")
# 192b: pure probes (never a live map package); the only keys a restore with an UNREADABLE state switches off
PURE_PROBE_PREFIXES = ("bw_coll_probe", "bw_native_test")
# PRELIVE-NACHT-102 v2 (Claude 10; Claude 1 decision 12-07): own-map floor packages bw_own_<map>_coll* (Nacht, Harvest and later
# maps; Kino's bw_own_theater_coll* as before) are test packages too: arm accepts them, force_tests_off / restore switch them OFF.
OWN_COLL_RE = re.compile(r"^bw_own_[a-z0-9]+_coll")


def is_test_name(n):
    """a test package name: one of TEST_PREFIXES, or an own-map floor package bw_own_<map>_coll*"""
    return bool(n) and (n.startswith(TEST_PREFIXES) or OWN_COLL_RE.match(n) is not None)

# the normal Kino own-map zones: OFF while a probe session is armed, restored afterwards
THEATER_PREFIX = "bw_own_theater_"
# --isolate (Claude 2, 12-07, Claude 1 request): normal mods that load extra zones but are not part of the probe; switched
# OFF while armed with --isolate so they cannot confound the result, and put back to their exact previous key on restore.
# 12-12: bw_giantroom added - it dumps 221 Giant starting-room models at the host's own position, which sits in the middle
# of a collision walk's screenshots and costs 21 MB of zone memory.
ISOLATE_MODS = ("bw_walk_der", "bw_giantroom")


def bo7_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe"], capture_output=True, text=True,
                             timeout=20).stdout
    except Exception:
        return True  # fail closed: unknown = treat as running
    return "cod25-cod.exe" in out.lower()


def bo7_pid():
    """pid of the running cod25-cod.exe, or None (unknown or not running)"""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=20).stdout
    except Exception:
        return None
    m = re.search(r'"cod25-cod\.exe","(\d+)"', out, re.I)
    return int(m.group(1)) if m else None


def log_pid(path, kind):
    """the pid a log names in its first line: poi_reg.log '---- pid N', stock_mod_zones.log '... in cod25-cod.exe, pid N'"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            first = f.readline()
    except OSError:
        return None
    m = re.match(r"---- pid (\d+)", first) if kind == "poi" else re.search(r"\bpid (\d+)\s*$", first.strip())
    return int(m.group(1)) if m else None


def save_session_logs(pid, out_root=None, when=None):
    """copy the session's logs into <out_root>/<pid>_<time>/ + manifest.json. Returns the folder, or None when there was
    nothing to copy. Never raises: a problem is printed and recorded, the caller restores anyway."""
    try:
        out_root = out_root or SESSION_LOGS
        present = [(n, p, k) for n, p, k in SESSION_FILES if os.path.isfile(p)]
        if not present:
            print("session logs: none of the log files exist; nothing saved", flush=True)
            return None
        stamp = when or time.strftime("%Y%m%d_%H%M%S")
        folder = os.path.join(out_root, "%s_%s" % (pid if pid else "unknown", stamp))
        n = 1
        while os.path.exists(folder):  # never overwrite an earlier copy
            n += 1
            folder = os.path.join(out_root, "%s_%s_%d" % (pid if pid else "unknown", stamp, n))
        os.makedirs(folder)
        man = {"pid": pid, "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "files": {}}
        for name, path, kind in SESSION_FILES:
            if not os.path.isfile(path):
                man["files"][name] = {"source": path, "copied": False, "reason": "missing"}
                continue
            try:
                dst = os.path.join(folder, name)
                shutil.copy2(path, dst)
                h = hashlib.sha256()
                with open(dst, "rb") as f:
                    for b in iter(lambda: f.read(1 << 20), b""):
                        h.update(b)
                rec = {"source": path, "copied": True, "bytes": os.path.getsize(dst), "sha256": h.hexdigest(),
                       "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(path)))}
                if kind in ("poi", "smz"):
                    lp = log_pid(dst, kind)
                    rec["log_pid"] = lp
                    rec["pid_matches"] = (lp == pid) if (lp is not None and pid) else None
                man["files"][name] = rec
            except OSError as ex:
                man["files"][name] = {"source": path, "copied": False, "reason": str(ex)}
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(man, f, indent=1)
        bad = [k for k, v in man["files"].items() if v.get("pid_matches") is False]
        print("session logs saved: %s (%d file(s))%s" % (folder, sum(1 for v in man["files"].values() if v.get("copied")),
              ("; WARNING pid differs in " + ", ".join(bad)) if bad else ""), flush=True)
        return folder
    except Exception as ex:  # noqa: BLE001 - the restore must still happen
        print("WARNING: session logs not saved (%s); restoring anyway" % ex, flush=True)
        return None


# ---------------------------------------------------------------- COLLECTOR-POI-144 (Claude 10, 2026-12-07)
# On 12-07 three session folders held the NEXT boot's logs (38704 -> pid 44044, 17976 -> 6300, 41972 -> 15436): a crashed
# cod25-cod.exe stays alive while the next one starts and rewrites poi_reg.log, so "BO7 running" never went false and watch
# copied the new boot's files under the old pid. Now every pid is its own session; files are snapshotted while it runs and
# a file is taken only when it was written between that process's own start and close (and, for logs with a pid line, names
# that pid; for crash.txt, has a section for that pid).
POLL = 2.0           # s between tasklist polls while watching
GRACE = 20.0         # s to wait after the last close for a restart before restoring
RE_CRASH_PID = re.compile(r"^---- .*\bpid (\d+)\s*$", re.M)


def bo7_pids():
    """the set of running cod25-cod.exe pids; None when tasklist failed (unknown)"""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=20).stdout
    except Exception:
        return None
    return {int(p) for p in re.findall(r'"cod25-cod\.exe","(\d+)"', out, re.I)}


def proc_start_time(pid):
    """when the process started (epoch seconds), from GetProcessTimes; None when unknown (not Windows, gone, no access)"""
    if os.name != "nt" or not pid:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION (read-only)
        if not h:
            return None
        try:
            ft = [wintypes.FILETIME() for _ in range(4)]
            if not k.GetProcessTimes(h, *[ctypes.byref(x) for x in ft]):
                return None
            t = (ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime
            return t / 1e7 - 11644473600.0
        finally:
            k.CloseHandle(h)
    except Exception:
        return None


def pid_of_bytes(data, kind):
    """log_pid() on bytes already read: poi_reg.log '---- pid N', stock_mod_zones.log '... in cod25-cod.exe, pid N'"""
    first = data.split(b"\n", 1)[0].decode("utf-8", "replace")
    m = re.match(r"---- pid (\d+)", first) if kind == "poi" else re.search(r"\bpid (\d+)\s*$", first.strip())
    return int(m.group(1)) if m else None


def _stamp(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


class Session:
    """one cod25-cod.exe process. snapshot() copies each SESSION_FILES entry into <out_root>/<pid>_<start>.live/ whenever it
    changed and still belongs to this process; close() takes a last snapshot, writes manifest.json and renames the folder to
    <pid>_<close time> (the 099 name the Run B reader looks for). A file the next boot rewrote is never taken: the last good
    snapshot stays, and the manifest says why anything was not taken."""

    def __init__(self, pid, start, out_root=None):
        self.pid, self.start = pid, float(start)
        self.out_root = out_root or SESSION_LOGS
        self.cut = None      # start of a newer BO7 process: files without a pid line written after it are not ours
        self.close_t = None
        self.folder = None
        self.seen = {}       # name -> (mtime, size) last looked at
        self.recs = {}       # name -> manifest record
        self.snaps = {}      # name -> number of snapshots taken
        self.evidence = None # TESTER-EVIDENCE-244: label of <folder>/evidence.json after close()

    def newer_started(self, t):
        if self.cut is None or t < self.cut:
            self.cut = t

    def window(self):
        """(start, end) of this process's own time; end None while it runs and no newer BO7 has started"""
        hi = self.close_t
        if self.cut is not None:
            hi = self.cut if hi is None else min(hi, self.cut)
        return self.start, hi

    def check(self, data, kind, mtime):
        """(True, log pid or None) when these bytes are this session's file, else (False, reason). A log with a pid line is
        decided by that pid, crash.txt by a section for the pid, any other file by its write time inside window()."""
        if kind in ("poi", "smz"):
            lp = pid_of_bytes(data, kind)
            if lp is not None and self.pid:
                return (True, lp) if lp == self.pid else (False, "names pid %s: another BO7 start rewrote it" % lp)
        elif kind == "crash":
            if self.pid in {int(x) for x in RE_CRASH_PID.findall(data.decode("utf-8", "replace"))}:
                return True, None   # append-only: our section stays even when a later boot adds one
            return False, "no crash.txt section for pid %s (no fault logged)" % self.pid
        lo, hi = self.window()
        if mtime < lo:
            return False, "written %s, before this BO7 start %s (an earlier boot's file)" % (_stamp(mtime), _stamp(lo))
        if hi is not None and mtime > hi:
            nxt = self.cut is not None and mtime > self.cut
            return False, "written %s, after this session (%s)" % (_stamp(mtime), "the next boot" if nxt else "closed")
        return True, None

    def _dir(self):
        if self.folder is None:
            os.makedirs(self.out_root, exist_ok=True)
            base = os.path.join(self.out_root, "%s_%s.live" % (self.pid or "unknown", time.strftime("%Y%m%d_%H%M%S", time.localtime(self.start))))
            folder, n = base, 1
            while os.path.exists(folder):
                n += 1
                folder = "%s_%d" % (base, n)
            os.makedirs(folder)
            self.folder = folder
        return self.folder

    def snapshot(self, now=None):
        """copy whatever changed and is ours. Never raises."""
        now = time.time() if now is None else now
        for name, path, kind in SESSION_FILES:
            try:
                st = os.stat(path)
            except OSError:
                if name not in self.recs:
                    self.recs[name] = {"source": path, "copied": False, "reason": "missing"}
                continue
            key = (st.st_mtime, st.st_size)
            if self.seen.get(name) == key:
                continue
            self.seen[name] = key
            try:
                with open(path, "rb") as f:   # one read: the bytes checked are the bytes saved
                    data = f.read()
                ok, info = self.check(data, kind, st.st_mtime)
                if not ok:
                    if not self.recs.get(name, {}).get("copied"):
                        self.recs[name] = {"source": path, "copied": False, "reason": info, "mtime": _stamp(st.st_mtime)}
                    else:
                        self.recs[name]["later_not_taken"] = info   # the earlier good snapshot is kept
                    continue
                folder = self._dir()
                dst = os.path.join(folder, name)
                with open(dst + ".part", "wb") as f:
                    f.write(data)
                os.utime(dst + ".part", (st.st_atime, st.st_mtime))   # keep the source time (Run B freshness check, 117)
                os.replace(dst + ".part", dst)
                self.snaps[name] = self.snaps.get(name, 0) + 1
                rec = {"source": path, "copied": True, "mtime": _stamp(st.st_mtime), "snapshots": self.snaps[name],
                       "last_snapshot": _stamp(now)}
                if kind in ("poi", "smz"):
                    rec["log_pid"] = info
                    rec["pid_matches"] = (info == self.pid) if (info is not None and self.pid) else None
                elif kind == "crash":
                    rec["pid_section"] = True
                self.recs[name] = rec
            except Exception as ex:  # noqa: BLE001 - a snapshot problem never stops the watch
                if not self.recs.get(name, {}).get("copied"):
                    self.recs[name] = {"source": path, "copied": False, "reason": "snapshot failed: %s" % ex}

    def close(self, t=None):
        """last snapshot, manifest, final folder name. Returns the folder (None when it could not be written). Never raises."""
        self.close_t = time.time() if t is None else t
        try:
            self.snapshot(self.close_t)
            folder = self._dir()
            for name, rec in self.recs.items():
                if rec.get("copied"):
                    dst = os.path.join(folder, name)
                    h = hashlib.sha256()
                    with open(dst, "rb") as f:
                        for b in iter(lambda: f.read(1 << 20), b""):
                            h.update(b)
                    rec["bytes"], rec["sha256"] = os.path.getsize(dst), h.hexdigest()
            man = {"pid": self.pid, "saved": _stamp(self.close_t), "start": _stamp(self.start), "close": _stamp(self.close_t),
                   "next_boot": _stamp(self.cut) if self.cut is not None else None,
                   "rule": "COLLECTOR-POI-144: only files written between this BO7 process's start and close; poi_reg.log / "
                           "stock_mod_zones.log must name this pid, crash.txt must have a section for it",
                   "files": {n: self.recs.get(n, {"source": p, "copied": False, "reason": "missing"}) for n, p, _k in SESSION_FILES}}
            with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump(man, f, indent=1)
            final = os.path.join(self.out_root, "%s_%s" % (self.pid or "unknown", time.strftime("%Y%m%d_%H%M%S", time.localtime(self.close_t))))
            n, cand = 1, final
            while os.path.exists(cand):
                n += 1
                cand = "%s_%d" % (final, n)
            try:
                os.rename(folder, cand)
                self.folder = folder = cand
            except OSError as ex:
                print("WARNING: session folder kept as %s (%s)" % (folder, ex), flush=True)
            ev = self._evidence(folder, man)   # TESTER-EVIDENCE-244
            taken = [n for n, r in man["files"].items() if r.get("copied")]
            skipped = ["%s (%s)" % (n, r["reason"]) for n, r in man["files"].items()
                       if not r.get("copied") and r.get("reason") != "missing"]
            print("session logs saved: %s (%d file(s))%s" % (folder, len(taken), ("; NOT taken: " + "; ".join(skipped)) if skipped else ""),
                  flush=True)
            print("session evidence: %s" % ev, flush=True)
            return folder
        except Exception as ex:  # noqa: BLE001 - the restore must still happen
            print("WARNING: session logs not saved (%s); restoring anyway" % ex, flush=True)
            return None

    def _evidence(self, folder, man):
        """TESTER-EVIDENCE-244: <folder>/evidence.json for the files taken (pid, the process's real start, its end, hashes).
        A session folder is gameplay evidence only when bw_live_evidence.check(folder) passes. Never raises."""
        kinds = {"poi": "poi", "smz": "smz", None: "result"}   # crash.txt is hashed, not counted as proof of play
        try:
            import bw_live_evidence as EV
        except ImportError:
            self.evidence = "UNVERIFIED: tools/bw_live_evidence.py missing"
            return self.evidence
        try:
            files = [(n, kinds.get(k, "other")) for n, _p, k in SESSION_FILES if man["files"][n].get("copied")]
            _lo, hi = self.window()
            EV.note_files(self.pid, self.start, folder, files, "bw_probe_session watch")   # 244d: what the watch copied
            ok, why = EV.write(folder, self.pid, self.start, self.start, hi, files,
                               "bw_probe_session watch (COLLECTOR-POI-144)")
            self.evidence = EV.label(ok, why)
        except Exception as ex:  # noqa: BLE001
            self.evidence = "UNVERIFIED: evidence not written (%s)" % ex
        return self.evidence


def _ledger_live(pid):
    """TESTER-EVIDENCE-244b: note a running BO7 in the pid ledger (only a cod25-cod.exe under the install is written)"""
    try:
        import bw_live_evidence as EV
        EV.note_live(pid, "bw_probe_session watch")
    except Exception:  # noqa: BLE001 - never stops the watch
        pass


def _ledger_gone(s):
    try:
        import bw_live_evidence as EV
        EV.note_gone(s.pid, s.start, "bw_probe_session watch")
    except Exception:  # noqa: BLE001
        pass


def watch_sessions(out_root=None, start_timeout=4 * 3600, grace=GRACE, poll=POLL, save=True):
    """follow every cod25-cod.exe until all are closed (and none restarted within grace s). Returns the closed Sessions."""
    live, done = {}, []
    t0, last_close = time.time(), None
    print("waiting for BO7 to start ...", flush=True)
    while True:
        pids = bo7_pids()
        now = time.time()
        if pids is None:  # tasklist failed: unknown, keep the sessions open and ask again
            time.sleep(poll)
            continue
        for pid in sorted(pids - set(live)):
            st = proc_start_time(pid)
            start = st if (st is not None and st <= now) else now - poll
            for s in live.values():
                s.newer_started(start)
            live[pid] = Session(pid, start, out_root)
            _ledger_live(pid)   # 244b: a real cod25-cod.exe goes into the pid ledger while it runs
            print(time.strftime("%H:%M:%S"), "BO7 started (pid %s, %s)" % (pid, _stamp(start)), flush=True)
        if save:
            for s in live.values():
                s.snapshot(now)
        for pid in [p for p in live if p not in pids]:
            s = live.pop(pid)
            print(time.strftime("%H:%M:%S"), "BO7 closed (pid %s)" % pid, flush=True)
            _ledger_gone(s)
            if save:
                s.close(time.time())
            done.append(s)
            last_close = time.time()
        if not live:
            if not done and time.time() - t0 > start_timeout:
                print("BO7 never started")
                return done
            if done and time.time() - last_close >= grace:
                return done
        time.sleep(poll)


def sha8(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:8]


def load(path=MODS_JSON):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(d, path=MODS_JSON):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=4)
    os.replace(tmp, path)


def test_folders(mods_dir=MODS_DIR):
    if not os.path.isdir(mods_dir):
        return []
    return sorted(n for n in os.listdir(mods_dir)
                  if os.path.isdir(os.path.join(mods_dir, n)) and is_test_name(n))


def force_tests_off(d, mods_dir=MODS_DIR):
    """every test package folder (and every test key already listed) gets an explicit False."""
    e = d.setdefault("enabled", {})
    names = set(test_folders(mods_dir)) | {k for k in e if is_test_name(k)}
    for n in names:
        e[n] = False
    return sorted(names)


def backup(tag):
    os.makedirs(BACKUPS, exist_ok=True)
    dst = os.path.join(BACKUPS, "mods_json_before_%s_%s.json" % (tag, time.strftime("%Y%m%d_%H%M%S")))
    shutil.copy2(MODS_JSON, dst)
    return dst


def cmd_status(_a):
    d = load()
    e = d.get("enabled", {})
    print("BO7 running:", bo7_running())
    for n in test_folders():
        v = e.get(n, "MISSING KEY (= ON!)")
        print("  %-28s %s" % (n, v))
    th = {k: v for k, v in e.items() if k.startswith(THEATER_PREFIX) and not is_test_name(k)}
    print("  theater zones ON: %d/%d" % (sum(1 for v in th.values() if v), len(th)))
    for n in ISOLATE_MODS:
        if n in e or os.path.isdir(os.path.join(MODS_DIR, n)):
            print("  %-28s %s" % (n, e.get(n, "MISSING KEY (= ON)")))
    if os.path.exists(STATE):
        print("armed session:", open(STATE, encoding="utf-8").read().strip())
    bad = [n for n in test_folders() if n not in e]
    return 1 if bad else 0


def cmd_arm(a):
    if bo7_running():
        print("REFUSED: BO7 is running (no install/switch while it runs)")
        return 2
    if os.path.exists(STATE):
        print("REFUSED: a session is already armed (%s); run restore first" % STATE)
        return 2
    for nm in [a.name] + ([a.helper] if a.helper else []):
        if not re.fullmatch(r"[A-Za-z0-9_]+", nm or "") or not is_test_name(nm):
            print("REFUSED: %r is not a test package name (%s... or bw_own_<map>_coll...)" % (nm, "/".join(TEST_PREFIXES)))
            return 2
    if a.helper and not os.path.isdir(os.path.join(MODS_DIR, a.helper)):
        print("REFUSED: helper %s not installed" % a.helper)
        return 2
    dst = os.path.join(MODS_DIR, a.name)
    if a.src:
        src_ff = os.path.join(a.src, "mod.ff")
        if not os.path.isfile(src_ff) or not os.path.isfile(os.path.join(a.src, "mod.json")):
            print("REFUSED: %s has no mod.ff/mod.json" % a.src)
            return 2
        import bw_zone_gate as ZG                                                # ZONE-NAME-GATE-301
        try:
            ZG.require(src_ff, a.name)
        except ZG.ZoneGateRefused as e:
            print(str(e))
            return 2
        if os.path.isdir(dst):
            have = os.path.join(dst, "mod.ff")
            same_json = (os.path.isfile(os.path.join(dst, "mod.json")) and
                         sha8(os.path.join(dst, "mod.json")) == sha8(os.path.join(a.src, "mod.json")))
            if not os.path.isfile(have) or sha8(have) != sha8(src_ff) or not same_json:
                print("REFUSED: %s already installed with different bytes (never overwritten)" % dst)
                return 2
        else:
            shutil.copytree(a.src, dst)
    if not os.path.isdir(dst):
        print("REFUSED: %s not installed and no --from given" % dst)
        return 2
    import bw_zone_gate as ZG                                                    # ZONE-NAME-GATE-301: never arm a misnamed zone
    try:
        ZG.require_dir(dst, a.name)
    except ZG.ZoneGateRefused as e:
        print(str(e))
        return 2
    bk = backup("arm_" + a.name)
    d = load()
    # PROBE-RESTORE-192: the pre-arm value of EVERY key arm changes (None = key missing) so restore can put it back
    pre = dict(d.get("enabled", {}))
    force_tests_off(d)
    e = d["enabled"]
    theater_was = {k: v for k, v in e.items() if k.startswith(THEATER_PREFIX) and not is_test_name(k)}
    if not a.keep_theater:
        for k in theater_was:
            e[k] = False
    # isolate_was: previous key per mod, None = the key was missing (Kronos treats that as ON)
    isolate_was = {}
    if a.isolate:
        for n in ISOLATE_MODS:
            if n in e or os.path.isdir(os.path.join(MODS_DIR, n)):
                isolate_was[n] = e.get(n)
                e[n] = False
    e[a.name] = True
    if a.helper:
        e[a.helper] = True
    pre_arm = {k: pre.get(k) for k in sorted(set(e) | set(pre)) if (k in pre) != (k in e) or pre.get(k) != e.get(k)}
    # 192b (Claude 8): everything that can fail first (sha8), then the state file ATOMICALLY, and only then mods.json.
    # A failure before save(d) leaves mods.json un-armed; restore then writes the pre-arm values = no change.
    ff8 = sha8(os.path.join(dst, "mod.ff"))
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"armed": a.name, "helper": a.helper, "backup": bk, "theater_was": theater_was,
                   "isolate_was": isolate_was, "pre_arm": pre_arm,
                   "sha8": ff8, "time": time.strftime("%Y-%m-%d %H:%M:%S")}, f, indent=1)
    os.replace(tmp, STATE)
    save(d)
    print("ARMED %s (mod.ff %s), helper %s, theater %s; backup %s" % (a.name, ff8,
                                                                   a.helper, "kept" if a.keep_theater else "OFF", bk))
    if a.isolate:
        print("ISOLATED (OFF until restore): %s" % (", ".join(sorted(isolate_was)) or "none present"))
    return 0


def restore():
    if bo7_running():
        print("REFUSED: BO7 is running")
        return 2
    st = None
    if os.path.exists(STATE):
        try:
            with open(STATE, encoding="utf-8") as f:
                st = json.load(f)
            if not isinstance(st, dict):
                raise ValueError("state is not an object")
        except (OSError, ValueError) as ex:
            print("WARNING: state file unreadable (%s); pure probe packages forced OFF, theater zones and "
                  "bw_own_*_coll packages left as they are" % ex)
            st = {}
    d = load()
    e = d.setdefault("enabled", {})
    before = dict(e)
    pre_arm = pre_arm_of(st)
    if pre_arm is not None:
        # PROBE-RESTORE-192: every key arm changed goes back to its exact pre-arm value. A key that was missing is
        # removed again, except a test package (a missing key = ON for Kronos): that one gets an explicit False.
        # Keys arm did not touch keep their current value (anything toggled while armed survives).
        for k, v in pre_arm.items():
            if v is None:
                if is_test_name(k):
                    e[k] = False
                else:
                    e.pop(k, None)
            else:
                e[k] = v
        names = []   # 192b: only keys this tool changed are touched; an installed live package (coll2d) stays as it is
    elif st:
        # old state whose arm backup is unreadable: theater + isolate back, and OFF only what that session itself
        # turned on (its armed package + helper); other test packages, e.g. a live Kino coll2d, are left alone
        for k, v in st.get("theater_was", {}).items():
            e[k] = v
        for k, v in (st.get("isolate_was") or {}).items():
            if k not in ISOLATE_MODS:
                continue
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        names = sorted(n for n in (st.get("armed"), st.get("helper")) if n and is_test_name(n))
        for n in names:
            e[n] = False
    elif st == {}:
        # unreadable state: we cannot know what was armed. OFF only the pure probe packages (never a live map package
        # bw_own_<map>_coll*); say so, so the bw_own_*_coll keys get a look by hand
        names = sorted(k for k in set(test_folders()) | set(e) if k.startswith(PURE_PROBE_PREFIXES))
        for n in names:
            e[n] = False
        print("WARNING: check the bw_own_*_coll keys by hand (left as they are): %s" %
              (", ".join("%s=%s" % (k, e[k]) for k in sorted(e) if is_test_name(k) and k not in names) or "none"))
    else:
        names = []   # 192b (Claude 1): nothing armed -> restore / watch change NOTHING (no-op)
    changed = {k: (before.get(k), e.get(k)) for k in sorted(set(before) | set(e))
               if (k in before) != (k in e) or before.get(k) != e.get(k)}
    if changed:
        save(d)
    if st is not None and os.path.exists(STATE):
        os.replace(STATE, STATE + ".done_" + time.strftime("%H%M%S"))
    print("RESTORED (%s): %d key(s) changed" % ("exact pre-arm values" if pre_arm is not None else
                                              "no pre-arm record" if not st else "old state", len(changed)))
    for k, (b, a_) in changed.items():
        print("  %-30s %s -> %s" % (k, "MISSING" if b is None and k not in before else b, "MISSING" if k not in e else a_))
    if names:
        print("  test packages explicitly OFF: %s" % ", ".join(names))
    return 0


def pre_arm_of(st):
    """the pre-arm values to restore, or None. New states carry pre_arm; an old (pre-192) state gets them from its
    arm-time mods.json backup, for the keys arm touches (test packages, Kino zones, isolate mods)."""
    if not st:
        return None
    if isinstance(st.get("pre_arm"), dict):
        return st["pre_arm"]
    try:
        with open(st.get("backup") or "", encoding="utf-8") as f:
            old = json.load(f).get("enabled", {})
    except (OSError, ValueError, AttributeError):
        return None
    cur = load().get("enabled", {})
    keys = {k for k in set(old) | set(cur) if is_test_name(k)} | set(st.get("theater_was") or {}) |         set(st.get("isolate_was") or {})
    return {k: old.get(k) for k in sorted(keys)}


def cmd_restore(_a):
    return restore()


def cmd_watch(a):
    # 144: one session per cod25-cod.exe pid, logs saved per pid BEFORE restore (never raises); restore once all are closed
    done = watch_sessions(a.logs_dir, a.start_timeout, a.grace, a.poll, save=not a.no_logs)
    if not done:
        print("restoring anyway")
    return restore()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("status").set_defaults(fn=cmd_status)
    ar = s.add_parser("arm")
    ar.add_argument("name")
    ar.add_argument("--from", dest="src")
    ar.add_argument("--helper", default=None)
    ar.add_argument("--keep-theater", action="store_true", help="leave the Kino zones ON (for a Kino collision package like bw_own_theater_coll2b)")
    ar.add_argument("--isolate", action="store_true",
                    help="also switch OFF %s while armed (restored exactly on restore)" % ", ".join(ISOLATE_MODS))
    ar.set_defaults(fn=cmd_arm)
    s.add_parser("restore").set_defaults(fn=cmd_restore)
    w = s.add_parser("watch")
    w.add_argument("--start-timeout", type=float, default=4 * 3600)
    w.add_argument("--logs-dir", default=None, help="where the session logs go (default %s, env BW_SESSION_LOGS)" % SESSION_LOGS)
    w.add_argument("--no-logs", action="store_true", help="restore only, do not copy the session logs")
    w.add_argument("--grace", type=float, default=GRACE, help="seconds to wait after the last close for a restart (default %(default)s)")
    w.add_argument("--poll", type=float, default=POLL, help="seconds between checks while watching (default %(default)s)")
    w.set_defaults(fn=cmd_watch)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
