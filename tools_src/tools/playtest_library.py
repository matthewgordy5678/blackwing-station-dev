"""Blackwing Playtest Library — standalone map selection and project management for Plan C (Godot 4).

Provides a project-owned standalone map library that never touches BO7. Used by the Playtest Center
and Data Center for offline standalone playtesting of Blackwing-original maps.

Functions:
  discover_standalone_maps()   - scan for standalone Godot projects on disk
  select_standalone_map()      - pick a map by key/name
  get_standalone_metadata()    - read map metadata (name, game, version, session, date)
  launch_standalone_config()   - build a Godot launch configuration
  validate_standalone_project() - verify a project has required files
  list_standalone_sessions()   - enumerate past standalone playtest sessions
  record_standalone_session()  - save a session record for historical comparison
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

# Default roots — overridable via environment
STANDALONE_ROOT = Path(
    os.environ.get(
        "BW_STANDALONE_ROOT",
        "G:/My Drive/Blackwing/standalone_godot",
    )
)
# Additional staging locations scanned automatically; G: stays canonical, local staging is where
# new projects usually appear first. Override the full list with BW_STANDALONE_ROOTS (os.pathsep).
EXTRA_STANDALONE_ROOTS = (Path("D:/zm_bo7_staging/standalone_godot"),)
SESSIONS_ROOT = Path(
    os.environ.get(
        "BW_STANDALONE_SESSIONS",
        "G:/My Drive/Blackwing/PLAYTEST_DATA/standalone_sessions",
    )
)

REQUIRED_GODOT_FILES = ("project.godot", "scenes/main.tscn")
MANDATORY_SCRIPTS = ("scripts/player_controller.gd", "scripts/zombie_ai.gd", "scripts/zombies_round_manager.gd")
DEFAULT_MAIN_SCENE = "scenes/main.tscn"
# Godot 4 binaries Blackwing already ships/uses, checked after BW_GODOT_EXE and PATH.
KNOWN_GODOT_EXES = (
    "D:/zm_bo7_staging/tools/godot4/Godot_v4.3-stable_win64.exe",
    "D:/zm_bo7_staging/portable_blackwing_game/engine/Godot_v4.3-stable_win64.exe",
    str(Path.home() / "Desktop" / "godot" / "Godot_v4.7.2-stable_win64.exe"),
)
# Errors Godot's headless dummy renderer prints for every mesh (it stores no GPU meshes). They are not
# project defects; everything else is reported.
HEADLESS_ONLY_ERRORS = ("mesh_get_surface_count", "were leaked at exit", "ObjectDB instances leaked",
                        "servers/rendering/dummy")


def main_scene(project_dir) -> str:
    """The project's run/main_scene as a project-relative path (default scenes/main.tscn)."""
    try:
        text = (Path(project_dir) / "project.godot").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return DEFAULT_MAIN_SCENE
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("run/main_scene="):
            value = line.split("=", 1)[1].strip().strip('"')
            if value.startswith("res://"):
                value = value[len("res://"):]
            return value or DEFAULT_MAIN_SCENE
    return DEFAULT_MAIN_SCENE


def project_role(project_dir) -> str:
    """'selector' for a map-picker hub (map_metadata role, or a *selector* main scene), else 'map'."""
    p = Path(project_dir)
    try:
        meta = json.loads((p / "map_metadata.json").read_text(encoding="utf-8"))
        if isinstance(meta, dict) and meta.get("role") in ("selector", "hub", "map"):
            return "map" if meta["role"] == "map" else "selector"
    except (OSError, ValueError):
        pass
    return "selector" if "selector" in Path(main_scene(p)).stem.lower() else "map"


def _required_files(project_dir) -> list:
    return ["project.godot", main_scene(project_dir)]


def _missing_scripts(project_dir) -> list:
    p = Path(project_dir)
    if project_role(p) == "selector":
        return []      # a selector loads maps; it has no player/zombie/round scripts of its own
    return [s for s in MANDATORY_SCRIPTS if not (p / s).is_file()]


