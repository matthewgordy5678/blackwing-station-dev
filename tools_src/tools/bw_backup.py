"""Blackwing backups: one shared way to back up and undo file changes (main pc helper BACKUP / UNDO, 11-29).

Use from any tool (standard library only, py -3 or the venv):

    import bw_backup
    bid = bw_backup.backup([path1, path2], "perkmaker", tool="perk_maker")   # BEFORE you change the files
    bw_backup.list()                        # newest first: dicts with id, time, label, tool, count, size, kind
    bw_backup.restore(bid)                  # put every file back (current versions are backed up first)
    bw_backup.restore(bid, files=[path1])   # only some files (original paths or stored paths)

Layout of a new backup:  <backups>\\<MMDD_HHMM>_<label>\\
    manifest.json                 format "bw_backup/1": id, label, tool, time, files[] (original, root, rel,
                                  stored, size, sha1, mtime, existed)
    mod\\lua\\x.lua                 files keep their full path under their root:
    workbench\\tools\\y.py          mod = cod25\\kronos\\mods\\blackwing_menu, assets = cod25\\kronos\\Assets,
    other\\E\\...                   kronos = cod25\\kronos, workbench = blackwing_bo7_prototype,
                                  voices / portraits (E:), other = anything else (drive letter + full path)
<backups> = bw_paths.backups() (<backups>) unless backup_root= is given.

Old hand-made backups (no bw_backup manifest) are "legacy": legacy_files(id) guesses where each file came from
(their own manifest > README/notes that name the path > relative path match > file name match against the live mod,
Kronos Assets and workbench). A guess is never restored on its own: restore() of a legacy backup needs explicit
{"stored": ..., "target": ...} pairs that the user picked.

Nothing here deletes files except cleanup(days, confirm=True); without confirm=True it only reports.
A restore never deletes either: a file that did not exist at backup time is left where it is (reported).
"""
import builtins
import datetime
import difflib
import hashlib
import json
import os
import re
import shutil
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import bw_paths  # noqa: E402

FORMAT = "bw_backup/1"
MANIFEST = "manifest.json"
INDEX_FILE = "_bw_backup_index.json"
TEXT_EXT = {".lua", ".gsc", ".gsh", ".csc", ".json", ".py", ".pyw", ".md", ".txt", ".csv", ".cfg", ".ini", ".ps1",
            ".bat", ".cmd", ".xml", ".html", ".js", ".css", ".str", ".yml", ".yaml", ".log"}
NOTE_NAMES = {"manifest.json", "readme.txt", "readme.md", "installed.txt", "notes.txt", "undo.txt"}
SKIP_DIRS = {"__pycache__", ".git"}
ID_RE = re.compile(r"^(\d{4})_(\d{4,6})(?:_.*)?$|^(\d{8})_(\d{6})(?:_.*)?$|^(\d{4})_[A-Za-z].*$")

# roots that can override the real folders (tests / scratch restores): {"mod": r"X:\\scratch\\mod", ...}
ROOT_OVERRIDE = {}


# ------------------------------------------------------------------------------------------------ roots + paths

def roots():
    """ordered {name: folder}; the longest matching prefix wins when a path is mapped to a root."""
    k = bw_paths.kronos()
    r = {
        "mod": os.path.join(k, "mods", "blackwing_menu"),
        "assets": os.path.join(k, "Assets"),
        "kronos": k,
        "workbench": bw_paths.workbench(),
        "voices": bw_paths.voices(),
        "portraits": bw_paths.portraits(),
    }
    r.update(ROOT_OVERRIDE)
    return {n: os.path.normpath(p) for n, p in r.items() if p}


def backup_dir(backup_root=None):
    return os.path.normpath(backup_root or bw_paths.backups())


def _norm(p):
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


def split_root(path, root_map=None):
    """(root_name, relative_path) for a live path; ("other", "C\\dir\\file") when it is under no root."""
    ap = os.path.normpath(os.path.abspath(path))
    best = None
    for name, folder in (root_map or roots()).items():
        f = _norm(folder)
        n = _norm(ap)
        if n == f or n.startswith(f.rstrip("\\/") + os.sep):
            if best is None or len(f) > len(best[2]):
                best = (name, os.path.relpath(ap, folder), f)
    if best:
        return best[0], best[1]
    drive, rest = os.path.splitdrive(ap)
    return "other", os.path.join(drive.rstrip(":").replace("\\", "_").strip("_") or "_", rest.lstrip("\\/"))


