# owner: Claude 4 (ACTS-LOCK-161, 2026-12-07; 161b stale + FIFO fix the same day). One acts.exe at a time.
# STAGED ACTS-PRIO-196b (Claude 2, 12-07): + priority lane `--prio install` (capped, logged; a corrupt jump log = FIFO). Not installed.
"""Atomic, FIFO-fair lock for acts.exe runs.

    py -3.12 tools/bw_acts_lock.py run --task "my task" -- <cmd> [args...]
    py -3.12 tools/bw_acts_lock.py status

The lock is the file E:/Blackwing_Temp/acts.lock, created with O_CREAT|O_EXCL, so only one process can win. It
holds {"pid", "task", "time"}.

Stale (161b, Claude 9 / Claude 1): a readable lock is taken over when its holder pid is gone AND no acts.exe is
running AND it is older than 60 s (a killed wrapper no longer blocks everyone for 30 minutes). An unreadable lock
keeps the old rule: stale only when older than 30 minutes. A stale lock is renamed away (never two breakers).

Fair (161b): every `run` first writes a ticket into E:/Blackwing_Temp/acts.queue/ (name = arrival time + pid) and
only tries for the lock while its ticket is the oldest ticket of a LIVE waiter. Waiters therefore go in arrival
order; a dead waiter's ticket is moved to acts.queue/dead/ (not deleted) and skipped. `run` then waits until it holds
the lock, no cod25-cod.exe and no acts.exe is running, runs the command, releases the lock (only if it is still its
own) and removes its own ticket. Exit code = the command's. Callers of the old version (no ticket) are not blocked by
the queue; they only compete for the lock as before.

Priority lane (ACTS-PRIO-196, Claude 2, staged): `run --prio install` marks a short job that a head install depends
on (a 10 s head compile behind a 40 min looks build). Its ticket goes ahead of normal tickets in the queue; it never
preempts the running holder (the lock is untouched). Caps, so it can't starve anyone:
  - a ticket (any lane) that has waited PROTECT_SECS (20 min) or more keeps its arrival place: nobody jumps it;
  - at most JUMP_CAP (3) jumps per JUMP_WINDOW (30 min); after that install tickets wait in plain FIFO.
Every jump (an install ticket taking the lock while older normal tickets wait) is logged as one JSON line in
<queue>/jumps.jsonl and printed. A jump log that can't be parsed closes the lane (plain FIFO; `status` warns;
the file is never rewritten). Tickets without "prio" are normal; old callers are unchanged.

In-process use (ACTS-LOCK-TESTS-289, Claude 4, 12-07): tools call `bw_acts_lock.subprocess_run(cmd, **kw)` instead
of `subprocess.run` for every command that MAY be acts.exe. Same signature and return value as subprocess.run.
  - cmd[0] not named acts*: passed straight to subprocess.run (no lock, no wait);
  - this process (or a parent) already holds the lock (env BW_ACTS_LOCK_HELD == the lock path, set by `run` and by
    subprocess_run for its child): passed straight through, so a test started under `run` never deadlocks;
  - otherwise: the same ticket queue + lock + BO7/acts blocker as `run`, then subprocess.run, then release.
    The wait is capped by `lock_wait` (default env BW_ACTS_LOCK_WAIT, else 900 s); past it ActsLockBusy is raised,
    a subprocess.SubprocessError, so callers that already catch timeouts / OSError handle it the same way.
"""
import argparse
import contextlib
import json
import math
import os
import shutil
import subprocess
import sys
import time

LOCK = os.environ.get("BW_ACTS_LOCK", r"E:\Blackwing_Temp\acts.lock")
STALE_SECS = 30 * 60        # unreadable lock
GRACE_SECS = 60             # readable lock whose holder is gone and no acts.exe runs
PRIOS = ("install",)        # ACTS-PRIO-196: the only priority lane
PROTECT_SECS = 20 * 60      # a ticket waiting this long can no longer be jumped
JUMP_CAP = 3                # jumps allowed per JUMP_WINDOW
JUMP_WINDOW = 30 * 60
NOWIN = 0x08000000 if os.name == "nt" else 0
HELD_ENV = "BW_ACTS_LOCK_HELD"   # ACTS-LOCK-TESTS-289: set for children of the lock holder (re-entrant pass-through)
WAIT_SECS = 900                  # ACTS-LOCK-TESTS-289: default cap on waiting for the lock in subprocess_run