def find_godot(explicit: str | None = None) -> str | None:
    """A real Godot 4 executable: explicit path, BW_GODOT_EXE, PATH, then Blackwing's known copies."""
    for cand in (explicit, os.environ.get("BW_GODOT_EXE")):
        if cand and (Path(cand).is_file() or shutil.which(cand)):
            return str(Path(cand)) if Path(cand).is_file() else shutil.which(cand)
    for name in ("godot", "godot4", "Godot_v4.3-stable_win64.exe"):
        hit = shutil.which(name)
        if hit:
            return hit
    for cand in KNOWN_GODOT_EXES:
        if Path(cand).is_file():
            return cand
    return None


def _console_variant(exe: str) -> str:
    """Godot's *_console.exe prints to stdout; use it for smoke tests when it sits next to the GUI exe."""
    p = Path(exe)
    if p.suffix.lower() == ".exe" and not p.stem.endswith("_console"):
        c = p.with_name(p.stem + "_console.exe")
        if c.is_file():
            return str(c)
    return exe


def exported_exe(project_dir) -> str | None:
    """A Godot Windows export of this project that runs on its own (no Godot install needed), or None.

    Accepted: the export_path .exe named in export_presets.cfg (or <folder>.exe) that exists and either embeds its
    pack (binary_format/embed_pck=true) or has its .pck beside it."""
    p = Path(project_dir)
    names, embed = [], False
    try:
        cfg = (p / "export_presets.cfg").read_text(encoding="utf-8", errors="replace")
        names += [m for m in re.findall(r'^export_path="([^"]+\.exe)"', cfg, re.M)]
        embed = bool(re.search(r"^binary_format/embed_pck=true", cfg, re.M))
    except OSError:
        pass
    names.append(p.name + ".exe")
    for n in names:
        exe = (p / n) if not Path(n).is_absolute() else Path(n)
        if exe.is_file() and exe.stat().st_size > 1_000_000 and (embed or exe.with_suffix(".pck").is_file()):
            return str(exe)
    return None


def play_command(path: str, godot_exe: str | None = None) -> dict:
    """Command that opens a standalone map in a normal game WINDOW for the player. Builds it, never runs it.

    Prefers the project's own exported Windows EXE (runs without a Godot install); otherwise Godot --path."""
    p = Path(path)
    if not (p / "project.godot").is_file():
        return {"ok": False, "error": "no project.godot in %s" % path}
    own = exported_exe(p)
    if own:
        return {"ok": True, "command": [own], "cwd": str(p), "godot": None, "exported_exe": own,
                "is_bo7_native": False}
    exe = find_godot(godot_exe)
    if not exe:
        return {"ok": False, "error": "Godot 4 was not found. Set BW_GODOT_EXE or install Godot 4.3. Looked in: "
                + "; ".join(KNOWN_GODOT_EXES)}
    return {"ok": True, "command": [exe, "--path", str(p)], "cwd": str(p), "godot": exe, "is_bo7_native": False}


def classify_godot_log(text: str) -> dict:
    lines = text.splitlines()
    script = [l for l in lines if "SCRIPT ERROR" in l or "Parse Error" in l]
    errors = []
    for i, l in enumerate(lines):
        if l.startswith("ERROR"):
            ctx = l + " " + (lines[i + 1] if i + 1 < len(lines) else "")
            if not any(tok in ctx for tok in HEADLESS_ONLY_ERRORS):
                errors.append(l[:220])
    return {"script_errors": script[:20], "engine_errors": errors[:20]}


