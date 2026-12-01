r"""project_history.py - automatic versioned backups of Map Maker projects (12-01).

Covers data\maps\<key>.json and data\maps\<key>_plan.json, edited by ANY tool or AI (Map Maker, Claude, Kilo,
AbacusAI, Codex ...). Copies are stored OUTSIDE data\maps so no tool mistakes them for projects:

    data\maps_history\<key>\<UTC stamp>_<author>.json.gz      gzip copy of the file, byte-exact
    data\maps_history\<key>\index.json                        [{id, file, stamp, utc, reason, author, size,
                                                                sha256, counts{rooms, walls, doors}, source}]
(<key> = file name without .json, so "harvest" and "harvest_plan" each get their own history.)

API (standard library only; map_diff.py is used for diffs when it is there):
    snapshot(project, reason="", author=None, force=False) -> version dict, or None when unchanged since the
        newest snapshot (same sha256). project = key ("harvest"), file name or full path.
    list_versions(project) -> [version dicts], newest first
    load_version(project, version_id) -> bytes          version_id = "latest", an id, or a unique id prefix
    diff_summary(project, version_id) -> {"total_changes", "summary", "header", "counts"} (that version -> now)
    restore(project, version_id, dry_run=True, author=None) -> report dict. Not a dry run: the current file is
        snapshotted first (reason "before restore of <id>"), then the old version is written back.
    prune(project=None, keep_last=50, keep_daily=30, dry_run=False) -> {key: [removed ids]}
        keeps the newest keep_last + the newest version of each of the last keep_daily days.
    watch(folder=None, interval=5, author=None, ...) - polls *.json in the folder and snapshots every project that
        changed on disk, whoever changed it. Author = the edit_lock.py holder of that file if any, else
        `author`, else env BW_AUTHOR, else "unknown".
Every function takes maps_dir= / history_dir= overrides (tests use temp folders).

CLI:
    py -3.12 tools\project_history.py snapshot harvest [--reason "..."] [--author Kilo]
    py -3.12 tools\project_history.py list harvest
    py -3.12 tools\project_history.py diff harvest <version_id|latest>
    py -3.12 tools\project_history.py restore harvest <version_id> [--apply]   (dry run without --apply)
    py -3.12 tools\project_history.py prune [harvest] [--keep-last 50] [--keep-daily 30] [--dry-run]
    py -3.12 tools\project_history.py watch [--interval 5] [--author unknown]
    py -3.12 tools\project_history.py projects
"""
import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MAPS_DIR = os.path.join(ROOT, "data", "maps")
HISTORY_DIR = os.path.join(ROOT, "data", "maps_history")   # sibling, NOT inside data\maps
INDEX = "index.json"

try:
    sys.path.insert(0, HERE)
    import edit_lock  # noqa: E402
except Exception:  # pragma: no cover
    edit_lock = None


# ---------------------------------------------------------------- paths / project detection
def _maps(maps_dir):
    return maps_dir or MAPS_DIR


def _hist(history_dir):
    return history_dir or HISTORY_DIR


def project_path(project, maps_dir=None):
    """key / file name / path -> full path of the project json"""
    if os.path.isabs(project) or os.sep in project or "/" in project:
        return os.path.abspath(project)
    name = project if project.lower().endswith(".json") else project + ".json"
    return os.path.join(_maps(maps_dir), name)


def project_key(project):
    base = os.path.basename(project)
    return base[:-5] if base.lower().endswith(".json") else base


def history_folder(project, history_dir=None):
    return os.path.join(_hist(history_dir), project_key(project))


def is_project_file(path):
    """Map Maker project (*.json with rooms/walls/doors) or a plan (*_plan.json). Skips _clipboard, *_play.json,
    host_*.json tables, reports and anything that is not a JSON object."""
    name = os.path.basename(path)
    low = name.lower()
    if not low.endswith(".json") or low.startswith("_") or low.endswith("_play.json") or low == INDEX:
        return False
    if low.endswith("_plan.json"):
        return True
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and any(k in d for k in ("rooms", "walls", "doors"))


def list_projects(maps_dir=None):
    d = _maps(maps_dir)
    if not os.path.isdir(d):
        return []
    return [os.path.join(d, n) for n in sorted(os.listdir(d)) if is_project_file(os.path.join(d, n))]