def join_root(root, rel, root_map=None):
    rm = root_map or roots()
    if root in rm:
        return os.path.join(rm[root], rel)
    if root == "other":
        parts = rel.replace("/", "\\").split("\\", 1)
        if len(parts[0]) == 1:
            return parts[0] + ":\\" + (parts[1] if len(parts) > 1 else "")
    raise ValueError("unknown root %r" % root)


def sha1(path, chunk=1 << 20):
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _safe_label(label):
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", (label or "backup").strip()).strip("_.")
    return (s or "backup")[:48]


def _new_id(label, base, now=None):
    now = now or datetime.datetime.now()
    lab = _safe_label(label)
    for stamp in (now.strftime("%m%d_%H%M"), now.strftime("%m%d_%H%M%S")):
        bid = "%s_%s" % (stamp, lab)
        if not os.path.exists(os.path.join(base, bid)):
            return bid
    n = 2
    while True:
        bid = "%s_%s_%d" % (now.strftime("%m%d_%H%M%S"), lab, n)
        if not os.path.exists(os.path.join(base, bid)):
            return bid
        n += 1


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ backup

def backup(paths, label, tool=None, note=None, backup_root=None, root_map=None):
    """Copy every path (files; folders are walked) into a new backup folder. Returns the backup id.
    Paths that do not exist yet are recorded with existed=False (so you know the change CREATED them).
    Raises ValueError when nothing was given."""
    if isinstance(paths, str):
        paths = [paths]
    files = []
    for p in paths or []:
        p = os.path.abspath(p)
        if os.path.isdir(p):
            for dp, dns, fns in os.walk(p):
                dns[:] = [d for d in dns if d not in SKIP_DIRS]
                files.extend(os.path.join(dp, f) for f in sorted(fns))
        else:
            files.append(p)
    if not files:
        raise ValueError("backup(): no paths given")
    seen, uniq = set(), []
    for f in files:
        if _norm(f) not in seen:
            seen.add(_norm(f))
            uniq.append(f)
    base = backup_dir(backup_root)
    os.makedirs(base, exist_ok=True)
    bid = _new_id(label, base)
    folder = os.path.join(base, bid)
    os.makedirs(folder)
    rm = root_map or roots()
    entries = []
    for f in uniq:
        root, rel = split_root(f, rm)
        stored = os.path.join(root, rel)
        e = {"original": f, "root": root, "rel": rel, "stored": stored, "existed": os.path.isfile(f)}
        if e["existed"]:
            dst = os.path.join(folder, stored)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(f, dst)
            e["size"] = os.path.getsize(dst)
            e["sha1"] = sha1(dst)
            e["mtime"] = datetime.datetime.fromtimestamp(os.path.getmtime(f)).isoformat(timespec="seconds")
        entries.append(e)
    man = {"format": FORMAT, "id": bid, "label": label, "tool": tool or label,
           "time": datetime.datetime.now().isoformat(timespec="seconds"), "files": entries}
    if note:
        man["note"] = note
    _write_json(os.path.join(folder, MANIFEST), man)
    return bid


def manifest(backup_id, backup_root=None):
    """our manifest dict, or None for a legacy / missing backup"""
    m = _read_json(os.path.join(backup_dir(backup_root), backup_id, MANIFEST))
    return m if isinstance(m, dict) and m.get("format") == FORMAT else None


# ------------------------------------------------------------------------------------------------ list

def _id_time(name, folder):
    """best datetime for a backup folder name (MMDD_HHMM[SS]_x, YYYYMMDD_HHMMSS_x, MMDD_x), else mtime"""
    now = datetime.datetime.now()
    m = ID_RE.match(name)
    try:
        if m and m.group(1):
            hm = m.group(2)
            dt = datetime.datetime(now.year, int(m.group(1)[:2]), int(m.group(1)[2:]), int(hm[:2]), int(hm[2:4]),
                                   int(hm[4:6]) if len(hm) == 6 else 0)
            return dt.replace(year=now.year - 1) if dt > now + datetime.timedelta(days=1) else dt
        if m and m.group(3):
            return datetime.datetime.strptime(m.group(3) + m.group(4), "%Y%m%d%H%M%S")
        if m and m.group(5):
            mt = datetime.datetime.fromtimestamp(os.path.getmtime(folder))
            dt = datetime.datetime(now.year, int(m.group(5)[:2]), int(m.group(5)[2:]), mt.hour, mt.minute)
            return dt if dt.date() == mt.date() else mt
    except ValueError:
        pass
    return datetime.datetime.fromtimestamp(os.path.getmtime(folder))


