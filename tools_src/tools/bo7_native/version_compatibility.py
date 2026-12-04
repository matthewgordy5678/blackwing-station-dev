"""Read-only BO7/Kronos version and compatibility change monitor.

This module only fingerprints configured game/Kronos files and project evidence.
It never installs updates, launches BO7, alters game files, or promotes a runtime
capability based on a version bump or keyword match.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from typing import Iterable

SCHEMA = "blackwing_version_compatibility/1"
STORE_SCHEMA = "blackwing_version_profiles/1"
DEFAULT_EVIDENCE = (
    "data/research/bo7_native_asset_loading_status.md",
    "data/game_targets.json",
    "tools/asset_loading_backends.py",
    "tools/native_asset_bridge.py",
    "tools/bo7_native/runtime_backend.py",
)
GATE_IDS = ("REQ-01", "REQ-02", "REQ-03", "REQ-04", "REQ-05")
TESTS_BY_CHANGE = {
    "game_or_kronos": (
        "test_asset_loading_backends.py",
        "test_native_asset_bridge.py",
        "test_runtime_registration_contract.py",
        "test_bo7_native_pipeline.py",
    ),
    "script_catalog": (
        "test_gsc_translate.py",
        "test_gsc_link_check.py",
        "test_bw_universal_sdk.py",
    ),
    "runtime_evidence": (
        "test_asset_loading_backends.py",
        "test_native_asset_bridge.py",
        "test_runtime_registration_contract.py",
    ),
    "format_catalog": (
        "test_asset_loading_backends.py",
        "test_native_asset_bridge.py",
        "test_bo7_native_pipeline.py",
        "test_bo7_asset_compiler_project.py",
    ),
    "tool_registry": ("test_studio_health.py", "test_version_compatibility.py"),
}
_GSC_DECL = re.compile(r"(?im)^\s*(?:function|builtin|export)\s+([A-Za-z_$][\w$]*)\b")
_SCRIPT_CALL = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(")
_ASSET_SUFFIX = re.compile(r"(?i)\.(?:glb|gltf|fbx|obj|xmodel_export|xmodel_bin|iwi|dds|tga|png|ktx2|ff|zone|bsp|clipmap|navmesh)\b")
_RUNTIME_INTERFACE = re.compile(r"(?i)\b(?:register_(?:xmodel|model|material|texture|world|zone|navmesh|map)|load_(?:zone|world|model)|compile_(?:zone|asset)|runtime\s+(?:asset|model|material|world|zone)\s+(?:api|interface|loader))\b")
_NEGATED_CAPABILITY = re.compile(
    r"(?i)\b(?:unsupported|not\s+supported|does\s+not\s+support|unavailable|not\s+available|"
    r"missing|blocked|unverified|not\s+verified|not\s+proven|no\s+(?:known\s+)?runtime\s+(?:api|interface|loader))\b"
)
_CAPABILITY_DIRS = ("docs", "data/research")
_CAPABILITY_SUFFIXES = {".md", ".txt", ".json", ".py", ".pyw", ".h", ".hpp", ".c", ".cpp"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_version_resource(path: Path) -> str | None:
    """Read Windows PE version metadata without loading/executing the program."""
    if os.name != "nt" or path.suffix.lower() != ".exe":
        return None
    try:
        version = ctypes.WinDLL("version", use_last_error=True)
        get_size = version.GetFileVersionInfoSizeW
        get_size.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint32)]
        get_size.restype = ctypes.c_uint32
        handle = ctypes.c_uint32(0)
        size = get_size(str(path), ctypes.byref(handle))
        if not size:
            return None
        blob = ctypes.create_string_buffer(size)
        get_info = version.GetFileVersionInfoW
        get_info.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        get_info.restype = ctypes.c_int
        if not get_info(str(path), 0, size, blob):
            return None
        value = ctypes.c_void_p()
        length = ctypes.c_uint32()
        query = version.VerQueryValueW
        query.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32)]
        query.restype = ctypes.c_int
        if not query(blob, "\\", ctypes.byref(value), ctypes.byref(length)) or length.value < 16:
            return None
        words = ctypes.cast(value, ctypes.POINTER(ctypes.c_uint32))
        if words[0] != 0xFEEF04BD:
            return None
        ms, ls = words[2], words[3]
        return f"{ms >> 16}.{ms & 0xffff}.{ls >> 16}.{ls & 0xffff}"
    except (AttributeError, OSError, TypeError, ValueError):
        return None


def _file_snapshot(path: Path, label: str) -> dict:
    path = path.expanduser().resolve()
    if not path.is_file():
        return {"label": label, "path": str(path), "present": False, "version": None, "sha256": None}
    stat = path.stat()
    return {
        "label": label,
        "path": str(path),
        "present": True,
        "version": _safe_version_resource(path),
        "bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": _sha256(path),
    }


def _configured_paths(root: Path) -> tuple[Path | None, list[Path]]:
    """Use explicit env/settings only; do not guess a game executable by scanning disks."""
    kronos_value = os.environ.get("BLACKWING_KRONOS_ROOT") or os.environ.get("BW_KRONOS_ROOT")
    bo7_exe_value = os.environ.get("BLACKWING_BO7_EXE") or os.environ.get("BW_BO7_EXE")
    try:
        tools_dir = root / "tools"
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        import bw_paths  # type: ignore

        settings = bw_paths.load(refresh=True)
        if not kronos_value:
            kronos_value = settings.get("kronos_root")
        if not bo7_exe_value:
            install = settings.get("bo7_install")
            if install and Path(install).is_file():
                bo7_exe_value = install
            elif install and Path(install).is_dir():
                install_dir = Path(install)
                # Deliberately bounded discovery: check the configured game root
                # and one child level only; never crawl a whole drive.
                for candidate_name in ("cod.exe", "BlackOps7.exe", "BlackOps7Launcher.exe"):
                    candidates = [install_dir / candidate_name]
                    candidates.extend(install_dir.glob(f"*/{candidate_name}"))
                    found = next((candidate for candidate in candidates if candidate.is_file()), None)
                    if found is not None:
                        bo7_exe_value = found
                        break
    except Exception:  # settings are optional; explicit paths remain usable
        pass
    if not bo7_exe_value:
        # Use the already configured BO7 target installation path, if present.
        # Only inspect that exact path and known executable names at one level.
        try:
            config_path = root / "data" / "game_targets.json"
            game_data = json.loads(config_path.read_text(encoding="utf-8-sig"))
            target = game_data.get("targets", {}).get("bo7", {})
            install = target.get("install", {})
            candidates = []
            for raw in install.get("paths", []) + install.get("dirs", []):
                configured = Path(raw).expanduser()
                if configured.is_file() and configured.suffix.lower() == ".exe":
                    candidates.append(configured)
                elif configured.is_dir():
                    for name in ("cod25-cod.exe", "cod.exe", "BlackOps7.exe", "BlackOps7Launcher.exe"):
                        candidates.append(configured / name)
                        candidates.extend(configured.glob(f"*/{name}"))
            found = next((candidate for candidate in candidates if candidate.is_file()), None)
            if found is not None:
                bo7_exe_value = found
        except (OSError, ValueError, TypeError):
            pass
    kronos = Path(kronos_value).expanduser() if kronos_value else None
    exes = [Path(bo7_exe_value).expanduser()] if bo7_exe_value else []
    return kronos, exes


def _manifest_snapshot(kronos_root: Path) -> dict:
    root = kronos_root.expanduser().resolve()
    if (root / "cod25" / "kronos").is_dir() and not (root / "mods").is_dir():
        root = root / "cod25" / "kronos"
    manifest = root / "launcher_manifest.txt"
    raw = None
    version = None
    if manifest.is_file():
        try:
            raw = manifest.read_text(encoding="utf-8", errors="replace")
            for line in raw.splitlines():
                if line.strip().lower().startswith("version "):
                    version = line.split(None, 1)[1].strip()
                    break
        except OSError:
            raw = None
    row = _file_snapshot(manifest, "kronos_launcher_manifest")
    row.update({"root": str(root), "version": version, "manifest_readable": raw is not None})
    # Record only runtime-relevant documented directory names, not their contents.
    assets = root / "Assets"
    mods = root / "mods"
    row["asset_folders"] = sorted(p.name for p in assets.iterdir() if p.is_dir()) if assets.is_dir() else []
    row["mods_manifest"] = _file_snapshot(root / "mods.json", "kronos_mods_manifest") if (root / "mods.json").is_file() else None
    row["mods_folder_present"] = mods.is_dir()
    row["local_mods"] = _mod_inventory(mods)
    return row


def _mod_inventory(mods_dir: Path, max_mods: int = 500, max_files_per_mod: int = 4000) -> list[dict]:
    """Fingerprint local mod manifests/scripts for compatibility review; never edit them."""
    if not mods_dir.is_dir():
        return []
    rows = []
    for folder in sorted((p for p in mods_dir.iterdir() if p.is_dir()), key=lambda p: p.name.casefold())[:max_mods]:
        manifest_path = folder / "mod.json"
        manifest = {}
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                manifest = {}
        if not isinstance(manifest, dict):
            manifest = {}
        script_files = []
        for relative in ("scripts", "lua"):
            directory = folder / relative
            if not directory.is_dir():
                continue
            for path in sorted(directory.rglob("*"), key=lambda p: str(p).casefold()):
                if not path.is_file() or path.suffix.casefold() not in {".gsc", ".csc", ".lua"}:
                    continue
                try:
                    script_text = path.read_text(encoding="utf-8", errors="replace")
                    script_files.append({"path": str(path.relative_to(folder)), "sha256": _sha256(path),
                                         "bytes": path.stat().st_size,
                                         "call_symbols": sorted(set(_SCRIPT_CALL.findall(script_text)))})
                except OSError:
                    continue
                if len(script_files) >= max_files_per_mod:
                    break
        rows.append({
            "id": str(manifest.get("id") or folder.name), "name": str(manifest.get("name") or folder.name),
            "path": str(folder.resolve()), "manifest_sha256": _sha256(manifest_path) if manifest_path.is_file() else None,
            "declared_version": manifest.get("version"), "target": manifest.get("target") or manifest.get("game"),
            "script_files": script_files,
            "inventory_sha256": hashlib.sha256(json.dumps(script_files, sort_keys=True).encode()).hexdigest(),
            "compatibility": "unknown_until_retested_for_game_version",
        })
    return rows


def _tool_registry_inventory(root: Path, max_tools: int = 1000) -> list[dict]:
    """Read registered tool declarations so game updates can produce an explicit review list."""
    registry = root / "tools" / "registry"
    rows = []
    if not registry.is_dir():
        return rows
    for path in sorted(registry.glob("*.json"), key=lambda p: p.name.casefold())[:max_tools]:
        try:
            text = path.read_text(encoding="utf-8-sig")
            try:
                item = json.loads(text)
            except ValueError:
                item = json.loads(re.sub(r'\\(?![\\"/bfnrtu])', r"\\\\", text))
        except (OSError, ValueError):
            rows.append({"id": path.stem, "name": path.stem, "path": str(path.resolve()),
                         "registry_valid": False, "sha256": None})
            continue
        if not isinstance(item, dict):
            continue
        rows.append({"id": str(item.get("id") or path.stem), "name": str(item.get("name") or path.stem),
                     "script": str(item.get("script") or ""), "targets": item.get("cod_targets") or item.get("targets") or [],
                     "path": str(path.resolve()), "registry_valid": True, "sha256": _sha256(path)})
    return rows


def _mod_function_impacts(mods: Iterable[dict], removed_symbols: set[str]) -> list[dict]:
    """Find exact local script calls matching removed catalog symbols; this is a review lead, not proof of breakage."""
    if not removed_symbols:
        return []
    impacts = []
    for mod in mods:
        files = []
        for script in mod.get("script_files", []):
            matched = sorted(set(script.get("call_symbols", [])) & removed_symbols)
            if matched:
                files.append({"path": script.get("path"), "removed_function_references": matched})
        if files:
            impacts.append({"id": mod.get("id"), "name": mod.get("name"), "status": "review_required_removed_function_reference",
                            "files": files,
                            "evidence_limit": "The local catalog reports these symbols removed; only an in-game test can establish runtime failure."})
    return impacts


def _runtime_blocker_reviews(candidates: Iterable[dict]) -> list[dict]:
    """Relate local format/interface mentions to exact native blockers without promoting any gate."""
    rules = {
        "REQ-01": ("register_model", "register_xmodel", ".glb", ".gltf", ".fbx", ".obj", ".xmodel"),
        "REQ-02": ("register_material", "register_texture", ".iwi", ".dds", ".tga", ".png", ".ktx2"),
        "REQ-03": ("register_world", "register_zone", "load_zone", ".zone", ".bsp", ".clipmap"),
        "REQ-04": ("register_navmesh", ".navmesh"),
        "REQ-05": ("map entry", "map registration", "register_map", "launch_map", "map selector", "standalone map"),
    }
    results = []
    candidates = list(candidates)
    for gate, terms in rules.items():
        matches = []
        for row in candidates:
            haystack = " ".join([*row.get("format_candidates", []),
                                 *row.get("runtime_interface_candidates", [])]).casefold()
            found = [term for term in terms if term in haystack]
            if found:
                matches.append({"path": row.get("path"), "matched_terms": found,
                                "status": "candidate_unverified"})
        results.append({"id": gate, "candidate_evidence_count": len(matches), "candidate_evidence": matches,
                        "status": "candidate_review_required" if matches else "blocked_no_verified_interface",
                        "runtime_gate_status": "blocked_no_verified_interface",
                        "promotion_requires_supported_backend_and_live_runtime_evidence": True})
    return results


def _tool_compatibility_reviews(root: Path, tools: Iterable[dict], tests: Iterable[str], test_result: dict,
                                update_detected: bool) -> list[dict]:
    """State which registered tools need review and attribute only clearly named regression tests."""
    test_root = root / "tools" / "tests"
    test_names = [p.name for p in test_root.glob("test_*.py")] if test_root.is_dir() else []
    selected = {Path(p).name.casefold() for p in tests}
    failure_text = str(test_result.get("output_tail", "")) + str(test_result.get("stderr_tail", ""))
    failed_modules = set(re.findall(r"(?:FAIL|ERROR):[^\n]*?\((?:tests\.)?(test_[A-Za-z0-9_]+)\.", failure_text))
    failed_modules.update(Path(p).stem for p in re.findall(r"(?m)^FAILED\s+([^\s:]+\.py)::", failure_text))
    output = []
    for tool in tools:
        tokens = {str(tool.get("id", "")).casefold(), Path(str(tool.get("script", ""))).stem.casefold()}
        tokens |= {re.sub(r"[^a-z0-9]+", "_", str(tool.get("name", "")).casefold()).strip("_")}
        tokens.discard("")
        matched = [name for name in test_names if any(token in name.casefold() for token in tokens)]
        selected_matches = [name for name in matched if name.casefold() in selected]
        test_status = "not_run"
        if selected_matches and test_result.get("status") == "passed":
            test_status = "passed"
        elif selected_matches and test_result.get("status") == "failed":
            test_status = "failed_test_needs_triage"
        if any(Path(name).stem in failed_modules for name in selected_matches):
            test_status = "regression_failed"
        output.append({"id": tool.get("id"), "name": tool.get("name"), "targets": tool.get("targets", []),
                       "status": "review_required" if update_detected else "not_assessed",
                       "regression_status": test_status, "matched_regression_tests": matched,
                       "tests_selected_this_check": selected_matches,
                       "unmapped_test_result_is_not_attributed": not bool(matched)})
    return output


def _catalog_symbols(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    symbols = set(_GSC_DECL.findall(text))
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(text)
            for key in ("builtins", "functions", "script_functions", "symbols"):
                value = data.get(key) if isinstance(data, dict) else None
                if isinstance(value, dict):
                    symbols.update(str(k) for k in value)
                elif isinstance(value, list):
                    for row in value:
                        if isinstance(row, str):
                            symbols.add(row)
                        elif isinstance(row, dict) and row.get("name"):
                            symbols.add(str(row["name"]))
            names = data.get("names") if isinstance(data, dict) else None
            if isinstance(names, dict):
                symbols.update(str(value) for value in names.values() if isinstance(value, str) and value)
        except (ValueError, TypeError):
            pass
    return symbols


def _discover_catalogs(root: Path, configured: Iterable[str | Path] | None) -> list[Path]:
    if configured is not None:
        paths = [Path(p).expanduser() for p in configured]
    else:
        search = root / "data" / "research"
        paths = []
        paths.extend((root / "data" / "gsc_port" / "bo7_api.json",
                      root / "data" / "gsc_translation_catalog.json"))
        if search.is_dir():
            for p in search.iterdir():
                if not p.is_file() or p.suffix.lower() not in {".json", ".gsc", ".md", ".txt"}:
                    continue
                name = p.name.casefold()
                if any(term in name for term in ("builtin", "function_catalog", "script_api", "gsc_api")):
                    paths.append(p)
    return sorted({p.resolve() for p in paths if p.is_file()}, key=lambda p: str(p).casefold())


def _evidence_snapshots(root: Path, configured: Iterable[str | Path] | None) -> tuple[list[dict], dict[str, set[str]]]:
    raw_paths = configured if configured is not None else DEFAULT_EVIDENCE
    rows, catalogs = [], {}
    for item in raw_paths:
        path = Path(item)
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            continue
        rows.append(_file_snapshot(path, "runtime_or_api_evidence"))
        catalogs[str(path)] = _catalog_symbols(path)
    return rows, catalogs


def _existing_rollback_references(root: Path, limit: int = 8) -> list[str]:
    backup = root / "backups"
    if not backup.is_dir():
        return []
    dirs = sorted((p for p in backup.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    return [str(p) for p in dirs[:limit]]


def _runtime_gates() -> list[dict]:
    try:
        from tools.bo7_native.runtime_backend import MISSING_RUNTIME_REQUIREMENTS
    except Exception:
        try:
            from bo7_native.runtime_backend import MISSING_RUNTIME_REQUIREMENTS
        except Exception:
            return [{"id": gate, "status": "unknown_blocked_until_evidence"} for gate in GATE_IDS]
    result = []
    for requirement in MISSING_RUNTIME_REQUIREMENTS:
        result.append({"id": requirement.get("id"), "component": requirement.get("component"),
                       "status": "blocked_no_verified_interface", "evidence_change_is_not_proof": True})
    return result


def _format_capabilities() -> list[dict]:
    """Snapshot the SDK's declared BO7 inputs; declaration is not live support."""
    try:
        from tools.asset_loading_backends import list_backends
    except Exception:
        try:
            from asset_loading_backends import list_backends
        except Exception:
            return []
    return [{"backend_id": row.get("backend_id"), "accepted_inputs": row.get("accepted_inputs", []),
             "availability": row.get("availability"), "runtime_tested": bool(row.get("runtime_tested"))}
            for row in list_backends("bo7")]