# ---------------------------------------------------------------- index helpers
def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _stamp(dt):
    return dt.strftime("%Y%m%dT%H%M%S") + "%06dZ" % dt.microsecond


def _clean_author(a):
    return re.sub(r"[^A-Za-z0-9.-]+", "-", (a or "unknown").strip())[:32].strip("-") or "unknown"


def _counts(raw):
    try:
        d = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"rooms": None, "walls": None, "doors": None, "valid_json": False}
    if not isinstance(d, dict):
        return {"rooms": None, "walls": None, "doors": None}
    out = {}
    for k in ("rooms", "walls", "doors"):
        v = d.get(k)
        out[k] = len(v) if isinstance(v, (list, dict)) else 0
    return out


def _read_index(folder):
    p = os.path.join(folder, INDEX)
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _write_index(folder, rows):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, INDEX)
    tmp = "%s.%d.tmp" % (p, os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rows, f, indent=1)
    for _ in range(20):          # another process may be reading it on Windows
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, p)


def _index_lock(folder):
    """short lock around index read-modify-write (several watchers / tools may snapshot at once)"""
    if edit_lock is None:
        class _N:
            def __enter__(self):
                return None

            def __exit__(self, *a):
                return False
        return _N()
    return edit_lock.lock(os.path.join(folder, INDEX), "project_history:%d" % os.getpid(), ttl=60, wait=30,
                          lock_dir=os.path.join(os.path.dirname(folder), ".locks"))


# ---------------------------------------------------------------- core API
def snapshot(project, reason="", author=None, force=False, maps_dir=None, history_dir=None, source="snapshot"):
    path = project_path(project, maps_dir)
    with open(path, "rb") as f:
        raw = f.read()
    sha = hashlib.sha256(raw).hexdigest()
    folder = history_folder(path, history_dir)
    os.makedirs(folder, exist_ok=True)
    with _index_lock(folder):
        rows = _read_index(folder)
        if rows and not force and rows[-1].get("sha256") == sha:
            return None
        dt = _now()
        auth = _clean_author(author or os.environ.get("BW_AUTHOR") or "unknown")
        vid = "%s_%s" % (_stamp(dt), auth)
        while any(r["id"] == vid for r in rows):
            dt += datetime.timedelta(microseconds=1)
            vid = "%s_%s" % (_stamp(dt), auth)
        fname = vid + ".json.gz"
        tmp = os.path.join(folder, fname + ".tmp")
        with gzip.open(tmp, "wb", compresslevel=6) as g:
            g.write(raw)
        os.replace(tmp, os.path.join(folder, fname))
        row = {"id": vid, "file": fname, "stamp": _stamp(dt), "utc": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
               "reason": reason or "", "author": auth, "size": len(raw), "sha256": sha, "counts": _counts(raw),
               "source": source, "project": os.path.basename(path)}
        rows.append(row)
        _write_index(folder, rows)
    return row


def list_versions(project, history_dir=None):
    rows = _read_index(history_folder(project, history_dir))
    return sorted(rows, key=lambda r: r.get("stamp", ""), reverse=True)


def _find(project, version_id, history_dir=None):
    rows = list_versions(project, history_dir)
    if not rows:
        raise KeyError("no history for %s" % project_key(project))
    if version_id in (None, "", "latest"):
        return rows[0]
    exact = [r for r in rows if r["id"] == version_id]
    if exact:
        return exact[0]
    pref = [r for r in rows if r["id"].startswith(version_id)]
    if len(pref) == 1:
        return pref[0]
    raise KeyError("%s version %r: %s" % (project_key(project), version_id,
                                          "ambiguous" if pref else "not found"))


def load_version(project, version_id, history_dir=None):
    row = _find(project, version_id, history_dir)
    with gzip.open(os.path.join(history_folder(project, history_dir), row["file"]), "rb") as g:
        return g.read()


def _map_diff():
    try:
        import map_diff  # noqa: F401
        return map_diff
    except Exception:
        return None


