r"""Resource-aware test scheduler (Claude 4, 2026-12-06).

    py -3.12 tools\bw_test_scheduler.py --status                 print the resource snapshot + policy verdict (no tests run)
    py -3.12 tools\bw_test_scheduler.py --dry-run                show which tests would run now / be deferred
    py -3.12 -B tools\bw_test_scheduler.py --only test_bw_test_scheduler [--only test_other] [--resume]

Why: BO7 (cod25-cod.exe) was running while the whole suite ran; "bad allocation", "Unable to allocate 384 MiB" and
a 2.6 fps result were resource failures, not code defects. This runner
  * detects BO7 and samples RAM, CPU, GPU/VRAM and disk before every test,
  * DEFERS heavy tests while BO7 runs or resources are short, and never runs two heavy tests at once,
  * runs explicitly named unittest, pytest and script modules in separate interpreters,
  * classifies each failure as DEFECT (confirmed code problem) or RESOURCE (memory/timeout under pressure) and
    re-queues RESOURCE failures to retry when resources are free (they are never reported as code defects),
  * persists state to data\research\claude4_scheduler_state.json so --resume continues instead of restarting.
Review each named test for offline safety first. Process isolation prevents shared imports, not filesystem access.
Status and previews neither import tests nor save results. A full discovery run can affect installed files.
"""
from __future__ import annotations

import argparse
import ast
import ctypes
import glob
import hashlib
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
def game_processes_running(*extra_names: str) -> bool | None:
    """None means the process list was unavailable. Do not start heavy jobs on an unknown result."""
    names = {"cod25-cod.exe", "cod25.exe", "bo7.exe", "kronoslauncher.exe", *extra_names}
    try:
        if __package__:
            from .bw_proc_snapshot import process_names
        else:
            from bw_proc_snapshot import process_names
        processes = process_names()
        if processes:
            return not names.isdisjoint(processes)
    except (ImportError, OSError):
        pass
    try:
        import csv
        result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                                errors="replace", timeout=15, creationflags=NO_WINDOW)
        if result.returncode == 0:
            images = {row[0].lower() for row in csv.reader(result.stdout.splitlines()) if len(row) >= 2}
            if images:
                return not names.isdisjoint(images)
    except (OSError, subprocess.TimeoutExpired, csv.Error):
        pass
    return None


def bo7_running() -> bool:
    return game_processes_running() is not False


def gaming_mode() -> bool | None:
    try:
        if __package__:
            from . import bw_build_guard
        else:
            import bw_build_guard
        return bw_build_guard.is_active()
    except (ImportError, RuntimeError, OSError):
        return None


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
            out[l] = shutil.disk_usage(l + ":\\").free / 1073741824
        except OSError:
            pass
    return out


def snapshot(fast: bool = False) -> dict:
    free, total = ram_mb()
    g = None if fast else gpu()
    return {"time": time.strftime("%H:%M:%S"), "bo7_running": game_processes_running(), "gaming_mode": gaming_mode(),
            "ram_free_mb": free, "ram_total_mb": total,
            "cpu_pct": cpu_pct(0.2 if fast else 0.4), "gpu": g, "disk_free_gb": disk_gb()}


# ------------------------------------------------------------------ policy
def verdict(snap: dict, heavy: bool, heavy_running: bool = False) -> tuple:
    """(allowed, reason). Pure function of the snapshot so it is testable."""
    if heavy and heavy_running:
        return False, "another heavy test/build is running (one expensive job at a time)"
    if heavy and (snap.get("bo7_running") is None or snap.get("gaming_mode", False) is None):
        return False, "BO7 or Gaming Mode status unknown: heavy tests deferred"
    if heavy and snap.get("gaming_mode"):
        return False, "Gaming Mode is active: heavy tests deferred"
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
    txt = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        nodes = ast.parse(txt, filename=str(path)).body
    except SyntaxError:
        return "script"  # surface the interpreter's own diagnostic
    if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
           for n in nodes) or any(isinstance(n, ast.ClassDef) and n.name.startswith("Test") and not n.bases
                                  for n in nodes):
        return "pytest"
    return "unittest" if re.search(r"unittest\.TestCase|\(TestCase\)|from unittest import .*TestCase", txt) else "script"


