r"""edit_lock.py - cooperative edit locks so several AIs / tools don't edit the same file at once (12-01).

Who uses it: Claude, Kilo, AbacusAI, Codex, Cline, the Map Maker and any other tool. Protocol in docs\EDIT_LOCKS.md.
Cooperative = nothing is enforced by Windows; a lock only works if every editor asks first.

Lock files live in data\locks\ (one small JSON file per locked file):
    {"path", "owner", "pid", "host", "acquired", "acquired_ts", "expires", "expires_ts", "ttl", "note"}
A lock is STALE once its ttl (default 1800 s = 30 min) has run out; anyone may then take it over.

API (standard library only):
    acquire(path, owner, ttl=1800, wait=0, note="", lock_dir=None) -> True / False
        True also when `owner` already holds it (the lock is refreshed). wait = seconds to keep retrying.
    release(path, owner, force=False, lock_dir=None) -> True / False (False = someone else holds it)
    refresh(path, owner, ttl=1800, lock_dir=None) -> True / False
    who_has(path, lock_dir=None) -> None or the lock dict (+ "stale": bool, "lock_file")
    status(lock_dir=None) -> [lock dicts]       clear_stale(lock_dir=None) -> [removed lock dicts]
    with lock(path, owner, ttl=1800, wait=30): ...   (raises LockBusy if another owner holds it)

CLI:
    py -3.12 tools\edit_lock.py status
    py -3.12 tools\edit_lock.py acquire <file> --owner Kilo [--ttl 1800] [--wait 0] [--note "..."]
    py -3.12 tools\edit_lock.py release <file> --owner Kilo [--force]
    py -3.12 tools\edit_lock.py who <file>
    py -3.12 tools\edit_lock.py clear-stale
Exit code 0 = done, 1 = busy / not yours, 2 = usage error.
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import socket
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK_DIR = os.path.join(ROOT, "data", "locks")
DEFAULT_TTL = 1800


class LockBusy(Exception):
    """raised by lock() when another owner holds the file"""

    def __init__(self, path, info):
        self.path, self.info = path, info
        who = (info or {}).get("owner", "?")
        until = (info or {}).get("expires", "?")
        super().__init__("%s is locked by %s until %s" % (path, who, until))


def _dir(lock_dir):
    return lock_dir or LOCK_DIR


def _norm(path):
    return os.path.normcase(os.path.abspath(path))


def lock_file_for(path, lock_dir=None):
    """data\\locks\\<readable name>_<8 hex>.lock - readable for humans, hash keeps different folders apart"""
    full = _norm(path)
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(full))[:60] or "file"
    h = hashlib.sha1(full.encode("utf-8")).hexdigest()[:8]
    return os.path.join(_dir(lock_dir), "%s_%s.lock" % (base, h))


def _iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(lf):
    try:
        with open(lf, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _with_state(info, lf, now=None):
    now = time.time() if now is None else now
    info = dict(info)
    info["lock_file"] = lf
    info["stale"] = float(info.get("expires_ts", 0) or 0) <= now
    info["seconds_left"] = max(0, int(float(info.get("expires_ts", 0) or 0) - now))
    return info


def _payload(path, owner, ttl, note):
    now = time.time()
    # Keep the comparison timestamp at full precision. Rounding a zero-TTL expiry
    # to milliseconds can move it slightly into the future, so an immediately
    # expired lock may appear live until the next clock tick.
    return {"path": os.path.abspath(path), "owner": owner, "pid": os.getpid(), "host": socket.gethostname(),
            "acquired": _iso(now), "acquired_ts": round(now, 3), "expires": _iso(now + ttl),
            "expires_ts": now + ttl, "ttl": int(ttl), "note": note or ""}


def _create_excl(lf, data):
    """atomic create; False if the lock file already exists"""
    os.makedirs(os.path.dirname(lf), exist_ok=True)
    try:
        fd = os.open(lf, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1)
    return True


def _overwrite(lf, data):
    tmp = "%s.%d.tmp" % (lf, os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, lf)


def _remove_if(lf, info):
    """remove lf only if it still holds `info` (another tool may have just taken it over)"""
    cur = _read(lf)
    if cur is not None and info is not None and (cur.get("owner"), cur.get("acquired_ts")) != \
            (info.get("owner"), info.get("acquired_ts")):
        return False
    # move aside first so two removers can't both win against a fresh lock
    grave = "%s.%d.%d.dead" % (lf, os.getpid(), int(time.time() * 1000))
    try:
        os.replace(lf, grave)
    except OSError:
        return False
    moved = _read(grave)
    try:
        os.remove(grave)
    except OSError:
        pass
    if moved is not None and info is not None and (moved.get("owner"), moved.get("acquired_ts")) != \
            (info.get("owner"), info.get("acquired_ts")):
        # we grabbed a newer lock by mistake: put it back
        if not _create_excl(lf, moved):
            pass
        return False
    return True


def _try_acquire(path, owner, ttl, note, lock_dir):
    lf = lock_file_for(path, lock_dir)
    data = _payload(path, owner, ttl, note)
    if _create_excl(lf, data):
        return True
    cur = _read(lf)
    if cur is None:
        # unreadable / half written: treat as stale only when the file is older than a few seconds
        try:
            age = time.time() - os.path.getmtime(lf)
        except OSError:
            return _create_excl(lf, data)
        if age < 5:
            return False
        if _remove_if(lf, None):
            return _create_excl(lf, data)
        return False
    st = _with_state(cur, lf)
    if cur.get("owner") == owner:
        data["acquired"], data["acquired_ts"] = cur.get("acquired", data["acquired"]), cur.get("acquired_ts",
                                                                                               data["acquired_ts"])
        _overwrite(lf, data)
        return True
    if st["stale"]:
        if _remove_if(lf, cur):
            return _create_excl(lf, data)
    return False


def acquire(path, owner, ttl=DEFAULT_TTL, wait=0, note="", lock_dir=None, poll=0.5):
    if not owner:
        raise ValueError("owner is required (e.g. 'Claude', 'Kilo', 'AbacusAI', 'Codex', 'map_maker')")
    end = time.time() + max(0, wait)
    while True:
        if _try_acquire(path, owner, ttl, note, lock_dir):
            return True
        if time.time() >= end:
            return False
        time.sleep(poll)


def refresh(path, owner, ttl=DEFAULT_TTL, lock_dir=None):
    lf = lock_file_for(path, lock_dir)
    cur = _read(lf)
    if not cur or cur.get("owner") != owner:
        return False
    data = _payload(path, owner, ttl, cur.get("note", ""))
    data["acquired"], data["acquired_ts"] = cur.get("acquired"), cur.get("acquired_ts")
    _overwrite(lf, data)
    return True


def release(path, owner, force=False, lock_dir=None):
    lf = lock_file_for(path, lock_dir)
    cur = _read(lf)
    if cur is None:
        if os.path.exists(lf) and force:
            return _remove_if(lf, None)
        return not os.path.exists(lf)
    if cur.get("owner") != owner and not force:
        return False
    return _remove_if(lf, cur)


def who_has(path, lock_dir=None):
    lf = lock_file_for(path, lock_dir)
    cur = _read(lf)
    return _with_state(cur, lf) if cur else None


def is_locked_by_other(path, owner, lock_dir=None):
    info = who_has(path, lock_dir)
    return bool(info and not info["stale"] and info.get("owner") != owner)


def status(lock_dir=None):
    d = _dir(lock_dir)
    out = []
    if not os.path.isdir(d):
        return out
    now = time.time()
    for name in sorted(os.listdir(d)):
        if name.endswith(".lock"):
            lf = os.path.join(d, name)
            cur = _read(lf)
            if cur:
                out.append(_with_state(cur, lf, now))
    return out


def clear_stale(lock_dir=None):
    removed = []
    for info in status(lock_dir):
        if info["stale"] and _remove_if(info["lock_file"], info):
            removed.append(info)
    return removed


@contextlib.contextmanager
def lock(path, owner, ttl=DEFAULT_TTL, wait=30, note="", lock_dir=None):
    if not acquire(path, owner, ttl=ttl, wait=wait, note=note, lock_dir=lock_dir):
        raise LockBusy(path, who_has(path, lock_dir))
    try:
        yield who_has(path, lock_dir)
    finally:
        release(path, owner, lock_dir=lock_dir)


def _fmt(info):
    return "%-40s %-12s %s  host=%s pid=%s  %s%s" % (
        os.path.basename(info.get("path", "?")), info.get("owner", "?"),
        "STALE" if info["stale"] else "%dm%02ds left" % divmod(info["seconds_left"], 60),
        info.get("host", "?"), info.get("pid", "?"), info.get("path", ""),
        ("  note: " + info["note"]) if info.get("note") else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cooperative edit locks (see docs\\EDIT_LOCKS.md)")
    ap.add_argument("--lock-dir", default=None, help="default: data\\locks")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status")
    sub.add_parser("clear-stale")
    a = sub.add_parser("acquire")
    a.add_argument("file")
    a.add_argument("--owner", required=True)
    a.add_argument("--ttl", type=int, default=DEFAULT_TTL)
    a.add_argument("--wait", type=float, default=0)
    a.add_argument("--note", default="")
    r = sub.add_parser("release")
    r.add_argument("file")
    r.add_argument("--owner", required=True)
    r.add_argument("--force", action="store_true")
    w = sub.add_parser("who")
    w.add_argument("file")
    args = ap.parse_args(argv)
    ld = args.lock_dir
    if args.cmd == "status":
        rows = status(ld)
        print("no locks" if not rows else "\n".join(_fmt(i) for i in rows))
        return 0
    if args.cmd == "clear-stale":
        rows = clear_stale(ld)
        print("removed %d stale lock(s)" % len(rows))
        for i in rows:
            print("  " + _fmt(i))
        return 0
    if args.cmd == "acquire":
        if acquire(args.file, args.owner, ttl=args.ttl, wait=args.wait, note=args.note, lock_dir=ld):
            print("LOCKED for %s: %s" % (args.owner, os.path.abspath(args.file)))
            return 0
        print("BUSY: " + _fmt(who_has(args.file, ld)))
        return 1
    if args.cmd == "release":
        if release(args.file, args.owner, force=args.force, lock_dir=ld):
            print("released " + os.path.abspath(args.file))
            return 0
        print("NOT YOURS: " + _fmt(who_has(args.file, ld)))
        return 1
    if args.cmd == "who":
        info = who_has(args.file, ld)
        print("free" if not info else _fmt(info))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
