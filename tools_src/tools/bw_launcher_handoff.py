"""bw_launcher_handoff.py - Safe file-only 'Send to Kronos' staged handoff helper.

Rules enforced:
- Strictly file-based copy only (no memory injection, exe/DLL edits, or process dumping).
- Refuses targets inside official Steam / Battle.net / Xbox / Epic retail BO7 / CoD HQ folders
  or D:\\zm_bo7_publish.
- Validates registry isolation via blackwing_validate.py before copying; blocks on conflicts.
- Copies only the validated handoff package (glTF/GLB/OBJ/MTL, entities.json, models.json,
  tour_summary.json, and valid .dds textures) into <kronos_client_dir>/blackwing_handoff/<slot_id>/.
- Backs up any existing slot folder to <slot_id>.bak before swapping in the new copy.
- Logs copied file list and total byte size to exports/logs/.
"""
from __future__ import annotations

import csv
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

BASE = Path(__file__).resolve().parents[1]
_SLOT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_HANDOFF_EXTS = {".gltf", ".glb", ".obj", ".mtl", ".dds"}
_HANDOFF_JSONS = {"entities.json", "models.json", "tour_summary.json"}
_BLOCKING_PROC_TOKENS = ("kronos", "depotdownloader")
_RETAIL_MARKERS = (
    r"steamapps\common\call of duty",
    r"steamapps\common\call of duty hq",
    r"steamapps\common\black ops 7",
    r"battle.net\call of duty",
    r"program files (x86)\call of duty",
    r"program files\call of duty",
    r"xboxgames\call of duty",
    r"d:\zm_bo7_publish",
)


@dataclass
class HandoffResult:
    ok: bool
    slot_id: str
    target_dir: str = ""
    backup_dir: str = ""
    files_copied: list[str] = field(default_factory=list)
    total_bytes: int = 0
    log_path: str = ""
    message: str = ""
    errors: list[str] = field(default_factory=list)
    pre_check: dict = field(default_factory=dict)
    dry_run: bool = False
    checks: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def format_dry_run_report(result: HandoffResult) -> str:
    """Format a compact PASS/FAIL table for the Dry-Run Report popup."""
    lines = [
        f"=== Send to Kronos Dry-Run Report ({result.slot_id}) ===",
        f"Target: {result.target_dir or '(not set)'}",
        "",
    ]
    for label, status in (result.checks or {}).items():
        tag = "PASS" if str(status).startswith("PASS") else "FAIL"
        lines.append(f"  {tag:4s}  {label:20s}  {status}")
    lines.append("")
    lines.append(
        f"Would copy: {len(result.files_copied)} file(s), {result.total_bytes:,} bytes"
    )
    if result.errors:
        lines.append("Issues:")
        for e in result.errors:
            lines.append(f"  FAIL  {e}")
    lines.append("")
    lines.append("No folders were created, no backups were renamed, and no files were copied.")
    return "\n".join(lines)


