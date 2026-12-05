"""Compatibility facade over Blackwing's verified content-addressed cache.

The older helper only hashed a file's first/last 64 KiB and cached output
without checking that cached bytes were intact. This facade now reuses the
shared ``map_build_cache`` identity rules, fingerprints build options, and
checks cached output SHA-256 before reuse. It remains an offline build helper;
it does not register or load assets in any game runtime.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from typing import Callable, Mapping

try:
    import map_build_cache as _shared_cache
except ImportError:  # Package-style import from tools.bw_build_cache.
    from . import map_build_cache as _shared_cache

CACHE_ROOT = r"E:\zm_bo7_custom_ff\_build_cache"
_STAGE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_CACHE_META_SCHEMA = "blackwing.incremental_cache_entry/2"


def _source_identity(file_path: str | os.PathLike, *, full_hash: bool = False) -> dict:
    """Use the shared cache's full-or-mtime-guarded sampled file identity."""
    return _shared_cache.file_identity(os.fspath(file_path), full_hash=full_hash)


def fast_content_key(file_path: str, stage: str, tool_version: str = "1.0",
                     options: Mapping | None = None, *, full_hash: bool = False) -> str:
    """Return a deterministic key covering source, stage, version, and options.

    Large inputs use the shared cache's documented size + mtime + edge-hash
    identity by default. Set ``full_hash=True`` when the stronger whole-file
    guarantee is required. Any options that change output must be passed here.
    """
    if not isinstance(stage, str) or not _STAGE_RE.fullmatch(stage):
        raise ValueError("stage must contain only letters, digits, dot, underscore, or dash (max 64).")
    if not isinstance(tool_version, str) or not tool_version.strip():
        raise ValueError("tool_version must be a non-empty string.")
    if options is not None and not isinstance(options, Mapping):
        raise TypeError("options must be a JSON-compatible mapping.")
    payload = {
        "schema": "blackwing.incremental_cache_key/2",
        "stage": stage,
        "tool_version": tool_version,
        "source": _source_identity(file_path, full_hash=full_hash),
        "options": dict(options or {}),
    }
    return hashlib.sha256(_shared_cache.canonical_json(payload)).hexdigest()[:32]


def _sha256(path: Path) -> str:
    return _shared_cache.sha256_file(str(path), full=True)


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp",
                                          dir=str(destination.parent))
    os.close(fd)
    try:
        shutil.copy2(source, temporary_name)
        os.replace(temporary_name, destination)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


def _read_valid_cache(cache_file: Path, metadata_file: Path, key: str) -> bool:
    if not cache_file.is_file() or not metadata_file.is_file():
        return False
    try:
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        return (
            metadata.get("schema") == _CACHE_META_SCHEMA
            and metadata.get("key") == key
            and metadata.get("bytes") == cache_file.stat().st_size
            and metadata.get("sha256") == _sha256(cache_file)
        )
    except (OSError, ValueError, TypeError):
        return False


def _write_metadata(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp",
                                          dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


def run_cached(stage: str, src_path: str, out_path: str, build_fn: Callable,
               tool_version: str = "1.0", *, options: Mapping | None = None,
               cache_root: str | os.PathLike | None = None, full_hash: bool = False) -> dict:
    """Run a build once per stable input fingerprint, validating cached bytes.

    Existing positional arguments remain compatible. Callers must include any
    output-affecting switches in ``options`` and should include converter code
    hashes in ``tool_version``. ``cache_root`` allows portable test/project-local
    caches; by default ``BW_BUILD_CACHE_DIR`` or the legacy E: path is used.
    """
    source = Path(src_path).expanduser().resolve(strict=True)
    output = Path(out_path).expanduser().resolve()
    if source == output:
        raise ValueError("Cache output must not overwrite the source input.")
    if not callable(build_fn):
        raise TypeError("build_fn must be callable.")
    root_value = cache_root or os.environ.get("BW_BUILD_CACHE_DIR") or CACHE_ROOT
    root = Path(root_value).expanduser()
    key = fast_content_key(source, stage, tool_version, options, full_hash=full_hash)
    suffix = output.suffix or ".artifact"
    cache_file = root / f"{stage}_{key}{suffix}"
    metadata_file = root / f"{stage}_{key}.cache.json"
    started = time.perf_counter()

    if _read_valid_cache(cache_file, metadata_file, key):
        _atomic_copy(cache_file, output)
        return {
            "stage": stage, "cache_hit": True,
            "ms": round((time.perf_counter() - started) * 1000, 2),
            "key": key, "output_sha256": _sha256(output),
            "input_hash_mode": _source_identity(source, full_hash=full_hash)["mode"],
        }

    result = build_fn(str(source), str(output))
    if not output.is_file():
        return {
            "stage": stage, "cache_hit": False,
            "ms": round((time.perf_counter() - started) * 1000, 2),
            "key": key, "cacheable": False, "result": result,
            "warning": "Build function did not create an output file; no cache entry was stored.",
        }

    cache_file.parent.mkdir(parents=True, exist_ok=True)
    _atomic_copy(output, cache_file)
    digest = _sha256(cache_file)
    _write_metadata(metadata_file, {
        "schema": _CACHE_META_SCHEMA,
        "key": key,
        "bytes": cache_file.stat().st_size,
        "sha256": digest,
        "stage": stage,
        "tool_version": tool_version,
        "options": dict(options or {}),
    })
    return {
        "stage": stage, "cache_hit": False,
        "ms": round((time.perf_counter() - started) * 1000, 2),
        "key": key, "output_sha256": digest, "cacheable": True,
        "input_hash_mode": _source_identity(source, full_hash=full_hash)["mode"],
        "result": result,
    }
