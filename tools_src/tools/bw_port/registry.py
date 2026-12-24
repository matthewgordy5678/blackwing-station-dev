"""The place of a map while it is built. The list and its rules are in bw_host_registry.py.

claim()   before a build: the ids of this map, checked against the list. The same source game + map + mode keeps its place; a new map gets a new one;
          a map that asks for something of another map is stopped, or gets a number with auto=True. Nothing is written yet
Slot      the folders of one build: <out>/<id> and <out>/_work/<id>. Cleared before the build, locked while it runs
done()    after a clean build: last_built, and the line of a new map
check()   what is wrong between a finished folder and the list; [] = nothing"""
import contextlib
import hashlib
import os
import re
import shutil
import time

from . import PortError, TOOLS
import bw_host_registry as H

FILE = "host_map_registry.json"
MARK = "blackwing_slot.txt"                                      # in every folder this tool made: only such a folder is ever cleared
GAMES = {"t7": "bo3", "bo3": "bo3", "ghosts": "iw6", "iw6": "iw6", "zero": "swbf2_2005", "swbf2": "swbf2_2005", "swbf2_2005": "swbf2_2005", "other": "generic", "auto": "generic", "generic": "generic"}
LONG = 48


def game_of(g):
    return GAMES.get(str(g).lower(), re.sub(r"[^a-z0-9]+", "_", str(g).lower()).strip("_") or "generic")