def _walk_files(folder):
    for dp, dns, fns in os.walk(folder):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for f in fns:
            yield os.path.join(dp, f)


def folder_stats(folder):
    n = size = 0
    for p in _walk_files(folder):
        try:
            size += os.path.getsize(p)
            n += 1
        except OSError:
            pass
    return n, size


def list_backups(backup_root=None, stats=True):
    """every backup folder, newest first: {id, path, kind ("bw"|"legacy"), time (datetime), label, tool, count,
    size}. count/size are file totals on disk (manifest.json included for legacy, excluded for bw)."""
    base = backup_dir(backup_root)
    out = []
    if not os.path.isdir(base):
        return out
    for name in os.listdir(base):
        folder = os.path.join(base, name)
        if not os.path.isdir(folder):
            continue
        m = _read_json(os.path.join(folder, MANIFEST))
        if isinstance(m, dict) and m.get("format") == FORMAT:
            try:
                t = datetime.datetime.fromisoformat(m.get("time"))
            except (TypeError, ValueError):
                t = _id_time(name, folder)
            e = {"id": name, "path": folder, "kind": "bw", "time": t, "label": m.get("label") or name,
                 "tool": m.get("tool") or "", "count": len(m.get("files") or []),
                 "size": sum(int(f.get("size") or 0) for f in m.get("files") or [])}
        else:
            lab = re.sub(r"^(\d{8}_\d{6}|\d{4}_\d{4,6}|\d{4})_?", "", name) or name
            e = {"id": name, "path": folder, "kind": "legacy", "time": _id_time(name, folder), "label": lab,
                 "tool": (m or {}).get("tool", "") if isinstance(m, dict) else "", "count": None, "size": None}
            if stats:
                e["count"], e["size"] = folder_stats(folder)
        out.append(e)
    out.sort(key=lambda e: e["time"], reverse=True)
    return out


list = list_backups  # the public name asked for; builtins.list stays reachable as builtins.list


def total_size(backup_root=None):
    return sum((e["size"] or 0) for e in list_backups(backup_root))


# ------------------------------------------------------------------------------------------------ legacy index

_live_cache = {}


def live_name_index(root_map=None, refresh=False):
    """{lower file name: [live paths]} over mod, Kronos Assets, kronos (top files) and workbench"""
    rm = root_map or roots()
    key = tuple(sorted(rm.items()))
    if not refresh and key in _live_cache:
        return _live_cache[key]
    idx = {}
    for name in ("mod", "assets", "workbench"):
        folder = rm.get(name)
        if not folder or not os.path.isdir(folder):
            continue
        copies = _norm(os.path.join(folder, "backups")) + os.sep   # old copies are never the live file
        for p in _walk_files(folder):
            if _norm(p).startswith(copies):
                continue
            idx.setdefault(os.path.basename(p).lower(), []).append(os.path.normpath(p))
    k = rm.get("kronos")
    if k and os.path.isdir(k):
        for f in os.listdir(k):
            p = os.path.join(k, f)
            if os.path.isfile(p):
                idx.setdefault(f.lower(), []).append(os.path.normpath(p))
    for v in idx.values():
        v.sort()
    _live_cache[key] = idx
    return idx


_STRIP_SUFFIX = re.compile(r"(\.(before|bak|orig|old|prev|pre)(_?\w*)?|\.\d{4}_\d{4})$", re.I)
_STRIP_PREFIX = re.compile(r"^\d{2,3}_(?=\w)")


def candidate_names(fname):
    """file names the stored file may have had: itself, without .before/.bak suffix, without a NN_ prefix"""
    names = [fname]
    base = _STRIP_SUFFIX.sub("", fname)
    if base != fname:
        names.append(base)
    for n in builtins.list(names):
        s = _STRIP_PREFIX.sub("", n)
        if s != n:
            names.append(s)
    return [n.lower() for n in dict.fromkeys(names)]


