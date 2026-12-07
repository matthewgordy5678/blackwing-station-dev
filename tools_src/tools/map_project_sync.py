"""Portable Map Maker project packages and short-lived, private-LAN transfer.

Offline Save/Open remains the primary workflow. This adds a bounded .bwproject package for
USB/Drive handoff and an opt-in home-network transfer using own_map_share's LAN controls.
It is not public Internet hosting, cloud collaboration, remote building, or BO7 loading.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import math
import os
import re
import time
import zipfile
from pathlib import Path

import own_map_share as lan

FORMAT = "blackwing_map_project_package/1"
PROJECT_FORMAT = "blackwing_map_maker"
MAX_PROJECT_BYTES = 16 << 20
MAX_PACKAGE_BYTES = 20 << 20
MAX_NODES = 500_000
MAX_DEPTH = 40
MAX_STRING = 1 << 20
MAP_RE = re.compile(r"[a-z][a-z0-9_]{1,47}")
ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/(?:home|Users|mnt|media|Volumes)/)")
PATH_KEY = re.compile(r"(?:path|file|folder|directory|root|base_plan)$", re.I)
SECRET_KEY = re.compile(r"(?:password|passwd|credential|oauth|access_token|refresh_token|api_key|private_key|secret)", re.I)
MAX_ARCHIVE_ENTRIES = 2


class ProjectPackageError(ValueError):
    """The project package is invalid, unsafe, or not portable."""


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _walk_and_sanitize(value, path="$", depth=0, budget=None, stripped=None):
    if budget is None:
        budget = [0]
    if stripped is None:
        stripped = []
    budget[0] += 1
    if budget[0] > MAX_NODES or depth > MAX_DEPTH:
        raise ProjectPackageError("The map project is too large or nested too deeply to share safely.")
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if not isinstance(key, str) or len(key) > 128:
                raise ProjectPackageError("The map project contains an invalid field name.")
            if SECRET_KEY.search(key):
                raise ProjectPackageError("The map project contains a credential-like field (%s). Remove it before sharing." % key[:60])
            child_path = path + "." + key
            if isinstance(item, str) and ABS_PATH.match(item.strip()):
                if PATH_KEY.search(key):
                    out[key] = None
                    stripped.append(child_path)
                    continue
                raise ProjectPackageError("A local file path appears in %s. Remove it or put that dependency in a portable project folder first." % child_path)
            out[key] = _walk_and_sanitize(item, child_path, depth + 1, budget, stripped)
        return out
    if isinstance(value, list):
        if len(value) > 200_000:
            raise ProjectPackageError("A map project list is too large to share safely.")
        return [_walk_and_sanitize(item, "%s[%d]" % (path, index), depth + 1, budget, stripped) for index, item in enumerate(value)]
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            raise ProjectPackageError("A text field is too large to share safely.")
        if "@" in value and re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", value):
            raise ProjectPackageError("An email address is present in %s. Remove it before sharing." % path)
        return value
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or abs(value) >= 1e12:
            raise ProjectPackageError("A numeric field is not finite or is outside the safe range.")
        return value
    raise ProjectPackageError("The map project contains a value type this package cannot preserve (%s)." % type(value).__name__)


def prepare_project(project):
    """Return a safe portable copy and explicit path-removal notes; never mutate the open project."""
    if not isinstance(project, dict) or project.get("format") != PROJECT_FORMAT or project.get("version") != 1:
        raise ProjectPackageError("This is not a supported Map Maker project (format version 1).")
    map_id = project.get("map")
    title = project.get("title")
    if not isinstance(map_id, str) or not MAP_RE.fullmatch(map_id):
        raise ProjectPackageError("The map id must use lowercase letters, numbers, and underscores.")
    if not isinstance(title, str) or not title.strip() or len(title) > 120:
        raise ProjectPackageError("The map needs a title of 1 to 120 characters.")
    if not isinstance(project.get("rooms", []), list):
        raise ProjectPackageError("The map's room list is damaged.")
    stripped = []
    clean = _walk_and_sanitize(copy.deepcopy(project), stripped=stripped)
    raw = _canonical(clean)
    if len(raw) > MAX_PROJECT_BYTES:
        raise ProjectPackageError("The project is larger than the 16 MB sharing limit.")
    return clean, sorted(set(stripped))


def build_package(project) -> tuple[bytes, dict]:
    clean, stripped = prepare_project(project)
    project_raw = _canonical(clean)
    manifest = {
        "format": FORMAT,
        "map": clean["map"],
        "title": clean["title"],
        "project_sha256": _sha(project_raw),
        "project_bytes": len(project_raw),
        "stripped_local_path_fields": stripped,
        "external_assets_included": False,
        "notice": "Project data only. Referenced game assets and external source files are not bundled.",
    }
    manifest_raw = _canonical(manifest)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr("manifest.json", manifest_raw)
        archive.writestr("project.json", project_raw)
    package = out.getvalue()
    if len(package) > MAX_PACKAGE_BYTES:
        raise ProjectPackageError("The finished map package is larger than the 20 MB transfer limit.")
    return package, manifest


def _read_source(source) -> bytes:
    if isinstance(source, bytes):
        raw = source
    else:
        try:
            raw = Path(source).read_bytes()
        except OSError as exc:
            raise ProjectPackageError("Could not read that project package (%s)." % (exc.strerror or "file error")) from None
    if len(raw) > MAX_PACKAGE_BYTES:
        raise ProjectPackageError("That project package is larger than the 20 MB limit.")
    return raw


def inspect_package(source) -> dict:
    raw = _read_source(source)
    found = {}
    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
            infos = archive.infolist()
            if len(infos) != MAX_ARCHIVE_ENTRIES:
                raise ProjectPackageError("A Map Maker package must contain exactly two files.")
            total = 0
            for info in infos:
                name = info.filename
                mode = (info.external_attr >> 16) & 0o170000
                if name not in ("manifest.json", "project.json") or name in found or info.is_dir() or mode not in (0, 0o100000):
                    raise ProjectPackageError("The package contains an unexpected or unsafe file entry.")
                if info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ProjectPackageError("The package uses an unsupported or encrypted ZIP entry.")
                cap = MAX_PROJECT_BYTES if name == "project.json" else 64 << 10
                if info.file_size < 0 or info.file_size > cap:
                    raise ProjectPackageError("A package file is larger than its allowed limit.")
                total += info.file_size
                if total > MAX_PROJECT_BYTES + (64 << 10):
                    raise ProjectPackageError("The expanded package exceeds its size limit.")
                with archive.open(info) as stream:
                    data = stream.read(cap + 1)
                    if len(data) != info.file_size or len(data) > cap or stream.read(1):
                        raise ProjectPackageError("A package file is damaged or exceeds its size limit.")
                found[name] = data
    except ProjectPackageError:
        raise
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        raise ProjectPackageError("This is not a readable Map Maker package (%s)." % type(exc).__name__) from None
    if set(found) != {"manifest.json", "project.json"}:
        raise ProjectPackageError("The package is incomplete.")
    try:
        manifest = json.loads(found["manifest.json"].decode("utf-8"))
        project = json.loads(found["project.json"].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProjectPackageError("The package contains invalid UTF-8 or JSON.") from None
    if not isinstance(manifest, dict) or set(manifest) != {
        "format", "map", "title", "project_sha256", "project_bytes", "stripped_local_path_fields",
        "external_assets_included", "notice"
    }:
        raise ProjectPackageError("The package manifest has unknown or missing fields.")
    if manifest["format"] != FORMAT or manifest["project_sha256"] != _sha(found["project.json"]):
        raise ProjectPackageError("The package checksum or format does not match.")
    if manifest["project_bytes"] != len(found["project.json"]):
        raise ProjectPackageError("The package byte count does not match.")
    clean, stripped = prepare_project(project)
    if clean != project or manifest["map"] != project["map"] or manifest["title"] != project["title"]:
        raise ProjectPackageError("The project and manifest do not describe the same unchanged map.")
    if manifest["external_assets_included"] is not False or not isinstance(manifest["stripped_local_path_fields"], list):
        raise ProjectPackageError("The package portability declaration is invalid.")
    if sorted(set(manifest["stripped_local_path_fields"])) != manifest["stripped_local_path_fields"]:
        raise ProjectPackageError("The package path-removal list is invalid.")
    return {"project": project, "manifest": manifest, "sha256": _sha(raw), "size": len(raw)}


def export_package(project, destination) -> dict:
    package, manifest = build_package(project)
    target = Path(destination)
    if target.suffix.lower() != ".bwproject":
        raise ProjectPackageError("Choose a .bwproject file name.")
    try:
        import storage_manager as _sm
        _sm.require_space(target.parent, _sm._SPACE_MINIMUMS["conversion_gb"], "map project export")
    except ImportError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    try:
        tmp.write_bytes(package)
        inspect_package(tmp)
        os.replace(tmp, target)
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise ProjectPackageError("Could not write the package (%s)." % (exc.strerror or "file error")) from None
    return {"path": str(target), "sha256": _sha(package), "size": len(package), "manifest": manifest}


def save_received(project, destination, overwrite=False) -> dict:
    """Save a received project as JSON; default is a new unique file, never an overwrite."""
    clean, stripped = prepare_project(project)
    target = Path(destination)
    if target.suffix.lower() != ".json":
        raise ProjectPackageError("A Map Maker project must be saved as a .json file.")
    try:
        import storage_manager as _sm
        _sm.require_space(target.parent, _sm._SPACE_MINIMUMS["conversion_gb"], "map project save")
    except ImportError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not overwrite:
        raise ProjectPackageError("That project file already exists. Choose another name; the existing project was not changed.")
    backup = None
    if target.exists():
        backup = target.with_name(target.stem + ".before_import_" + time.strftime("%Y%m%d_%H%M%S") + target.suffix)
        if backup.exists():
            raise ProjectPackageError("The automatic backup name already exists. Pick another project name.")
        backup.write_bytes(target.read_bytes())
    raw = _canonical(clean)
    tmp = target.with_name(target.name + ".tmp")
    try:
        tmp.write_bytes(raw)
        json.loads(tmp.read_text(encoding="utf-8"))
        os.replace(tmp, target)
    except (OSError, json.JSONDecodeError) as exc:
        tmp.unlink(missing_ok=True)
        raise ProjectPackageError("Could not save the received project (%s)." % (getattr(exc, "strerror", None) or type(exc).__name__)) from None
    return {"path": str(target), "backup": str(backup) if backup else None, "stripped_local_path_fields": stripped}


def host_project(project, address=None, port=0, seconds=lan.HOST_SECONDS):
    package, manifest = build_package(project)
    session = lan.HostSession.from_files(
        {"/project.bwproject": (package, "application/octet-stream")},
        manifest["map"], manifest["title"], address=address, port=port, seconds=seconds)
    return session


def join_project(address, access_code, timeout=10) -> dict:
    package = lan.fetch_shared_file(address, access_code, "/project.bwproject", MAX_PACKAGE_BYTES, timeout)
    return inspect_package(package)
