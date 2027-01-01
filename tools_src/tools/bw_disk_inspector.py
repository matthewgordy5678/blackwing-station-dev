"""bw_disk_inspector.py - Read-only disk space, drive recommendation, and scratch/cache candidate inspector.

Never deletes, moves, or modifies any file. Used by:
  - Blackwing Studio Host ("Disk Space" button in All Tools / Map Studio / Character Studio)
  - bw_campaign_queue.py (per-mission free-space check & output-drive recommendation)
  - bw_live_context.py (live drive status for /state and direct questions)

CLI:
  py -3.12 -B tools/bw_disk_inspector.py
  py -3.12 -B tools/bw_disk_inspector.py --json
  py -3.12 -B tools/bw_disk_inspector.py --need-gb 12 --min-free-gb 15
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import string
import sys
from pathlib import Path
from typing import Any

if __package__:
    from . import bw_storage_guard as storage
else:
    import bw_storage_guard as storage

HERE = Path(__file__).resolve().parent
BASE = storage.PROJECT
GIB = 1024 ** 3
MIB = 1024 ** 2

STALE_DIR_RE = re.compile(r"(_partial_|_killed_|^playable\.bak$|\.bak$)", re.I)
STALE_FILE_RE = re.compile(r"(\.prev\.bak$|\.part$|\.tmp$)", re.I)

DEFAULT_SCRATCH_PATHS = (
    (Path(r"E:\zm_bo7_propmatch\gw"), "graywolf_scratch", "GrayWolf export cache (check before removing; reuse raw exports with --reuse-raw)"),
    (Path(r"I:\Blackwing_Work\ghosts_campaign_1227\export"), "campaign_raw_export", "Ghosts campaign raw GrayWolf exports"),
    (Path(r"I:\Blackwing_Work\ghosts_campaign_1227\full_maps"), "campaign_full_maps", "Ghosts campaign converted full_maps outputs"),
    (Path(r"I:\Blackwing_Work\ghosts_campaign_1227\graywolf_cache"), "campaign_gw_cache", "GrayWolf shared disk cache"),
)


def _system_drive() -> str:
    sys_drv = os.environ.get("SystemDrive") or ("C:" if os.name == "nt" else "/")
    return sys_drv.rstrip("\\/").upper()


def _is_cloud_mount(root: str) -> bool:
    """Detect mounted Google Drive virtual volumes like G:\\My Drive."""
    try:
        return os.path.isdir(os.path.join(root, "My Drive"))
    except OSError:
        return False


def _local_volume(root: str) -> bool:
    """Exclude mapped network shares and optical drives before probing free space."""
    if os.name != "nt":
        return True
    import ctypes
    return bool(re.fullmatch(r"[a-zA-Z]:[/\\]", root) and ctypes.windll.kernel32.GetDriveTypeW(root) in (2, 3))


def _limits(floor, estimate):
    sizes = (float(floor), float(estimate))
    if any(not math.isfinite(x) or x < 0 or x > 2**32 for x in sizes):
        raise ValueError("Disk sizes must be finite, non-negative GiB values within range")
    return sum(math.ceil(x * GIB) for x in sizes)


def volume_for(target: str | Path) -> tuple[str, Path]:
    """Resolve existing junctions even when the job's final subdirectory has not been made."""
    value = str(target)
    if not value.strip():
        raise ValueError("No output folder")
    if os.name == "nt" and re.fullmatch("[a-zA-Z]:?", value):
        value = value[0] + ":\\"
    path = Path(value)
    if path.drive and (not path.is_absolute() or not _local_volume(path.anchor)):
        raise ValueError("Choose a folder on an available local drive")
    path = path.resolve()
    if not _local_volume(path.anchor):
        raise ValueError("The output must be on a local drive")
    while True:
        try:
            path.stat()
            break
        except FileNotFoundError:
            if path == path.parent:
                raise
            path = path.parent
    if not path.is_dir():
        raise ValueError("The output path is not a folder")
    return path.drive.upper() or "/", path


def _reservations():
    try:
        return storage.reservation_totals(), ""
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        return {}, f"Cannot verify storage reservations ({type(exc).__name__})"


def _capacity(drive, free, totals, error):
    key = drive.rstrip(":")
    reserved = totals.get(key, 0)
    return {
        "free_bytes": free, "reserved_bytes": reserved, "available_bytes": free - reserved,
        "reserved_gb": round(reserved / GIB, 2), "available_gb": round((free - reserved) / GIB, 2),
        "floor_gb": storage.RESERVE_GB.get(key, storage.DEFAULT_RESERVE_GB),
        "storage_error": error or ("D: needs owner/Kilo approval for large writes" if key == "D" else ""),
    }


