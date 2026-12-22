"""Blackwing Auto Tester - the engine (main pc helper AUTO TESTER, 11-29).

Drives BO7 (Kronos) from a test script, the same way the main session did by hand with SetCursorPos / mouse_event /
keybd_event + screenshots, but with every step checked and with safety stops. The window is tools\\auto_tester.pyw.

Scripts:  data\\autotest\\<name>.json      {"name","description","vars":{},"steps":[...],"finally":[...]}
          "close_on_fail": true (KINO-MENU-PATH-290) = a FAILed run closes the BO7 IT started (WM_CLOSE to that pid's
          windows, "close_on_fail_s" seconds (40), then taskkill of that pid) before the finally steps. Never after an
          owner STOP, never a BO7 the run did not start; the outcome is steps.json "close_on_fail".
          "close_launched" (TESTER-AUTOCLOSE-308c) = closing the BO7 this run itself launched (only that pid, only if
          its full image path is <COD25>\\cod25-cod.exe; WM_CLOSE, then taskkill), never after an OWNER stop (STOP
          button / window closed / Esc held 2 s). Always after an automatic safety STOP, an unexpected error or Ctrl+C.
          After PASS / INCOMPLETE / FAIL too when the script says true or --close-launched forces it (the elevated runner
          and serve mode). false = the script opts out (not when forced). The outcome is steps.json "close_launched".
Points:   data\\autotest\\points.json      named screen points (2560x1440 screen pixels). A point with
                                          "calibrate": true is a guess: the runner REFUSES to click it until someone
                                          sets the real spot (window: Calibrate point) and removes the flag.
Results:  <logs>\\autotest\\<YYYYMMDD_HHMMSS>_<script>\\   run.txt, steps.json, *.png, poi_reg.log copy,
          log_doctor.txt (when tools\\log_doctor.pyw exists).

Step types (every step may have "label", "optional": true = a failure does not stop the script, and
"when": "${var}" = skipped when the var is 0 / false / empty). "${var}" anywhere = the script's vars (window: Vars).
  launch        {"timeout":120, "if_running":"ok"|"fail", "tab":false}  front the non-admin Kronos launcher,
                ("tab": true = click its Play tab first, L+75,T+132) click Play (L+357, T+643), wait for cod25-cod
  focus_game    {}                                       Alt-tap + SetForegroundWindow on the BO7 window, verified
  wait_log      {"regex", "timeout", "from":"mark"|"start", "fail_on":"Com_ERROR"}   wait for a poi_reg.log line
  check_log     {"regex", "expect":"present"|"absent", "from":"mark"|"start"}
                wait_log / check_log + "log":"smz" (PROBE-TOOLING-099): read kronos\\Logs\\stock_mod_zones.log instead, where
                Stock Mod Zones writes served / accepted / loaded zone lines (they never reach poi_reg.log). That log is
                rewritten at every BO7 start and is read whole ("from" is ignored); a log naming another BO7 pid, or older
                than this run when the pid is unknown, fails the step as stale.
  mark          {}                                       log mark = end of poi_reg.log now (wait_log/check_log
                                                         "from":"mark" only see newer lines)
  click         {"at":"<point name>" | [x,y], "clicks":1, "interval":0.4, "hover":false, "space":"screen"}
                "space":"bo7_1400" = [x,y] in 1400-wide screenshot space on BO7's monitor (the old restart_match.ps1
                coordinates); "hover": true = slide the mouse onto the spot first (absolute moves, as the .ps1 did)
                "space":"points" (KINO-MENU-PATH-290) = [x,y] in points.json's screen (2560x1440), scaled to this
                screen like the named points; another screen shape fails the step (nothing clicked). A plain [x,y]
                ("screen") is used as it is, on any screen.
  key           {"name":"esc"|"enter"|..., "hold":0.06, "times":1}
  look          {"dx":800, "dy":0, "steps":20}  12-01 (Test Everything): turn the in-game view with RELATIVE mouse moves
                (no click), BO7 in front checked before every move (screenshots N / E / S / W)
  wait          {"s":2}
  screenshot    {"name":"lobby"}
  check_pixel   {"at", "rgb":[r,g,b], "tol":30, "expect":true, "timeout":0}
  switch        {"name":"selftest"|"geoprobe"|"perktest"|..., "state":"on"|"off", "args":[]}  runs tools\\<name>_switch.py
  close_game    {"timeout":30, "force":true}             WM_CLOSE to BO7, then end the process if still running
  pack_test     {"project":"<import project json>" | "bundle":"maps_v10","key":"imp_x", "row":0, "mode":"solo",
                 "minutes":6, "match_timeout":6, "shots_every":60, "handoff":"", "tour":false, "after":"restore",
                 "dry_run":false}
                MAP PACK TEST = the whole tools\\bo7_test_runner.py plan (preflight, backup, install, desktop prep,
                data\\autotest\\pack_match.json clicks, match wait, watch, collect, stop BO7, restore, report.md /
                results.json). Runs under this script's STOP / Esc / foreground / security checks.
                Script data\\autotest\\map_pack_test.json wraps it (fill its vars).
  overnight     {"plan":"maps"|"walls"|"both", "bundle":"" (= installed), "maps":"k1,k2", "minutes":8,
                 "match_timeout":6, "hours":9, "after":"off", "apply":0, "resume":1, "dry_run":1}
                OVERNIGHT ALL-MAPS (tools\\overnight_tester.py): a pack_test per bundle pack (resume state file,
                budgets, never two BO7s) and/or the wall piece check on every host; morning report
                data\\autotest\\reports\\overnight_<date>.md/.json. Scripts overnight_all_maps.json,
                wall_pieces_all_hosts.json.

Safety (class Safety, shared with bo7_test_runner; checked before EVERY click and key):
  - input gate (12-01, idea credited to rehan-remade/universal-modder, MIT; our own code): before the input session
    and every input step WAIT (poll, log why) until the user is idle >= idle_seconds (our own input ignored), BO7 is
    in front (click/key), the primary screen is landscape at the expected size, and no remote session is seen.
  - the window in front must be BO7 (cod25-cod.exe); during launch only the Kronos launcher. Anything else = STOP.
  - the window under the click point must belong to that same process (no clicking through to other windows).
  - a visible Windows Security / firewall / UAC window, or a running consent.exe / CredentialUIBroker.exe = STOP at
    once; it is never touched. The list is data\\autotest\\safety.json (prep_desktop.ps1 reads the same file).
  - only points named in the script (or written as [x,y] in it) are clicked; "calibrate" points are refused.
  - STOP button or Esc held for 2 s stops the run. "finally" steps (switch off) still run; they may not click or press.

CLI (for the main session):
  py -3 auto_tester_core.py --list
  py -3 auto_tester_core.py --validate
  py -3.12 auto_tester_core.py --dry-run <script> [--image <png>] [--out <png>] [--var k=v ...]
  py -3 auto_tester_core.py --run <script> [--confirm-live-run] [--var k=v ...] [--close-at-end] [--close-launched]
      --confirm-live-run is required before live BO7 input, installation, or launch; --help and --dry-run are read-only.
"""
import ctypes
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zlib
from ctypes import wintypes
try:  # TESTER-EVIDENCE-244: gameplay evidence for a PASS (tools/bw_live_evidence.py); missing = a live PASS can not be proven
    import bw_live_evidence as EV
except ImportError:  # pragma: no cover
    EV = None

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bw_paths
    WORKBENCH = bw_paths.workbench()
    COD25 = bw_paths.cod25()
except ImportError:  # pragma: no cover
    WORKBENCH = os.path.dirname(HERE)
    COD25 = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25")

SCRIPTS_DIR = os.path.join(WORKBENCH, "data", "autotest")
POINTS_FILE = os.path.join(SCRIPTS_DIR, "points.json")
LOG_FILE = os.path.join(COD25, "poi_reg.log")
SMZ_LOG = os.path.join(COD25, "kronos", "Logs", "stock_mod_zones.log")   # PROBE-TOOLING-099: Stock Mod Zones' own log
# RESULTS-ARCHIVE: the own-maps script rewrites this every match; each version is COPIED (never moved / deleted)
OWN_RESULTS = os.path.join(COD25, "kronos", "blackwing_own_maps_out", "results.json")
RESULTS_ARCHIVE = os.environ.get("BW_RESULTS_ARCHIVE") or r"D:\zm_bo7_logs\results_archive"
LOG_KINDS = ("game", "smz")
RESULTS_ROOT = os.environ.get("BW_AUTOTEST_RESULTS") or (
    os.path.join(globals()["bw_paths"].logs(), "autotest") if globals().get("bw_paths") else os.path.join(WORKBENCH, "autotest_results"))
LOG_DOCTOR = os.path.join(HERE, "log_doctor.pyw")
HAND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "autotest", "hand")
GAME_EXE = "cod25-cod.exe"
LAUNCHER_RE = re.compile(r"kronos.*launcher", re.I)
SAFETY_FILE = os.path.join(SCRIPTS_DIR, "safety.json")
NOT_SCRIPTS = ("points.json", "safety.json", "launched_pids.json")


def _load_safety():
    """security prompt list: data\\autotest\\safety.json (also read by tools\\test_runner\\prep_desktop.ps1).
    Built-in fallback only if the file is missing or broken, so the check is never lost."""
    d = {"block_processes": ["consent", "CredentialUIBroker", "SecHealthUI", "SecurityHealthHost",
                             "SecurityHealthSystray", "FirewallControlPanel"],
         "block_running": ["consent", "CredentialUIBroker"],
         "block_title_regex": "Windows Security|Windows Defender|Security Alert|Firewall|User Account Control|"
                              "Windows-Sicherheit",
         # idle + foreground gate (12-01): wait instead of clicking while the owner uses the PC
         "idle_seconds": 120, "wait_poll_seconds": 10, "wait_timeout_seconds": 1800,
         "expected_screen": None,  # [w, h]; None = points.json "screen"
         "require_landscape": True,
         "remote_processes": ["remoting_desktop"],  # Chrome Remote Desktop: runs only while someone is connected
         "block_remote_session": True}
    try:
        with open(SAFETY_FILE, encoding="utf-8") as fh:
            d.update({k: v for k, v in json.load(fh).items()
                      if k in d and (v or (isinstance(v, (int, float)) and k not in (
                          "block_processes", "block_running", "block_title_regex")))})
    except (OSError, ValueError):
        pass
    return d


SAFETY = _load_safety()
SECURITY_TITLE_RE = re.compile(SAFETY["block_title_regex"], re.I)
SECURITY_EXES = {p.lower() + ".exe" for p in SAFETY["block_processes"]}
SECURITY_RUNNING = {p.lower() + ".exe" for p in SAFETY["block_running"]}
STEP_TYPES = ("launch", "focus_game", "wait_log", "check_log", "mark", "click", "key", "wait", "screenshot",
              "check_pixel", "switch", "close_game", "pack_test", "overnight", "look", "hand", "perf", "scroll")
INPUT_STEPS = ("launch", "focus_game", "click", "scroll", "key", "close_game", "pack_test", "overnight", "look", "hand")
# TESTER-FALSEPASS-125 (Claude 10, 2026-12-07): steps that only mean something while the BO7 this run launched still runs.
# Once that BO7 is gone without a close_game step they are skipped (no input, no screenshot of a closed game) and the run
# ends INCOMPLETE, never PASS. A hand step that times out (no "done") is INCOMPLETE too. Run B 12-07 printed PASS after both.
LIVE_STEPS = ("focus_game", "click", "scroll", "key", "look", "hand", "perf", "screenshot", "check_pixel", "wait")
# TESTER-EVIDENCE-244 (Claude 10, owner rule 12-07): a script with any of these claims something about a BO7 session, so its PASS
# needs gameplay evidence (bw_live_evidence: pid + the pid's real start + logs naming it + screenshots/results written in its run).
# Without it the result is UNVERIFIED. Dry runs and scripts without these are STATIC-OK. Neither ever counts as complete.
GAME_CLAIM_STEPS = ("launch", "focus_game", "click", "scroll", "key", "close_game", "pack_test", "overnight", "look", "hand",
                    "perf", "screenshot", "check_pixel", "wait_log", "check_log")
PERF_LABEL = re.compile(r"[A-Za-z0-9_\-]+( [A-Za-z0-9_\-]+)*")   # 285c: perf step labels (no dot, no path)
# FPS-CAP-330 (a) (Claude 9 finding, task TESTER-VARS-329): BO7 out of focus is throttled to a flat 30 FPS (33.3 ms).
# TESTER-FLATCAP-331 (Claude 1): any common frame limit / refresh rate is a cap too (vsync, limiter, background throttle)
PERF_CAPS_FPS = (30, 60, 72, 90, 120, 144, 165)
# 331 v2 (Claude 9, from the real presentmon.csv files): a real cap is flat on AVERAGE, not in spread. The six 30-cap runs
# (12-06 15:26 mantis, W327 a1/b/c/d/a2) have avg 33.34-33.36 and p50 33.29-33.33 ms but p10..p90 spread 1.97-2.93 ms;
# vsync-60 runs spread 0.14-0.16; uncapped BO7 spreads 13-20 ms with the avg nowhere near a cap.
PERF_CAP_TOL_MS = 0.1        # |avg - 1000/N| and |p50 - 1000/N| (120 FPS: 119.1-120.9; the cap windows never overlap)
PERF_CAP_SPREAD_FRAC = 0.10  # p10..p90 at most 10 % of 1000/N (3.3 ms at 30, 1.7 ms at 60)


def perf_flat_cap(frames):
    """TESTER-FLATCAP-331: the common FPS cap the frame times sit at, or None. Pure. Capped = frametime_avg_ms AND
    frametime_p50_ms both within PERF_CAP_TOL_MS of 1000/N, and (when p10 / p90 are known) p10..p90 within
    PERF_CAP_SPREAD_FRAC of 1000/N."""
    f = frames or {}
    avg, p50 = f.get("frametime_avg_ms"), f.get("frametime_p50_ms")
    p10, p90 = f.get("frametime_p10_ms"), f.get("frametime_p90_ms")
    if f.get("fps_status") != "MEASURED" or avg is None or p50 is None:
        return None
    for n in PERF_CAPS_FPS:
        t = 1000.0 / n
        if abs(float(avg) - t) > PERF_CAP_TOL_MS + 1e-6 or abs(float(p50) - t) > PERF_CAP_TOL_MS + 1e-6:
            continue   # +1e-6: summary values are rounded to 3 decimals
        if p10 is not None and p90 is not None and float(p90) - float(p10) > PERF_CAP_SPREAD_FRAC * t + 1e-6:
            continue
        return n
    return None
PERF_FG_EVERY_S = 0.5   # foreground window sample interval during a BO7 perf measurement
PERF_GATE_HOLD_S = 2.0  # input gate held the phase start longer than this -> INVALID (game-timed phases)


def perf_phase_invalid(frames, fg_samples, game_pid):
    """FPS-CAP-330 (a): why a BO7 perf phase is INVALID (empty list = valid). Pure.
    frames: bo7_perf_monitor frame summary; fg_samples: [(t, pid, title), ...] taken during the measurement;
    game_pid: this run's BO7 pid. INVALID when BO7 was not the foreground window for the whole measurement, or the
    frame times sit flat at a common FPS cap (perf_flat_cap: 30/60/72/90/120/144/165, TESTER-FLATCAP-331)."""
    why = []
    if not fg_samples:
        why.append("no foreground samples: BO7 in front not proven")
    else:
        off = [s for s in fg_samples if not game_pid or int(s[1] or 0) != int(game_pid)]
        if off:
            why.append("BO7 not in front for %d of %d samples (first: %r pid %s)"
                       % (len(off), len(fg_samples), str(off[0][2])[:60], off[0][1]))
    cap = perf_flat_cap(frames)
    if cap:
        f = frames
        why.append("INVALID-cap: flat %d FPS cap (%.2f ms): avg %.2f ms, p50 %.2f ms, p10..p90 %s..%s ms (%s)"
                   % (cap, 1000.0 / cap, float(f["frametime_avg_ms"]), float(f["frametime_p50_ms"]),
                      f.get("frametime_p10_ms"), f.get("frametime_p90_ms"), "BO7 throttled, out of focus?" if cap == 30
                      else "vsync / frame limiter: the measurement shows the cap, not the scene"))
    return why


def perf_run_result(result, perf_invalid):
    """FPS-CAP-330 (a): a PASS run with an INVALID perf phase becomes 'INVALID: perf ...'. FAIL / STOPPED / INCOMPLETE
    stay as they are. Pure."""
    if result in ("PASS", "PASS (optional steps failed)") and perf_invalid:
        return "INVALID: perf " + "; ".join(perf_invalid)
    return result
GONE_RECHECK_S = 1.0   # a second tasklist look before "gone": one failed tasklist call alone does not end a run
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# test switches: tools\<name>_switch.py, what 'on' gets, which log line means "result is in", how long to wait
SWITCHES = {
    "selftest": {"on": ["on"], "result": r"selftest: DONE pass=", "timeout": 1200},
    "geoprobe": {"on": ["on"], "result": r"geo_probe_result", "timeout": 1500},
    "perktest": {"on": ["on", "--quick"], "result": r"perktest: DONE pass=", "timeout": 1500},
    # 12-01 PERK SWEEP v2: every perk's own effect (kind-20 fx check + old-kind levels), ~20-30 min
    "perkfx": {"on": ["on"], "result": r"perktest: DONE pass=", "timeout": 3000},
}