_ABS_PATH_RE = re.compile(r"[A-Za-z]:\\[^\r\n\"'<>|*?]+?\.[A-Za-z0-9]{1,5}\b")


def _notes_paths(folder):
    """absolute paths named in README/notes text files of a legacy backup (lower-case normalised)"""
    found = set()
    for f in os.listdir(folder):
        p = os.path.join(folder, f)
        if os.path.isfile(p) and (f.lower() in NOTE_NAMES or f.lower().endswith((".txt", ".md"))) \
                and os.path.getsize(p) < 2_000_000 and f.lower() != MANIFEST:
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    for m in _ABS_PATH_RE.finditer(fh.read()):
                        found.add(_norm(m.group(0).strip()))
            except OSError:
                pass
    return found


def _legacy_manifest_map(folder):
    """{normcase stored path: original path} from a hand-made manifest.json (files[] file/backup, packs[])"""
    m = _read_json(os.path.join(folder, MANIFEST))
    out = {}
    if not isinstance(m, dict):
        return out
    for f in m.get("files") or []:
        if isinstance(f, dict):
            src = f.get("file") or f.get("original") or f.get("src") or f.get("path")
            bk = f.get("backup") or f.get("stored") or f.get("dst")
            if src and bk:
                if not os.path.isabs(bk):
                    bk = os.path.join(folder, bk)
                out[_norm(bk)] = os.path.normpath(src)
    for pk in m.get("packs") or []:
        if isinstance(pk, dict) and pk.get("folder") and pk.get("backup"):
            bk = pk["backup"] if os.path.isabs(pk["backup"]) else os.path.join(folder, pk["backup"])
            out["dir:" + _norm(bk)] = os.path.normpath(pk["folder"])
    return out


def legacy_files(backup_id, backup_root=None, root_map=None):
    """files of a legacy backup with a guessed original location each:
    {stored (path in the backup), rel (inside the backup), size, note (True for README/manifest),
     confidence: "manifest" (its own manifest says so) | "notes" (a README names that path) | "path" (relative path
     matches) | "name" (single name match) | "ambiguous" (several) | "none",
     target (best guess or None), candidates [live paths], guess (True unless confidence == "manifest")}"""
    folder = os.path.join(backup_dir(backup_root), backup_id)
    mm = _legacy_manifest_map(folder)
    dir_maps = sorted(((k[4:], v) for k, v in mm.items() if k.startswith("dir:")), key=lambda kv: -len(kv[0]))
    notes = _notes_paths(folder)
    idx = live_name_index(root_map)
    out = []
    for p in sorted(_walk_files(folder)):
        rel = os.path.relpath(p, folder)
        fname = os.path.basename(p)
        e = {"stored": p, "rel": rel, "size": os.path.getsize(p), "note": False, "target": None,
             "candidates": [], "confidence": "none", "guess": True}
        if os.path.dirname(rel) == "" and fname.lower() in NOTE_NAMES:
            e["note"] = True
            out.append(e)
            continue
        np_ = _norm(p)
        if np_ in mm:
            e.update(target=mm[np_], candidates=[mm[np_]], confidence="manifest", guess=False)
            out.append(e)
            continue
        hit = next(((d, v) for d, v in dir_maps if np_.startswith(d.rstrip("\\") + os.sep)), None)
        if hit:
            t = os.path.join(hit[1], os.path.relpath(p, hit[0]))
            e.update(target=t, candidates=[t], confidence="manifest", guess=False)
            out.append(e)
            continue
        cands = []
        for n in candidate_names(fname):
            for c in idx.get(n, []):
                if c not in cands:
                    cands.append(c)
        for n in notes:  # a README may name a path that has no live file any more (new file deleted, etc.)
            if os.path.basename(n) in candidate_names(fname) and not any(_norm(c) == n for c in cands):
                cands.append(n)
        prio = {"mod": 0, "assets": 1, "kronos": 2, "workbench": 3}
        rm = root_map or roots()
        cands.sort(key=lambda c: (prio.get(split_root(c, rm)[0], 9), "staged" in c.lower(), c.lower()))
        e["candidates"] = cands
        named = [c for c in cands if _norm(c) in notes]
        relparts = [x.lower() for x in os.path.normpath(rel).split(os.sep)[:-1]]
        pathm = []
        if relparts:
            for c in cands:
                cp = [x.lower() for x in os.path.normpath(c).split(os.sep)[:-1]]
                score = 0
                for a, b in zip(reversed(relparts), reversed(cp)):
                    if a != b:
                        break
                    score += 1
                if score:
                    pathm.append((score, c))
            pathm.sort(key=lambda t: -t[0])
        if len(named) == 1:
            e.update(target=named[0], confidence="notes")
        elif pathm and (len(pathm) == 1 or pathm[0][0] > pathm[1][0]):
            e.update(target=pathm[0][1], confidence="path")
        elif len(cands) == 1:
            e.update(target=cands[0], confidence="name")
        elif cands:                                    # copies in the workbench: the one file in the game's mods is the best guess, still a guess
            inmod = [c for c in cands if split_root(c, rm)[0] == "mod"]
            e.update(target=inmod[0] if len(inmod) == 1 else None, confidence="ambiguous")
        out.append(e)
    return out


