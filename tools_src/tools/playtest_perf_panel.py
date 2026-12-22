"""Performance panel for Blackwing Playtest Center: wraps tools/bo7_perf_monitor.py (Kilo owns the monitor).

- lists past runs (D:\\zm_bo7_logs\\perf\\*\\summary.json), newest first
- measures BO7 (cod25-cod) or a standalone game process for N seconds in a worker thread
- shows PresentMon / ETW status BEFORE a run; FPS is only shown as MEASURED when PresentMon produced frames,
  otherwise the FPS columns read "n/a (no PresentMon)" - RAM / VRAM / GPU% are still real
- compares two runs with the monitor's own compare() (refuses different graphics presets)
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import bo7_perf_monitor as PM
import bw_station2_runtime_telemetry as runtime


def list_runs(root: Path | None = None, limit: int = 200) -> list[dict]:
    root = Path(root or PM.DEFAULT_OUT)
    out = []
    if not root.is_dir():
        return out
    for d in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True)[:limit]:
        f = d / "summary.json"
        if not f.is_file():
            f = d / "repeat_summary.json"
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        j.setdefault("out_dir", str(d))
        j["_file"] = str(f)
        out.append(j)
    return out


def _fps(frames: dict) -> str:
    if (frames or {}).get("fps_status") == "MEASURED":
        low01 = frames.get("low_0_1pct_fps")
        return "%.1f avg / %.1f 1%% / %s 0.1%% / p99 %.1f ms" % (
            frames["avg_fps"], frames["low_1pct_fps"], "%.1f" % low01 if low01 is not None else "n/a",
            frames["frametime_p99_ms"])
    return "FPS n/a (%s)" % ((frames or {}).get("reason") or "no PresentMon")[:60]


def run_row(j: dict) -> str:
    res = j.get("resources") or {}
    ws, vram = res.get("working_set_mb") or {}, res.get("vram_dedicated_mb") or {}
    return "%s  %-14s %-10s  %s  RAM %s MB (+%s)  VRAM %s MB" % (
        str(j.get("started") or "")[5:16], str(j.get("label") or "")[:14], str(j.get("process") or "")[:10],
        _fps(j.get("frames") or {}), ws.get("avg", "?"), ws.get("growth", "?"), vram.get("avg", "?"))


def status_text(chk: dict | None = None) -> str:
    try:
        chk = chk if chk is not None else PM.check()
    except Exception as exc:          # noqa: BLE001
        return "Monitor check failed: %s" % exc
    if chk.get("presentmon_found") and chk.get("etw_likely_ok"):
        return "PresentMon ready (%s): FPS, 1%%/0.1%% lows and frame times will be measured." % chk.get("presentmon")
    if chk.get("presentmon_found"):
        return ("PresentMon found but this program is not elevated / not in Performance Log Users: FPS capture will "
                "likely fail. RAM, VRAM, GPU%, CPU% are measured.")
    return ("PresentMon not installed (needs owner approval): FPS / 1% and 0.1% lows / frame times are NOT measured. "
            "RAM, VRAM, GPU%, CPU% are measured.")


def observation_text(observation):
    if not observation:
        return "Process telemetry: no private-session observation received."
    record, fresh = observation
    stamp = str(record.get("observedAt") or "unknown")
    capture = record.get("frameCapture")
    suffix = ""
    if isinstance(capture, dict) and type(capture.get("avgFps")) in (int, float) and type(capture.get("p99FrameMs")) in (int, float):
        suffix = " · archived PresentMon %.1f FPS / p99 %.1f ms (%s)" % (
            capture["avgFps"], capture["p99FrameMs"], capture.get("capturedAt", "unknown"))
    if not fresh:
        return "Process telemetry: stale · last observed " + stamp + suffix
    if record.get("process") != "running":
        return "Process telemetry: process not observed · " + stamp + suffix
    def number(key, unit):
        value = record.get(key)
        return f"{value:.1f} {unit}" if type(value) in (int, float) and 0 <= value <= 1e9 else "unavailable"
    text = ("Process telemetry · RAM %s · private %s · VRAM %s · GPU 3D %s · CPU %s · %s" %
            (number("workingSetMb", "MB"), number("privateMb", "MB"), number("vramMb", "MB"),
             number("gpu3dPct", "%"), number("cpuPct", "%"), stamp))
    return text + suffix


def process_for_model(model: dict | None) -> str:
    """Process name to measure for a gallery model: the standalone's exported EXE stem, else BO7."""
    exe = (model or {}).get("exported_exe") or ((model or {}).get("standalone") or {}).get("exported_exe")
    return Path(exe).stem if exe else PM.BO7_PROCESS