def drives() -> list[dict[str, Any]]:
    """Return mounted local drives with free/used/total GB and safety role tags."""
    sys_drv = _system_drive()
    out: list[dict[str, Any]] = []
    totals, error = _reservations()
    if os.name == "nt":
        roots = [f"{ch}:\\" for ch in string.ascii_uppercase if _local_volume(f"{ch}:\\")]
    else:
        roots = ["/"]
    for root in roots:
        drv = root.rstrip("\\/").upper() or "/"
        try:
            u = shutil.disk_usage(root)
        except OSError:
            continue
        if u.total <= 0:
            continue
        cloud = _is_cloud_mount(root)
        role = "cloud_mount" if cloud else ("system" if drv == sys_drv else "data")
        out.append({
            "drive": drv,
            "root": root,
            "total_gb": round(u.total / GIB, 1),
            "used_gb": round(u.used / GIB, 1),
            "free_gb": round(u.free / GIB, 2),
            "free_pct": round(100.0 * u.free / u.total, 1),
            "role": role,
            **_capacity(drv, u.free, totals, error),
        })
    return out


def _assess(row, min_free_gb, reserve_gb):
    floor = max(float(min_free_gb), float(row.get("floor_gb", 0)))
    required = _limits(floor, reserve_gb)
    available = row.get("available_bytes")
    if available is None:  # legacy callers may supply a synthetic drive list in GB
        available = int(float(row["free_gb"]) * GIB) - row.get("reserved_bytes", 0)
    delta = available - required
    block = row.get("storage_error")
    if row.get("role") == "cloud_mount":
        block = "cloud mount (not suitable for scratch I/O)"
    if block:
        reason = block
    elif delta < 0:
        short = math.ceil(-delta * 100 / GIB) / 100
        reason = f"LOW: short by {short:.2f} GiB"
    else:
        reason = f"OK: {delta / GIB:.2f} GiB to spare"
    detail = f"{available / GIB:.2f} GiB available, {required / GIB:.2f} required"
    if reserve_gb:
        detail += f" ({floor:g} floor + {reserve_gb:g} for the job)"
    return {
        **row, "ok": not block and delta >= 0,
        "min_free_gb": floor, "reserve_gb": float(reserve_gb),
        "required_bytes": required, "required_gb": required / GIB,
        "headroom_gb": round(delta / GIB, 3), "shortfall_bytes": max(0, -delta),
        "reason": reason if block else f"{reason}. {detail}",
    }


def check_space(drive_or_path: str | Path, min_free_gb: float = 15.0, reserve_gb: float = 12.0) -> dict[str, Any]:
    """Advisory only. Check the actual destination and active reservations at byte precision."""
    _limits(min_free_gb, reserve_gb)
    row = {"drive": "", "root": "", "free_gb": 0.0}
    try:
        drive, folder = volume_for(drive_or_path)
        root = folder.anchor
        row.update(drive=drive, root=root)
        free = shutil.disk_usage(folder).free
        totals, error = _reservations()
        row.update(_capacity(drive, free, totals, error))
        row.update(free_gb=round(free / GIB, 2),
                   role="cloud_mount" if _is_cloud_mount(root) else "data")
    except (OSError, RuntimeError, ValueError) as exc:
        row["storage_error"] = f"Cannot check output folder ({exc})"
    return _assess(row, min_free_gb, reserve_gb)


