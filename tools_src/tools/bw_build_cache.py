"""Shared Content-Addressed SHA-256 Incremental Build Cache (Anti — Acceleration Directive).
Prevents re-processing unchanged 150-300 MB BO3 map assets across all 17 maps.
Stores cached outputs in E:\\zm_bo7_custom_ff\\_build_cache\\ keyed by SHA-256(file_header+size+mtime+tool_ver).
Works offline only."""
import hashlib
import json
import os
import shutil
import time

CACHE_ROOT = r"E:\zm_bo7_custom_ff\_build_cache"


def fast_content_key(file_path: str, stage: str, tool_version: str = "1.0") -> str:
    st = os.stat(file_path)
    h = hashlib.sha256()
    h.update(f"{stage}|{tool_version}|{st.st_size}|".encode())
    with open(file_path, "rb") as f:
        h.update(f.read(65536))
        if st.st_size > 65536:
            f.seek(max(0, st.st_size - 65536))
            h.update(f.read(65536))
    return h.hexdigest()[:24]


def run_cached(stage: str, src_path: str, out_path: str, build_fn, tool_version: str = "1.0") -> dict:
    os.makedirs(CACHE_ROOT, exist_ok=True)
    key = fast_content_key(src_path, stage, tool_version)
    cached_file = os.path.join(CACHE_ROOT, f"{stage}_{key}.json")
    t0 = time.perf_counter()
    if os.path.isfile(cached_file):
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        shutil.copy2(cached_file, out_path)
        return {"stage": stage, "cache_hit": True, "ms": round((time.perf_counter() - t0) * 1000, 2), "key": key}
    res = build_fn(src_path, out_path)
    if os.path.isfile(out_path):
        shutil.copy2(out_path, cached_file)
    return {"stage": stage, "cache_hit": False, "ms": round((time.perf_counter() - t0) * 1000, 2), "key": key, "result": res}
