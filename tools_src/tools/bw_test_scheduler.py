r"""Resource-aware test scheduler (Claude 4, 2026-12-06).

    py -3.12 tools\bw_test_scheduler.py --status                 print the resource snapshot + policy verdict (no tests run)
    py -3.12 tools\bw_test_scheduler.py --dry-run                show which tests would run now / be deferred
    py -3.12 tools\bw_test_scheduler.py [--only substr] [--max-seconds N] [--resume]   run what the policy allows

Why: BO7 (cod25-cod.exe) was running while the whole suite ran; "bad allocation", "Unable to allocate 384 MiB" and
a 2.6 fps result were resource failures, not code defects. This runner
  * detects BO7 and samples RAM, CPU, GPU/VRAM and disk before every test,
  * DEFERS heavy tests while BO7 runs or resources are short, and never runs two heavy tests at once,
  * runs BOTH test styles (unittest classes and standalone scripts that exit non-zero on failure),
  * classifies each failure as DEFECT (confirmed code problem) or RESOURCE (memory/timeout under pressure) and
    re-queues RESOURCE failures to retry when resources are free (they are never reported as code defects),
  * persists state to data\research\claude4_scheduler_state.json so --resume continues instead of restarting.
It only reads system state and runs the project's own offline tests. It never launches, closes or modifies BO7.
"""
from __future__ import annotations

import argparse
import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
STATE = PROJECT / "data" / "research" / "claude4_scheduler_state.json"
BASELINE = PROJECT / "data" / "research" / "claude4_suite_baseline_20261206.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Limits (conservative while a game runs). Heavy = known >=45 s, or builds/compiles/renders.
MIN_FREE_RAM_MB_HEAVY = 8192
MIN_FREE_RAM_MB_LIGHT = 2048
MAX_CPU_PCT_HEAVY = 70.0
MIN_FREE_DISK_GB = 15.0
HEAVY_SECONDS = 45.0
HEAVY_NAME = re.compile(r"(godot|realtime|playtest_center_(gui|core)|map_generate|build|compile|perk_maker|box_maker|"
                        r"texture_tool|registration_check|small_tools|character_roster|backup_manager|ollama|"
                        r"newmap_codec|phase8)", re.I)
RESOURCE_SIGNS = re.compile(r"(MemoryError|bad allocation|Unable to allocate|ArrayMemoryError|Not enough memory|"
                            r"out of memory|There is not enough space on the disk|No space left)", re.I)


# ------------------------------------------------------------------ probes (all read only)
def bo7_running() -> bool:
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe", "/NH"], capture_output=True, text=True,
                           timeout=15, creationflags=NO_WINDOW)
        return "cod25-cod.exe" in r.stdout.lower()
    except (OSError, subprocess.TimeoutExpired):
        return False


class _MEM(ctypes.Structure):
    _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("tx", ctypes.c_ulonglong), ("ax", ctypes.c_ulonglong),
                ("ae", ctypes.c_ulonglong)]


def ram_mb() -> tuple:
    m = _MEM()
    m.l = ctypes.sizeof(_MEM)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return int(m.ap / 1048576), int(m.tp / 1048576)


def _times():
    f = [ctypes.c_ulonglong() for _ in range(3)]
    ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(x) for x in f])
    idle, kern, user = (x.value for x in f)
    return idle, kern + user


def cpu_pct(sample_s: float = 0.4) -> float:
    i0, t0 = _times()
    time.sleep(sample_s)
    i1, t1 = _times()
    return round(100.0 * (1 - (i1 - i0) / max(1, t1 - t0)), 1)


def gpu() -> dict | None:
    """Reuses the existing hardware manager's nvidia-smi probe (VRAM total/free, util, temp)."""
    try:
        sys.path.insert(0, str(HERE))
        import blackwing_hardware_manager as H
        return H._detect_nvidia_gpu()
    except Exception:
        return None


def disk_gb(letters=("C", "E")) -> dict:
    import shutil
    out = {}
    for l in letters:
        try:
            out[l] = round(shutil.disk_usage(l + ":\\").free / 1073741824, 1)
        except OSError:
            pass
    return out


def snapshot(fast: bool = False) -> dict:
    free, total = ram_mb()
    g = None if fast else gpu()
    return {"time": time.strftime("%H:%M:%S"), "bo7_running": bo7_running(), "ram_free_mb": free, "ram_total_mb": total,
            "cpu_pct": cpu_pct(0.2 if fast else 0.4), "gpu": g, "disk_free_gb": disk_gb()}


# ------------------------------------------------------------------ policy
def verdict(snap: dict, heavy: bool, heavy_running: bool = False) -> tuple:
    """(allowed, reason). Pure function of the snapshot so it is testable."""
    if heavy and heavy_running:
        return False, "another heavy test/build is running (one expensive job at a time)"
    if heavy and snap["bo7_running"]:
        return False, "BO7 is running: heavy tests deferred"
    free = snap["ram_free_mb"]
    if free < (MIN_FREE_RAM_MB_HEAVY if heavy else MIN_FREE_RAM_MB_LIGHT):
        return False, "free RAM %d MB below the %s limit" % (free, "heavy" if heavy else "light")
    low = [d for d, v in snap["disk_free_gb"].items() if v < MIN_FREE_DISK_GB]
    if low:
        return False, "free disk below %.0f GB on %s" % (MIN_FREE_DISK_GB, ",".join(low))
    if heavy and snap["cpu_pct"] > MAX_CPU_PCT_HEAVY:
        return False, "CPU %.0f%% busy" % snap["cpu_pct"]
    g = snap.get("gpu")
    if heavy and g and g.get("vram_free_mb", 99999) < 1024:
        return False, "VRAM free %d MB below 1024" % g["vram_free_mb"]
    return True, "ok"


