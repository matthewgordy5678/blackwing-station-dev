#!/usr/bin/env python3
"""bw_perf_preflight.py — the offline gate that must pass before the owner is asked to launch BO7.

The owner should only be asked for a diagnostic session when every offline requirement is met. This
checks them in one command and prints exactly what is blocking, so a session is never requested on a
machine that cannot capture what it is meant to measure.

Checks (each PASS, WARN or BLOCKED)
  1. PresentMon present                     BLOCKED if missing — no frame times otherwise
  2. ETW permission (elevated or PLU group) BLOCKED if neither — PresentMon FPS would read UNAVAILABLE
  2b. In-game FPS probe                     WARN if not installed/enabled — the ETW-free cap test
  3. BO7 not already running                BLOCKED if running (never measure over a live session)
  4. Free commit memory >= --min-commit-gb  BLOCKED — the game needs 14-21 GB on top of the OS
  5. Page file >= --min-pagefile-gb         BLOCKED — implied by (commit limit - RAM)
  6. Giant v7 script matches its pinned hash  BLOCKED on mismatch — the baseline must not have drifted
  7. Experiment B not installed             BLOCKED if installed — it must stay a separate experiment
  8. No false certification in the registry  BLOCKED if a map is CERTIFIED without measured lows
  9. CPU load / disk free                   WARN — the same pressure the build scheduler refuses on
 10. Game DVR / AutoHDR                     WARN — known overhead / presentation changes
 11. Shader warm-up in the session plan     WARN if the protocol lacks it

  About 2b: `bw_perf_probe` counts waitframe() spins from inside the game, so it needs no ETW at all. That makes it
  a CAP TEST — it proves the map runs and roughly where the frame rate sits — but it is the script scheduler's
  cadence, not PresentMon frame times, so it cannot supply the 1% / 0.1% lows a certification requires. Reported
  here so a starved machine still has a way to answer "is the cap gone?" without the PLU group.

Read-only: it launches nothing, elevates nothing, and writes nothing.

Usage
-----
  py -3.12 tools\\bw_perf_preflight.py
  py -3.12 tools\\bw_perf_preflight.py --json
Exit codes: 0 = every blocking check passed, 1 = something is BLOCKED, 2 = bad input.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import subprocess
import sys
from ctypes import Structure, byref, c_ulong, c_ulonglong, sizeof
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

GAME_DIR = Path(r"C:\BO7 Kronos\cod25")
MODS = GAME_DIR / "kronos" / "mods"
GIANT_V7 = PROJECT / "staged" / "final_v7_1213" / "zm_blackwing_own_maps.v7.gsc"
# what the GAME actually loads (check 6b). Check 6 alone hashes a frozen staged copy and cannot see this.
INSTALLED_GSC = MODS / "blackwing_own_maps" / "scripts" / "zm_blackwing_own_maps.gsc"
INSTALLED_GSCC = MODS / "blackwing_own_maps" / "scripts" / "compiled" / "zm_blackwing_own_maps.gscc"
GIANT_V7_SHA256 = "8503bb23f4e2619ad6456267661e558e9e5e634ec52a06b3bb2c96b9c184404a"
PROTOCOL = PROJECT / "data" / "research" / "AIGD3_PERF_RUN_PROTOCOL_20261213.md"

DEFAULT_MIN_COMMIT_GB = 20.0
DEFAULT_MIN_PAGEFILE_GB = 24.0
CAPTEST_MIN_COMMIT_GB = 6.0     # the short probe run only has to start the game honestly, not play a full match

PASS, WARN, BLOCKED = "PASS", "WARN", "BLOCKED"


class _MEM(Structure):
    _fields_ = [("dwLength", c_ulong), ("dwMemoryLoad", c_ulong),
                ("ullTotalPhys", c_ulonglong), ("ullAvailPhys", c_ulonglong),
                ("ullTotalPageFile", c_ulonglong), ("ullAvailPageFile", c_ulonglong),
                ("ullTotalVirtual", c_ulonglong), ("ullAvailVirtual", c_ulonglong),
                ("ullAvailExtendedVirtual", c_ulonglong)]


def experiment_b_mods(mods: Path) -> list[str]:
    return sorted(p.name for p in mods.glob("*") if p.is_dir() and "giantb" in p.name.lower())


def memory_state() -> dict:
    """RAM and commit (page-file-backed virtual) figures in GB. Pure Win32 read."""
    m = _MEM()
    m.dwLength = sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(byref(m)):
        return {}
    gb = lambda b: b / 2 ** 30
    total_phys = gb(m.ullTotalPhys)
    limit = gb(m.ullTotalPageFile)
    return {"ram_gb": round(total_phys, 1),
            "commit_limit_gb": round(limit, 1),
            "commit_free_gb": round(gb(m.ullAvailPageFile), 1),
            "pagefile_gb": round(max(0.0, limit - total_phys), 1),
            "ram_free_gb": round(gb(m.ullAvailPhys), 1)}


def bo7_running() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe"],
                             capture_output=True, text=True, timeout=20).stdout
        return "cod25-cod" in out.lower()
    except Exception:
        return False


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def check(entries: list[dict]) -> list[dict]:
    """Every check as {name, state, detail}. Pure — takes prepared facts."""
    out = []

    def add(name, state, detail):
        out.append({"check": name, "state": state, "detail": detail})

    for e in entries:
        add(e["check"], e["state"], e["detail"])
    return out


def gather(min_commit_gb: float, min_pagefile_gb: float, mode: str = "certification") -> tuple[list[dict], dict]:
    """Collect the facts, then judge them. The judgement is separable so it can be tested.

    mode="certification" is a measured run that can certify a map: it needs PresentMon frame times, ETW, and the memory
    headroom for a full match. mode="captest" is the short run that only answers "is the frame cap gone?": it uses the
    in-game probe, so ETW and the page file stop being blockers and the commit floor drops to a build-sized one.
    """
    facts: dict = {"mode": mode}
    rows: list[dict] = []
    cert = mode != "captest"

    # 1. PresentMon
    try:
        import bo7_perf_monitor as PM
        c = PM.check()
        facts["presentmon"] = c.get("presentmon")
        rows.append({"check": "PresentMon present", "state": PASS if c.get("presentmon_found") else BLOCKED,
                     "detail": c.get("presentmon") or "not found"})
        # 2. ETW
        ok = bool(c.get("etw_likely_ok"))
        facts["etw_ok"] = ok
        why = "elevated shell" if c.get("elevated") else (
            "Performance Log Users member" if c.get("in_performance_log_users") else
            "NOT elevated and NOT in 'Performance Log Users'")
        rows.append({"check": "ETW permission (FPS capture)", "state": PASS if ok else (BLOCKED if cert else WARN),
                     "detail": why if ok else (
                         why + " — run: net localgroup \"Performance Log Users\" %USERNAME% /add, then sign out/in"
                         if cert else
                         why + " — not needed for a cap test (the in-game probe counts frames itself)")})
    except Exception as exc:
        facts["etw_ok"] = False
        rows.append({"check": "PresentMon present", "state": BLOCKED, "detail": f"perf monitor unavailable: {exc}"})
        rows.append({"check": "ETW permission (FPS capture)", "state": BLOCKED, "detail": "cannot determine"})

    # 2b. the in-game probe: the measurement path that needs no elevation. It counts script frames, so it is a cap
    # test, never a certification run — reported separately instead of being allowed to satisfy the ETW gate.
    probe = MODS / "bw_perf_probe"
    probe_gsc = probe / "scripts" / "zm_bw_perf_probe.gsc"
    probe_gscc = probe / "scripts" / "compiled" / "zm_bw_perf_probe.gscc"
    probe_on = False
    try:
        probe_on = bool(json.loads((GAME_DIR / "kronos" / "mods.json").read_text(encoding="utf-8"))
                        .get("enabled", {}).get("bw_perf_probe"))
    except Exception:
        probe_on = False
    probe_ready = probe_gsc.is_file() and probe_gscc.is_file() and probe_on
    facts["probe_ready"] = probe_ready
    if probe_ready:
        why = "installed and enabled — a cap test only (script-frame cadence, no frame times)"
    elif not probe_gsc.is_file():
        why = "not installed — see bw_perf_probe in the mods folder"
    elif not probe_on:
        why = "installed but bw_perf_probe is off in mods.json"
    else:
        why = "source present but not compiled (no .gscc)"
    # in a cap test the probe IS the measurement path, so its absence is a blocker rather than advice
    probe_state = PASS if probe_ready else (WARN if cert else BLOCKED)
    probe_why = why + ("" if (probe_ready or cert) else " — a cap test has no other way to read frames")
    rows.append({"check": "In-game FPS probe (no ETW)", "state": probe_state, "detail": probe_why})

    # 2c. the pressure the build scheduler already refuses on — informational here, because the game, not a build,
    # is what needs the headroom.
    try:
        import bw_build_runner as R
        res = R.resources()
    except Exception:
        res = {}
    cpu, disk = res.get("cpu_pct"), res.get("disk_free_gb")
    facts["cpu_pct"], facts["disk_free_gb"] = cpu, disk
    rows.append({"check": "CPU load", "state": WARN if (cpu is not None and cpu > 80) else PASS,
                 "detail": f"{cpu}% busy" if cpu is not None else "unknown (not treated as a problem)"})
    rows.append({"check": "Disk free (build/output)", "state": WARN if (disk is not None and disk < 15) else PASS,
                 "detail": f"{disk} GB" if disk is not None else "unknown (not treated as a problem)"})

    # 3. BO7 running
    running = bo7_running()
    facts["bo7_running"] = running
    rows.append({"check": "BO7 not running", "state": BLOCKED if running else PASS,
                 "detail": "cod25-cod is running" if running else "no game process"})

    # 4/5. memory. A certification run plays a real match and needs the full headroom; a cap test is short and only
    # needs enough to start the game honestly, so its floor is the build-sized one and the page file is advisory.
    floor = min_commit_gb if cert else CAPTEST_MIN_COMMIT_GB
    hard = BLOCKED if cert else WARN
    mem = memory_state()
    facts["memory"] = mem
    facts["min_commit_gb"] = floor
    if not mem:
        rows.append({"check": f"Free commit >= {floor:.0f} GB", "state": hard, "detail": "cannot read memory state"})
        rows.append({"check": f"Page file >= {min_pagefile_gb:.0f} GB", "state": hard, "detail": "cannot read memory state"})
    else:
        rows.append({"check": f"Free commit >= {floor:.0f} GB",
                     "state": PASS if mem["commit_free_gb"] >= floor else hard,
                     "detail": f"{mem['commit_free_gb']} GB free of a {mem['commit_limit_gb']} GB limit"
                               + ("" if cert or mem["commit_free_gb"] >= floor else
                                  " — a cap test may still stutter from paging; a certification run may not")})
        rows.append({"check": f"Page file >= {min_pagefile_gb:.0f} GB",
                     "state": PASS if mem["pagefile_gb"] >= min_pagefile_gb else hard,
                     "detail": f"~{mem['pagefile_gb']} GB (commit limit minus RAM); the game needs room for 14-21 GB"
                               + ("" if cert else " — advisory for a cap test")})

    # 6. Giant v7 fingerprint (the STAGED baseline — that it has not been edited)
    h = sha256(GIANT_V7)
    facts["giant_v7_sha256"] = h
    if h is None:
        rows.append({"check": "Giant v7 intact", "state": BLOCKED, "detail": f"missing: {GIANT_V7}"})
    else:
        rows.append({"check": "Giant v7 intact", "state": PASS if h == GIANT_V7_SHA256 else BLOCKED,
                     "detail": "staged baseline matches its pin" if h == GIANT_V7_SHA256 else f"DRIFTED: {h}"})

    # 6b. what is actually INSTALLED. Check 6 hashes a staged copy, which is frozen by definition — so it can pass
    # while the game runs something else entirely, and a measurement would then be certified against the wrong build.
    installed = INSTALLED_GSC
    h_live = sha256(installed)
    h_live_c = sha256(INSTALLED_GSCC)
    facts["installed_gsc_sha256"] = h_live
    facts["installed_gscc_sha256"] = h_live_c
    if h_live is None:
        rows.append({"check": "Installed script (the one that runs)", "state": BLOCKED,
                     "detail": f"missing: {installed}"})
    elif h_live == GIANT_V7_SHA256:
        rows.append({"check": "Installed script (the one that runs)", "state": PASS,
                     "detail": f"the installed .gsc IS the pinned v7 baseline ({h_live[:12]})"})
    else:
        rows.append({"check": "Installed script (the one that runs)", "state": WARN,
                     "detail": (f"build {h_live[:16]} — NOT the pinned v7. The install has moved past the baseline, "
                                f"which is legitimate, but a run now measures THIS build: bind the certification to "
                                f"{h_live[:16]}, not to v7")})

    # 6c. WHICH MAP the install is actually set up to play. On 12-14 the gate happily described a Giant run while
    # mods.json had been switched to the Kino zones; a measurement of Kino labelled "Giant" is worse than no measurement.
    zones_on = {}
    try:
        en = json.loads((GAME_DIR / "kronos" / "mods.json").read_text(encoding="utf-8")).get("enabled") or {}
        for label, prefixes in (("the Giant", ("bw_own_factory",)),
                                ("Kino", ("bw_own_theater",)),
                                ("Nacht", ("bw_own_nacht", "bw_own_prototype"))):
            hits = sorted(k for k in en if k.startswith(prefixes) and en.get(k))
            if hits:
                zones_on[label] = hits
    except Exception as exc:
        zones_on = {}
        facts["installed_map_zones_error"] = str(exc)[:200]
    facts["installed_map_zones"] = zones_on
    if not zones_on:
        rows.append({"check": "Installed map (enabled zones)", "state": WARN,
                     "detail": "no own-map zone family is enabled in mods.json — say which map this run measures"})
    elif len(zones_on) > 1:
        rows.append({"check": "Installed map (enabled zones)", "state": WARN,
                     "detail": (", ".join(sorted(zones_on)) + " are ALL enabled — a run would measure more than one "
                                "map; disable all but the one being certified")})
    else:
        only = next(iter(zones_on))
        rows.append({"check": "Installed map (enabled zones)", "state": PASS,
                     "detail": f"{only} ({len(zones_on[only])} zone(s) enabled)"})

    # 7. Experiment B must stay uninstalled
    b_mods = experiment_b_mods(MODS)
    facts["experiment_b_installed"] = b_mods
    rows.append({"check": "Experiment B not installed", "state": BLOCKED if b_mods else PASS,
                 "detail": ", ".join(b_mods) if b_mods else "no Experiment B package in the mods folder"})

    # 8. no false certification
    try:
        import bw_perf_certify as C
        reg = C.load()
        bad = []
        for name, entry in (reg.get("maps") or {}).items():
            for r in entry.get("runs") or []:
                if r.get("state") == C.CERTIFIED and (
                        r.get("status") != "MEASURED" or r.get("low_1pct_fps") is None
                        or r.get("low_0_1pct_fps") is None):
                    bad.append(name)
        facts["false_certifications"] = sorted(set(bad))
        rows.append({"check": "No false certification", "state": BLOCKED if bad else PASS,
                     "detail": ", ".join(sorted(set(bad))) if bad else "no CERTIFIED record lacks measured lows"})
    except Exception as exc:
        rows.append({"check": "No false certification", "state": WARN, "detail": f"registry unreadable: {exc}"})

    # 11. Gaming Mode: the pause that keeps background work from stealing the machine
    try:
        import bw_gaming_mode as GM
        gs = GM.load_state()
        loaded = GM.ollama_loaded()
        detail = "active" if gs.get("active") else "off — run 'bw_gaming_mode.py enter' before the session"
        if loaded:
            detail += f"; local models loaded: {', '.join(loaded)}"
        rows.append({"check": "Gaming Mode", "state": PASS if gs.get("active") else WARN, "detail": detail})
        risky = GM.focus_risk(GM.procs())
        if risky:
            rows.append({"check": "Focus stealers", "state": WARN,
                         "detail": ", ".join(f"{n} {m} MB" for n, m in risky[:5]) + " — close these yourself"})
    except Exception as exc:
        rows.append({"check": "Gaming Mode", "state": WARN, "detail": f"unavailable: {exc}"})

    # 9. window-level overheads (informational — they change presentation, not correctness)
    rows.append({"check": "Game DVR / AutoHDR", "state": WARN,
                 "detail": "last measured ON — turn Game DVR off and test AutoHDR off for the session"})

    # 10. session plan includes a warm-up pass
    warm = False
    if PROTOCOL.is_file():
        warm = "warm" in PROTOCOL.read_text(encoding="utf-8", errors="ignore").lower()
    rows.append({"check": "Shader warm-up in session plan", "state": PASS if warm else WARN,
                 "detail": "protocol includes a warm-up pass" if warm else "add a warm-up pass before measuring"})
    return rows, facts


def render(rows: list[dict], mode: str = "certification") -> str:
    w = max(len(r["check"]) for r in rows) if rows else 10
    out = [f"{'check'.ljust(w)}  state    detail", "-" * (w + 60)]
    for r in rows:
        out.append(f"{r['check'].ljust(w)}  {r['state'].ljust(7)}  {r['detail']}")
    blocked = [r for r in rows if r["state"] == BLOCKED]
    out.append("")
    if blocked:
        out.append(f"{len(blocked)} blocking issue(s).")
    elif mode == "captest":
        out.append("The cap test may run. It answers 'is the frame cap gone?' — it does NOT certify a map: no frame "
                   "times, no 1% low, no 0.1% low. Certification needs PresentMon and the ETW permission above.")
    else:
        out.append("All offline preflight checks pass — the owner may be asked to launch.")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Offline preflight gate before asking the owner to launch BO7.")
    ap.add_argument("--min-commit-gb", type=float, default=DEFAULT_MIN_COMMIT_GB)
    ap.add_argument("--min-pagefile-gb", type=float, default=DEFAULT_MIN_PAGEFILE_GB)
    ap.add_argument("--mode", choices=("certification", "captest"), default="certification",
                    help="certification = a run that can certify a map (PresentMon + ETW + full headroom); "
                         "captest = the short in-game probe run that only answers 'is the frame cap gone?'")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows, facts = gather(a.min_commit_gb, a.min_pagefile_gb, a.mode)
    if a.json:
        print(json.dumps({"checks": rows, "facts": facts,
                          "blocked": [r["check"] for r in rows if r["state"] == BLOCKED]}, indent=1))
    else:
        print(render(rows, a.mode))
    return 1 if any(r["state"] == BLOCKED for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
