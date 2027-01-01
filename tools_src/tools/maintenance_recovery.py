"""Shared maintenance and recovery helpers used by existing Blackwing tools.

All checks are read-only unless a caller explicitly requests rollback after a failed
validation. This module never launches the game, installs mods, or clears active locks.
"""
from __future__ import annotations

import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_checkpoint(root: str | Path, task: str, status: str, evidence=None, next_steps=None,
                     checkpoint_path: str | Path | None = None) -> dict:
    """Append a durable, timestamped resume point for Codex/Claude handoff."""
    base = Path(root).resolve()
    path = Path(checkpoint_path).resolve() if checkpoint_path else base / "data" / "research" / "resume_checkpoint.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    event = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "task": str(task),
             "status": str(status), "evidence": evidence or {}, "next_steps": list(next_steps or [])}
    events = list(data.get("events") or [])
    events.append(event)
    data.update({"schema": "blackwing_resume_checkpoint/1", "updated_at": event["at"],
                 "current_task": str(task), "current_status": str(status), "events": events[-250:]})
    _atomic_json(path, data)
    return {"path": str(path), "event": event, "event_count": len(data["events"])}


EXPERIMENT_RECORD_SCHEMA = "blackwing_runtime_experiment/2"
EXPERIMENT_DETAIL_DEFAULTS = {
    "hypothesis": "unknown",
    "category": "unknown",
    "required_capability": "unknown",
    "prior_experiments": "unknown",
    "implementation_requirements": "unknown",
    "expected_result": "unknown",
    "actual_result": "unknown",
    "failure_reason": "unknown",
    "runtime_verification": "unknown",
    "affected_tools": "unknown",
    "next_action": "unknown",
}


def _as_text_list(value):
    if value is None:
        return None
    if isinstance(value, str):
        return [value] if value else []
    return [str(item) for item in value]


def record_experiment(root: str | Path, experiment_id: str, approach: str, status: str,
                      evidence=None, reason: str = "", next_step: str = "", *,
                      hypothesis=None, category=None, required_capability=None,
                      prior_experiments=None, implementation_requirements=None,
                      expected_result=None, actual_result=None, failure_reason=None,
                      runtime_verification=None, affected_tools=None, next_action=None) -> dict:
    """Persist an evidence-rich experiment record without breaking legacy callers.

    The log remains a JSON list for compatibility. Existing rows are retained and
    receive explicit ``unknown`` values for newly required fields. Re-recording an
    id updates that record but keeps its unmentioned details and any extension keys.
    The legacy ``reason`` and ``next_step`` arguments remain available and also map
    to ``failure_reason`` and ``next_action`` when those new arguments are omitted.
    """
    path = Path(root).resolve() / "data" / "research" / "native_runtime_experiment_log.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else []
    except (OSError, ValueError):
        rows = []
    if not isinstance(rows, list):
        rows = []
    experiment_id = str(experiment_id)
    previous = next((old for old in reversed(rows)
                     if isinstance(old, dict) and old.get("id") == experiment_id), {})
    # Upgrade legacy rows in place as they are carried forward, without deleting
    # their original values or unknown extension fields.
    preserved = []
    for old in rows:
        if isinstance(old, dict) and old.get("id") == experiment_id:
            continue
        if isinstance(old, dict):
            migrated = dict(old)
            migrated.setdefault("record_schema", EXPERIMENT_RECORD_SCHEMA)
            for key, default in EXPERIMENT_DETAIL_DEFAULTS.items():
                if key not in migrated or migrated[key] is None or migrated[key] == "":
                    migrated[key] = default
            if migrated.get("failure_reason") == "unknown" and migrated.get("reason"):
                migrated["failure_reason"] = str(migrated["reason"])
            if migrated.get("next_action") == "unknown" and migrated.get("next_step"):
                migrated["next_action"] = str(migrated["next_step"])
            preserved.append(migrated)
        else:
            preserved.append(old)

    row = dict(previous) if isinstance(previous, dict) else {}
    row.update({"record_schema": EXPERIMENT_RECORD_SCHEMA,
                "id": experiment_id,
                "at": datetime.datetime.now().isoformat(timespec="seconds"),
                "approach": str(approach), "status": str(status),
                "evidence": evidence if evidence is not None else row.get("evidence", {}),
                "reason": str(reason), "next_step": str(next_step)})
    supplied = {
        "hypothesis": hypothesis,
        "category": category,
        "required_capability": required_capability,
        "prior_experiments": _as_text_list(prior_experiments),
        "implementation_requirements": _as_text_list(implementation_requirements),
        "expected_result": expected_result,
        "actual_result": actual_result,
        "failure_reason": failure_reason if failure_reason is not None else (str(reason) if reason else None),
        "runtime_verification": runtime_verification,
        "affected_tools": _as_text_list(affected_tools),
        "next_action": next_action if next_action is not None else (str(next_step) if next_step else None),
    }
    for key, default in EXPERIMENT_DETAIL_DEFAULTS.items():
        value = supplied[key]
        if value is not None:
            row[key] = value
        elif key not in row:
            row[key] = default
        elif key == "failure_reason" and row[key] == "unknown" and reason:
            row[key] = str(reason)
        elif key == "next_action" and row[key] == "unknown" and next_step:
            row[key] = str(next_step)
    rows = preserved
    rows.append(row)
    _atomic_json(path, rows)
    return {"path": str(path), "record": row}