# ------------------------------------------------------------------------------------------------ Win32 -------
IS_WIN = os.name == "nt"
if IS_WIN:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    try:
        user32.SetProcessDPIAware()  # screen pixels = real pixels (2560x1440), like shot.ps1
    except Exception:  # noqa: BLE001
        pass
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                ctypes.c_void_p, wintypes.UINT]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.GetPixel.restype = wintypes.DWORD

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
WM_CLOSE = 0x0010
GA_ROOT = 2
VK = {"esc": 0x1B, "escape": 0x1B, "enter": 0x0D, "return": 0x0D, "space": 0x20, "tab": 0x09, "backspace": 0x08,
      "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "alt": 0x12, "shift": 0x10, "ctrl": 0x11,
      "pageup": 0x21, "pagedown": 0x22, "home": 0x24, "end": 0x23, "delete": 0x2E}
VK.update({"f%d" % i: 0x6F + i for i in range(1, 13)})
EXTENDED_VKS = {0x26, 0x28, 0x25, 0x27, 0x21, 0x22, 0x24, 0x23, 0x2E}


def vk_of(name):
    n = str(name).strip().lower()
    if n in VK:
        return VK[n]
    if len(n) == 1 and (n.isalpha() or n.isdigit()):
        return ord(n.upper())
    return None


def screen_size():
    if not IS_WIN:
        return 2560, 1440
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def window_pid(hwnd):
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_title(hwnd):
    return re.sub("[​-‏﻿]", "", _raw_title(hwnd))  # BO7 pads its title with zero-width spaces


def _raw_title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def window_rect(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def on_main(rect, size):
    """is the middle of the window on the main monitor (it starts at 0,0)"""
    x, y = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    return 0 <= x < size[0] and 0 <= y < size[1]


def to_main_monitor(hwnd):
    """all click points are on the main monitor. BO7 sometimes opens on the second one -> None nothing to do, True moved, False not possible"""
    size = screen_size()
    if on_main(window_rect(hwnd), size):
        return None
    for _i in range(3):
        user32.SetWindowPos(hwnd, None, 0, 0, size[0], size[1], 0x0014 | 0x0020)      # no z order, not activated, frame changed
        time.sleep(4)
        if on_main(window_rect(hwnd), size):
            return True
    return False


def pid_exe(pid):
    """exe file name (lower case) of a process, '' when it cannot be read"""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def pid_image(pid):
    """TESTER-AUTOCLOSE-308c: FULL exe path of a process (normcase, normpath), '' when it cannot be read"""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.normcase(os.path.normpath(buf.value))
        return ""
    finally:
        kernel32.CloseHandle(h)


def game_image_path():
    """TESTER-AUTOCLOSE-308c: the only image a launched BO7 may have before the tester closes it"""
    return os.path.normcase(os.path.normpath(os.path.join(COD25, GAME_EXE)))


# TESTER-AUTOCLOSE-308c (owner-approved via Claude 1): Windows shell surfaces that can sit over BO7 (W308 run 1: the
# Start/Search panel); focus_game presses Esc ONCE when one of them is the front window, then checks again
SHELL_SURFACES = ("searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe")


def pid_elevated(pid):
    """True / False, or None when Windows will not tell us (an elevated process seen from a normal one)"""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    tok = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(h, TOKEN_QUERY, ctypes.byref(tok)):
            return None
        val = wintypes.DWORD(0)
        ret = wintypes.DWORD(0)
        ok = advapi32.GetTokenInformation(tok, 20, ctypes.byref(val), 4, ctypes.byref(ret))  # TokenElevation
        kernel32.CloseHandle(tok)
        return bool(val.value) if ok else None
    finally:
        kernel32.CloseHandle(h)


def top_windows(visible_only=True):
    """[(hwnd, pid, exe, title, rect)] for top-level windows"""
    out = []

    def cb(hwnd, _lp):
        if visible_only and not user32.IsWindowVisible(hwnd):
            return True
        pid = window_pid(hwnd)
        out.append((hwnd, pid, pid_exe(pid), window_title(hwnd), window_rect(hwnd)))
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def _area(rect):
    return max(0, rect[2] - rect[0]) * max(0, rect[3] - rect[1])


def game_windows():
    return [w for w in top_windows() if w[2] == GAME_EXE and _area(w[4]) > 0]


def close_window(hwnd):
    """KINO-MENU-PATH-290: ask one window to close (WM_CLOSE)"""
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def kill_pid(pid):
    """KINO-MENU-PATH-290: end one process (taskkill /F of that pid only)"""
    subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, creationflags=NOWIN)


def game_pids():
    """pids of running cod25-cod.exe (windows or not), via tasklist (no extra modules); [] also when tasklist failed"""
    pids = game_pids_checked()
    return [] if pids is None else pids


def game_pids_checked():
    """KINO-MENU-PATH-290b: like game_pids, but None when tasklist failed (unknown is not "none running")"""
    try:
        r = subprocess.run(["tasklist", "/fo", "csv", "/nh", "/fi", "IMAGENAME eq " + GAME_EXE],
                           capture_output=True, text=True, timeout=20, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    out = r.stdout or ""
    pids = []
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].strip('"').lower() == GAME_EXE and parts[1].strip('"').isdigit():
            pids.append(int(parts[1].strip('"')))
    return pids


def main_game_window():
    ws = game_windows()
    if not ws:
        return None
    titled = [w for w in ws if w[3]] or ws
    return max(titled, key=lambda w: _area(w[4]))


def launcher_windows():
    """visible titled windows of Kronos-launcher-named processes; non-admin first (we can only click those)"""
    me = pid_elevated(os.getpid())
    ws = [w for w in top_windows() if LAUNCHER_RE.search(w[2] or "") and w[3] and
          (_area(w[4]) > 10000 or user32.IsIconic(w[0]))]
    # first: one we are allowed to click (not elevated, or we are elevated too); then shown before minimized; biggest
    ws.sort(key=lambda w: (not (me or pid_elevated(w[1]) is False), bool(user32.IsIconic(w[0])), -_area(w[4])))
    return ws


def security_windows():
    """visible windows that look like Windows Security / firewall / UAC prompts (never touched, only reported)"""
    hits = []
    for w in top_windows():
        if w[2] in SECURITY_EXES or (w[3] and SECURITY_TITLE_RE.search(w[3])):
            if _area(w[4]) > 2000 or w[2] == "pickerhost.exe":   # 12-03: the firewall question says it is 0 x 0 big
                hits.append(w)
    return hits


def security_processes():
    """running prompt processes (UAC consent.exe lives on the secure desktop: no window we can see)"""
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=20,
                             creationflags=NOWIN).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    names = {ln.split('","')[0].strip('"').lower() for ln in out.splitlines() if ln.startswith('"')}
    return sorted(names & SECURITY_RUNNING)


def security_report():
    """'' when clear, else a text naming every prompt window / process (nothing is touched)"""
    parts = ["%r (%s)" % (w[3], w[2]) for w in security_windows()] + ["%s running" % p for p in security_processes()]
    return "; ".join(parts)


# ------------------------------------------------------------------ idle + foreground gate (12-01) -------
# Idea credited to rehan-remade/universal-modder (MIT): only drive input while the user is idle and the
# target window is in front. Our own code, written for this project.
# Before an input session and before every input burst: (a) the user idle >= idle_seconds (GetLastInputInfo; our
# own synthetic input is ignored), (b) BO7 in front (click/key steps), (c) primary screen landscape + expected size,
# (d) no remote-desktop session. Not ready = WAIT (poll), never click; security prompts still stop at once.

class _InputTracker:
    """tick windows (GetTickCount ms) in which WE sent input, so GetLastInputInfo hits inside them are ignored"""

    SLACK_MS = 400

    def __init__(self):
        self.windows = []          # [(start_tick, end_tick)], newest last
        self.user_tick = None      # last input tick we believe was the user's
        self._lock = threading.Lock()

    def begin(self):
        return tick_now()

    def end(self, start):
        with self._lock:
            self.windows.append((start, tick_now()))
            del self.windows[:-64]

    def ours(self, tick):
        with self._lock:
            return any(_tick_diff(tick, a) >= 0 and _tick_diff(b + self.SLACK_MS, tick) >= 0
                       for a, b in self.windows)

    def user_idle_ms(self, last_input_tick, now_tick):
        """ms since the USER's last input; our own sent input does not count"""
        if not self.ours(last_input_tick):
            self.user_tick = last_input_tick
        elif self.user_tick is None:  # only our input seen so far: idle since before our first window
            with self._lock:
                self.user_tick = self.windows[0][0] if self.windows else last_input_tick
        return max(0, _tick_diff(now_tick, self.user_tick))


def _tick_diff(a, b):
    """a - b for 32-bit tick counts (wraps every 49.7 days)"""
    return ((int(a) - int(b) + 2 ** 31) % 2 ** 32) - 2 ** 31


def tick_now():
    if not IS_WIN:
        return int(time.monotonic() * 1000) & 0xFFFFFFFF
    return kernel32.GetTickCount() & 0xFFFFFFFF


INPUT_TRACKER = _InputTracker()


def last_input_tick():
    """GetLastInputInfo dwTime (any input on this session, ours included); None when unknown"""
    if not IS_WIN:
        return None

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(li)):
        return None
    return li.dwTime & 0xFFFFFFFF


def user_idle_seconds():
    t = last_input_tick()
    if t is None:
        return None
    return INPUT_TRACKER.user_idle_ms(t, tick_now()) / 1000.0


def running_process_names():
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=20,
                             creationflags=NOWIN).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {ln.split('","')[0].strip('"').lower() for ln in out.splitlines() if ln.startswith('"')}


def remote_session_report(procs=None):
    """'' when no remote session is seen, else why: RDP (SM_REMOTESESSION / not the console session) or a
    remote-view process from safety.json remote_processes (Chrome Remote Desktop's remoting_desktop.exe)"""
    parts = []
    if IS_WIN:
        try:
            if user32.GetSystemMetrics(0x1000):  # SM_REMOTESESSION
                parts.append("Remote Desktop session (SM_REMOTESESSION)")
            sid = wintypes.DWORD(0)
            if kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)):
                console = kernel32.WTSGetActiveConsoleSessionId() & 0xFFFFFFFF
                if console != 0xFFFFFFFF and console != sid.value:
                    parts.append("this session (%d) is not the console session (%d)" % (sid.value, console))
        except Exception:  # noqa: BLE001
            pass
    want = {p.lower() + ("" if p.lower().endswith(".exe") else ".exe") for p in SAFETY.get("remote_processes") or []}
    if want:
        hits = sorted((procs if procs is not None else running_process_names()) & want)
        if hits:
            parts.append("remote view running: " + ", ".join(hits))
    return "; ".join(parts)


def expected_screen():
    es = SAFETY.get("expected_screen")
    if not es:
        try:
            es = load_points().get("screen")
        except (OSError, ValueError):
            es = None
    return tuple(int(v) for v in es) if es and len(es) == 2 else None


def input_gate(idle_s, front_exe, screen_wh, remote, cfg, need_front=None, expected=None):
    """PURE decision: (ok, reason). idle_s None = unknown (treated as not idle); need_front = exe names one of which
    must be in front, or None to skip that check; expected = (w, h) or None; remote = '' or a reason."""
    need = float(cfg.get("idle_seconds", 120) or 0)
    if need > 0 and (idle_s is None or idle_s < need):
        return False, "user active: idle %s s < %d s" % ("?" if idle_s is None else "%.0f" % idle_s, need)
    if need_front and (front_exe or "").lower() not in {e.lower() for e in need_front}:
        return False, "window in front is %s, not %s" % (front_exe or "unknown", "/".join(need_front))
    w, h = screen_wh
    if cfg.get("require_landscape", True) and h > w:
        return False, "primary screen is portrait %dx%d (remote phone view?)" % (w, h)
    if expected and (w, h) != tuple(expected):
        return False, "primary screen is %dx%d, expected %dx%d" % (w, h, expected[0], expected[1])
    if cfg.get("block_remote_session", True) and remote:
        return False, "remote session: " + remote
    return True, "ready (idle %s s, %dx%d)" % ("?" if idle_s is None else "%.0f" % idle_s, w, h)


# ------------------------------------------------------------------ TESTER-PREFLIGHT-170 (Claude 4, 12-07) -------
# Run G (12-07) waited ~12 min at the idle gate, then failed at step 1 because the Kronos launcher was not admin.
# So BEFORE the input gate: fail at once, with one plain line, on things that would fail anyway. Never elevates and
# never offers to; the idle gate itself is unchanged (it still runs after this).
LAUNCH_STEPS = ("launch", "pack_test", "overnight")   # pack_test / overnight start BO7 through their own launch steps
PREFLIGHT_ADMIN_LINE = "Start 'Start Auto Tester (admin).cmd' and approve the Windows prompt (agents never elevate)."


def launcher_pids():
    """pids of running Kronos launcher processes (any window state), via tasklist"""
    if not IS_WIN:
        return []
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                         creationflags=0x08000000).stdout
    pids = []
    for line in out.splitlines():
        f = [x.strip('"') for x in line.split('","')]
        if len(f) > 1 and LAUNCHER_RE.search(f[0]) and f[1].isdigit():
            pids.append(int(f[1]))
    return pids


PREFLIGHT_LAUNCHER_LINE = "Close the Kronos launcher, or start it as admin, then retry."


def preflight_problems(script, elevated, game_running, launcher_running, problems=None):
    """PURE: plain-English lines that stop a live run before any waiting. [] = go on (to the usual gates).
    launcher_running: list of the open launchers' elevation (True / False / None = Windows will not say), or a bool
    (True = open, elevation unknown). 170b (Claude 1): an open launcher is fine only when this tester AND every open
    launcher are elevated; unknown = refuse (fail closed). problems = validate_script() output (None = validate here)."""
    steps = list(script.get("steps") or []) + list(script.get("finally") or [])
    bad = validate_script(script) if problems is None else problems
    out = []
    if bad:
        out.append("The test script has %d problem(s), first: %s" % (len(bad), bad[0]))
    launches = any(st.get("type") in LAUNCH_STEPS for st in steps)
    if launches and not elevated:
        out.append("This tester is not running as admin, and this script starts BO7 (Kronos needs admin). "
                   + PREFLIGHT_ADMIN_LINE)
    if launches and game_running:
        out.append("BO7 is already running. Close it first (or wait if the owner is playing).")
    lstate = launcher_running if isinstance(launcher_running, (list, tuple)) else ([None] if launcher_running else [])
    if launches and elevated and lstate and not all(x is True for x in lstate):
        why = "is not admin" if False in lstate else "could not be checked for admin rights"
        out.append("The Kronos launcher is already open and %s. %s" % (why, PREFLIGHT_LAUNCHER_LINE))
    return out


def crash_window():
    """title of a visible 'Crash handler' window (codCrashHandler also runs with a healthy game: only its window
    counts) or None"""
    if not IS_WIN:
        return None
    for w in top_windows():
        if w[3] and "crash handler" in w[3].lower():
            return w[3]
    return None


def game_monitor_rect():
    """(l, t, r, b) of the monitor BO7 is on; the primary screen when BO7 has no window"""
    if not IS_WIN:
        return 0, 0, 2560, 1440
    w = main_game_window()
    if w:
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(user32.MonitorFromWindow(w[0], 2), ctypes.byref(mi)):  # MONITOR_DEFAULTTONEAREST
            r = mi.rcMonitor
            return r.left, r.top, r.right, r.bottom
    sw, sh = screen_size()
    return 0, 0, sw, sh


def from_1400(x, y):
    """1400-wide screenshot coordinates on BO7's monitor -> screen pixels"""
    l, t, r, _b = game_monitor_rect()
    s = (r - l) / 1400.0
    return int(round(l + float(x) * s)), int(round(t + float(y) * s))


def screen_portrait():
    w, h = screen_size()
    return h > w


def foreground():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None, 0, "", ""
    pid = window_pid(hwnd)
    return hwnd, pid, pid_exe(pid), window_title(hwnd)


def root_window_at(x, y):
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not hwnd:
        return None, 0
    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    return root, window_pid(root)


def alt_tap():
    t0 = INPUT_TRACKER.begin()
    user32.keybd_event(0x12, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(0x12, 0, 2, 0)
    INPUT_TRACKER.end(t0)


def bring_to_front(hwnd, tries=5):
    """Foreground a window. A just-started window (e.g. a freshly launched Kronos) can refuse the first attempts,
    so retry; after the first miss also attach to the current foreground thread's input queue (the documented way
    a background process may hand focus over), then detach again."""
    for i in range(max(1, tries)):
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        alt_tap()  # lets SetForegroundWindow work from a background process
        time.sleep(0.1)
        attached = None
        if i:
            fg = user32.GetForegroundWindow()
            fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
            me_tid = ctypes.windll.kernel32.GetCurrentThreadId()
            if fg_tid and fg_tid != me_tid and user32.AttachThreadInput(me_tid, fg_tid, True):
                attached = (me_tid, fg_tid)
            user32.ShowWindow(hwnd, 5)  # SW_SHOW
            user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        if attached:
            user32.AttachThreadInput(attached[0], attached[1], False)
        time.sleep(0.6)
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(1.0)
    return False


def do_click(x, y, hover=False):
    """left click at screen (x, y). hover=True: the old restart_match.ps1 way - absolute moves on the virtual desktop
    (multi-monitor), a short slide onto the spot so BO7 sees the hover, then down/up with the same absolute spot."""
    t0 = INPUT_TRACKER.begin()
    try:
        _do_click(x, y, hover)
    finally:
        INPUT_TRACKER.end(t0)


def _do_click(x, y, hover):
    if not hover:
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.08)
        user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
        time.sleep(0.05)
        user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
        return
    vx, vy, vw, vh = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # SM_X/YVIRTUALSCREEN, SM_CX/CYVIRTUAL
    ax = int((float(x) - vx) * 65535 / max(1, vw - 1))
    ay = int((float(y) - vy) * 65535 / max(1, vh - 1))
    for i in range(4):
        user32.mouse_event(0xC001, ax + i * 6, ay, 0, 0)  # MOVE | ABSOLUTE | VIRTUALDESK
        time.sleep(0.11)
    user32.mouse_event(0xC001, ax, ay, 0, 0)
    time.sleep(0.3)
    user32.mouse_event(0xC002, ax, ay, 0, 0)  # + LEFTDOWN
    time.sleep(0.15)
    user32.mouse_event(0xC004, ax, ay, 0, 0)  # + LEFTUP


