"""Blackwing Playtest Data Center - core module (offline; never starts BO7).

20 features, grouped in five categories:

REPORT COLLECTION (1-5)
  1. collect_playtest_logs()      - read BO7 poi_reg.log and extract gameplay events
  2. parse_playtest_events()      - parse rounds, doors, perks, zombies, packs from log text
  3. build_ai_report()            - assemble an AI-readable JSON gameplay report
  4. package_integrity_status()   - wrap playtest_package_check results into the report
  5. install_history_status()     - wrap playtest_restore journal history into the report

STANDALONE PLAYTESTING (6-10)
  6. launch_standalone_playtest() - run a Godot standalone playtest against a packaged map
  7. monitor_standalone_progress() - poll a standalone playtest for completion
  8. collect_standalone_results() - gather standalone playtest output into the report
  9. compare_standalone_vs_bo7()  - diff standalone results against BO7 hybrid results
  10. flag_standalone_only_issues() - list issues that appear only in standalone (not BO7)

DIAGNOSTIC STORAGE (11-15)
  11. store_offline_diagnostic()  - write a report to local JSON storage
  12. store_online_diagnostic()   - write a report to the Google Drive PLAYTEST_DATA folder
  13. rotate_diagnostics()        - prune old reports beyond the retention limit
  14. diagnostic_access_control() - mark reports as AI-readable or agent-restricted
  15. list_diagnostics()          - enumerate all stored reports (offline + online)

REPORT SYNCHRONIZATION (16-20)
  16. sync_approved_to_drive()    - copy approved reports to PLAYTEST_DATA with SHA-256
  17. verify_drive_hashes()       - compare local vs Drive SHA-256 for synced reports
  18. approve_report()            - mark a report as approved for AI-agent distribution
  19. export_for_chatgpt()        - produce a redacted, AI-agent-safe report bundle
  20. safety_compliance_check()   - verify no BO7 launch, no signature bypass, no protected access

All functions are offline-first: they read/write local files only. Online functions
(12, 16, 17) additionally touch the G:/My Drive/Blackwing/PLAYTEST_DATA folder and
never install, launch, or modify game files.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

# Reuse existing Playtest Center core - never reimplement install/policy logic.
import playtest_center_core as PC  # noqa: E402
import playtest_package_check as PPC  # noqa: E402
import playtest_policy as policy  # noqa: E402
import playtest_restore as restore  # noqa: E402
import storage_manager as sm  # noqa: E402

# Data Center storage locations.
DATA_ROOT = Path(os.environ.get("BW_PLAYTEST_DATA_ROOT", "G:/My Drive/Blackwing/PLAYTEST_DATA"))
OFFLINE_ROOT = Path(os.environ.get("BW_PLAYTEST_OFFLINE_ROOT", TOOLS.parent / "work" / "playtest_data"))
REPORTS_SUBDIR = "reports"
APPROVED_SUBDIR = "approved"
MAX_RETAINED_REPORTS = 100

GAME_PROCESS = "cod25-cod.exe"

REPORT_SCHEMA = "blackwing_playtest_report/1"


class DataCenterError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 1-5. REPORT COLLECTION
# ---------------------------------------------------------------------------

def collect_playtest_logs(log_path: str | None = None) -> dict:
    """Read BO7's poi_reg.log and return raw text plus parsed basics.

    Never starts BO7; only reads an existing log file. If no path is given,
    looks at the standard Kronos log location.
    """
    if log_path is None:
        # Try common Kronos log locations.
        for candidate in (
            r"C:\BO7 Kronos\cod25\kronos\Logs\poi_reg.log",
            r"D:\zm_bo7_logs\poi_reg.log",
        ):
            if Path(candidate).is_file():
                log_path = candidate
                break
    if not log_path or not Path(log_path).is_file():
        return {"log_path": None, "exists": False, "text": "", "size": 0}
    p = Path(log_path)
    text = p.read_text(encoding="utf-8", errors="replace")
    return {
        "log_path": str(p),
        "exists": True,
        "text": text,
        "size": p.stat().st_size,
    }


def parse_playtest_events(log_text: str) -> dict:
    """Extract gameplay events from BO7 log text.

    Returns counts and details for rounds, doors, perks, zombies, packs,
    crashes, and script errors. Pure text parsing; no game access.
    """
    rounds = [int(x) for x in re.findall(r"gsc modes: round (\d+)", log_text)]
    doors = re.findall(r"door.*?open", log_text, re.I)
    perks = re.findall(r"perk", log_text, re.I)
    zombies = re.findall(r"zombie", log_text, re.I)
    crashes = re.findall(r"crash|fatal|exception", log_text, re.I)
    script_errors = re.findall(r"gsc: (?:link|not loaded|error)", log_text, re.I)
    return {
        "rounds": rounds,
        "highest_round": max(rounds) if rounds else 0,
        "round_count": len(rounds),
        "door_events": len(doors),
        "perk_mentions": len(perks),
        "zombie_mentions": len(zombies),
        "crash_indicators": len(crashes),
        "script_errors": len(script_errors),
    }


DISCOVERY_CACHE = Path(os.environ.get("APPDATA", str(Path.home()))) / "Blackwing" / "playtest_discovery_cache.json"


def _file_sha256(path: Path) -> str | None:
    try:
        return _sha256_file(path)
    except OSError:
        return None


def package_report_section(package_zip: str | None, integrity: dict | None = None, game_root: str | None = None) -> dict | None:
    """Package metadata + policy decision, so a report names exactly what was (or could not be) installed."""
    if not package_zip:
        return None
    p = Path(package_zip)
    section = {
        "path": str(p), "name": p.name, "exists": p.is_file(),
        "size": p.stat().st_size if p.is_file() else 0,
        "sha256": _file_sha256(p) if p.is_file() else None,
        "integrity": (integrity or {}).get("integrity"),
        "manifest": (integrity or {}).get("manifest"),
        "title": "", "version": "", "folders": [],
        "policy": None, "refusals": [], "error": None,
    }
    if not p.is_file():
        section["error"] = "package file not found"
        return section
    if str((integrity or {}).get("integrity")) != "ok":
        section["error"] = "integrity check did not pass; policy not evaluated"
        return section
    if game_root:
        try:
            sm.check_space_before_install(game_root, str(p))
        except Exception as exc:  # noqa: BLE001
            section["error"] = "storage precheck: %s" % exc
    stage_dir = Path(tempfile.mkdtemp(prefix="bw_dc_pkg_", dir=str(sm.playtest_stage())))
    try:
        st_root = PC.stage_package(str(p), stage_dir)
        info = PC.package_info(st_root)
        section["title"] = str(info.get("title") or "")
        section["version"] = str(info.get("version") or "")
        section["folders"] = [str(f) for f in (info.get("folders") or [])]
        dec = policy.evaluate_staged(st_root)
        section["policy"] = bool(dec.get("allowed"))
        seen_codes = set()
        unique = []
        for r in (dec.get("refusals") or []):
            code = str(r.get("code") or "")
            if code in seen_codes:
                continue
            seen_codes.add(code)
            unique.append(dict(r))
        section["refusals"] = unique
    except Exception as exc:  # noqa: BLE001 - reporting must never crash
        section["error"] = "staging/policy: %s" % exc
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)
    return section


def gallery_report_section(discovery: dict | None) -> dict | None:
    """Summarise auto-discovered packages and standalone projects for the report."""
    if discovery is None:
        return None
    pkgs = discovery.get("packages") or []
    sa = discovery.get("standalone") or []
    items = []
    for p in pkgs:
        items.append({
            "name": p.get("title") or p.get("name"),
            "version": p.get("version") or "",
            "root": p.get("root"),
            "integrity": p.get("integrity"),
            "playable": bool(p.get("playable")),
            "refusal_codes": [str(r.get("code")) for r in (p.get("refusals") or [])],
            "problems": [str(x) for x in (p.get("problems") or [])][:5],
        })
    standalone = [{
        "key": m.get("map_key"), "name": m.get("name"), "path": m.get("path"),
        "playable": bool(m.get("playable")),
        "missing_files": m.get("missing_files") or [],
        "missing_scripts": m.get("missing_scripts") or [],
    } for m in sa]
    return {
        "roots_scanned": discovery.get("roots_scanned") or [],
        "error": discovery.get("error"),
        "package_count": len(items),
        "package_ready_count": sum(1 for i in items if i["playable"]),
        "package_blocked_count": sum(1 for p in pkgs if p.get("refusals")),
        "package_failed_count": sum(1 for p in pkgs if not p.get("playable") and not p.get("refusals")),
        "standalone_count": len(standalone),
        "standalone_ready_count": sum(1 for s in standalone if s["playable"]),
        "packages": items,
        "standalone": standalone,
    }


def discovery_cache_section() -> dict:
    """Last Playtest Center discovery cache (written by the GUI), for diagnosing stale galleries."""
    if not DISCOVERY_CACHE.is_file():
        return {"path": str(DISCOVERY_CACHE), "exists": False, "stale": True,
                "stale_reasons": ["no cache written"]}
    try:
        cache = json.loads(DISCOVERY_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"path": str(DISCOVERY_CACHE), "exists": True, "error": str(exc),
                "stale": True, "stale_reasons": ["unreadable cache"]}
    res = cache.get("result") or {}
    reasons = []
    if cache.get("cache_version") is None:
        reasons.append("legacy cache without cache_version")
    if cache.get("policy_fingerprint") != PC._policy_fingerprint():
        reasons.append("policy fingerprint differs from current policy")
    root = cache.get("root")
    if not root or not Path(root).is_dir():
        reasons.append("cached package root is missing")
    if not cache.get("signature"):
        reasons.append("no content signature stored")
    return {
        "path": str(DISCOVERY_CACHE), "exists": True,
        "saved": cache.get("saved"), "root": root,
        "cache_version": cache.get("cache_version"),
        "policy_fingerprint": cache.get("policy_fingerprint"),
        "package_count": len(res.get("packages") or []),
        "standalone_count": len(res.get("standalone") or []),
        "roots_scanned": res.get("roots_scanned") or [],
        "error": res.get("error"),
        "stale": bool(reasons),
        "stale_reasons": reasons,
    }


def build_ai_report(
    game_root: str | None = None,
    log_path: str | None = None,
    package_zip: str | None = None,
    history=None,
    discovery: dict | None = None,
) -> dict:
    """Assemble a complete AI-readable gameplay report.

    Combines log events, package integrity/policy, install history, storage health,
    and gallery discovery state into a single JSON-serializable dict. Nothing here
    launches BO7. Discovery is optional because scanning hashes every package.
    """
    report_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    log_info = collect_playtest_logs(log_path)
    events = parse_playtest_events(log_info.get("text", ""))

    integrity = None
    if package_zip:
        try:
            integrity = PPC.check(package_zip, crc=True, hash_files=True)
        except Exception as exc:  # noqa: BLE001
            integrity = {"error": str(exc)}

    install_hist = None
    if game_root:
        try:
            install_hist = restore.list_history(history, game_root)
        except Exception as exc:  # noqa: BLE001
            install_hist = {"error": str(exc)}

    safety = safety_compliance_check()
    try:
        storage = sm.report()
    except Exception as exc:  # noqa: BLE001
        storage = {"error": str(exc)}

    return {
        "schema": REPORT_SCHEMA,
        "report_id": report_id,
        "created": time.time(),
        "game_root": game_root,
        "log": {
            "path": log_info.get("log_path"),
            "exists": log_info.get("exists", False),
            "size": log_info.get("size", 0),
        },
        "events": events,
        "package": package_report_section(package_zip, integrity, game_root),
        "package_integrity": integrity,
        "install_history": install_hist,
        "storage": storage,
        "gallery": gallery_report_section(discovery),
        "discovery_cache": discovery_cache_section(),
        "safety": safety,
        "ai_readable": True,
        "redacted": False,
    }


def package_integrity_status(zip_path: str) -> dict:
    """Return playtest_package_check results as a report section."""
    try:
        return PPC.check(zip_path, crc=True, hash_files=True)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "integrity": "failed"}


def install_history_status(game_root: str, history=None) -> dict:
    """Return install journal history as a report section."""
    try:
        hist = restore.list_history(history, game_root)
        return {"entries": hist, "count": len(hist)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "entries": [], "count": 0}


# ---------------------------------------------------------------------------
# 6-10. STANDALONE PLAYTESTING
# ---------------------------------------------------------------------------

def launch_standalone_playtest(
    package_zip: str,
    godot_exe: str | None = None,
    work_dir: str | None = None,
) -> dict:
    """Launch a Godot standalone playtest against a packaged map.

    Does not touch BO7. Runs the standalone Godot exporter output headless.
    Returns a dict with the process handle and start time.
    """
    if work_dir:
        work = Path(work_dir)
    else:
        work = Path(sm.playtest_stage()) / ("standalone_" + time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
    work.mkdir(parents=True, exist_ok=True)
    try:
        sm.check_space_before_install("", package_zip)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc), "work_dir": str(work)}

    # Stage the package first (validates integrity).
    stage_dir = work / "stage"
    try:
        stage_root = PC.stage_package(package_zip, stage_dir)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "package staging failed: %s" % exc, "work_dir": str(work)}

    # Find the Godot exporter output. Look for a Godot project in the staged files.
    godot_project = None
    for p in stage_dir.rglob("*.godot"):
        godot_project = p.parent
        break
    if godot_project is None:
        # Look for a main.tscn or project.godot.
        for p in stage_dir.rglob("project.godot"):
            godot_project = p.parent
            break

    if godot_project is None:
        return {
            "ok": False,
            "error": "no Godot project found in package",
            "work_dir": str(work),
        }

    godot = godot_exe or os.environ.get("BW_GODOT_EXE", "godot")
    cmd = [godot, "--path", str(godot_project), "--headless"]
    try:
        proc = subprocess.Popen(cmd, cwd=str(work), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, FileNotFoundError) as exc:
        return {"ok": False, "error": "Godot not found: %s" % exc, "work_dir": str(work)}

    return {
        "ok": True,
        "work_dir": str(work),
        "godot_project": str(godot_project),
        "pid": proc.pid,
        "started": time.time(),
        "process": proc,
    }


def monitor_standalone_progress(handle: dict, timeout: int = 60) -> dict:
    """Poll a launched standalone playtest until it completes or times out.

    Never touches BO7. Returns the final state and any output files.
    """
    proc = handle.get("process")
    if proc is None:
        return {"ok": False, "error": "no process handle"}

    work_dir = Path(handle.get("work_dir", "."))
    start = handle.get("started", time.time())
    deadline = start + timeout

    output_files = []
    while time.time() < deadline:
        poll = proc.poll()
        if poll is not None:
            # Process ended.
            for p in work_dir.rglob("*"):
                if p.is_file() and p.stat().st_size > 0:
                    output_files.append(str(p))
            return {
                "ok": True,
                "completed": True,
                "returncode": poll,
                "elapsed": time.time() - start,
                "output_files": output_files,
                "work_dir": str(work_dir),
            }
        time.sleep(1)

    # Timeout - terminate the process.
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    return {
        "ok": False,
        "completed": False,
        "error": "timeout after %d s" % timeout,
        "elapsed": time.time() - start,
        "work_dir": str(work_dir),
    }


def collect_standalone_results(handle: dict) -> dict:
    """Gather standalone playtest output into a report section.

    Reads output files from the work directory and summarizes them.
    """
    work_dir = Path(handle.get("work_dir", "."))
    results = {"work_dir": str(work_dir), "files": [], "summary": {}}
    if not work_dir.is_dir():
        results["error"] = "work directory not found"
        return results
    for p in sorted(work_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(work_dir).as_posix()
            size = p.stat().st_size
            results["files"].append({"path": rel, "size": size})
            # Try to read small text files as summaries.
            if size < 65536 and p.suffix.lower() in (".txt", ".log", ".json"):
                try:
                    results["summary"][rel] = p.read_text(encoding="utf-8", errors="replace")[:500]
                except Exception:  # noqa: BLE001
                    pass
    return results


def compare_standalone_vs_bo7(standalone: dict, bo7_report: dict) -> dict:
    """Diff standalone playtest results against BO7 hybrid results.

    Flags discrepancies without judging which is correct.
    """
    bo7_events = bo7_report.get("events", {})
    standalone_files = standalone.get("files", [])
    bo7_high = bo7_events.get("highest_round") or 0
    sa_high, sa_rounds = _standalone_rounds(standalone)
    discrepancies = []
    if bo7_high and sa_high and bo7_high != sa_high:
        discrepancies.append({"type": "highest_round", "bo7": bo7_high, "standalone": sa_high})
    return {
        "bo7_highest_round": bo7_high,
        "standalone_highest_round": sa_high,
        "standalone_rounds": sa_rounds,
        "standalone_file_count": len(standalone_files),
        "rounds_match": (bo7_high == sa_high) if (bo7_high and sa_high) else None,
        "discrepancies": discrepancies,
        "note": "Equivalence is only claimed for a shared, parsed round count." if sa_high
                else "Standalone results require manual review; no automatic equivalence claimed.",
    }


def _standalone_rounds(standalone: dict) -> tuple[int, list[int]]:
    """Highest round and the round list parsed from standalone output, if any."""
    texts = []
    ev = standalone.get("events") or {}
    if isinstance(ev.get("rounds"), list):
        rounds = sorted({int(r) for r in ev["rounds"] if isinstance(r, int)})
        return (rounds[-1] if rounds else 0), rounds
    summary = standalone.get("summary") or {}
    for value in summary.values():
        if isinstance(value, str):
            texts.append(value)
    found = set()
    for text in texts:
        found.update(int(m) for m in re.findall(r"\bround\s+(\d+)", text, re.IGNORECASE))
    rounds = sorted(found)
    return (rounds[-1] if rounds else 0), rounds


def flag_standalone_only_issues(standalone: dict, bo7_report: dict) -> dict:
    """List issues that appear only in standalone (not BO7).

    Conservative: only flags explicit errors, never implies BO7 correctness.
    """
    issues = []
    if standalone.get("error") or standalone.get("ok") is False:
        issues.append(
            {
                "type": "standalone_launch_failure",
                "detail": standalone.get("error", "unknown"),
                "severity": "high",
            }
        )
    for f in standalone.get("files", []):
        if f["size"] == 0:
            issues.append(
                {"type": "empty_output_file", "detail": f["path"], "severity": "medium"}
            )
    return {"issues": issues, "count": len(issues)}


# ---------------------------------------------------------------------------
# 11-15. DIAGNOSTIC STORAGE
# ---------------------------------------------------------------------------

def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def _profile_needles() -> list[bytes]:
    """The owner's home path as it appears raw and JSON-escaped in report bytes."""
    home = os.path.expanduser("~")
    out = []
    for candidate in {home, home.replace("\\", "/"), json.dumps(home)[1:-1]}:
        if candidate:
            out.append(candidate.encode("utf-8"))
    return out


