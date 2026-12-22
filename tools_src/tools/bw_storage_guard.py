"""Blackwing storage guard (Kilo, 2026-12-16, owner priorities 1+9).

Measured inventory + SAFE relocation only:
- Moves build outputs/caches to D:\\Blackwing_Builds and holding to
  D:\\Blackwing_Backups\\holding. Never deletes. Never moves live AI session
  histories (.claude\\projects, .t3\\userdata, .codex\\sessions), stock files,
  or another lane's active tree without that lane's acknowledgment.
- Thresholds: WARN <15GB free on C, CRITICAL <5GB: additionally relocate
  supported caches (npm-cache/pip if present on C). Writes
  data/storage_guard_status.json every run (also callable from the supervisor).

    py -3.12 tools/bw_storage_guard.py            inventory + safe moves + status
    py -3.12 tools/bw_storage_guard.py --check    inventory only, no moves
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
BUILDS = Path(r"D:\Blackwing_Builds")
HOLDING = Path(r"D:\Blackwing_Backups\holding\storage_guard")
STATUS = PROJECT / "data" / "storage_guard_status.json"

# Live/preserved: NEVER moved by this guard (active sessions + histories).
PRESERVE = [
    Path.home() / ".claude" / "projects",
    Path.home() / ".t3" / "userdata",
    Path.home() / ".codex" / "sessions",
    Path(r"C:\BO7 Kronos\cod25"),
]
# Safe build-output relocations (dest relative to BUILDS).
SAFE_MOVES = [
    (PROJECT / "staged" / "conversion_jobs", BUILDS / "staged" / "conversion_jobs"),
]
CACHE_MOVES = [
    (Path.home() / "AppData" / "Local" / "npm-cache", BUILDS / "caches" / "npm-cache"),
    (Path.home() / "AppData" / "Local" / "pip", BUILDS / "caches" / "pip"),
    (Path.home() / ".cache", BUILDS / "caches" / "dot-cache"),
]
TEMP_DIR = Path.home() / "AppData" / "Local" / "Temp"
TEMP_MAX_AGE_S = 48 * 3600


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def dir_size(p: Path) -> int:
    total = 0
    if not p.exists():
        return 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            continue
    return total


def free_gb(drive: str) -> float:
    st = shutil.disk_usage(drive)
    return round(st.free / (1024 ** 3), 2)


def move_dir(src: Path, dst: Path):
    if not src.exists() or src.resolve() == dst:
        return {"src": str(src), "result": "absent_or_same"}
    if any(src.resolve() == p.resolve() for p in PRESERVE if p.exists()):
        return {"src": str(src), "result": "REFUSED_preserved"}
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(src), str(dst))
        return {"src": str(src), "dst": str(dst), "result": "moved", "bytes": dir_size(dst)}
    except OSError as e:
        return {"src": str(src), "result": f"failed:{type(e).__name__}"}


def stale_temp_sweep():
    moved, failed, total = 0, 0, 0
    dest = HOLDING / "temp_stale"
    if TEMP_DIR.exists():
        now = time.time()
        for f in list(TEMP_DIR.iterdir()):
            try:
                if f.is_file() and now - f.stat().st_mtime > TEMP_MAX_AGE_S:
                    dest.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(dest / f.name))
                    moved += 1
                    total += f.stat().st_size if f.exists() else 0
            except OSError:
                failed += 1
    return {"moved_files": moved, "failed_skipped": failed}


# --- legacy-compatible API (restored 2026-12-17 by subq_savant) ----------------------
# The 2026-12-16 rewrite replaced the old module, but nine existing tools still do
# `from bw_storage_guard import check` (bw_gdt_deps, bw_map_dep_inventory, bw_weapon_db,
# bw_zombie_audio_anim_map, bw_zombie_dep_inventory, bw_zombie_manifests,
# bw_zombie_sound_events) or call SG.check / g.check (bw_resumable_job, bw_visual_preview).
# These wrappers keep the documented old contract (read-only; deletes nothing) on top of
# this module's measured disk usage. Kilo owns the file: review/keep or migrate callers.
RESERVE_GB = {"C": 15, "D": 12, "E": 25, "F": 25, "G": 15}
DEFAULT_RESERVE_GB = 15
LEDGER = PROJECT / "data" / "asset_recovery" / "storage_reservations.json"


def drive_of(p):
    return str(Path(os.path.abspath(str(p))).drive).rstrip(":").upper()


def _ledger():
    import time
    try:
        rows = json.loads(LEDGER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rows = []
    return [r for r in rows if r.get("expires", 0) > time.time()]


def reserved_bytes(drive):
    return sum(r.get("bytes", 0) for r in _ledger() if r.get("drive") == drive)


def check(target, projected_bytes, temp_bytes=0, owner_approved_d=False):
    """(ok, report) - the drive must keep its reserve free AFTER the projected write."""
    d = drive_of(target)
    probe = Path(os.path.abspath(str(target)))
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    free = shutil.disk_usage(probe).free - int(reserved_bytes(d))  # other agents' active reservations
    need = int((projected_bytes + temp_bytes) * 1.10)
    reserve = RESERVE_GB.get(d, DEFAULT_RESERVE_GB) * 2 ** 30
    after = free - need
    ok = after >= reserve
    why = "ok" if ok else f"would leave {after / 2**30:.1f} GB free, reserve is {reserve / 2**30:.0f} GB"
    if d == "D" and not owner_approved_d:
        ok, why = False, "D: is critical-low; large writes need owner/Kilo approval"
    return ok, {"drive": d, "free_gb": round(free / 2**30, 2), "need_gb": round(need / 2**30, 2),
                "reserve_gb": reserve / 2**30, "after_gb": round(after / 2**30, 2), "ok": ok, "why": why}


def reserve(target, projected_bytes, temp_bytes=0, owner="?", ttl_min=120, owner_approved_d=False):
    """Check AND record a reservation so parallel agents do not all spend the same free space."""
    import time
    ok, rep = check(target, projected_bytes, temp_bytes, owner_approved_d)
    if ok:
        rows = [r for r in _ledger() if r.get("owner") != owner]
        rows.append({"owner": owner, "drive": rep["drive"], "bytes": int(rep["need_gb"] * 2 ** 30),
                     "target": str(target), "expires": time.time() + ttl_min * 60})
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return ok, rep


def release(owner):
    rows = [r for r in _ledger() if r.get("owner") != owner]
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(rows, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="inventory only")
    args = ap.parse_args()
    free_c = free_gb("C:")
    level = "OK" if free_c >= 15 else ("WARN" if free_c >= 5 else "CRITICAL")
    inv = {str(p): round(dir_size(p) / 1048576) for p in PRESERVE}
    inv[f"{PROJECT}/staged/muse_native_compiler_1215"] = round(
        dir_size(PROJECT / "staged" / "muse_native_compiler_1215") / 1048576)
    actions = []
    if not args.check:
        for src, dst in SAFE_MOVES:
            actions.append(move_dir(src, dst))
        if level == "CRITICAL":
            for src, dst in CACHE_MOVES:
                actions.append(move_dir(src, dst))
        actions.append({"temp_sweep": stale_temp_sweep()})
    status = {
        "generated_at": now_iso(), "c_free_gb": free_c, "level": level,
        "d_free_gb": free_gb("D:"), "inventory_mb_preserve_and_big": inv,
        "actions": actions,
        "note": "Preserved dirs never moved. muse_native_compiler_1215 (14.9GB) excluded pending muse ack.",
    }
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps(status, indent=1), encoding="utf-8")
    print(json.dumps(status, indent=1))
    return 0 if level != "CRITICAL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
