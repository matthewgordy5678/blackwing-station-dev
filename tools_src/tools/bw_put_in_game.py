"""Put it in the game: one safe way for every maker (12-25, owner: "have the tool put it in the game as well ... all the tools").

    import bw_put_in_game
    @bw_put_in_game.guard("Gum Maker")
    def write_to_mod(data, log=print): ...

A guarded function
  - does not start while BO7 or the Kronos launcher is open, and only one tool writes at a time;
  - has every file it writes under cod25/kronos saved the moment before it is written (Python tells us about each open, copy,
    rename and delete, so a tool can not forget one);
  - gets its script packed into the bundles the game loads when it only wrote the source (Kronos never reads gsc_src);
  - is put back as a whole when it fails half way or says it failed;
  - asks first when it would throw away much of a file that is in the game now (another tool or agent worked on it);
  - can be undone from every tool's window (In the game > Undo). A file somebody changed since is never overwritten.

Nothing is deleted: a file that was new goes into the backup folder on undo. Zone packs (.ff) are for the map, gun and operator tools,
which have their own undo; here they are only named. Files only, the game is never started.

    py -3.12 tools/bw_put_in_game.py list
    py -3.12 tools/bw_put_in_game.py undo <id>        (a person has to type yes)"""
import contextlib
import datetime
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths  # noqa: E402

ZONES = (".ff", ".xpak", ".sabs", ".sabl")
TEXT = (".gsc", ".lua", ".json", ".csc", ".txt", ".str")
BIG = 64 << 20
LOST = 120                       # so many lines gone from one file, and more than a tenth of it: ask
STATE = "@packer/state.json"
CLOSED = "Close BO7 and the Kronos launcher first. Nothing was changed."
KEEP = threading.local()         # our own copying is not recorded
_now = [None]                    # the write that is going on
_hooked = [False]


class Stop(Exception):
    pass


# ------------------------------------------------------------------------------------------------ small things
def kronos():
    return os.path.normcase(os.path.realpath(os.environ.get("BW_PIG_KRONOS") or bw_paths.kronos()))


def state_file():
    """the packer's own notes (which bundle was made from what): they belong to the bundles, so they go back with them"""
    return os.path.join(os.environ.get("BW_PIG_WORKBENCH") or bw_paths.workbench(), "data", "gsc_bundles", "state.json")


def place(root, rel):
    return state_file() if rel == STATE else os.path.join(root, rel)


def store():
    return os.environ.get("BW_PIG_STORE") or os.path.join(bw_paths.backups(), "put_in_game")


def busy():
    """names of the game programs that are open"""
    if os.environ.get("BW_PIG_KRONOS"):                     # a copy of the game (tests)
        return [x for x in os.environ.get("BW_PIG_BUSY", "").split(",") if x]
    if os.name != "nt":
        return []
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
    if not out.strip():
        raise Stop("Windows did not say which programs are open, so nothing was changed. Try again.")
    return [n for n in ("cod25", "kronoslauncher") if '"' + n in out]


def data(p):
    with open(p, "rb") as fh:
        return fh.read()


def sha(p):
    if not os.path.isfile(p):
        return None
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def write(p, b):
    """into the same file (a second name of it stays the same file)"""
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "r+b" if os.path.isfile(p) else "wb") as fh:
        fh.write(b)
        fh.truncate()


def jwrite(p, d):
    with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.replace(p + ".tmp", p)


@contextlib.contextmanager
def quiet():
    was, KEEP.on = getattr(KEEP, "on", False), True
    try:
        yield
    finally:
        KEEP.on = was


class Turn:
    """one writer at a time on this PC; Windows gives the place back when a program dies"""

    def __enter__(self):
        os.makedirs(store(), exist_ok=True)
        self.fh = open(os.path.join(store(), "turn.lock"), "a+b")
        if os.name == "nt":
            import msvcrt
            self.fh.seek(0)
            end = time.time() + float(os.environ.get("BW_PIG_WAIT", 60))
            while True:
                try:
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.time() > end:
                        self.fh.close()
                        raise Stop("Another Blackwing tool is putting something in the game right now. Try again when it is done.") from None
                    time.sleep(.5)
                    self.fh.seek(0)
        return self

    def __exit__(self, *_e):
        self.fh.close()