def command_for(path: Path, style=None) -> list:
    style = style or style_of(path)
    python = [sys.executable, "-B"]
    if style == "unittest":
        return python + ["-m", "unittest", "tools.tests." + path.stem]
    if style == "pytest":
        return python + ["-m", "pytest", "-p", "no:cacheprovider", "-q", str(path)]
    return python + [str(path)]


def known_seconds() -> dict:
    try:
        return {Path(r["f"]).name: r["sec"] for r in json.loads(BASELINE.read_text(encoding="utf-8"))["results"]}
    except (OSError, ValueError, KeyError):
        return {}


def is_heavy(path: Path, secs: dict) -> bool:
    return secs.get(path.name, 0) >= HEAVY_SECONDS or bool(HEAVY_NAME.search(path.stem))


def discover(only: str = "") -> list:
    return [Path(p) for p in sorted(glob.glob(str(HERE / "tests" / "test_*.py"))) if only in Path(p).name]


def selected_tests(only, dry=False):
    """Resolve the entire request before starting anything. Never execute a substring match."""
    names = [only] if isinstance(only, str) else list(only or [])
    if not names or names == [""]:
        if dry:
            return discover("")
        raise ValueError("Name a reviewed test with --only test_name. Use --dry-run for the inventory.")
    available = {p.name: p for p in discover("")}
    selected = {}
    for selector in names:
        name = selector.strip().removeprefix("tools.tests.").removesuffix(".py")
        if name + ".py" in available:
            selected[name] = available[name + ".py"]
        elif dry and name:
            hits = [p for p in available.values() if name in p.name]
            if not hits:
                raise ValueError("No test matches %r" % selector)
            selected.update((p.stem, p) for p in hits)
        else:
            raise ValueError("Expected an exact test module for --only %r. Preview matches with --dry-run." % selector)
    return list(selected.values())