def _local_capability_candidates(root: Path, extra_roots: Iterable[str | Path] = (),
                                 max_files: int = 1200, max_bytes: int = 2_000_000) -> list[dict]:
    """Find newly added local format/API evidence without treating text as proof.

    This is a bounded local scan of docs, research notes, and the native SDK source.
    Candidate mentions always require manual verification and never unlock a gate.
    """
    files: list[Path] = []
    for relative in _CAPABILITY_DIRS:
        folder = root / relative
        if not folder.is_dir():
            continue
        files.extend(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in _CAPABILITY_SUFFIXES
                     and not any(part.casefold() in {"backups", "__pycache__", ".git"} for part in p.parts))
    readme = root / "README.md"
    if readme.is_file():
        files.append(readme)
    # Search only fixed, known documentation/toolkit folders beside explicitly
    # configured installations. Never crawl the entire game directory.
    for raw_root in extra_roots:
        install = Path(raw_root).expanduser()
        for relative in ("docs", "Documentation", "SDK", "sdk", "examples", "include", "tools"):
            folder = install / relative
            if not folder.is_dir():
                continue
            candidates = sorted((p for p in folder.rglob("*") if p.is_file()
                                 and p.suffix.lower() in _CAPABILITY_SUFFIXES
                                 and not any(part.casefold() in {"backups", "__pycache__", ".git"}
                                             for part in p.parts)),
                                key=lambda p: str(p).casefold())
            files.extend(candidates[:250])
    result = []
    for path in sorted(set(files), key=lambda p: str(p).casefold())[:max_files]:
        try:
            if path.stat().st_size > max_bytes:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # Ignore negative statements: they describe a known gap, not a newly
        # available capability. Such mentions remain in the evidence document,
        # while the runtime gates continue to be represented by _runtime_gates().
        evidence_lines = [line for line in text.splitlines() if not _NEGATED_CAPABILITY.search(line)]
        evidence_text = "\n".join(evidence_lines)
        formats = sorted({match.casefold() for match in _ASSET_SUFFIX.findall(evidence_text)})
        interfaces = sorted({match.group(0) for match in _RUNTIME_INTERFACE.finditer(evidence_text)})
        if not formats and not interfaces:
            continue
        result.append({
            "path": str(path.resolve()), "sha256": _sha256(path),
            "format_candidates": formats, "runtime_interface_candidates": interfaces,
            "status": "candidate_unverified",
            "evidence_limit": "Local text/source match only; no BO7 runtime capability is inferred.",
        })
    return result