def plain(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def short(name):
    """zm_factory -> factory, zm_bw_the_giant -> the_giant, mp_alien_town stays"""
    return re.sub(r"^(?:zm_bw_|bw_|zm_)", "", plain(name)).strip("_") or "map"


def path_of(given=None, out=None):
    p = given or os.environ.get("BW_HOST_REGISTRY")
    if p:
        return os.path.abspath(p)
    data = os.path.join(os.path.dirname(TOOLS), "data")
    if os.path.isfile(os.path.join(data, FILE)) or not out:
        return os.path.join(data, FILE)
    return os.path.join(os.path.abspath(out), FILE)


def root(reg):
    d = os.path.dirname(os.path.abspath(reg))
    return os.path.dirname(d) if os.path.basename(d).lower() == "data" else d


def folder(reg, e):
    return os.path.normpath(os.path.join(root(reg), e["output_folder"]))


def _rel(reg, p):
    p, r = os.path.abspath(p), root(reg)
    try:
        inside = os.path.commonpath([os.path.normcase(p), os.path.normcase(r)]) == os.path.normcase(r)
    except ValueError:                                           # another drive
        inside = False
    return (os.path.relpath(p, r) if inside else p).replace(os.sep, "/")


def _hold(f, wait):
    end = time.monotonic() + wait
    while True:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            if time.monotonic() > end:
                return False
            time.sleep(.05)


@contextlib.contextmanager
def _locked(reg):
    """one program at a time reads and writes the list; Windows lets go of the lock when a program dies"""
    os.makedirs(os.path.dirname(reg), exist_ok=True)
    with open(reg + ".lock", "a+b") as f:
        if not _hold(f, 20):
            raise PortError("another build keeps %s busy: try again" % reg)
        yield


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def _file(e, file, digest):
    """does this line belong to this source file? A line without a file takes any, the same file may have changed"""
    return digest is None or e.get("source_sha256") in (None, digest) or (e.get("source_file") or "").lower() == (file or "").lower()


def still_free(reg, e):
    """the list may have changed since the claim: another file can have got this place in the meantime. Stops the build then"""
    rows = H.read(reg)["entries"] if os.path.isfile(reg) else []
    for q in rows:
        same = [q[k].lower() == e[k].lower() for k in H.UNIQUE_FIELDS]
        if (H.key_of(q) == H.key_of(e) or any(same)) and not (H.key_of(q) == H.key_of(e) and all(same) and _file(q, e["source_file"], e["source_sha256"])):
            raise PortError("CONFLICT: %s went to another map since this build began (%s). That one is not touched: build again with --name or --auto-resolve" % (q["host_map_id"], q.get("source_file") or q["source_map"]))


def claim(reg, game, source, mode, file=None, out=None, name=None, auto=False):
    """-> the line of this map as it will be, with "message". The list is only read"""
    reg = os.path.abspath(reg)
    game, file, digest = game_of(game), file and os.path.abspath(file).replace(os.sep, "/"), file and sha(file)      # no file: only the place is asked for
    with _locked(reg):
        bad = H.validate_registry(reg) if os.path.isfile(reg) else []
        if bad:
            raise PortError("%s is not right, nothing is built: %s" % (reg, "; ".join(bad[:4])))
        d = H.read(reg) if os.path.isfile(reg) else {"entries": []}
        auto, rows = auto or d.get("auto_resolve_conflicts") is True, d["entries"]
        source = plain(name if game == "generic" and name else source)
        one = lambda e: e["source_game"] == game and e["mode"] == mode
        e = next((e for e in rows if one(e) and short(e["source_map"]) == short(source)), None)
        if e is None and name:                                   # a line somebody wrote before the first build, called by its name: harvest = zm_harvest_feast.glb
            own = lambda e: e["source_sha256"] == digest or e.get("source_file", "").lower() == (file or "").lower() if e.get("source_sha256") else not re.match(r"[a-z]{2}_", e["source_map"])      # zm_factory is a file's own name: no other file takes that line
            e = next((e for e in rows if one(e) and own(e) and short(name) in (short(e["host_map_id"]), short(e["display_name"]), short(e["source_map"]))), None)
        if e and not _file(e, file, digest):                     # scene.glb of one game and scene.glb of another
            if not auto:
                raise PortError("CONFLICT: %s was built from %s, this is another file with the same name. Nothing was changed. Give it its own name with --name, or let it get a number with --auto-resolve" % (e["host_map_id"], e["source_file"]))
            n = 2
            while any(one(q) and q["source_map"] == "%s_%d" % (source, n) and q.get("source_sha256") != digest for q in rows):
                n += 1
            source = "%s_%d" % (source, n)                       # a name that was asked for stays: the ids are made from it
            e = next((q for q in rows if one(q) and q["source_map"] == source), None)
        want = short(name or source)
        if e:
            source = e["source_map"]
            if name and want not in (short(e["host_map_id"]), short(e["display_name"]), short(e["source_map"])):
                raise PortError("CONFLICT: %s %s (%s) has the place %s already, it does not get %s as well. Nothing was changed" % (game, source, mode, e["host_map_id"], "zm_bw_" + want))
            ids = {k: e[k] for k in H.UNIQUE_FIELDS}
        else:
            stem = want if len(want) <= 19 else want[:12].rstrip("_") + "_" + hashlib.sha1(want.encode()).hexdigest()[:6]      # with a name behind it, it has to fit into 60 letters
            want = want[:LONG - 9].rstrip("_")
            ids = {"host_map_id": "zm_bw_" + want, "zone_prefix": "zone_bw_%s_" % stem, "worldspawn_id": "ws_bw_" + want}
        ok, said, ids = H.check_before_build(reg, game, source, mode, auto_resolve=auto, **ids)
        if not ok:
            raise PortError("CONFLICT: %s. Nothing was changed" % said)
        return {"source_game": game, "source_map": source, "display_name": (e or {}).get("display_name") or str(name or source), **ids, "mode": mode, "message": said, "source_file": file, "source_sha256": digest,
                "output_folder": _rel(reg, os.path.join(out, ids["host_map_id"])) if out else (e or {}).get("output_folder") or "exports/maps/" + ids["host_map_id"]}


def done(reg, e):
    with _locked(reg):
        try:
            still_free(reg, e)
            return H.stamp_last_built(reg, e["source_game"], e["source_map"], e["mode"], e, e["display_name"], True, **{k: e[k] for k in ("output_folder", "source_file", "source_sha256") if e[k]})
        except ValueError as x:
            raise PortError("the list was changed while %s was built: %s" % (e["host_map_id"], x)) from x


def check(reg, home, man, e=None):
    """a finished folder against its line (e = the claim of a build that runs, before the line is written) -> sentences, [] = right"""
    bad = H.validate_registry(reg) if os.path.isfile(reg) else []
    if bad:
        return bad
    rows, s = H.read(reg)["entries"] if os.path.isfile(reg) else [], man.get("standalone") or {}
    line = e or next((q for q in rows if q["host_map_id"] == man["name"]), None)
    if line is None:
        return ["%s is not in %s" % (man["name"], FILE)]
    bad = ["%s is %s, the list says %s" % (k, s.get(k), line[k]) for k in (*H.UNIQUE_FIELDS, "mode") if s.get(k) != line[k]]
    bad += ["%s %s belongs to %s" % (k, line[k], q["display_name"]) for q in rows if H.key_of(q) != H.key_of(line) for k in H.UNIQUE_FIELDS if q[k].lower() == line[k].lower()]
    if os.path.normcase(folder(reg, line)) != os.path.normcase(os.path.abspath(home)):
        bad.append("the folder is not the one of the list: %s" % line["output_folder"])
    if game_of(man["source"]["game"]) != line["source_game"]:
        bad.append("made from %s, the list says %s" % (game_of(man["source"]["game"]), line["source_game"]))
    if line.get("source_sha256") and line["source_sha256"] not in [f["sha256"] for f in man["source"]["files"] if f["role"] == "map"]:
        bad.append("made from another file than the list says")
    if line.get("host_stripped", True) is not True:
        bad.append("the list says its level is not empty")
    return bad


class Slot:
    """with Slot(...) as s: s.home and s.work are empty and nobody else builds this map. s.good = True: the build is clean.
    The last clean build is kept in <work>.before until the next clean one is there; a build that breaks off puts it back"""
    good = False

    def __init__(self, reg, e, log=print):
        self.reg, self.claim = os.path.abspath(reg), e
        self.home, self.id, self.log = folder(reg, e), e["host_map_id"], log
        self.out = os.path.dirname(self.home)
        self.work = os.path.join(self.out, "_work", self.id)
        self.before, self.open = self.work + ".before", self.work + ".unfinished"      # .unfinished: what lies in home is no clean build, also after a crash

    def _clear(self, p):
        """a folder of an earlier build of this same map goes; any other one stops the build"""
        if not os.path.lexists(p):
            return
        self._ours(p)
        shutil.rmtree(p)

    def _ours(self, p):
        q, mark = os.path.abspath(p), os.path.join(p, MARK)
        said = ""
        if os.path.isfile(mark):
            with open(mark, encoding="utf-8") as f:
                said = f.read().strip()
        if os.path.islink(p) or os.path.isjunction(p) or not q.startswith(os.path.join(os.path.abspath(self.out), "")) or said != self.id:
            raise PortError("%s was not made by this tool for %s. It is not touched: move it away or take another --out" % (p, self.id))

    def __enter__(self):
        os.makedirs(os.path.join(self.out, "_work"), exist_ok=True)
        self.lock = open(os.path.join(self.out, "_work", self.id + ".lock"), "a+b")
        if not _hold(self.lock, 0):
            self.lock.close()
            raise PortError("%s is being built right now" % self.id)
        try:
            with _locked(self.reg):
                still_free(self.reg, self.claim)                 # whoever had the lock before may have been another map
            if self._full():
                self._ours(self.home)
                if os.path.isfile(self.open):
                    self._clear(self.home)                       # a failed one never takes the place of the last clean one
                else:
                    self._clear(self.before)
                    os.replace(self.home, self.before)
                    self.log("the last build of %s is kept in %s" % (self.id, self.before))
            with open(self.open, "w", encoding="utf-8") as f:
                f.write(self.id + "\n")
            self._clear(self.work)
            for p in (self.home, self.work):
                os.makedirs(p, exist_ok=True)
                with open(os.path.join(p, MARK), "w", encoding="utf-8") as f:
                    f.write(self.id + "\n")
        except BaseException:
            self._back()
            self.lock.close()
            raise
        return self

    def _full(self):
        return os.path.lexists(self.home) and bool(os.listdir(self.home))

    def _back(self):
        """a build broke off: the last clean one stands in its place again. Never hides why it broke off.
        An empty place needs it too: the clean one was moved away, but the mark could not be written any more"""
        try:
            if os.path.isdir(self.before) and (os.path.isfile(self.open) or not self._full()):
                if self._full():
                    self._clear(self.home)
                elif os.path.isdir(self.home):
                    os.rmdir(self.home)
                if os.path.isfile(self.open):                    # first the mark: a clean one in its place is never marked, whatever stops this
                    os.remove(self.open)
                os.replace(self.before, self.home)
                self.log("the last clean build of %s is back in its place" % self.id)
        except (OSError, PortError) as e:
            self.log("the last clean build of %s is still in %s: %s" % (self.id, self.before, e))

    def __exit__(self, kind, *a):
        try:
            if kind:
                self._back()
            elif self.good:
                os.remove(self.open)
        finally:
            self.lock.close()
