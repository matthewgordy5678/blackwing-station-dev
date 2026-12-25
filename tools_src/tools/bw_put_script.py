"""One script source into the mod, the safe way (12-22), for every maker that writes one: BO7 must be closed, the old source is backed up,
the bundles the game loads are packed again (that takes minutes, so it is not cut off), and when that fails the old source comes back.

    ok, text = put(staged_file, "zm_blackwing_weapons.gsc", "classmaker", log)"""
import datetime
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BUNDLER = os.path.join(HERE, "gsc_bundle.py")
LONG = 3600
NAMES = {"classmaker": "Class Maker", "roundmaker": "Round Maker", "enemymaker": "Enemy Maker", "scripts": "Kronos Merge"}


def game_open():
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", creationflags=NOWIN).stdout
    except OSError:
        return False
    return '"cod25' in out.lower()


def python():
    """a Python that can run a script; an EXE is none"""
    if getattr(sys, "frozen", False):
        from map_port import packed
        return packed.python()
    exe = sys.executable
    return [exe[:-len("pythonw.exe")] + "python.exe" if exe.lower().endswith("pythonw.exe") else exe]


def sha(p):
    if not os.path.isfile(p):
        return None
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def record(folder, name, tool, script):
    """what this backup folder is for; last_write() reads it"""
    with open(os.path.join(folder, "WRITE.json"), "w", encoding="utf-8") as fh:
        json.dump({"script": name, "tool": tool, "sha": sha(script), "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, fh, indent=1)


def undone(folder, why=""):
    with open(os.path.join(folder, "UNDONE.txt"), "w", encoding="utf-8") as fh:
        fh.write(why or datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))


def last_write(live, name, backups):
    """(folder of the write that put the script there that is in the mod now, "") or (None, why there is nothing to undo).
    A backup is only used when the script in the mod is still the one written then: an old backup never replaces somebody's newer work"""
    now, found = sha(live), []
    for w in glob.glob(os.path.join(backups, "*", "WRITE.json")):
        d = os.path.dirname(w)
        if os.path.isfile(os.path.join(d, "UNDONE.txt")):
            continue
        try:
            with open(w, encoding="utf-8") as fh:
                r = json.load(fh)
        except (OSError, ValueError):
            continue
        if r.get("script") == name:
            found.append((str(r.get("time")), os.path.getmtime(w), d, r.get("sha")))
    hit = [x for x in sorted(found) if now and x[3] == now]
    if hit:
        return hit[-1][2], ""
    return None, ("The script in the game was changed by something else since the last write, so nothing was undone." if found and now else
                  "There is no write to undo.")


class Turn:
    """one writer at a time, from the backup to the end of the packing: else a second one backs up the first one's file, and when packing fails
    each puts the other's work away. Windows gives the lock back when a program ends or dies"""

    def __init__(self, folder, log):
        self.path, self.log = os.path.join(folder, "put_script.lock"), log

    def __enter__(self):
        if os.name == "nt":
            import msvcrt
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self.fh, told = open(self.path, "a+b"), False
            while True:
                try:
                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if not told:
                        self.log("Waiting: another tool is writing a script right now ...")
                    told = True
                    time.sleep(1)

    def __exit__(self, *_e):
        if os.name == "nt":
            self.fh.close()


import bw_put_in_game  # noqa: E402


def _in_the_game(staged, name, tag, log=print, kronos=None, backups=None):
    """My operator has an undo of its own; another folder is a test copy"""
    return tag != "my_operator" and (not kronos or os.path.normcase(os.path.realpath(kronos)) == bw_put_in_game.kronos())


@bw_put_in_game.guard(lambda a, k: NAMES.get(a[2] if len(a) > 2 else k.get("tag"), "Script"), "tuple", when=lambda *a, **k: _in_the_game(*a, **k))
def put(staged, name, tag, log=print, kronos=None, backups=None):
    import bw_paths
    with Turn(backups or bw_paths.backups(), log):
        return _put(staged, name, tag, log, kronos, backups)


def _put(staged, name, tag, log, kronos, backups):
    import bw_paths
    if game_open():
        return False, "Close BO7 first: nothing was written into the mod."
    live = os.path.join(kronos or bw_paths.kronos(), "mods", "blackwing_menu", "gsc_src", name)
    old = os.path.join(backups or bw_paths.backups(), datetime.datetime.now().strftime("%m%d_%H%M%S_") + tag)
    base, n = old, 2
    while os.path.exists(old):                                      # two writes in one second
        old, n = "%s_%d" % (base, n), n + 1
    os.makedirs(old)
    was = os.path.isfile(live)
    if was:
        shutil.copy2(live, os.path.join(old, name))
    record(old, name, tag, staged)
    os.makedirs(os.path.dirname(live), exist_ok=True)
    shutil.copy2(staged, live)
    log("Packing the scripts the game loads: 1 to 6 minutes, longer when another build is running ...")
    try:
        p = subprocess.run(python() + ["-I", "-B", BUNDLER, "install"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=LONG, creationflags=NOWIN)
        ok, said = p.returncode == 0, ((p.stdout or "") + (p.stderr or "")).strip()[-500:]
    except Exception as e:  # noqa: BLE001
        ok, said = False, str(e)
    if ok:
        return True, "%s is in the game (backup %s)." % (name, old)
    if was:
        shutil.copy2(os.path.join(old, name), live)
    else:
        os.remove(live)
    undone(old, "the bundles could not be packed: the old source came back by itself")
    return False, "The scripts could not be packed, so the old %s is back: %s" % (name, said)