def _snapshot():
    """2026-12-23 (claude_2, 1aaa7ade): [(pid, name)] straight from Windows in a few ms, None = cannot tell -> tasklist as before.
    tasklist needed 10 s to minutes on the busy PC, so the whole queue stood still for half an hour."""
    try:
        import bw1_proclist
        return bw1_proclist.snapshot()
    except Exception:  # noqa: BLE001 - this way cannot tell: the old way is asked
        return None


def _tasklist(image):
    snap = _snapshot()
    if snap is not None:
        return any(image.lower() == name.lower() for _pid, name in snap)
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + image, "/NH"], capture_output=True, text=True,
                             creationflags=NOWIN).stdout
    except OSError:
        return False
    return image.lower() in out.lower()


def acts_running():
    return _tasklist("acts.exe") or _tasklist("bo7-linker.exe")      # 2026-12-27: what a stopped build left running counts too


def born(pid):
    """when this process was started (Windows' own number), None = it does not live or cannot be asked. A pid alone can belong to a new process"""
    if os.name != "nt":
        return None
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    try:
        h = k.OpenProcess(0x1000, False, int(pid))                    # PROCESS_QUERY_LIMITED_INFORMATION
    except (TypeError, ValueError):
        return None
    if not h:
        return None
    try:
        t, code = [ctypes.c_uint64() for _ in range(4)], ctypes.c_uint32()
        if not k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code)) or code.value != 259:      # 259 = still running
            return None
        return t[0].value if k.GetProcessTimes(ctypes.c_void_p(h), *[ctypes.byref(x) for x in t]) else None
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


def child_alive(info):
    """2026-12-27: the wrapper of a build was ended, the build went on, and after 60 s somebody else got the lock beside it"""
    return bool(info.get("child") and info.get("child_born")) and born(info["child"]) == info["child_born"]


def note_child(child, path=LOCK):
    """the holder writes down what it started. A lock that cannot be written stays as it was"""
    info = read_lock(path)
    if not isinstance(info, dict) or info.get("pid") != os.getpid():
        return False
    info.update(child=child, child_born=born(child))
    new = "%s.new.%d" % (path, os.getpid())
    for _n in range(25):
        try:
            with open(new, "w", encoding="utf-8") as f:
                json.dump(info, f)
            os.replace(new, path)
            return True
        except OSError:                                               # somebody reads it at this moment
            time.sleep(0.2)
    return False


def pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    snap = _snapshot()
    if snap is not None:
        return any(pid == p for p, _name in snap)
    out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True,
                         creationflags=NOWIN).stdout
    return (" %d " % pid) in out


def read_lock(path=LOCK):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def is_stale(path=LOCK, now=None):
    now = time.time() if now is None else now
    try:
        age = now - os.path.getmtime(path)
    except OSError:
        return False
    info = read_lock(path)
    if not isinstance(info, dict) or "pid" not in info:
        return age > STALE_SECS                       # unreadable / half-written: the old 30-minute rule
    if pid_alive(info.get("pid")) or child_alive(info):
        return False
    if acts_running():                                # the wrapper died but its acts.exe may still be compiling
        return False
    return age > GRACE_SECS


def try_acquire(task, path=LOCK, pid=None):
    """True if this call created the lock. Breaks a stale lock first (rename, so two breakers can't both win)."""
    pid = os.getpid() if pid is None else pid
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and is_stale(path):
        try:
            os.replace(path, "%s.stale.%d" % (path, os.getpid()))
        except OSError:
            pass
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"pid": pid, "task": task, "time": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
    return True


def release(path=LOCK, pid=None):
    """12-24 (claude_2): another program that reads the file at this moment makes Windows refuse (WinError 32) and a whole
    build died at its end. Up to 10 s of tries; still refused = a warning, never an error: a dead holder's lock is taken over after 60 s."""
    pid = os.getpid() if pid is None else pid
    for n in range(50):
        try:
            with open(path, encoding="utf-8") as f:
                info = json.load(f)
            if not isinstance(info, dict) or info.get("pid") != pid:
                return False
            os.remove(path)
            return True
        except FileNotFoundError:
            return False
        except ValueError:
            return False
        except OSError:
            time.sleep(0.2)
    print("[acts lock] %s could not be removed, somebody keeps it open" % path, file=sys.stderr)
    return False


# ------------------------------------------------------------------ FIFO queue (161b) -------
def queue_dir(path=LOCK):
    return os.path.splitext(path)[0] + ".queue"


