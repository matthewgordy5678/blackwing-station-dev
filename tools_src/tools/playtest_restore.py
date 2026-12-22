"""Exact backup / undo / recovery for Playtest Center installs. Offline; never starts anything.

Why this exists: a package's own install.ps1 is not trusted to restore the game. Before an install this module
records the game's state (a journal OUTSIDE the game folder), backs up any original file the package would
replace, and remembers the original mods.json entries. Undo is then script-independent and is VERIFIED against
the recorded state, so "removed" only means removed when the folder really matches again.

Snapshots compare files <= 4 MiB by SHA-256 and larger files by size + mtime (hashing a multi-GB zone on every
button press is not practical); the report says which kind of evidence each file has.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

KEEP_FOLDER = "blackwing_playtest"
SMALL_FILE = 4 * 1024 * 1024
NAME_RE = re.compile(r"^(bw_[a-z0-9_]+|blackwing_[a-z0-9_]+)$")
EXCLUDED_DIRS = {"logs", KEEP_FOLDER}


def history_root(override=None) -> Path:
    base = override or os.environ.get("BW_PLAYTEST_HISTORY")
    if base:
        return Path(base)
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "Blackwing" / "playtest_history"


def _sig(path: Path) -> str:
    st = path.stat()
    if st.st_size <= SMALL_FILE:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest().upper()
    return "size=%d;mtime=%d" % (st.st_size, st.st_mtime_ns)


def read_config(game_root):
    """(parsed dict | None, raw bytes | None). A file that exists but is not a JSON object returns ({}, raw)."""
    p = Path(game_root) / "cod25" / "kronos" / "mods.json"
    if not p.is_file():
        return None, None
    raw = p.read_bytes()
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError):
        return {}, raw
    return (obj if isinstance(obj, dict) else {}), raw


def _config_hash(game_root):
    obj, raw = read_config(game_root)
    if raw is None:
        return None
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest().upper()


def snapshot(game_root) -> dict:
    """Everything an install may touch. Keep-folder files are tracked separately from the rest of kronos\\."""
    root = Path(game_root)
    kronos = root / "cod25" / "kronos"
    snap = {"files": {}, "keep": {}, "mods_json": _config_hash(root), "root_binaries": {}}
    if kronos.is_dir():
        for p in sorted(kronos.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(kronos)
            parts = [x.lower() for x in rel.parts]
            if rel.as_posix().lower() == "mods.json":
                continue
            if parts[0] == KEEP_FOLDER:
                snap["keep"][rel.relative_to(KEEP_FOLDER).as_posix()] = _sig(p)
            elif parts[0] not in EXCLUDED_DIRS:
                snap["files"][rel.as_posix()] = _sig(p)
    cod = root / "cod25"
    if cod.is_dir():
        for pattern in ("*.dll", "*kmod_*.ff"):
            for p in sorted(cod.glob(pattern)):
                snap["root_binaries"][p.name] = _sig(p)
    return snap


def diff_snapshots(before: dict, after: dict) -> dict:
    out = {}
    for key in ("files", "keep", "root_binaries"):
        a, b = before.get(key, {}), after.get(key, {})
        added, removed = sorted(set(b) - set(a)), sorted(set(a) - set(b))
        changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        if added or removed or changed:
            out[key] = {"added": added[:25], "added_count": len(added), "removed": removed[:25],
                        "removed_count": len(removed), "changed": changed[:25], "changed_count": len(changed)}
    if before.get("mods_json") != after.get("mods_json"):
        out["mods_json"] = {"before": before.get("mods_json"), "after": after.get("mods_json")}
    return out


def outside_allowed(before: dict, after: dict, folders, audio) -> list:
    """Files that changed outside what the package declared: mods/<folder>/..., Assets/Audio/<audio>/..."""
    allowed = tuple(["mods/%s/" % f for f in folders] + ["Assets/Audio/%s/" % a for a in audio])
    d = diff_snapshots(before, after)
    bad = []
    a, b = before.get("files", {}), after.get("files", {})
    touched = set(b) - set(a) | set(a) - set(b) | {k for k in set(a) & set(b) if a[k] != b[k]}
    bad += sorted(p for p in touched if not p.startswith(allowed))
    if d.get("root_binaries"):
        bad += ["cod25/" + n for n in (d["root_binaries"]["added"] + d["root_binaries"]["removed"] + d["root_binaries"]["changed"])]
    return bad


class Journal:
    """One install transaction, stored OUTSIDE the game folder so a crash cannot take the record with it.

    state: started -> installed -> (undone | undo_failed). 'started' with no 'installed' after a crash means the
    game folder may be half-written: recover() puts it back from the backup."""

    def __init__(self, game_root, package, history=None):
        self.game = Path(game_root)
        self.id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
        self.dir = history_root(history) / self.id
        self.package = package
        self.path = self.dir / "journal.json"
        self.data = {"id": self.id, "game": str(self.game), "package": package, "state": "new", "created": time.time()}

    def save(self, **updates):
        self.data.update(updates)
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    @classmethod
    def load(cls, path):
        j = cls.__new__(cls)
        j.path = Path(path)
        j.dir = j.path.parent
        j.data = json.loads(j.path.read_text(encoding="utf-8"))
        j.game, j.id, j.package = Path(j.data["game"]), j.data["id"], j.data.get("package")
        return j


def begin(game_root, package, folders, audio, history=None) -> Journal:
    """Record the 'before' state and back up everything the package could replace. Call BEFORE running anything."""
    j = Journal(game_root, package, history)
    root = Path(game_root)
    kronos = root / "cod25" / "kronos"
    cfg_obj, cfg_raw = read_config(root)
    backup = j.dir / "backup"
    backup.mkdir(parents=True, exist_ok=True)
    saved = []
    for name in folders:
        src = kronos / "mods" / name
        if src.is_dir():
            shutil.copytree(src, backup / "mods" / name)
            saved.append("mods/" + name)
    for name in audio:
        src = kronos / "Assets" / "Audio" / name
        if src.is_dir():
            shutil.copytree(src, backup / "Assets" / "Audio" / name)
            saved.append("Assets/Audio/" + name)
    if cfg_raw is not None:
        (backup / "mods.json").write_bytes(cfg_raw)
    enabled = (cfg_obj or {}).get("enabled", {})
    entries = {k: enabled[k] for k in folders if isinstance(enabled, dict) and k in enabled}
    j.save(state="started", folders=list(folders), audio=list(audio), backed_up=saved,
           config_existed=cfg_raw is not None, config_entries_before=entries, before=snapshot(root))
    return j


def finish(journal: Journal, install_ok: bool):
    journal.save(state="installed" if install_ok else "install_failed", after=snapshot(journal.game))



def _config_restore(journal: Journal):
    """Put back exactly the mods.json entries this package touched; leave every other entry as the player has it now."""
    root = Path(journal.game)
    p = root / "cod25" / "kronos" / "mods.json"
    folders = journal.data.get("folders", [])
    obj, _raw = read_config(root)
    if not journal.data.get("config_existed"):
        # the file did not exist before: drop our entries, and delete the file only if nothing else is in it
        if obj is None:
            return
        en = {k: v for k, v in obj.get("enabled", {}).items() if k not in folders}
        others = {k: v for k, v in obj.items() if k != "enabled"}
        if not en and not others:
            p.unlink(missing_ok=True)
        else:
            obj["enabled"] = en
            p.write_text(json.dumps(obj, indent=4), encoding="utf-8")
        return
    obj = obj if obj is not None else {}
    en = dict(obj.get("enabled", {}))
    before = journal.data.get("config_entries_before", {})
    for name in folders:
        if name in before:
            en[name] = before[name]       # it existed: back to its original value
        else:
            en.pop(name, None)            # it did not exist: gone again
    obj["enabled"] = en
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=4), encoding="utf-8")


def undo(journal: Journal) -> dict:
    """Restore the game folder from the backup, then VERIFY it against the recorded 'before' state."""
    root = Path(journal.game)
    kronos = root / "cod25" / "kronos"
    backup = journal.dir / "backup"
    for kind, base in (("folders", Path("mods")), ("audio", Path("Assets") / "Audio")):
        for name in journal.data.get(kind, []):
            dst = kronos / base / name
            if dst.exists():
                shutil.rmtree(dst, ignore_errors=True)
            src = backup / base / name
            if src.is_dir():
                shutil.copytree(src, dst)
    _config_restore(journal)
    keep = kronos / KEEP_FOLDER
    for note in (keep.glob("installed*.json") if keep.is_dir() else []):
        note.unlink(missing_ok=True)
    problems = diff_snapshots(journal.data["before"], snapshot(root))
    problems.pop("keep", None)      # the installer's own bookkeeping folder may legitimately differ
    ok = not problems
    journal.save(state="undone" if ok else "undo_failed", undo_problems=problems)
    return {"ok": ok, "problems": problems}


def unfinished(history=None, game_root=None) -> list:
    """Journals left in 'started' (the process died mid-install) or 'undo_failed'."""
    out = []
    base = history_root(history)
    for p in (sorted(base.glob("*/journal.json")) if base.is_dir() else []):
        try:
            j = Journal.load(p)
        except (OSError, ValueError, KeyError):
            continue
        if j.data.get("state") in ("started", "undo_failed") and (game_root is None or Path(j.data["game"]) == Path(game_root)):
            out.append(j)
    return out


def recover(history=None, game_root=None) -> list:
    """Undo every unfinished journal for this game, newest first. Safe to call at every window start."""
    return [{"id": j.id, "package": j.package, "previous_state": j.data.get("state"), **undo(j)}
            for j in reversed(unfinished(history, game_root))]


def list_history(history=None, game_root=None) -> list:
    out = []
    base = history_root(history)
    for p in (sorted(base.glob("*/journal.json"), reverse=True) if base.is_dir() else []):
        try:
            j = Journal.load(p)
        except (OSError, ValueError, KeyError):
            continue
        if game_root is None or Path(j.data["game"]) == Path(game_root):
            out.append({"id": j.id, "package": j.package, "state": j.data.get("state"), "created": j.data.get("created"),
                        "folders": j.data.get("folders", [])})
    return out