def smoke_test_project(path: str, godot_exe: str | None = None, frames: int = 600, timeout: int = 240,
                       runner=None) -> dict:
    """Run the project headless for `frames` frames, independent of BO7, and classify the log.

    ok = exit code 0, no script/parse errors. Other engine errors are returned as warnings."""
    import subprocess
    exe = find_godot(godot_exe)
    if not exe:
        return {"ok": False, "error": "Godot 4 not found", "independent_of_bo7": True}
    exe = _console_variant(exe)
    cmd = [exe, "--headless", "--path", str(path), "--quit-after", str(int(frames))]
    run = runner or subprocess.run
    try:
        r = run(cmd, capture_output=True, text=True, timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "did not exit within %ds" % timeout, "command": cmd, "independent_of_bo7": True}
    except OSError as exc:
        return {"ok": False, "error": str(exc), "command": cmd, "independent_of_bo7": True}
    log = (r.stdout or "") + (r.stderr or "")
    cls = classify_godot_log(log)
    ok = r.returncode == 0 and not cls["script_errors"]
    return {"ok": ok, "returncode": r.returncode, "frames": frames, "godot": exe, "command": cmd,
            "script_errors": cls["script_errors"], "warnings": cls["engine_errors"],
            "independent_of_bo7": True, "evidence_level": "headless smoke (no renderer, no player input)"}


def coop_capability(project_dir) -> str:
    """What the project's own scripts offer for co-op. Presence of code is not a tested session."""
    p = Path(project_dir)
    try:
        for f in p.rglob("*.gd"):
            t = f.read_text(encoding="utf-8", errors="replace")
            if "ENetMultiplayerPeer" in t or "WebSocketMultiplayerPeer" in t:
                return "lan_code_present"
    except OSError:
        pass
    return "offline_only"


