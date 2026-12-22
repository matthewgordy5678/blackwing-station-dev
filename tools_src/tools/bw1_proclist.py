#!/usr/bin/env python3
"""Names of the running processes, read fast and without starting another program.

The Blackwing-1 GPU tools must know whether BO7 (a cod25 process) is running. They used to ask
`tasklist`, which starts a new process and takes more than 30 seconds when every core is busy
(measured on 2026-12-20: four timeouts in a row during a data build). A check that cannot be
read counts as "BO7 may be running", so a busy CPU blocked the training queue and would have
ended a running job.

This module asks Windows directly (the Toolhelp process snapshot in kernel32). The answer comes
in a few milliseconds and does not depend on the CPU load. `tasklist` stays as the second way,
used only when the snapshot cannot be read.

    import bw1_proclist
    names = bw1_proclist.names()      # ['system', 'python.exe', ...] lower case, or None

None means: the list could not be read by either way. Callers treat None as "cannot tell" and
stay on the safe side. A list is returned only when it is complete: the snapshot must end with
"no more entries" and must contain this very process.

    python -B bw1_proclist.py         # prints the source, the count, the time and whether BO7 is seen

1.1 adds the choice of cores (see "core choice" below): Windows 11 keeps a process without a
visible window on the four efficiency cores of this PC, where a low-priority job can starve.

    bw1_proclist.fast()                       # this process may use the fast cores
    bw1_proclist.fast_tree(pid, done)         # a job and everything it started
    bw1_proclist.fast_while_bo7_closed()      # fast cores only while BO7 is not running
    python -B bw1_proclist.py show|fast|windows <pid> [<pid> ...] [--tree]

Standard library only. The process list part reads and changes nothing; the core choice changes
one property of the named processes, which ends with them.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time

VERSION = "bw1_proclist 1.1"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SNAPPROCESS = 0x00000002
_NO_MORE_FILES = 18
_MAX_PATH = 260
last_source = ""          # 'snapshot', 'tasklist' or '' after the last names() call


class _ENTRY(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32),
                ("th32ProcessID", ctypes.c_uint32), ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", ctypes.c_uint32), ("cntThreads", ctypes.c_uint32),
                ("th32ParentProcessID", ctypes.c_uint32), ("pcPriClassBase", ctypes.c_int32),
                ("dwFlags", ctypes.c_uint32), ("szExeFile", ctypes.c_wchar * _MAX_PATH)]


def snapshot():
    """[(pid, name), ...] from the Toolhelp snapshot, or None when it cannot be read completely."""
    full = snapshot_full()
    return None if full is None else [(pid, name) for pid, _, name in full]


def snapshot_full():
    """[(pid, parent pid, name), ...], or None when the snapshot cannot be read completely."""
    if os.name != "nt":
        return None
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        k.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        for fn in (k.Process32FirstW, k.Process32NextW):
            fn.restype = ctypes.c_int
            fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ENTRY)]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = k.CreateToolhelp32Snapshot(_SNAPPROCESS, 0)
        if handle is None or handle == ctypes.c_void_p(-1).value:
            return None
        try:
            entry = _ENTRY()
            entry.dwSize = ctypes.sizeof(_ENTRY)
            found = []
            ok = k.Process32FirstW(handle, ctypes.byref(entry))
            while ok:
                found.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID), entry.szExeFile))
                ok = k.Process32NextW(handle, ctypes.byref(entry))
            ended_clean = ctypes.get_last_error() == _NO_MORE_FILES
        finally:
            k.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - any failure means this way cannot tell
        return None
    if not ended_clean or not any(pid == os.getpid() for pid, _, _ in found):
        return None             # cut short, or it does not even contain this process: not trusted
    return found


def tasklist_names(timeout=30.0):
    """Lower-case names from `tasklist`, or None when it fails or takes longer than timeout."""
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                           timeout=timeout, creationflags=NO_WINDOW)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    out = [line.split('","')[0].strip('"').lower() for line in r.stdout.splitlines() if line.strip()]
    return out or None


def names(tasklist_timeout=30.0):
    """Lower-case names of the running processes, or None when the list cannot be read."""
    global last_source
    snap = snapshot()
    if snap is not None:
        last_source = "snapshot"
        return [name.lower() for _, name in snap]
    slow = tasklist_names(tasklist_timeout)
    last_source = "tasklist" if slow is not None else ""
    return slow


def bo7_state(tasklist_timeout=30.0):
    """'running', 'clear', or 'unknown' when the process list cannot be read."""
    got = names(tasklist_timeout)
    if got is None:
        return "unknown"
    return "running" if any("cod25" in n for n in got) else "clear"


# ------------------------------------------------------------------ core choice (1.1)
# Measured on this PC (i7-12700F: 8 fast cores = processors 0-15, 4 efficiency cores = 16-19) on
# 2026-12-20: Windows 11 runs a process that has no visible window on the efficiency cores only.
# Everything an agent starts in the background is such a process. A 3-second busy loop did
#       0.1 M steps at below-normal priority (0.00 s of CPU: starved by other work on those 4 cores)
#      37   M steps at normal priority (shares the 4 efficiency cores)
#     153   M steps after the one call below (fast cores)
# and a training job that the queue had started used 0.5 s of CPU in nine minutes.
# The call is the documented opt-out of "power throttling" for ONE process (SetProcessInformation,
# ProcessPowerThrottling). It is a property of that process like its priority; it is not a system
# setting, it is not inherited by child processes, and it ends with the process.
#
# Rule for Blackwing: BO7 comes first. Use fast() only in work that stops when BO7 starts (the GPU
# guard, the queue's jobs), or use fast_while_bo7_closed(), which gives the fast cores back to
# Windows' own choice as soon as a cod25 process is seen.
_SET_INFORMATION = 0x0200
_QUERY_LIMITED = 0x1000
_POWER_THROTTLING = 4                 # PROCESS_INFORMATION_CLASS.ProcessPowerThrottling
_EXECUTION_SPEED = 0x1


class _THROTTLE(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    for fn in (k.SetProcessInformation, k.GetProcessInformation):
        fn.restype = ctypes.c_int
        fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    k.GetProcessTimes.restype = ctypes.c_int
    k.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_uint64)] * 4
    return k


def throttling(pid=None):
    """'fast' (opted out), 'eco' (throttled on purpose), 'windows' (left to Windows), or None."""
    if os.name != "nt":
        return None
    try:
        k = _kernel()
        handle = k.GetCurrentProcess() if pid is None else k.OpenProcess(_QUERY_LIMITED, 0, int(pid))
        if not handle:
            return None
        try:
            s = _THROTTLE(1, 0, 0)
            if not k.GetProcessInformation(handle, _POWER_THROTTLING, ctypes.byref(s), ctypes.sizeof(s)):
                return None
        finally:
            if pid is not None:
                k.CloseHandle(handle)
    except Exception:  # noqa: BLE001
        return None
    if not s.ControlMask & _EXECUTION_SPEED:
        return "windows"
    return "eco" if s.StateMask & _EXECUTION_SPEED else "fast"


def _set_throttling(pid, control):
    if os.name != "nt":
        return False
    try:
        k = _kernel()
        handle = k.GetCurrentProcess() if pid is None else k.OpenProcess(_SET_INFORMATION, 0, int(pid))
        if not handle:
            return False
        try:
            s = _THROTTLE(1, control, 0)
            return bool(k.SetProcessInformation(handle, _POWER_THROTTLING, ctypes.byref(s), ctypes.sizeof(s)))
        finally:
            if pid is not None:
                k.CloseHandle(handle)
    except Exception:  # noqa: BLE001
        return False


def fast(pid=None):
    """Let this process (or the process pid) use the fast cores. True when Windows accepted it."""
    return _set_throttling(pid, _EXECUTION_SPEED)


def windows_choice(pid=None):
    """Give the choice of cores back to Windows (the state every process starts in)."""
    return _set_throttling(pid, 0)


def _created(k, pid):
    handle = k.OpenProcess(_QUERY_LIMITED, 0, int(pid))
    if not handle:
        return None
    try:
        t = [ctypes.c_uint64() for _ in range(4)]
        if not k.GetProcessTimes(handle, *[ctypes.byref(x) for x in t]):
            return None
        return t[0].value
    finally:
        k.CloseHandle(handle)


def tree(root_pid, full=None):
    """The pids of root_pid and of every process started by it, directly or not; [] when unknown.

    Windows reuses process ids, so a process only counts as a child when it was created after
    its parent; a process whose times cannot be read is left out."""
    full = snapshot_full() if full is None else full
    if os.name != "nt" or full is None:
        return []
    try:
        k = _kernel()
        root_pid = int(root_pid)
        born = {root_pid: _created(k, root_pid)}
        if born[root_pid] is None or not any(pid == root_pid for pid, _, _ in full):
            return []
        kids = {}
        for pid, ppid, _ in full:
            kids.setdefault(ppid, []).append(pid)
        out, todo = [root_pid], [root_pid]
        while todo:
            parent = todo.pop()
            for pid in kids.get(parent, ()):
                if pid in born or pid == 0:
                    continue
                when = _created(k, pid)
                if when is None or when < born[parent]:
                    continue
                born[pid] = when
                out.append(pid)
                todo.append(pid)
        return out
    except Exception:  # noqa: BLE001
        return []


def fast_tree(root_pid, done=None):
    """fast() for root_pid and everything it started. Returns the pids newly switched.

    done is a set the caller keeps between calls, so a watch loop touches each process once
    (a venv's python.exe starts the real interpreter as a child a moment later, and worker
    processes come later still)."""
    done = set() if done is None else done
    changed = []
    for pid in tree(root_pid):
        if pid in done:
            continue
        if fast(pid):
            done.add(pid)
            changed.append(pid)
    return changed


def fast_while_bo7_closed(poll=15.0, state_fn=None, sleep_fn=None, rounds=None):
    """Background thread for work that does NOT stop by itself when BO7 starts (a data build):
    fast cores while no cod25 process exists, Windows' own choice while BO7 runs or the process
    list cannot be read. Returns the thread; the state is applied once before it returns."""
    import threading
    state_fn = state_fn or bo7_state
    sleep_fn = sleep_fn or time.sleep

    def apply():
        if state_fn() == "clear":
            fast()
        else:
            windows_choice()

    apply()

    def loop():
        n = 0
        while rounds is None or n < rounds:
            sleep_fn(poll)
            apply()
            n += 1

    t = threading.Thread(target=loop, name="bo7-cores", daemon=True)
    t.start()
    return t


def keep_fast(root_pid, poll=2.0, state_fn=None, sleep_fn=None, out=print, rounds=None):
    """Stay next to a process that is already running (a queue runner started before 1.1) and
    keep it and everything it starts on the fast cores while BO7 is closed. Ends when that
    process is gone. While BO7 runs or the process list cannot be read, every process switched
    so far goes back to Windows' own choice. Returns the number of processes it switched."""
    state_fn = state_fn or bo7_state
    sleep_fn = sleep_fn or time.sleep
    root_pid = int(root_pid)
    try:
        born = _created(_kernel(), root_pid)
    except Exception:  # noqa: BLE001
        born = None
    if born is None:
        out("pid %d cannot be read: nothing to do" % root_pid)
        return 0
    done, total, last, n = set(), 0, None, 0
    while rounds is None or n < rounds:
        n += 1
        try:
            same = _created(_kernel(), root_pid) == born
        except Exception:  # noqa: BLE001
            same = False
        if not same:
            out("pid %d is gone: done (%d processes switched in all)" % (root_pid, total))
            return total
        state = state_fn()
        if state != last:
            out("BO7 state: %s" % state)
            last = state
        if state == "clear":
            for pid in fast_tree(root_pid, done):
                total += 1
                out("fast cores for pid %d" % pid)
        elif done:
            for pid in sorted(done):
                windows_choice(pid)
            out("BO7 is running or the process list cannot be read: %d processes back to Windows' choice" % len(done))
            done.clear()
        sleep_fn(poll)
    return total


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "keep-fast":
        # python -B bw1_proclist.py keep-fast <pid> [--poll seconds]
        rest = argv[1:]
        poll = 2.0
        if "--poll" in rest:
            i = rest.index("--poll")
            poll = float(rest[i + 1])
            rest = rest[:i] + rest[i + 2:]
        if len(rest) != 1:
            print("usage: bw1_proclist.py keep-fast <pid> [--poll seconds]")
            return 2

        def say(msg):
            print("[%s] %s" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg), flush=True)

        say("%s keep-fast for pid %s, poll %.1f s" % (VERSION, rest[0], poll))
        fast()
        keep_fast(int(rest[0]), poll, out=say)
        return 0
    if argv and argv[0] in ("fast", "windows", "show"):
        # python -B bw1_proclist.py fast|windows|show <pid> [<pid> ...] [--tree]
        with_tree = "--tree" in argv
        pids = [int(x) for x in argv[1:] if x != "--tree"]
        if not pids:
            print("usage: bw1_proclist.py fast|windows|show <pid> [<pid> ...] [--tree]")
            return 2
        full = snapshot_full()
        name_of = {pid: name for pid, _, name in (full or [])}
        rc = 0
        for root in pids:
            for pid in (tree(root, full) if with_tree else [root]) or [root]:
                before = throttling(pid)
                ok = True if argv[0] == "show" else (fast(pid) if argv[0] == "fast" else windows_choice(pid))
                print("pid %-6d %-22s %s%s" % (pid, name_of.get(pid, "?"), before,
                                                "" if argv[0] == "show" else " -> %s" % throttling(pid)))
                if not ok or before is None:
                    rc = 1
        return rc
    t0 = time.perf_counter()
    got = names()
    dt = time.perf_counter() - t0
    if got is None:
        print("%s: the process list cannot be read (%.3f s)" % (VERSION, dt))
        return 1
    print("%s: %d processes by %s in %.3f s; BO7 (cod25) %s; this process's cores: %s" % (
        VERSION, len(got), last_source, dt, "RUNNING" if any("cod25" in n for n in got) else "not running",
        throttling()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
