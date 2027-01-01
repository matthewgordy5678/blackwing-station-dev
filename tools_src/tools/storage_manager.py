r"""storage_manager.py - Blackwing permanent storage management.

Centralises path resolution and disk-space checking across every Blackwing tool.
Default temp/build/asset roots live on E: or F: (E:\Blackwing_Temp,
E:\Blackwing_Builds, F:\Blackwing_Assets, F:\Blackwing_Backups by default).
The env.Env work root defaults to D:\zm_bo7_work\uce_live (BW_UCE_ROOT) and is
honored whenever a build passes it as dest_dir; the space guard always measures
the REAL destination drive and never silently falls back to C:. Paths are
configurable via data/storage_config.json and the BW_STORAGE_* environment
variables.

Usage:
    import storage_manager as SM

    SM.check_space_before_install(game_root, pkg_path)   # raises StorageError if tight
    SM.check_space_before_build(tool_name)
    SM.temp_dir()          -> E:\\Blackwing_Temp (or override)
    SM.builds_dir()        -> E:\\Blackwing_Builds
    SM.assets_dir()        -> F:\\Blackwing_Assets
    SM.backups_dir()       -> F:\\Blackwing_Backups
    SM.ai_models_dir()     -> F:\\AI_Models
    SM.pyinstaller_temp()  -> E:\\Blackwing_Builds\\pyinstaller_temp
    SM.playtest_stage()    -> E:\\Blackwing_Temp\\playtest_stage
    SM.report()            -> dict with drive free GBs and path table

CLI:
    py -3.12 tools/storage_manager.py report      print drive free space
    py -3.12 tools/storage_manager.py check        check all drives are healthy
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from types import MappingProxyType

HERE   = Path(__file__).resolve().parent
ROOT   = HERE.parent
CONFIG = ROOT / "data" / "storage_config.json"

# Hard defaults — override in data/storage_config.json
_DEFAULTS = {
    "temp_root":          "E:\\Blackwing_Temp",
    "builds_root":        "E:\\Blackwing_Builds",
    "assets_root":        "F:\\Blackwing_Assets",
    "backups_root":       "F:\\Blackwing_Backups",
    "ai_models_root":     "F:\\AI_Models",
    "pyinstaller_temp":   "E:\\Blackwing_Builds\\pyinstaller_temp",
    "playtest_stage":     "E:\\Blackwing_Temp\\playtest_stage",
    "log_archive":        "F:\\Blackwing_Backups\\log_archive",
}

_SPACE_MINIMUMS = {
    "install_gb":    2.0,
    "build_gb":      5.0,
    "conversion_gb": 3.0,
    "warn_gb":       10.0,
    "system_min_gb": 50.0,   # practical C: headroom target (warn, never silent fallback)
}

# Public read-only mapping (callers can't mutate internal thresholds)
SPACE_MINIMUMS = MappingProxyType(_SPACE_MINIMUMS)


class StorageError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------
_cfg: dict | None = None


def _config() -> dict:
    global _cfg
    if _cfg is None:
        try:
            raw = json.loads(CONFIG.read_text(encoding="utf-8"))
            _cfg = {**_DEFAULTS, **raw.get("paths", {})}
        except Exception:
            _cfg = dict(_DEFAULTS)
    return _cfg


def _path(key: str) -> str:
    env_key = "BW_STORAGE_" + key.upper()
    return os.environ.get(env_key) or _config().get(key) or _DEFAULTS.get(key, "")


def _ensure(p: str) -> str:
    """Create directory if missing, return path."""
    if p:
        try:
            os.makedirs(p, exist_ok=True)
        except OSError:
            pass
    return p


def effective_build_root() -> str:
    """Read-only effective build root with full env var precedence:
    BW_STORAGE_BUILD_ROOT env var first, then BW_STORAGE_BUILDS_ROOT,
    then the configured default (E:\\Blackwing_Builds). Never creates anything;
    returns the path a build would target by default."""
    p = os.environ.get("BW_STORAGE_BUILD_ROOT")
    if p:
        return p
    p = os.environ.get("BW_STORAGE_BUILDS_ROOT")
    if p:
        return p
    return _config().get("builds_root", _DEFAULTS["builds_root"])


def build_root() -> str:
    """Effective build root directory (created if missing). Honors
    BW_STORAGE_BUILD_ROOT, then BW_STORAGE_BUILDS_ROOT, then default."""
    return _ensure(effective_build_root())


# ---------------------------------------------------------------------------
# Public path accessors
# ---------------------------------------------------------------------------
def temp_dir()          -> str: return _ensure(_path("temp_root"))
def builds_dir()        -> str: return _ensure(_path("builds_root"))
def assets_dir()        -> str: return _ensure(_path("assets_root"))
def backups_dir()       -> str: return _ensure(_path("backups_root"))
def ai_models_dir()     -> str: return _ensure(_path("ai_models_root"))
def pyinstaller_temp()  -> str: return _ensure(_path("pyinstaller_temp"))
def playtest_stage()    -> str: return _ensure(_path("playtest_stage"))
def log_archive()       -> str: return _ensure(_path("log_archive"))


# ---------------------------------------------------------------------------
# Space checking
# ---------------------------------------------------------------------------
def free_gb(path: str) -> float:
    """Return free GB on the drive that contains path. Returns 999 on error (legacy callers only)."""
    try:
        total, used, free = shutil.disk_usage(path)
        return free / 1_073_741_824
    except Exception:
        return 999.0


def drive_root(path: str) -> str:
    """The actual drive/volume that will receive writes to path (never an assumed letter)."""
    p = os.path.abspath(str(path or "."))
    drive, _ = os.path.splitdrive(p)
    if drive:
        return drive + os.sep
    # POSIX (no drive letter): the volume root always exists, but a
    # not-yet-created destination path does not. Walk up to the nearest
    # existing ancestor so free-space checks measure the real volume
    # instead of reporting the destination itself as "not available".
    q = p
    while not os.path.exists(q):
        parent = os.path.dirname(q)
        if parent == q:
            break
        q = parent
    return q


def free_gb_strict(path: str) -> float:
    """Free GB on the real destination volume; raises instead of guessing when it is unavailable."""
    root = drive_root(path)
    if not os.path.exists(root):
        raise StorageError(
            f"Destination volume {root} is not available. Blackwing will not silently fall back "
            f"to C:. Connect the drive or set the storage path in data/storage_config.json."
        )
    try:
        return shutil.disk_usage(root).free / 1_073_741_824
    except OSError as exc:
        raise StorageError(f"Cannot read free space on {root}: {exc}") from exc


def require_space(dest_path: str, needed_gb: float, label: str = "operation") -> dict:
    """Core guard: verify the real destination drive has room. Raises StorageError when it does not."""
    free = free_gb_strict(dest_path)
    if free < needed_gb:
        root = drive_root(dest_path)
        raise StorageError(
            f"{root} has only {free:.1f} GB free for {label}; need about {needed_gb:.1f} GB. "
            f"Free space or move Blackwing temp/build output to E: or F:."
        )
    return {"drive": drive_root(dest_path), "free_gb": round(free, 1), "needed_gb": round(needed_gb, 1)}


def require_space_for_bytes(dest_path: str, needed_bytes: int, label: str = "operation",
                            multiplier: float = 1.0, minimum_gb: float = 0.0) -> dict:
    need = max((max(needed_bytes, 0) * multiplier) / 1_073_741_824, minimum_gb)
    return require_space(dest_path, need, label)


def check_stage_space(package_zip: str) -> dict:
    """Guard package extraction into the configured staging drive (E: by default)."""
    try:
        size = os.path.getsize(package_zip)
    except OSError:
        size = 0
    return require_space_for_bytes(playtest_stage(), size, "package staging",
                                   multiplier=2.5, minimum_gb=min(_SPACE_MINIMUMS["install_gb"], 0.5))


def _pkg_gb(pkg_path: str) -> float:
    try:
        return os.path.getsize(pkg_path) / 1_073_741_824
    except Exception:
        return 0.0


def check_space_before_install(game_root: str, pkg_path: str) -> None:
    """Raise StorageError if any real destination drive has insufficient space."""
    pkg_gb = _pkg_gb(pkg_path)
    needed = max(pkg_gb * 2.5 + 0.5, _SPACE_MINIMUMS["install_gb"])
    stage = playtest_stage()
    require_space(stage, needed, "staging")
    if game_root:
        require_space(game_root, needed, "game install")
    temp_root = os.environ.get("TEMP") or os.environ.get("TMP") or "C:\\"
    require_space(temp_root, min(needed, _SPACE_MINIMUMS["install_gb"]), "system temp")


def check_space_before_build(tool_name: str = "", dest_dir: str | None = None,
                             estimate_gb: float | None = None) -> None:
    needed = float(estimate_gb if estimate_gb is not None else _SPACE_MINIMUMS["build_gb"])
    require_space(dest_dir or effective_build_root(), needed, "build" + (" " + tool_name if tool_name else ""))


def check_space_before_conversion(label: str = "", dest_dir: str | None = None) -> None:
    needed = _SPACE_MINIMUMS["conversion_gb"]
    require_space(dest_dir or assets_dir(), needed, "conversion" + (" of " + label if label else ""))


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def report() -> dict:
    drives = {}
    for letter in "CDEFGH":
        p = f"{letter}:\\"
        if os.path.exists(p):
            try:
                total, used, free = shutil.disk_usage(p)
                drives[letter] = {
                    "free_gb":  round(free  / 1e9, 1),
                    "used_gb":  round(used  / 1e9, 1),
                    "total_gb": round(total / 1e9, 1),
                    "pct_used": round(100 * used / total, 1) if total else 0,
                }
            except Exception:
                pass
    cfg = _config()
    paths = {k: cfg.get(k, _DEFAULTS.get(k, "")) for k in _DEFAULTS}
    warnings = []
    for letter, info in drives.items():
        if info["free_gb"] < _SPACE_MINIMUMS["warn_gb"]:
            warnings.append(f"{letter}: only {info['free_gb']} GB free")
    if "C" in drives and drives["C"]["free_gb"] < _SPACE_MINIMUMS["system_min_gb"]:
        warnings.append("C: has %.1f GB free; Blackwing targets 50 GB system headroom"
                        % drives["C"]["free_gb"])
    return {"drives": drives, "paths": paths, "warnings": warnings}


def print_report() -> None:
    r = report()
    print("=== Blackwing Storage Report ===")
    for letter, info in r["drives"].items():
        marker = " [!]" if info["free_gb"] < _SPACE_MINIMUMS["warn_gb"] else ""
        print(f"  {letter}:  {info['free_gb']:6.1f} GB free / "
              f"{info['total_gb']:6.1f} GB total  ({info['pct_used']}% used){marker}")
    print()
    print("Configured paths:")
    for k, v in r["paths"].items():
        exists = "ok" if os.path.isdir(v) else "MISSING"
        print(f"  {k:<24} {v}  [{exists}]")
    if r["warnings"]:
        print()
        print("WARNINGS:")
        for w in r["warnings"]:
            print(" ", w)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _cli():
    # Windows consoles are often cp1252; never crash on an unencodable glyph
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "report":
        print_report()
    elif cmd == "check":
        r = report()
        if r["warnings"]:
            print("STORAGE WARNINGS:")
            for w in r["warnings"]:
                print(" ", w)
            sys.exit(1)
        else:
            print("Storage OK — all drives above minimum thresholds.")
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    _cli()