def take_ticket(task, path=LOCK, pid=None, now_ns=None, prio=None):
    """write this waiter's ticket; returns its file path. Name sorts in arrival order (time, then pid).
    prio="install" puts it in the priority lane (ACTS-PRIO-196); the name keeps the arrival time."""
    pid = os.getpid() if pid is None else pid
    if prio is not None and prio not in PRIOS:
        raise ValueError("unknown prio %r (only %s)" % (prio, ", ".join(PRIOS)))
    q = queue_dir(path)
    os.makedirs(q, exist_ok=True)
    ns = time.time_ns() if now_ns is None else now_ns
    info = {"pid": pid, "task": task, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    if prio:
        info["prio"] = prio
    while True:
        t = os.path.join(q, "%020d_%08d.json" % (ns, pid))
        try:
            f = open(t, "x", encoding="utf-8")
            break
        except FileExistsError:   # 2026-12-27: two threads of one process in the same clock tick got the same name
            if now_ns is not None:
                raise
            ns += 1
    with f:
        json.dump(info, f)
    return t


def drop_ticket(ticket, tries=50, pause=0.2):
    """our own ticket only (tool runtime state). 2026-12-27 (claude_2, d5b7a7ac): every waiter reads all tickets every few
    seconds, and Windows refuses to delete a file somebody reads. One refused try left the ticket of a living process at the
    head of the queue and everybody waited behind it for an hour. So: up to 10 s of tries, like release()."""
    for _n in range(tries):
        try:
            os.remove(ticket)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            time.sleep(pause)
    print("[acts lock] ticket %s could not be removed, somebody keeps it open" % ticket, file=sys.stderr)
    return False


def tickets(path=LOCK, alive=pid_alive, move=True):
    """live tickets in arrival order: [(file, info)]. Dead waiters' tickets go to <queue>/dead/ (moved, not deleted;
    move=False for read-only callers such as `status`)."""
    q = queue_dir(path)
    out = []
    try:
        names = sorted(n for n in os.listdir(q) if n.endswith(".json"))
    except OSError:
        return out
    for n in names:
        p = os.path.join(q, n)
        try:
            with open(p, encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, ValueError):
            continue            # being written right now; skip this round
        if alive(info.get("pid")):
            out.append((p, info))
        elif move:
            try:
                os.makedirs(os.path.join(q, "dead"), exist_ok=True)
                shutil.move(p, os.path.join(q, "dead", n))
            except OSError:
                pass
    # 2026-12-27: a process that has a newer ticket is past its older one (or waits with it after the newer one, in another
    # thread): a ticket left behind never stands in front of the others
    newest = {i.get("pid"): p for p, i in out}
    return [(p, i) for p, i in out if newest[i.get("pid")] == p]


# ------------------------------------------------------------------ priority lane (ACTS-PRIO-196) -------
def jumps_path(path=LOCK):
    return os.path.join(queue_dir(path), "jumps.jsonl")


def arrival(ticket_file):
    """arrival time in seconds, from the ticket name (ns)"""
    try:
        return int(os.path.basename(ticket_file).split("_")[0]) / 1e9
    except (ValueError, IndexError):
        return 0.0


def jumps_state(path=LOCK, now=None):
    """-> (jumps in the last JUMP_WINDOW, corrupt). 196b (Claude 8's FAIL): any line that can't be parsed, or an
    unreadable file, closes the lane (returns JUMP_CAP) so the queue falls back to plain FIFO. The file is never
    deleted or rewritten here; `status` warns so someone fixes it by hand. A missing file = 0 jumps."""
    now = time.time() if now is None else now
    try:
        with open(jumps_path(path), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return 0, False
    except Exception:
        return JUMP_CAP, True
    n, bad = 0, False
    for line in lines:
        if not line.strip():
            continue
        try:
            t = float(json.loads(line)["t"])
            if not math.isfinite(t):
                raise ValueError("t not finite")
        except Exception:
            bad = True
            continue
        if now - t < JUMP_WINDOW:
            n += 1
    if bad:
        return max(n, JUMP_CAP), True
    return n, False


def recent_jumps(path=LOCK, now=None):
    return jumps_state(path, now)[0]


def ordered(live, path=LOCK, now=None):
    """the queue order: protected tickets (waited >= PROTECT_SECS) first, then the install lane (while the jump cap
    allows), then normal tickets; arrival order inside each group. Without install tickets this is plain FIFO."""
    now = time.time() if now is None else now
    if not any(i.get("prio") in PRIOS for _p, i in live):
        return list(live)
    lane = recent_jumps(path, now) < JUMP_CAP

    def rank(x):
        p, i = x
        if now - arrival(p) >= PROTECT_SECS:
            return 0
        if lane and i.get("prio") in PRIOS:
            return 1
        return 2
    return sorted(live, key=lambda x: (rank(x), arrival(x[0]), x[0]))


def note_jump(ticket, info, live, path=LOCK, now=None, log=print):
    """called when `ticket` takes the lock: if older normal tickets are still waiting, it jumped them; log it."""
    now = time.time() if now is None else now
    if info.get("prio") not in PRIOS:
        return None
    me = arrival(ticket)
    passed = [i for p, i in live if os.path.normcase(p) != os.path.normcase(ticket) and arrival(p) < me
              and i.get("prio") not in PRIOS]
    if not passed:
        return None
    rec = {"t": now, "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "pid": info.get("pid"),
           "task": info.get("task"), "prio": info.get("prio"),
           "passed": [{"pid": i.get("pid"), "task": i.get("task")} for i in passed]}
    try:
        os.makedirs(queue_dir(path), exist_ok=True)
        with open(jumps_path(path), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass
    log("priority jump: pid %s (%s) ahead of %d waiting: %s" % (info.get("pid"), info.get("task"), len(passed),
        ", ".join("pid %s (%s)" % (i.get("pid"), i.get("task")) for i in passed)))
    return rec


def my_turn(ticket, path=LOCK, alive=pid_alive, now=None):
    live = ordered(tickets(path, alive), path, now)
    return bool(live) and os.path.normcase(live[0][0]) == os.path.normcase(ticket), live


def blocker():
    if _tasklist("cod25-cod.exe"):
        return "BO7 (cod25) running"
    if acts_running():
        return "acts.exe or bo7-linker.exe running"
    return None


class ActsLockBusy(subprocess.SubprocessError):
    """ACTS-LOCK-TESTS-289: the acts lock could not be taken within the wait cap (BO7 running, acts busy, queue)."""


def _held(path=LOCK, env=None):
    v = (os.environ if env is None else env).get(HELD_ENV)
    return bool(v) and os.path.normcase(os.path.abspath(v)) == os.path.normcase(os.path.abspath(path))


def is_acts(cmd):
    """True when argv[0] (list/tuple, or the first word of a string) names acts / acts.exe."""
    if isinstance(cmd, (list, tuple)):
        first = str(cmd[0]) if cmd else ""
    else:
        first = str(cmd).strip()
        first = first[1:first.index('"', 1)] if first.startswith('"') and '"' in first[1:] else (first.split() or [""])[0]
    name = os.path.basename(first.strip('"')).lower()
    return name in ("acts", "acts.exe")


def _acquire(ticket, task, path, poll, log, wait=None):
    """Wait for our turn + the lock + no blocker. Returns `live` once the lock is held; ActsLockBusy past `wait` s."""
    said, t0 = None, time.time()
    while True:
        first, live = my_turn(ticket, path)
        if not first:
            ahead = [i for p, i in live if os.path.normcase(p) != os.path.normcase(ticket)]
            pos = next((k for k, (p, _i) in enumerate(live) if os.path.normcase(p) == os.path.normcase(ticket)), len(live))
            why = "in queue, %d ahead (next: pid %s, %s)" % (pos, ahead[0].get("pid") if ahead else "?",
                                                           ahead[0].get("task") if ahead else "?")
        elif try_acquire(task, path):
            why = blocker()
            if not why:
                break
            release(path)
        else:
            info = read_lock(path) or {}
            why = "first in queue; lock held by pid %s (%s)" % (info.get("pid"), info.get("task"))
        if why != said:
            log("waiting: " + why)
            said = why
        if wait is not None and time.time() - t0 >= wait:
            raise ActsLockBusy("acts lock not taken within %d s (%s): %s" % (wait, task, why))
        time.sleep(poll)
    return live


def run(cmd, task, path=LOCK, poll=5, log=print, prio=None):
    ticket = take_ticket(task, path, prio=prio)
    try:
        live = _acquire(ticket, task, path, poll, log)
        note_jump(ticket, {"pid": os.getpid(), "task": task, "prio": prio}, live, path, log=log)
        drop_ticket(ticket)      # holding the lock now: leave the queue so the next waiter is first
        ticket = None
        log("lock taken, running: " + " ".join(cmd))
        try:
            # 289: children (a test suite, a build) see the lock as held and pass their own acts calls straight through
            with subprocess.Popen(cmd, env=dict(os.environ, **{HELD_ENV: path})) as p:
                try:
                    try:
                        note_child(p.pid, path)
                    except Exception as e:                            # the build goes on, only without the note
                        log("could not write the build into the lock (%s): it is not protected if this window is closed" % e)
                    return p.wait()
                except BaseException:                                 # as subprocess.call does
                    p.kill()
                    raise
        finally:
            release(path)
    finally:
        if ticket:
            drop_ticket(ticket)


@contextlib.contextmanager
def build_slot(task, *, path=None, wait=0, log=None):
    """Own one FIFO slot across a monitored child and its validation. Never re-enter by PID."""
    path = path or LOCK
    log = log or (lambda m: print("[acts lock] " + m, file=sys.stderr))
    ticket = take_ticket(task, path)
    try:
        live = _acquire(ticket, task, path, 2, log, wait=wait)
        try:
            note_jump(ticket, {"pid": os.getpid(), "task": task, "prio": None}, live, path, log=log)
            drop_ticket(ticket)
            ticket = None
            yield path
        finally:
            release(path)
    finally:
        if ticket:
            drop_ticket(ticket)


def subprocess_run(cmd, *args, task=None, lock_wait=None, lock_path=None, lock_log=None,
                   pre_spawn=None, force_lock=False, **kw):
    """ACTS-LOCK-TESTS-289: drop-in for subprocess.run. acts.exe commands run under the acts lock (see the docstring).

    pre_spawn: optional callable invoked AFTER the lock is held and IMMEDIATELY BEFORE the child is
    created. If it raises, the lock is released and nothing is spawned. This closes the window where a
    guard checked before a long FIFO wait could be stale by the time the build actually starts.
    force_lock: take the lock even for a non-acts executable (e.g. bo7-linker.exe, which is_acts()
    does not match but which must still never run concurrently).
    """
    path = lock_path or LOCK
    if not (is_acts(cmd) or force_lock) or _held(path, kw.get("env")) or _held(path):
        if pre_spawn is not None:
            pre_spawn()
        return subprocess.run(cmd, *args, **kw)
    if lock_wait is None:
        try:
            lock_wait = float(os.environ.get("BW_ACTS_LOCK_WAIT", WAIT_SECS))
        except ValueError:
            lock_wait = WAIT_SECS
    task = task or ("in-process: " + " ".join(str(c) for c in (cmd if isinstance(cmd, (list, tuple)) else [cmd]))[:70])
    with build_slot(task, path=path, wait=lock_wait, log=lock_log):
        kw["env"] = dict(kw.get("env") or os.environ, **{HELD_ENV: path})
        if pre_spawn is not None:
            pre_spawn()              # re-validate with the lock held, immediately before spawn
        return subprocess.run(cmd, *args, **kw)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--task", default="")
    r.add_argument("--prio", choices=PRIOS, default=None,
                   help="priority lane for a short job a head install depends on (ACTS-PRIO-196); capped, logged")
    r.add_argument("rest", nargs=argparse.REMAINDER)
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        info = read_lock(LOCK)
        jn, jbad = jumps_state(LOCK)
        q = [{"pid": i.get("pid"), "task": i.get("task"), "since": i.get("time"), "prio": i.get("prio")}
             for _p, i in ordered(tickets(LOCK, move=False), LOCK)]
        print(json.dumps({"lock": LOCK, "held": info, "stale": is_stale(LOCK) if info else None, "blocker": blocker(),
                          "queue": q, "jumps_30min": jn, "jump_cap": JUMP_CAP, "jumps_log_corrupt": jbad}))
        if jbad:
            print("WARNING: %s has a line that can't be parsed; the priority lane is closed (plain FIFO) until the "
                  "file is fixed by hand" % jumps_path(LOCK), file=sys.stderr)
        return 0
    rest = a.rest[1:] if a.rest[:1] == ["--"] else a.rest
    if not rest:
        ap.error("run needs -- <cmd>")
    return run(rest, a.task or " ".join(rest)[:80], LOCK, prio=a.prio)


if __name__ == "__main__":
    sys.exit(main())
