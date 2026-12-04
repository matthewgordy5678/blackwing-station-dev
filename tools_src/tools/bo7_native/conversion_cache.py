"""SHA-256 Content-Addressed Asset Conversion Cache for the Blackwing Native Pipeline.

Avoids re-compiling unchanged models, textures, and world rooms across incremental builds.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

DEFAULT_CACHE_PATH = Path(os.environ.get("BW_CONVERSION_CACHE") or r"D:\zm_bo7_staging\bo7_native_cache\cache_index.json")


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_cache(cache_path: Path = DEFAULT_CACHE_PATH) -> dict:
    if cache_path.is_file():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {"version": 1, "entries": {}}


def save_cache(data: dict, cache_path: Path = DEFAULT_CACHE_PATH) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, cache_path)


def lookup(key: str, input_sha256: str, cache_path: Path = DEFAULT_CACHE_PATH) -> dict | None:
    entry = load_cache(cache_path).get("entries", {}).get(key)
    if isinstance(entry, dict) and entry.get("input_sha256") == input_sha256:
        out_dir = entry.get("out_dir")
        if out_dir and Path(out_dir).is_dir():
            return entry
    return None


def store(key: str, input_sha256: str, out_dir: str | Path, meta: dict | None = None, cache_path: Path = DEFAULT_CACHE_PATH) -> None:
    data = load_cache(cache_path)
    data.setdefault("entries", {})[key] = {
        "input_sha256": input_sha256,
        "out_dir": str(Path(out_dir).resolve()),
        "meta": dict(meta or {}),
    }
    save_cache(data, cache_path)