def list_running_processes() -> list[str]:
    """Read-only active process name list (Windows tasklist, Linux /proc, macOS ps)."""
    names: list[str] = []
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                shell=False,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0:
                for row in csv.reader(io.StringIO(proc.stdout)):
                    if row and row[0].strip():
                        names.append(row[0].strip())
        except (OSError, subprocess.TimeoutExpired):
            return []
        return names
    # Linux /proc (no external tool required)
    proc_dir = Path("/proc")
    if proc_dir.is_dir():
        for entry in proc_dir.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
                if comm:
                    names.append(comm)
            except OSError:
                continue
        if names:
            return names
    # macOS / fallback POSIX
    try:
        proc = subprocess.run(
            ["ps", "-A", "-o", "comm="],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            shell=False,
            timeout=10,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                val = line.strip()
                if val:
                    names.append(os.path.basename(val))
    except (OSError, subprocess.TimeoutExpired):
        return []
    return names


def _is_file_locked(path: Path) -> str | None:
    """Non-destructive exclusive open check; returns reason string if locked, else None."""
    try:
        if os.name == "nt":
            GENERIC_READ = 0x80000000
            OPEN_EXISTING = 3
            FILE_ATTRIBUTE_NORMAL = 0x80
            INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
            k32 = ctypes.windll.kernel32
            k32.CreateFileW.restype = ctypes.c_void_p
            k32.CreateFileW.argtypes = [
                ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
            ]
            k32.CloseHandle.argtypes = [ctypes.c_void_p]
            # dwShareMode=0 demands exclusive read without modifying file bytes or timestamps.
            handle = k32.CreateFileW(str(path), GENERIC_READ, 0, None, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None)
            if handle is None or handle == INVALID_HANDLE_VALUE:
                err = ctypes.GetLastError()
                return f"locked or inaccessible (Win32 error {err})"
            k32.CloseHandle(handle)
            return None
        import fcntl
        with path.open("rb") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
        return None
    except (PermissionError, BlockingIOError, OSError) as exc:
        return str(exc) or exc.__class__.__name__


def check_kronos_ready_for_copy(
    target_dir: str | Path,
    slot_id: str | None = None,
    *,
    proc_lister: Callable[[], list[str]] | None = None,
    file_locker: Callable[[Path], str | None] | None = None,
) -> dict:
    """Cross-platform pre-copy checks: running Kronos/downloader processes and locked target files."""
    procs = (proc_lister or list_running_processes)()
    matched_procs = sorted({
        p for p in procs
        if isinstance(p, str) and any(tok in p.lower() for tok in _BLOCKING_PROC_TOKENS)
    })

    locked_files: list[str] = []
    target = Path(target_dir)
    handoff_dir = target / "blackwing_handoff"
    check_roots = (
        [handoff_dir / slot_id, handoff_dir / f"{slot_id}.bak"]
        if slot_id
        else [handoff_dir]
    )
    locker = file_locker or _is_file_locked
    for check_root in check_roots:
        if not check_root.is_dir():
            continue
        for p in sorted(check_root.rglob("*")):
            if not p.is_file():
                continue
            reason = locker(p)
            if reason:
                locked_files.append(f"{p}: {reason}")

    parts: list[str] = []
    if matched_procs:
        parts.append("Close running process(es) first: " + ", ".join(matched_procs))
    if locked_files:
        shown = "; ".join(locked_files[:5])
        extra = f" (+{len(locked_files) - 5} more)" if len(locked_files) > 5 else ""
        parts.append(f"Target file(s) locked: {shown}{extra}")
    ok = not matched_procs and not locked_files
    return {
        "ok": ok,
        "running_processes": matched_procs,
        "locked_files": locked_files,
        "message": "PASS: no blocking processes or locked files" if ok else " | ".join(parts),
    }


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(Path(path).resolve())))


def is_retail_bo7_path(path: str | Path) -> tuple[bool, str]:
    """Return (blocked, reason) if path points inside an official retail BO7/CoD HQ folder or publish dir."""
    if not path or not str(path).strip():
        return True, "Kronos client folder is not set"
    p = Path(path)
    norm = _norm(p)
    for marker in _RETAIL_MARKERS:
        m = os.path.normcase(marker)
        if m in norm:
            return True, f"Refusing protected retail/publish path ({marker})"
    # Walk up briefly to catch renamed official Call of Duty HQ installs containing cod.exe + _retail_.
    for cand in (p, *list(p.parents)[:3]):
        try:
            if (cand / "_retail_").is_dir() or ((cand / "cod.exe").is_file() and (cand / "steam_api64.dll").is_file()):
                return True, f"Refusing official retail Call of Duty install at {cand}"
        except OSError:
            continue
    return False, ""


def _load_validate(base: Path):
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))
    try:
        import blackwing_validate as V
        return V
    except Exception:
        return None


def _is_link_or_junction(path: Path) -> bool:
    try:
        return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())
    except OSError:
        return True


