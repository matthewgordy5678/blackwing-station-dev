r"""change_guard.py - notice when finished work disappears (12-02).

WHY: twice on 12-01/12-02 one AI session copied OLD files over another session's finished work (the corrected tool
guides, a Log Doctor rule) and nobody noticed. Change Guard keeps snapshots of our source files and says what changed.

  snapshot   copies every watched file into a small compressed store (a file that did not change costs nothing)
  check      compares the files now with the newest snapshot (or --since ID) and sorts the changes:
               LOST       a guarded piece of text is gone, a file is gone, or a file went BACK to an older version
               LOOK AT    a file lost many more lines than it gained
               CHANGED / NEW   normal work
  guard      "this text must stay in this file": check reports LOST as soon as it is missing
  restore    put one file back from a snapshot (the file as it is now is backed up first with bw_backup; refused while
             another session holds its edit lock)

Watched: tools, docs, data of the workbench + the code (.gsc .lua .json .csv .md .txt) of OUR mods in kronos\mods.
Read only except for restore. Snapshots: <work folder>\change_guard. Guards: data\change_guard\guards.json.

    py -3.12 change_guard.py snapshot "before menu work"
    py -3.12 change_guard.py check [--since ID] [--json] [--all]       exit 0 = nothing lost, 1 = something LOST
    py -3.12 change_guard.py list
    py -3.12 change_guard.py guard add <file> "<text>" ["why"]   |   guard list   |   guard remove <number>
    py -3.12 change_guard.py restore <file> [--from ID] [--yes]        without --yes: only says what it would do
"""
import argparse
import datetime
import difflib
import gzip
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths  # noqa: E402

SKIP_DIRS = {"__pycache__", "staged", "locks", ".git", "build", "dist", "compiled", "autotest", "node_modules"}
SKIP_EXT = {".pyc", ".pyo", ".exe", ".log", ".tmp", ".lock", ".png", ".jpg", ".jpeg", ".tga", ".dds", ".ico", ".wav",
            ".ogg", ".mp3", ".zip", ".bin", ".obj", ".glb", ".fbx", ".npy"}
MOD_EXT = {".gsc", ".lua", ".json", ".csv", ".md", ".txt"}
MOD_PREFIX = ("blackwing_", "mustafar_", "harvest_feast_")
MAX_BYTES = 12 * 1024 * 1024       # bigger files are generated exports, not work
KEEP = 80                          # newest snapshots kept
LOOK_MIN_LOST = 25                 # "look at": at least this many lines lost ...
LOOK_RATIO = 2.0                   # ... and this many times more than gained


