#!/usr/bin/env python3
"""bw_build_runner.py — the ONE way heavy build work is executed.

Background: a scan found 48 compiler/linker invocation sites in live tooling, of which 44 were
unguarded. Maintaining 44 separate safety implementations is how that happened. This module is the
single runner every site should call instead of `subprocess.run([acts, ...])`.

It composes what already exists rather than reimplementing it:
  * Gaming Mode      -> tools/bw_build_guard.py (fail-closed; state file + absolute marker)
  * FIFO + stale lock -> tools/bw_acts_lock.py (`subprocess_run`: arrival-order queue, dead-waiter
                         cleanup, refuses to run while the game or another acts.exe is up)
  * authorization    -> the linker's own fail-closed gate, reached through custom_ff_core
  * resource limits  -> free commit checked before a heavy run starts

Nothing here weakens a check it wraps. If a component is missing, the run FAILS CLOSED for that
component — a build must never proceed because a safety module could not be imported.

Usage
-----
    from bw_build_runner import run
    r = run(["acts.exe", "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", out, src],
            cwd=acts_dir, timeout=120, task="compile own_maps")

    run(..., authorize="linker")      # also require the linker execution authorization
    run(..., min_commit_gb=8)         # override the resource floor for this call

CLI (for shell scripts):
    py -3.12 tools\\bw_build_runner.py --task "compile" -- acts.exe -t gscc ...

Exit codes: the child's own exit code, or 3 when a guard refused the run.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

REFUSED = 3
DEFAULT_MIN_COMMIT_GB = 6.0          # a heavy build needs this much free commit to be worth starting
LINKER_NAMES = ("bo7-linker", "bo7-linker.exe")


class BuildRefused(RuntimeError):
    """A guard refused the run before anything executed. Never raised after the child has started."""


def _free_commit_gb() -> float | None:
    try:
        import ctypes
        from ctypes import Structure, byref, c_ulong, c_ulonglong, sizeof

        class _MEM(Structure):
            _fields_ = [("dwLength", c_ulong), ("dwMemoryLoad", c_ulong),
                        ("ullTotalPhys", c_ulonglong), ("ullAvailPhys", c_ulonglong),
                        ("ullTotalPageFile", c_ulonglong), ("ullAvailPageFile", c_ulonglong),
                        ("ullTotalVirtual", c_ulonglong), ("ullAvailVirtual", c_ulonglong),
                        ("ullAvailExtendedVirtual", c_ulonglong)]
        m = _MEM()
        m.dwLength = sizeof(m)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(byref(m)):
            return None
        return round(m.ullAvailPageFile / 2 ** 30, 1)
    except Exception:
        return None


def cpu_load_pct() -> float | None:
    """System CPU load, 0-100. Read via WMI; None if it cannot be read (never guessed)."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage "
                              "-Average).Average"],
                             capture_output=True, text=True, timeout=15).stdout.strip()
        return round(float(out), 1) if out else None
    except Exception:
        return None


def disk_free_gb(path=None) -> float | None:
    """Free space on the volume that will receive build output."""
    import shutil
    try:
        target = str(path or os.getcwd())
        while target and not os.path.exists(target):
            target = os.path.dirname(target)
        return round(shutil.disk_usage(target).free / 2 ** 30, 1)
    except Exception:
        return None


def resources(cwd=None) -> dict:
    """Everything the scheduler needs, in one read. Any field may be None (unknown, not zero)."""
    return {"free_commit_gb": _free_commit_gb(), "cpu_pct": cpu_load_pct(),
            "disk_free_gb": disk_free_gb(cwd)}


def is_linker(cmd) -> bool:
    try:
        return os.path.basename(str(cmd[0])).lower() in ("bo7-linker", "bo7-linker.exe")
    except Exception:
        return False


def decide(cmd, *, gaming_active: bool, authorized: bool, free_commit_gb: float | None,
           min_commit_gb: float, disk_free_gb: float | None = None, min_disk_gb: float = 0.0,
           cpu_pct: float | None = None, max_cpu_pct: float | None = None) -> tuple[bool, str]:
    """The whole pre-execution policy in one pure function. -> (allow, reason).

    Unknown values (None) never block: an unreadable counter is not evidence of starvation. Gaming
    Mode is the only check that is absolute.
    """
    if gaming_active:
        return False, "Gaming Mode is active"
    if is_linker(cmd) and not authorized:
        return False, "linker execution is not authorized"
    if free_commit_gb is not None and free_commit_gb < min_commit_gb:
        return False, f"free commit {free_commit_gb} GB is below the {min_commit_gb:g} GB build floor"
    if disk_free_gb is not None and min_disk_gb and disk_free_gb < min_disk_gb:
        return False, f"disk free {disk_free_gb} GB is below the {min_disk_gb:g} GB build floor"
    if cpu_pct is not None and max_cpu_pct is not None and cpu_pct > max_cpu_pct:
        return False, f"CPU {cpu_pct}% is above the {max_cpu_pct:g}% build ceiling"
    return True, "ok"