def collect_handoff_files(source_dir: str | Path) -> tuple[list[tuple[Path, Path]], list[str]]:
    """Return ([(src_file, rel_path), ...], errors) for allowlisted handoff files only."""
    root = Path(source_dir).resolve()
    if not root.is_dir():
        return [], [f"Source folder does not exist: {root}"]
    files: list[tuple[Path, Path]] = []
    errors: list[str] = []
    for p in sorted(root.rglob("*")):
        if _is_link_or_junction(p):
            errors.append(f"Unsupported symlink/junction skipped: {p.name}")
            continue
        if not p.is_file():
            continue
        try:
            if not p.resolve().is_relative_to(root):
                errors.append(f"External file rejected: {p.name}")
                continue
            if p.stat().st_nlink > 1:
                errors.append(f"Hardlinked file rejected: {p.name}")
                continue
        except OSError as exc:
            errors.append(f"Unreadable file {p.name}: {exc}")
            continue
        low = p.name.lower()
        ext = p.suffix.lower()
        if low in _HANDOFF_JSONS or ext in _HANDOFF_EXTS or (p.parent == root and low in {"materials.json", "lighting.json", "environment_fx.json"}):
            if ext == ".dds":
                try:
                    with p.open("rb") as h:
                        if h.read(4) != b"DDS ":
                            errors.append(f"Invalid DDS header: {p.relative_to(root).as_posix()}")
                            continue
                except OSError as exc:
                    errors.append(f"Unreadable DDS {p.name}: {exc}")
                    continue
            files.append((p, p.relative_to(root)))
    return files, errors