def measure_async(process: str, seconds: int, label: str, done, graphics: str | None = None, runner=None):
    """Run the monitor in a thread; done(summary) is called from that thread (marshal to Tk yourself)."""
    runner = runner or PM.run

    def work():
        try:
            res = runner(process, seconds, 1.0, label, PM.DEFAULT_OUT, graphics)
        except Exception as exc:      # noqa: BLE001
            res = {"ok": False, "error": str(exc)}
        done(res)
    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


def open_panel(parent, th: dict, model: dict | None = None, say=lambda s: None):
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    dlg = tk.Toplevel(parent)
    dlg.title("Performance")
    dlg.configure(bg=th["bg"])
    dlg.geometry("980x520")
    status = tk.Label(dlg, text=status_text(), bg=th["bg"], fg=th["fg"], anchor="w", justify="left",
                      wraplength=940, font=("Segoe UI", 9))
    status.pack(fill="x", padx=14, pady=(12, 4))
    live = tk.Label(dlg, bg=th["bg"], fg=th["fg"], anchor="w", justify="left",
                    wraplength=940, font=("Segoe UI", 9))
    live.pack(fill="x", padx=14, pady=(0, 4))
    def refresh_observation():
        try:
            if not dlg.winfo_exists():
                return
            live.configure(text=observation_text(runtime.read_observation()))
            dlg.after(15000, refresh_observation)
        except tk.TclError:
            pass
    refresh_observation()
    lb = tk.Listbox(dlg, bg=th["log_bg"], fg=th["fg"], font=("Consolas", 9), selectmode="extended",
                    relief="flat", activestyle="none")
    lb.pack(fill="both", expand=True, padx=14, pady=4)
    runs: list = []

    def reload():
        runs[:] = list_runs()
        lb.delete(0, "end")
        for j in runs:
            lb.insert("end", run_row(j))

    def measure(process):
        secs = simpledialog.askinteger("Performance", "Seconds to measure %s:" % process, parent=dlg,
                                       initialvalue=60, minvalue=5, maxvalue=1800)
        if not secs:
            return
        label = simpledialog.askstring("Performance", "Label (e.g. stock / blackwing / after_fix):", parent=dlg,
                                       initialvalue="run") or "run"
        graphics = simpledialog.askstring("Performance", "Graphics preset (same text = comparable runs):",
                                          parent=dlg, initialvalue="default") or None
        status.configure(text="Measuring %s for %d s ... (keep playing; nothing is clicked)" % (process, secs))

        def done(res):
            def ui():
                if not res.get("ok"):
                    status.configure(text="Measurement failed: %s" % (res.get("error") or res))
                else:
                    status.configure(text="Done: " + run_row(res))
                    say("Performance: " + run_row(res))
                reload()
            dlg.after(0, ui)
        measure_async(process, secs, label, done, graphics)

    def compare_sel():
        sel = lb.curselection()
        if len(sel) != 2:
            messagebox.showinfo("Performance", "Select exactly two runs (older and newer).", parent=dlg)
            return
        a, b = runs[max(sel)], runs[min(sel)]            # list is newest first: older = higher index
        res = PM.compare(a, b)
        lines = ["%s -> %s" % (res.get("before"), res.get("after"))]
        if not res.get("comparable"):
            lines.append("NOT COMPARABLE: " + res.get("reason", ""))
        lines += ["%s: %+g" % (k, v) for k, v in res.get("deltas", {}).items()] or ["no shared metrics"]
        messagebox.showinfo("Compare", "\n".join(lines), parent=dlg)

    btns = tk.Frame(dlg, bg=th["bg"])
    btns.pack(pady=(4, 12))
    proc = process_for_model(model)
    for text, cmd in (("Measure BO7", lambda: measure(PM.BO7_PROCESS)),
                      ("Measure %s" % proc, lambda: measure(proc)) if proc != PM.BO7_PROCESS else (None, None),
                      ("Compare two", compare_sel), ("Refresh", reload), ("Close", dlg.destroy)):
        if text:
            tk.Button(btns, text=text, command=cmd, bg=th["panel"], fg=th["fg"], relief="flat",
                      padx=12, pady=6).pack(side="left", padx=6)
    reload()
    return dlg