def wait_for_resources(cmd, *, authorize=None, min_commit_gb=DEFAULT_MIN_COMMIT_GB,
                       min_disk_gb: float = 0.0, max_cpu_pct: float | None = None,
                       wait_s: float = 600.0, poll_s: float = 10.0, cwd=None, log=None) -> tuple[bool, str]:
    """Block until the machine can take a build, or the wait runs out. -> (allow, reason).

    Unlike `run()`, this treats an active Gaming Mode as something to WAIT for rather than fail on:
    a queued build should resume when the player finishes, not be thrown away. Everything else is
    re-checked each poll so the decision is always current.
    """
    import time as _t
    deadline = _t.time() + max(0.0, wait_s)
    while True:
        r = resources(cwd)
        gaming = _gaming_active()
        allow, why = decide(cmd, gaming_active=False, authorized=_authorized(cmd, authorize),
                            free_commit_gb=r["free_commit_gb"], min_commit_gb=min_commit_gb,
                            disk_free_gb=r["disk_free_gb"], min_disk_gb=min_disk_gb,
                            cpu_pct=r["cpu_pct"], max_cpu_pct=max_cpu_pct)
        if gaming:
            allow, why = False, "Gaming Mode is active (waiting for the session to end)"
        if allow:
            return True, "ok"
        if _t.time() >= deadline:
            return False, why
        if log:
            log(f"waiting: {why}")
        _t.sleep(poll_s)


def _gaming_active() -> bool:
    """Fail closed: an unusable guard raises rather than returning False."""
    from bw_build_guard import is_active    # no try/except on purpose
    return is_active()


def _authorized(cmd, authorize) -> bool:
    if authorize not in ("linker", True):
        return True
    if not is_linker(cmd):
        return True
    import custom_ff_core as C                  # no try/except: no linker path may skip its gate
    C._require_linker_authorization(str(cmd[0]))   # raises when not authorized
    return True


def run(cmd, *, cwd=None, env=None, timeout=None, task="", capture=False,
        authorize=None, min_commit_gb: float = DEFAULT_MIN_COMMIT_GB, lock_wait: int | None = None,
        check: bool = False, wait_for_resources_s: float = 0.0, min_disk_gb: float = 0.0,
        max_cpu_pct: float | None = None, **kw) -> subprocess.CompletedProcess:
    """Execute a heavy build command through every guard.

    Arguments, environment, working directory, output capture and timeout are passed through to the
    child unchanged. The FIFO lock is held for the whole run and released on exit, timeout or crash.
    """
    cmd = [str(c) for c in cmd]
    if wait_for_resources_s:
        ok_wait, why_wait = wait_for_resources(cmd, authorize=authorize, min_commit_gb=min_commit_gb,
                                               min_disk_gb=min_disk_gb, max_cpu_pct=max_cpu_pct,
                                               wait_s=wait_for_resources_s, cwd=cwd)
        if not ok_wait:
            raise BuildRefused(f"{why_wait}: {os.path.basename(cmd[0]) if cmd else 'command'}")
    allow, why = decide(cmd, gaming_active=_gaming_active(),
                        authorized=_authorized(cmd, authorize),
                        free_commit_gb=_free_commit_gb(), min_commit_gb=min_commit_gb)
    if not allow:
        raise BuildRefused(f"{why}: {os.path.basename(cmd[0]) if cmd else 'command'}")

    def recheck():
        """Run again with the lock held, immediately before the child is created.

        The pre-check above can be minutes stale: a run that waited its turn in the FIFO queue may
        see Gaming Mode start (or its authorization change) while it waited. This is the check that
        actually decides, because it happens after the wait and before spawn.
        """
        allow2, why2 = decide(cmd, gaming_active=_gaming_active(),
                              authorized=_authorized(cmd, authorize),
                              free_commit_gb=_free_commit_gb(), min_commit_gb=min_commit_gb)
        if not allow2:
            raise BuildRefused(f"{why2} (re-checked after the FIFO wait): "
                               f"{os.path.basename(cmd[0]) if cmd else 'command'}")

    import bw_acts_lock as L                    # fail closed if the lock module is missing
    run_kw = {}
    if capture:
        run_kw.update(capture_output=True, text=True)
    if timeout is not None:
        run_kw["timeout"] = timeout
    run_kw.update(kw)
    # The lock module waits its turn, re-validates via pre_spawn with the lock held, then runs the
    # child; it releases in a finally block. Linkers force the lock: is_acts() does not match
    # bo7-linker.exe, so without force_lock two linker builds could run concurrently.
    return L.subprocess_run(cmd, task=task or "build", lock_wait=lock_wait, cwd=cwd, env=env,
                            force_lock=is_linker(cmd), pre_spawn=recheck, **run_kw)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    task, authorize, timeout = "build", None, None
    if "--" not in argv:
        print(__doc__.split("Usage")[1][:400], file=sys.stderr)
        return 2
    head, cmd = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    it = iter(head)
    for a in it:
        if a == "--task":
            task = next(it, task)
        elif a == "--authorize":
            authorize = next(it, None)
        elif a == "--timeout":
            timeout = float(next(it, "0") or 0) or None
    try:
        r = run(cmd, task=task, authorize=authorize, timeout=timeout)
        return r.returncode if hasattr(r, "returncode") else 0
    except BuildRefused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    raise SystemExit(main())