def _write_handoff_log(base: Path, lines: list[str], log_writer: Callable | None = None) -> str:
    if log_writer is not None:
        return str(log_writer("kronos_handoff", lines, base))
    V = _load_validate(base)
    if V is not None and callable(getattr(V, "write_log", None)):
        try:
            return str(V.write_log("kronos_handoff", lines, base))
        except Exception:
            pass
    logs = base / "exports" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = logs / f"kronos_handoff_{ts}.log"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def send_to_kronos(
    slot_id: str,
    source_dir: str | Path,
    kronos_client_dir: str | Path,
    *,
    base: Path = BASE,
    validator: Callable[[Path], dict] | None = None,
    log_writer: Callable | None = None,
    proc_lister: Callable[[], list[str]] | None = None,
    file_locker: Callable[[Path], str | None] | None = None,
    dry_run: bool = False,
) -> HandoffResult:
    """Validate and safely copy a slot's handoff package into <kronos_client_dir>/blackwing_handoff/<slot_id>/.

    When dry_run=True, runs all checks and writes a DRY-RUN log under base/exports/logs/ without
    creating any Kronos directories, renaming backups, or copying any files.
    """
    checks = {
        "Validation": "FAIL (invalid slot_id)",
        "Retail-Path Safety": "FAIL (not checked)",
        "Running Processes": "FAIL (not checked)",
        "File Locks": "FAIL (not checked)",
    }
    if not isinstance(slot_id, str) or not _SLOT_RE.fullmatch(slot_id):
        res = HandoffResult(False, str(slot_id), message="Invalid slot_id.", errors=["Invalid slot_id shape."], dry_run=dry_run, checks=checks)
        if dry_run:
            res.log_path = _write_handoff_log(base, ["DRY-RUN Send to Kronos", format_dry_run_report(res)], log_writer=log_writer)
        return res

    target_preview = str(Path(kronos_client_dir) / "blackwing_handoff" / slot_id) if kronos_client_dir else ""
    all_errors: list[str] = []

    # 1. Retail-path safety check.
    blocked, why = is_retail_bo7_path(kronos_client_dir)
    if blocked:
        checks["Retail-Path Safety"] = f"FAIL ({why})"
        all_errors.append(why)
        if not dry_run:
            return HandoffResult(False, slot_id, target_dir=target_preview, message=why, errors=[why], dry_run=False, checks=checks)
    else:
        src_check = Path(source_dir).resolve()
        cli_check = Path(kronos_client_dir).resolve()
        if cli_check == src_check or cli_check.is_relative_to(src_check):
            msg = "Target Kronos folder cannot be inside the source export folder."
            checks["Retail-Path Safety"] = f"FAIL ({msg})"
            all_errors.append(msg)
            if not dry_run:
                return HandoffResult(False, slot_id, target_dir=target_preview, message=msg, errors=[msg], dry_run=False, checks=checks)
        else:
            checks["Retail-Path Safety"] = "PASS (isolated target path)"

    src = Path(source_dir).resolve()
    client = Path(kronos_client_dir).resolve() if kronos_client_dir else None
    target = (client / "blackwing_handoff" / slot_id) if client else None

    # 2. Validation check (registry isolation + allowlisted handoff files).
    V = _load_validate(base)
    iso = None
    if validator is not None:
        iso = validator(base)
    elif V is not None and callable(getattr(V, "registry_isolation", None)):
        iso = V.registry_isolation(base)
    val_errs: list[str] = []
    if isinstance(iso, dict) and iso.get("status") == "FAIL":
        dups = iso.get("duplicates") or []
        val_errs.extend([iso.get("error")] if iso.get("error") else [
            f"ID conflict: {d.get('key')}={d.get('value')} ({', '.join(d.get('where') or ())})" for d in dups
        ])

    if (src / "asset_bundle.json").is_file():
        import bw_asset_bundle
        files, collect_errs = bw_asset_bundle.collect(src)
        if src.name != slot_id or src.parent != (Path(base).resolve() / "exports/asset_bundles"):
            collect_errs.append("Bundle slot or location mismatch.")
    else:
        files, collect_errs = collect_handoff_files(src)
    val_errs.extend(collect_errs)
    if not files and not collect_errs:
        val_errs.append("No handoff files found (expected glTF/GLB/OBJ/MTL, entities.json, models.json, tour_summary.json, or .dds).")
    if val_errs:
        checks["Validation"] = f"FAIL ({len(val_errs)} issue(s))"
        all_errors.extend(val_errs)
        if not dry_run:
            return HandoffResult(False, slot_id, target_dir=str(target or ""), message="Validation failed; handoff blocked.", errors=val_errs, dry_run=False, checks=checks)
    else:
        checks["Validation"] = f"PASS ({len(files)} handoff file(s))"

    # 3. Pre-copy process & file-lock checks (non-destructive).
    pre = check_kronos_ready_for_copy(client, slot_id, proc_lister=proc_lister, file_locker=file_locker) if client else {
        "ok": False, "running_processes": [], "locked_files": [], "message": "Kronos client folder is not set"
    }
    if pre["running_processes"]:
        proc_msg = "Close running process(es): " + ", ".join(pre["running_processes"])
        checks["Running Processes"] = f"FAIL ({proc_msg})"
        all_errors.append("Running process(es): " + ", ".join(pre["running_processes"]))
    else:
        checks["Running Processes"] = "PASS (none detected)"
    if pre["locked_files"]:
        checks["File Locks"] = f"FAIL ({len(pre['locked_files'])} locked file(s))"
        all_errors.extend(f"Locked: {x}" for x in pre["locked_files"])
    else:
        checks["File Locks"] = "PASS (no locked files)"

    planned: list[str] = []
    total_bytes = 0
    for src_file, rel in files:
        try:
            size = src_file.stat().st_size
        except OSError:
            size = 0
        total_bytes += size
        planned.append(f"{rel.as_posix()} ({size:,} B)")

    if dry_run:
        ok = not all_errors
        res = HandoffResult(
            ok=ok,
            slot_id=slot_id,
            target_dir=str(target or target_preview),
            files_copied=planned,
            total_bytes=total_bytes,
            message=("DRY-RUN PASS: ready to copy" if ok else "DRY-RUN FAIL: see checks"),
            errors=all_errors,
            pre_check=pre,
            dry_run=True,
            checks=checks,
        )
        res.log_path = _write_handoff_log(base, ["DRY-RUN Send to Kronos", format_dry_run_report(res)], log_writer=log_writer)
        return res

    if not pre["ok"]:
        return HandoffResult(False, slot_id, target_dir=str(target or ""), message=pre["message"], errors=all_errors, pre_check=pre, dry_run=False, checks=checks)

    assert client is not None and target is not None
    # Step 4: stage copy in sibling temp dir, back up prior folder to <slot_id>.bak, swap in.
    handoff_root = client / "blackwing_handoff"
    backup = handoff_root / f"{slot_id}.bak"
    staging = handoff_root / f".{slot_id}.bw_tmp_{uuid.uuid4().hex[:8]}"

    copied: list[str] = []
    total_bytes = 0
    backup_used = ""
    try:
        handoff_root.mkdir(parents=True, exist_ok=True)
        staging.mkdir(parents=True, exist_ok=False)
        for src_file, rel in files:
            dst_file = staging / rel
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            size = dst_file.stat().st_size
            total_bytes += size
            copied.append(f"{rel.as_posix()} ({size:,} B)")

        if target.exists():
            if backup.exists():
                prev_bak = handoff_root / f".{slot_id}.bak_old_{uuid.uuid4().hex[:8]}"
                os.replace(backup, prev_bak)
            else:
                prev_bak = None
            try:
                os.replace(target, backup)
                backup_used = str(backup)
            except Exception:
                if prev_bak and prev_bak.exists() and not backup.exists():
                    os.replace(prev_bak, backup)
                raise
            if prev_bak and prev_bak.exists():
                shutil.rmtree(prev_bak, ignore_errors=True)

        os.replace(staging, target)
    except Exception as exc:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if backup_used and not target.exists() and Path(backup_used).exists():
            os.replace(backup_used, target)
        msg = f"Handoff failed: {exc}"
        return HandoffResult(False, slot_id, target_dir=str(target), message=msg, errors=[str(exc)], pre_check=pre, dry_run=False, checks=checks)

    lines = [
        f"Send to Kronos handoff: {slot_id}",
        f"Target: {target}",
        f"Pre-copy checks: {pre['message']}",
        f"Backup: {backup_used or '(none - fresh copy)'}",
        f"Files copied: {len(copied)}, Total bytes: {total_bytes:,}",
        *copied,
    ]
    log_path = _write_handoff_log(base, lines, log_writer=log_writer)
    return HandoffResult(
        ok=True,
        slot_id=slot_id,
        target_dir=str(target),
        backup_dir=backup_used,
        files_copied=copied,
        total_bytes=total_bytes,
        log_path=log_path,
        message=f"Copied {len(copied)} file(s) ({total_bytes:,} B) to {target}.",
        pre_check=pre,
        dry_run=False,
        checks=checks,
    )


