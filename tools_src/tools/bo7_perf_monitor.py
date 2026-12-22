"""Blackwing performance monitor: supported, read-only FPS / frame-time / RAM / VRAM measurement.

Works for live BO7 (process cod25-cod) and for the standalone Godot EXEs (zm_theater / zm_factory / zm_tomb).
It never sends input to the game, never injects, never touches game files. It only reads:
  * Windows process counters (working set, private bytes, CPU time)         - always available
  * Windows GPU performance counters (dedicated VRAM, 3D engine utilisation) - always available on WDDM 2+
  * PresentMon CSV (frame times -> avg FPS, 1% low, p99 frame time)          - only when PresentMon.exe is present
    (free, MIT, Intel; set BW_PRESENTMON or put it in tools/third_party/PresentMon/). PresentMon uses ETW, which
    needs an elevated prompt or membership of "Performance Log Users". Without it FPS is reported as UNAVAILABLE,
    never estimated.

CLI:
  py -3.12 tools/bo7_perf_monitor.py --process cod25-cod --seconds 60 --label stock
  py -3.12 tools/bo7_perf_monitor.py --process zm_theater --seconds 60 --label after
  py -3.12 tools/bo7_perf_monitor.py --compare <before summary.json> <after summary.json>
Output: D:\\zm_bo7_logs\\perf\\<ts>_<label>\\ samples.csv, presentmon.csv (if any), summary.json
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = Path(os.environ.get("BW_PERF_OUT", r"D:\zm_bo7_logs\perf"))
BO7_PROCESS = "cod25-cod"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------- pure maths (unit tested)
def summarize_frametimes(ms: list[float]) -> dict:
    """Frame times in milliseconds -> average, 1%/0.1% lows and spike statistics.

    Low values use the mean frametime of the slowest ceil(N*pct) frames, then
    invert to FPS. Ceil ensures short captures still include at least one frame.
    """
    ft = sorted(float(x) for x in ms if x and float(x) > 0)
    if not ft:
        return {"frames": 0, "fps_status": "UNAVAILABLE"}
    n = len(ft)
    worst_1pct = ft[-max(1, (n + 99) // 100):]
    worst_01pct = ft[-max(1, (n + 999) // 1000):]
    pct = lambda q: ft[min(n - 1, int(round(q * (n - 1))))]
    mean = sum(ft) / n
    return {"frames": n, "fps_status": "MEASURED", "avg_fps": round(1000.0 / mean, 2),
            "low_1pct_fps": round(1000.0 / (sum(worst_1pct) / len(worst_1pct)), 2),
            "low_0_1pct_fps": round(1000.0 / (sum(worst_01pct) / len(worst_01pct)), 2),
            "frametime_avg_ms": round(mean, 3), "frametime_p50_ms": round(pct(0.50), 3),
            "frametime_p10_ms": round(pct(0.10), 3), "frametime_p90_ms": round(pct(0.90), 3),   # 329: flat-cap check
            "frametime_p95_ms": round(pct(0.95), 3),                                              # PERF: owner priority #5
            "frametime_p99_ms": round(pct(0.99), 3), "frametime_max_ms": round(ft[-1], 3),
            "stutters_over_50ms": sum(1 for x in ft if x > 50.0)}


def summarize_samples(rows: list[dict]) -> dict:
    """Per-second resource samples -> peak / average / growth (memory growth = last minus first)."""
    out = {"samples": len(rows)}
    for key in ("working_set_mb", "private_mb", "vram_dedicated_mb", "gpu_3d_pct", "cpu_pct"):
        vals = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        if vals:
            out[key] = {"avg": round(sum(vals) / len(vals), 1), "max": round(max(vals), 1),
                        "growth": round(vals[-1] - vals[0], 1)}
    return out


def read_presentmon_csv(path: Path) -> list[float]:
    """Frame times (ms) from PresentMon 1.x (MsBetweenPresents) or 2.x (FrameTime / MsBetweenDisplayChange)."""
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        cols = reader.fieldnames or []
        col = next((c for c in ("FrameTime", "MsBetweenPresents", "msBetweenPresents") if c in cols), None)
        if not col:
            return []
        out = []
        for r in reader:
            try:
                out.append(float(r[col]))
            except (TypeError, ValueError):
                pass
        return out


def compare(before: dict, after: dict) -> dict:
    """Before/after deltas. Refuses to compare runs whose graphics settings differ (if both recorded them)."""
    res = {"before": before.get("label"), "after": after.get("label"), "comparable": True, "deltas": {}}
    gb, ga = before.get("graphics_settings"), after.get("graphics_settings")
    if gb and ga and gb != ga:
        res["comparable"] = False
        res["reason"] = "graphics settings differ between the two runs"
    fb, fa = before.get("frames") or {}, after.get("frames") or {}
    for k in ("avg_fps", "low_1pct_fps", "low_0_1pct_fps", "frametime_p99_ms", "stutters_over_50ms"):
        if k in fb and k in fa:
            res["deltas"][k] = round(fa[k] - fb[k], 3)
    rb, ra = before.get("resources") or {}, after.get("resources") or {}
    for k in ("working_set_mb", "vram_dedicated_mb", "gpu_3d_pct", "cpu_pct"):
        if k in rb and k in ra:
            res["deltas"][k + "_avg"] = round(ra[k]["avg"] - rb[k]["avg"], 1)
    return res


# ---------------------------------------------------------------- Windows sampling
def _ps(script: str, timeout: int = 20) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       text=True, timeout=timeout, creationflags=NO_WINDOW)
    return r.stdout.strip()


def find_pid(process: str) -> int | None:
    out = _ps("(Get-Process -Name '%s' -ErrorAction SilentlyContinue | Sort-Object WorkingSet64 -Descending | "
              "Select-Object -First 1).Id" % process.replace("'", ""))
    return int(out) if out.isdigit() else None


SAMPLE_PS = r"""
$p = Get-Process -Id %d -ErrorAction SilentlyContinue
if (-not $p) { '{"alive":false}'; exit }
$vram = $null; $gpu = $null
try { $vram = ((Get-Counter '\GPU Process Memory(pid_%d_*)\Dedicated Usage' -ErrorAction Stop).CounterSamples |
      Measure-Object CookedValue -Sum).Sum } catch {}