def do_scroll(x, y, notches):
    """mouse wheel at screen (x, y): slide onto the spot (hover) first, then notches x 120 (negative = down)."""
    t0 = INPUT_TRACKER.begin()
    try:
        vx, vy, vw, vh = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        ax = int((float(x) - vx) * 65535 / max(1, vw - 1))
        ay = int((float(y) - vy) * 65535 / max(1, vh - 1))
        for i in range(4):
            user32.mouse_event(0xC001, ax + i * 6, ay, 0, 0)
            time.sleep(0.11)
        user32.mouse_event(0xC001, ax, ay, 0, 0)
        time.sleep(0.3)
        step = -1 if notches < 0 else 1
        for _ in range(abs(int(notches))):
            user32.mouse_event(0x0800, 0, 0, ctypes.c_uint32(step * 120 & 0xFFFFFFFF).value, 0)  # WHEEL
            time.sleep(0.25)
    finally:
        INPUT_TRACKER.end(t0)


def do_key(vk, hold=0.06):
    t0 = INPUT_TRACKER.begin()
    scan = user32.MapVirtualKeyW(vk, 0)
    ext = 1 if vk in EXTENDED_VKS else 0
    try:
        user32.keybd_event(vk, scan, ext, 0)
        time.sleep(max(0.02, float(hold)))
        user32.keybd_event(vk, scan, ext | 2, 0)
    finally:
        INPUT_TRACKER.end(t0)


def cursor_pos():
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def pixel_at(x, y):
    dc = user32.GetDC(None)
    try:
        c = gdi32.GetPixel(dc, int(x), int(y))
    finally:
        user32.ReleaseDC(None, dc)
    return c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF


# 12-07 LAUNCH-CLICK-FIX-009 (Claude 4): the owner's 10:04 probe3b run clicked empty space at (349,635) because the
# Play offset was measured from the window TOP for a small Kronos window, and the launcher was maximized (2560x1440,
# rect l=t=-8). Kronos draws Play near the window BOTTOM: in that screenshot its centre was y=1284 with the window
# bottom at 1400, so y = bottom - 116 (x stays left + 357). A two-pixel check on the button (light) against the
# background (dark) runs before the click, so a wrong spot fails with a message instead of a blind click.
LAUNCHER_PLAY_FROM_BOTTOM = 116
LAUNCHER_MIN_SIZE = (480, 400)
PLAY_CHECK_DX = 45            # sample left and right of the "Play" text (the button is ~220 px wide)


def launcher_play_point(rect, points):
    """(x, y, how) of the Kronos launcher Play button for this window rect; ValueError when the window cannot hold it"""
    l, t, r, b = [int(v) for v in rect]
    w, h = r - l, b - t
    if w < LAUNCHER_MIN_SIZE[0] or h < LAUNCHER_MIN_SIZE[1]:
        raise ValueError("Kronos launcher window is %dx%d (minimized or too small, need at least %dx%d): restore it, "
                         "nothing clicked" % (w, h, LAUNCHER_MIN_SIZE[0], LAUNCHER_MIN_SIZE[1]))
    off = points.get("launcher_play_offset", [357, 643])
    fb = int(points.get("launcher_play_from_bottom", LAUNCHER_PLAY_FROM_BOTTOM))
    return l + int(off[0]), b - fb, "left+%d, bottom-%d of a %dx%d window" % (int(off[0]), fb, w, h)


def play_button_problem(samples):
    """None when every sampled pixel looks like the light Play button; else why not (rgb tuples)"""
    dark = [c for c in samples if c is None or min(c) < 150]
    if dark:
        return "pixels %s are not the light Play button (expected all channels >= 150)" % (
            ", ".join("rgb%s" % (tuple(c),) if c is not None else "unreadable" for c in samples))
    return None


def esc_down():
    return bool(user32.GetAsyncKeyState(0x1B) & 0x8000)


# ------------------------------------------------------------------------------------- screenshots (no Pillow) ---
def _png_bytes(w, h, rgb):
    def chunk(tag, data):
        c = tag + data
        return len(data).to_bytes(4, "big") + c + (zlib.crc32(c) & 0xFFFFFFFF).to_bytes(4, "big")
    stride = w * 3
    raw = bytearray()
    for y in range(h):
        raw += b"\x00" + rgb[y * stride:(y + 1) * stride]
    hdr = w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes([8, 2, 0, 0, 0])
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", hdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + \
        chunk(b"IEND", b"")


def grab_screen(rect=None):
    """(w, h, rgb bytes), top-down, of rect (l, t, r, b screen pixels; default the primary screen)"""
    l, t, r, b = rect or (0, 0) + tuple(screen_size())
    w, h = r - l, b - t
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    try:
        gdi32.BitBlt(mdc, 0, 0, w, h, sdc, l, t, 0x00CC0020 | 0x40000000)  # SRCCOPY | CAPTUREBLT

        class BIH(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                        ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD)]
        bih = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bih), 0)
    finally:
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(None, sdc)
    bgra = buf.raw
    rgb = bytearray(w * h * 3)
    rgb[0::3] = bgra[2::4]
    rgb[1::3] = bgra[1::4]
    rgb[2::3] = bgra[0::4]
    return w, h, rgb


def save_screenshot(path, small_width=1400, rect=None, small_only=False):
    """full-size PNG at path + a <name>_small.png (small_width wide). rect = screen area (default: the monitor BO7
    is on, else the primary screen). small_only: only the small picture, saved at path. Returns (full, small)."""
    w, h, rgb = grab_screen(rect or game_monitor_rect())
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if not small_only:
        with open(path, "wb") as fh:
            fh.write(_png_bytes(w, h, rgb))
    step = max(1, round(w / small_width))
    sw, sh = w // step, h // step
    small = bytearray(sw * sh * 3)
    for y in range(sh):
        row = rgb[(y * step) * w * 3:(y * step) * w * 3 + w * 3]
        line = bytearray(sw * 3)
        line[0::3] = row[0::3 * step][:sw]
        line[1::3] = row[1::3 * step][:sw]
        line[2::3] = row[2::3 * step][:sw]
        small[y * sw * 3:(y + 1) * sw * 3] = line
    spath = path if small_only else os.path.splitext(path)[0] + "_small.png"
    with open(spath, "wb") as fh:
        fh.write(_png_bytes(sw, sh, small))
    return (spath if small_only else path), spath


# --------------------------------------------------------------------------------------------- data -------------
def scale_points(data, wh):
    """the same points for another screen of the same shape (2560x1440 -> 1920x1080); another shape: not touched,
    so the input gate keeps refusing to click"""
    w0, h0 = data.get("screen") or (0, 0)
    w, h = wh
    if not (w0 and h0 and w > h) or (w, h) == (w0, h0) or abs(w * h0 - h * w0) > 0.005 * w * h0:
        return data
    for p in data.get("points", {}).values():
        if p.get("xy"):
            p["xy"] = [int(round(p["xy"][0] * w / w0)), int(round(p["xy"][1] * h / h0))]
    data["screen"] = [w, h]
    return data


def load_points(raw=False):
    """points.json; click points fitted to the screen that is on now (raw = exactly as in the file)"""
    with open(POINTS_FILE, encoding="utf-8") as fh:
        data = json.load(fh)
    return data if raw or not IS_WIN else scale_points(data, screen_size())


def save_point(name, xy, note=None):
    """window Calibrate: set a point's real spot and drop its 'calibrate' flag (file backed up first)"""
    data = load_points(raw=True)
    w0, h0 = data.get("screen") or screen_size()
    w, h = screen_size() if IS_WIN else (w0, h0)
    if abs(w * h0 - h * w0) > 0.005 * w * h0:
        raise ValueError("this screen (%dx%d) has another shape than the saved points (%dx%d)" % (w, h, w0, h0))
    xy = (round(xy[0] * w0 / w), round(xy[1] * h0 / h))
    bdir = backup_dir()
    os.makedirs(bdir, exist_ok=True)
    shutil.copy2(POINTS_FILE, os.path.join(bdir, "points.json"))
    p = data["points"].setdefault(name, {})
    p["xy"] = [int(xy[0]), int(xy[1])]
    p.pop("calibrate", None)
    if note:
        p["note"] = note
    tmp = POINTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, POINTS_FILE)
    return bdir


def backup_dir():
    try:
        root = bw_paths.backups()
    except Exception:  # noqa: BLE001
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    return os.path.join(root, datetime.datetime.now().strftime("%m%d_%H%M") + "_autotester")


def list_scripts():
    out = []
    if os.path.isdir(SCRIPTS_DIR):
        for f in sorted(os.listdir(SCRIPTS_DIR)):
            if f.endswith(".json") and f not in NOT_SCRIPTS:
                out.append(os.path.splitext(f)[0])
    return out


def load_script(name):
    p = name if os.path.isfile(name) else os.path.join(SCRIPTS_DIR, name + ".json")
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def script_vars(script, overrides=None):
    v = dict(script.get("vars") or {})
    v.update(overrides or {})
    sw = v.get("switch")
    if sw in SWITCHES:
        info = SWITCHES[sw]
        v.setdefault("switch_result", info["result"])
        v.setdefault("switch_timeout", info["timeout"])
        v.setdefault("switch_on_args", info["on"][1:])
    return v


_VAR = re.compile(r"\$\{(\w+)\}")


def expand(obj, vars_):
    if isinstance(obj, str):
        m = _VAR.fullmatch(obj)
        if m and m.group(1) in vars_:
            return vars_[m.group(1)]
        return _VAR.sub(lambda mm: str(vars_.get(mm.group(1), mm.group(0))), obj)
    if isinstance(obj, list):
        return [expand(x, vars_) for x in obj]
    if isinstance(obj, dict):
        return {k: expand(x, vars_) for k, x in obj.items()}
    return obj


def collect_problem(row):
    """TESTER-HAND-BUTTON-125b: None when a "collect" row is a plain file under cod25 and a plain target name"""
    if not isinstance(row, dict) or not row.get("from"):
        return "needs {\"from\": \"<path under cod25>\", \"as\": \"<file name>\"}"
    src = str(row["from"]).replace("\\", "/")
    if os.path.isabs(src) or re.match(r"^[A-Za-z]:", src) or ".." in src.split("/"):
        return "from must be a path inside cod25 (no drive, no ..)"
    if row.get("as") is not None and not re.fullmatch(r"[A-Za-z0-9_.\-]+", str(row["as"])):
        return "as must be a plain file name"
    if re.match(r"perf_", str(row.get("as") or os.path.basename(src)), re.I):   # FPS-SESSION-285b (Claude 9)
        return "as may not start with perf_ (reserved for the tester's own frame-time files)"
    return None


def validate_script(script, points=None):
    """list of problems ([] = fine)"""
    points = points or load_points()
    probs = ["collect: " + p for p in (collect_problem(r) for r in (script.get("collect") or [])) if p]
    if "close_on_fail" in script and not isinstance(script["close_on_fail"], bool):   # KINO-MENU-PATH-290
        probs.append("close_on_fail must be true or false")
    if "close_launched" in script and not isinstance(script["close_launched"], bool):   # TESTER-AUTOCLOSE-308c
        probs.append("close_launched must be true or false")
    if "close_on_fail_s" in script:
        cs = script["close_on_fail_s"]
        if isinstance(cs, bool) or not isinstance(cs, (int, float)) or not 5 <= cs <= 300:
            probs.append("close_on_fail_s must be a number of seconds from 5 to 300")
    for part in ("steps", "finally"):
        for i, st in enumerate(script.get(part) or []):
            t = st.get("type")
            where = "%s[%d] %s" % (part, i, t)
            if t not in STEP_TYPES:
                probs.append(where + ": unknown step type")
                continue
            if part == "finally" and t in INPUT_STEPS:
                probs.append(where + ": finally steps may not click, press or launch")
            if t in ("click", "check_pixel"):
                at = st.get("at")
                if isinstance(at, str) and not at.startswith("${") and at not in points["points"]:
                    probs.append(where + ": no point named %r in points.json" % at)
                elif not isinstance(at, (str, list)):
                    probs.append(where + ": 'at' missing")
            if t in ("wait_log", "check_log"):
                try:
                    re.compile(st.get("regex", ""))
                except re.error as e:
                    if "${" not in st.get("regex", ""):
                        probs.append(where + ": bad regex: %s" % e)
                if not st.get("regex"):
                    probs.append(where + ": regex missing")
            if t in ("wait_log", "check_log") and st.get("log", "game") not in LOG_KINDS:
                probs.append(where + ": log must be one of %s" % "/".join(LOG_KINDS))
            if t == "hand":  # TESTER-HAND-BUTTON-125b
                try:
                    if float(st.get("min_s", 0) or 0) > min(1800.0, float(st.get("timeout", 600))):
                        probs.append(where + ": min_s is longer than the timeout")
                except (TypeError, ValueError):
                    probs.append(where + ": timeout and min_s must be numbers")
                if st.get("until_log"):
                    try:
                        re.compile(st["until_log"])
                    except re.error as e:
                        probs.append(where + ": bad until_log regex: %s" % e)
            if t == "perf" and not re.match(r"^[A-Za-z0-9_\-]{1,64}$", str(st.get("process", "cod25-cod"))):
                probs.append(where + ": perf process must be a plain process name")
            if t == "key" and vk_of(st.get("name", "")) is None:
                probs.append(where + ": unknown key %r" % st.get("name"))
            if t == "switch" and not re.fullmatch(r"[a-z0-9]+|\$\{\w+\}", str(st.get("name", ""))):
                probs.append(where + ": bad switch name")
            if t == "click" and st.get("space", "screen") not in ("screen", "bo7_1400", "points"):
                probs.append(where + ": space must be screen, bo7_1400 or points")
            if t == "pack_test":
                if "project" not in st and not ("bundle" in st and "key" in st):
                    probs.append(where + ": needs project, or bundle + key")
                if str(st.get("mode", "solo")) not in ("solo", "survival") and "${" not in str(st.get("mode")):
                    probs.append(where + ": mode must be solo or survival")
                if str(st.get("after", "restore")) not in ("restore", "off", "keep") and "${" not in str(st.get("after")):
                    probs.append(where + ": after must be restore, off or keep")
            if t == "overnight":
                if str(st.get("plan", "maps")) not in ("maps", "walls", "both") and "${" not in str(st.get("plan")):
                    probs.append(where + ": plan must be maps, walls or both")
                if str(st.get("after", "off")) not in ("restore", "off", "keep") and "${" not in str(st.get("after")):
                    probs.append(where + ": after must be restore, off or keep")
    return probs


# -------------------------------------------------------------------------------------------- the runner --------
# ---- Owner Playing Mode (owner 12-06): background automation never interrupts the owner's own BO7 session.
OWNER_PLAYING_FLAG = os.path.join(os.path.dirname(HERE), "data", "autotest", "owner_playing.flag")
LAUNCHED_PIDS_FILE = os.path.join(os.path.dirname(HERE), "data", "autotest", "launched_pids.json")


def owner_playing_on():
    return os.path.isfile(OWNER_PLAYING_FLAG)


def set_owner_playing(on, note=""):
    """Owner Playing Mode ON = every Auto Tester run stops before any input, launch or close."""
    if on:
        os.makedirs(os.path.dirname(OWNER_PLAYING_FLAG), exist_ok=True)
        with open(OWNER_PLAYING_FLAG, "w", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), note))
    elif os.path.isfile(OWNER_PLAYING_FLAG):
        os.remove(OWNER_PLAYING_FLAG)


def _launched_pids():
    try:
        with open(LAUNCHED_PIDS_FILE, encoding="utf-8") as f:
            return set(int(p) for p in json.load(f))
    except (OSError, ValueError, TypeError):
        return set()


def remember_launched_pid(pid):
    """the BO7 pids this Auto Tester started; any other running BO7 belongs to the owner"""
    if not pid:
        return
    keep = sorted((_launched_pids() | {int(pid)}))[-20:]
    try:
        os.makedirs(os.path.dirname(LAUNCHED_PIDS_FILE), exist_ok=True)
        with open(LAUNCHED_PIDS_FILE, "w", encoding="utf-8") as f:
            json.dump(keep, f)
    except OSError:
        pass


# ---- Live test authorization (owner 12-06 08:10: "PC inactivity alone does not override owner authorization for game
# testing"). An idle PC is NOT permission: every run that launches, clicks in or closes BO7 needs this file, written only
# after the owner's explicit OK, with an end time. Missing, expired or unreadable = no live test.
LIVE_AUTH_FILE = os.path.join(os.path.dirname(HERE), "data", "autotest", "live_test_authorization.json")


def live_auth_reason(now=None, auth=None):
    """None = the owner has authorized live game testing right now; otherwise why not. auth = the file's dict (tests)."""
    now = time.time() if now is None else now
    if auth is None:
        try:
            with open(LIVE_AUTH_FILE, encoding="utf-8") as f:
                auth = json.load(f)
        except (OSError, ValueError):
            return ("no owner authorization for live game testing (%s missing) - an idle PC is not permission; "
                    "nothing launched or pressed" % LIVE_AUTH_FILE)
    try:
        until = float(auth.get("until", 0))
    except (TypeError, ValueError, AttributeError):
        return "live test authorization unreadable - nothing launched or pressed"
    if auth.get("by") != "owner":
        return "live test authorization was not given by the owner - nothing launched or pressed"
    if now >= until:
        return "live test authorization expired %s - nothing launched or pressed" % time.strftime(
            "%Y-%m-%d %H:%M", time.localtime(until))
    return None


