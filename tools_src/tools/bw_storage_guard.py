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
import contextlib
import json
import math
import os
import shutil
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
if getattr(sys, "frozen", False):
    import bw_paths
    PROJECT = Path(bw_paths.workbench())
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
    return Path(p).resolve().drive.rstrip(":").upper()


def _ledger():
    """Only an absent ledger means no reservations. A damaged ledger cannot authorize a write."""
    try:
        with LEDGER.open("rb") as f:
            raw = f.read(1024 * 1024 + 1)
    except FileNotFoundError:
        return []
    if len(raw) > 1024 * 1024:
        raise ValueError("Storage reservation ledger exceeds 1 MiB")
    rows = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError("Invalid storage reservation ledger")
    active = []
    now = time.time()
    for row in rows:
        expires = row.get("expires") if isinstance(row, dict) else None
        if type(expires) not in (int, float) or not math.isfinite(expires):
            raise ValueError("Invalid storage reservation expiry")
        if expires <= now:
            continue
        if (not isinstance(row.get("drive"), str) or not row["drive"]
                or type(row.get("bytes")) is not int or row["bytes"] < 0):
            raise ValueError("Invalid active storage reservation")
        active.append(row)
    return active


def reservation_totals():
    """Bytes promised on each drive, without exposing owners or target paths."""
    totals = {}
    for row in _ledger():
        drive = row["drive"].rstrip(":").upper()
        totals[drive] = totals.get(drive, 0) + row["bytes"]
    return totals


def reserved_bytes(drive):
    return reservation_totals().get(drive.rstrip(":").upper(), 0)


def _ledger_lock():
    if __package__:
        from . import edit_lock
    else:
        import edit_lock
    return edit_lock.lock(LEDGER, f"storage_{os.getpid()}_{threading.get_ident()}", ttl=60, wait=5,
                          lock_dir=LEDGER.parent / ".locks")


def _write_ledger(rows):
    # The lock protects read/modify/write. Atomic replacement keeps read-only dashboards consistent.
    data = json.dumps(rows, indent=1, allow_nan=False).encode("utf-8")
    if len(data) > 1024 * 1024:
        raise ValueError("Storage reservation ledger would exceed 1 MiB")
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    tmp = LEDGER.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, LEDGER)


def check(target, projected_bytes, temp_bytes=0, owner_approved_d=False):
    """(ok, report) - the drive must keep its reserve free AFTER the projected write."""
    d = ""
    try:
        probe = Path(target).resolve()
        d = drive_of(probe)
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        free = shutil.disk_usage(probe).free - reserved_bytes(d)
    except (OSError, ValueError, OverflowError, RuntimeError) as exc:
        return False, {"drive": d, "ok": False, "why": f"Storage or reservations unavailable ({type(exc).__name__})"}
    if projected_bytes < 0 or temp_bytes < 0:
        raise ValueError("Storage estimates must be non-negative")
    need = math.ceil((projected_bytes + temp_bytes) * 1.10)
    reserve = RESERVE_GB.get(d, DEFAULT_RESERVE_GB) * 2 ** 30
    after = free - need
    ok = after >= reserve
    why = "ok" if ok else f"would leave {after / 2**30:.1f} GB free, reserve is {reserve / 2**30:.0f} GB"
    if d == "D" and not owner_approved_d:
        ok, why = False, "D: is critical-low; large writes need owner/Kilo approval"
    return ok, {"drive": d, "free_gb": round(free / 2**30, 2), "need_bytes": need, "need_gb": round(need / 2**30, 2),
                "reserve_gb": reserve / 2**30, "after_gb": round(after / 2**30, 2), "ok": ok, "why": why}


def reserve(target, projected_bytes, temp_bytes=0, owner="?", ttl_min=120, owner_approved_d=False):
    """Check AND record a reservation so parallel agents do not all spend the same free space."""
    if not math.isfinite(ttl_min) or ttl_min <= 0:
        raise ValueError("Reservation duration must be positive")
    with _ledger_lock():
        ok, rep = check(target, projected_bytes, temp_bytes, owner_approved_d)
        if ok:
            rows = [r for r in _ledger() if r.get("owner") != owner]
            rows.append({"owner": owner, "drive": rep["drive"], "bytes": rep["need_bytes"],
                         "target": str(target), "expires": time.time() + ttl_min * 60})
            _write_ledger(rows)
        return ok, rep


def release(owner):
    with _ledger_lock():
        rows = _ledger()
        kept = [r for r in rows if r.get("owner") != owner]
        if len(kept) != len(rows):
            _write_ledger(kept)


@contextlib.contextmanager
def hold_checked_volumes(check_volumes, *, ttl_min=720):
    """Check all destinations under one lock and hold their budget for one job, or hold none.

    The callback returns one disk-inspector assessment per volume with the approved job
    reserve already included. The lock is released before the work, including on refusal.
    """
    owner = "campaign_" + uuid.uuid4().hex
    held = False
    try:
        with _ledger_lock():
            checks = check_volumes()
            if checks and all(check["ok"] for check in checks):
                rows = _ledger()
                for check in checks:
                    rows.append({"owner": owner, "drive": check["drive"].rstrip(":"),
                                 "bytes": math.ceil(check["reserve_gb"] * 2**30),
                                 "target": check["target"], "expires": time.time() + ttl_min * 60})
                _write_ledger(rows)
                held = True
        yield checks
    finally:
        if held:
            release(owner)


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