try { $gpu = ((Get-Counter '\GPU Engine(pid_%d_*engtype_3D)\Utilization Percentage' -ErrorAction Stop).CounterSamples |
      Measure-Object CookedValue -Sum).Sum } catch {}
$cpu = $null; try { $cpu = $p.TotalProcessorTime.TotalMilliseconds } catch {}
@{alive=$true; ws=$p.WorkingSet64; priv=$p.PrivateMemorySize64; vram=$vram; gpu=$gpu; cpu_ms=$cpu} | ConvertTo-Json -Compress
"""


import ctypes
from ctypes import wintypes

class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000   # granted even for an elevated game when we are not elevated
STILL_ACTIVE = 259


def _ctypes_memory(pid: int):
    """(alive, working_set, pagefile/private, cpu_ms) via GetProcessMemoryInfo + GetProcessTimes.
    Uses PROCESS_QUERY_LIMITED_INFORMATION: BO7 runs elevated, so QUERY_INFORMATION|VM_READ is refused and the old
    code reported a running game as exited (seen live 12-06 01:56). alive=None means 'cannot tell', never False."""
    k32 = ctypes.windll.kernel32
    try:
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            # ERROR_INVALID_PARAMETER (87) = no such process; anything else (access denied) = unknown
            return (False if k32.GetLastError() == 87 else None), None, None, None
        try:
            code = ctypes.c_ulong(0)
            alive = bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == STILL_ACTIVE
            ws = priv = cpu = None
            pmc = _PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            if ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                ws, priv = pmc.WorkingSetSize, pmc.PagefileUsage
            ft = [ctypes.c_ulonglong(0) for _ in range(4)]
            if k32.GetProcessTimes(h, *(ctypes.byref(x) for x in ft)):
                cpu = (ft[2].value + ft[3].value) / 10000.0            # kernel + user, 100 ns -> ms
            return alive, ws, priv, cpu
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None, None, None, None


GPU_PS = ("$v=$null;$g=$null;"
          r"try{$v=((Get-Counter '\GPU Process Memory(pid_%d_*)\Dedicated Usage' -ErrorAction Stop).CounterSamples"
          "|Measure-Object CookedValue -Sum).Sum}catch{};"
          r"try{$g=((Get-Counter '\GPU Engine(pid_%d_*engtype_3D)\Utilization Percentage' -ErrorAction Stop)"
          ".CounterSamples|Measure-Object CookedValue -Sum).Sum}catch{};"
          "@{vram=$v;gpu=$g}|ConvertTo-Json -Compress")


def sample(pid: int, gpu: bool = True) -> dict:
    alive, ws_bytes, priv_bytes, cpu_ms = _ctypes_memory(pid)
    vram = g3d = None
    if gpu and alive is not False:
        try:
            j = json.loads(_ps(GPU_PS % (pid, pid)) or "{}")
            vram, g3d = j.get("vram"), j.get("gpu")
        except Exception:
            pass
    mb = lambda v: round(v / 1048576.0, 1) if isinstance(v, (int, float)) else None
    return {"alive": alive, "working_set_mb": mb(ws_bytes), "private_mb": mb(priv_bytes),
            "vram_dedicated_mb": mb(vram), "gpu_3d_pct": round(g3d, 1) if isinstance(g3d, (int, float)) else None,
            "cpu_ms": cpu_ms}


def find_presentmon() -> str | None:
    cands = [os.environ.get("BW_PRESENTMON")]
    tp = HERE / "third_party" / "PresentMon"
    if tp.is_dir():
        cands += [str(p) for p in sorted(tp.glob("PresentMon*.exe"))]
    cands += [shutil.which("PresentMon"), shutil.which("PresentMon-2.3.0-x64")]
    return next((c for c in cands if c and Path(c).is_file()), None)


def presentmon_command(exe: str, pid: int, seconds: int, csv_path: Path, session: str | None = None) -> list[str]:
    """session: own ETW session name (bw_run_perf's watcher), so --stop_existing_session of the tester's perf step
    (default session "PresentMon") never stops it and the other way round"""
    return [exe, "--process_id", str(pid), "--output_file", str(csv_path), "--timed", str(seconds),
            "--terminate_after_timed", "--stop_existing_session", "--no_console_stats"] + \
        (["--session_name", session] if session else [])


def run(process: str, seconds: int, interval: float, label: str, out_root: Path = DEFAULT_OUT,
        graphics_settings: str | None = None, session: str | None = None) -> dict:
    pid = find_pid(process)
    if not pid:
        return {"ok": False, "error": "process %r is not running" % process}
    out = out_root / ("%s_%s" % (time.strftime("%Y%m%d_%H%M%S"), label))
    out.mkdir(parents=True, exist_ok=True)
    pm_exe, pm_proc, pm_csv = find_presentmon(), None, out / "presentmon.csv"
    if pm_exe:
        pm_proc = subprocess.Popen(presentmon_command(pm_exe, pid, seconds, pm_csv, session), stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    rows, t0, last_cpu = [], time.time(), None
    while time.time() - t0 < seconds:
        s = sample(pid)
        s["t"] = round(time.time() - t0, 2)
        if s.get("cpu_ms") is not None and last_cpu is not None:
            s["cpu_pct"] = round((s["cpu_ms"] - last_cpu[0]) / ((time.time() - last_cpu[1]) * 10.0 * (os.cpu_count() or 1)), 1)
        if s.get("cpu_ms") is not None:
            last_cpu = (s["cpu_ms"], time.time())
        rows.append(s)
        if s.get("alive") is False:
            break
        time.sleep(max(0.0, interval - 0.05))
    frames, pm_note = {"frames": 0, "fps_status": "UNAVAILABLE"}, None
    if pm_proc:
        try:
            _, err = pm_proc.communicate(timeout=30)
            pm_note = (err or b"").decode(errors="replace")[-400:] or None
        except subprocess.TimeoutExpired:
            pm_proc.kill()
            pm_note = "PresentMon did not stop"
        if pm_csv.is_file():
            frames = summarize_frametimes(read_presentmon_csv(pm_csv))
        if frames.get("fps_status") != "MEASURED":
            frames["reason"] = ("PresentMon produced no frames (ETW needs an elevated prompt or the Performance Log "
                                "Users group). " + (pm_note or "")).strip()
    else:
        frames["reason"] = "PresentMon.exe not found (set BW_PRESENTMON or tools/third_party/PresentMon/)"
    keys = ("t", "alive", "working_set_mb", "private_mb", "vram_dedicated_mb", "gpu_3d_pct", "cpu_pct")
    with open(out / "samples.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    summary = {"ok": True, "label": label, "process": process, "pid": pid, "seconds": seconds,
               "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)),
               "is_bo7": process.lower() == BO7_PROCESS, "graphics_settings": graphics_settings,
               "exited_during_run": any(r.get("alive") is False for r in rows),
               "frames": frames, "resources": summarize_samples(rows), "out_dir": str(out)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


def check() -> dict:
    """Report whether PresentMon exists and whether ETW can be started (elevated / Performance Log Users)."""
    pm = find_presentmon()
    elevated = False
    try:
        elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        elevated = False
    in_perf_log_users = False
    try:
        out = _ps("whoami /groups 2>$null | Select-String 'Performance Log Users'")
        in_perf_log_users = bool(out.strip())
    except Exception:
        in_perf_log_users = False
    return {"presentmon": pm, "presentmon_found": bool(pm),
            "elevated": elevated, "in_performance_log_users": in_perf_log_users,
            "etw_likely_ok": bool(elevated or in_perf_log_users),
            "note": "PresentMon uses ETW; needs an elevated prompt or Performance Log Users membership."}


def run_repeat(process, seconds, interval, label, n, out_root=DEFAULT_OUT, graphics_settings=None):
    runs = []
    for i in range(n):
        r = run(process, seconds, interval, "%s_run%d" % (label, i + 1), out_root, graphics_settings)
        runs.append(r)
    # mean ± stdev summary for avg_fps and peak working set
    import statistics
    fps_vals = [r["frames"].get("avg_fps") for r in runs if r.get("frames", {}).get("avg_fps") is not None]
    ws_vals = [r.get("resources", {}).get("working_set_mb", {}).get("max") for r in runs
               if r.get("resources", {}).get("working_set_mb", {}).get("max") is not None]
    summary = {"ok": True, "process": process, "label": label, "runs": n,
               "avg_fps": {"mean": round(statistics.mean(fps_vals), 2), "stdev": round(statistics.pstdev(fps_vals), 2)} if fps_vals else None,
               "peak_ws_mb": {"mean": round(statistics.mean(ws_vals), 1), "stdev": round(statistics.pstdev(ws_vals), 1)} if ws_vals else None,
               "run_dirs": [r.get("out_dir") for r in runs]}
    out = Path(out_root) / ("%s_repeat_%s" % (time.strftime("%Y%m%d_%H%M%S"), label))
    out.mkdir(parents=True, exist_ok=True)
    (out / "repeat_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, 
formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--process", default=BO7_PROCESS)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--label", default="run")
    ap.add_argument("--graphics", help="free text naming the graphics preset, so only like-for-like runs compare")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE_JSON", "AFTER_JSON"))
    ap.add_argument("--check", action="store_true", help="report PresentMon availability and ETW permission status")
    ap.add_argument("--repeat", type=int, default=0, metavar="N", help="run N timed runs and write a mean±stdev summary")
    a = ap.parse_args(argv)
    if a.check:
        print(json.dumps(check(), indent=1))
        return 0
    if a.compare:
        res = compare(*(json.loads(Path(p).read_text(encoding="utf-8")) for p in a.compare))
    elif a.repeat and a.repeat > 0:
        res = run_repeat(a.process, a.seconds, a.interval, a.label, a.repeat, Path(a.out), a.graphics)
    else:
        res = run(a.process, a.seconds, a.interval, a.label, Path(a.out), a.graphics)
    print(json.dumps(res, indent=1))
    return 0 if res.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