def grant_live_auth(hours, note):
    """Write the authorization ONLY after the owner's explicit OK (note = their words / where they gave it)."""
    hours = max(0.25, min(float(hours), 24.0))
    data = {"by": "owner", "granted": time.strftime("%Y-%m-%d %H:%M:%S"), "until": time.time() + hours * 3600,
            "note": str(note)[:300]}
    os.makedirs(os.path.dirname(LIVE_AUTH_FILE), exist_ok=True)
    with open(LIVE_AUTH_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    return data


def revoke_live_auth():
    if os.path.isfile(LIVE_AUTH_FILE):
        os.remove(LIVE_AUTH_FILE)


def owner_session_reason(running_pids, flag_on=None, launched=None):
    """PURE: why a run must not start (None = may start). Running BO7 not launched by the Auto Tester = owner's."""
    flag_on = owner_playing_on() if flag_on is None else flag_on
    if flag_on:
        return "Owner Playing Mode is ON (%s) - nothing pressed, launched or closed" % OWNER_PLAYING_FLAG
    launched = _launched_pids() if launched is None else launched
    theirs = [p for p in (running_pids or []) if p not in launched]
    if theirs:
        return "BO7 pid %s was not started by the Auto Tester (the owner's session) - nothing pressed or closed" % ", ".join(str(p) for p in theirs)
    return None


class StopRun(Exception):
    pass


class StepFail(Exception):
    pass


class StepSkip(StepFail):
    """TESTER-FALSEPASS-125: a step that needs the game, after BO7 is gone: not run (status skip, the run is INCOMPLETE)"""


class StepIncomplete(StepFail):
    """TESTER-FALSEPASS-125: the step could not do its job (hand step timed out, BO7 gone during it): status incomplete"""


OWNER_STOP_REASONS = ("STOP button", "window closed", "Esc held for 2 s", "STOP pressed")   # TESTER-AUTOCLOSE-308c


class Safety:
    """the ONE copy of the run safety, shared by a Runner, the click sub-run of a map pack test and
    bo7_test_runner.run(): one STOP flag (STOP button / Esc held 2 s / a check), the security-prompt check
    (detect + stop, never touch), the front-window check and the window-under-the-click check."""

    def __init__(self, overlays=None):
        self.event = threading.Event()
        self.owner_event = threading.Event()   # TESTER-AUTOCLOSE-308c: set only by the OWNER's stop (OWNER_STOP_REASONS)
        self.reason = ""
        if overlays is None:
            try:
                overlays = load_points().get("allowed_overlay_processes", [])
            except (OSError, ValueError):
                overlays = []
        self.overlays = {o.lower() for o in overlays}
        self._watching = False

    def stop(self, reason="STOP pressed"):
        if reason in OWNER_STOP_REASONS:      # also after an automatic stop: the owner is here, leave BO7 to them
            self.owner_event.set()
        if not self.event.is_set():
            self.reason = reason
            self.event.set()

    def stopped(self):
        return self.event.is_set()

    def check(self):
        if self.event.is_set():
            raise StopRun(self.reason)

    def sleep(self, s):
        """sleep that ends with StopRun as soon as STOP is set"""
        end = time.time() + float(s)
        while time.time() < end:
            self.check()
            time.sleep(min(0.1, max(0.0, end - time.time())))
        self.check()

    def check_security(self):
        rep = security_report() if IS_WIN else ""
        if rep:
            self.stop("security / firewall / UAC prompt: " + rep + " - NOT touched. Owner must answer it.")
            raise StopRun(self.reason)

    def probe(self, need_front=None):
        """live readings for input_gate (tests replace this method with a fake)"""
        idle = user_idle_seconds()
        front = foreground()[2] if (need_front and IS_WIN) else ""
        return idle, front, screen_size(), remote_session_report()

    def wait_input_ok(self, need_front=None, log=None, cfg=None, clock=time.time, need_idle=True):
        """block until input_gate says ready: poll every wait_poll_seconds (STOP still works, security prompts still
        stop at once), log each new reason; StopRun after wait_timeout_seconds. Returns the 'ready' text.
        need_idle=False (TESTER-HAND-BUTTON-125b, the hand step only): the owner is SUPPOSED to be active, so the idle
        check is left out; screen, remote session, security prompts, Owner Playing Mode and authorization still count."""
        cfg = cfg or SAFETY
        poll = max(0.05, float(cfg.get("wait_poll_seconds", 10)))
        limit = float(cfg.get("wait_timeout_seconds", 1800))
        exp = expected_screen() if cfg is SAFETY else (tuple(cfg["expected_screen"]) if cfg.get(
            "expected_screen") else None)
        t0 = clock()
        last = None
        while True:
            self.check()
            if IS_WIN and cfg is SAFETY:
                self.check_security()
                # 12-06: the owner can take the PC back while a run waits: Owner Playing Mode or a revoked / expired
                # authorization ends the wait at once (an idle PC never re-opens it)
                held = (("Owner Playing Mode is ON - nothing pressed, launched or closed") if owner_playing_on()
                        else live_auth_reason())
                if held:
                    self.stop(held)
                    raise StopRun(self.reason)
            idle, front, wh, remote = self.probe(need_front)
            if cfg is SAFETY:  # a monitor was switched off or on while waiting: the points are fitted to the new screen
                exp = expected_screen()
            ok, why = input_gate(idle if need_idle else float("inf"), front, wh, remote, cfg, need_front, exp)
            if ok:
                if last is not None and log:
                    log("input gate open: " + why)
                return why
            if why != last and log:
                log("waiting, not clicking: " + why)
            last = why
            if clock() - t0 >= limit:
                self.stop("input gate still closed after %ds: %s - nothing pressed" % (limit, why))
                raise StopRun(self.reason)
            self.sleep(poll)

    def guard_front(self, allowed_exes, allowed_pid=None):
        self.check_security()
        hwnd, pid, exe, title = foreground()
        if exe not in allowed_exes or (allowed_pid and pid != allowed_pid):
            self.stop("window in front is not %s: %r (%s) - stopped, nothing pressed" % (
                "/".join(allowed_exes), title, exe or "unknown"))
            raise StopRun(self.reason)
        return hwnd, pid

    def guard_click(self, x, y, allowed_exes, allowed_pid=None):
        hwnd, pid = self.guard_front(allowed_exes, allowed_pid)
        l, t, r, b = window_rect(hwnd)
        if not (l <= x < r and t <= y < b):
            self.stop("click (%d,%d) is outside the front window (%d,%d)-(%d,%d)" % (x, y, l, t, r, b))
            raise StopRun(self.reason)
        root, rpid = root_window_at(x, y)
        if rpid != pid and pid_exe(rpid) not in self.overlays:
            self.stop("another window (%r, %s) covers the click point (%d,%d) - stopped" % (
                window_title(root) if root else "", pid_exe(rpid), x, y))
            raise StopRun(self.reason)

    def watch_esc(self):
        """start the Esc-held-2-s watcher; False when one already runs (shared safety)"""
        if self._watching or not IS_WIN:
            return False
        self._watching = True
        threading.Thread(target=self._esc_loop, daemon=True).start()
        return True

    def end_watch(self):
        self._watching = False

    def _esc_loop(self):
        held = None
        while self._watching and not self.event.is_set():
            if esc_down():
                held = held or time.time()
                if time.time() - held >= 2.0:
                    self.stop("Esc held for 2 s")
                    return
            else:
                held = None
            time.sleep(0.05)


# ------------------------------------------------------------------ TESTER-HEARTBEAT-397 (Claude 7, 12-08) -------
# The elevated tester's command line is unreadable from a normal process, so tools (bw_install_bundle) can't tell it
# apart from other elevated pythons. While this module runs a tester, a daemon thread writes HEARTBEAT_PATH every
# HEARTBEAT_EVERY s: {"state": "idle"|"busy", "pid", "ppid", "exe", "run", "time"}. busy = inside Runner.run (dry
# runs too, conservative). Readers must treat a file older than ~3 x HEARTBEAT_EVERY as no heartbeat. Write is
# atomic (temp + os.replace); a write error is ignored (never breaks a run). Nothing is ever deleted.
HEARTBEAT_PATH = os.environ.get("BW_TESTER_HEARTBEAT", r"E:\Blackwing_Temp\tester_heartbeat.json")
HEARTBEAT_EVERY = 30


def _parent_pid():
    try:
        import ctypes as _c
        from ctypes import wintypes as _w

        class PE(_c.Structure):
            _fields_ = [("dwSize", _w.DWORD), ("cntUsage", _w.DWORD), ("th32ProcessID", _w.DWORD),
                        ("th32DefaultHeapID", _c.c_void_p), ("th32ModuleID", _w.DWORD), ("cntThreads", _w.DWORD),
                        ("th32ParentProcessID", _w.DWORD), ("pcPriClassBase", _c.c_long), ("dwFlags", _w.DWORD),
                        ("szExeFile", _c.c_char * 260)]
        k = _c.windll.kernel32
        snap = k.CreateToolhelp32Snapshot(2, 0)
        e = PE()
        e.dwSize = _c.sizeof(PE)
        ok = k.Process32First(snap, _c.byref(e))
        me = os.getpid()
        while ok:
            if e.th32ProcessID == me:
                k.CloseHandle(snap)
                return int(e.th32ParentProcessID)
            ok = k.Process32Next(snap, _c.byref(e))
        k.CloseHandle(snap)
    except Exception:   # noqa: BLE001 - heartbeat must never break the tester
        pass
    return None


class Heartbeat:
    def __init__(self, path=None, every=None):
        self.path = path or HEARTBEAT_PATH
        self.every = every or HEARTBEAT_EVERY
        self.state, self.run_name = "idle", None
        self.ppid = _parent_pid()
        self._lock = threading.Lock()
        self._thread = None

    def write(self):
        rec = {"state": self.state, "pid": os.getpid(), "ppid": self.ppid, "exe": sys.executable,
               "run": self.run_name, "time": time.time()}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = "%s.%d.tmp" % (self.path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(rec, f)
            os.replace(tmp, self.path)
        except Exception:   # noqa: BLE001
            pass
        return rec

    def set(self, state, run_name=None):
        with self._lock:
            self.state, self.run_name = state, run_name
            self.write()
        self.start()

    def start(self):
        if self._thread is None:
            def loop():
                while True:
                    time.sleep(self.every)
                    with self._lock:
                        self.write()
            self._thread = threading.Thread(target=loop, name="tester-heartbeat", daemon=True)
            self._thread.start()


HEARTBEAT = None


def heartbeat():
    global HEARTBEAT
    if HEARTBEAT is None:
        HEARTBEAT = Heartbeat()
    return HEARTBEAT



def archive_results(label, src=None, dst_dir=None):
    """RESULTS-ARCHIVE: COPY results.json to <archive>/<file time YYYYmmdd_HHMMSS>_<label>.json when this version
    (by sha256) is not archived yet. Never moves or deletes anything. Returns what happened (text), never raises."""
    src, dst_dir = src or OWN_RESULTS, dst_dir or RESULTS_ARCHIVE
    try:
        if not os.path.isfile(src):
            return "no results.json"
        import hashlib
        with open(src, "rb") as fh:
            data = fh.read()
        h = hashlib.sha256(data).hexdigest()
        os.makedirs(dst_dir, exist_ok=True)
        seen = os.path.join(dst_dir, "archived_sha256.txt")
        known = set()
        if os.path.isfile(seen):
            with open(seen, encoding="utf-8") as fh:
                known = {ln.split()[0] for ln in fh if ln.strip()}
        if h in known:
            return "already archived (%s)" % h[:8]
        lab = (re.sub(r"[^A-Za-z0-9_\-]+", "_", str(label)) or "run")[:60]
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(os.path.getmtime(src)))
        dst = os.path.join(dst_dir, "%s_%s.json" % (stamp, lab))
        n = 1
        while os.path.exists(dst):
            dst = os.path.join(dst_dir, "%s_%s_%d.json" % (stamp, lab, n))
            n += 1
        with open(dst, "wb") as fh:
            fh.write(data)
        with open(seen, "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (h, os.path.basename(dst)))
        return "archived %s (%s)" % (os.path.basename(dst), h[:8])
    except Exception as e:   # never break a run start/end (bad archived_sha256.txt, etc.)
        return "archive failed: %s" % e


class Runner:
    """runs one script. emit(kind, **kw) is called from the runner thread:
       ('begin', steps=[(i, label)]), ('step', i=, status='run'|'ok'|'fail'|'skip'|'incomplete', detail=), ('shot', path=, small=),
       ('log', text=), ('done', result=, folder=)
       safety = a shared Safety (sub-runs); folder = results folder (default <logs>\\autotest\\<time>_<name>);
       report = False skips the poi_reg.log copy + Log Doctor at the end (sub-runs)."""

    def __init__(self, script, overrides=None, emit=None, dry=False, close_at_end=False, safety=None, folder=None,
                 report=True, launch_authorized=False, gate_evidence=None, close_launched=None):
        self.script = script
        self._close_launched_force = close_launched   # TESTER-AUTOCLOSE-308c: True = every result (elevated / serve)
        self.vars = script_vars(script, overrides)
        self.points = load_points()
        self.emit = emit or (lambda kind, **kw: None)
        self.dry = dry
        self.launch_authorized = bool(launch_authorized)
        self.safety = safety or Safety(self.points.get("allowed_overlay_processes", []))
        self._own_safety = safety is None
        # TESTER-EVIDENCE-244: a top-level run is gated; a caller with its own safety (Test Everything) asks for it with
        # gate_evidence=True; a pack_test sub-run is not (its parent run is)
        self._gate_evidence = self._own_safety if gate_evidence is None else bool(gate_evidence)
        self._folder_wanted = folder
        self.report = report
        self.pack_results = []
        self.steps = [expand(s, self.vars) for s in script.get("steps") or []]
        if close_at_end and not any(s.get("type") == "close_game" for s in self.steps[-2:]):
            self.steps.append({"type": "close_game", "label": "close BO7 (window option)"})
        self.final = [expand(s, self.vars) for s in script.get("finally") or []]
        self.mark = 0
        self.folder = None
        self.records = []
        self.shots = []
        self.game_pid = None
        self.evidence_pid = None   # TESTER-EVIDENCE-244: the BO7 this run used (kept after close_game) and its real start
        self.launched_pid = None   # KINO-MENU-PATH-290: the BO7 this run's own launch step started (close_on_fail closes only it)
        self.close_on_fail_note = None
        self.close_launched_note = None   # TESTER-AUTOCLOSE-308c
        self.shell_esc_note = None        # TESTER-AUTOCLOSE-308c: the one Esc to a shell surface in focus_game
        self.perf_invalid = []            # FPS-CAP-330 (a): INVALID perf phases (the run result becomes INVALID)
        self.game_pid_start = None
        self.game_image = None     # 244b: its image path from Windows (must be cod25-cod.exe under the BO7 install)
        self.game_end_t = None     # when that BO7 closed or was found gone
        self.evidence = None
        self.game_gone = None      # TESTER-FALSEPASS-125: why the launched BO7 is no longer there (first time seen)
        self.incomplete = []       # reasons this run can not be PASS (result becomes INCOMPLETE)
        self.run_t0 = time.time()
        self._phase_final = False
        self._log_lines = []

    # ---------------------------------------------------------------- helpers
    def log(self, text):
        line = "%s  %s" % (datetime.datetime.now().strftime("%H:%M:%S"), text)
        self._log_lines.append(line)
        self.emit("log", text=line)

    @property
    def stop_event(self):
        return self.safety.event

    @property
    def stop_reason(self):
        return self.safety.reason

    def stop(self, reason="STOP pressed"):
        self.safety.stop(reason)

    def sleep(self, s):
        end = time.time() + float(s)
        while time.time() < end:
            if self.stop_event.is_set() and not self._phase_final:
                raise StopRun(self.stop_reason)
            time.sleep(min(0.1, max(0.0, end - time.time())))

    def point(self, at, space=None):
        if isinstance(at, (list, tuple)) and len(at) == 2:
            if space == "bo7_1400":
                x, y = from_1400(at[0], at[1])
                return x, y, "1400:[%s,%s]" % (at[0], at[1]), False
            if space == "points":
                x, y = self._points_xy(at)
                return x, y, "points:[%s,%s]" % (at[0], at[1]), False
            return int(at[0]), int(at[1]), "[%d,%d]" % (int(at[0]), int(at[1])), False
        if IS_WIN and list(screen_size()) != list(self.points.get("screen") or screen_size()):
            self.points = load_points()  # another monitor than at the start
        p = self.points["points"].get(at)
        if not p:
            raise StepFail("no point named %r in points.json" % at)
        return int(p["xy"][0]), int(p["xy"][1]), at, bool(p.get("calibrate"))

    def _points_xy(self, at):
        """KINO-MENU-PATH-290: [x,y] written for points.json's screen (2560x1440) -> this screen, the same rule as
        scale_points; a screen of another shape raises StepFail (the click would land somewhere else)"""
        w0, h0 = load_points(raw=True).get("screen") or (0, 0)
        w, h = screen_size()
        x0, y0 = float(at[0]), float(at[1])
        if not (w0 and h0):
            raise StepFail("points.json has no screen size: can not scale [%s,%s]" % (at[0], at[1]))
        if (w, h) == (w0, h0):
            return int(round(x0)), int(round(y0))
        if not w > h or abs(w * h0 - h * w0) > 0.005 * w * h0:
            raise StepFail("screen %dx%d has another shape than points.json's %dx%d: [%s,%s] not clicked"
                           % (w, h, w0, h0, at[0], at[1]))
        return int(round(x0 * w / w0)), int(round(y0 * h / h0))

    @staticmethod
    def label(st):
        if st.get("label"):
            return st["label"]
        t = st.get("type")
        if t == "click":
            at = st.get("at")
            return "click %s%s" % (at if isinstance(at, str) else tuple(at), " x%d" % st["clicks"] if st.get(
                "clicks", 1) > 1 else "")
        if t == "key":
            return "key %s" % st.get("name")
        if t == "wait":
            return "wait %ss" % st.get("s", 1)
        if t in ("wait_log", "check_log"):
            return "%s /%s/" % (t, st.get("regex"))
        if t == "screenshot":
            return "screenshot %s" % st.get("name", "")
        if t == "switch":
            return "switch %s %s" % (st.get("name"), st.get("state"))
        if t == "pack_test":
            return "map pack test %s" % (st.get("key") or os.path.basename(str(st.get("project", ""))))
        if t == "overnight":
            return "overnight %s (%s)" % (st.get("plan", "maps"), st.get("bundle") or "installed bundle")
        return t

    # ---------------------------------------------------------------- safety (class Safety)
    def check_security(self):
        self.safety.check_security()

    def guard_front(self, allowed_exes, allowed_pid=None):
        return self.safety.guard_front(allowed_exes, allowed_pid)

    def guard_click(self, x, y, allowed_exes, allowed_pid=None):
        self.safety.guard_click(x, y, allowed_exes, allowed_pid)

    # ---------------------------------------------------------------- gameplay evidence (TESTER-EVIDENCE-244)
    def _note_game(self, pid):
        """the BO7 this run launched or focused: kept for the evidence, with its real start time from Windows"""
        self.game_pid = pid
        if pid and pid != self.evidence_pid:
            self.evidence_pid = pid
            # 244b: start + image from Windows now; a real cod25-cod.exe goes into the pid ledger (proof after it closed)
            self.game_pid_start, self.game_image = EV.note_live(pid, "auto_tester_core") if EV else (None, None)
            self.game_end_t = None

    def _game_ended(self):
        """that BO7 closed or is gone: keep the end, and tell the pid ledger (a record can not claim a later end)"""
        self.game_end_t = self.game_end_t or time.time()
        if EV and self.evidence_pid:
            EV.note_gone(self.evidence_pid, self.game_pid_start, "auto_tester_core", self.game_end_t)

    def _evidence_gate(self, result, t_start, collected):
        """owner rule 12-07: PASS only with evidence from a real BO7 session, else UNVERIFIED; dry / no game = STATIC-OK.
        Only for a top-level run (a pack_test sub-run is covered by its parent's evidence). FAIL / STOPPED / INCOMPLETE stay."""
        if not self._gate_evidence or not str(result).startswith("PASS"):
            return result
        claims = any(s.get("type") in GAME_CLAIM_STEPS for s in self.steps) or bool(self.script.get("collect"))  # results = probe claim
        if self.dry:
            self.evidence = "STATIC-OK (dry run)"
            return "STATIC-OK (dry run: no game, no gameplay evidence; never counts as complete)"
        if not claims:
            self.evidence = "STATIC-OK (no game step)"
            return "STATIC-OK (no game step in this script; never counts as complete)"
        if EV is None:
            self.evidence = "UNVERIFIED: tools/bw_live_evidence.py missing"
            return "UNVERIFIED: tools/bw_live_evidence.py missing, gameplay evidence can not be checked"
        pid = self.evidence_pid or self.game_pid
        if pid and self.game_pid_start is None:
            self.game_pid_start, self.game_image = EV.note_live(pid, "auto_tester_core")   # still running: ask Windows now
        for src, name in ((LOG_FILE, "poi_reg.log"), (SMZ_LOG, "stock_mod_zones.log")):   # also when report is off
            dst = os.path.join(self.folder, name)
            if not os.path.isfile(dst) and os.path.isfile(src):
                try:
                    shutil.copy2(src, dst)
                except OSError as e:
                    self.log("evidence: could not copy %s: %s" % (name, e))
        here = os.path.normcase(os.path.abspath(self.folder))
        files = [("poi_reg.log", "poi"), ("stock_mod_zones.log", "smz")]
        files += [(os.path.basename(x), "shot") for x in self.shots
                  if x and os.path.normcase(os.path.dirname(os.path.abspath(x))) == here]
        files += [(c["as"], "result") for c in collected if c.get("copied")]
        EV.note_files(pid, self.game_pid_start, self.folder, files, "auto_tester_core")   # 244d: what this tester copied
        # 285: perf files were noted when measured (_keep_perf); listed here, never noted again
        files += [(n, "result") for n in getattr(self, "perf_files", None) or []
                  if pid == self.evidence_pid and os.path.isfile(os.path.join(self.folder, n))]
        ok, why = EV.write(self.folder, pid, self.game_pid_start, t_start, self.game_end_t or time.time(), files,
                           "auto_tester_core %s" % self.script.get("name"), image=self.game_image)
        self.evidence = EV.label(ok, why)
        self.log("EVIDENCE: %s (%s)" % (self.evidence, EV.EVIDENCE_FILE))
        return result if ok else "UNVERIFIED: " + "; ".join(why)

    # ---------------------------------------------------------------- game gone (TESTER-FALSEPASS-125)
    def _game_gone_now(self, when=""):
        """True once the BO7 this run launched or focused (self.game_pid) has no process any more and no close_game step
        ended it. The first time it is logged and noted as an INCOMPLETE reason. Dry runs and runs without a game: never."""
        if self.game_gone:
            return True
        if self.dry or not self.game_pid:
            return False
        if self.game_pid in game_pids():
            return False
        time.sleep(GONE_RECHECK_S)
        if self.game_pid in game_pids():
            return False
        self._game_ended()   # TESTER-EVIDENCE-244
        self.game_gone = "BO7 (pid %s) was gone %s at %s" % (self.game_pid, when or "before the end",
                                                          datetime.datetime.now().strftime("%H:%M:%S"))
        self.incomplete.append(self.game_gone[:200] + ", with no close_game step")
        self.log("GAME GONE: %s. Steps that need the game are skipped, no screenshots; the result can not be PASS"
                 % self.game_gone)
        return True

    # ---------------------------------------------------------------- log
    def log_size(self):
        try:
            return os.path.getsize(LOG_FILE)
        except OSError:
            return 0

    def read_log_from(self, pos):
        try:
            with open(LOG_FILE, "rb") as fh:
                fh.seek(pos)
                data = fh.read()
        except OSError:
            return pos, ""
        return pos + len(data), data.decode("utf-8", errors="replace")

    def smz_text(self):
        """PROBE-TOOLING-099: the whole stock_mod_zones.log of THIS BO7 start (StepFail when missing or stale)"""
        try:
            with open(SMZ_LOG, "rb") as fh:
                text = fh.read().decode("utf-8", errors="replace")
            mtime = os.path.getmtime(SMZ_LOG)
        except OSError as e:
            raise StepFail("no stock_mod_zones.log (%s)" % e)
        m = re.search(r"\bpid (\d+)\s*$", text.split("\n", 1)[0].strip())
        log_pid = int(m.group(1)) if m else None
        if self.game_pid and log_pid and log_pid != self.game_pid:
            raise StepFail("stale stock_mod_zones.log: it names pid %s, BO7 is pid %s" % (log_pid, self.game_pid))
        if not (self.game_pid and log_pid) and mtime < self.run_t0:
            raise StepFail("stale stock_mod_zones.log: written before this run started (pid unknown)")
        return text

    def start_pos(self, frm):
        size = self.log_size()
        if self.mark > size:  # log was overwritten by a new game start
            self.mark = 0
        return 0 if frm == "start" else self.mark

    # ---------------------------------------------------------------- steps
    def st_launch(self, st):
        if not self.dry and not self.launch_authorized:
            raise StepFail("BO7 launch refused: explicit owner authorization is required")
        timeout = float(st.get("timeout", 120))
        if game_pids():
            if st.get("if_running", "ok") == "ok":
                self._note_game((game_pids() or [None])[0])
                return "BO7 is already running (pid %s): not launched again" % self.game_pid
            raise StepFail("BO7 is already running; close it first (or use if_running: ok)")
        ls = launcher_windows()
        if ls and st.get("fresh_launcher") and not game_pids():
            # 12-06: a launcher left open for hours stuck at "Starting the game..." (no BO7 process). BO7 is not running
            # (checked above and here), so close every launcher copy and start a fresh one below.
            for w in ls:
                subprocess.run(["taskkill", "/PID", str(w[1]), "/F"], capture_output=True, timeout=20)
            time.sleep(3)
            ls = launcher_windows()
            self.log("fresh_launcher: closed the old Kronos launcher (BO7 was not running)")
        me_admin = bool(pid_elevated(os.getpid()))
        if ls and st.get("start_launcher") and me_admin and pid_elevated(ls[0][1]) is False:
            # Kronos started without admin cannot start its driver ("the driver needs admin rights"); when this run
            # is elevated, close that copy (BO7 is not running, checked above) and start our own elevated copy.
            subprocess.run(["taskkill", "/PID", str(ls[0][1]), "/F"], capture_output=True, timeout=20)
            time.sleep(2)
            ls = launcher_windows()
        if not ls and st.get("start_launcher"):
            exe = os.path.join(os.path.dirname(COD25), "KronosLauncher.exe")
            if not os.path.isfile(exe):
                raise StepFail("KronosLauncher.exe not found at %s" % exe)
            subprocess.Popen([exe], cwd=os.path.dirname(exe))
            end = time.time() + float(st.get("launcher_timeout", 60))
            while time.time() < end and not ls:
                time.sleep(2)
                ls = launcher_windows()
            time.sleep(3)                                # let the launcher finish drawing before the Play click
            ls = launcher_windows()
        if not ls:
            raise StepFail("no Kronos launcher window found (process name like 'KronosLauncher'); start it first")
        hwnd, pid, exe, title, rect = ls[0]
        if not pid_elevated(os.getpid()) and pid_elevated(pid) is not False:
            raise StepFail("the only Kronos launcher window (pid %d) runs as admin; Windows drops clicks from this "
                           "non-admin tool into it. Open our non-admin launcher, or start the Auto Tester as admin" % pid)
        # 12-06 AUTOTEST-ADMIN-001 (Claude 4): a non-admin launcher cancels the launch ("the driver needs admin rights"),
        # so a non-admin tester + non-admin launcher is a doomed click: fail fast with the owner-start instructions.
        # step option allow_nonadmin_launch:true keeps the old behaviour (e.g. the driver is already loaded).
        if not st.get("allow_nonadmin_launch"):
            from auto_tester_admin import launch_elevation_problem
            why = launch_elevation_problem(bool(pid_elevated(os.getpid())), pid_elevated(pid))
            if why:
                raise StepFail(why)
        self.check_security()
        if not bring_to_front(hwnd):
            self.stop("could not bring the Kronos launcher to the front (%r) - stopped" % title)
            raise StopRun(self.stop_reason)
        off = self.points.get("launcher_play_offset", [357, 643])
        l, t, r, b = window_rect(hwnd)
        if st.get("tab"):
            toff = self.points.get("launcher_tab_offset", [75, 132])
            tx, ty = l + int(toff[0]), t + int(toff[1])
            self.guard_click(tx, ty, (exe,), pid)
            do_click(tx, ty)
            self.log("clicked the launcher's Play tab at (%d,%d)" % (tx, ty))
            self.sleep(2)
        try:
            x, y, how = launcher_play_point((l, t, r, b), self.points)
        except ValueError as e:
            raise StepFail(str(e))
        if not st.get("skip_play_check"):
            why = play_button_problem([pixel_at(x - PLAY_CHECK_DX, y), pixel_at(x + PLAY_CHECK_DX, y)])
            if why:
                raise StepFail("Play button not where expected at (%d,%d) = %s: %s - nothing clicked. Fix "
                               "launcher_play_offset[0] / launcher_play_from_bottom in data/autotest/points.json" % (x, y, how, why))
        self.log("Play button at (%d,%d) = %s, pixel check ok" % (x, y, how))
        self.guard_click(x, y, (exe,), pid)
        t0 = time.time()
        old_mtime = os.path.getmtime(LOG_FILE) if os.path.isfile(LOG_FILE) else 0
        do_click(x, y)
        self.log("clicked Play on %r at (%d,%d)" % (title, x, y))
        while time.time() - t0 < timeout:
            self.sleep(1)
            ps = game_pids()
            if ps:
                self._note_game(ps[0])
                remember_launched_pid(ps[0])
                if self.game_pid_start is not None and self.game_pid_start >= t0 - 2:
                    self.launched_pid = ps[0]   # KINO-MENU-PATH-290b: started after our Play click
                else:
                    self.log("close_on_fail: BO7 pid %s start %s is not known to be after the Play click; it is not "
                             "treated as this run's own BO7 (never closed by close_on_fail)" % (ps[0], self.game_pid_start))
                break
        else:
            raise StepFail("%s did not start within %ds" % (GAME_EXE, timeout))
        # poi_reg.log is overwritten each launch: wait until it is new, then read it from the top
        while time.time() - t0 < timeout:
            if os.path.isfile(LOG_FILE) and os.path.getmtime(LOG_FILE) > old_mtime:
                break
            self.sleep(1)
        self.mark = 0
        return "BO7 started (pid %s) after %ds" % (self.game_pid, time.time() - t0)

    def st_focus_game(self, st):
        self.check_security()
        w = main_game_window()
        if not w:
            raise StepFail("no BO7 window (%s) found" % GAME_EXE)
        if not bring_to_front(w[0]) and not self._shell_esc_once(w[0]):
            hwnd, pid, exe, title = foreground()
            self.stop("BO7 did not come to the front (front: %r %s) - stopped" % (title, exe))
            raise StopRun(self.stop_reason)
        self._note_game(w[1])
        moved = to_main_monitor(w[0])
        if moved is False:
            raise StepFail("BO7 is on another monitor and can not be moved to the main one")
        return "BO7 window in front: %r %s%s" % (w[3], w[4], " (moved to the main monitor)" if moved else "")

    def _shell_esc_once(self, hwnd):
        """TESTER-AUTOCLOSE-308c: the front window is a Windows shell surface (Start / Search panel over BO7, W308 run 1):
        press Esc ONCE (it goes to that panel and closes it), log it, then try to bring BO7 to the front again. Any
        other front window: nothing is pressed. True = BO7 is in front now."""
        if self.dry or self.shell_esc_note is not None:
            return False
        _h, _pid, exe, title = foreground()
        if (exe or "").lower() not in SHELL_SURFACES:
            return False
        self.check_security()
        self.shell_esc_note = "front was %s (%r): pressed Esc once" % (exe, title)
        self.log("focus_game: " + self.shell_esc_note)
        do_key(VK["esc"])
        time.sleep(1.0)
        ok = bring_to_front(hwnd)
        self.shell_esc_note += ", BO7 in front after it" if ok else ", BO7 still not in front"
        self.log("focus_game: " + self.shell_esc_note)
        return ok

    def st_wait_log(self, st):
        rx = re.compile(st["regex"])
        fail_rx = re.compile(st.get("fail_on", "Com_ERROR")) if st.get("fail_on", "Com_ERROR") else None
        timeout = float(st.get("timeout", 60))
        if st.get("log", "game") == "smz":
            return self._wait_smz(st, rx, fail_rx, timeout)
        pos = self.start_pos(st.get("from", "mark"))
        buf = ""
        t0 = time.time()
        last_alive = t0
        while True:
            if self.log_size() < pos:  # overwritten (game restarted)
                pos, buf = 0, ""
            pos, text = self.read_log_from(pos)
            buf += text
            lines = buf.split("\n")
            buf = lines.pop()
            for ln in lines:
                if rx.search(ln):
                    return "found after %ds: %s" % (time.time() - t0, ln.strip()[:200])
                if fail_rx and fail_rx.search(ln):
                    raise StepFail("error line: %s" % ln.strip()[:200])
            if time.time() - t0 > timeout:
                raise StepFail("no /%s/ within %ds" % (st["regex"], timeout))
            if time.time() - last_alive > 3:
                last_alive = time.time()
                if self.game_pid and not game_pids():
                    raise StepFail("BO7 closed while waiting for /%s/" % st["regex"])
            self.sleep(0.5)

    def _wait_smz(self, st, rx, fail_rx, timeout):
        """wait_log on stock_mod_zones.log: re-read the whole (small) log until a line matches"""
        t0 = time.time()
        last_alive = t0
        while True:
            try:
                text = self.smz_text()
            except StepFail:
                if time.time() - t0 > timeout:
                    raise
                text = ""
            for ln in text.splitlines():
                if rx.search(ln):
                    return "found in stock_mod_zones.log after %ds: %s" % (time.time() - t0, ln.strip()[:200])
                if fail_rx and fail_rx.search(ln):
                    raise StepFail("error line in stock_mod_zones.log: %s" % ln.strip()[:200])
            if time.time() - t0 > timeout:
                raise StepFail("no /%s/ in stock_mod_zones.log within %ds" % (st["regex"], timeout))
            if time.time() - last_alive > 3:
                last_alive = time.time()
                if self.game_pid and not game_pids():
                    raise StepFail("BO7 closed while waiting for /%s/ in stock_mod_zones.log" % st["regex"])
            self.sleep(1)

    def st_check_log(self, st):
        rx = re.compile(st["regex"])
        smz = st.get("log", "game") == "smz"
        if smz:
            text = self.smz_text()
        else:
            _pos, text = self.read_log_from(self.start_pos(st.get("from", "mark")))
        hits = [ln for ln in text.splitlines() if rx.search(ln)]
        where = "stock_mod_zones.log" if smz else "the log"
        if st.get("expect", "present") == "absent":
            if hits:
                raise StepFail("%d line(s) that should not be there, first: %s" % (len(hits), hits[0].strip()[:200]))
            return "absent, as expected"
        if not hits:
            raise StepFail("no /%s/ in %s" % (st["regex"], where))
        return "%d line(s), last: %s" % (len(hits), hits[-1].strip()[:200])

    def st_mark(self, st):
        self.mark = self.log_size()
        return "log mark at byte %d" % self.mark

    def st_click(self, st):
        x, y, name, cal = self.point(st["at"], st.get("space"))
        if cal:
            raise StepFail("point %r is not calibrated yet (a guess). Use Calibrate point in the window, or set it "
                           "in data\\autotest\\points.json and remove \"calibrate\"" % name)
        n = int(st.get("clicks", 1))
        for k in range(n):
            self.guard_click(x, y, (GAME_EXE,))
            do_click(x, y, hover=bool(st.get("hover")))
            if k + 1 < n:
                self.sleep(float(st.get("interval", 0.4)))
        return "clicked %s at (%d,%d)%s" % (name, x, y, " x%d" % n if n > 1 else "")

    def st_scroll(self, st):
        """{"type":"scroll","at":"<point>","notches":-3}  mouse wheel over a point (negative = down)."""
        x, y, name, cal = self.point(st["at"], st.get("space"))
        if cal:
            raise StepFail("point %r is not calibrated yet (a guess)" % name)
        n = int(st.get("notches", -3))
        self.guard_click(x, y, (GAME_EXE,))
        do_scroll(x, y, n)
        return "scrolled %d at %s (%d,%d)" % (n, name, x, y)

    def st_key(self, st):
        vk = vk_of(st["name"])
        if vk is None:
            raise StepFail("unknown key %r" % st["name"])
        for k in range(int(st.get("times", 1))):
            self.guard_front((GAME_EXE,))
            do_key(vk, st.get("hold", 0.06))
            self.sleep(float(st.get("interval", 0.3)) if k + 1 < int(st.get("times", 1)) else 0)
        return "pressed %s" % st["name"]

    def st_perf(self, st):
        """Read-only measurement (no input): tools/bo7_perf_monitor.run for one process - RAM, VRAM, GPU%, CPU% and,
        with PresentMon (tools/third_party/PresentMon, needs this run to be elevated), FPS / 1% low / frame times.
        {"process": "cod25-cod", "seconds": 60, "label": "x", "graphics": "preset text", "require_fps": true}"""
        sys.path.insert(0, HERE)
        import bo7_perf_monitor as pm
        proc = str(st.get("process", pm.BO7_PROCESS))
        label = str(st.get("label", "autotest"))
        # FPS-SESSION-285c (Claude 9): the label names a folder under D:\zm_bo7_logs\perf and the run folder's
        # perf_<label>.* files: letters, digits, _ and - with single inner spaces ("FPS ${map}"); no dot, no path
        if not PERF_LABEL.fullmatch(label):
            raise StepFail("perf: label %r must be letters, digits, _ or - (single spaces between words; no dots, "
                           "no path)" % label)
        is_bo7 = proc.lower() == pm.BO7_PROCESS
        watch = is_bo7 and not self.dry and IS_WIN
        fg, stop_fg, game_pid, held = [], threading.Event(), None, 0.0
        if watch:   # FPS-CAP-330 (a): BO7 to the front at the phase start (focus_game path, incl. the shell-surface Esc)
            self.check_security()   # the same gate _one gives a focus_game step (security, idle, screen, remote)
            t_gate = time.time()
            self.safety.wait_input_ok(None, self.log)
            held = time.time() - t_gate
            self.log("perf %s: %s" % (label, self.st_focus_game({})))
            w = main_game_window()
            game_pid = w[1] if w else None
            self.log("perf %s: front at start: %s" % (label, self._fg_text()))

            def _sample():
                while not stop_fg.is_set():
                    _h, pid, _exe, title = foreground()
                    fg.append((time.time(), pid, title))
                    stop_fg.wait(PERF_FG_EVERY_S)
            threading.Thread(target=_sample, daemon=True).start()
        t_measure = time.time()
        try:
            res = pm.run(proc, int(st.get("seconds", 60)), float(st.get("interval", 1.0)), label,
                         pm.DEFAULT_OUT, st.get("graphics"))
        finally:
            stop_fg.set()
        invalid = []
        if watch:
            self.log("perf %s: front at end: %s (%d foreground samples)" % (label, self._fg_text(), len(fg)))
            invalid = perf_phase_invalid(res.get("frames"), list(fg), self.evidence_pid or game_pid)
            if held > PERF_GATE_HOLD_S:   # the phase window is timed by the game: a late start measures the wrong phase
                invalid.append("measurement started %.0f s late (input gate held it)" % held)
            if invalid:
                self.perf_invalid.append(("%s: %s" % (label, "; ".join(invalid)))[:240])
        if not res.get("ok"):
            raise StepFail("perf: " + str(res.get("error")))
        # FPS-SESSION-285: pm.run picks the process by NAME; for BO7 it must be THIS run's BO7 pid, else the frame times
        # belong to another game start and are not counted
        if (proc.lower() == pm.BO7_PROCESS and self.evidence_pid and res.get("pid")
                and int(res["pid"]) != int(self.evidence_pid)):
            raise StepFail("perf: measured pid %s is not this run's BO7 pid %s -> %s"
                           % (res.get("pid"), self.evidence_pid, res.get("out_dir")))
        self._keep_perf(res, proc.lower() == pm.BO7_PROCESS, t_measure)
        f, r = res.get("frames") or {}, res.get("resources") or {}
        ws = (r.get("working_set_mb") or {}).get("avg")
        if f.get("fps_status") == "MEASURED":
            msg = ("%s: %.1f avg FPS, %.1f 1%% / %s 0.1%% low, frame time avg %.2f / p99 %.2f ms, %d frames, RAM %s MB -> %s"
                   % (proc, f["avg_fps"], f["low_1pct_fps"],
                      "%.1f" % f["low_0_1pct_fps"] if f.get("low_0_1pct_fps") is not None else "n/a",
                      f["frametime_avg_ms"], f["frametime_p99_ms"],
                      f["frames"], ws, res["out_dir"]))
        else:
            msg = "%s: FPS UNAVAILABLE (%s), RAM %s MB -> %s" % (proc, (f.get("reason") or "")[:160], ws, res["out_dir"])
            if st.get("require_fps"):
                raise StepFail("perf: " + msg)
        if res.get("exited_during_run"):
            raise StepFail("perf: %s exited during the measurement -> %s" % (proc, res["out_dir"]))
        if invalid:   # FPS-CAP-330 (a): files kept, the phase is not a valid measurement and the run can not PASS
            return "INVALID (%s) - %s" % ("; ".join(invalid), msg)
        return msg

    @staticmethod
    def _fg_text():
        _h, pid, exe, title = foreground()
        return "%r pid %s %s" % (str(title)[:80], pid, exe)

    def _keep_perf(self, res, is_bo7, t_measure=None):
        """FPS-SESSION-285: summary.json AND the frame times themselves (PresentMon's presentmon.csv) are copied into the
        run folder as perf_<label>.json / perf_<label>.csv, and for this run's BO7 their sha256 goes into the pid ledger
        NOW, at measurement time (bw_live_evidence rule 6). _evidence_gate lists them as results WITHOUT noting them a
        second time, so a file edited between the measurement and the end of the run is not laundered into the ledger.
        Only files noted here are listed (another process's numbers stay out of the evidence).
        285c (Claude 9): a file is noted only when it was written by THIS measurement (write time at or after
        t_measure), the CSV only when PresentMon really gave frames (fps_status MEASURED), and only for a plain label
        whose files stay inside the run folder: a stale or planted presentmon.csv in a re-used folder is not perf."""
        kept = getattr(self, "perf_files", None)
        if kept is None:
            kept = self.perf_files = []
        lab = str(res.get("label") or "autotest")
        measured = ((res.get("frames") or {}).get("fps_status") == "MEASURED")
        here = os.path.normcase(os.path.realpath(self.folder))
        for src, name in (("summary.json", "perf_%s.json" % lab), ("presentmon.csv", "perf_%s.csv" % lab)):
            dst = os.path.join(self.folder, name)
            sp = os.path.join(str(res.get("out_dir") or ""), src)
            if not PERF_LABEL.fullmatch(lab) or os.path.normcase(os.path.dirname(os.path.realpath(dst))) != here:
                continue
            try:
                fresh = t_measure is None or os.path.getmtime(sp) >= t_measure - 1.0
                shutil.copy2(sp, dst)
            except (OSError, KeyError):
                continue
            if src == "presentmon.csv" and not measured:
                fresh = False                       # PresentMon gave no frames: whatever CSV is there is not this one
            if fresh and is_bo7 and EV and self.evidence_pid and self.game_pid_start is not None:
                # 285b: ledger kind "perf" is written ONLY here (the gate notes copied logs / results as "result"),
                # so the summary can tell a measured frame-time file from anything noted later
                EV.note_file(self.evidence_pid, self.game_pid_start, dst, "auto_tester_core perf", "perf")
                if name not in kept:
                    kept.append(name)

    def st_look(self, st):
        """12-01 Test Everything: turn the view (relative mouse moves, no buttons), front window checked each move"""
        dx, dy = int(st.get("dx", 0)), int(st.get("dy", 0))
        n = max(1, min(200, int(st.get("steps", 20))))
        for k in range(n):
            self.guard_front((GAME_EXE,))
            t0 = INPUT_TRACKER.begin()
            try:
                user32.mouse_event(0x0001, int(dx * (k + 1) / n) - int(dx * k / n),
                                   int(dy * (k + 1) / n) - int(dy * k / n), 0, 0)  # MOVE (relative)
            finally:
                INPUT_TRACKER.end(t0)
            self.sleep(0.02)
        return "looked dx %d dy %d" % (dx, dy)

    def st_hand(self, st):
        """12-04 hand control: simple orders out of data\\autotest\\hand\\cmd.txt, one per line, for at most `timeout` s. Only
        "click X Y", "move X Y", "wheel N", "key NAME", "shot NAME", "wait S", "done". Every order goes through the same checks as the other steps: only
        inside the BO7 window, only while it is in front. Answers: hand\\out.txt
        TESTER-HAND-BUTTON-125b (Claude 10), all optional:
          "text"      what the owner should do (out.txt "SAY ..." and the DONE window)
          "min_s"     a 'done' sooner than this many seconds after the step started is answered "EARLY n s left" and ignored
          "until_log" regex: the step ends OK by itself as soon as the game log shows it after the mark (e.g. the match line)
          "button"    true: opens tools\\bw_hand_button.pyw, the owner's big DONE button (it only writes 'done' into cmd.txt),
                      and closes it when the step ends"""
        d = HAND_DIR
        os.makedirs(d, exist_ok=True)
        cmd, out = os.path.join(d, "cmd.txt"), os.path.join(d, "out.txt")
        if os.path.exists(cmd):
            os.remove(cmd)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("READY %s\n" % self.folder)
        limit = min(1800.0, float(st.get("timeout", 600)))
        min_s = max(0.0, min(limit, float(st.get("min_s", 0) or 0)))   # TESTER-HAND-BUTTON-125b
        text = str(st.get("text") or "")
        until = re.compile(st["until_log"]) if st.get("until_log") else None
        t_hand = time.time()
        end, n = t_hand + limit, 0
        last_alive = t_hand
        log_pos, log_buf, last_log = self.start_pos(st.get("from", "mark")), "", 0.0

        def say(s):
            with open(out, "a", encoding="utf-8") as fh:
                fh.write(s + "\n")
        if text:
            say("SAY " + text)
        if min_s:
            say("WAIT 'done' is taken after %ds" % min_s)
        btn = self._hand_button(d, text, min_s, limit) if st.get("button") and not self.dry else None
        try:
            return self._hand_loop(st, cmd, say, t_hand, end, limit, min_s, until, log_pos, log_buf, last_log, last_alive)
        finally:
            if btn is not None:
                self._close_hand_button(btn)

    def _hand_loop(self, st, cmd, say, t_hand, end, limit, min_s, until, log_pos, log_buf, last_log, last_alive):
        n = 0
        while time.time() < end:
            if time.time() - last_alive > 2:  # TESTER-FALSEPASS-125: the game must still be there
                last_alive = time.time()
                if self._game_gone_now("during the hand step"):
                    say("GONE " + self.game_gone)
                    raise StepIncomplete("BO7 closed during the hand step (after %ds, %d orders): %s"
                                         % (time.time() - t_hand, n, self.game_gone))
            if until is not None and time.time() - last_log >= 1.0:  # TESTER-HAND-BUTTON-125b: ends by itself on the log line
                last_log = time.time()
                if self.log_size() < log_pos:  # overwritten (game restarted)
                    log_pos, log_buf = 0, ""
                log_pos, txt = self.read_log_from(log_pos)
                parts = (log_buf + txt).split("\n")
                log_buf = parts.pop()
                hit = next((ln for ln in parts if until.search(ln)), None)
                if hit:
                    say("MATCH " + hit.strip()[:200])
                    return "the game log shows /%s/ after %ds (%d orders): %s" % (
                        st["until_log"], time.time() - t_hand, n, hit.strip()[:160])
            if not os.path.exists(cmd):
                self.sleep(0.25)
                continue
            self.sleep(0.1)
            with open(cmd, encoding="utf-8") as fh:
                lines = fh.read().split("\n")
            os.remove(cmd)
            for ln in lines:
                w = ln.split()
                if not w:
                    continue
                n += 1
                if w[0] == "done":
                    left = min_s - (time.time() - t_hand)
                    if left > 0:  # TESTER-HAND-BUTTON-125b: not before min_s
                        say("EARLY %d s left" % (int(left) + 1))
                        continue
                    say("DONE")
                    return "%d orders" % n
                try:
                    if w[0] in ("click", "move"):
                        x, y = int(w[1]), int(w[2])
                        self.guard_click(x, y, (GAME_EXE,))
                        if w[0] == "click":
                            do_click(x, y, hover=True)
                        else:
                            user32.SetCursorPos(x, y)
                    elif w[0] == "wheel":
                        self.guard_front((GAME_EXE,))
                        t0 = INPUT_TRACKER.begin()
                        try:
                            user32.mouse_event(0x0800, 0, 0, int(w[1]) * 120, 0)
                        finally:
                            INPUT_TRACKER.end(t0)
                    elif w[0] == "key":
                        self.st_key({"name": w[1]})
                    elif w[0] == "wait":
                        self.sleep(min(30.0, float(w[1])))
                    elif w[0] == "shot":
                        say("SHOT " + self.st_screenshot({"name": w[1]}) + " " + self.shots[-1])
                        continue
                    else:
                        say("BAD " + ln)
                        continue
                    say("OK " + ln)
                except (StepFail, ValueError, IndexError) as e:
                    say("NO %s: %s" % (ln, e))
        say("TIMEOUT")
        raise StepIncomplete("time is over after %ds with no 'done' (no hand-back), %d orders" % (limit, n))

    def _hand_button(self, hand_dir, text, min_s, limit):
        """TESTER-HAND-BUTTON-125b: the owner's DONE window (a separate process that only writes 'done' into hand\\cmd.txt)"""
        tool = os.path.join(HERE, "bw_hand_button.pyw")
        if not os.path.isfile(tool):
            self.log("hand: no DONE window (tools\\bw_hand_button.pyw missing): 'done' goes into %s" % os.path.join(hand_dir, "cmd.txt"))
            return None
        args = [sys.executable, tool, "--hand-dir", hand_dir, "--text", text, "--min-s", "%g" % min_s,
                "--deadline-s", "%g" % (limit + 30), "--title", "Auto Tester - hand back (%s)" % self.script.get("name", "")]
        try:
            p = subprocess.Popen(args, creationflags=NOWIN)   # the packaged exe reruns it as '<exe> --bw-run' (bw_paths)
        except OSError as e:
            self.log("hand: the DONE window did not start (%s): 'done' goes into %s" % (e, os.path.join(hand_dir, "cmd.txt")))
            return None
        self.log("hand: DONE window open%s" % (" (DONE is taken after %ds)" % min_s if min_s else ""))
        return p

    @staticmethod
    def _close_hand_button(p):
        try:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=5)
        except Exception:  # noqa: BLE001 - a window that is already gone is fine
            pass

    def st_wait(self, st):
        self.sleep(float(st.get("s", 1)))
        return "waited %ss" % st.get("s", 1)

    def st_screenshot(self, st, auto=False):
        name = re.sub(r"[^\w\-]+", "_", str(st.get("name") or "shot"))
        if self._game_gone_now("before screenshot %s" % name):  # TESTER-FALSEPASS-125
            raise StepSkip("no screenshot: %s" % self.game_gone)
        path = os.path.join(self.folder, "%02d_%s.png" % (len(self.shots) + 1, name))
        full, small = save_screenshot(path)
        self.shots.append(full)
        if EV and self.evidence_pid:   # TESTER-EVIDENCE-244c: the ledger keeps this picture's sha256 from capture time
            EV.note_shot(self.evidence_pid, self.game_pid_start, full, "auto_tester_core")
        self.emit("shot", path=full, small=small)
        return "saved %s" % os.path.basename(full)

    def st_pack_test(self, st):
        """MAP PACK TEST: tools\\bo7_test_runner.py's whole plan, under this run's Safety"""
        import bo7_test_runner as TR
        plan = TR.make_plan(**TR.plan_args(st))
        dry = str(st.get("dry_run", "")).strip().lower() in ("1", "true", "yes", "on")
        self.log("map pack test %s on %s (%s row %s)%s -> %s" % (plan["key"], plan["host"], plan["mode"], plan["row"],
                                                                  " DRY RUN" if dry else "", plan["out"]))
        res = TR.run(plan, dry_run=dry, log=self.log, safety=self.safety,
                     launch_authorized=(dry or self.launch_authorized),
                     on_shot=lambda full, small=None: self.emit("shot", path=full, small=small))
        self.pack_results.append({"key": plan["key"], "verdict": res.get("verdict"), "out": plan["out"],
                                  "report": res.get("report"), "results_json": res.get("results_json")})
        if self.safety.stopped():
            raise StopRun(self.safety.reason)
        detail = "verdict %s; match %s; end %s; self-test %s%s" % (
            res.get("verdict"), res.get("match"), res.get("end") or "-", res.get("selftest") or "none",
            "; report " + res["report"] if res.get("report") else "")
        if str(res.get("verdict", "")).startswith(("PASS", "DRY-RUN")) and "would stop" not in res.get("verdict", ""):
            return detail
        raise StepFail(detail + ("; error: " + res["error"] if res.get("error") else ""))

    def st_overnight(self, st):
        """OVERNIGHT ALL-MAPS / wall pieces on every host: tools\\overnight_tester.py under this run's Safety"""
        import overnight_tester as OT
        cfg = OT.config(st)
        dry = str(st.get("dry_run", "")).strip().lower() in ("1", "true", "yes", "on")
        rep = OT.run(cfg, dry_run=dry, log=self.log, safety=self.safety,
                     launch_authorized=(dry or self.launch_authorized),
                     on_shot=lambda full, small=None: self.emit("shot", path=full, small=small))
        self.pack_results.append({"overnight": rep.get("run_id"), "summary": rep.get("summary_line"),
                                  "report": rep.get("report")})
        if self.safety.stopped():
            raise StopRun(self.safety.reason)
        detail = rep.get("summary_line", "") + ("; report " + rep["report"] if rep.get("report") else "")
        if dry or rep.get("finished"):
            return detail
        raise StepFail(detail)

    def st_check_pixel(self, st):
        x, y, name, cal = self.point(st["at"])
        want = st["rgb"]
        tol = int(st.get("tol", 30))
        expect = st.get("expect", True)
        t0 = time.time()
        while True:
            got = pixel_at(x, y)
            match = all(abs(int(a) - int(b)) <= tol for a, b in zip(got, want))
            if match == bool(expect):
                return "pixel %s (%d,%d) = %s (%s %s)" % (name, x, y, got, "matches" if match else "differs", want)
            if time.time() - t0 >= float(st.get("timeout", 0)):
                raise StepFail("pixel %s (%d,%d) = %s, wanted %s%s" % (name, x, y, got, "" if expect else "not ", want))
            self.sleep(0.5)

    def st_switch(self, st):
        name = str(st["name"])
        if not re.fullmatch(r"[a-z0-9]+", name):
            raise StepFail("bad switch name %r" % name)
        tool = os.path.join(HERE, name + "_switch.py")
        if not os.path.isfile(tool):
            raise StepFail("no tools\\%s_switch.py" % name)
        args = [str(st.get("state", "status"))] + [str(a) for a in (st.get("args") or [])]
        py = sys.executable
        if os.path.basename(py).lower() == "pythonw.exe":
            cand = os.path.join(os.path.dirname(py), "python.exe")
            py = cand if os.path.isfile(cand) else py
        r = subprocess.run([py, tool] + args, capture_output=True, text=True, timeout=120, creationflags=NOWIN)
        out = (r.stdout + r.stderr).strip()
        self.log("%s_switch %s -> %s" % (name, " ".join(args), out.replace("\n", " | ")[:400]))
        if r.returncode != 0:
            raise StepFail("%s_switch.py %s failed (%d): %s" % (name, " ".join(args), r.returncode, out[:300]))
        return (out.splitlines() or ["ok"])[0][:200]

    def st_close_game(self, st):
        ws = game_windows()
        pids = game_pids()
        if not pids:
            return "BO7 is not running"
        for w in ws:
            user32.PostMessageW(w[0], WM_CLOSE, 0, 0)
        t0 = time.time()
        timeout = float(st.get("timeout", 30))
        while time.time() - t0 < timeout:
            self.sleep(1)
            if not game_pids():
                self._game_ended()
                self.game_pid = None
                return "BO7 closed after %ds" % (time.time() - t0)
        if st.get("force", True):
            for pid in game_pids():
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=NOWIN)
            time.sleep(3)
            if not game_pids():
                self._game_ended()
                self.game_pid = None
                return "BO7 did not close in %ds; process ended" % timeout
        raise StepFail("BO7 still running after %ds" % timeout)

    # ---------------------------------------------------------------- dry run
    def describe(self, st):
        """(text, point or None, calibrate flag) - no input, no waiting"""
        t = st["type"]
        if t == "pack_test":
            try:
                import bo7_test_runner as TR
                p = TR.make_plan(**TR.plan_args(st))
                return ("map pack test: %s %s key %s on %s (%s row %s), watch %.1f min, after=%s%s -> %s" % (
                    p["kind"], p.get("bundle") or p.get("project"), p["key"], p["host"], p["mode"], p["row"],
                    p["minutes"], p["after"], ", handoff " + p["handoff"] if p.get("handoff") else "", p["out"]),
                    None, False)
            except (Exception, SystemExit) as e:  # noqa: BLE001
                return "map pack test (plan not ready: %s)" % e, None, False
        if t == "overnight":
            try:
                import overnight_tester as OT
                cfg = OT.config(st)
                b = OT.pick_bundle(cfg, log=lambda s: None)
                n = len(OT.map_entries(OT.bundle_info(b), cfg))
                return ("overnight %s: bundle %s, %d map(s), %.0f min per map, %.1f h overall, after=%s, apply=%s" % (
                    cfg["plan"], b, n, cfg["minutes"], cfg["hours"], cfg["after"], cfg["apply"]), None, False)
            except (Exception, SystemExit) as e:  # noqa: BLE001
                return "overnight (plan not ready: %s)" % e, None, False
        if t in ("click", "check_pixel"):
            x, y, name, cal = self.point(st["at"], st.get("space"))
            extra = " x%d" % int(st.get("clicks", 1)) if int(st.get("clicks", 1)) > 1 else ""
            extra += " (hover)" if st.get("hover") else ""
            txt = "%s %s at screen (%d,%d)%s%s" % (t, name, x, y, extra, "  [NOT CALIBRATED: will refuse]" if cal else "")
            return txt, (x, y, name), cal
        if t == "launch":
            off = self.points.get("launcher_play_offset", [357, 643])
            tab = ("Play tab at L+%d,T+%d, then " % tuple(self.points.get("launcher_tab_offset", [75, 132]))
                   if st.get("tab") else "")
            ls = launcher_windows() if IS_WIN else []
            if ls:
                try:
                    px, py, how = launcher_play_point(ls[0][4], self.points)
                except ValueError as e:
                    return ("launch: front %r (%s pid %d): %s" % (ls[0][3], ls[0][2], ls[0][1], e), None, False)
                return ("launch: front %r (%s pid %d), click %sPlay at (%d,%d) = %s (pixel-checked first)" % (
                    ls[0][3], ls[0][2], ls[0][1], tab, px, py, how), (px, py, "launcher Play"), False)
            return ("launch: front the Kronos launcher, click %sPlay at window left+%d, bottom-%d (no launcher window now)" % (
                tab, off[0], int(self.points.get("launcher_play_from_bottom", LAUNCHER_PLAY_FROM_BOTTOM))), None, False)
        return self.label(st) + ("" if t in ("click",) else "  " + json.dumps(
            {k: v for k, v in st.items() if k not in ("type", "label")})), None, False

    def dry_run(self):
        rows = []
        for part, steps in (("steps", self.steps), ("finally", self.final)):
            for i, st in enumerate(steps):
                txt, pt, cal = self.describe(st)
                if "when" in st and str(st["when"]).strip().lower() in ("", "0", "false", "no", "off", "none"):
                    txt, pt = "(skipped, when=%s) %s" % (st["when"], txt), None
                if st.get("optional"):
                    txt += "  (optional)"
                rows.append((part, i, txt, pt, cal))
        return rows

    # ---------------------------------------------------------------- main loop
    def run(self):
        """TESTER-AUTOCLOSE-308c: _run_body + an unexpected error / Ctrl+C (not a step fail) still closes the BO7 this
        run launched (unless the owner stopped it). TESTER-HEARTBEAT-397: busy for the whole run, idle after."""
        heartbeat().set("busy", self.script.get("name", "script"))
        try:
            return self._run_body()
        except BaseException as e:
            if self.close_launched_note is None and self._close_launched_wanted("ERROR"):
                self.close_launched_note = self._close_launched("unexpected error: %s" % type(e).__name__)
                try:
                    self.log("close_launched: " + self.close_launched_note)
                except Exception:   # noqa: BLE001 - never hide the original error
                    pass
            try:   # PERF-LIVE-RUNS: AFTER closing BO7 (Claude 9: the stop may wait up to 120 s); the watcher also
                self._run_perf_stop()   # ends by itself when BO7 or this tester (--parent-pid) is gone
            except BaseException:   # noqa: BLE001 - never hide the original error
                pass
            raise
        finally:
            heartbeat().set("idle")

    def _run_body(self):
        requires_live = any(s.get("type") in INPUT_STEPS for s in self.steps)
        if not self.dry and requires_live and not self.launch_authorized:
            message = "live game interaction refused: explicit owner authorization is required"
            self.log("AUTHORIZATION REQUIRED: " + message)
            self.emit("done", result="AUTHORIZATION REQUIRED", folder=None)
            return "AUTHORIZATION REQUIRED"
        name = self.script.get("name", "script")
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.folder = self._folder_wanted or os.path.join(RESULTS_ROOT, "%s_%s" % (
            stamp, re.sub(r"[^\w\-]+", "_", name)))
        os.makedirs(self.folder, exist_ok=True)
        self.mark = self.log_size()
        allsteps = [(i, self.label(s)) for i, s in enumerate(self.steps)] + \
                   [(len(self.steps) + i, "finally: " + self.label(s)) for i, s in enumerate(self.final)]
        self.emit("begin", steps=allsteps, folder=self.folder)
        self.log("script %s  vars %s  -> %s" % (name, json.dumps(self.vars), self.folder))
        watching = self._own_safety and self.safety.watch_esc()
        self.archive_note_start = None if self.dry else archive_results("before_" + name)   # RESULTS-ARCHIVE: a results.json from an earlier match
        self._run_perf_start(name)   # PERF-LIVE-RUNS (owner #5): FPS / frame times for the whole run
        result = "PASS"
        t_start = time.time()
        idx = 0
        try:
            # TESTER-PREFLIGHT-170: before the input gate, fail fast. Top-level runs only: a sub-run (pack_test clicks)
            # shares its parent's Safety and may legitimately find the launcher open on a retry.
            if not self.dry and IS_WIN and self._own_safety:
                live = any(x.get("type") in LAUNCH_STEPS for x in
                           list(self.script.get("steps") or []) + list(self.script.get("finally") or []))
                # only a script that starts BO7 asks Windows about admin / processes; others just get the script check
                pf = preflight_problems(self.script, bool(pid_elevated(os.getpid())) if live else True,
                                        bool(game_pids()) if live else False, [pid_elevated(x) for x in launcher_pids()] if live else [])
                if pf:
                    self.stop("PREFLIGHT: " + pf[0])
                    raise StopRun("PREFLIGHT: " + " | ".join(pf))
            if not self.dry and any(s.get("type") in INPUT_STEPS for s in self.steps):
                why_not = (owner_session_reason(game_pids()) or live_auth_reason()) if IS_WIN else None
                if why_not:
                    self.stop(why_not)
                    raise StopRun(why_not)
                self.safety.wait_input_ok(None, self.log)  # session gate: idle, screen, remote (game may be closed)
            for idx, st in enumerate(self.steps):
                if "when" in st and str(st["when"]).strip().lower() in ("", "0", "false", "no", "off", "none"):
                    self.emit("step", i=idx, status="skip", detail="skipped (when = %s)" % st["when"])
                    self.records.append({"i": idx, "label": self.label(st), "status": "skip"})
                    continue
                ok = self._one(idx, st)
                if not ok and not st.get("optional"):
                    result = "FAIL"
                    break
                if not ok:
                    result = "PASS (optional steps failed)" if result == "PASS" else result
        except StopRun as e:
            result = "STOPPED"
            self.records.append({"i": idx, "label": self.label(self.steps[idx]), "status": "stopped",
                                 "detail": str(e)})
            self.emit("step", i=idx, status="fail", detail="STOPPED: %s" % e)
            self.log("STOPPED: %s" % e)
        if result in ("PASS", "PASS (optional steps failed)"):  # 125 v2 (Claude 9): BO7 died DURING the last step
            self._game_gone_now("at the end of the run (after the last step)")   # no-op without a game / after close_game
        if result in ("PASS", "PASS (optional steps failed)") and self.incomplete:  # TESTER-FALSEPASS-125: never PASS
            result = "INCOMPLETE: " + "; ".join(self.incomplete)
        result = perf_run_result(result, self.perf_invalid)   # FPS-CAP-330 (a): an INVALID perf phase is never PASS
        if result == "FAIL" and self.script.get("close_on_fail") is True and not self.dry:   # KINO-MENU-PATH-290
            self.close_on_fail_note = self._close_on_fail()
            self.log("close_on_fail: " + self.close_on_fail_note)
        if self._close_launched_wanted(result):   # TESTER-AUTOCLOSE-308c (W308: an automatic STOP left BO7 running)
            self.close_launched_note = self._close_launched("end of run: %s" % result)
            self.log("close_launched: " + self.close_launched_note)
        # finally: always (switch off etc.); never input
        self._phase_final = True
        if watching:
            self.safety.end_watch()
        for k, st in enumerate(self.final):
            self._one(len(self.steps) + k, st, final=True)
        for k in range(idx + 1, len(self.steps)):
            self.emit("step", i=k, status="skip", detail="")
        self.run_perf = self._run_perf_stop()
        self.archive_note_end = None if self.dry else archive_results(name)   # RESULTS-ARCHIVE: this run's match results
        result = self._finish(result, t_start)
        return result

    RUN_PERF_WAIT_S = 120   # window 30 s + PresentMon stop (30 s) + the table

    def _run_perf_start(self, name):
        """PERF-LIVE-RUNS: a top-level, non-dry run that starts BO7 (or "run_perf": true) also starts
        tools/bw_run_perf.py watch into <run folder>/run_perf (own PresentMon session "BwRunPerf", read-only, its own
        process). "run_perf": false switches it off. ETW needs this elevated tester; elsewhere FPS stays UNAVAILABLE."""
        self.run_perf_proc, self.run_perf = None, None
        want = self.script.get("run_perf")
        live = any(x.get("type") in LAUNCH_STEPS for x in list(self.script.get("steps") or []) + list(self.script.get("finally") or []))
        if self.dry or not self._own_safety or want is False or not (want is True or live):
            return
        tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bw_run_perf.py")
        lab = (re.sub(r"[^A-Za-z0-9_\-]+", "_", str(name)) or "run")[:40]
        self.run_perf_dir = os.path.join(self.folder, "run_perf")
        self.run_perf_stopfile = os.path.join(self.run_perf_dir, "STOP")
        try:
            os.makedirs(self.run_perf_dir, exist_ok=True)
            self.run_perf_log = open(os.path.join(self.run_perf_dir, "watch.log"), "w", encoding="utf-8")
            self.run_perf_proc = subprocess.Popen(
                [sys.executable, tool, "watch", "--label", lab, "--out", self.run_perf_dir, "--stop-file", self.run_perf_stopfile,
                 "--parent-pid", str(os.getpid())],
                stdout=self.run_perf_log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.log("run_perf: watching BO7 frame times -> %s" % self.run_perf_dir)
        except (OSError, ValueError) as e:
            self.run_perf_proc = None
            self.log("run_perf: not started (%s): FPS UNAVAILABLE for this run" % e)

    def _run_perf_stop(self):
        """stop file -> the watcher ends after its current window and writes results.json + perf_table.md"""
        p = getattr(self, "run_perf_proc", None)
        if p is None:
            return getattr(self, "run_perf", None)
        self.run_perf_proc = None                     # once only (the error path in run() may call it too)
        try:
            open(self.run_perf_stopfile, "w").close()
            p.wait(timeout=self.RUN_PERF_WAIT_S)
        except subprocess.TimeoutExpired:
            p.kill()
            self.log("run_perf: watcher did not stop in %d s, killed" % self.RUN_PERF_WAIT_S)
        except OSError as e:
            self.log("run_perf: %s" % e)
        finally:
            lg = getattr(self, "run_perf_log", None)   # Claude 9 nit 2: the watch.log handle is closed
            if lg is not None:
                lg.close()
                self.run_perf_log = None
        res = os.path.join(self.run_perf_dir, "results.json")
        try:
            with open(res, encoding="utf-8") as fh:
                run = (json.load(fh).get("run") or {})
        except (OSError, ValueError):
            self.log("run_perf: no results.json: FPS UNAVAILABLE for this run")
            self.run_perf = {"fps_status": "UNAVAILABLE", "reason": "the watcher wrote no results.json"}
            return self.run_perf
        keys = ("fps_status", "frames", "avg_fps", "low_1pct_fps", "low_0_1pct_fps", "frametime_p95_ms", "frametime_p99_ms",
                "frametime_max_ms", "stutters_over_50ms", "windows_used", "windows_capped", "windows_unavailable")
        out = {k: run.get(k) for k in keys}
        out["table"] = "run_perf/perf_table.md"
        self.log("run_perf: %s" % json.dumps(out))
        self.run_perf = out
        return out

    def _close_on_fail(self):
        """KINO-MENU-PATH-290 (b): after a FAIL, close the BO7 this run started (only that pid). Never runs after an owner
        STOP (result STOPPED) and never touches a BO7 the run did not start (the owner's). Returns what happened."""
        pid = self.launched_pid
        if not pid:
            return "not closed: this run did not start BO7 (a BO7 it did not start is never touched)"
        if self.stop_event.is_set():
            return "owner STOP: BO7 pid %d left as it is" % pid
        state = self._bo7_pid_state(pid)
        if state == "unknown":
            return "UNKNOWN: tasklist failed; BO7 pid %d not closed and not reported gone: the owner checks" % pid
        if state == "gone":
            if pid == self.evidence_pid:
                self._game_ended()
            self.game_pid = None
            return "BO7 pid %d was already gone" % pid
        t0 = time.time()
        try:
            for w in game_windows():
                if w[1] == pid:
                    close_window(w[0])
            limit = float(self.script.get("close_on_fail_s", 40))
            while time.time() - t0 < limit:
                self.sleep(1)
                state = self._bo7_pid_state(pid)
                if state == "gone":
                    break
            else:
                kill_pid(pid)
                time.sleep(3)
                state = self._bo7_pid_state(pid)
        except StopRun:
            return "owner STOP while closing: BO7 pid %d left as it is" % pid
        if state == "unknown":
            return "UNKNOWN: tasklist failed after WM_CLOSE / taskkill; BO7 pid %d may still run: the owner checks" % pid
        if state == "running":
            return "BO7 pid %d STILL RUNNING after WM_CLOSE and taskkill: the owner has to close it" % pid
        if pid == self.evidence_pid:
            self._game_ended()
        self.game_pid = None
        return "BO7 pid %d closed after the FAIL (%ds)" % (pid, time.time() - t0)

    def _close_launched_wanted(self, result):
        """TESTER-AUTOCLOSE-308c: a top-level live run whose own launch step started BO7. Forced (elevated runner / serve)
        = every result; the script key decides next; default = only after an automatic STOP or an error / Ctrl+C"""
        if self.dry or not self._own_safety or not self.launched_pid:
            return False
        if self._close_launched_force is not None:
            return bool(self._close_launched_force)
        if "close_launched" in self.script:
            return self.script.get("close_launched") is True
        return result in ("STOPPED", "ERROR")

    def _close_launched(self, why):
        """TESTER-AUTOCLOSE-308c: close the BO7 THIS run launched, after any result except an owner STOP. Only that pid and
        only while its full image path is <COD25>\\cod25-cod.exe (a reused pid is never touched). Waits with time.sleep:
        Runner.sleep raises once the (automatic) stop event is set, which is why W308 could not close. Never raises."""
        pid = self.launched_pid
        if not pid:
            return "not closed: this run did not start BO7 (a BO7 it did not start is never touched)"
        if self.safety.owner_event.is_set():
            return "owner STOP: BO7 pid %d left as it is (the owner is here)" % pid
        try:
            state = self._bo7_pid_state(pid)
            if state == "unknown":
                return "UNKNOWN: tasklist failed; BO7 pid %d not closed and not reported gone: the owner checks" % pid
            if state == "gone":
                if pid == self.evidence_pid:
                    self._game_ended()
                self.game_pid = None
                return "BO7 pid %d was already gone (%s)" % (pid, why)
            want = game_image_path()
            img = pid_image(pid)
            if img != want:
                return "NOT closed: pid %d image %r is not %r (reused pid or unreadable): the owner checks" % (
                    pid, img, want)
            t0 = time.time()
            for w in game_windows():
                if w[1] == pid:
                    close_window(w[0])
            limit = float(self.script.get("close_on_fail_s", 40))
            while time.time() - t0 < limit:
                if self.safety.owner_event.is_set():
                    return "owner STOP while closing: BO7 pid %d left as it is" % pid
                time.sleep(1)
                state = self._bo7_pid_state(pid)
                if state == "gone":
                    break
            else:
                if pid_image(pid) != want:
                    return "NOT killed: pid %d image changed to %r while closing: the owner checks" % (pid, pid_image(pid))
                kill_pid(pid)
                time.sleep(3)
                state = self._bo7_pid_state(pid)
        except Exception as e:   # noqa: BLE001 - the close must never turn into a new error
            return "ERROR while closing BO7 pid %d: %s: the owner checks" % (pid, e)
        if state == "unknown":
            return "UNKNOWN: tasklist failed after WM_CLOSE / taskkill; BO7 pid %d may still run: the owner checks" % pid
        if state == "running":
            return "BO7 pid %d STILL RUNNING after WM_CLOSE and taskkill: the owner has to close it" % pid
        if pid == self.evidence_pid:
            self._game_ended()
        self.game_pid = None
        return "BO7 pid %d closed (%s, %ds)" % (pid, why, time.time() - t0)

    @staticmethod
    def _bo7_pid_state(pid):
        """KINO-MENU-PATH-290b: "running" / "gone" / "unknown". Gone only after two good tasklist looks GONE_RECHECK_S
        apart (one failed or empty answer alone is never "gone"); a failed look is "unknown"."""
        first = game_pids_checked()
        if first is None:
            return "unknown"
        if pid in first:
            return "running"
        time.sleep(GONE_RECHECK_S)
        second = game_pids_checked()
        if second is None:
            return "unknown"
        return "running" if pid in second else "gone"

    def _one(self, i, st, final=False):
        t = st.get("type")
        self.emit("step", i=i, status="run", detail="")
        t0 = time.time()
        try:
            if final and t in INPUT_STEPS:
                raise StepFail("input steps are not allowed in finally")
            if not final and t != "launch" and self._game_gone_now("before step %d (%s)" % (i + 1, self.label(st))) \
                    and t in LIVE_STEPS:  # TESTER-FALSEPASS-125
                raise StepSkip("skipped: %s (no input, no screenshot of a closed game)" % self.game_gone)
            if not final and t in INPUT_STEPS:
                self.check_security()
                if not self.dry:  # burst gate; BO7 must be in front for click/key (launch/focus bring it there)
                    if t == "hand":  # TESTER-HAND-BUTTON-125b: the owner acts in a hand step; no idle wait
                        self.safety.wait_input_ok(None, self.log, need_idle=False)
                    else:
                        self.safety.wait_input_ok((GAME_EXE,) if t in ("click", "key", "look") else None, self.log)
            detail = getattr(self, "st_" + t)(st)
            status = "ok"
        except StepSkip as e:
            detail, status = str(e), "skip"
        except StepIncomplete as e:
            detail, status = str(e), "incomplete"
            self.incomplete.append(("step %d (%s): %s" % (i + 1, self.label(st), e))[:240])
        except StepFail as e:
            detail, status = str(e), "fail"
        except StopRun:
            if final:
                detail, status = "stopped", "fail"
            else:
                raise
        except Exception as e:  # noqa: BLE001
            detail, status = "%s: %s" % (type(e).__name__, e), "fail"
        secs = time.time() - t0
        self.records.append({"i": i, "type": t, "label": self.label(st), "status": status, "detail": detail,
                             "secs": round(secs, 1)})
        self.emit("step", i=i, status=status, detail=detail)
        self.log("[%s] %s: %s" % (status.upper(), self.label(st), detail))
        if status == "fail" and not final:
            try:
                self.st_screenshot({"name": "FAIL_step%02d" % (i + 1)})
            except Exception:  # noqa: BLE001
                pass
        return status in ("ok", "skip", "incomplete")  # skip / incomplete are not failures: they make the run INCOMPLETE

    def _collect(self, row):
        """TESTER-HAND-BUTTON-125b: one row of a script's "collect": [{"from": "<path under cod25>", "as": "<file name>"}],
        copied into the run folder (with its time) so the run folder reads like a bw_probe_session session folder"""
        why = collect_problem(row)
        if why:
            self.log("collect: refused %r: %s" % (row, why))
            return {"from": str(row), "copied": False, "reason": why}
        src = os.path.normpath(os.path.join(COD25, str(row["from"])))
        name = str(row.get("as") or os.path.basename(src))
        if name.lower() in {n.lower() for n in getattr(self, "perf_files", None) or []}:   # 285b: never over a perf file
            self.log("collect: refused %r: %s is a measured perf file" % (row, name))
            return {"from": row["from"], "as": name, "copied": False, "reason": "perf file"}
        if not os.path.isfile(src):
            self.log("collect: %s is not there" % row["from"])
            return {"from": row["from"], "as": name, "copied": False, "reason": "missing"}
        try:
            shutil.copy2(src, os.path.join(self.folder, name))
        except OSError as e:
            self.log("collect: %s could not be copied: %s" % (row["from"], e))
            return {"from": row["from"], "as": name, "copied": False, "reason": str(e)}
        when = datetime.datetime.fromtimestamp(os.path.getmtime(src)).strftime("%Y-%m-%d %H:%M:%S")
        self.log("collect: %s -> %s (written %s)" % (row["from"], name, when))
        return {"from": row["from"], "as": name, "copied": True, "mtime": when}

    def _finish(self, result, t_start):
        if self.report and os.path.isfile(LOG_FILE):
            try:
                shutil.copy2(LOG_FILE, os.path.join(self.folder, "poi_reg.log"))
            except OSError as e:
                self.log("could not copy poi_reg.log: %s" % e)
        if self.report and os.path.isfile(SMZ_LOG):   # PROBE-TOOLING-099: rewritten at the next BO7 start, so keep it
            try:
                shutil.copy2(SMZ_LOG, os.path.join(self.folder, "stock_mod_zones.log"))
            except OSError as e:
                self.log("could not copy stock_mod_zones.log: %s" % e)
        collected = [self._collect(row) for row in (self.script.get("collect") or [])] if self.report else []
        doctor = run_log_doctor(self.folder) if self.report else None
        if doctor:
            self.log(doctor)
        result = self._evidence_gate(result, t_start, collected)   # TESTER-EVIDENCE-244
        summary = {"script": self.script.get("name"), "vars": self.vars, "result": result,
                   "stop_reason": self.stop_reason, "seconds": round(time.time() - t_start),
                   "started": datetime.datetime.fromtimestamp(t_start).isoformat(timespec="seconds"),
                   "steps": self.records, "screenshots": [os.path.basename(s) for s in self.shots],
                   "pack_tests": self.pack_results, "incomplete": self.incomplete, "game_gone": self.game_gone,
                   "collected": collected, "evidence": self.evidence, "close_on_fail": self.close_on_fail_note,
                   "close_launched": self.close_launched_note, "shell_esc": self.shell_esc_note,
                   "perf_invalid": self.perf_invalid, "run_perf": getattr(self, "run_perf", None),
                   "results_archive": [getattr(self, "archive_note_start", None), getattr(self, "archive_note_end", None)]}
        with open(os.path.join(self.folder, "steps.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
        self.log("RESULT %s (%ds) - %s" % (result, time.time() - t_start, self.folder))
        with open(os.path.join(self.folder, "run.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(self._log_lines) + "\n")
        self.emit("done", result=result, folder=self.folder)
        return result


def run_log_doctor(folder):
    if not os.path.isfile(LOG_DOCTOR):
        return "Log Doctor not installed yet (tools\\log_doctor.pyw) - skipped"
    py = sys.executable
    if os.path.basename(py).lower() == "pythonw.exe":
        cand = os.path.join(os.path.dirname(py), "python.exe")
        py = cand if os.path.isfile(cand) else py
    env = dict(os.environ, BW_AUTOTEST_DIR=folder)
    try:
        r = subprocess.run([py, LOG_DOCTOR, "--report", os.path.join(folder, "poi_reg.log")], capture_output=True, text=True, timeout=300, cwd=folder,
                           env=env, creationflags=NOWIN)
        with open(os.path.join(folder, "log_doctor.txt"), "w", encoding="utf-8") as fh:
            fh.write(r.stdout + ("\n--- stderr ---\n" + r.stderr if r.stderr else ""))
        return "Log Doctor report -> log_doctor.txt (exit %d)" % r.returncode
    except (OSError, subprocess.SubprocessError) as e:
        return "Log Doctor failed: %s" % e


# -------------------------------------------------------------------------------------------- dry-run image -----
def latest_screenshot():
    try:
        logs = os.path.join(bw_paths.bo3_project(), "logs")
    except Exception:  # noqa: BLE001
        logs = ""
    if not os.path.isdir(logs):
        return None
    pngs = [os.path.join(logs, f) for f in os.listdir(logs) if f.lower().endswith(".png") and f.startswith("screen")]
    return max(pngs, key=os.path.getmtime) if pngs else None


def draw_points(image_path, rows, out_path):
    """draw numbered click points on a screenshot (any width: screen = picture x 2560/width). Needs Pillow."""
    from PIL import Image, ImageDraw
    im = Image.open(image_path).convert("RGB")
    sw = screen_size()[0] if IS_WIN else 2560
    f = im.width / float(sw)
    d = ImageDraw.Draw(im)
    n = 0
    for part, i, txt, pt, cal in rows:
        if not pt:
            continue
        x, y = pt[0] * f, pt[1] * f
        if not (0 <= x < im.width and 0 <= y < im.height):
            continue  # e.g. the launcher's Play button on another monitor
        n += 1
        col = (255, 150, 0) if cal else (60, 255, 90)
        r = 9
        d.ellipse([x - r, y - r, x + r, y + r], outline=col, width=3)
        d.line([x - r - 4, y, x + r + 4, y], fill=col, width=1)
        d.line([x, y - r - 4, x, y + r + 4], fill=col, width=1)
        label = "%d %s%s" % (i + 1, pt[2], " (GUESS)" if cal else "")
        tx, ty = x + r + 3, y - 7
        d.rectangle([tx - 1, ty - 1, tx + 7 * len(label), ty + 12], fill=(0, 0, 0))
        d.text((tx, ty), label, fill=col)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    im.save(out_path)
    return n


# -------------------------------------------------------------------------------------------- CLI ----------------
def _vars_from_argv(argv):
    out = {}
    for k, a in enumerate(argv):
        if a == "--var" and k + 1 < len(argv) and "=" in argv[k + 1]:
            key, val = argv[k + 1].split("=", 1)
            out[key] = int(val) if val.isdigit() else val
    return out


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv):
    heartbeat().set("idle")   # TESTER-HEARTBEAT-397: a running tester process says so, idle until a run starts
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "--list":
        for s in list_scripts():
            sc = load_script(s)
            print("%-16s %s" % (s, sc.get("description", "")))
        return 0
    if argv[0] == "--validate":
        bad = 0
        pts = load_points()
        for s in list_scripts():
            probs = validate_script(load_script(s), pts)
            print("%-16s %s" % (s, "OK" if not probs else "PROBLEMS"))
            for p in probs:
                print("    " + p)
            bad += len(probs)
        cal = [k for k, v in pts["points"].items() if v.get("calibrate")]
        print("points: %d named, not calibrated yet: %s" % (len(pts["points"]), ", ".join(cal) or "none"))
        return 1 if bad else 0
    if argv[0] == "--dry-run" and len(argv) > 1:
        sc = load_script(argv[1])
        probs = validate_script(sc)
        r = Runner(sc, _vars_from_argv(argv), dry=True, close_at_end="--close-at-end" in argv)
        print("DRY RUN %s - %s   (nothing is clicked or pressed)" % (sc.get("name"), sc.get("description", "")))
        print("vars: %s" % json.dumps(r.vars))
        rows = r.dry_run()
        for part, i, txt, pt, cal in rows:
            print("  %s %2d. %s" % ("F" if part == "finally" else " ", i + 1, txt))
        for st in r.steps:
            if st.get("type") == "overnight" and not ("when" in st and str(st["when"]).strip().lower() in (
                    "", "0", "false", "no", "off", "none")):
                import overnight_tester as OT
                print("--- overnight %s: dry run (read-only preflight per map, nothing changed) ---" % st.get("plan"))
                try:
                    OT.run(OT.config(st), dry_run=True, log=lambda s: print("    " + s))
                except (Exception, SystemExit) as e:  # noqa: BLE001
                    probs.append("overnight plan: %s" % e)
                continue
            if st.get("type") != "pack_test" or ("when" in st and str(st["when"]).strip().lower() in (
                    "", "0", "false", "no", "off", "none")):
                continue
            import bo7_test_runner as TR
            print("--- map pack test %s: bo7_test_runner dry run (read-only preflight, nothing changed) ---" % (
                st.get("key") or st.get("project")))
            try:
                TR.run(TR.make_plan(**TR.plan_args(st)), dry_run=True, log=lambda s: print("    " + s))
            except (Exception, SystemExit) as e:  # noqa: BLE001
                probs.append("pack_test plan: %s" % e)
        for p in probs:
            print("PROBLEM: " + p)
        img = _arg(argv, "--image") or latest_screenshot()
        if img:
            out = _arg(argv, "--out") or os.path.join(RESULTS_ROOT, "dryrun_%s.png" % sc.get("name"))
            try:
                n = draw_points(img, rows, out)
                print("drew %d click point(s) on %s -> %s" % (n, img, out))
            except ImportError:
                print("(Pillow missing: run with py -3.12 to draw the points)")
        return 1 if probs else 0
    if argv[0] == "--run" and len(argv) > 1:
        sc = load_script(argv[1])
        probs = validate_script(sc)
        if probs:
            print("\n".join(probs))
            return 2
        launch_authorized = "--confirm-live-run" in argv
        requires_live = any(st.get("type") in INPUT_STEPS for st in (sc.get("steps") or []))
        if requires_live and not launch_authorized:
            print("AUTHORIZATION REQUIRED: pass --confirm-live-run to authorize live BO7 interaction")
            return 2

        def emit(kind, **kw):
            if kind == "log":
                print(kw["text"], flush=True)
        r = Runner(sc, _vars_from_argv(argv), emit=emit, close_at_end="--close-at-end" in argv,
                   launch_authorized=launch_authorized, close_launched=True if "--close-launched" in argv else None)
        res = r.run()
        return 0 if res.startswith("PASS") else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
