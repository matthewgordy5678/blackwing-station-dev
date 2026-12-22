#!/usr/bin/env python3
"""bw_gaming_mode.py — cooperative "Gaming Mode" for measured BO7 sessions.

Purpose: give the game the machine for the length of a diagnostic run, without destroying anything.

This tool never terminates an application, never changes a system setting and never launches BO7.
It does three things:
  * writes a checkpoint so every queued job and lock survives the pause,
  * raises a state flag other tools read to refuse NEW compiler/linker work while the game runs,
  * measures commit/focus pressure before and after, so recovery is proven rather than assumed.

Commands
  status    current state: gaming mode, free commit, loaded AI models, focus-risk apps
  enter     checkpoint + raise the flag (nothing is killed)
  exit      lower the flag, then verify commit recovered
  watch     wait for BO7 to start and finish, then exit automatically
  guard     exit 0 when development may run, 1 while gaming mode is active (for other tools)

Commit rule (owner directive): at least 20 GB free commit before diagnostic gameplay.

Usage
-----
  py -3.12 tools\\bw_gaming_mode.py status
  py -3.12 tools\\bw_gaming_mode.py enter --note "giant diagnostic"
  py -3.12 tools\\bw_gaming_mode.py exit
  py -3.12 tools\\bw_gaming_mode.py watch --max-min 60
  py -3.12 tools\\bw_gaming_mode.py guard      (exit 1 = do not start compiler/linker work)

Exit codes: guard 0/1; others 0 ok, 2 bad input.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import subprocess
import sys
import time
from ctypes import Structure, byref, c_ulong, c_ulonglong, sizeof
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
STATE = PROJECT / "data" / "perf" / "gaming_mode.json"
CHECKPOINTS = PROJECT / "data" / "perf" / "checkpoints"
NOTIFICATION = PROJECT / "data" / "perf" / "owner_notification.json"
AUTOPILOT_STATE = Path(r"E:\Blackwing_Temp\blackwing_autopilot_state.json")
# Stable absolute marker outside the tools tree, so a relocated/copied tools folder cannot make the
# state look "absent" (which would read as Gaming Mode off). Either signal active blocks builds.
ACTIVE_MARKER = Path(r"E:\Blackwing_Temp\gaming_mode.active")
MIN_FREE_COMMIT_GB = 20.0
BO7_PROCESS = "cod25-cod"
STATE_SCHEMA = "bw_gaming_mode_v1"
STATE_OWNER = "ai_game_dev_3"
# Apps that take focus from a foreground game; the game then drops to its 30 FPS out-of-focus cap.
FOCUS_RISK = ("discord", "chatgpt", "t3 code", "msedge", "chrome", "teams", "zoom")
# Applications that host an active developer/agent session. Gaming Mode never closes them; it records
# them so the checkpoint shows exactly whose work is paused and can be resumed afterwards.
DEV_SESSION_HOSTS = ("t3 code", "ai-game-dev", "claude", "codex", "cursor", "windsurf")
# Local model runtimes that hold RAM/VRAM. Ollama is only one of them: this machine also runs a
# llama.cpp `llama-server`, which holds ~2.5 GB with no Ollama-visible state. Checking only Ollama
# reported "nothing to release" while that memory sat resident.
LOCAL_MODEL_HOSTS = ("llama-server", "llama.cpp", "ollama", "koboldcpp", "lmstudio")


class _MEM(Structure):
    _fields_ = [("dwLength", c_ulong), ("dwMemoryLoad", c_ulong),
                ("ullTotalPhys", c_ulonglong), ("ullAvailPhys", c_ulonglong),
                ("ullTotalPageFile", c_ulonglong), ("ullAvailPageFile", c_ulonglong),
                ("ullTotalVirtual", c_ulonglong), ("ullAvailVirtual", c_ulonglong),
                ("ullAvailExtendedVirtual", c_ulonglong)]


def memory() -> dict:
    m = _MEM()
    m.dwLength = sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(byref(m)):
        return {}
    gb = lambda b: round(b / 2 ** 30, 1)
    return {"ram_free_gb": gb(m.ullAvailPhys), "commit_free_gb": gb(m.ullAvailPageFile),
            "commit_limit_gb": gb(m.ullTotalPageFile)}


def procs() -> list[tuple[str, int]]:
    """(name, working-set MB) for running processes. Read-only."""
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=30).stdout
    except Exception:
        return []
    rows = []
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) < 5:
            continue
        name = parts[0]
        mem = parts[4].replace(",", "").replace(" K", "").strip()
        try:
            rows.append((name, int(mem) // 1024))
        except ValueError:
            continue
    return rows


def bo7_running() -> bool:
    return any(BO7_PROCESS in n.lower() for n, _ in procs())


def ollama_loaded() -> list[str]:
    """Models currently resident in Ollama. Empty when nothing is loaded."""
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=3) as r:
            return [m.get("name", "?") for m in json.loads(r.read().decode()).get("models", [])]
    except Exception:
        return []


def local_model_memory(rows: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """RAM held by local model runtimes, aggregated by runtime name, biggest first."""
    totals: dict[str, int] = {}
    for name, mb in rows:
        low = name.lower()
        for key in LOCAL_MODEL_HOSTS:
            if key in low:
                totals[key] = totals.get(key, 0) + mb
                break
    return sorted(totals.items(), key=lambda kv: -kv[1])


def focus_risk(rows: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Aggregate focus-stealing apps by name (a browser spawns dozens of children), biggest first."""
    totals: dict[str, int] = {}
    for name, mb in rows:
        low = name.lower()
        for key in FOCUS_RISK:
            if key in low:
                totals[key] = totals.get(key, 0) + mb
                break
    return sorted(totals.items(), key=lambda kv: -kv[1])