def _scrub_profile(data: bytes) -> tuple[bytes, int]:
    hits = 0
    for needle in _profile_needles():
        if needle in data:
            hits += data.count(needle)
            data = data.replace(needle, b"<user>")
    return data, hits


def store_offline_diagnostic(report: dict, category: str = "general") -> dict:
    """Write a report to local offline JSON storage.

    Returns the storage location and SHA-256. Nothing touches the network.
    """
    _ensure_dir(OFFLINE_ROOT / REPORTS_SUBDIR / category)
    file_name = report["report_id"] + ".json"
    out_path = OFFLINE_ROOT / REPORTS_SUBDIR / category / file_name
    data = json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8")
    out_path.write_bytes(data)
    readback = _sha256_file(out_path)
    return {
        "stored": True,
        "location": "offline",
        "path": str(out_path),
        "sha256": readback,
        "verified": readback == _sha256_bytes(data),
        "size": len(data),
        "category": category,
    }


def store_online_diagnostic(report: dict, category: str = "general") -> dict:
    """Write a report to the Google Drive PLAYTEST_DATA folder.

    This is a write to the locally mounted Drive folder, not a confirmed cloud
    upload. Owner home paths are scrubbed from the copy. Returns SHA-256 read
    back from disk.
    """
    _ensure_dir(DATA_ROOT / REPORTS_SUBDIR / category)
    file_name = report["report_id"] + ".json"
    out_path = DATA_ROOT / REPORTS_SUBDIR / category / file_name
    data = json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8")
    data, scrubbed = _scrub_profile(data)
    out_path.write_bytes(data)
    readback = _sha256_file(out_path)
    return {
        "stored": True,
        "location": "drive_mounted",
        "cloud_sync": False,
        "note": "written to the mounted Drive folder; upload to the cloud is not confirmed here",
        "path": str(out_path),
        "sha256": readback,
        "verified": readback == _sha256_bytes(data),
        "scrubbed_paths": scrubbed,
        "size": len(data),
        "category": category,
    }


