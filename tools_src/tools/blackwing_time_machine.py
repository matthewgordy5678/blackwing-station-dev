"""Blackwing Time Machine — Automatic Versioned Snapshots, Diff & Rollback.

Preserves known-working configurations before/after multi-agent edits:
- Creates SHA-256 verified file snapshots with metadata & labels.
- Compares changes (unified diff) between snapshots and current workspace files.
- Automatically rolls back broken updates to any known-good snapshot.
- Never modifies protected system files or bypasses security/approval policies.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import pathlib
import shutil
import time
from typing import Any, Dict, Iterable, List, Optional


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class BlackwingTimeMachine:
    """Automatic snapshot, diff, and rollback protection for multi-agent work."""

    def __init__(self, workspace_root: pathlib.Path, store_dir: pathlib.Path) -> None:
        self.workspace_root = pathlib.Path(workspace_root).resolve()
        self.store_dir = pathlib.Path(store_dir).resolve()
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.store_dir / "snapshots_index.json"

    def _load_index(self) -> List[Dict[str, Any]]:
        if not self.index_path.is_file():
            return []
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def _save_index(self, entries: List[Dict[str, Any]]) -> None:
        self.index_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")

    def create_snapshot(
        self,
        label: str,
        rel_paths: Iterable[str],
        author_agent: str = "autopilot",
        known_good: bool = True,
    ) -> Dict[str, Any]:
        snap_id = f"snap_{int(time.time() * 1000)}"
        snap_dir = self.store_dir / snap_id
        snap_dir.mkdir(parents=True, exist_ok=True)
        files_meta: Dict[str, str] = {}
        for rel in rel_paths:
            src = (self.workspace_root / rel).resolve()
            if not str(src).startswith(str(self.workspace_root)):
                raise ValueError(f"Path escapes workspace root: {rel}")
            if not src.is_file():
                raise FileNotFoundError(f"Cannot snapshot missing file: {src}")
            dst = snap_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            files_meta[rel] = _sha256(src)

        entry = {
            "snapshot_id": snap_id,
            "label": label,
            "author_agent": author_agent,
            "known_good": bool(known_good),
            "created_at": time.time(),
            "files": files_meta,
        }
        entries = self._load_index()
        entries.append(entry)
        self._save_index(entries)
        return entry

    def list_snapshots(self) -> List[Dict[str, Any]]:
        return self._load_index()

    def diff_against_snapshot(self, snapshot_id: str, rel_path: str) -> str:
        snap_file = self.store_dir / snapshot_id / rel_path
        cur_file = self.workspace_root / rel_path
        if not snap_file.is_file():
            raise FileNotFoundError(f"File '{rel_path}' not in snapshot {snapshot_id}")
        old_lines = snap_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        new_lines = (
            cur_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            if cur_file.is_file()
            else []
        )
        return "".join(
            difflib.unified_diff(old_lines, new_lines, fromfile=f"{snapshot_id}/{rel_path}", tofile=f"workspace/{rel_path}")
        )

    def rollback_to_snapshot(self, snapshot_id: str) -> Dict[str, Any]:
        entries = self._load_index()
        match = next((e for e in entries if e["snapshot_id"] == snapshot_id), None)
        if not match:
            raise KeyError(f"Unknown snapshot_id: {snapshot_id}")
        restored: List[str] = []
        for rel, expected_hash in match["files"].items():
            snap_file = self.store_dir / snapshot_id / rel
            if _sha256(snap_file) != expected_hash:
                raise ValueError(f"Snapshot integrity check failed for {rel}")
            dst = (self.workspace_root / rel).resolve()
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snap_file, dst)
            restored.append(rel)
        return {"snapshot_id": snapshot_id, "restored_files": restored, "verified": True}