# ------------------------------------------------------------------ run
def load_state() -> dict:
    try:
        state = json.loads(STATE.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {"results": {}}
    if not isinstance(state, dict) or not isinstance(state.get("results"), dict):
        raise ValueError("Unrecognized scheduler history. Preserve it for recovery before running tests.")
    return state


def save_state(st: dict) -> None:
    # A focused run must not erase other modules' resume history.
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if __package__:
        from . import edit_lock
    else:
        import edit_lock
    with edit_lock.lock(STATE, "test_scheduler_%s" % os.getpid(), ttl=30, wait=5):
        merged = load_state()
        merged["results"].update(st["results"])
        merged["deferred"] = st.get("deferred", {})
        merged["summary"] = summarize(merged)
        tmp = STATE.with_suffix(".%s.tmp" % os.getpid())
        tmp.write_text(json.dumps(merged, indent=1), encoding="utf-8")
        os.replace(tmp, STATE)


def result_status(style, rc, out, timed_out, pressure):
    if style == "pytest" and rc == 5:
        return "NO_TESTS"
    if rc != 0:
        return classify_failure(out, timed_out, pressure)
    if style == "unittest":
        ran = re.search(r"(?m)^Ran (\d+) tests? in ", out)
        if not ran or int(ran[1]) == 0:
            return "NO_TESTS"
        skipped = re.search(r"(?m)^OK \(skipped=(\d+)\)", out)
        if skipped and skipped[1] == ran[1]:
            return "SKIPPED"
    if style == "pytest" and re.search(r"\d+ (skipped|xfailed)\b", out) and not re.search(r"\d+ passed\b", out):
        return "SKIPPED"
    return "PASS"


def run_one(path: Path, timeout: int, snap_before: dict) -> dict:
    t = time.monotonic()
    style = style_of(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    timed_out, out, rc = False, "", 0
    try:
        r = subprocess.run(command_for(path, style), cwd=str(PROJECT), capture_output=True, text=True, errors="replace",
                           timeout=timeout, creationflags=NO_WINDOW)
        rc, out = r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        timed_out, rc = True, -9
        out = "".join(x if isinstance(x, str) else x.decode("utf-8", "replace") for x in (e.stdout, e.stderr) if x)
    after = snapshot(fast=True)
    pressure = after["bo7_running"] is not False or snap_before["bo7_running"] is not False or after["ram_free_mb"] < MIN_FREE_RAM_MB_HEAVY
    status = result_status(style, rc, out, timed_out, pressure)
    return {"status": status, "rc": rc, "sec": round(time.monotonic() - t, 1), "style": style,
            "module_sha256": digest, "pressure_during_run": pressure,
            "tail": out[-600:] if status != "PASS" else "", "at": time.strftime("%H:%M:%S")}


def schedule(only="", max_seconds=0, resume=False, dry=False, timeout=300, poll=20) -> dict:
    paths = selected_tests(only, dry)
    if max_seconds < 0 or timeout <= 0:
        raise ValueError("The time budget must be non-negative and the test timeout positive.")
    previous = load_state()["results"] if resume else {}
    st = {"results": {p.name: previous[p.name] for p in paths if p.name in previous}}
    secs = known_seconds()
    queue = []
    for p in paths:
        old = st["results"].get(p.name, {})
        if old.get("status") == "PASS" and old.get("module_sha256") == hashlib.sha256(p.read_bytes()).hexdigest():
            continue
        queue.append(p)
        if old.get("status") == "PASS":
            del st["results"][p.name]
    queue.sort(key=lambda p: is_heavy(p, secs))              # light first, heavy last
    deferred_log, tried = {}, {n for n, r in st["results"].items() if r.get("status") == "RESOURCE"}
    deadline = time.monotonic() + max_seconds if max_seconds else None
    wrote = False
    while queue:
        if deadline is not None and time.monotonic() >= deadline:
            break
        snap = snapshot()
        ran_any = False
        for p in list(queue):
            if deadline is not None and time.monotonic() >= deadline:
                break
            heavy = is_heavy(p, secs)
            ok, why = verdict(snap, heavy)
            if not ok:
                deferred_log[p.name] = why
                if dry:
                    print("DEFER %s (%s)" % (p.name, why))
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
            wrote = True
            print("%-8s %6.1fs %s%s" % (res["status"], res["sec"], p.name,
                                       "  (resource pressure; will retry when free)" if again else ""))
            if again:
                tried.add(p.name)
                queue.append(p)                                 # resume it later when eligible
            ran_any = True
            if queue:
                snap = snapshot(fast=not is_heavy(queue[0], secs))
        if dry:
            break
        if queue and not ran_any:
            print("deferring %d test(s): %s" % (len(queue), "; ".join(sorted(set(deferred_log.get(p.name, "?") for p in queue)))), flush=True)
            wait = poll if deadline is None else min(poll, max(0, deadline - time.monotonic()))
            if wait:
                time.sleep(wait)
    st["deferred"] = {p.name: deferred_log.get(p.name, "time budget reached") for p in queue}
    st["summary"] = summarize(st)
    if wrote:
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
    ap.add_argument("--only", action="append", help="Exact module, repeat for more. Substrings only with --dry-run.")
    ap.add_argument("--max-seconds", type=int, default=0, help="Stop scheduling new modules after this many seconds")
    ap.add_argument("--timeout", type=int, default=300)
    a = ap.parse_args(argv)
    if a.status:
        s = snapshot()
        print(json.dumps(s, indent=1))
        for heavy in (False, True):
            print("heavy" if heavy else "light", "->", verdict(s, heavy))
        return 0
    try:
        st = schedule(a.only, a.max_seconds, a.resume, a.dry_run, a.timeout)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
    if not a.dry_run:
        print(json.dumps({**st["summary"], "deferred": st["deferred"]}, indent=1))
        if st["summary"]["defects"]:
            return 1
        if st["deferred"] or "RESOURCE" in st["summary"]["counts"]:
            return 75
        if set(st["summary"]["counts"]) != {"PASS"}:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