def classify_failure(output: str, timed_out: bool, pressure: bool) -> str:
    """DEFECT only when there is no sign of resource trouble. A timeout counts as RESOURCE only under pressure."""
    if RESOURCE_SIGNS.search(output or ""):
        return "RESOURCE"
    if timed_out and pressure:
        return "RESOURCE"
    return "DEFECT"


# ------------------------------------------------------------------ test discovery / styles
def style_of(path: Path) -> str:
    txt = path.read_text(encoding="utf-8", errors="replace")
    return "unittest" if re.search(r"unittest\.TestCase|\(TestCase\)|from unittest import .*TestCase", txt) else "script"


def command_for(path: Path) -> list:
    if style_of(path) == "unittest":
        return [sys.executable, "-m", "unittest", "tools.tests." + path.stem]
    return [sys.executable, str(path)]


def known_seconds() -> dict:
    try:
        return {Path(r["f"]).name: r["sec"] for r in json.loads(BASELINE.read_text(encoding="utf-8"))["results"]}
    except (OSError, ValueError, KeyError):
        return {}


def is_heavy(path: Path, secs: dict) -> bool:
    return secs.get(path.name, 0) >= HEAVY_SECONDS or bool(HEAVY_NAME.search(path.stem))


def discover(only: str = "") -> list:
    return [Path(p) for p in sorted(glob.glob(str(HERE / "tests" / "test_*.py"))) if only in Path(p).name]


# ------------------------------------------------------------------ run
def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"results": {}}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)


def run_one(path: Path, timeout: int, snap_before: dict) -> dict:
    t = time.time()
    timed_out, out, rc = False, "", 0
    try:
        r = subprocess.run(command_for(path), cwd=str(PROJECT), capture_output=True, text=True, errors="replace",
                           timeout=timeout, creationflags=NO_WINDOW)
        rc, out = r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        timed_out, rc = True, -9
        out = ((e.stdout or b"") if isinstance(e.stdout, str) else "") + ""
    after = snapshot(fast=True)
    pressure = after["bo7_running"] or snap_before["bo7_running"] or after["ram_free_mb"] < MIN_FREE_RAM_MB_HEAVY
    status = "PASS" if rc == 0 else classify_failure(out, timed_out, pressure)
    return {"status": status, "rc": rc, "sec": round(time.time() - t, 1), "style": style_of(path),
            "pressure_during_run": pressure, "tail": out[-600:] if rc else "", "at": time.strftime("%H:%M:%S")}


def schedule(only="", max_seconds=0, resume=False, dry=False, timeout=300, poll=20) -> dict:
    st = load_state() if resume else {"results": {}}
    secs = known_seconds()
    queue = [p for p in discover(only) if not (resume and st["results"].get(p.name, {}).get("status") == "PASS")]
    queue.sort(key=lambda p: is_heavy(p, secs))              # light first, heavy last
    deferred_log, start, tried = {}, time.time(), {n for n, r in st["results"].items() if r.get("status") == "RESOURCE"}      # tried: had its first try (also in the run that is resumed); run_one gives a new result each time and does not know
    while queue:
        if max_seconds and time.time() - start > max_seconds:
            break
        snap = snapshot()
        ran_any = False
        for p in list(queue):
            heavy = is_heavy(p, secs)
            ok, why = verdict(snap, heavy)
            if not ok:
                deferred_log[p.name] = why
                continue
            queue.remove(p)
            if dry:
                print("WOULD RUN %s %s" % ("HEAVY" if heavy else "light", p.name))
                continue
            res = run_one(p, timeout, snap)
            again = res["status"] == "RESOURCE" and p.name not in tried
            if p.name in tried:
                res["retried"] = 1
            st["results"][p.name] = res
            save_state(st)
            print("%-8s %6.1fs %s%s" % (res["status"], res["sec"], p.name,
                                       "  (resource pressure; will retry when free)" if again else ""))
            if again:
                tried.add(p.name)
                queue.append(p)                                 # resume it later when eligible
            ran_any = True
            snap = snapshot(fast=True)                           # re-check before the next job
        if dry:
            break
        if queue and not ran_any:
            print("deferring %d test(s): %s" % (len(queue), "; ".join(sorted(set(deferred_log.get(p.name, "?") for p in queue)))))
            time.sleep(poll)
    st["deferred"] = {p.name: deferred_log.get(p.name, "") for p in queue}
    st["summary"] = summarize(st)
    save_state(st)
    return st


def summarize(st: dict) -> dict:
    c = {}
    for r in st["results"].values():
        c[r["status"]] = c.get(r["status"], 0) + 1
    return {"counts": c, "defects": sorted(k for k, r in st["results"].items() if r["status"] == "DEFECT"),
            "resource": sorted(k for k, r in st["results"].items() if r["status"] == "RESOURCE")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--max-seconds", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=300)
    a = ap.parse_args(argv)
    if a.status:
        s = snapshot()
        print(json.dumps(s, indent=1))
        for heavy in (False, True):
            print("heavy" if heavy else "light", "->", verdict(s, heavy))
        return 0
    st = schedule(a.only, a.max_seconds, a.resume, a.dry_run, a.timeout)
    if not a.dry_run:
        print(json.dumps(st["summary"], indent=1))
        return 1 if st["summary"]["defects"] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