def concurrent_edit_report(root: str | Path, lock_dir: str | Path | None = None) -> dict:
    """Report live cooperative locks without guessing which application authored unlocked edits."""
    import edit_lock
    d = Path(lock_dir) if lock_dir else Path(root).resolve() / "data" / "locks"
    rows = edit_lock.status(str(d))
    active = [r for r in rows if not r.get("stale")]
    return {"active_locks": active, "stale_locks": [r for r in rows if r.get("stale")],
            "possible_conflicts": [r for r in active if str(r.get("owner", "")).casefold() in {"claude", "codex"}],
            "author_attribution": "only cooperative lock owners are identified; unlocked file changes are unattributed"}


def inspect_build_report(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_file():
        return {"available": False, "path": str(p), "incomplete": [], "recoverable": False}
    try:
        report = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return {"available": True, "path": str(p), "error": str(exc), "incomplete": [], "recoverable": False}
    rows = report.get("tools") if isinstance(report, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return {"available": True, "path": str(p), "error": "Invalid EXE build report",
                "incomplete": [], "recoverable": False}
    incomplete = [r for r in rows if r.get("status") not in {"built", "ok", "unchanged"} or
                  (r.get("smoke") and r.get("smoke") not in {"ok", "passed"})]
    return {"available": True, "path": str(p), "started": report.get("started"),
            "finished": report.get("finished"), "tool_count": len(rows or []), "incomplete": incomplete,
            "recoverable": bool(incomplete), "report_source": report}


def fingerprint_files(paths) -> dict:
    """Capture stable file hashes for cross-session change detection; no author is inferred."""
    out = {}
    for value in paths or []:
        p = Path(value).resolve()
        out[str(p)] = {"exists": p.is_file(), "sha256": sha256_file(p) if p.is_file() else None,
                       "size": p.stat().st_size if p.is_file() else 0,
                       "mtime_ns": p.stat().st_mtime_ns if p.is_file() else None}
    return out


def compare_fingerprints(before: dict, after: dict, lock_report: dict | None = None) -> dict:
    changed = []
    for path in sorted(set(before) | set(after)):
        if before.get(path) != after.get(path):
            changed.append(path)
    lock_report = lock_report or {"active_locks": []}
    locked_paths = {os.path.normcase(os.path.abspath(str(row.get("path", ""))))
                    for row in lock_report.get("active_locks", [])}
    changed_under_lock = [p for p in changed if os.path.normcase(os.path.abspath(p)) in locked_paths]
    return {"changed_files": changed, "changed_files_with_active_lock": changed_under_lock,
            "possible_conflict": bool(changed_under_lock or lock_report.get("possible_conflicts")),
            "author_attribution": "hash changes are detected; an editor is attributed only by a matching cooperative lock"}


def run_relevant_tests(root: str | Path, changed_files=None, timeout: int = 1800) -> dict:
    """Run only offline tests selected by changed-file scope; default to the offline suite.

    No test invoking BO7 UI automation is selected by this helper.
    """
    base = Path(root).resolve()
    tests = base / "tools" / "tests"
    changed = [str(p).replace("\\", "/").casefold() for p in (changed_files or [])]
    selectors = {
        "texture_tool.pyw": ["test_texture_tool.py"], "texture_core.py": ["test_texture_tool.py"],
        "studio_health": ["test_studio_health.py", "test_version_compatibility.py", "test_exe_preflight.py"],
        "kronos_local_assets.py": ["test_kronos_local_assets_capabilities.py"],
        "version_compatibility.py": ["test_version_compatibility.py", "test_studio_health.py"],
        "build_all_exes.py": ["test_build_all_exes_transaction.py", "test_exe_preflight.py"],
        "build_extra_exes.py": ["test_exe_preflight.py"],
        "build_model_viewer_exe.": ["test_exe_preflight.py"],
        "build_exe.bat": ["test_exe_preflight.py"],
        "bw_acts_lock.py": ["test_exe_preflight.py", "test_acts_lock_161.py", "test_acts_lock_289.py",
                            "test_acts_lock_left_ticket_1227.py", "test_acts_lock_release_1224.py",
                            "test_acts_prio_196.py"],
        "verify_exes_and_drive.py": ["test_exe_preflight.py", "test_studio_health.py", "test_drive_release_paths.py"],
        "maintenance_recovery.py": ["test_maintenance_recovery.py", "test_exe_preflight.py"],
        "bw_exe_build.py": ["test_exe_preflight.py", "test_build_all_exes_transaction.py"],
        "bw_resource_guard.py": ["test_exe_preflight.py"],
        "release_platform.py": ["test_exe_preflight.py", "test_release_platform.py"],
        "tool_upgrade_tracker.py": ["test_studio_health.py", "test_exe_preflight.py"],
        "auto_tester": ["test_auto_tester.py"], "log_doctor": ["test_log_doctor.py"],
        "bo7_native": ["test_bo7_native_pipeline.py", "test_world_compiler.py",
                        "test_gameplay_compiler_contracts.py", "test_bo7_asset_compiler_project.py",
                        "test_runtime_registration_contract.py", "test_full_project_pipeline.py",
                        "test_version_compatibility.py"],
    }
    names = set()
    for item in changed:
        for marker, related in selectors.items():
            if marker in item:
                names.update(related)
    selected = [tests / name for name in sorted(names) if (tests / name).is_file()]
    if not selected:
        selected = [p for p in sorted(tests.glob("test_*.py"))
                    if not any(x in p.name.casefold() for x in ("in_game", "runtime_live", "game_ui"))]
    if not selected:
        return {"status": "no_offline_tests_found", "tests": [], "returncode": 2}
    commands = []
    if importlib.util.find_spec("pytest"):
        commands.append([sys.executable, "-m", "pytest", "-q", *[str(p) for p in selected]])
    else:
        # Python 3.12 may be installed without pytest. Use stdlib discovery per selected test file.
        commands.extend([[sys.executable, "-m", "unittest", "discover", "-s", str(tests), "-p", p.name]
                         for p in selected])
    outputs, errors, returncode = [], [], 0
    try:
        for cmd in commands:
            proc = subprocess.run(cmd, cwd=str(base), capture_output=True, text=True, timeout=timeout)
            outputs.append(proc.stdout)
            errors.append(proc.stderr)
            if proc.returncode:
                returncode = proc.returncode
        return {"status": "passed" if returncode == 0 else "failed", "tests": [str(p) for p in selected],
                "returncode": returncode, "stdout_tail": "\n".join(outputs)[-6000:],
                "stderr_tail": "\n".join(errors)[-6000:], "commands": commands,
                "runner": "pytest" if importlib.util.find_spec("pytest") else "unittest", "offline_only": True}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": "failed_to_run", "tests": [str(p) for p in selected], "returncode": 2,
                "error": str(exc), "commands": commands, "offline_only": True}


def rollback_after_failed_validation(root: str | Path, backup_id: str, validation_result: dict,
                                     files=None, backup_root: str | Path | None = None) -> dict:
    """Restore only a verified project-local backup after an explicit failed validation result.

    `bw_backup.restore` first saves the current state as an undo snapshot. Successful validation is a no-op.
    """
    if validation_result.get("status") == "passed" or validation_result.get("returncode") == 0:
        return {"rolled_back": False, "reason": "validation passed"}
    base = Path(root).resolve()
    import bw_backup
    manifest = bw_backup.manifest(backup_id, str(backup_root) if backup_root else None)
    if not manifest:
        return {"rolled_back": False, "reason": "backup manifest missing or unverified"}
    for entry in manifest.get("files", []):
        original = Path(entry.get("original", "")).resolve()
        try:
            original.relative_to(base)
        except ValueError:
            return {"rolled_back": False, "reason": "backup contains paths outside project root"}
    restored = bw_backup.restore(backup_id, files=files, backup_root=str(backup_root) if backup_root else None)
    verified = []
    for entry in bw_backup.bw_files(backup_id, str(backup_root) if backup_root else None):
        if files is not None and entry["original"] not in {str(Path(f).resolve()) for f in files}:
            continue
        if entry.get("existed") and Path(entry["target"]).is_file():
            verified.append(bw_backup.sha1(entry["stored_path"]) == bw_backup.sha1(entry["target"]))
    return {"rolled_back": bool(restored.get("restored")) and all(verified), "restore": restored,
            "verified_files": len(verified), "backup_id": backup_id}


def validate_upgrade_or_rollback(root: str | Path, backup_id: str, changed_files=None,
                                 timeout: int = 1800, backup_root: str | Path | None = None) -> dict:
    """Run relevant offline regressions and restore the timestamped source snapshot on failure."""
    test_result = run_relevant_tests(root, changed_files=changed_files, timeout=timeout)
    rollback = rollback_after_failed_validation(root, backup_id, test_result, backup_root=backup_root)
    checkpoint = write_checkpoint(root, "upgrade regression validation", test_result["status"],
                                  evidence={"tests": test_result, "rollback": rollback},
                                  next_steps=[] if test_result["status"] == "passed" else
                                  ["Inspect failure report, fix on a new branch/snapshot, rerun selected tests"])
    return {"tests": test_result, "rollback": rollback, "checkpoint": checkpoint}


def run_maintenance_check(root: str | Path, local_exe_dir: str | Path | None = None,
                          drive_exe_dir: str | Path | None = None,
                          kronos_root: str | Path | None = r"C:\BO7 Kronos\cod25\kronos",
                          run_version_check: bool = True) -> dict:
    """Aggregate existing Studio Health, build, EXE/Drive, lock and Native SDK checks."""
    base = Path(root).resolve()
    import studio_health
    health = studio_health.inspect(base)
    local = Path(local_exe_dir or os.environ.get("BW_BUILD_ALL_EXES_OUT", r"D:\zm_bo7_publish\tools_v2\exe"))
    drive = Path(drive_exe_dir or r"G:\My Drive\Blackwing\exe tools")
    build = inspect_build_report(local / "build_report.json")
    lock_report = concurrent_edit_report(base)
    exe_audit = None
    if local.is_dir() and drive.is_dir():
        import verify_exes_and_drive
        exe_audit = verify_exes_and_drive.audit(local, drive)
    kronos_scan = None
    if kronos_root and Path(kronos_root).is_dir():
        import native_asset_bridge
        kronos_scan = native_asset_bridge.scan_kronos(kronos_root)
    from bo7_native.gate_verifier import evaluate_gates
    gates = evaluate_gates()
    compatibility = None
    if run_version_check and hasattr(studio_health, "check_game_compatibility"):
        compatibility = studio_health.check_game_compatibility(base, run_tests_on_change=True)
    issues = []
    if any(row.get("issues") for row in health.get("entries", [])):
        issues.append("registered_tool_dependency_or_registry_issues")
    if health.get("syntax_errors"):
        issues.append("python_syntax_errors")
    if build.get("incomplete"):
        issues.append("incomplete_or_failed_exe_builds")
    if exe_audit:
        if any(row.get("drive_exact_sha256_match") is False for row in exe_audit.get("rows", [])):
            issues.append("exe_drive_hash_mismatch")
        if any(not row.get("hashes_compared") for row in exe_audit.get("rows", [])):
            issues.append("exe_drive_comparison_incomplete")
    if lock_report.get("possible_conflicts"):
        issues.append("active_codex_or_claude_cooperative_locks")
    if not gates.get("overall_bo7_native_ready"):
        issues.append("native_bo7_runtime_interface_unverified")
    report = {"schema": "blackwing_maintenance_report/1",
              "checked_at": datetime.datetime.now().isoformat(timespec="seconds"), "root": str(base),
              "project_health": health, "build_recovery": build, "edit_conflicts": lock_report,
              "exe_drive_sha256": exe_audit, "kronos_capabilities_read_only": kronos_scan,
              "native_runtime_gates": gates, "version_compatibility": compatibility,
              "bo7_launched": False, "mods_installed": False, "issues": issues}
    outdir = base / "data" / "health"
    _atomic_json(outdir / "maintenance_latest.json", report)
    write_checkpoint(base, "maintenance check", "completed", evidence={"report": str(outdir / "maintenance_latest.json"),
                                                                         "issues": issues})
    return report