def get_dir_stats(target_dir: str | Path) -> tuple[int, int]:
    """Recursively return (file_count, total_bytes) for regular files, skipping unreadable entries."""
    root = Path(target_dir)
    if not root.is_dir():
        return (0, 0)
    count = 0
    total = 0
    try:
        entries = list(root.rglob("*"))
    except OSError:
        return (0, 0)
    for p in entries:
        try:
            if p.is_symlink() or not p.is_file():
                continue
            total += p.stat().st_size
            count += 1
        except (OSError, PermissionError):
            continue
    return (count, total)


def format_bytes(num_bytes: int) -> str:
    """Format byte count into clean human-readable B / KB / MB / GB units."""
    val = float(max(0, int(num_bytes)))
    for unit in ("B", "KB", "MB"):
        if val < 1024.0 or unit == "B" and val < 1024.0:
            return f"{int(val)} B" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.2f} GB"


def format_backup_info(bak_dir: str | Path, *, now: float | None = None) -> str:
    """Return 'No backup' or 'Backup: Dec 25, 2026 23:14 (14m ago)' using stdlib only."""
    p = Path(bak_dir)
    if not p.is_dir():
        return "No backup"
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return "No backup"
    ref = time.time() if now is None else float(now)
    age_sec = max(0, int(ref - mtime))
    if age_sec < 60:
        age = "just now"
    elif age_sec < 3600:
        age = f"{age_sec // 60}m ago"
    elif age_sec < 86400:
        age = f"{age_sec // 3600}h ago"
    else:
        age = f"{age_sec // 86400}d ago"
    date_str = datetime.fromtimestamp(mtime).strftime("%b %d, %Y %H:%M")
    return f"Backup: {date_str} ({age})"


def backup_status(kronos_client_dir: str | Path | None, slot_id: str | None, *, now: float | None = None) -> dict:
    """Return backup presence, path, label, mtime, snapshot stats, and confirmation text for the UI."""
    if not kronos_client_dir or not slot_id or not _SLOT_RE.fullmatch(slot_id):
        return {
            "exists": False, "path": "", "label": "No backup", "mtime": None,
            "file_count": 0, "total_bytes": 0, "size_label": "0 B", "confirm_message": "",
        }
    bak = Path(kronos_client_dir) / "blackwing_handoff" / f"{slot_id}.bak"
    if not bak.is_dir():
        return {
            "exists": False, "path": str(bak), "label": "No backup", "mtime": None,
            "file_count": 0, "total_bytes": 0, "size_label": "0 B", "confirm_message": "",
        }
    try:
        mtime = bak.stat().st_mtime
    except OSError:
        return {
            "exists": False, "path": str(bak), "label": "No backup", "mtime": None,
            "file_count": 0, "total_bytes": 0, "size_label": "0 B", "confirm_message": "",
        }
    label = format_backup_info(bak, now=now)
    date_part = label.removeprefix("Backup: ")
    file_count, total_bytes = get_dir_stats(bak)
    size_label = format_bytes(total_bytes)
    confirm = (
        f"Slot: {slot_id}\n"
        f"Backup Date: {date_part}\n"
        f"Snapshot Contents: {file_count} files · {size_label}\n\n"
        f"The current '{slot_id}/' folder will be swapped to '{slot_id}.bak/' so this restore stays reversible."
    )
    return {
        "exists": True,
        "path": str(bak),
        "label": label,
        "mtime": mtime,
        "file_count": file_count,
        "total_bytes": total_bytes,
        "size_label": size_label,
        "confirm_message": confirm,
    }