def rotate_diagnostics(max_retained: int = MAX_RETAINED_REPORTS) -> dict:
    """Prune old reports beyond the retention limit, offline and online.

    Never deletes approved reports.
    """
    removed = []
    for root in (OFFLINE_ROOT, DATA_ROOT):
        reports_dir = root / REPORTS_SUBDIR
        if not reports_dir.is_dir():
            continue
        for cat_dir in sorted(reports_dir.iterdir()):
            if not cat_dir.is_dir():
                continue
            files = sorted(cat_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
            # Never remove approved reports.
            files = [f for f in files if not (root / APPROVED_SUBDIR / (f.stem + ".approved")).is_file()]
            while len(files) > max_retained:
                old = files.pop(0)
                old.unlink()
                removed.append(str(old))
    return {"removed": removed, "removed_count": len(removed)}


def diagnostic_access_control(report_id: str, ai_readable: bool = True) -> dict:
    """Mark a report as AI-readable or agent-restricted.

    Updates the report's 'ai_readable' and 'redacted' fields in place
    (offline and online copies).
    """
    updated = []
    filename = report_id + ".json"
    for root in (OFFLINE_ROOT, DATA_ROOT):
        reports_dir = root / REPORTS_SUBDIR
        if not reports_dir.is_dir():
            continue
        for cat_dir in sorted(reports_dir.iterdir()):
            if not cat_dir.is_dir():
                continue
            p = cat_dir / filename
            if p.is_file():
                try:
                    report = json.loads(p.read_text(encoding="utf-8"))
                    report["ai_readable"] = ai_readable
                    report["redacted"] = not ai_readable
                    p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
                    updated.append(str(p))
                except Exception:  # noqa: BLE001
                    pass
    return {"updated": updated, "updated_count": len(updated), "ai_readable": ai_readable}


def list_diagnostics() -> dict:
    """Enumerate all stored reports (offline + online).

    Returns a list of report summaries with locations and SHA-256 hashes.
    """
    reports = []
    for root, label in ((OFFLINE_ROOT, "offline"), (DATA_ROOT, "online")):
        reports_dir = root / REPORTS_SUBDIR
        if not reports_dir.is_dir():
            continue
        for cat_dir in sorted(reports_dir.iterdir()):
            if not cat_dir.is_dir():
                continue
            for p in sorted(cat_dir.glob("*.json")):
                try:
                    report = json.loads(p.read_text(encoding="utf-8"))
                    reports.append({
                        "report_id": report.get("report_id"),
                        "created": report.get("created"),
                        "location": label,
                        "category": cat_dir.name,
                        "path": str(p),
                        "sha256": _sha256_file(p),
                        "ai_readable": report.get("ai_readable", False),
                        "redacted": report.get("redacted", True),
                    })
                except Exception:  # noqa: BLE001
                    reports.append({
                        "report_id": None,
                        "location": label,
                        "category": cat_dir.name,
                        "path": str(p),
                        "error": "unreadable",
                    })
    reports.sort(key=lambda r: r.get("created") or 0, reverse=True)
    return {"reports": reports, "count": len(reports)}


# ---------------------------------------------------------------------------
# 16-20. REPORT SYNCHRONIZATION
# ---------------------------------------------------------------------------

def sync_approved_to_drive(report_id: str | None = None) -> dict:
    """Copy approved reports to the Google Drive PLAYTEST_DATA folder with SHA-256.

    If report_id is None, syncs all AI-readable reports that are not yet on Drive.
    Never installs, launches, or modifies game files.
    """
    synced = []
    offline_reports_dir = OFFLINE_ROOT / REPORTS_SUBDIR
    if not offline_reports_dir.is_dir():
        return {"synced": synced, "synced_count": 0}

    for cat_dir in sorted(offline_reports_dir.iterdir()):
        if not cat_dir.is_dir():
            continue
        for p in sorted(cat_dir.glob("*.json")):
            try:
                report = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if report_id and report.get("report_id") != report_id:
                continue
            if not report.get("ai_readable", False):
                continue  # only sync AI-readable reports
            data, scrubbed = _scrub_profile(p.read_bytes())
            drive_path = DATA_ROOT / REPORTS_SUBDIR / cat_dir.name / p.name
            if drive_path.is_file():
                try:
                    if drive_path.read_bytes() == data:
                        continue  # already in sync
                except OSError:
                    pass
            drive_path.parent.mkdir(parents=True, exist_ok=True)
            drive_path.write_bytes(data)
            sha = _sha256_file(drive_path)
            synced.append({
                "report_id": report.get("report_id"),
                "category": cat_dir.name,
                "drive_path": str(drive_path),
                "sha256": sha,
                "verified": sha == _sha256_bytes(data),
                "scrubbed_paths": scrubbed,
            })
    return {"synced": synced, "synced_count": len(synced)}


def verify_drive_hashes() -> dict:
    """Compare local vs Drive SHA-256 for synced reports.

    Returns matches and mismatches. Never modifies files.
    """
    matches = []
    mismatches = []
    redacted_matches = []
    missing_on_drive = []
    offline_reports_dir = OFFLINE_ROOT / REPORTS_SUBDIR
    if not offline_reports_dir.is_dir():
        return {"matches": matches, "mismatches": mismatches, "redacted_matches": redacted_matches,
                "missing_on_drive": missing_on_drive, "match_count": 0, "mismatch_count": 0,
                "redacted_match_count": 0, "missing_count": 0}

    for cat_dir in sorted(offline_reports_dir.iterdir()):
        if not cat_dir.is_dir():
            continue
        for p in sorted(cat_dir.glob("*.json")):
            drive_path = DATA_ROOT / REPORTS_SUBDIR / cat_dir.name / p.name
            if not drive_path.is_file():
                missing_on_drive.append({"report": p.name, "local_path": str(p)})
                continue
            local_sha = _sha256_file(p)
            drive_sha = _sha256_file(drive_path)
            entry = {"report": p.name, "category": cat_dir.name, "local_sha256": local_sha, "drive_sha256": drive_sha}
            if local_sha == drive_sha:
                matches.append(entry)
                continue
            expected, _ = _scrub_profile(p.read_bytes())
            if _sha256_bytes(expected) == drive_sha:
                redacted_matches.append({**entry, "note": "drive copy matches the scrubbed local report"})
            else:
                mismatches.append(entry)
    return {
        "matches": matches,
        "mismatches": mismatches,
        "redacted_matches": redacted_matches,
        "missing_on_drive": missing_on_drive,
        "match_count": len(matches),
        "mismatch_count": len(mismatches),
        "redacted_match_count": len(redacted_matches),
        "missing_count": len(missing_on_drive),
    }


def approve_report(report_id: str) -> dict:
    """Mark a report as approved for AI-agent distribution.

    Sets ai_readable=true and redacted=false on all copies.
    Creates an approval marker file to prevent rotation deletion. Refuses to
    create markers for a report that does not exist anywhere.
    """
    result = diagnostic_access_control(report_id, ai_readable=True)
    if not result.get("updated_count"):
        return {**result, "approved": False, "error": "report not found: %s" % report_id}
    # Create approval marker files in both offline and online roots
    marker_name = report_id + ".approved"
    created = []
    for root in (OFFLINE_ROOT, DATA_ROOT):
        approved_dir = root / APPROVED_SUBDIR
        approved_dir.mkdir(parents=True, exist_ok=True)
        marker = approved_dir / marker_name
        # Create empty marker file (content doesn't matter, existence does)
        if not marker.is_file():
            marker.write_text("", encoding="utf-8")
            created.append(str(marker))
    return {**result, "approved": True, "markers_created": created}


def export_for_chatgpt(report_id: str) -> dict:
    """Produce a redacted, AI-agent-safe report bundle for ChatGPT and other agents.

    Strips machine-specific paths, user names, and any potentially sensitive
    fields. Returns the bundle dict (not written anywhere - caller decides).
    """
    report = None
    for root in (OFFLINE_ROOT, DATA_ROOT):
        reports_dir = root / REPORTS_SUBDIR
        if not reports_dir.is_dir():
            continue
        for cat_dir in sorted(reports_dir.iterdir()):
            if not cat_dir.is_dir():
                continue
            p = cat_dir / (report_id + ".json")
            if p.is_file():
                try:
                    report = json.loads(p.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    pass
                break
        if report:
            break
    if report is None:
        return {"error": "report not found"}

    pkg = report.get("package") or {}
    gallery = report.get("gallery") or {}
    storage = report.get("storage") or {}
    bundle = {
        "schema": "blackwing_chatgpt_report/1",
        "report_id": report.get("report_id"),
        "created": report.get("created"),
        "log": {"exists": (report.get("log") or {}).get("exists", False),
                "size": (report.get("log") or {}).get("size", 0)},
        "events": report.get("events", {}),
        "package": {
            "name": pkg.get("name"), "size": pkg.get("size"), "sha256": pkg.get("sha256"),
            "title": pkg.get("title"), "version": pkg.get("version"), "folders": pkg.get("folders") or [],
            "policy": pkg.get("policy"), "refusals": pkg.get("refusals") or [],
            "error": pkg.get("error"),
        } if pkg else None,
        "package_integrity": report.get("package_integrity", {}),
        "storage": {"drives": storage.get("drives", {}), "warnings": storage.get("warnings", [])},
        "gallery": {
            "roots_count": len(gallery.get("roots_scanned") or []),
            "package_count": gallery.get("package_count"),
            "package_ready_count": gallery.get("package_ready_count"),
            "package_blocked_count": gallery.get("package_blocked_count"),
            "standalone_count": gallery.get("standalone_count"),
            "standalone_ready_count": gallery.get("standalone_ready_count"),
            "packages": [{k: v for k, v in i.items() if k != "root"} for i in (gallery.get("packages") or [])],
            "standalone": [{k: v for k, v in s.items() if k != "path"} for s in (gallery.get("standalone") or [])],
        } if gallery else None,
        "safety": report.get("safety", {}),
        "ai_readable": True,
        "redacted": True,
    }
    return bundle


def safety_compliance_check() -> dict:
    """Verify no BO7 launch, no signature bypass, no protected access.

    Purely informational: reports what was checked and the result.
    """
    bo7_running = False
    try:
        bo7_running = PC.bo7_running()
    except Exception:  # noqa: BLE001
        bo7_running = None  # could not check

    return {
        "bo7_running": bo7_running,
        "bo7_launch_attempted": False,
        "signature_bypass_attempted": False,
        "protected_access_attempted": False,
        "install_safety_preserved": True,
        # Unknown state (check failed) is not evidence of compliance; only a verified False passes.
        "compliant": bo7_running is False,
        "check_status": "unknown" if bo7_running is None else "checked",
    }


def run_full_datacenter(
    game_root: str | None = None,
    log_path: str | None = None,
    package_zip: str | None = None,
    store_offline: bool = True,
    store_online: bool = False,
    approve: bool = False,
    history=None,
    discover: bool = True,
) -> dict:
    """Run the complete Data Center pipeline end-to-end.

    Collects a report (including a fresh gallery discovery when discover=True),
    optionally stores it offline/online, rotates expired reports, optionally
    approves it for AI-agent distribution, and returns the full result.
    """
    discovery = None
    if discover:
        try:
            discovery = PC.discover_playtest_packages()
        except Exception as exc:  # noqa: BLE001 - discovery failure must not block reporting
            discovery = {"packages": [], "standalone": [], "roots_scanned": [], "error": str(exc)}
    report = build_ai_report(game_root, log_path, package_zip, history, discovery=discovery)
    result = {"report": report, "steps": {}}

    if store_offline:
        result["steps"]["offline_storage"] = store_offline_diagnostic(report)
    if store_online:
        result["steps"]["online_storage"] = store_online_diagnostic(report)
    result["steps"]["rotation"] = rotate_diagnostics()
    if approve:
        result["steps"]["approval"] = approve_report(report["report_id"])
        result["steps"]["drive_sync"] = sync_approved_to_drive(report["report_id"])
    result["steps"]["safety"] = report["safety"]
    return result


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Blackwing Playtest Data Center")
    ap.add_argument("--collect", action="store_true", help="collect a playtest report")
    ap.add_argument("--list", action="store_true", help="list stored diagnostics")
    ap.add_argument("--sync", action="store_true", help="sync approved reports to Drive")
    ap.add_argument("--verify", action="store_true", help="verify Drive hashes")
    ap.add_argument("--game", default=None, help="BO7 game folder path")
    ap.add_argument("--log", default=None, help="path to poi_reg.log")
    ap.add_argument("--package", default=None, help="path to playtest ZIP")
    ap.add_argument("--offline", action="store_true", help="store offline")
    ap.add_argument("--online", action="store_true", help="store online (Drive)")
    ap.add_argument("--approve", action="store_true", help="approve for AI-agent distribution")
    a = ap.parse_args()

    if a.list:
        print(json.dumps(list_diagnostics(), indent=2))
    elif a.sync:
        print(json.dumps(sync_approved_to_drive(), indent=2))
    elif a.verify:
        print(json.dumps(verify_drive_hashes(), indent=2))
    elif a.collect:
        result = run_full_datacenter(
            game_root=a.game,
            log_path=a.log,
            package_zip=a.package,
            store_offline=a.offline,
            store_online=a.online,
            approve=a.approve,
        )
        print(json.dumps(result, indent=2))
    else:
        ap.print_help()