def _sha256_file(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def standalone_roots() -> list[Path]:
    """All directories to scan for standalone projects, primary first, de-duplicated."""
    env = os.environ.get("BW_STANDALONE_ROOTS")
    if env:
        raw = env.split(os.pathsep)
    else:
        raw = [str(STANDALONE_ROOT)] + [str(p) for p in EXTRA_STANDALONE_ROOTS]
    out, seen = [], set()
    for item in raw:
        item = item.strip()
        if not item:
            continue
        norm = os.path.normcase(os.path.abspath(item))
        if norm not in seen:
            seen.add(norm)
            out.append(Path(item))
    return out


def _scan_standalone_root(scan_root: Path) -> list[dict]:
    if not scan_root.is_dir():
        return []
    maps = []
    for project_dir in sorted(scan_root.iterdir()):
        if not project_dir.is_dir():
            continue
        godot_file = project_dir / "project.godot"
        if not godot_file.is_file():
            continue  # not a Godot project

        key = project_dir.name.lower().replace(" ", "_").replace("-", "_")
        meta_file = project_dir / "map_metadata.json"
        metadata = {}
        if meta_file.is_file():
            try:
                metadata = json.loads(meta_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                metadata = {}

        missing = [f for f in _required_files(project_dir) if not (project_dir / f).is_file()]
        missing_scripts = _missing_scripts(project_dir)

        try:
            size = sum(f.stat().st_size for f in project_dir.rglob("*") if f.is_file())
        except OSError:
            size = 0
        try:
            mtime = project_dir.stat().st_mtime
        except OSError:
            mtime = 0

        maps.append(
            {
                "key": key,
                "name": metadata.get("name", project_dir.name),
                "path": str(project_dir),
                "root": str(scan_root),
                "game": metadata.get("game", "standalone"),
                "version": metadata.get("version", "1.0"),
                "has_godot_project": True,
                "required_files_present": len(missing) == 0,
                "missing_files": missing,
                "missing_scripts": missing_scripts,
                "main_scene": main_scene(project_dir),
                "exported_exe": exported_exe(project_dir),
                "role": project_role(project_dir),
                "coop": coop_capability(project_dir),
                "size_bytes": size,
                "last_modified": mtime,
                "is_bo7_native": False,
            }
        )
    return maps


def discover_standalone_maps(root: str | None = None) -> list[dict]:
    """Scan every standalone root for Godot projects.

    With an explicit root, scans only that directory (legacy behaviour). Otherwise scans
    standalone_roots() and de-duplicates by map key, keeping the newest copy (local staging wins
    over an older Drive mirror).

    Returns a list of map dicts with: key, name, path, root, game, version, has_godot_project,
    required_files_present, missing_files, size_bytes, last_modified.
    Never touches BO7 or kronos/mods.
    """
    roots = [Path(root)] if root else standalone_roots()
    by_key: dict[str, dict] = {}
    for scan_root in roots:
        for m in _scan_standalone_root(scan_root):
            prev = by_key.get(m["key"])
            if prev is None or m["last_modified"] > prev["last_modified"]:
                by_key[m["key"]] = m
    return [by_key[k] for k in sorted(by_key)]


def select_standalone_map(key: str, root: str | None = None) -> dict | None:
    """Return the map dict for the given key, or None if not found."""
    for m in discover_standalone_maps(root):
        if m["key"] == key.lower():
            return m
    return None


def get_standalone_metadata(map_key: str, root: str | None = None) -> dict | None:
    """Read map_metadata.json for a standalone map, or return a minimal default."""
    m = select_standalone_map(map_key, root)
    if not m:
        return None
    p = Path(m["path"]) / "map_metadata.json"
    if p.is_file():
        try:
            meta = json.loads(p.read_text(encoding="utf-8"))
            meta.setdefault("is_bo7_native", False)
            meta.setdefault("source", "standalone_godot")
            return meta
        except (OSError, ValueError):
            pass
    return {
        "name": m["name"],
        "game": m["game"],
        "version": m["version"],
        "is_bo7_native": False,
        "source": "standalone_godot",
    }


def launch_standalone_config(map_key: str, godot_exe: str | None = None, root: str | None = None) -> dict:
    """Build a Godot launch configuration for a standalone map.

    Returns a dict suitable for passing to subprocess.Popen, or an error dict.
    Does not launch anything — just prepares the command.
    """
    m = select_standalone_map(map_key, root)
    if not m:
        return {"ok": False, "error": f"standalone map not found: {map_key}"}
    if not m["required_files_present"]:
        return {
            "ok": False,
            "error": f"missing required files: {', '.join(m['missing_files'])}",
            "map": m,
        }

    godot = godot_exe or os.environ.get("BW_GODOT_EXE", "godot")
    cmd = [godot, "--path", m["path"], "--headless"]

    return {
        "ok": True,
        "map_key": map_key,
        "map_name": m["name"],
        "command": cmd,
        "cwd": m["path"],
        "is_bo7_native": False,
    }


def launch_standalone_project(path: str, godot_exe: str | None = None) -> dict:
    """Launch a specific standalone Godot project directory (headless).

    Does not launch anything by itself - prepares the command. Used by the Playtest Center
    selection menu for validated standalone maps. Never touches BO7.
    """
    p = Path(path)
    if not p.is_dir():
        return {"ok": False, "error": "not a directory: %s" % path}
    if not (p / "project.godot").is_file():
        return {"ok": False, "error": "no project.godot in %s" % path}

    godot = godot_exe or os.environ.get("BW_GODOT_EXE", "godot")
    cmd = [godot, "--path", str(p), "--headless"]
    return {
        "ok": True,
        "map_key": p.name.lower().replace(" ", "_"),
        "map_name": p.name,
        "command": cmd,
        "cwd": str(p),
        "is_bo7_native": False,
    }


def validate_standalone_project(path: str) -> dict:
    """Validate that a directory is a complete standalone Godot project.

    Returns a dict with: valid, missing_files, missing_scripts, details.
    """
    p = Path(path)
    if not p.is_dir():
        return {"valid": False, "error": "not a directory"}

    missing = [f for f in _required_files(p) if not (p / f).is_file()]
    missing_scripts = _missing_scripts(p)
    has_godot = (p / "project.godot").is_file()

    return {
        "valid": len(missing) == 0 and len(missing_scripts) == 0 and has_godot,
        "has_godot_project": has_godot,
        "missing_files": missing,
        "missing_scripts": missing_scripts,
        "main_scene": main_scene(p),
        "role": project_role(p),
        "path": str(p),
        "is_bo7_native": False,
    }


def list_standalone_sessions(history_root: str | None = None) -> list[dict]:
    """Enumerate past standalone playtest sessions.

    Reads session records from history_root (defaults to
    G:/My Drive/Blackwing/PLAYTEST_DATA/standalone_sessions).
    """
    root = Path(history_root or SESSIONS_ROOT)
    if not root.is_dir():
        return []

    sessions = []
    for f in sorted(root.glob("*.json")):
        if not f.is_file():
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            sessions.append(data)
        except (OSError, ValueError):
            sessions.append({"file": f.name, "error": "unreadable"})
    sessions.sort(key=lambda s: s.get("timestamp", 0), reverse=True)
    return sessions


def record_standalone_session(
    map_key: str,
    map_name: str,
    result: dict,
    history_root: str | None = None,
) -> dict:
    """Save a standalone playtest session record for historical comparison.

    Returns the written record dict with session_id and path.
    Never touches BO7 or kronos/mods.
    """
    root = Path(history_root or SESSIONS_ROOT)
    root.mkdir(parents=True, exist_ok=True)

    session_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    record = {
        "session_id": session_id,
        "timestamp": time.time(),
        "map_key": map_key,
        "map_name": map_name,
        "is_bo7_native": False,
        "platform": "standalone_godot",
        "result": result,
    }

    out_path = root / (session_id + ".json")
    out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"session_id": session_id, "path": str(out_path), "record": record}


def compare_standalone_sessions(
    map_key: str, history_root: str | None = None, limit: int = 10
) -> dict:
    """Compare recent standalone sessions for the same map.

    Returns a dict with: map_key, session_count, results, trend.
    Used for regression verification after repairs (Data Center feature 20).
    """
    sessions = list_standalone_sessions(history_root)
    relevant = [s for s in sessions if s.get("map_key") == map_key]
    relevant = relevant[:limit]

    results = []
    for s in relevant:
        r = s.get("result", {})
        results.append(
            {
                "session_id": s.get("session_id"),
                "timestamp": s.get("timestamp"),
                "ok": r.get("ok", False),
                "completed": r.get("completed", False),
                "returncode": r.get("returncode"),
                "elapsed": r.get("elapsed"),
            }
        )

    # Simple trend: last 3 sessions
    recent = [r for r in results if r["ok"] is not None][-3:]
    trend = None
    if len(recent) >= 2:
        trend = "improving" if recent[-1]["ok"] and not recent[0]["ok"] else "stable"

    return {
        "map_key": map_key,
        "session_count": len(relevant),
        "results": results,
        "trend": trend,
        "is_bo7_native": False,
    }


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Blackwing Playtest Library — standalone map selection")
    ap.add_argument("--list", action="store_true", help="list all standalone maps")
    ap.add_argument("--info", metavar="KEY", help="show metadata for a map")
    ap.add_argument("--config", metavar="KEY", help="show launch config for a map")
    ap.add_argument("--sessions", metavar="KEY", help="list recent sessions for a map")
    a = ap.parse_args()

    if a.list:
        for m in discover_standalone_maps():
            print(
                f"{m['key']}: {m['name']} ({m['game']} v{m['version']}) "
                f"valid={m['required_files_present']} size={m['size_bytes']}"
            )
    elif a.info:
        m = select_standalone_map(a.info)
        print(json.dumps(m if m else {"error": "not found"}, indent=2))
    elif a.config:
        print(json.dumps(launch_standalone_config(a.config), indent=2))
    elif a.sessions:
        print(json.dumps(compare_standalone_sessions(a.sessions), indent=2))
    else:
        ap.print_help()