class Guard:
    """store = snapshot folder, roots = {prefix: folder}; everything else is worked out from those two."""

    def __init__(self, store=None, roots=None, guards=None):
        self.store = store or os.path.join(bw_paths.work_dir(), "change_guard")
        wb = bw_paths.workbench()
        self.roots = roots or {"tools": os.path.join(wb, "tools"), "docs": os.path.join(wb, "docs"),
                               "data": os.path.join(wb, "data"), "mods": bw_paths.kronos_mods()}
        self.guards_file = guards or os.path.join(wb, "data", "change_guard", "guards.json")

    # ---------------------------------------------------------------- files
    def path(self, key):
        root, _, rel = key.partition("/")
        if root not in self.roots or ".." in rel.split("/") or not rel:
            raise ValueError("not a watched file: %s" % key)
        return os.path.join(self.roots[root], *rel.split("/"))

    def key(self, path):
        """real path, workbench path (tools\\x.py) or key -> key like tools/x.py"""
        p = path.replace("\\", "/")
        if not os.path.isabs(path):
            if p.split("/")[0] in self.roots:
                return p
            path = os.path.abspath(path)
        for name, folder in self.roots.items():
            try:
                rel = os.path.relpath(path, folder)
            except ValueError:
                continue                          # another drive
            if not rel.startswith(".."):
                return name + "/" + rel.replace("\\", "/")
        raise ValueError("not in a watched folder: %s" % path)

    def scan(self):
        """{key: sha1} of every watched file now"""
        out = {}
        for name, folder in self.roots.items():
            for dp, dns, fns in os.walk(folder):
                top = os.path.normcase(dp) == os.path.normcase(folder)
                if name == "mods" and top:
                    dns[:] = [d for d in dns if d.lower().startswith(MOD_PREFIX)]
                    fns = []
                dns[:] = sorted(d for d in dns if d.lower() not in SKIP_DIRS)
                for f in fns:
                    ext = os.path.splitext(f)[1].lower()
                    if ext in SKIP_EXT or ".bak" in f.lower() or (name == "mods" and ext not in MOD_EXT):
                        continue
                    p = os.path.join(dp, f)
                    try:
                        if os.path.getsize(p) > MAX_BYTES:
                            continue
                        with open(p, "rb") as fh:
                            h = hashlib.sha1(fh.read()).hexdigest()
                    except OSError:
                        continue                  # in use or just deleted: the next check sees it
                    out[name + "/" + os.path.relpath(p, folder).replace("\\", "/")] = h
        return out

    # ---------------------------------------------------------------- snapshots
    def _blob(self, h):
        return os.path.join(self.store, "files", h[:2], h + ".gz")

    def read_blob(self, h):
        with gzip.open(self._blob(h), "rb") as fh:
            return fh.read()

    def snapshots(self):
        """newest first: [{id, time, label, files: {key: sha1}}]"""
        d = os.path.join(self.store, "snapshots")
        out = []
        for n in sorted(os.listdir(d), reverse=True) if os.path.isdir(d) else []:
            if n.endswith(".json"):
                try:
                    with open(os.path.join(d, n), encoding="utf-8") as fh:
                        out.append(json.load(fh))
                except (OSError, ValueError):
                    continue
        return out

    def snapshot(self, label=""):
        files = {}
        new = 0
        for key, h in self.scan().items():
            b = self._blob(h)
            if not os.path.isfile(b):
                try:
                    with open(self.path(key), "rb") as fh:
                        data = fh.read()
                except OSError:
                    continue
                h = hashlib.sha1(data).hexdigest()     # it may have been saved again since the scan
                b = self._blob(h)
                if not os.path.isfile(b):
                    os.makedirs(os.path.dirname(b), exist_ok=True)
                    with gzip.open(b + ".tmp", "wb", compresslevel=6) as fh:
                        fh.write(data)
                    os.replace(b + ".tmp", b)
                    new += 1
            files[key] = h
        now = datetime.datetime.now()
        d = os.path.join(self.store, "snapshots")
        os.makedirs(d, exist_ok=True)
        sid = now.strftime("%Y%m%d_%H%M%S")
        n = 2
        while os.path.exists(os.path.join(d, sid + ".json")):
            sid = now.strftime("%Y%m%d_%H%M%S") + "_%d" % n
            n += 1
        snap = {"id": sid, "time": now.isoformat(timespec="seconds"), "label": label, "files": files}
        tmp = os.path.join(d, sid + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(snap, fh)
        os.replace(tmp, os.path.join(d, sid + ".json"))
        self._prune()
        return dict(snap, new_files_stored=new)

    def _prune(self):
        """drop snapshots past KEEP (never the only copy of a file that is in a kept snapshot)"""
        snaps = self.snapshots()
        if len(snaps) <= KEEP:
            return
        for s in snaps[KEEP:]:
            os.remove(os.path.join(self.store, "snapshots", s["id"] + ".json"))
        used = {h for s in snaps[:KEEP] for h in s["files"].values()}
        for dp, _d, fns in os.walk(os.path.join(self.store, "files")):
            for f in fns:
                if f.endswith(".gz") and f[:-3] not in used:
                    os.remove(os.path.join(dp, f))

    # ---------------------------------------------------------------- guards
    def guards(self):
        try:
            with open(self.guards_file, encoding="utf-8-sig") as fh:
                return json.load(fh)["guards"]
        except (OSError, ValueError, KeyError):
            return []

    def _save_guards(self, rows):
        os.makedirs(os.path.dirname(self.guards_file), exist_ok=True)
        with open(self.guards_file + ".tmp", "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "guards": rows}, fh, indent=1, ensure_ascii=False)
        os.replace(self.guards_file + ".tmp", self.guards_file)

    def add_guard(self, path, text, why=""):
        key = self.key(path)
        if not text.strip():
            raise ValueError("the text to guard is empty")
        with open(self.path(key), "rb") as fh:
            if text not in fh.read().decode("utf-8", "replace").replace("\r\n", "\n"):
                raise ValueError("that text is not in %s now, so there is nothing to guard" % key)
        rows = self.guards()
        if not any(g["file"] == key and g["text"] == text for g in rows):
            rows.append({"file": key, "text": text, "why": why, "added": datetime.date.today().isoformat()})
            self._save_guards(rows)
        return rows

    def remove_guard(self, index):
        rows = self.guards()
        g = rows.pop(index)
        self._save_guards(rows)
        return g

    # ---------------------------------------------------------------- check
    def _text(self, h=None, key=None):
        try:
            if h:
                data = self.read_blob(h)
            else:
                with open(self.path(key), "rb") as fh:
                    data = fh.read()
        except OSError:
            return None
        if b"\0" in data[:4096]:
            return None
        return data.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")

    def check(self, since=None):
        snaps = self.snapshots()
        res = {"base": None, "lost": [], "look": [], "changed": [], "new": []}
        for g in self.guards():
            lines = self._text(key=g["file"])
            if lines is None or g["text"] not in "\n".join(lines):
                res["lost"].append({"file": g["file"], "kind": "guard",
                                    "why": "guarded text is gone: \"%s\"%s" % (g["text"][:80], " (%s)" % g["why"] if g.get("why") else "")})
        if not snaps:
            return res
        base = snaps[0]
        if since:
            base = next((s for s in snaps if s["id"] == since), None)
            if base is None:
                raise ValueError("no snapshot with the id %s" % since)
        res["base"] = {"id": base["id"], "time": base["time"], "label": base["label"]}
        older = snaps[snaps.index(base) + 1:]
        now = self.scan()
        for key, h in sorted(base["files"].items()):
            cur = now.get(key)
            if cur == h:
                continue
            if cur is None:
                if not os.path.isfile(self.path(key)):
                    res["lost"].append({"file": key, "kind": "deleted", "why": "the file is gone"})
                continue
            back = next((s for s in older if s["files"].get(key) == cur), None)
            a, b = self._text(h=h), self._text(key=key)
            plus = minus = None
            if a is not None and b is not None:
                if a == b:
                    continue                      # only line endings differ
                plus = minus = 0
                # counts, not a real diff: fast on 400 KB files; a moved line counts as unchanged
                ca, cb = {}, {}
                for x in a:
                    ca[x] = ca.get(x, 0) + 1
                for x in b:
                    cb[x] = cb.get(x, 0) + 1
                minus = sum(max(0, n - cb.get(x, 0)) for x, n in ca.items())
                plus = sum(max(0, n - ca.get(x, 0)) for x, n in cb.items())
            row = {"file": key, "added": plus, "removed": minus}
            if back:
                res["lost"].append(dict(row, kind="reverted", why="went back to the version from %s%s"
                                        % (back["time"].replace("T", " "), " (%s)" % back["label"] if back["label"] else "")))
            elif minus is not None and minus >= LOOK_MIN_LOST and minus > LOOK_RATIO * plus:
                res["look"].append(dict(row, why="lost %d lines, gained %d" % (minus, plus)))
            else:
                res["changed"].append(dict(row, why="" if plus is None else "+%d / -%d lines" % (plus, minus)))
        res["new"] = [{"file": k, "why": ""} for k in sorted(set(now) - set(base["files"]))]
        return res

    def diff(self, key, since=None):
        """unified diff text: snapshot -> now"""
        snaps = self.snapshots()
        s = next((x for x in snaps if x["id"] == since), None) if since else (snaps[0] if snaps else None)
        h = s["files"].get(key) if s else None
        a = self._text(h=h) if h else []
        b = self._text(key=key) if os.path.isfile(self.path(key)) else []
        if a is None or b is None:
            return "(not a text file)"
        return "\n".join(difflib.unified_diff(a, b, "snapshot " + (s["id"] if s else "-"), "now", lineterm="", n=2))

    # ---------------------------------------------------------------- restore
    def versions(self, key):
        """different saved versions of one file, newest first: [(snapshot id, time, label, sha1)]"""
        out, last = [], None
        for s in self.snapshots():
            h = s["files"].get(key)
            if h and h != last:
                out.append((s["id"], s["time"], s["label"], h))
            last = h
        return out

    def restore(self, path, since=None, do_it=False, backup_root=None, lock_dir=None):
        key = self.key(path)
        vs = {s["id"]: s for s in self.snapshots()}
        s = vs.get(since) if since else (max(vs.values(), key=lambda x: x["id"]) if vs else None)
        if not s or key not in s["files"]:
            raise ValueError("%s is not in %s" % (key, "snapshot " + since if since else "the newest snapshot"))
        target = self.path(key)
        data = self.read_blob(s["files"][key])
        if hashlib.sha1(data).hexdigest() != s["files"][key]:
            raise ValueError("the saved copy is damaged, nothing was changed")
        if key.startswith("mods/") and game_running():
            raise ValueError("BO7 is running: close it before restoring a mod file")
        import edit_lock
        info = edit_lock.who_has(target, lock_dir)
        if info and not info.get("stale"):
            raise ValueError("%s is being edited by %s right now" % (key, info.get("owner")))
        res = {"file": key, "target": target, "from": s["id"], "bytes": len(data), "done": False, "backup": None}
        if not do_it:
            return res
        if os.path.isfile(target):
            import bw_backup
            res["backup"] = bw_backup.backup([target], "changeguard_restore", tool="change_guard",
                                             note="before restoring snapshot %s" % s["id"], backup_root=backup_root)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target + ".cgtmp", "wb") as fh:
            fh.write(data)
        os.replace(target + ".cgtmp", target)
        res["done"] = True
        return res


def game_running():
    import subprocess
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15,
                           errors="replace", creationflags=0x08000000 if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError):
        return True                               # cannot tell: be safe
    return bool(re.search(r'^"cod25-cod', r.stdout, re.M | re.I))