def restore_kronos_backup(
    slot_id: str,
    kronos_client_dir: str | Path,
    *,
    base: Path = BASE,
    proc_lister: Callable[[], list[str]] | None = None,
    file_locker: Callable[[Path], str | None] | None = None,
    log_writer: Callable | None = None,
) -> HandoffResult:
    """Reversibly swap <slot_id>.bak into <slot_id> after retail-path, process, and lock checks."""
    if not isinstance(slot_id, str) or not _SLOT_RE.fullmatch(slot_id):
        return HandoffResult(False, str(slot_id), message="Invalid slot_id.", errors=["Invalid slot_id shape."])
    blocked, why = is_retail_bo7_path(kronos_client_dir)
    if blocked:
        return HandoffResult(False, slot_id, message=why, errors=[why])

    client = Path(kronos_client_dir).resolve()
    handoff_root = client / "blackwing_handoff"
    target = handoff_root / slot_id
    backup = handoff_root / f"{slot_id}.bak"
    if not backup.is_dir():
        msg = f"No backup found at {backup}."
        return HandoffResult(False, slot_id, target_dir=str(target), backup_dir=str(backup), message=msg, errors=[msg])

    pre = check_kronos_ready_for_copy(client, slot_id, proc_lister=proc_lister, file_locker=file_locker)
    if not pre["ok"]:
        errs = []
        if pre["running_processes"]:
            errs.append("Running process(es): " + ", ".join(pre["running_processes"]))
        errs.extend(f"Locked: {x}" for x in pre["locked_files"])
        return HandoffResult(False, slot_id, target_dir=str(target), backup_dir=str(backup), message=pre["message"], errors=errs, pre_check=pre)

    bak_label = format_backup_info(backup)
    file_count, total_bytes = get_dir_stats(backup)
    size_label = format_bytes(total_bytes)
    rollback_tmp = handoff_root / f"{slot_id}.rollback_tmp"
    if rollback_tmp.exists():
        rollback_tmp = handoff_root / f"{slot_id}.rollback_tmp_{uuid.uuid4().hex[:6]}"
    had_target = target.exists()
    moved_current = False
    moved_backup = False
    try:
        if had_target:
            os.replace(target, rollback_tmp)
            moved_current = True
        os.replace(backup, target)
        moved_backup = True
        if moved_current:
            os.replace(rollback_tmp, backup)
    except Exception as exc:
        if moved_backup and target.exists() and not backup.exists():
            os.replace(target, backup)
        if moved_current and rollback_tmp.exists() and not target.exists():
            os.replace(rollback_tmp, target)
        msg = f"Restore failed: {exc}"
        return HandoffResult(False, slot_id, target_dir=str(target), backup_dir=str(backup), message=msg, errors=[str(exc)], pre_check=pre)

    lines = [
        f"Restore Backup (.bak): {slot_id}",
        f"Target: {target}",
        f"Restored from: {bak_label}",
        f"Snapshot Contents: {file_count} files · {size_label}",
        f"Pre-copy checks: {pre['message']}",
        f"Reversible swap: {'previous live folder moved to .bak' if had_target else 'no prior live folder'}",
    ]
    log_path = _write_handoff_log(base, lines, log_writer=log_writer)
    return HandoffResult(
        ok=True,
        slot_id=slot_id,
        target_dir=str(target),
        backup_dir=str(backup) if had_target else "",
        total_bytes=total_bytes,
        log_path=log_path,
        message=f"Restored {slot_id} ({file_count} files · {size_label}) from {bak_label}.",
        pre_check=pre,
    )
