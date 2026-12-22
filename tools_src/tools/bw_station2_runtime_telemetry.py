"""Opt-in, read-only process telemetry for a private test session.

Uses the existing performance monitor's Windows counters. It never starts the
game, sends inputs, reads game memory, or asserts in-game state. The operator
must identify the session as private; the OS counters cannot verify that.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
import datetime as dt
import json
import math
import os
from pathlib import Path
import time
import urllib.error
import urllib.request
import uuid

from bo7_perf_monitor import DEFAULT_OUT, find_pid, sample, summarize_frametimes

SOURCE = Path(os.environ.get("STATION2_SOURCE_DIR") or
              r"F:\bw_s2_new\pkg\blackwing-blocker-command-center")
OUTPUT = Path(os.environ.get("STATION_DATA_DIR") or os.environ.get("BLACKWING_STATE_DIR") or
              SOURCE / ".runtime" / "station2") / "runtime-telemetry-observed.json"
ORIGIN = "https://blackwing-station-2.ai.studio"
OBSERVER_ID = str(uuid.uuid4())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def private_window(value, now=None):
    """Require an explicit, short-lived operator declaration for background observation."""
    try:
        end = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        now = now or dt.datetime.now(dt.timezone.utc)
        return end.tzinfo is not None and 0 < (end - now).total_seconds() <= 12 * 3600
    except (AttributeError, ValueError, TypeError):
        return False


@contextmanager
def observer_lock():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT.parent / "runtime-observer.lock", "a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def cpu_percent(window, pid, cpu_ms, now, logical_cpus=None):
    """Average process CPU as a percentage of total logical CPU capacity."""
    previous = window.get("sample")
    if pid is None or not isinstance(cpu_ms, (int, float)):
        window.clear()
        return None
    window["sample"] = (pid, cpu_ms, now)
    if not previous or previous[0] != pid or cpu_ms < previous[1] or now <= previous[2]:
        return None
    value = (cpu_ms - previous[1]) / ((now - previous[2]) * 10 * max(1, logical_cpus or os.cpu_count() or 1))
    return round(value, 1) if 0 <= value <= 100 else None


def observe(gpu=False, pid_lookup=find_pid, sampler=sample, cpu_window=None):
    pid = pid_lookup("cod25-cod")
    counters = sampler(pid, gpu=gpu) if pid else {}
    running = counters.get("alive") is True
    cpu_pct = cpu_percent(cpu_window, pid if running else None, counters.get("cpu_ms"),
                          time.monotonic()) if cpu_window is not None else None
    return {
        "schema": "blackwing.runtime-telemetry/1",
        "observedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "observerId": OBSERVER_ID,
        "source": "windows_process_counters",
        "privacy": "operator_declared_private",
        "process": "running" if running else "not_observed",
        "workingSetMb": counters.get("working_set_mb") if running else None,
        "privateMb": counters.get("private_mb") if running else None,
        "vramMb": counters.get("vram_dedicated_mb") if running else None,
        "gpu3dPct": counters.get("gpu_3d_pct") if running else None,
        "cpuMs": counters.get("cpu_ms") if running else None,
        "cpuPct": cpu_pct,
    }


def read_observation():
    """Read the shared observer snapshot for the desktop performance panel."""
    try:
        if OUTPUT.stat().st_size > 16384:
            return None
        record = json.loads(OUTPUT.read_text(encoding="utf-8"))
        if record.get("schema") != "blackwing.runtime-telemetry/1":
            return None
        at = dt.datetime.fromisoformat(record["observedAt"].replace("Z", "+00:00"))
        age = (dt.datetime.now(dt.timezone.utc) - at).total_seconds()
        return record, 0 <= age < 300
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read_frame_capture(root=DEFAULT_OUT):
    """Recompute the newest eligible archived BO7 capture from its CSV.

    This is a historical artifact. It cannot establish the current session.
    """
    root = Path(root)
    try:
        candidates = sorted(root.glob("*/summary.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:50]
    except OSError:
        return None
    for summary in candidates:
        try:
            if summary.stat().st_size > 65536 or summary.is_symlink():
                continue
            data = json.loads(summary.read_text(encoding="utf-8"))
            pid = data.get("pid")
            if (data.get("is_bo7") is not True or data.get("process", "").lower() != "cod25-cod"
                    or type(pid) is not int or pid <= 0 or data.get("exited_during_run")
                    or (data.get("frames") or {}).get("fps_status") != "MEASURED"):
                continue
            source = summary.parent / "presentmon.csv"
            if source.is_symlink() or not source.is_file() or source.stat().st_size > 16 * 1024 * 1024:
                continue
            groups = {}
            with source.open(encoding="utf-8-sig", newline="") as f:
                for index, row in enumerate(csv.DictReader(f)):
                    if index >= 250000:
                        break
                    if row.get("ProcessID") != str(pid) or row.get("Application", "").lower() != "cod25-cod.exe":
                        continue
                    try:
                        ms = float(row.get("MsBetweenPresents", ""))
                    except (ValueError, TypeError):
                        continue
                    if math.isfinite(ms) and 0 < ms <= 10000:
                        groups.setdefault(row.get("SwapChainAddress", ""), []).append(ms)
            if not groups:
                continue
            frames = summarize_frametimes(max(groups.values(), key=len))
            if frames.get("frames", 0) < 2:
                continue
            stamp = dt.datetime.fromtimestamp(source.stat().st_mtime, dt.timezone.utc)
            if stamp > dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=30):
                continue
            return {"source": "presentmon_csv", "capturedAt": stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                    "frames": frames["frames"], "avgFps": frames["avg_fps"], "p99FrameMs": frames["frametime_p99_ms"]}
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return None


def publish(record):
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temp = OUTPUT.with_name(OUTPUT.name + "." + str(os.getpid()) + ".tmp")
    temp.write_text(json.dumps(record, allow_nan=False), encoding="utf-8")
    os.replace(temp, OUTPUT)
    token = os.environ.get("STATION_RUNTIME_INGEST_TOKEN", "").strip()
    if len(token) < 32:
        return "not_configured"
    request = urllib.request.Request(ORIGIN + "/api/runtime/ingest",
        data=json.dumps(record, allow_nan=False).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
            receipt = json.loads(response.read(4096))
        return "received" if receipt.get("ok") is True and isinstance(receipt.get("receivedAt"), str) else "retry_pending"
    except (OSError, ValueError, urllib.error.URLError):
        return "retry_pending"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-session", action="store_true",
                        help="Confirm this observer is for an authorized private test")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--gpu", action="store_true", help="Also sample Windows GPU counters")
    parser.add_argument("--include-last-capture", action="store_true",
                        help="Include the latest archived PresentMon capture confirmed to be from a private test")
    args = parser.parse_args()
    if not args.private_session:
        parser.error("An authorized private-session declaration is required")
    cpu_window = {}
    capture, last_capture_check = None, None
    with observer_lock() as acquired:
        if not acquired:
            raise SystemExit("Another runtime observer is active")
        while True:
            if args.include_last_capture and (last_capture_check is None or time.monotonic() - last_capture_check >= 120):
                capture = read_frame_capture()
                last_capture_check = time.monotonic()
            record = observe(args.gpu, cpu_window=cpu_window)
            if capture:
                record["frameCapture"] = capture
            print(json.dumps({"process": record["process"], "delivery": publish(record)}), flush=True)
            if not args.watch:
                break
            time.sleep(30)


if __name__ == "__main__":
    main()
