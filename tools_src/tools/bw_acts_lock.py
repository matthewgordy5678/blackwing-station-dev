# owner: Claude 4 (ACTS-LOCK-161, 2026-12-07; 161b stale + FIFO fix the same day). One acts.exe at a time.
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
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

LOCK = os.environ.get("BW_ACTS_LOCK", r"E:\Blackwing_Temp\acts.lock")
STALE_SECS = 30 * 60        # unreadable lock
GRACE_SECS = 60             # readable lock whose holder is gone and no acts.exe runs
NOWIN = 0x08000000 if os.name == "nt" else 0


def _tasklist(image):
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + image, "/NH"], capture_output=True, text=True,
                             creationflags=NOWIN).stdout
    except OSError:
        return False
    return image.lower() in out.lower()


def acts_running():
    return _tasklist("acts.exe")


def pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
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
    if pid_alive(info.get("pid")):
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
    pid = os.getpid() if pid is None else pid
    info = read_lock(path)
    if info and info.get("pid") == pid:
        os.remove(path)
        return True
    return False


# ------------------------------------------------------------------ FIFO queue (161b) -------
def queue_dir(path=LOCK):
    return os.path.splitext(path)[0] + ".queue"


def take_ticket(task, path=LOCK, pid=None, now_ns=None):
    """write this waiter's ticket; returns its file path. Name sorts in arrival order (time, then pid)."""
    pid = os.getpid() if pid is None else pid
    q = queue_dir(path)
    os.makedirs(q, exist_ok=True)
    t = os.path.join(q, "%020d_%08d.json" % (time.time_ns() if now_ns is None else now_ns, pid))
    with open(t, "x", encoding="utf-8") as f:
        json.dump({"pid": pid, "task": task, "time": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
    return t


def drop_ticket(ticket):
    try:
        os.remove(ticket)       # our own ticket only (tool runtime state)
    except OSError:
        pass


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
    return out


def my_turn(ticket, path=LOCK, alive=pid_alive):
    live = tickets(path, alive)
    return bool(live) and os.path.normcase(live[0][0]) == os.path.normcase(ticket), live


def blocker():
    if _tasklist("cod25-cod.exe"):
        return "BO7 (cod25) running"
    if acts_running():
        return "acts.exe running"
    return None


def run(cmd, task, path=LOCK, poll=5, log=print):
    ticket = take_ticket(task, path)
    said = None
    try:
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
            time.sleep(poll)
        drop_ticket(ticket)      # holding the lock now: leave the queue so the next waiter is first
        ticket = None
        log("lock taken, running: " + " ".join(cmd))
        try:
            return subprocess.call(cmd)
        finally:
            release(path)
    finally:
        if ticket:
            drop_ticket(ticket)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--task", default="")
    r.add_argument("rest", nargs=argparse.REMAINDER)
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        info = read_lock(LOCK)
        q = [{"pid": i.get("pid"), "task": i.get("task"), "since": i.get("time")} for _p, i in tickets(LOCK, move=False)]
        print(json.dumps({"lock": LOCK, "held": info, "stale": is_stale(LOCK) if info else None, "blocker": blocker(),
                          "queue": q}))
        return 0
    rest = a.rest[1:] if a.rest[:1] == ["--"] else a.rest
    if not rest:
        ap.error("run needs -- <cmd>")
    return run(rest, a.task or " ".join(rest)[:80], LOCK)


if __name__ == "__main__":
    sys.exit(main())