def diff_summary(project, version_id="latest", maps_dir=None, history_dir=None):
    """what changed from <version> to the file on disk now"""
    path = project_path(project, maps_dir)
    row = _find(path, version_id, history_dir)
    old_raw = load_version(path, row["id"], history_dir)
    cur_raw = b"{}"
    if os.path.exists(path):
        with open(path, "rb") as f:
            cur_raw = f.read()
    res = {"version": row["id"], "project": os.path.basename(path),
           "identical": hashlib.sha256(cur_raw).hexdigest() == row["sha256"],
           "counts": {"version": row.get("counts"), "current": _counts(cur_raw)}}
    md = _map_diff()
    try:
        old, new = json.loads(old_raw.decode("utf-8")), json.loads(cur_raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        old = new = None
    if md is not None and isinstance(old, dict) and isinstance(new, dict):
        try:
            d = md.diff(old, new)
            res.update({"total_changes": d.get("total_changes"), "summary": d.get("summary"),
                        "header": d.get("header"), "by": "map_diff"})
            return res
        except Exception as e:  # plans have different shapes; fall back to counts
            res["map_diff_error"] = str(e)
    c0, c1 = res["counts"]["version"] or {}, res["counts"]["current"]
    res.update({"by": "counts", "summary": {k: (c1.get(k) or 0) - (c0.get(k) or 0) for k in ("rooms", "walls",
                                                                                           "doors")},
                "total_changes": 0 if res["identical"] else None})
    return res


def restore(project, version_id, dry_run=True, author=None, maps_dir=None, history_dir=None):
    path = project_path(project, maps_dir)
    row = _find(path, version_id, history_dir)
    data = load_version(path, row["id"], history_dir)
    rep = {"project": path, "version": row["id"], "dry_run": dry_run, "size": len(data),
           "diff": diff_summary(path, row["id"], maps_dir, history_dir) if os.path.exists(path) else None}
    if dry_run:
        return rep
    if os.path.exists(path):
        pre = snapshot(path, reason="before restore of " + row["id"], author=author or "restore", force=True,
                       history_dir=history_dir, source="restore-backup")
        rep["backup_of_current"] = pre["id"]
    tmp = path + ".restore.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    rep["restored"] = True
    after = snapshot(path, reason="restored " + row["id"], author=author or "restore", force=True,
                     history_dir=history_dir, source="restore")
    rep["new_version"] = after["id"]
    return rep


def prune(project=None, keep_last=50, keep_daily=30, dry_run=False, history_dir=None):
    root = _hist(history_dir)
    keys = [project_key(project)] if project else (
        sorted(n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n)) and not n.startswith("."))
        if os.path.isdir(root) else [])
    out = {}
    for key in keys:
        folder = os.path.join(root, key)
        with _index_lock(folder):
            rows = sorted(_read_index(folder), key=lambda r: r.get("stamp", ""), reverse=True)
            keep = set(r["id"] for r in rows[:max(0, keep_last)])
            days = []
            for r in rows:
                day = r.get("stamp", "")[:8]
                if day not in days:
                    days.append(day)
                    if len(days) <= keep_daily:
                        keep.add(r["id"])
            gone = [r for r in rows if r["id"] not in keep]
            if gone and not dry_run:
                for r in gone:
                    try:
                        os.remove(os.path.join(folder, r["file"]))
                    except OSError:
                        pass
                _write_index(folder, sorted((r for r in rows if r["id"] in keep), key=lambda r: r["stamp"]))
        out[key] = [r["id"] for r in gone]
    return out


# ---------------------------------------------------------------- watch mode
def _author_for(path, default):
    if edit_lock is not None:
        try:
            info = edit_lock.who_has(path)
            if info and not info.get("stale"):
                return info.get("owner")
        except Exception:
            pass
    return default or os.environ.get("BW_AUTHOR") or "unknown"


