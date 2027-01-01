"""Shared Windows packaging checks for Studio Health, the EXE builders and release tools.

Inspection is read-only. Only a real job enters the existing compiler queue and reserves
space. The pause watcher is attached to our own child, never to the launching desktop.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

if __package__:
    from . import bw_acts_lock as queue, bw_disk_inspector as disk, bw_resource_guard as limits
    from . import bw_storage_guard as storage, bw_test_scheduler as scheduler, storage_manager
else:
    import bw_acts_lock as queue
    import bw_disk_inspector as disk
    import bw_resource_guard as limits
    import bw_storage_guard as storage
    import bw_test_scheduler as scheduler
    import storage_manager

DEFERRED = 75
OUTPUT_GIB = 1.0  # Same output and work estimates as the registry builder.


class Deferred(RuntimeError):
    """Work could not safely proceed. The user can retry without replacing an EXE."""


def session_hold():
    """A failed probe must never turn into a clear-to-start result."""
    try:
        mode = scheduler.gaming_mode()
        running = scheduler.game_processes_running()
    except (ImportError, OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return "Cannot check the game or Gaming Mode."
    if mode is True:
        return "Gaming Mode is active."
    if running is True:
        return "BO7 or its launcher is open."
    if mode is not False or running is not False:
        return "Game or Gaming Mode status is unknown."
    return ""


def require_idle():
    reason = session_hold()
    if reason:
        raise Deferred(reason)


def volume_checks(output, work):
    """Combine estimates on a shared volume, including when a path goes through a junction."""
    targets = {}
    checks = []
    for path, role, estimate in ((work, "scratch", storage_manager.SPACE_MINIMUMS["build_gb"]),
                                 (output, "output", OUTPUT_GIB)):
        try:
            drive, _ = disk.volume_for(path)
        except (OSError, RuntimeError, ValueError, OverflowError) as exc:
            # Keep the other readings visible, but never reserve a partially verified plan.
            checks.append(dict(drive=Path(path).drive or "Unknown", target=str(path), roles=[role],
                               ok=False, reason=f"Cannot check {path}. {exc}"))
            continue
        row = targets.setdefault(drive, dict(target=str(path), roles=[], estimate=0))
        row["roles"].append(role)
        row["estimate"] += estimate
    # Respect the machine-wide resource floors as well as space at the actual destinations.
    floors = {"C:": limits.MIN_C_GB, "F:": limits.MIN_F_GB} if os.name == "nt" else {}
    for drive in floors:
        if drive == "C:" or os.path.isdir(drive + "\\"):
            targets.setdefault(drive, dict(target=drive + "\\", roles=["reserve"], estimate=0))
    for drive, target in targets.items():
        try:
            check = disk.check_space(target["target"], min_free_gb=floors.get(drive, 0),
                                     reserve_gb=target["estimate"])
        except (OSError, RuntimeError, ValueError, OverflowError) as exc:
            check = dict(drive=drive, ok=False, reason=f"Cannot verify disk space or reservations. {exc}")
        check.update(target=target["target"], roles=target["roles"])
        if check["drive"] != drive:
            check = dict(drive=drive, target=target["target"], roles=target["roles"],
                         ok=False, reason="Volume changed or could not be verified.")
        checks.append(check)
    return checks


def _problems(checks):
    return [f"{r['drive']} {', '.join(r['roles'])} - {r['reason']}" for r in checks if not r["ok"]]


def preflight(output, work=None, *, check_slot=True):
    """Read the live state without creating output, queue tickets, reservations or GPU work."""
    reasons = []
    resources = {}
    if os.environ.get("BW_EXE_BUILDS") == "0":
        reasons.append("EXE builds are switched off (BW_EXE_BUILDS=0).")
    hold = session_hold()
    if hold:
        reasons.append(hold)
    work = work or storage_manager.effective_build_root()
    checks = []
    try:
        checks = volume_checks(output, work)
        reasons.extend(_problems(checks))
    except (OSError, RuntimeError, ValueError, OverflowError) as exc:
        reasons.append(f"Cannot verify disk space or reservations. {exc}")
    try:
        import psutil
        if __package__:
            from . import bw_job_guard
        else:
            import bw_job_guard
        if not callable(bw_job_guard.watch):
            raise RuntimeError("Build watcher is unavailable")
        memory = psutil.virtual_memory()
        resources.update(available_ram_gib=round(memory.available / 2**30, 2), ram_used_percent=memory.percent)
        if memory.available < scheduler.MIN_FREE_RAM_MB_HEAVY * 1024**2 or memory.percent > limits.MAX_RAM_PCT:
            reasons.append(f"Low RAM. {memory.available / 2**30:.2f} GiB available, {memory.percent:g}% used.")
        cpu = psutil.cpu_percent(interval=.2)
        resources["cpu_percent"] = cpu
        if cpu > scheduler.MAX_CPU_PCT_HEAVY:
            reasons.append(f"CPU is {cpu:g}% busy. Wait until usage is at most {scheduler.MAX_CPU_PCT_HEAVY:g}%.")
        if check_slot:
            occupied = os.path.exists(queue.LOCK) and not queue.is_stale(queue.LOCK)
            waiting = len(queue.tickets(queue.LOCK, move=False))
            compiling = queue.acts_running()
            resources.update(slot_busy=occupied, queue_length=waiting, compiler_running=compiling)
            if occupied or compiling:
                reasons.append(f"A build is active. {waiting} waiting in the shared queue.")
            elif waiting:
                reasons.append(f"Shared build queue has {waiting} waiting.")
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError, subprocess.SubprocessError) as exc:
        reasons.append(f"Build monitor or queue unavailable. {exc}")
    readings = ""
    if "cpu_percent" in resources:
        readings = (f"CPU {resources['cpu_percent']:g}% busy    "
                    f"RAM {resources['available_ram_gib']:.2f} GiB available")
    return dict(ok=not reasons, reasons=reasons, volumes=checks, output=str(output), work=str(work),
                resources=resources, resource_summary=readings)


def describe(report):
    """Short, readable result for CLI and desktop. A clear check is not a reservation."""
    reasons = report["reasons"]
    lines = ["EXE builds on hold" if reasons else "EXE checks clear"]
    if report.get("resource_summary"):
        lines.append("  " + report["resource_summary"])
    lines.extend(f"  {reason}" for reason in reasons)
    if reasons:
        lines.append("You can still list tools and preview builds. Run the check again before packaging.")
    else:
        lines.append("The builder will check again before it starts.")
    return "\n".join(lines)


@contextlib.contextmanager
def job(output, work, name):
    """Hold the shared queue through validation and promotion. Never wait behind a game."""
    try:
        with queue.build_slot("EXE " + name, wait=0):
            report = preflight(output, work, check_slot=False)
            if not report["ok"]:
                raise Deferred(describe(report))
            def inspect_volumes():
                # Re-read availability under the shared ledger lock before promising any space.
                return volume_checks(output, work)
            with storage.hold_checked_volumes(inspect_volumes) as checks:
                if not checks or _problems(checks):
                    raise Deferred(" / ".join(_problems(checks)) or "No verified build volume.")
                require_idle()
                yield
    except queue.ActsLockBusy as exc:
        raise Deferred("Another build is running or queued.") from exc


def run(cmd, *, cwd=None, env=None, capture_output=True, text=True, timeout=None, creationflags=0):
    """Run our own child under job(). Files avoid deadlocking a noisy child on full pipes."""
    import psutil
    if __package__:
        from . import bw_job_guard
    else:
        import bw_job_guard
    def capture(stack):
        if not capture_output:
            return None
        return stack.enter_context(tempfile.TemporaryFile(dir=(env or {}).get("TEMP") or cwd))

    def tail(log):
        if log is None:
            return None
        log.seek(max(0, log.seek(0, os.SEEK_END) - 16384))
        data = log.read()
        return data.decode(errors="replace") if text else data

    started = time.monotonic()
    paused_at = None

    def hold():
        nonlocal started, paused_at
        now = time.monotonic()
        reason = session_hold()
        if reason:
            if paused_at is None:
                paused_at = now
        elif paused_at is not None:
            # The watcher also waits for a quiet period before it releases our job.
            started += now - paused_at + bw_job_guard.QUIET
            paused_at = None
        elif timeout is not None and now - started >= timeout:
            raise subprocess.TimeoutExpired(cmd, timeout)
        return reason

    with contextlib.ExitStack() as stack:
        stdout, stderr = capture(stack), capture(stack)
        require_idle()
        child = psutil.Popen(cmd, cwd=cwd, env=env, stdout=stdout, stderr=stderr, creationflags=creationflags)
        try:
            try:
                born = child.create_time()
            except psutil.NoSuchProcess:
                pass  # Finished before the first check.
            else:
                queue.note_child(child.pid, queue.LOCK)
                bw_job_guard.watch(child.pid, born=born, game=hold)
            code = child.wait()
        except BaseException:
            # Only this child belongs to us. Never signal the parent GUI or the game.
            with contextlib.suppress(psutil.NoSuchProcess, ProcessLookupError):
                child.kill()
            child.wait()
            raise
        return subprocess.CompletedProcess(cmd, code, tail(stdout), tail(stderr))


def station():
    """The existing build_exe.bat entry point. Keep the portable builder's recipe intact."""
    root = Path(__file__).resolve().parents[1]
    if not (root / "tools" / "build_station.py").is_file():
        print("Station packaging requires the full Blackwing workbench.")
        return DEFERRED
    work = storage_manager.effective_build_root()
    report = preflight(root, work)
    if not report["ok"]:
        print(describe(report))
        return DEFERRED
    try:
        with job(root, work, "Blackwing Station"):
            os.makedirs(work, exist_ok=True)
            env = dict(os.environ, TEMP=work, TMP=work, TMPDIR=work)
            return run([sys.executable, "-B", str(root / "tools" / "build_station.py")],
                       cwd=root, env=env, capture_output=False).returncode
    except Deferred as exc:
        print("Station build on hold.", exc)
        return DEFERRED


if __name__ == "__main__":
    if sys.argv[1:] != ["station"]:
        raise SystemExit("Use build_exe.bat or build_all_exes.py --check.")
    raise SystemExit(station())