# ------------------------------------------------------------------------------------------------ what a tool writes
class Write:
    def __init__(self, tool, folder=None):
        self.tool, self.root, self.files, self.zones, self.bundler, self.lock = tool, kronos(), {}, set(), False, threading.RLock()
        self.trees = set()                                     # folders a program without a guard may write new files into

        self.dir, self.id = folder, None
        if folder:                                             # a program that a guarded tool started: into the same backup
            return
        base = os.path.join(store(), datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        self.dir, n = base, 2
        while True:
            try:
                os.makedirs(self.dir)
                break
            except FileExistsError:
                self.dir, n = "%s_%d" % (base, n), n + 1
        self.id = os.path.basename(self.dir)

    def rel(self, p):
        try:
            a = os.path.abspath(os.fsdecode(p))
            q = os.path.normcase(os.path.realpath(a))
        except (TypeError, ValueError, OSError):
            return None
        if q == os.path.normcase(os.path.realpath(state_file())):
            return STATE
        if not q.startswith(self.root + os.sep):
            return None
        real = os.path.realpath(a)
        return real[len(self.root) + 1:].replace(os.sep, "/")

    def before(self, p):
        """keep the file as it is, once, before it changes"""
        rel = self.rel(p)
        if rel is None:
            return
        k = rel.lower()
        with self.lock, quiet():
            self.merge()
            if k in self.files or k in self.zones:
                return
            f = place(self.root, rel)
            if os.path.isdir(f):
                return
            if k.endswith(ZONES) or os.path.isfile(f) and os.path.getsize(f) > BIG:
                self.zones.add(k)
                return
            rec = {"path": rel, "was": None}
            if os.path.isfile(f):
                keep = os.path.join(self.dir, "was", rel)
                if not os.path.isfile(keep):                    # else the tool or its child saved it before
                    write(keep, data(f))
                    t = os.stat(f)
                    os.utime(keep, ns=(t.st_atime_ns, t.st_mtime_ns))
                rec["was"], rec["kept"] = sha(keep), "was/" + rel
            self.files[k] = rec

    def merge(self):
        """what the programs we started have written"""
        if self.id is None:
            return
        for n in os.listdir(self.dir):
            if n.startswith("child_") and n.endswith(".json"):
                p = os.path.join(self.dir, n)
                d = json.loads(data(p))
                os.replace(p, p + ".read")
                for k, r in d["files"].items():
                    self.files.setdefault(k, r)
                self.zones |= set(d["zones"])
                self.trees |= set(d.get("trees", []))
                self.bundler = self.bundler or d["bundler"]

    def tree(self, p):
        """all that is there is kept now, so a file that is there later and not on the list is new"""
        self.trees.add(p)
        for a, _d, fs in os.walk(p):
            for f in fs:
                self.before(os.path.join(a, f))

    def child(self, args):
        """gsc_bundle.py install runs as a program of its own: keep all it may touch"""
        t = args if isinstance(args, str) else " ".join(str(x) for x in args or ())
        packs = "gsc_bundle" in t and "install" in t
        if packs or "weapon_build" in t and "--apply" in t:    # programs that do not tell us what they write
            self.bundler = True
            m = os.path.join(self.root, "mods", "blackwing_menu")
            if not packs:
                self.tree(os.path.join(m, "lua"))
            self.tree(os.path.join(m, "gsc_src"))
            self.tree(os.path.join(m, "scripts"))
            self.before(state_file())

    def changed(self):
        out = []
        with self.lock, quiet():
            self.merge()
            for t in self.trees:
                for a, _d, fs in os.walk(t):
                    for f in fs:
                        rel = self.rel(os.path.join(a, f))
                        if rel and rel.lower() not in self.files and rel.lower() not in self.zones:
                            self.files[rel.lower()] = {"path": rel, "was": None}
        for r in self.files.values():
            now = sha(place(self.root, r["path"]))
            if now != r["was"]:
                out.append(dict(r, now=now))
        return out

    def back(self):
        """everything as it was; the list of files that did not go back"""
        left = []
        with quiet():
            for r in self.changed():
                try:
                    _restore(self.root, self.dir, r)
                except OSError as e:
                    left.append("%s (%s)" % (r["path"], e))
        return left

    def lost(self):
        """[(file, lines that would go, lines in it)] for texts that lose much of what is in the game"""
        out = []
        for r in self.changed():
            if r["path"] == STATE or not r["path"].lower().endswith(TEXT) or not r["was"] or not r["now"] or "/scripts/zm_bwb_" in r["path"].lower():
                continue
            a = data(os.path.join(self.dir, r["kept"])).decode("utf-8", "replace").splitlines()
            b = data(place(self.root, r["path"])).decode("utf-8", "replace").splitlines()
            have = {}
            for x in b:
                have[x.strip()] = have.get(x.strip(), 0) + 1
            n = 0
            for x in a:
                x = x.strip()
                if have.get(x, 0) > 0:
                    have[x] -= 1
                elif x:
                    n += 1
            if n >= LOST and n * 10 > len(a):
                out.append((r["path"], n, len(a)))
        return out


_NO_KEY = object()          # a key that is not there at all, which is not the same as a key whose value is null


def _merge(was, now, cur):
    """what this one change did to the packer's notes goes back, what later packings wrote stays"""
    if cur == now:
        return was
    if isinstance(was, dict) and isinstance(now, dict) and isinstance(cur, dict):
        out = {}
        for k in list(cur) + [k for k in was if k not in cur]:
            w, n, c = was.get(k, _NO_KEY), now.get(k, _NO_KEY), cur.get(k, _NO_KEY)
            v = _merge(w, n, c)
            if v is not _NO_KEY:
                out[k] = v
        return out
    return cur


def _notes_back(folder, r):
    """Prepare the merge before undo touches any files. Keep later packings."""
    try:
        if sha(state_file()) == r["now"]:
            return None  # No later packing. Restore the original file byte for byte.
        after = data(os.path.join(folder, "state_after.json"))
        if hashlib.sha256(after).hexdigest() != r["now"]:
            raise ValueError("state_after.json does not match the saved change")
        was = json.loads(data(os.path.join(folder, r["kept"]))) if r["was"] else {}
        now, cur = json.loads(after), json.loads(data(state_file()))
        if not all(isinstance(notes, dict) for notes in (was, now, cur)):
            raise ValueError("expected JSON objects in the saved and current notes")
        return json.dumps(_merge(was, now, cur), indent=1).encode("utf-8")
    except (OSError, ValueError) as e:
        raise Stop("Not undone, nothing was changed. Cannot restore packer notes: %s" % e) from e


def _restore(root, folder, r):
    f = place(root, r["path"])
    if r["was"]:
        write(f, data(os.path.join(folder, r["kept"])))
        if sha(f) != r["was"]:
            raise OSError("not the same after writing")
        # the old time comes back too, so Kronos does not compile an old script again. Not when its compiled file was made after this change
        c = os.path.join(os.path.dirname(f), "compiled", os.path.splitext(os.path.basename(f))[0] + ".gscc")
        if not (f.lower().endswith(".gsc") and os.path.isfile(c) and os.path.getmtime(c) >= os.path.getctime(folder)):
            t = os.stat(os.path.join(folder, r["kept"]))
            os.utime(f, ns=(t.st_atime_ns, t.st_mtime_ns))
    elif os.path.isfile(f):                                   # it was new: into the backup folder, never deleted
        d = os.path.join(folder, "new", r["path"])
        os.makedirs(os.path.dirname(d), exist_ok=True)
        n, e = 2, d
        while os.path.exists(e):
            e, n = "%s.%d" % (d, n), n + 1
        shutil.move(f, e)


def _hook(event, args):
    w = _now[0]
    if w is None or getattr(KEEP, "on", False):
        return
    try:
        if event == "open":
            p, mode, flags = args
            if isinstance(p, (str, bytes, os.PathLike)) and (
                    any(c in mode for c in "wax+") if isinstance(mode, str) else bool((flags or 0) & (os.O_WRONLY | os.O_RDWR))):
                w.before(p)
        elif event in ("os.rename", "shutil.move"):
            for p in args[:2]:
                if os.path.isdir(p):
                    w.tree(p)
                else:
                    w.before(p)
        elif event in ("shutil.copyfile", "_winapi.CopyFile2", "os.link", "os.symlink"):
            w.before(args[1])
        elif event in ("os.remove", "os.truncate"):
            w.before(args[0])
        elif event == "shutil.rmtree":
            w.tree(args[0])
        elif event == "subprocess.Popen":
            w.child(args[1])
    except Stop:
        raise
    except Exception as e:  # noqa: BLE001 - a file that can not be kept must not be written
        raise OSError("The file could not be saved first, so it is not written: %s" % e) from e


# ------------------------------------------------------------------------------------------------ the guard
def said_yes(r):
    """what a tool's own answer means: True/False, (True, text), {'ok': True}, None = nothing said"""
    if isinstance(r, tuple) and r:
        r = r[0]
    if isinstance(r, dict):
        r = r.get("ok", True)
    return r is not False


def ask(text):
    """yes/no from any thread of a window; without a window nobody can answer = no"""
    if os.environ.get("BW_PIG_ANSWER") and os.environ.get("BW_PIG_KRONOS"):      # only on a copy of the game (tests)
        return os.environ["BW_PIG_ANSWER"] == "yes"
    tk = sys.modules.get("tkinter")
    if (tk is not None and getattr(tk, "_default_root", None) is not None or os.environ.get("BW_WINDOW") == "1") and os.name == "nt":
        import ctypes
        return ctypes.windll.user32.MessageBoxW(None, text, "Blackwing: put it in the game", 0x4 | 0x30 | 0x100 | 0x40000) == 6
    return False


def pack(log):
    """the bundles the game loads, out of the sources"""
    if os.environ.get("BW_PIG_KRONOS"):
        return _test_pack[0](log)
    from bw_put_script import python, BUNDLER, LONG, NOWIN
    log("Packing the scripts the game loads: 1 to 6 minutes ...")
    p = subprocess.run(python() + ["-I", "-B", BUNDLER, "install"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=LONG, creationflags=NOWIN)
    return p.returncode == 0, ((p.stdout or "") + (p.stderr or "")).strip()[-500:]


_test_pack = [lambda log: (True, "")]


def no_place():
    """{scripts Kronos would leave out without a word: 4 MB and 64 places for all mods together}, or None when it can not be told"""
    try:
        import gsc_pool_check as Q
        with quiet():
            r = Q.predict(kronos())
            if r["refused"] and r["estimates"]:                # never say no because of a guess
                r = Q.predict(kronos(), compile_missing=True)
        return {"%s of %s" % (x["file"], x["source"]) for x in r["refused"]}, r["over_by"]
    except Exception:  # noqa: BLE001
        return None


def _refused(shape, text):
    if shape == "tuple":
        return False, text
    if shape == "bool":
        return False
    if shape == "dict":
        return {"ok": False, "problem": text, "error": text, "errors": [text], "steps": [], "warnings": [], "changed": [], "applied": False,
                "backup": None, "written": [], "problems": [text]}
    raise Stop(text)


def elsewhere(fn):
    """the tool works on a copy of the game folder (its own tests): that is not the game"""
    k = fn.__globals__.get("KRONOS")
    return isinstance(k, str) and os.path.normcase(os.path.realpath(k)) != kronos()


def guard(tool, shape=None, when=None, log="log", good=said_yes, tell=None):
    """shape: how the function says no ('tuple', 'bool', 'dict' or a function(text)); None = an error is raised.
    when(*args, **kw): is this call one that writes? (a check-only call is left alone)
    tell(args, kw) -> the function that shows a line to the user; else the argument called log, or the first function among the arguments"""
    def deco(fn):
        @functools.wraps(fn)
        def inner(*a, **kw):
            if when is not None and not when(*a, **kw) or _now[0] is not None or elsewhere(fn):
                return fn(*a, **kw)
            name = tool(a, kw) if callable(tool) else tool
            if os.environ.get("BW_PIG_INSIDE"):
                return _child(name, fn, a, kw)
            show = tell(a, kw) if tell else kw.get(log) if callable(kw.get(log)) else next((x for x in a if callable(x)), print)
            no = shape if callable(shape) else functools.partial(_refused, shape)
            try:
                with Turn():
                    if busy():
                        show(CLOSED)
                        return no(CLOSED)
                    return _run(name, fn, a, kw, show, no, good)
            except Stop as e:
                show(str(e))
                return no(str(e))
        inner.unguarded = fn
        return inner
    return deco


def _listen():
    if not _hooked[0]:
        sys.addaudithook(_hook)
        _hooked[0] = True


def _child(tool, fn, a, kw):
    """inside a tool that is guarded itself: only save and tell, that tool packs, puts back and writes the one line"""
    _listen()
    w = _now[0] = Write(tool, os.environ["BW_PIG_INSIDE"])
    try:
        return fn(*a, **kw)
    finally:
        _now[0] = None
        jwrite(os.path.join(w.dir, "child_%d_%d.json" % (os.getpid(), id(w))), {"files": w.files, "zones": sorted(w.zones), "bundler": w.bundler, "trees": sorted(w.trees)})


def _run(tool, fn, a, kw, tell, no, good):
    _listen()
    w, full = Write(tool), no_place()

    def undo_all(text):
        left = w.back()
        text += "  Everything is back as it was." if not left else "  NOT BACK: %s. The old files are in %s." % ("; ".join(left), w.dir)
        _note(w, "put back", text)
        return text
    _now[0] = w
    os.environ["BW_PIG_INSIDE"] = w.dir
    try:
        try:
            r = fn(*a, **kw)
        except BaseException:
            _now[0] = None
            tell(undo_all("It stopped half way."))
            raise
        ch = w.changed()
        if not good(r):
            _now[0] = None
            if ch:
                tell(undo_all("It did not work."))
            return r
        lost = w.lost()
        if lost:
            t = "\n".join("%s: %d of %d lines would go" % x for x in lost)
            if not ask("This takes out a lot that is in the game now. Another tool or agent may have made it:\n\n%s\n\n"
                       "Put yours in anyway? (No = the game stays as it was. Undo brings the old one back later.)" % t):
                _now[0] = None
                t = undo_all("Not put in, it would take out a lot that is in the game now: " + t.replace("\n", "; ") + ".")
                tell(t)
                return no(t)
        low = [x["path"].lower() for x in ch]
        if any(x.startswith("mods/blackwing_menu/gsc_src/") for x in low) and not w.bundler:
            w.child(["gsc_bundle", "install"])
            try:
                ok, said = pack(tell)
            except Exception as e:  # noqa: BLE001
                ok, said = False, str(e)
            if not ok:
                _now[0] = None
                t = undo_all("The scripts could not be packed: %s" % said)
                tell(t)
                return no(t)
        now = no_place() if any(x["path"].lower().endswith((".gsc", ".gscc")) or x["path"].lower() == "mods.json" for x in w.changed()) else None
        if now and now[0] - (full[0] if full else set()):
            _now[0] = None
            t = undo_all("There is no room for it: Kronos holds 4 MB of scripts for all mods together, and %s bytes too many are in now. The game would leave out: %s. "
                         "Switch a mod off that you do not need, then try again." % (f"{now[1]:,}", ", ".join(sorted(now[0]))))
            tell(t)
            return no(t)
    finally:
        _now[0] = None
        os.environ.pop("BW_PIG_INSIDE", None)
    ch = w.changed()
    if not ch and not w.zones and not w.files:
        with contextlib.suppress(OSError):
            os.rmdir(w.dir)                                   # nothing was kept: no empty folder
    if ch or w.zones:
        if any(x["path"] == STATE and x["now"] for x in ch):
            with quiet():
                write(os.path.join(w.dir, "state_after.json"), data(state_file()))
        _note(w, "in the game", "", ch)
        tell("In the game: %d files. Undo: menu In the game > Undo (backup %s)." % (len(ch), w.dir))
    return r


def _note(w, state, text="", files=()):
    with quiet():
        jwrite(os.path.join(w.dir, "PUT.json"), {"id": w.id, "tool": w.tool, "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "state": state,
                                                "text": text, "kronos": w.root, "files": list(files), "zones": sorted(w.zones)})


# ------------------------------------------------------------------------------------------------ undo
def writes():
    """newest first; only the ones that are in the game or were taken out again"""
    out = []
    if os.path.isdir(store()):
        for n in sorted(os.listdir(store()), reverse=True):
            try:
                d = json.loads(data(os.path.join(store(), n, "PUT.json")))
            except (OSError, ValueError):
                continue
            if d.get("state") != "put back" and d.get("kronos") == kronos():
                out.append(d)
    return out


def why_not(rec):
    """[] or the reasons why this write can not be undone now"""
    if rec["state"] != "in the game":
        return ["It is out already."]
    out, newer = [], [d for d in writes() if d["id"] > rec["id"] and d["state"] == "in the game"]
    for r in rec["files"]:
        if r["path"] == STATE or sha(os.path.join(kronos(), r["path"])) == r["now"]:       # the packer's notes change with every packing
            continue
        by = next((d for d in newer if any(x["path"].lower() == r["path"].lower() for x in d["files"])), None)
        out.append("%s: %s" % (r["path"], "undo %s of %s first" % (by["tool"], by["time"]) if by else "somebody changed it after that, and undo never throws away newer work"))
    return out


def undo(ident, log=print):
    with Turn(), quiet():
        if busy():
            raise Stop(CLOSED)
        rec = next((d for d in writes() if d["id"] == ident), None)
        if rec is None:
            raise Stop("There is no such change.")
        no = why_not(rec)
        if no:
            raise Stop("Not undone, nothing was changed:\n" + "\n".join(no[:8]))
        folder, root = os.path.join(store(), ident), kronos()
        notes = None
        for r in rec["files"]:                                # all of the saved files must be whole before the first one goes back
            if r["was"] and sha(os.path.join(folder, r["kept"])) != r["was"]:
                raise Stop("Not undone, nothing was changed: the saved copy of %s is damaged." % r["path"])
            if r["path"] == STATE:
                notes = _notes_back(folder, r)
        now = {r["path"]: data(place(root, r["path"])) for r in rec["files"] if r["now"] and os.path.isfile(place(root, r["path"]))}
        try:
            for r in sorted(rec["files"], key=lambda r: r["path"].lower().endswith(".gsc")):       # a script after its compiled file
                if r["path"] == STATE and notes is not None:
                    write(state_file(), notes)
                else:
                    _restore(root, folder, r)
        except OSError as e:
            for p, b in now.items():
                write(place(root, p), b)
            raise Stop("Not undone, the game is as it was: %s" % e) from e
        rec.update(state="taken out", out=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        jwrite(os.path.join(folder, "PUT.json"), rec)
    log("Undone: %s of %s, %d files are as before." % (rec["tool"], rec["time"], len(rec["files"])))
    return rec


# ------------------------------------------------------------------------------------------------ the window part
def menu(root, bar=None):
    """the menu 'In the game' of a tool's window"""
    import tkinter as tk
    m = bar if bar is not None else tk.Menu(root, tearoff=0)
    sub = tk.Menu(m, tearoff=0)
    sub.add_command(label="Undo the last change ...", command=lambda: window(root, True))
    sub.add_command(label="What the tools put in ...", command=lambda: window(root))
    m.add_cascade(label="In the game", menu=sub)
    return m


def press(root, what, work, say, done=None):
    """the button 'Put it in the game': ask, work(log) in the background -> (True/False, text), tell. say(text) shows a line"""
    import queue
    from tkinter import messagebox
    if getattr(root, "_pig_busy", False):
        return
    if busy():
        messagebox.showwarning("Put it in the game", CLOSED, parent=root)
        return
    if not messagebox.askyesno("Put it in the game", "Put %s in the game?\n\nThe old files are saved first. Undo: menu In the game." % what, parent=root):
        return
    root._pig_busy, q = True, queue.Queue()

    def run():
        try:
            r = work(lambda s: q.put((None, str(s))))
        except Exception as e:  # noqa: BLE001 - shown to the user
            r = False, "%s" % e
        q.put((bool(r[0]), str(r[1])))

    def look():
        try:
            while True:
                ok, s = q.get_nowait()
                say(s)
                if ok is not None:
                    root._pig_busy = False
                    if done:
                        done(ok)
                    (messagebox.showinfo if ok else messagebox.showwarning)(
                        "Put it in the game", ("It is in the game. It has not been played yet." if ok else "It is NOT in the game.\n\n" + s[-700:]), parent=root)
                    return
        except queue.Empty:
            root.after(150, look)
    say("Putting %s in the game ..." % what)
    threading.Thread(target=run, daemon=True).start()
    look()


def window(root, last=False):
    import tkinter as tk
    from tkinter import messagebox, ttk
    title = "In the game"
    rows = writes()
    on = [d for d in rows if d["state"] == "in the game"]
    if not on and (last or not rows):
        messagebox.showinfo(title, "Nothing to undo: no tool has put something in the game this way yet.", parent=root)
        return None

    def take(d, parent, done=None):
        no = why_not(d)
        if no:
            messagebox.showwarning(title, "This can not be undone now:\n\n" + "\n".join(no[:8]), parent=parent)
            return False
        if not messagebox.askyesno(title, "Undo this change?\n\n%s, %s, %d files. The old files come back." % (d["tool"], d["time"], len(d["files"])), parent=parent):
            return False
        if getattr(root, "_pig_busy", False):
            return False
        import queue
        root._pig_busy, q = True, queue.Queue()

        def run():
            try:
                undo(d["id"], lambda s: None)
                q.put("")
            except Exception as e:  # noqa: BLE001 - shown to the user
                q.put(str(e) or type(e).__name__)

        def look():
            try:
                bad = q.get_nowait()
            except queue.Empty:
                root.after(100, look)
                return
            root._pig_busy = False
            over = parent if parent.winfo_exists() else root
            (messagebox.showwarning if bad else messagebox.showinfo)(title, bad or "Undone. The game is as it was before that change.", parent=over)
            if done and not bad and parent.winfo_exists():
                done()
        threading.Thread(target=run, daemon=True).start()
        look()
        return True
    if last:
        take(on[0], root)
        return None
    w = tk.Toplevel(root)
    w.title("Blackwing: what the tools put in the game")
    w.geometry("760x380")
    mid = ttk.Frame(w)
    t = ttk.Treeview(mid, columns=("time", "tool", "files", "state"), show="headings", selectmode="browse")
    for c, n, wd in (("time", "When", 150), ("tool", "Tool", 250), ("files", "Files", 70), ("state", "Now", 160)):
        t.heading(c, text=n)
        t.column(c, width=wd, anchor="w")
    foot = ttk.Frame(w)
    foot.pack(side="bottom", fill="x", padx=10, pady=8)
    mid.pack(fill="both", expand=True, padx=10, pady=(10, 0))
    sb = ttk.Scrollbar(mid, command=t.yview)
    t.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    t.pack(side="left", fill="both", expand=True)

    def fill():
        t.delete(*t.get_children())
        for d in writes()[:200]:
            t.insert("", "end", iid=d["id"], values=(d["time"], d["tool"], len(d["files"]), d["state"]))

    def go():
        s = t.selection()
        d = next((x for x in writes() if s and x["id"] == s[0]), None)
        if d is None:
            messagebox.showinfo(title, "Pick a line first.", parent=w)
        else:
            take(d, w, fill)
    ttk.Button(foot, text="Undo this change", command=go).pack(side="left")
    ttk.Button(foot, text="Close", command=w.destroy).pack(side="right")
    fill()
    w.tree, w.go = t, go
    return w


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] == ["list"]:
        for d in writes():
            print("%s  %-28s %4d files  %s" % (d["id"], d["tool"], len(d["files"]), d["state"]))
        return 0
    if a[:1] == ["undo"] and len(a) == 2:
        if not (sys.stdin and sys.stdin.isatty()) or input("Undo %s? Type yes: " % a[1]).strip().lower() != "yes":
            print("Nothing was changed: a person has to say yes at the keyboard.")
            return 1
        try:
            undo(a[1])
        except Stop as e:
            print(e)
            return 1
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