def auto_snapshot(hours=4, label="automatic (Studio opened)", guard=None):
    """Called by Studio when it opens: check first, and only snapshot when nothing is lost (a snapshot taken after a
    loss would make the loss the new normal). Returns the check result."""
    g = guard or Guard()
    res = g.check()
    snaps = g.snapshots()
    old = not snaps or (datetime.datetime.now() - datetime.datetime.fromisoformat(snaps[0]["time"])).total_seconds() > hours * 3600
    res["snapshot"] = g.snapshot(label)["id"] if old and not res["lost"] else None
    return res


def report(res, show_all=False):
    b = res["base"]
    o = ["Compared with the snapshot from %s%s" % (b["time"].replace("T", " "), " (%s)" % b["label"] if b["label"] else "")
         if b else "No snapshot yet: only the guards were checked. Make one with: change_guard.py snapshot"]
    for k, title in (("lost", "LOST"), ("look", "LOOK AT"), ("changed", "CHANGED"), ("new", "NEW")):
        rows = res[k]
        o.append("%s: %d" % (title, len(rows)))
        lim = len(rows) if show_all or k in ("lost", "look") else 15
        o += ["  %s  %s" % (r["file"], r["why"]) for r in rows[:lim]]
        if len(rows) > lim:
            o.append("  ... %d more (--all)" % (len(rows) - lim))
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Notice when finished work disappears (snapshots + guards).")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("snapshot")
    p.add_argument("label", nargs="?", default="")
    p = sp.add_parser("check")
    p.add_argument("--since")
    p.add_argument("--json", action="store_true")
    p.add_argument("--all", action="store_true")
    sp.add_parser("list")
    p = sp.add_parser("guard")
    p.add_argument("what", choices=["add", "list", "remove"])
    p.add_argument("args", nargs="*")
    p = sp.add_parser("restore")
    p.add_argument("file")
    p.add_argument("--from", dest="since")
    p.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    g = Guard()
    try:
        if a.cmd == "snapshot":
            s = g.snapshot(a.label)
            print("snapshot %s: %d files, %d new versions stored in %s" % (s["id"], len(s["files"]), s["new_files_stored"], g.store))
        elif a.cmd == "check":
            res = g.check(a.since)
            print(json.dumps(res, indent=1) if a.json else report(res, a.all))
            return 1 if res["lost"] else 0
        elif a.cmd == "list":
            for s in g.snapshots():
                print("%s  %5d files  %s" % (s["id"], len(s["files"]), s["label"]))
        elif a.cmd == "guard":
            if a.what == "add":
                if not 2 <= len(a.args) <= 3:
                    raise ValueError('guard add <file> "<text>" ["why"]')
                g.add_guard(*a.args)
            elif a.what == "remove":
                if len(a.args) != 1 or not a.args[0].isdigit() or not 1 <= int(a.args[0]) <= len(g.guards()):
                    raise ValueError("guard remove <number from guard list>")
                g.remove_guard(int(a.args[0]) - 1)
            for i, x in enumerate(g.guards(), 1):
                print("%d. %s  \"%s\"  %s" % (i, x["file"], x["text"][:70], x.get("why", "")))
        elif a.cmd == "restore":
            r = g.restore(a.file, a.since, a.yes)
            print(("restored %s from %s (old copy: backup %s)" if r["done"] else
                   "would restore %s from snapshot %s (add --yes)%.0s") % (r["file"], r["from"], r["backup"]))
    except (ValueError, OSError) as e:
        print("ERROR: %s" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