def _load_store(path: Path) -> dict:
    if not path.is_file():
        return {"schema": STORE_SCHEMA, "profiles": [], "latest_fingerprints": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {"schema": STORE_SCHEMA, "profiles": [], "latest_fingerprints": {}, "store_warning": "profile store unreadable; new profile initialized"}
    if not isinstance(data, dict) or data.get("schema") != STORE_SCHEMA:
        return {"schema": STORE_SCHEMA, "profiles": [], "latest_fingerprints": {}, "store_warning": "unsupported profile schema; new profile initialized"}
    data.setdefault("profiles", [])
    data.setdefault("latest_fingerprints", {})
    return data


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
        temp = Path(stream.name)
    os.replace(temp, path)


def _related_tests(root: Path, change_kinds: set[str]) -> list[str]:
    names: set[str] = set()
    for kind in change_kinds:
        names.update(TESTS_BY_CHANGE.get(kind, ()))
    test_root = root / "tools" / "tests"
    if "game_or_kronos" in change_kinds and test_root.is_dir():
        # Expand the core runtime tests with tests mapped to registered BO7 tools.
        available = {p.name.casefold(): p.name for p in test_root.glob("test_*.py")}
        for tool in _tool_registry_inventory(root):
            targets = tool.get("targets", [])
            if not isinstance(targets, list) or "bo7" not in {str(t).casefold() for t in targets}:
                continue
            tokens = {str(tool.get("id", "")).casefold(), Path(str(tool.get("script", ""))).stem.casefold(),
                      re.sub(r"[^a-z0-9]+", "_", str(tool.get("name", "")).casefold()).strip("_")}
            for filename in available:
                if any(token and token in filename for token in tokens):
                    names.add(available[filename])
    return [str(test_root / name) for name in sorted(names) if (test_root / name).is_file()]


def run_relevant_tests(root: str | Path, test_paths: Iterable[str | Path], timeout: int = 1800) -> dict:
    """Run a restricted offline test set; never runs game automation or launchers."""
    base = Path(root).resolve(strict=True)
    tests_root = (base / "tools" / "tests").resolve()
    selected = []
    for path in test_paths:
        p = Path(path).resolve(strict=True)
        if tests_root not in p.parents or p.suffix != ".py" or p.name.startswith("test_game_live"):
            return {"status": "refused_unsafe_test_path", "tests": [str(p)], "game_launched": False}
        selected.append(str(p))
    if not selected:
        return {"status": "not_needed", "tests": [], "game_launched": False}
    try:
        import pytest  # noqa: F401
        command = [sys.executable, "-m", "pytest", "-q", *selected]
    except ImportError:
        # The current focused regression files use unittest; keep automated
        # version checks functional on Python installations without pytest.
        command = [sys.executable, "-m", "unittest", *[
            "tools.tests." + Path(p).stem for p in selected
        ]]
    try:
        # Test runners may set PYTHONPATH to the production checkout. Do not let
        # that override a deliberately isolated test root (for example, a
        # temporary tools/tests fixture used by this compatibility checker).
        # The selected project root is already the subprocess cwd, so Python
        # can import project-local tests and helpers without inheriting paths
        # from another checkout.
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        result = subprocess.run(command, cwd=base, env=env, capture_output=True,
                                text=True, timeout=timeout)
        output = (result.stdout + "\n" + result.stderr)[-12000:]
        match = re.search(r"(\d+)\s+passed", output) or re.search(r"Ran\s+(\d+)\s+tests?", output)
        return {"status": "passed" if result.returncode == 0 else "failed", "return_code": result.returncode,
                "tests": selected, "passed_count": int(match.group(1)) if match else None,
                "output_tail": output, "game_launched": False}
    except subprocess.TimeoutExpired as exc:
        return {"status": "timeout", "tests": selected, "output_tail": str(exc), "game_launched": False}
    except OSError as exc:
        return {"status": "runner_unavailable", "tests": selected, "error": str(exc), "game_launched": False}


def check_versions(
    root: str | Path,
    kronos_root: str | Path | None = None,
    game_executables: Iterable[str | Path] | None = None,
    evidence_files: Iterable[str | Path] | None = None,
    function_catalogs: Iterable[str | Path] | None = None,
    run_tests_on_change: bool = True,
) -> dict:
    """Explicitly inspect versions, capability evidence and known script catalogs.

    First run records a baseline; later game/runtime/catalog changes schedule only
    related local tests. New evidence is surfaced for review but never auto-enables
    a BO7 native capability.
    """
    base = Path(root).expanduser().resolve(strict=True)
    configured_kronos, configured_exes = _configured_paths(base)
    kronos_path = Path(kronos_root).expanduser() if kronos_root else configured_kronos
    exes = [Path(p).expanduser() for p in game_executables] if game_executables is not None else configured_exes

    snapshots = []
    if kronos_path is not None:
        snapshots.append(_manifest_snapshot(kronos_path))
    for exe in exes:
        snapshots.append(_file_snapshot(exe, "bo7_executable"))

    catalogs = _discover_catalogs(base, function_catalogs)
    catalog_rows, symbol_map = [], {}
    for p in catalogs:
        snap = _file_snapshot(p, "script_function_catalog")
        catalog_rows.append(snap)
        symbol_map[str(p)] = _catalog_symbols(p)
    evidence_rows, evidence_symbols = _evidence_snapshots(base, evidence_files)
    installed_evidence_roots = []
    for row in snapshots:
        if row.get("label") == "kronos_launcher_manifest" and row.get("root"):
            installed_evidence_roots.append(row["root"])
        elif row.get("label") == "bo7_executable" and row.get("path"):
            installed_evidence_roots.append(str(Path(row["path"]).parent))
    capability_candidates = _local_capability_candidates(base, installed_evidence_roots)
    format_rows = _format_capabilities()
    tool_rows = _tool_registry_inventory(base)

    target_paths = sorted(str(row.get("path", "")).casefold() for row in snapshots)
    target_key = hashlib.sha256(json.dumps(target_paths, separators=(",", ":")).encode()).hexdigest()[:16]
    version_labels = []
    for row in snapshots:
        raw_label = str(row.get("label", "installation"))
        label = {"bo7_executable": "BO7", "kronos_launcher_manifest": "Kronos"}.get(raw_label, raw_label)
        version = row.get("version")
        if not version and row.get("sha256"):
            version = "hash-" + str(row["sha256"])[:12]
        version_labels.append(f"{label}={version or ('missing' if not row.get('present', row.get('manifest_readable')) else 'unversioned')}")
    version_profile_label = " + ".join(sorted(version_labels)) or "no-versioned-installation-detected"
    version_profile_id = hashlib.sha256((target_key + "|" + version_profile_label).encode()).hexdigest()[:20]

    store_path = base / "data" / "compatibility" / "version_profiles.json"
    report_path = base / "data" / "compatibility" / "reports" / "latest_version_check.json"
    store = _load_store(store_path)
    fingerprint_data = {"installations": snapshots, "function_catalogs": catalog_rows,
                        "evidence": evidence_rows, "format_capabilities": format_rows,
                        "local_capability_candidates": capability_candidates,
                        "registered_tools": tool_rows}
    fingerprint = hashlib.sha256(json.dumps(fingerprint_data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    latest = store["latest_fingerprints"]
    previous = latest.get("by_target", {}).get(target_key)
    if previous is None:
        # Migrate old stores only when the exact same configured installation paths match.
        legacy = latest.get("current")
        legacy_paths = sorted(str(row.get("path", "")).casefold()
                              for row in (legacy or {}).get("data", {}).get("installations", []))
        if legacy is not None and legacy_paths == target_paths:
            previous = legacy
    changed = previous is not None and previous.get("sha256") != fingerprint
    first = previous is None

    change_kinds: set[str] = set()
    changed_files: list[str] = []
    script_diffs = []
    format_diffs = []
    runtime_candidate_diffs = []
    mod_diffs = []
    tool_registry_diffs = []
    if changed:
        old_by_path = {row.get("path"): row for row in previous.get("data", {}).get("installations", [])}
        for row in snapshots:
            old = old_by_path.get(row.get("path"))
            if old != row:
                changed_files.append(row.get("path", ""))
                change_kinds.add("game_or_kronos")
                old_mods = {str(mod.get("id")): mod for mod in old.get("local_mods", [])} if old else {}
                new_mods = {str(mod.get("id")): mod for mod in row.get("local_mods", [])}
                for mod_id in sorted(old_mods.keys() | new_mods.keys()):
                    before_mod, after_mod = old_mods.get(mod_id), new_mods.get(mod_id)
                    if before_mod != after_mod:
                        mod_diffs.append({"id": mod_id, "name": (after_mod or before_mod).get("name"),
                                          "change": "added" if before_mod is None else "removed" if after_mod is None else "changed",
                                          "compatibility": "review_required", "regression_status": "not_run"})
        old_catalogs = {row.get("path"): row for row in previous.get("data", {}).get("function_catalogs", [])}
        for row in catalog_rows:
            old = old_catalogs.get(row.get("path"))
            if old != row:
                path = row.get("path", "")
                changed_files.append(path)
                change_kinds.add("script_catalog")
                before = _catalog_symbols(Path(path)) if old is None else set()
                after = symbol_map.get(path, set())
                if old is not None:
                    before = set(previous.get("catalog_symbols", {}).get(path, []))
                script_diffs.append({"path": path, "added": sorted(after - before), "removed": sorted(before - after)})
        for path, old in old_catalogs.items():
            if path not in {row.get("path") for row in catalog_rows}:
                changed_files.append(path)
                change_kinds.add("script_catalog")
                script_diffs.append({"path": path, "added": [], "removed": sorted(previous.get("catalog_symbols", {}).get(path, [])),
                                     "catalog_removed": True})
        old_evidence = {row.get("path"): row for row in previous.get("data", {}).get("evidence", [])}
        for row in evidence_rows:
            if old_evidence.get(row.get("path")) != row:
                path = row.get("path", "")
                changed_files.append(path)
                change_kinds.add("runtime_evidence")
        current_evidence_paths = {row.get("path") for row in evidence_rows}
        for path in old_evidence.keys() - current_evidence_paths:
            changed_files.append(path)
            change_kinds.add("runtime_evidence")
        old_tools = {row.get("id"): row for row in previous.get("data", {}).get("registered_tools", [])}
        new_tools = {row.get("id"): row for row in tool_rows}
        for tool_id in sorted(old_tools.keys() | new_tools.keys()):
            before, after = old_tools.get(tool_id), new_tools.get(tool_id)
            if before != after:
                tool_registry_diffs.append({"id": tool_id,
                    "change": "added" if before is None else "removed" if after is None else "changed",
                    "name": (after or before).get("name")})
                changed_files.append((after or before).get("path", ""))
                change_kinds.add("tool_registry")
        if previous.get("data", {}).get("format_capabilities", []) != format_rows:
            changed_files.append("Blackwing SDK BO7 accepted-input/capability catalog")
            change_kinds.add("format_catalog")
            old_by_backend = {str(row.get("backend_id")): set(row.get("accepted_inputs", []))
                              for row in previous.get("data", {}).get("format_capabilities", [])}
            new_by_backend = {str(row.get("backend_id")): set(row.get("accepted_inputs", [])) for row in format_rows}
            for backend_id in sorted(old_by_backend.keys() | new_by_backend.keys()):
                before, after = old_by_backend.get(backend_id, set()), new_by_backend.get(backend_id, set())
                if before != after:
                    format_diffs.append({"backend_id": backend_id, "added_candidates": sorted(after - before),
                                         "removed": sorted(before - after), "runtime_tested": any(
                                             row.get("backend_id") == backend_id and row.get("runtime_tested")
                                             for row in format_rows)})
        old_candidates = {row.get("path"): row for row in previous.get("data", {}).get("local_capability_candidates", [])}
        new_candidates = {row.get("path"): row for row in capability_candidates}
        for path in sorted(old_candidates.keys() | new_candidates.keys()):
            before = old_candidates.get(path, {})
            after = new_candidates.get(path, {})
            if before == after:
                continue
            prior_formats = set(before.get("format_candidates", []))
            current_formats = set(after.get("format_candidates", []))
            prior_interfaces = set(before.get("runtime_interface_candidates", []))
            current_interfaces = set(after.get("runtime_interface_candidates", []))
            if current_formats != prior_formats:
                format_diffs.append({"path": path, "added_candidates": sorted(current_formats - prior_formats),
                                     "removed": sorted(prior_formats - current_formats),
                                     "status": "candidate_unverified"})
                change_kinds.add("format_catalog")
            if current_interfaces != prior_interfaces:
                runtime_candidate_diffs.append({"path": path,
                    "added_candidates": sorted(current_interfaces - prior_interfaces),
                    "removed": sorted(prior_interfaces - current_interfaces),
                    "status": "candidate_unverified"})
                changed_files.append(path)
                change_kinds.add("runtime_evidence")

    tests = _related_tests(base, change_kinds)
    test_result = {"status": "not_run", "tests": tests, "game_launched": False}
    if changed and tests and run_tests_on_change:
        test_result = run_relevant_tests(base, tests)
    current_mods = {}
    removed_functions = {name for row in script_diffs for name in row.get("removed", [])}
    function_impacts = []
    if change_kinds & {"game_or_kronos", "script_catalog"}:
        for row in snapshots:
            for mod in row.get("local_mods", []):
                current_mods[str(mod.get("id"))] = mod
        function_impacts = _mod_function_impacts(current_mods.values(), removed_functions)
        impacts_by_mod = {str(row.get("id")): row for row in function_impacts}
        for mod_id, mod in sorted(current_mods.items()):
            impact = impacts_by_mod.get(mod_id)
            mod_diffs.append({"id": mod_id, "name": mod.get("name"),
                              "change": "game_update_review" if "game_or_kronos" in change_kinds else "script_catalog_review",
                              "compatibility": "review_required_removed_function_reference" if impact else "review_required",
                              "removed_function_impact": impact,
                              "regression_status": test_result.get("status"),
                              "script_count": len(mod.get("script_files", [])),
                              "changed_in_mod_inventory": any(row.get("id") == mod_id and row.get("change") == "changed" for row in mod_diffs),
                              "note": "Automated local regression status is not proof of in-game compatibility."})

    update_detected = bool(change_kinds & {"game_or_kronos", "script_catalog", "format_catalog", "runtime_evidence", "tool_registry"})
    tool_reviews = _tool_compatibility_reviews(base, tool_rows, tests, test_result, update_detected)
    blocker_reviews = _runtime_blocker_reviews(capability_candidates)

    run_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    profile = {
        "schema": SCHEMA,
        "version_profile_id": version_profile_id,
        "version_profile_label": version_profile_label,
        "installation_target_key": target_key,
        "checked_at_utc": run_at,
        "fingerprint_sha256": fingerprint,
        "status": "baseline_initialized" if first else ("changed_review_required" if changed else "unchanged"),
        "installations": snapshots,
        "function_catalogs": catalog_rows,
        "format_capabilities": format_rows,
        "script_function_diffs": script_diffs,
        "mod_compatibility_reviews": mod_diffs,
        "mod_function_reference_impacts": function_impacts,
        "registered_tool_inventory": tool_rows,
        "tool_registry_changes": tool_registry_diffs,
        "tool_compatibility_reviews": tool_reviews,
        "mod_compatibility_note": "Mods are marked for review after game/runtime changes; only observed regression failures are called out, not inferred from version numbers.",
        "asset_format_diffs": format_diffs,
        "runtime_interface_candidate_diffs": runtime_candidate_diffs,
        "local_capability_candidates": capability_candidates,
        "capability_evidence_note": "Candidates are identified from local docs/source; they are not verified support and cannot resolve REQ-01..REQ-05 automatically.",
        "changed_files": sorted(set(changed_files)),
        "change_kinds": sorted(change_kinds),
        "tests_to_rerun": tests,
        "tests": test_result,
        "native_requirements": _runtime_gates(),
        "native_blocker_candidate_reviews": blocker_reviews,
        "native_requirement_promotions": [],
        "runtime_evidence_review_required": "runtime_evidence" in change_kinds,
        "runtime_evidence_note": "Changed documentation or evidence is a review lead only; it cannot unlock a runtime gate automatically.",
        "rollback_references": _existing_rollback_references(base),
        "game_launched": False,
        "game_or_kronos_files_modified": False,
        "auto_update_installed": False,
    }
    store["profiles"].append(profile)
    store["profiles"] = store["profiles"][-200:]
    latest_snapshot = {
        "sha256": fingerprint,
        "checked_at_utc": run_at,
        "version_profile_id": version_profile_id,
        "data": fingerprint_data,
        "catalog_symbols": {p: sorted(symbols) for p, symbols in {**symbol_map, **evidence_symbols}.items()},
    }
    latest["current"] = latest_snapshot
    latest.setdefault("by_target", {})[target_key] = latest_snapshot
    _atomic_json(store_path, store)
    _atomic_json(report_path, profile)
    return profile