def watch_once(state, folder=None, author=None, history_dir=None, log=print):
    """one poll pass; state = dict kept between passes. Returns the new snapshots."""
    folder = _maps(folder)
    made = []
    try:
        names = os.listdir(folder)
    except OSError:
        return made
    for n in sorted(names):
        p = os.path.join(folder, n)
        if not n.lower().endswith(".json"):
            continue
        try:
            st = os.stat(p)
        except OSError:
            continue
        sig = (st.st_mtime_ns, st.st_size)
        prev = state.get(p)
        if prev is not None and prev["sig"] == sig and prev.get("done"):
            continue
        if prev is None or prev["sig"] != sig:
            # first sighting of this size/time: wait one pass so half-written saves settle
            first_run = state.get("__first__", True)
            state[p] = {"sig": sig, "done": False}
            if not first_run:
                continue
        if not is_project_file(p):
            state[p]["done"] = True
            continue
        try:
            row = snapshot(p, reason="watch: changed on disk", author=_author_for(p, author),
                           history_dir=history_dir, source="watch")
        except (OSError, ValueError) as e:
            log("watch: %s skipped (%s)" % (n, e))
            continue
        state[p]["done"] = True
        if row:
            made.append(row)
            log("watch: %s -> %s (%s)" % (n, row["id"], row["counts"]))
    state["__first__"] = False
    return made


def watch(folder=None, interval=5, author=None, history_dir=None, max_loops=None, log=print):
    """runs until Ctrl+C (or max_loops passes). The first pass snapshots every project that differs from its
    newest snapshot; later passes snapshot files once their size/time has stayed the same for one interval."""
    state = {}
    loops = 0
    log("watching %s every %ss -> %s" % (_maps(folder), interval, _hist(history_dir)))
    try:
        while max_loops is None or loops < max_loops:
            watch_once(state, folder, author, history_dir, log)
            loops += 1
            if max_loops is None or loops < max_loops:
                time.sleep(interval)
    except KeyboardInterrupt:
        log("watch stopped")
    return state


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Versioned backups of Map Maker projects (data\\maps_history)")
    ap.add_argument("--maps-dir", default=None)
    ap.add_argument("--history-dir", default=None)
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("snapshot")
    s.add_argument("project", nargs="+")
    s.add_argument("--reason", default="manual")
    s.add_argument("--author", default=None)
    s.add_argument("--force", action="store_true")
    s = sub.add_parser("list")
    s.add_argument("project")
    s = sub.add_parser("diff")
    s.add_argument("project")
    s.add_argument("version", nargs="?", default="latest")
    s = sub.add_parser("restore")
    s.add_argument("project")
    s.add_argument("version")
    s.add_argument("--apply", action="store_true")
    s.add_argument("--author", default=None)
    s = sub.add_parser("prune")
    s.add_argument("project", nargs="?")
    s.add_argument("--keep-last", type=int, default=50)
    s.add_argument("--keep-daily", type=int, default=30)
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("watch")
    s.add_argument("--interval", type=float, default=5)
    s.add_argument("--author", default=None)
    sub.add_parser("projects")
    a = ap.parse_args(argv)
    md, hd = a.maps_dir, a.history_dir
    if a.cmd == "snapshot":
        for p in a.project:
            row = snapshot(p if not md else project_path(p, md), a.reason, a.author, a.force, md, hd)
            print("%s: %s" % (p, row["id"] + " " + json.dumps(row["counts"]) if row else "unchanged, no snapshot"))
        return 0
    if a.cmd == "list":
        rows = list_versions(project_path(a.project, md), hd)
        for r in rows:
            print("%-40s %8d B  %-10s %s  %s" % (r["id"], r["size"], r["source"], json.dumps(r["counts"]),
                                                 r["reason"]))
        print("%d version(s)" % len(rows))
        return 0
    if a.cmd == "diff":
        print(json.dumps(diff_summary(a.project, a.version, md, hd), indent=1))
        return 0
    if a.cmd == "restore":
        print(json.dumps(restore(a.project, a.version, dry_run=not a.apply, author=a.author, maps_dir=md,
                                 history_dir=hd), indent=1))
        return 0
    if a.cmd == "prune":
        r = prune(a.project, a.keep_last, a.keep_daily, a.dry_run, hd)
        for k, ids in r.items():
            print("%s: %s %d" % (k, "would remove" if a.dry_run else "removed", len(ids)))
        return 0
    if a.cmd == "watch":
        watch(md, a.interval, a.author, hd)
        return 0
    if a.cmd == "projects":
        for p in list_projects(md):
            print(p)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