def build_legacy_index(backup_root=None, root_map=None, write=True):
    """guess every legacy backup's files once and save <backups>\\_bw_backup_index.json (a cache for the window and
    for other tools; nothing is restored). Returns the index dict."""
    base = backup_dir(backup_root)
    idx = {"made": datetime.datetime.now().isoformat(timespec="seconds"), "note":
           "GUESSES: target = best guess of each file's original location (confidence manifest > notes > path > "
           "name > ambiguous > none). Never restore a guess without a person picking it.", "backups": {}}
    for e in list_backups(base):
        if e["kind"] != "legacy":
            continue
        files = legacy_files(e["id"], base, root_map)
        idx["backups"][e["id"]] = {
            "time": e["time"].isoformat(timespec="minutes"), "count": e["count"], "size": e["size"],
            "files": [{"rel": f["rel"], "size": f["size"], "note": f["note"], "confidence": f["confidence"],
                       "guess": f["guess"], "target": f["target"], "candidates": f["candidates"][:8]}
                      for f in files]}
    if write:
        _write_json(os.path.join(base, INDEX_FILE), idx)
    return idx


# ------------------------------------------------------------------------------------------------ diff

def is_text(path):
    return os.path.splitext(path)[1].lower() in TEXT_EXT


def _read_text(path):
    with open(path, "rb") as fh:
        b = fh.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(enc).splitlines()
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1", "replace").splitlines()


def compare(stored, current):
    """status vs the current file: "same" | "different" | "current missing" | "backup missing"
    plus a unified diff (list of lines, backup -> current) for text types."""
    if not os.path.isfile(stored):
        return {"status": "backup missing", "diff": []}
    if not current or not os.path.isfile(current):
        return {"status": "current missing", "diff": []}
    if os.path.getsize(stored) == os.path.getsize(current) and sha1(stored) == sha1(current):
        return {"status": "same", "diff": []}
    diff = []
    if is_text(stored) or is_text(current):
        diff = builtins.list(difflib.unified_diff(_read_text(stored), _read_text(current), "backup", "current now",
                                                  lineterm="", n=3))
    return {"status": "different", "diff": diff}


# ------------------------------------------------------------------------------------------------ restore

def bw_files(backup_id, backup_root=None, root_map=None):
    """files of one of OUR backups: manifest entries + stored (full path) + target (where restore writes)"""
    m = manifest(backup_id, backup_root)
    if not m:
        raise ValueError("%s is not a bw_backup backup (use legacy_files)" % backup_id)
    folder = os.path.join(backup_dir(backup_root), backup_id)
    out = []
    for f in m["files"]:
        e = dict(f)
        e["stored_path"] = os.path.join(folder, f["stored"])
        try:
            e["target"] = join_root(f["root"], f["rel"], root_map)
        except ValueError:
            e["target"] = f["original"]
        out.append(e)
    return out