def recommend_drive(
    need_gb: float = 15.0,
    min_free_gb: float = 15.0,
    avoid_drives: set[str] | list[str] | None = None,
    drive_list: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Prefer a data volume with the most room after reservations and its drive-specific floor."""
    required = _limits(min_free_gb, need_gb)
    avoid = {str(d).rstrip(":\\/").upper() for d in (avoid_drives or ())}
    eligible, disqualified = [], []
    for row in drives() if drive_list is None else drive_list:
        check = _assess(row, min_free_gb, need_gb)
        excluded = row["drive"].rstrip(":\\/").upper() in avoid
        if excluded or not check["ok"]:
            disqualified.append({"drive": row["drive"], "free_gb": row["free_gb"],
                                 "why": "excluded by caller" if excluded else check["reason"],
                                 "shortfall_bytes": check["shortfall_bytes"]})
        else:
            eligible.append(check)
    eligible.sort(key=lambda d: (d.get("role", "data") != "data", -d["headroom_gb"], d["drive"]))
    pick = eligible[0] if eligible else {}
    return {
        "recommended": pick.get("drive"), "root": pick.get("root"), "free_gb": pick.get("free_gb", 0.0),
        "role": pick.get("role"), "need_gb": float(need_gb),
        "min_free_gb": pick.get("min_free_gb", float(min_free_gb)),
        "required_gb": pick.get("required_gb", required / GIB),
        "reason": (f"{pick['drive']} {pick['reason']}" if pick else
                   "No local drive qualifies after checking reservations and minimum free space."),
        "disqualified": disqualified,
    }


def _link(entry):
    return entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction())


def cache_links(root: Path) -> list[dict[str, Any]]:
    """Check linked cache paths without walking the target or counting its files twice."""
    rows = []
    try:
        if _link(root) or not root.is_dir():
            return []
        entries = list(root.iterdir())
    except OSError:
        return []
    for entry in entries:
        if not re.fullmatch(r"full_[a-z0-9_-]+", entry.name, re.I):
            continue
        try:
            if not _link(entry):
                continue
            raw = os.readlink(entry)
            if os.name == "nt" and raw.startswith("\\\\?\\"):
                raw = raw[4:]
                if raw.upper().startswith("UNC\\"):
                    raise ValueError("Network target")
            target = Path(raw)
            if not target.is_absolute():
                target = entry.parent / target
            ready = (_local_volume(target.anchor) and target.is_dir()
                     and not _link(target) and entry.samefile(target))
            drive = target.drive.upper() or "/"
        except (OSError, RuntimeError, ValueError):
            ready, drive = False, ""
        rows.append({"path": str(entry), "drive": drive, "reachable": ready})
    return sorted(rows, key=lambda item: item["path"])


def _dir_size(path: Path, max_files: int = 200_000) -> tuple[int, int, bool]:
    """Return `(bytes, file_count, truncated)` without following symlinks or modifying anything."""
    total = 0
    files = 0
    truncated = False
    if _link(path):
        return 0, 0, True
    if path.is_file():
        try:
            return path.stat().st_size, 1, False
        except OSError:
            return 0, 0, False
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if _link(entry):
                            continue
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            files += 1
                            if files >= max_files:
                                truncated = True
                                return total, files, truncated
                        elif entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                    except OSError:
                        truncated = True
                        continue
        except OSError:
            truncated = True
            continue
    return total, files, truncated


def _entry(path: Path, kind: str, note: str, max_files: int = 200_000) -> dict[str, Any] | None:
    if not path.exists():
        return None
    nbytes, nfiles, trunc = _dir_size(path, max_files=max_files)
    return {
        "path": str(path),
        "kind": kind,
        "size_mb": round(nbytes / MIB, 1),
        "size_gb": round(nbytes / GIB, 2),
        "files": nfiles,
        "truncated": trunc,
        "note": note,
        "read_only_review": True,
    }


def subfolder_breakdown(root: Path, limit: int = 12, max_files_per_dir: int = 40_000) -> list[dict[str, Any]]:
    """Read-only top subfolder sizes for large scratch directories like `E:\\zm_bo7_propmatch\\gw`."""
    if not root.is_dir() or _link(root):
        return []
    rows: list[dict[str, Any]] = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return []
    for entry in entries:
        try:
            if _link(entry) or not entry.is_dir(follow_symlinks=False):
                continue
        except OSError:
            continue
        nbytes, nfiles, trunc = _dir_size(Path(entry.path), max_files=max_files_per_dir)
        rows.append({
            "name": entry.name,
            "path": entry.path,
            "size_gb": round(nbytes / GIB, 2),
            "files": nfiles,
            "truncated": trunc,
        })
    rows.sort(key=lambda r: (-r["size_gb"], r["name"]))
    return rows[:limit]


def scan_cleanup_candidates(
    base_dir: Path = BASE,
    extra_roots: list[Path] | None = None,
    max_stale_hits: int = 40,
    quick: bool = False,
) -> list[dict[str, Any]]:
    """Read-only inventory of scratch/cache/partial/backup folders to inspect before manual cleanup.
    With `quick=True`, skips walking 200k-file external scratch trees so GUI dialogs open in <1s."""
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(path: Path, kind: str, note: str, max_files: int = 200_000) -> None:
        key = os.path.normcase(str(path))
        if key in seen or not path.exists() or _link(path):
            return
        seen.add(key)
        e = _entry(path, kind, note, max_files=max_files)
        if e is not None:
            items.append(e)

    # Known repo caches & build folders (fast)
    add(base_dir / "build_candidates", "build_candidates", "Old PyInstaller build candidates and _replaced_live backups")
    if not quick:
        add(base_dir / "exports" / "_upscale_cache", "upscale_cache", "Shared texture upscale cache")
        add(base_dir / "exports" / "_texture_cache", "texture_cache", "Shared DDS conversion cache")
        add(base_dir / "exports" / "_remaster_cache", "remaster_cache", "Shared remaster cache")
        add(base_dir / "exports" / "_port_pictures_cache", "port_pictures_cache", "Shared map picture cache")
        for p, kind, note in DEFAULT_SCRATCH_PATHS:
            add(p, kind, note)
    else:
        for p, kind, note in DEFAULT_SCRATCH_PATHS:
            if p.exists():
                items.append({
                    "path": str(p), "kind": kind, "size_mb": 0.0, "size_gb": 0.0,
                    "files": 0, "truncated": False, "quick_skipped": True,
                    "note": note + " (run without --quick to measure)", "read_only_review": True,
                })

    # Scan shallow depth (depth <= 2) for partial/killed/bak/part leftovers
    roots = [] if quick else [base_dir / "exports", base_dir / "build_candidates"]
    if not quick:
        roots.extend(p for p, _k, _n in DEFAULT_SCRATCH_PATHS[:3])
    if extra_roots:
        roots.extend(Path(r) for r in extra_roots)

    stale_hits = 0
    for root in roots:
        if not root.is_dir() or _link(root) or stale_hits >= max_stale_hits:
            continue
        for depth_root in [root]:
            try:
                children = list(os.scandir(depth_root))
            except OSError:
                continue
            for entry in children:
                if stale_hits >= max_stale_hits:
                    break
                ep = Path(entry.path)
                try:
                    if _link(entry):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if STALE_DIR_RE.search(entry.name):
                            add(ep, "stale_dir", f"Matches partial/killed/bak pattern ({entry.name})")
                            stale_hits += 1
                            continue
                        # One more level for playable.bak / *.part inside map folders
                        try:
                            with os.scandir(ep) as sub:
                                for sub_e in sub:
                                    if stale_hits >= max_stale_hits:
                                        break
                                    if _link(sub_e):
                                        continue
                                    sp = Path(sub_e.path)
                                    if sub_e.is_dir(follow_symlinks=False) and STALE_DIR_RE.search(sub_e.name):
                                        add(sp, "stale_dir", f"Nested backup/partial folder ({sub_e.name})")
                                        stale_hits += 1
                                    elif sub_e.is_file(follow_symlinks=False) and STALE_FILE_RE.search(sub_e.name):
                                        add(sp, "stale_file", f"Nested temp/part/prev.bak file ({sub_e.name})")
                                        stale_hits += 1
                        except OSError:
                            pass
                    elif entry.is_file(follow_symlinks=False) and STALE_FILE_RE.search(entry.name):
                        add(ep, "stale_file", f"Temp/part/prev.bak file ({entry.name})")
                        stale_hits += 1
                except OSError:
                    continue

    items.sort(key=lambda x: (-float(x["size_gb"]), x["path"]))
    return items


def scan(
    base_dir: Path = BASE,
    need_gb: float = 15.0,
    min_free_gb: float = 15.0,
    extra_roots: list[Path] | None = None,
    quick: bool = False,
    breakdown: bool = False,
    target: Path | None = None,
) -> dict[str, Any]:
    """Full read-only disk report: drives, recommended output drive, and cleanup candidates."""
    dlist = drives()
    rec = recommend_drive(need_gb=need_gb, min_free_gb=min_free_gb, drive_list=dlist)
    cands = scan_cleanup_candidates(base_dir=base_dir, extra_roots=extra_roots, quick=quick)
    top_roots = [c for c in cands if c["kind"] not in ("stale_dir", "stale_file") and not c.get("quick_skipped")]
    total_gb = round(sum(float(c["size_gb"]) for c in top_roots), 2)
    gw_top = subfolder_breakdown(DEFAULT_SCRATCH_PATHS[0][0]) if (breakdown and not quick and DEFAULT_SCRATCH_PATHS) else []
    return {
        "schema": "blackwing.disk_inspector/1",
        "read_only": True,
        "quick": quick,
        "drives": dlist,
        "recommendation": rec,
        "cache_links": cache_links(DEFAULT_SCRATCH_PATHS[0][0]) if DEFAULT_SCRATCH_PATHS else [],
        "target": str(target) if target is not None else None,
        "target_check": check_space(target, min_free_gb, need_gb) if target is not None else None,
        "candidates": cands,
        "gw_top_subfolders": gw_top,
        "tracked_scratch_gb": total_gb,
        "note": "Read-only scan. Review candidates before any manual owner-approved cleanup.",
    }


def format_report(data: dict[str, Any]) -> str:
    """Human-readable summary for CLI output and Studio Host dialog."""
    rec = data.get("recommendation") or {}
    lines = [f"Output estimate   {rec.get('need_gb', 0):g} GiB   |   Read-only check"]
    target = data.get("target_check")
    if target is not None:
        lines += [f"Selected folder   {data['target']}", f"Actual drive   {target['drive']}  {target['reason']}"]
    lines.append("Suggested drive   " + rec.get("reason", "Unavailable"))
    lines += ["", "Drive space in GiB"]
    blocked = {row["drive"]: row["why"] for row in rec.get("disqualified") or []}
    for d in data.get("drives") or []:
        label = d.get("role", "data").replace("_", " ")
        detail = f"{d['drive']}  {label}   {d['free_gb']:.2f} free"
        if not d.get("storage_error") and label != "cloud mount":
            detail += (f"   {d.get('reserved_gb', 0):.2f} reserved"
                       f"   {d.get('available_gb', d['free_gb']):.2f} available"
                       f"   keep {d.get('floor_gb', 0):g}")
        lines.append(detail)
        if d["drive"] in blocked:
            lines.append("    " + blocked[d["drive"]])

    links = data.get("cache_links", [])
    if links:
        offline = [r for r in links if not r["reachable"]]
        drives_seen = sorted({r["drive"] for r in links if r["reachable"]})
        lines += ["", f"Linked export caches   {len(links) - len(offline)}/{len(links)} reachable"
                  + (" on " + ", ".join(drives_seen) if drives_seen else "")]
        for row in offline[:6]:
            lines.append("    Check the target drive for " + row["path"])
        if len(offline) > 6:
            lines.append(f"    {len(offline) - 6} more unavailable. See the JSON report.")
    cands = data.get("candidates") or []
    lines.append("")
    lines.append(f"Scratch, caches and backups   {data.get('tracked_scratch_gb', 0):.2f} GiB measured")
    lines.append("Sizes include files in use and backups. They do not measure reclaimable space.")
    if not cands:
        lines.append("  (none found)")
    else:
        for c in cands[:20]:
            if not c.get("quick_skipped"):
                trunc = "+" if c.get("truncated") else ""
                lines.append(f"  {c['size_gb']:6.2f} GiB ({c['files']}{trunc} files)  [{c['kind']}]  {c['path']}")
        skipped = sum(1 for c in cands if c.get("quick_skipped"))
        if skipped:
            lines.append(f"Quick scan skipped {skipped} large folders. Run bw_disk_inspector.py to measure them.")
        if len(cands) > 20:
            lines.append(f"  ... and {len(cands) - 20} more (use --json to view all)")
    gw_top = data.get("gw_top_subfolders") or []
    if gw_top:
        lines.append("")
        lines.append("Top subfolders in E:\\zm_bo7_propmatch\\gw:")
        for row in gw_top:
            trunc = "+" if row.get("truncated") else ""
            lines.append(f"  {row['size_gb']:6.2f} GiB ({row['files']}{trunc} files)  {row['name']}")
    lines.append("")
    lines.append("No files were modified or deleted. Ask the owner before deleting anything.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true", help="Emit JSON report")
    ap.add_argument("--need-gb", type=float, default=15.0, help="Estimated job output GB")
    ap.add_argument("--min-free-gb", type=float, default=15.0, help="Free-space floor GB to keep")
    ap.add_argument("--base", type=Path, default=BASE, help="Repo base dir override")
    ap.add_argument("--target", type=Path, help="Check the real drive behind this output folder")
    ap.add_argument("--quick", action="store_true", help="Instant drive + repo build_candidates check (skip 200k-file walks)")
    ap.add_argument("--breakdown", action="store_true", help="Include top 12 subfolder sizes in E:\\zm_bo7_propmatch\\gw")
    args = ap.parse_args(argv)
    try:
        data = scan(base_dir=args.base, need_gb=args.need_gb, min_free_gb=args.min_free_gb,
                    quick=args.quick, breakdown=args.breakdown, target=args.target)
    except ValueError as exc:
        ap.error(str(exc))
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(format_report(data))
    return 0 if args.target is None or data["target_check"]["ok"] else 76


if __name__ == "__main__":
    raise SystemExit(main())