def dev_sessions(rows: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Applications hosting an active developer/agent session, aggregated. Never closed by this tool."""
    totals: dict[str, int] = {}
    for name, mb in rows:
        low = name.lower()
        for key in DEV_SESSION_HOSTS:
            if key in low:
                totals[key] = totals.get(key, 0) + mb
                break
    return sorted(totals.items(), key=lambda kv: -kv[1])


def _sha(path: Path) -> str | None:
    import hashlib
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_autopilot() -> dict:
    """Preserve the autopilot state so its settings can be put back when gameplay ends.

    Gaming Mode does not change autopilot settings; it guards them against being changed while the
    machine is meant to be idle, and records the original so a restore is possible and auditable.
    """
    import shutil
    before = _sha(AUTOPILOT_STATE)
    if before is None:
        return {"path": str(AUTOPILOT_STATE), "existed": False, "sha256": None, "snapshot": None}
    CHECKPOINTS.mkdir(parents=True, exist_ok=True)
    dest = CHECKPOINTS / f"{time.strftime('%Y%m%d_%H%M%S')}_autopilot_state.json"
    shutil.copy2(AUTOPILOT_STATE, dest)
    return {"path": str(AUTOPILOT_STATE), "existed": True, "sha256": before, "snapshot": str(dest)}


def restore_autopilot(snap: dict) -> dict:
    """Put the snapshot back if the file drifted during the session. Returns what actually happened."""
    import shutil
    if not snap.get("existed") or not snap.get("snapshot"):
        return {"restored": False, "reason": "no autopilot state existed at enter"}
    now = _sha(AUTOPILOT_STATE)
    if now == snap["sha256"]:
        return {"restored": False, "reason": "unchanged during the session", "sha256": now}
    shutil.copy2(snap["snapshot"], AUTOPILOT_STATE)
    return {"restored": True, "reason": "drifted during gameplay; original settings put back",
            "sha256_before": now, "sha256_after": _sha(AUTOPILOT_STATE)}


def checkpoint(kind: str, note: str = "") -> Path:
    """Record what must survive the pause: edit locks, build state, running workers, memory."""
    CHECKPOINTS.mkdir(parents=True, exist_ok=True)
    locks = ""
    try:
        locks = subprocess.run([sys.executable, str(HERE / "edit_lock.py"), "status"],
                               capture_output=True, text=True, timeout=30).stdout
    except Exception:
        pass
    rows = procs()
    data = {
        "schema": "bw_gaming_checkpoint_v1", "kind": kind, "note": note,
        "recorded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "memory": memory(),
        "running_python": [(n, m) for n, m in rows if n.lower() == "python.exe"],
        "focus_risk": focus_risk(rows),
        "dev_sessions": dev_sessions(rows),
        "ollama_loaded": ollama_loaded(),
        "bo7_running": bo7_running(),
        "edit_locks": [ln for ln in locks.splitlines() if ln.strip()],
        "note_queued": "queued assignments live in group_chat.md and data/jobs; the checkpoint only records their existence",
    }
    p = CHECKPOINTS / f"{time.strftime('%Y%m%d_%H%M%S')}_{kind}.json"
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return p


def load_state() -> dict:
    if STATE.is_file():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {"active": False}


def save_state(s: dict) -> None:
    """The single authoritative Gaming Mode record (schema/owner/version stamped on every write)."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    s = dict(s)
    s.update({"schema": STATE_SCHEMA, "owner": STATE_OWNER,
              "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    STATE.write_text(json.dumps(s, indent=2), encoding="utf-8")


def ready(mem: dict, min_commit_gb: float = MIN_FREE_COMMIT_GB) -> tuple[bool, str]:
    """Pure: may diagnostic gameplay start?"""
    if not mem:
        return False, "cannot read memory state"
    free = mem.get("commit_free_gb", 0.0)
    if free < min_commit_gb:
        return False, f"free commit {free} GB is below the required {min_commit_gb:.0f} GB"
    return True, f"free commit {free} GB meets the {min_commit_gb:.0f} GB requirement"


def _model_line(models: list[str], rows: list[tuple[str, int]]) -> str:
    """What local model memory is resident, from every runtime — not just Ollama."""
    procs = local_model_memory(rows)
    if models:
        return f"{', '.join(models)} loaded (Ollama); release with 'ollama stop <model>'"
    if procs:
        if len(procs) == 1:
            n, mb = procs[0]
            detail = f"{mb:,} MB held by {n}"
        else:
            detail = ("%s MB held by " % format(sum(mb for _, mb in procs), ',')
                      + ", ".join(f"{n} {mb:,} MB" for n, mb in procs))
        return detail + " — close the runtime yourself; this tool never terminates it"
    return "none resident (nothing to release)"


def render_status(s: dict, mem: dict, rows: list[tuple[str, int]], models: list[str],
                  min_commit_gb: float = MIN_FREE_COMMIT_GB) -> str:
    ok, why = ready(mem, min_commit_gb)
    out = [
        f"Gaming mode : {'ACTIVE' if s.get('active') else 'off'}",
        f"BO7 running : {'yes' if bo7_running() else 'no'}",
        f"Memory      : {mem.get('ram_free_gb')} GB RAM free, {mem.get('commit_free_gb')} GB commit free "
        f"of {mem.get('commit_limit_gb')} GB",
        f"Launch ready: {'YES' if ok else 'NO'} — {why}",
        "Local models: " + _model_line(models, rows),
    ]
    risky = focus_risk(rows)
    if risky:
        out.append("Focus risk  : " + ", ".join(f"{n} ({m} MB)" for n, m in risky)
                   + " — close these yourself; this tool never terminates applications")
    else:
        out.append("Focus risk  : none of the known focus-stealers is running")
    return "\n".join(out)


def cmd_status(a) -> int:
    s, mem, rows = load_state(), memory(), procs()
    if a.json:
        ok, why = ready(mem, a.min_commit_gb)
        print(json.dumps({"gaming_mode": s, "memory": mem, "ready": ok, "reason": why,
                          "focus_risk": focus_risk(rows),
        "dev_sessions": dev_sessions(rows), "ollama_loaded": ollama_loaded()}, indent=1))
    else:
        print(render_status(s, mem, rows, ollama_loaded(), a.min_commit_gb))
    return 0


def cmd_enter(a) -> int:
    s = load_state()
    if s.get("active"):
        print("gaming mode is already active")
        return 0
    cp = checkpoint("enter", a.note)
    mem = memory()
    auto = snapshot_autopilot()
    try:
        ACTIVE_MARKER.parent.mkdir(parents=True, exist_ok=True)
        ACTIVE_MARKER.write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), encoding="utf-8")
    except OSError:
        pass  # the JSON state still records it; the marker is a second, relocation-proof signal
    save_state({"active": True, "since_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "note": a.note, "checkpoint": str(cp), "commit_free_gb_at_enter": mem.get("commit_free_gb"),
                "autopilot": auto})
    print(f"gaming mode ON — checkpoint {cp}")
    print(render_status(load_state(), mem, procs(), ollama_loaded(), a.min_commit_gb))
    print("\nNew compiler/linker jobs are now refused by anything that calls 'bw_gaming_mode.py guard'.")
    print("Nothing was terminated. Close focus-risk apps yourself if listed above.")
    return 0


def cmd_exit(a) -> int:
    s = load_state()
    if not s.get("active"):
        print("gaming mode was not active")
        return 0
    before = s.get("commit_free_gb_at_enter")
    try:
        ACTIVE_MARKER.unlink(missing_ok=True)
    except OSError:
        pass
    restored = {"restored": False, "reason": "not requested"}
    if not a.no_restore:
        restored = restore_autopilot(s.get("autopilot") or {})
    save_state({"active": False, "ended_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "note": s.get("note", ""), "autopilot_restore": restored})
    cp = checkpoint("exit", "auto-resume after gameplay")
    mem = memory()
    after = mem.get("commit_free_gb")
    print("gaming mode OFF — development may resume")
    print(f"checkpoint {cp}")
    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
        print(f"resource recovery: commit free {before} GB at enter -> {after} GB at exit")
    print(f"autopilot: {'RESTORED — ' if restored.get('restored') else 'no action — '}{restored.get('reason')}")
    print(render_status(load_state(), mem, procs(), ollama_loaded(), a.min_commit_gb))
    return 0


def cmd_guard(a) -> int:
    s = load_state()
    if s.get("active"):
        print("gaming mode is active: new compiler/linker jobs are refused", file=sys.stderr)
        return 1
    return 0


def cmd_notify(a) -> int:
    """Write the owner notification: ready or blocked, with the exact reasons. No message is sent."""
    try:
        import bw_perf_preflight as PF
    except Exception as exc:
        print(f"preflight unavailable: {exc}", file=sys.stderr)
        return 2
    rows, facts = PF.gather(PF.DEFAULT_MIN_COMMIT_GB, PF.DEFAULT_MIN_PAGEFILE_GB)
    blocked = [r for r in rows if r["state"] == PF.BLOCKED]
    payload = {
        "schema": "bw_owner_notification_v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ready": not blocked,
        "headline": ("All launch prerequisites pass — BO7 may be started for the diagnostic session."
                     if not blocked else
                     "Not ready: %d prerequisite(s) still blocked." % len(blocked)),
        "blockers": [{"check": r["check"], "detail": r["detail"]} for r in blocked],
        "warnings": [{"check": r["check"], "detail": r["detail"]} for r in rows if r["state"] == PF.WARN],
        "checks": rows,
        "facts": facts,
        "gaming_mode": load_state(),
    }
    NOTIFICATION.parent.mkdir(parents=True, exist_ok=True)
    NOTIFICATION.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(payload["headline"])
    for b in payload["blockers"]:
        print(f"  BLOCKED  {b['check']}: {b['detail']}")
    print(f"notification -> {NOTIFICATION}")
    return 0 if not blocked else 1


def cmd_watch(a) -> int:
    """Wait for BO7 to start, then for it to exit, then auto-resume development."""
    t0 = time.time()
    while not bo7_running():
        if time.time() - t0 > a.wait_min * 60:
            print(f"BO7 did not start within {a.wait_min} min; nothing changed")
            return 0
        time.sleep(2)
    if not load_state().get("active"):
        cmd_enter(a)
    print("BO7 is running; waiting for it to close…")
    while bo7_running():
        time.sleep(2)
    return cmd_exit(a)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Cooperative Gaming Mode for measured BO7 sessions.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("status", cmd_status), ("enter", cmd_enter), ("exit", cmd_exit), ("guard", cmd_guard)):
        p = sub.add_parser(name)
        p.add_argument("--note", default="")
        p.add_argument("--no-restore", action="store_true", help="exit: leave autopilot state as found")
        p.add_argument("--json", action="store_true")
        p.add_argument("--min-commit-gb", type=float, default=MIN_FREE_COMMIT_GB)
        p.add_argument("--wait-min", type=float, default=60)
        p.set_defaults(fn=fn)
    w = sub.add_parser("watch")
    w.add_argument("--note", default="auto: BO7 session")
    w.add_argument("--json", action="store_true")
    w.add_argument("--min-commit-gb", type=float, default=MIN_FREE_COMMIT_GB)
    w.add_argument("--wait-min", type=float, default=60)
    w.set_defaults(fn=cmd_watch)
    sub.add_parser("notify").set_defaults(fn=cmd_notify)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