def restore(backup_id, files=None, backup_root=None, root_map=None, undo_root=None, tool="backup_manager"):
    """Restore files from a backup. Before anything is written the CURRENT versions of the targets are backed up
    (label undo_<backup_id>) so the restore can be undone too.

    Our backups: files=None restores every file; else a list of original paths / stored paths / rel paths.
    Legacy backups: files is REQUIRED: [{"stored": path in backup, "target": live path}] that a person picked.
    root_map: write under other roots (scratch tests). undo_root: where the undo backup goes (default backup_root).
    Returns {"restored": [targets], "skipped": [(path, why)], "undo_id": id or None}."""
    base = backup_dir(backup_root)
    pairs, skipped = [], []
    if manifest(backup_id, base):
        entries = bw_files(backup_id, base, root_map)
        if files is not None:
            want = {_norm(x) if os.path.isabs(x) else os.path.normcase(os.path.normpath(x)) for x in files}
            entries = [e for e in entries if _norm(e["original"]) in want or _norm(e["stored_path"]) in want
                       or os.path.normcase(os.path.normpath(e["stored"])) in want
                       or os.path.normcase(os.path.normpath(e["rel"])) in want or _norm(e["target"]) in want]
        for e in entries:
            if root_map is not None and e["root"] not in root_map:
                skipped.append((e["original"], "root %r is not in the given root_map - not written" % e["root"]))
                continue
            if not e.get("existed"):
                skipped.append((e["target"], "did not exist at backup time - left in place (never deleted)"))
                continue
            if sha1(e["stored_path"]) != e.get("sha1"):
                skipped.append((e["target"], "backup copy is damaged (sha1 mismatch) - not restored"))
                continue
            pairs.append((e["stored_path"], e["target"]))
    else:
        if not files:
            raise ValueError("legacy backup %s: give files=[{'stored','target'}] picked by the user" % backup_id)
        folder = _norm(os.path.join(base, backup_id))
        for f in files:
            if not isinstance(f, dict) or not f.get("stored") or not f.get("target"):
                raise ValueError("legacy restore needs {'stored','target'} pairs")
            if not _norm(f["stored"]).startswith(folder + os.sep):
                raise ValueError("stored file is not inside backup %s: %s" % (backup_id, f["stored"]))
            pairs.append((f["stored"], f["target"]))
    if not pairs:
        return {"restored": [], "skipped": skipped, "undo_id": None}
    undo_id = backup([t for _, t in pairs], "undo_" + backup_id[:30], tool=tool,
                     note="current versions saved by restore(%s)" % backup_id,
                     backup_root=undo_root or base, root_map=root_map)
    restored = []
    for src, dst in pairs:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".bwrestore.tmp"
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
        restored.append(dst)
    return {"restored": restored, "skipped": skipped, "undo_id": undo_id}


# ------------------------------------------------------------------------------------------------ cleanup

def cleanup_candidates(days, backup_root=None):
    """backups older than <days> days (by their time): list of list_backups() entries. Deletes nothing."""
    cut = datetime.datetime.now() - datetime.timedelta(days=float(days))
    return [e for e in list_backups(backup_root) if e["time"] < cut]


def cleanup(days, confirm=False, backup_root=None):
    """Delete backup folders older than <days> days ONLY when confirm=True (a person said yes).
    Without confirm it returns what it would delete. Never runs on its own; only folders directly inside the backups
    folder are touched, never the backups folder itself or anything outside it."""
    base = backup_dir(backup_root)
    cands = cleanup_candidates(days, base)
    if not confirm:
        return {"would_delete": cands, "deleted": []}
    done = []
    for e in cands:
        p = os.path.normpath(e["path"])
        if os.path.dirname(_norm(p)) != _norm(base) or _norm(p) == _norm(base):
            continue
        shutil.rmtree(p)
        done.append(e)
    return {"would_delete": [], "deleted": done}


def human_size(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" % (n, u)) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Blackwing backups (list / index). Restore and clean-up: use the window.")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--index", action="store_true", help="write _bw_backup_index.json (guesses for old backups)")
    a = ap.parse_args()
    if a.index:
        ix = build_legacy_index()
        print("indexed %d legacy backups -> %s" % (len(ix["backups"]), os.path.join(backup_dir(), INDEX_FILE)))
    else:
        for e in list_backups():
            print("%s  %-6s %5s files %9s  %s" % (e["time"].strftime("%m-%d %H:%M"), e["kind"], e["count"],
                                                   human_size(e["size"]), e["id"]))
