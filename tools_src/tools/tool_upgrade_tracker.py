"""Read-only per-tool upgrade, build, test, and synchronization status tracker.

The tracker consumes the existing tool registry, EXE build report, Drive source mirror,
and EXE SHA audit. Missing evidence stays explicitly unknown; no runtime status is inferred.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

DEFAULT_LOCAL_EXE = Path(os.environ.get("BW_BUILD_ALL_EXES_OUT", r"D:\zm_bo7_publish\tools_v2\exe"))
DEFAULT_DRIVE_EXE = Path(r"G:\My Drive\Blackwing\exe tools")
DEFAULT_DRIVE_SOURCE = Path(r"G:\My Drive\Blackwing\tools")
TRACKING_CONFIG = Path("data/tool_upgrade_tracking.json")
LATEST_REPORT = Path("data/health/tool_upgrade_tracker_latest.json")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path: Path, fallback=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return fallback


def _registry(root: Path) -> list[dict]:
    rows = []
    for path in sorted((root / "tools" / "registry").glob("*.json")):
        try:
            raw = path.read_text(encoding="utf-8-sig")
            try:
                item = json.loads(raw)
            except ValueError:
                # Preserve compatibility with existing registry files that use Windows paths.
                import re
                item = json.loads(re.sub(r'\\(?![\\"/bfnrtu])', r'\\\\', raw))
            item.setdefault("id", path.stem)
            item["_registry_path"] = str(path.relative_to(root)).replace("\\", "/")
            rows.append(item)
        except (OSError, ValueError, TypeError):
            rows.append({"id": path.stem, "name": path.stem, "_registry_path": str(path),
                         "_registry_error": "unreadable registry"})
    # Blackwing Studio is an existing packaged application but is intentionally outside the tool registry.
    if ((root / "tools" / "blackwing_studio.pyw").is_file() and
            not any(str(row.get("id", "")).casefold() == "blackwing_studio" for row in rows)):
        rows.append({"id": "blackwing_studio", "name": "Blackwing Studio",
                     "script": "tools/blackwing_studio.pyw", "exe_name": "Blackwing Studio",
                     "_registry_path": "tools/build_all_exes.py (EXTRA)"})
    return rows


def _resolve(root: Path, value: str, helper: bool = False) -> Path:
    raw = Path(str(value).replace("\\", os.sep).replace("/", os.sep))
    if raw.is_absolute():
        return raw
    candidates = [root / raw]
    if helper:
        candidates.insert(0, root / "tools" / raw)
    return next((p for p in candidates if p.is_file() or (helper and p.is_dir())), candidates[0])


def _source_paths(root: Path, entry: dict) -> list[Path]:
    values = []
    for key in ("script", "core"):
        if isinstance(entry.get(key), str) and entry[key]:
            values.append(_resolve(root, entry[key]))
    for item in entry.get("helpers") or []:
        if isinstance(item, str) and item:
            helper = _resolve(root, item, helper=True)
            if helper.is_dir():
                for folder, dirs, files in os.walk(helper):
                    dirs[:] = [name for name in dirs if name != "__pycache__"]
                    values.extend(Path(folder) / name for name in files
                                  if not name.lower().endswith((".pyc", ".pyo")))
            else:
                values.append(helper)
    for item in entry.get("source_files") or []:
        if isinstance(item, str) and item:
            values.append(_resolve(root, item))
    unique = {}
    for path in values:
        unique[os.path.normcase(str(path.resolve()))] = path.resolve()
    return sorted(unique.values(), key=lambda p: str(p).casefold())


def _load_build_report(local_exe: Path) -> tuple[dict, str | None]:
    path = local_exe / "build_report.json"
    data = _read_json(path, {})
    valid = isinstance(data, dict) and isinstance(data.get("tools"), list)
    return data if valid else {}, str(path) if path.is_file() else None


def _mounted_comparison(local_path, drive_path, audit, row, refresh):
    """Keep cached evidence separate. A flag asking for verification does not prove it ran."""
    if not local_path:
        return "not_applicable", None
    try:
        if not local_path.is_file():
            return "no_local_exe", None
        if not drive_path.is_file():
            return "missing_or_unverified", None
        if row:
            if row.get("comparison_error"):
                return "missing_or_unverified", None
            if (Path(audit.get("local_dir") or "") != local_path.parent or
                    Path(audit.get("drive_dir") or "") != drive_path.parent):
                return "present_unverified", None
            for path, key in ((local_path, "local_state"), (drive_path, "drive_state")):
                stat = path.stat()
                if row.get(key) != {"bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns}:
                    return "needs_sync_or_verification", None
            match = row.get("drive_exact_sha256_match")
            if row.get("hashes_compared") is not True or not isinstance(match, bool):
                return "present_unverified", None
            if not refresh:
                return ("previous_sha256_match" if match else "previous_sha256_mismatch"), None
        elif refresh:
            match = _sha256(local_path) == _sha256(drive_path)
        else:
            return "present_unverified", None
    except (OSError, TypeError, ValueError):
        return "missing_or_unverified", None
    return ("sha256_match" if match else "sha256_mismatch"), match


def _load_drive_audit(root: Path, local_exe: Path) -> dict:
    candidates = [
        root / "data" / "health" / "drive_exe_sha256_audit.json",
        local_exe / "sync_audit.json",
        local_exe / "compatibility_sync_audit_20261203.json",
    ]
    candidates.extend(sorted(local_exe.glob("*audit*.json"), key=lambda p: p.stat().st_mtime, reverse=True))
    seen = set()
    valid = []
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        value = _read_json(path)
        if isinstance(value, dict) and isinstance(value.get("rows"), list):
            value["_audit_path"] = str(path)
            value["_audit_mtime"] = path.stat().st_mtime
            valid.append(value)
    def audit_key(value):
        try:
            parsed = dt.datetime.fromisoformat(str(value.get("audited_at", "")).replace("Z", "+00:00"))
            return parsed.timestamp()
        except (ValueError, TypeError, OSError):
            return float(value.get("_audit_mtime", 0))
    return max(valid, key=audit_key) if valid else {}


def _load_source_sync(root: Path) -> dict:
    path = root / "drive_source_sync_20261203.json"
    data = _read_json(path, {})
    return data if isinstance(data, dict) else {}


def _native_research_program(root: Path) -> dict:
    """Expose the existing runtime experiment ledger in the Studio Health report without inventing tests."""
    program = _read_json(root / "data/research/native_runtime_experiment_program.json", {})
    rows = _read_json(root / "data/research/native_runtime_experiment_log.json", [])
    if not isinstance(program, dict):
        program = {}
    if not isinstance(rows, list):
        rows = []
    categorized = {
        "NATIVE-ROUTE-01": "zone_compilation_and_alternative_toolchains",
        "NATIVE-ROUTE-02": "public_zone_compiler_reuse",
        "NATIVE-ROUTE-03": "authorized_loader_and_security_review",
        "NATIVE-ROUTE-04": "alternative_runtime_compatibility",
    }
    normalized = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
        runtime = row.get("runtime_verification_status")
        if not runtime:
            runtime = "not_verified" if evidence.get("runtime_verified") is False or evidence.get("executed") is False else "not_recorded"
        status = str(row.get("status", "not_recorded"))
        if runtime == "verified_in_game":
            state = "live_verified"
        elif any(token in status.casefold() for token in ("fail", "failure")):
            state = "failed"
        elif any(token in status.casefold() for token in ("block", "not_reusable", "no_compatible", "no_bo7_writer", "not_a_supported")):
            state = "blocked"
        else:
            state = "pending"
        normalized.append({
            "experiment_id": str(row["id"]),
            "category": row.get("category") or categorized.get(str(row["id"]), "unassigned"),
            "hypothesis": row.get("hypothesis", "not_recorded"),
            "required_engine_capability": row.get("required_engine_capability", "not_recorded"),
            "previous_related_experiments": row.get("previous_related_experiments", "not_recorded"),
            "implementation_requirements": row.get("implementation_requirements", "not_recorded"),
            "expected_result": row.get("expected_result", "not_recorded"),
            "actual_result": row.get("actual_result", "not_recorded"),
            "failure_reason": row.get("failure_reason", row.get("reason", "not_recorded")),
            "runtime_verification_status": runtime,
            "applicable_blackwing_tool_upgrades": row.get("applicable_blackwing_tool_upgrades", "not_recorded"),
            "next_actionable_experiment": row.get("next_actionable_experiment", row.get("next_step", "not_recorded")),
            "recorded_status": status,
            "program_state": state,
            "evidence": evidence,
            "scheduling": row.get("scheduling", {}),
            "recorded_at": row.get("at"),
        })
    counts = {key: sum(item["program_state"] == key for item in normalized)
              for key in ("successful", "failed", "blocked", "pending", "live_verified")}
    category_counts = {}
    for row in normalized:
        category_counts[row["category"]] = category_counts.get(row["category"], 0) + 1
    categories = program.get("categories", []) if isinstance(program.get("categories"), list) else []
    recommendation = "No unblocked experiment has complete scheduling evidence; add a distinct test only when a new capability or evidence supports it."
    ranked = []
    for item in normalized:
        scoring = item.get("scheduling")
        if item["program_state"] != "pending" or not isinstance(scoring, dict):
            continue
        try:
            evidence = float(scoring["evidence_strength_0_5"])
            probability = float(scoring["success_probability_0_1"])
            blockers = float(scoring["blockers_removed_1_plus"])
            hours = max(0.1, float(scoring["implementation_hours"]))
            dependency = 1.0 if scoring.get("dependencies_available") else 0.0
            score = (2 * evidence + 10 * probability + 3 * blockers + 2 * dependency) / hours
            ranked.append((score, item["experiment_id"], item["next_actionable_experiment"]))
        except (KeyError, TypeError, ValueError):
            continue
    if ranked:
        ranked.sort(reverse=True)
        recommendation = {"experiment_id": ranked[0][1], "score": round(ranked[0][0], 3),
                          "next_action": ranked[0][2], "ranking_method": "evidence/probability/blocker reduction/dependencies divided by estimated hours"}
    return {
        "program_id": program.get("program_id", "blackwing_native_breakthrough_1000"),
        "program_path": str(root / "data/research/native_runtime_experiment_program.json"),
        "ledger_path": str(root / "data/research/native_runtime_experiment_log.json"),
        "maximum_experiments": int(program.get("maximum_experiments", 1000)),
        "category_count": len(categories),
        "recorded_experiment_count": len(normalized),
        "experiments_by_state": counts,
        "recorded_experiments_by_category": category_counts,
        "categories_without_recorded_experiments": [c.get("id") for c in categories if c.get("id") not in category_counts],
        "next_experiment_recommendation": recommendation,
        "experiments": normalized,
        "no_placeholder_experiments_generated": True,
    }


def _test_record(entry: dict, overrides: dict) -> dict:
    record = overrides.get("last_regression_test") or entry.get("last_regression_test")
    if not isinstance(record, dict):
        return {"status": "not_recorded", "at": None, "summary": "No per-tool test result recorded."}
    return {"status": str(record.get("status", "unknown")), "at": record.get("at"),
            "summary": str(record.get("summary", "")), "test_files": list(record.get("test_files") or [])}


def _packaged_gui_smoke(overrides: dict) -> dict:
    record = overrides.get("last_packaged_gui_smoke")
    if not isinstance(record, dict):
        return {"status": "not_recorded", "at": None, "summary": "No packaged GUI startup check recorded."}
    return {"status": str(record.get("status", "unknown")), "at": record.get("at"),
            "summary": str(record.get("summary", "")), "window_title": record.get("window_title")}


def _delivery_channels(item: dict, overrides: dict, *, exe_status: str) -> dict:
    """Track web/cloud/runtime delivery separately from offline and packaged desktop support.

    Defaults are deliberately non-success states. A registry entry or a local Google Drive
    folder is not evidence of a browser app, cloud project sync, remote worker, or game runtime.
    """
    declared = overrides.get("delivery_channels", {})
    if not isinstance(declared, dict):
        declared = {}
    cod_targets = item.get("cod_targets") or []
    has_bo7 = any(str(target).casefold() == "bo7" for target in cod_targets)
    defaults = {
        "windows_app": exe_status,
        "offline_workflow": "not_assessed",
        "browser_app": "not_implemented",
        "local_lan_access": "not_implemented",
        "cloud_project_sync": "not_implemented",
        "cross_device_copy": "not_implemented",
        "user_accounts": "not_implemented",
        "online_map_editing": "not_implemented",
        "remote_build_queue": "not_implemented",
        "shared_collaboration": "not_implemented",
        "online_lobbies_or_server_browser": "not_implemented",
        "dedicated_server": "not_assessed",
        "automatic_updates": "not_implemented",
        "live_bo7_runtime": "unverified" if has_bo7 else "not_applicable",
    }
    defaults.update({key: str(value) for key, value in declared.items() if key in defaults})
    return defaults


def scan(root: str | Path = ROOT, local_exe_dir: str | Path = DEFAULT_LOCAL_EXE,
         drive_exe_dir: str | Path = DEFAULT_DRIVE_EXE,
         drive_source_dir: str | Path = DEFAULT_DRIVE_SOURCE,
         verify_exe_sha256: bool = False) -> dict:
    """Audit every registered tool and, on request, hash all local/Drive EXE pairs."""
    base = Path(root).resolve()
    local_exe, drive_exe, drive_source = map(Path, (local_exe_dir, drive_exe_dir, drive_source_dir))
    config = _read_json(base / TRACKING_CONFIG, {})
    if not isinstance(config, dict):
        config = {}
    per_tool = config.get("tools", {}) if isinstance(config, dict) else {}
    build_report, build_report_path = _load_build_report(local_exe)
    build_rows = {str(row.get("id", "")).casefold(): row for row in build_report.get("tools", [])
                  if isinstance(row, dict)}
    build_by_exe = {str(row.get("exe_name", "")).casefold(): row for row in build_report.get("tools", [])
                    if isinstance(row, dict)}
    drive_audit = {}
    try:
        refreshed = verify_exe_sha256 and local_exe.is_dir() and drive_exe.is_dir()
    except OSError:
        refreshed = False
    if refreshed:
        import verify_exes_and_drive
        drive_audit = verify_exes_and_drive.audit(local_exe, drive_exe)
        audit_path = base / "data" / "health" / "drive_exe_sha256_audit.json"
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit_path.write_text(json.dumps(drive_audit, indent=2) + "\n", encoding="utf-8")
        drive_audit["_audit_path"] = str(audit_path)
    else:
        drive_audit = _load_drive_audit(base, local_exe)
    audit_rows = {str(row.get("id", "")).casefold(): row for row in drive_audit.get("rows", [])
                  if isinstance(row, dict)}
    audit_by_exe = {str(row.get("exe", "")).casefold(): row for row in audit_rows.values() if row.get("exe")}
    source_sync = _load_source_sync(base)
    source_sync_rows = {str(row.get("path", "")).replace("\\", "/").casefold(): row
                        for row in source_sync.get("files", []) if isinstance(row, dict)}

    entries = []
    for item in _registry(base):
        tool_id = str(item.get("id", "unknown"))
        overrides = per_tool.get(tool_id, {}) if isinstance(per_tool, dict) else {}
        if not isinstance(overrides, dict):
            overrides = {}
        sources = _source_paths(base, item)
        existing_sources = [path for path in sources if path.is_file()]
        missing_sources = [str(path) for path in sources if not path.is_file()]
        newest_source = max((path.stat().st_mtime for path in existing_sources), default=None)
        exe_name = item.get("exe_name")
        local_path = (local_exe / (str(exe_name) + ".exe")) if exe_name else None
        drive_path = (drive_exe / (str(exe_name) + ".exe")) if exe_name else None
        local_ok = bool(local_path and local_path.is_file())
        build_row = build_rows.get(tool_id.casefold()) or build_by_exe.get(str(exe_name or "").casefold()) or {}
        if not exe_name:
            build_status = "not_applicable"
            smoke_status = "not_applicable"
            source_vs_build = "not_applicable"
            needs_rebuild = False
            needs_smoke = False
        elif not local_ok:
            build_status = "missing"
            smoke_status = "not_recorded"
            source_vs_build = "no_local_exe"
            needs_rebuild = True
            needs_smoke = True
        else:
            exe_mtime = local_path.stat().st_mtime
            stale_by_time = newest_source is not None and newest_source > exe_mtime
            build_status = str(build_row.get("status", "present_unverified"))
            smoke_status = str(build_row.get("smoke", "not_recorded"))
            needs_rebuild = bool(missing_sources) or stale_by_time or build_status not in {
                "built", "ok", "unchanged", "present_unverified"}
            needs_smoke = needs_rebuild or smoke_status not in {"ok", "passed"}
            if needs_rebuild and smoke_status in {"ok", "passed"}:
                smoke_status = "previous_build_only"
            source_vs_build = "source_newer_than_exe" if stale_by_time else "source_not_newer_than_exe"
            if missing_sources:
                source_vs_build = build_status = "missing_source"
            elif stale_by_time:
                build_status = "stale_source"

        path_rows = []
        source_matches = source_missing_drive = source_untracked = source_compared = 0
        for path in existing_sources:
            if not path.is_relative_to(base):
                path_rows.append({"path": path.name, "drive_sha256_status": "external_source"})
                source_missing_drive += 1
                continue
            rel = path.relative_to(base).as_posix()
            drive_copy = drive_source / Path(rel)
            prior = source_sync_rows.get(rel.casefold(), {})
            try:
                available = drive_copy.is_file()
            except OSError:
                available = False
            if available:
                try:
                    same = _sha256(path) == _sha256(drive_copy)
                except OSError:
                    state = "read_failed"
                    source_missing_drive += 1
                else:
                    source_compared += 1
                    source_matches += int(same)
                    source_missing_drive += int(not same)
                    state = "sha256_match" if same else "sha256_mismatch"
            elif prior.get("sha256"):
                # Historical sync manifests are evidence only for the hash they recorded; current Drive bytes are unknown.
                try:
                    state = "sync_manifest_only" if _sha256(path).casefold() == str(prior["sha256"]).casefold() else "changed_since_sync"
                except OSError:
                    state = "read_failed"
                source_untracked += int(state == "sync_manifest_only")
                source_missing_drive += int(state != "sync_manifest_only")
            else:
                state = "drive_copy_missing_or_unavailable"
                source_missing_drive += 1
            path_rows.append({"path": rel, "drive_sha256_status": state})
        if not existing_sources:
            source_status = "missing"
        elif source_missing_drive or missing_sources:
            source_status = "needs_sync_or_verification"
        elif source_matches == len(existing_sources):
            source_status = "sha256_verified"
        elif source_untracked:
            source_status = "historical_sync_evidence_only"
        else:
            source_status = "unknown"

        audit_row = audit_rows.get(tool_id.casefold()) or (audit_by_exe.get(local_path.name.casefold()) if local_path else None)
        exe_sync, exe_match = _mounted_comparison(local_path, drive_path, drive_audit, audit_row, refreshed)
        if local_ok and needs_rebuild and exe_sync in {"sha256_match", "previous_sha256_match"}:
            exe_sync = "needs_rebuild_then_sync"
        needs_sync = (exe_sync not in {"sha256_match", "previous_sha256_match", "not_applicable"} or
                      source_status != "sha256_verified")

        def notes(key):
            value = overrides.get(key)
            if value is None:
                return ["not_recorded"]
            return list(value) if isinstance(value, (list, tuple)) else [str(value)]

        entries.append({
            "tool_id": tool_id,
            "tool_name": str(item.get("name", item.get("title", tool_id))),
            "current_version": str(overrides.get("current_version", item.get("version", "unversioned"))),
            "new_improvements": notes("new_improvements"),
            "pending_integrations": notes("pending_integrations"),
            "gui_integration_status": str(overrides.get("gui_integration_status", "not_recorded")),
            "source_modification_status": source_vs_build,
            "source_files": path_rows,
            "missing_source_files": missing_sources,
            "regression_test_results": _test_record(item, overrides),
            "packaged_gui_smoke_test": _packaged_gui_smoke(overrides),
            "exe_build_status": build_status,
            "delivery_channels": _delivery_channels(item, overrides, exe_status=build_status),
            "exe_path": str(local_path) if local_path else None,
            "executable_smoke_test": smoke_status,
            "google_drive_synchronization_status": {"source": source_status, "exe": exe_sync,
                "scope": "mounted_files_only", "cloud_replication": "unverified",
                "audit_at": drive_audit.get("audited_at"), "audit_path": drive_audit.get("_audit_path")},
            "sha256_verification": {"source_files_compared": source_compared,
                "source_files_matching_drive": source_matches, "exe_hashes_verified": exe_match is not None,
                "exe_match": exe_match},
            "remaining_bugs": notes("remaining_bugs"),
            "responsible_agent": str(overrides.get("responsible_agent", config.get("default_responsible_agent",
                                                                                     "unassigned"))),
            "requires_rebuild": needs_rebuild,
            "requires_executable_smoke_test": needs_smoke,
            "requires_synchronization": needs_sync,
            "registry_path": item.get("_registry_path"),
            "registry_error": item.get("_registry_error"),
        })

    exe_groups: dict[str, list[str]] = {}
    exe_paths: dict[str, Path] = {}
    for item in entries:
        if not item.get("exe_path"):
            continue
        exe_name = Path(item["exe_path"]).name.casefold()
        exe_groups.setdefault(exe_name, []).append(item["tool_id"])
        exe_paths[exe_name] = Path(item["exe_path"])
    duplicate_exe_registrations = {name: sorted(tool_ids) for name, tool_ids in exe_groups.items()
                                   if len(tool_ids) > 1}

    return {
        "schema": "blackwing_tool_upgrade_tracker/1",
        "checked_at": dt.datetime.now().isoformat(timespec="seconds"),
        "root": str(base),
        "registered_tool_count": len(entries),
        "exe_expected_count": len(exe_groups),
        "exe_registry_entry_count": sum(len(tool_ids) for tool_ids in exe_groups.values()),
        "duplicate_exe_registrations": duplicate_exe_registrations,
        "exe_local_present_count": sum(path.is_file() for path in exe_paths.values()),
        "tools_requiring_rebuild": [item["tool_id"] for item in entries if item["requires_rebuild"]],
        "tools_requiring_synchronization": [item["tool_id"] for item in entries if item["requires_synchronization"]],
        "upgrade_summary": {
            "tools_with_recorded_improvements": sum(any(note != "not_recorded" for note in item["new_improvements"]) for item in entries),
            "tools_with_pending_integrations": sum(any(note != "not_recorded" for note in item["pending_integrations"]) for item in entries),
            "tools_with_passed_regression_tests": sum(item["regression_test_results"]["status"] == "passed" for item in entries),
            "tools_with_passed_packaged_gui_smoke": sum(item["packaged_gui_smoke_test"]["status"] == "passed" for item in entries),
            "tools_requiring_rebuild": sum(item["requires_rebuild"] for item in entries),
            "tools_requiring_synchronization": sum(item["requires_synchronization"] for item in entries),
        },
        "online_delivery_summary": {
            # Only statuses explicitly prefixed verified: contribute to the count.
            # "implemented locally" and loopback tests are valuable but are not cloud/phone evidence.
            channel: sum(str(entry["delivery_channels"].get(channel, "")).casefold().startswith("verified:")
                         for entry in entries)
            for channel in ("browser_app", "local_lan_access", "cloud_project_sync", "cross_device_copy",
                            "user_accounts", "online_map_editing", "remote_build_queue", "shared_collaboration",
                            "online_lobbies_or_server_browser", "dedicated_server", "automatic_updates")
        },
        "build_report_path": build_report_path,
        "drive_sha256_audit_refreshed": bool(refreshed),
        "source_sync_manifest_at": source_sync.get("time"),
        "native_runtime_research": _native_research_program(base),
        "native_bo7_runtime_verified": False,
        "entries": entries,
    }


def write_report(root: str | Path = ROOT, verify_exe_sha256: bool = False, **paths) -> dict:
    report = scan(root, verify_exe_sha256=verify_exe_sha256, **paths)
    output = Path(root).resolve() / LATEST_REPORT
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report_path"] = str(output)
    return report


def record_test(root: str | Path, tool_id: str, status: str, summary: str,
                test_files: list[str] | None = None) -> dict:
    """Record explicit test evidence; this never executes tests or upgrades the evidence status itself."""
    if status not in {"passed", "failed", "partial", "not_run"}:
        raise ValueError("status must be passed, failed, partial, or not_run")
    base = Path(root).resolve()
    config_path = base / TRACKING_CONFIG
    config = _read_json(config_path, {"schema": "blackwing_tool_upgrade_tracking/1", "tools": {}})
    config.setdefault("tools", {})
    if tool_id not in config["tools"]:
        config["tools"][tool_id] = {}
    config["tools"][tool_id]["last_regression_test"] = {
        "status": status, "at": dt.datetime.now().isoformat(timespec="seconds"),
        "summary": str(summary), "test_files": list(test_files or [])}
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"path": str(config_path), "tool_id": tool_id, "status": status}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--verify-drive-sha256", action="store_true",
                        help="rehash the registered EXEs against their Google Drive copies")
    parser.add_argument("--record-test", nargs=3, metavar=("TOOL_ID", "STATUS", "SUMMARY"))
    parser.add_argument("--test-file", action="append", default=[])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.record_test:
        tool_id, status, summary = args.record_test
        print(json.dumps(record_test(args.root, tool_id, status, summary, args.test_file), indent=2))
        return 0
    report = scan(args.root, verify_exe_sha256=args.verify_drive_sha256)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
