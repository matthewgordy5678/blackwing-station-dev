r"""test_everything_core.py - BLACKWING TEST EVERYTHING (12-01): one run that tests everything we made, one report.

The window is tools\test_everything.pyw. This module has no click / key / screenshot code of its own: every in-game
step runs through the Auto Tester (tools\auto_tester_core.py Runner + Safety, scripts in data\autotest) and the map
pack test pieces of tools\bo7_test_runner.py. Offline suites call the existing checkers (unit tests, gsc_pool_check,
gsc_bundle, release_check, publish_safety, perks_gen, gum_core, relic_maker_core, map_maker_core, the BO3 checker).

SUITES (ids)
  OFFLINE (no game)
    unit_tests        every tools\tests\test_*.py, one process per file -> pass / fail per file
    gsc_pool          gsc_pool_check.predict(): installed mods + the import bundle as candidate (4 MB + 64 slots)
    gsc_compile       gsc_bundle.stage() (bundles, GetZero 0) + gsc_bundle.check_gsc() for the start-room packs and
                      the import bundle scripts (staging only, never kronos\mods)
    lua               every Lua of our mods: Lua 5.1 syntax (lupa) + NO NEW GLOBALS (SETGLOBAL names read from the
                      compiled bytecode, compared with data\test_everything\lua_globals_baseline.json)
    release_check     tools\release_check.py (exit 0 = clean)
    publish_safety    publish_safety.scan() on the release set (release_maker_core.shipped_mods() + the publish zip)
    tool_start        every tools\*.pyw (+ registry scripts) starts: hidden window, ~2.5 s of its main loop, closed;
                      a Python error at start or inside a Tk callback = red (e.g. KeyError 20 on a new perk kind)
    data_integrity    perks.json kinds known to perks_gen.KINDS, unique ids; gums (gum_core.check_all); relics
                      (relic_maker_core.validate); EE files (ee_core.load); box lists (box_maker_core when built, else
                      data\box_lists.json names); map projects load + derive_plan (map_maker_core)
    bo3_outputs       the BO3 checker (tools\bo3_map_checker.py when built) over the BO3 exports
    ingame_ready      read-only: calibrated click points, safety.json minimums, screen size, launcher, BO7 closed
  IN-GAME (BO7; never run while someone uses the PC)
    mustafar_startroom  Starting Room row 7 MUSTAFAR (script testall_startroom): stays on the pad = imp_startroom.json
                        start_move has no "put back by the host"; screenshots N / E / S / W
    imported_maps     every map of the import bundle, one at a time: map_pick.install(key) (BO7 closed), then the
                      bo7_test_runner launch / watch / collect / verdict pieces; the old pick is restored after
    f7_menu           solo match, F7, each tab (script testall_f7_menu)
    perkfx            perkfx_switch on -> Auto Tester switch_test switch=perkfx -> perktest_report --fx
    bots              bot_brain_core switch on --spawn 4 -> solo match -> bw_bb_dbg bought perks
    box_rounds        solo match with test mode -> box / round log lines (data\test_everything\config.json)

SAFETY (in-game, enforced here on top of the Auto Tester's own per-click checks):
  - safety.json minimums are forced in memory before a run: idle >= 120 s, landscape, remote sessions
    (remoting_desktop) block; the Auto Tester waits before EVERY click / key / look until they hold (owner active =
    pause, never interrupt); the window in front must be cod25-cod (launcher only while launching) and the window
    under the click point must be BO7, so nothing is ever clicked into another app (YouTube 12-01).
  - an in-game item only STARTS when BO7 is NOT running (someone else's game is never touched or closed) and the
    gate is open; Windows Security / UAC / firewall prompts stop the run and are never touched.
  - nothing is written into kronos\mods while BO7 runs (assert_game_closed before every switch / install).
  - test mode ON only during a run, OFF afterwards and verified (testmode_switch.read_store() is None).
  - BO7 is closed after every item; logs + screenshots go to D:\zm_bo7_logs\testall_<date>\.

WATCH / AUTO (off by default, the window's 'Watch' toggle, remembered in data\test_everything\state.json):
  build tools append to data\test_everything\queue.json (enqueue(kind, target, ids, source)); the watcher also sees
  file changes under kronos\mods (scripts / lua / gsc_src / json) + the start-room staging + perks.json and queues a
  TARGETED test (start room -> mustafar_startroom, import pack -> that map, perks -> perkfx for the changed ids,
  menu Lua -> f7_menu, box / rounds -> box_rounds). Each queued item: quick offline checks first, then wait until the
  gate is open (idle >= 120 s, BO7 closed, no prompt, landscape, no remote), then the in-game item, report + a
  desktop notification.

CLI
  py -3.12 tools\test_everything_core.py --list
  py -3.12 tools\test_everything_core.py --offline              all offline suites -> report
  py -3.12 tools\test_everything_core.py --suites lua,gsc_pool  only those
  py -3.12 tools\test_everything_core.py --all [--overnight]    everything (in-game too!) ; --overnight retries flaky once
  py -3.12 tools\test_everything_core.py --ingame-dry-run       print the in-game plan, no input, nothing changed
  py -3.12 tools\test_everything_core.py --enqueue perks --ids p12,p40 --source perk_maker
  py -3.12 tools\test_everything_core.py --queue                show the queue
  py -3.12 tools\test_everything_core.py --smoke-pyw <file.pyw> (internal: one tool-start check)
"""
import datetime
import glob
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

DATA = os.path.join(PROTO, "data", "test_everything")
CONFIG_FILE = os.path.join(DATA, "config.json")
STATE_FILE = os.path.join(DATA, "state.json")
QUEUE_FILE = os.path.join(DATA, "queue.json")
LUA_BASELINE = os.path.join(DATA, "lua_globals_baseline.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

try:
    import bw_paths
    KRONOS = bw_paths.kronos()
    COD25 = bw_paths.cod25()
except Exception:  # noqa: BLE001
    COD25 = os.path.join(os.path.dirname(PROTO), "cod25")
    KRONOS = os.path.join(COD25, "kronos")
MODS = os.path.join(KRONOS, "mods")
STAGING_MODS = r"D:\zm_bo7_staging\mods"

GREEN, YELLOW, RED, SKIP = "green", "yellow", "red", "skip"
RANK = {RED: 0, YELLOW: 1, GREEN: 2, SKIP: 3}

DEFAULT_CONFIG = {
    "logs_root": r"D:\zm_bo7_logs",
    "unit_test_timeout_s": 600,
    "unit_test_workers": 1,
    "tool_start_timeout_s": 60,
    "tool_start_ms": 2500,
    "tool_start_skip": [],
    "lua_third_party_mods": ["forge_tool", "phantom_menu", "cursed_reimagined", "first_box_bo3_mark2",
                             "random_perk_spawns"],
    "bo3_checker": {"scripts": [r"tools\bo3_map_checker.py", r"tools\bo3_checker.py"], "args": [],
                    "timeout_s": 900},
    "bo3_output_dirs": [r"D:\zm_bo7_staging\bo3_export", r"D:\zm_bo7_staging\bo3_perks"],
    "safety_minimums": {"idle_seconds": 120, "require_landscape": True, "block_remote_session": True,
                        "remote_processes": ["remoting_desktop"]},
    "startroom": {"script": "testall_startroom", "dbg_file": r"geo_port_dbg\imp_startroom.json",
                  "bad_regex": "put back by the host"},
    "imported_maps": {"minutes": 4, "match_timeout": 6},
    "f7_menu": {"script": "testall_f7_menu"},
    "perkfx": {"report_cmd": ["perktest_report.py", "--fx"]},
    "bots": {"script": "testall_match", "count": 4, "minutes": 4, "perk_regex": "real perks [1-9]|bought ",
             "dbg_regex": "bw_bb_dbg"},
    "box_rounds": {"script": "testall_match", "minutes": 5, "checks": [
        {"name": "match HUD", "regex": "blackwing qol: counter: BO3 block", "need": True},
        {"name": "no Com_ERROR", "regex": "Com_ERROR", "absent": True, "need": True}]},
    "relics": {"script": "testall_relics"},
    "newstuff": {"script": "testall_newstuff"},
    "ownart": {"script": "testall_ownart"},
    "caplab": {"script": "testall_caplab"},
    "bot_button": {"script": "testall_botbutton"},
    "group_chat": {"overnight": True},
    "watch": {"poll_s": 15, "settle_s": 30, "gate_poll_s": 10},
    "flaky_suites": ["unit_tests", "tool_start", "mustafar_startroom", "imported_maps", "f7_menu", "bot_button", "relics", "newstuff", "perkfx", "bots",
                     "box_rounds"],
}


def load_config(path=None):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(path or CONFIG_FILE, encoding="utf-8") as fh:
            user = json.load(fh)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            elif not k.startswith("_"):
                cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


def py_exe():
    """python.exe (not pythonw) of this interpreter, for child processes whose output we read"""
    py = sys.executable
    if os.path.basename(py).lower() == "pythonw.exe":
        cand = os.path.join(os.path.dirname(py), "python.exe")
        if os.path.isfile(cand):
            return cand
    return py


def run_cmd(args, timeout=600, cwd=None, env=None):
    """-> (rc, output); never raises. Output goes to a temp file (not a pipe) and a timeout ends the whole process
    tree, so a child that leaves grandchildren running can never hang the run."""
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix="testall_", suffix=".txt")
    try:
        with os.fdopen(fd, "wb") as fh:
            try:
                p = subprocess.Popen(args, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     cwd=cwd or HERE, creationflags=NOWIN, env=env)
            except OSError as e:
                return -1, str(e)
            try:
                rc = p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
                try:
                    p.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
                rc = -9
        with open(tmp, "rb") as fh:
            out = fh.read().decode("utf-8", "replace")
        return rc, out + ("\nTIMEOUT after %ss (process tree ended)" % timeout if rc == -9 else "")
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def item(suite, name, status, detail="", evidence=None, shots=None, secs=0.0):
    return {"suite": suite, "name": name, "status": status, "detail": str(detail)[:2000],
            "evidence": [str(e)[:1500] for e in (evidence or [])][:60], "shots": list(shots or []),
            "secs": round(secs, 1)}


def worst(statuses):
    st = [s for s in statuses if s != SKIP]
    return min(st, key=lambda s: RANK[s]) if st else SKIP


class Ctx:
    """what a suite gets: log(text), cfg, out (this run's folder), stop flag, dry (in-game: plan only), only (ids)"""

    def __init__(self, log=None, cfg=None, out=None, dry=False, stop=None, only=None):
        self.log = log or (lambda s: None)
        self.cfg = cfg or load_config()
        self.out = out or new_run_folder(self.cfg)
        self.dry = dry
        self.stop = stop or threading.Event()
        self.only = only or {}          # suite id -> list of targets (watch mode: map keys / perk ids)
        self.safety = None

    def stopped(self):
        return self.stop.is_set()

    def get_safety(self):
        """ONE Auto Tester Safety for the in-game items (Esc held 2 s watcher on); STOP in the window sets it"""
        if self.safety is None:
            import auto_tester_core as C
            self.safety = C.Safety()
            self.safety.watch_esc()
            threading.Thread(target=self._link_stop, daemon=True).start()
        return self.safety

    def _link_stop(self):
        me = self.safety
        while self.safety is me and not me.stopped():
            if self.stop.wait(0.5):
                me.stop("STOP pressed (Test Everything)")
                return



def new_run_folder(cfg=None, when=None):
    cfg = cfg or load_config()
    when = when or datetime.datetime.now()
    root = cfg.get("logs_root") or DEFAULT_CONFIG["logs_root"]
    if not os.path.isdir(os.path.splitdrive(root)[0] + os.sep):
        root = os.path.join(PROTO, "logs")
    day = os.path.join(root, "testall_%s" % when.strftime("%Y%m%d"))
    run = os.path.join(day, "run_%s" % when.strftime("%H%M%S"))
    os.makedirs(run, exist_ok=True)
    return run


# ============================================================================================ OFFLINE SUITES ====
def run_test_file(path, timeout=600):
    """one tools\tests file -> (status, detail, evidence). unittest first; a file with no unittest cases (plain
    test_* functions or a main() script, pytest is not installed) is run as a script: exit 0 = pass."""
    mod = os.path.splitext(os.path.basename(path))[0]
    # some tests import "tools.x" (from the project folder) or a helper that lies next to them
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([HERE, PROTO, os.path.join(HERE, "tests")]))
    rc, text = run_cmd([py_exe(), "-m", "unittest", "tests." + mod], timeout=timeout, env=env)
    ran = re.findall(r"^Ran (\d+) tests?", text, re.M)
    n = int(ran[-1]) if ran else 0
    if rc == -9:
        return YELLOW, "timed out after %ss (slow or hung; run it alone)" % timeout, [text.strip()[-1200:]]
    if n == 0 and rc in (0, 5):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                src = fh.read()
        except OSError:
            src = ""
        nfun = len(re.findall(r"(?m)^def test_\w+\(", src))
        if "__main__" not in src and "sys.exit(" not in src:      # a script that ends with sys.exit tests itself
            return YELLOW, "no unittest cases and no __main__ (%d test_ functions, needs pytest)" % nfun, []
        path = os.path.abspath(path)
        rc, text = run_cmd([py_exe(), path], timeout=timeout, cwd=os.path.dirname(path))
        if rc == -9:
            return YELLOW, "script timed out after %ss" % timeout, [text.strip()[-1200:]]
        if rc == 0:
            return GREEN, "script-style test OK%s" % (" (%d test_ functions)" % nfun if nfun else ""), []
        return RED, "script-style test FAILED (exit %d)" % rc, [text.strip()[-1500:]]
    fails = re.findall(r"^(?:FAIL|ERROR): (.+)$", text, re.M)
    if rc == 0:
        sk = re.search(r"skipped=(\d+)", text)
        return GREEN, "%d tests OK%s" % (n, " (skipped %s)" % sk.group(1) if sk else ""), []
    summ = re.findall(r"^FAILED \((.*)\)$", text, re.M)
    return RED, "%d tests, FAILED (%s)" % (n, summ[-1] if summ else "rc %s" % rc), fails[:15] + [text.strip()[-1200:]]


def suite_unit_tests(ctx, files=None):
    tests = files or sorted(glob.glob(os.path.join(HERE, "tests", "test_*.py")))

    def one(p):
        if ctx.stopped():
            return None
        mod = os.path.splitext(os.path.basename(p))[0]
        t0 = time.time()
        st, det, ev = run_test_file(p, ctx.cfg["unit_test_timeout_s"])
        ctx.log("  unit %-40s %s %s" % (mod, st.upper(), det))
        return item("unit_tests", mod, st, det, ev, secs=time.time() - t0)
    workers = max(1, int(ctx.cfg.get("unit_test_workers") or 1))   # 1 = one file after the other (safest)
    if workers == 1:
        res = [one(p) for p in tests]
    else:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(one, tests))
    return [r for r in res if r]


def _import_bundle_dir():
    try:
        import map_pick
        bp, _live = map_pick.find_bundle()
        return os.path.dirname(bp) if bp else None
    except Exception:  # noqa: BLE001
        return None


def suite_gsc_pool(ctx):
    import gsc_pool_check as G
    out = []
    t0 = time.time()
    try:
        pr = G.predict(KRONOS)
        out.append(_pool_item("installed mods", pr, time.time() - t0))
    except Exception as e:  # noqa: BLE001
        out.append(item("gsc_pool", "installed mods", RED, "gsc_pool_check failed: %s" % e))
    # every imported map ONE AT A TIME (map_pick install = only that pack) as a candidate
    bdir = _import_bundle_dir()
    if bdir:
        t0 = time.time()
        try:
            pr = G.predict(KRONOS, [bdir])
            it = _pool_item("import bundle %s (whole bundle as candidate)" % os.path.basename(bdir), pr,
                            time.time() - t0)
            if it["status"] == RED:      # the bundle alone may not fit: that is why map_pick installs one map
                it["status"] = YELLOW
                it["detail"] += " - one map at a time (map_pick install) is the supported way"
            out.append(it)
        except Exception as e:  # noqa: BLE001
            out.append(item("gsc_pool", "import bundle", YELLOW, "not checked: %s" % e))
    return out


def suite_game_log(ctx):
    """what BO7 really did with our scripts in the last match (poi_reg.log)"""
    import gsc_port_core as G
    try:
        got = G.read_game_log()
        when = os.path.getmtime(G.game_log())
    except OSError as e:
        return [item("game_log", "last match", SKIP, "no game log: %s" % e)]
    ours = {k: v for k, v in got.items() if k.startswith(("zm_bwb_", "zm_blackwing", "blackwing_"))}
    if not ours:
        return [item("game_log", "last match", SKIP, "no match in the last game log")]
    out = []
    for k, v in sorted(ours.items()):
        if not v["refused"]:
            continue
        p = os.path.join(KRONOS, "mods", "blackwing_menu", "scripts", k + ".gsc")
        newer = os.path.isfile(p) and os.path.getmtime(p) > when
        out.append(item("game_log", k, YELLOW if newer else RED, "BO7 refused this script in the last match, so nothing in it "
                        "works%s" % (" (it was changed since, not played yet)" if newer else ""), v["why"][:12]))
    n = sum(1 for v in ours.values() if not v["refused"])
    if n:
        out.append(item("game_log", "scripts BO7 loaded", GREEN, "%d of %d of our scripts loaded in the last match" % (n, len(ours))))
    return out


def _pool_item(name, pr, secs):
    refused = pr.get("refused") or []
    st = RED if refused else (GREEN if pr.get("status") == "OK" else YELLOW)
    det = "%d scripts, demand %s bytes, free %s, status %s%s" % (
        pr.get("scripts", 0), "{:,}".format(pr.get("demand", 0)), "{:,}".format(pr.get("free", 0)),
        pr.get("status"), (", %d sizes estimated" % pr["estimates"]) if pr.get("estimates") else "")
    ev = ["REFUSED %s\\%s (%s bytes)" % (r.get("source"), r.get("file"), r.get("size", "?")) for r in refused[:20]]
    if pr.get("slots_over") or pr.get("over_slots"):
        st = RED
        ev.append("over the 64-slot table: %s" % (pr.get("slots_over") or pr.get("over_slots")))
    return item("gsc_pool", name, st, det, ev, secs=secs)


def suite_gsc_compile(ctx):
    import gsc_bundle as B
    out = []
    t0 = time.time()
    try:
        res = B.stage(verbose=False)
        for b, v in sorted((res.get("bundles") or {}).items()):
            ck = v.get("check") or {}
            out.append(item("gsc_compile", "bundle " + b, GREEN if ck.get("ok") else RED, ck.get("detail", ""),
                            ["sources: " + ", ".join(v.get("sources", []))]))
        for s in res.get("standalone") or []:
            out.append(item("gsc_compile", "standalone " + s, RED, "does not compile inside its bundle (kept loose)"))
        notes = res.get("notes") or []
        if not res.get("bundles"):
            out.append(item("gsc_compile", "gsc_bundle stage", RED, "; ".join(notes)[:600] or "no bundles"))
        elif notes:
            out.append(item("gsc_compile", "gsc_bundle notes", YELLOW if res.get("ok") else RED, "%d note(s)" % len(notes),
                            notes))
        shutil.rmtree(res.get("work") or "", ignore_errors=True)
    except Exception as e:  # noqa: BLE001
        out.append(item("gsc_compile", "gsc_bundle stage", RED, "%s: %s" % (type(e).__name__, e),
                        [traceback.format_exc()[-1200:]]))
    ctx.log("  gsc bundles staged (%.0f s)" % (time.time() - t0))
    import tempfile
    work = tempfile.mkdtemp(prefix="testall_gsc_")
    files = []
    for d in sorted(glob.glob(os.path.join(STAGING_MODS, "blackwing_startroom*"))):
        files += [("start room", p) for p in sorted(glob.glob(os.path.join(d, "scripts", "*.gsc")))]
    bdir = _import_bundle_dir()
    if bdir:
        files += [("map pack", p) for p in sorted(glob.glob(os.path.join(bdir, "scripts", "*.gsc")))]
    for kind, p in files:
        if ctx.stopped():
            break
        t1 = time.time()
        try:
            r = B.check_gsc(p, os.path.join(work, os.path.basename(p)))
            out.append(item("gsc_compile", "%s %s" % (kind, os.path.basename(p)), GREEN if r["ok"] else RED,
                            r["detail"], [p], secs=time.time() - t1))
        except Exception as e:  # noqa: BLE001
            out.append(item("gsc_compile", "%s %s" % (kind, os.path.basename(p)), RED, str(e), [p]))
    if not files:
        out.append(item("gsc_compile", "start room / map packs", YELLOW, "no staged start-room or import pack .gsc found"))
    shutil.rmtree(work, ignore_errors=True)
    return out


# ------------------------------------------------------------------------------------------------ Lua ----------
def lua51_setglobals(blob):
    """names written by SETGLOBAL anywhere in a Lua 5.1 string.dump() chunk -> [(name, line)]"""
    if blob[:5] != b"\x1bLuaQ":
        raise ValueError("not a Lua 5.1 chunk")
    endian, sint, ssize, sinstr, snum = blob[6], blob[7], blob[8], blob[9], blob[10]
    e = "<" if endian == 1 else ">"
    ifmt = {4: "i", 8: "q"}[sint]
    sfmt = {4: "I", 8: "Q"}[ssize]
    pos = [12]

    def rd(fmt, n):
        v = struct.unpack_from(e + fmt, blob, pos[0])[0]
        pos[0] += n
        return v

    def rstr():
        n = rd(sfmt, ssize)
        s = blob[pos[0]:pos[0] + n]
        pos[0] += n
        return s[:-1].decode("utf-8", "replace") if n else None

    found = []

    def func():
        rstr()
        rd(ifmt, sint)
        rd(ifmt, sint)
        pos[0] += 4
        ncode = rd(ifmt, sint)
        code = [rd("I", sinstr) for _ in range(ncode)]
        nk = rd(ifmt, sint)
        ks = []
        for _ in range(nk):
            t = blob[pos[0]]
            pos[0] += 1
            if t == 0:
                ks.append(None)
            elif t == 1:
                ks.append(bool(blob[pos[0]]))
                pos[0] += 1
            elif t == 3:
                ks.append(rd("d", snum))
            elif t == 4:
                ks.append(rstr())
            else:
                raise ValueError("bad constant type %d" % t)
        for _ in range(rd(ifmt, sint)):
            func()
        nline = rd(ifmt, sint)
        lines = [rd(ifmt, sint) for _ in range(nline)]
        for _ in range(rd(ifmt, sint)):
            rstr()
            rd(ifmt, sint)
            rd(ifmt, sint)
        for _ in range(rd(ifmt, sint)):
            rstr()
        for pc, ins in enumerate(code):
            if ins & 0x3F == 7:  # OP_SETGLOBAL A Bx
                k = ins >> 14
                if 0 <= k < len(ks) and isinstance(ks[k], str):
                    found.append((ks[k], lines[pc] if pc < len(lines) else 0))

    func()
    return found


_LUA = None


def _lua():
    global _LUA
    if _LUA is None:
        from lupa import lua51
        L = lua51.LuaRuntime(unpack_returned_tuples=True, encoding=None)
        _LUA = L.eval(b"function(s, n) local f, e = loadstring(s, n); if not f then return nil, e end; "
                      b"return string.dump(f), nil end")
    return _LUA


def lua_check_source(src, name="chunk"):
    """-> (error or None, [(global, line)])"""
    if isinstance(src, str):
        src = src.encode("utf-8")
    if src.startswith(b"\xef\xbb\xbf"):
        src = src[3:]
    blob, err = _lua()(src, ("@" + name).encode("utf-8"))
    if blob is None:
        return (err.decode("utf-8", "replace") if isinstance(err, bytes) else str(err)), []
    return None, lua51_setglobals(bytes(blob))


def lua_files(cfg):
    third = set(cfg.get("lua_third_party_mods") or [])
    out = []
    if os.path.isdir(MODS):
        for mod in sorted(os.listdir(MODS)):
            if mod in third:
                continue
            for root, _d, fs in os.walk(os.path.join(MODS, mod)):
                out += [os.path.join(root, f) for f in sorted(fs) if f.lower().endswith(".lua")]
    for extra in (os.path.join(PROTO, "lua"), os.path.join(PROTO, "staged")):
        for root, _d, fs in os.walk(extra):
            out += [os.path.join(root, f) for f in sorted(fs) if f.lower().endswith(".lua")]
    return out


def _lua_key(p):
    for base in (KRONOS, PROTO):
        try:
            rel = os.path.relpath(p, base)
            if not rel.startswith(".."):
                return rel.replace("\\", "/")
        except ValueError:
            pass
    return p


def suite_lua(ctx, baseline_path=None):
    baseline_path = baseline_path or LUA_BASELINE
    try:
        _lua()
    except ImportError:
        return [item("lua", "lupa", RED, "lupa (Lua 5.1) missing for %s: use py -3.12" % sys.executable)]
    try:
        with open(baseline_path, encoding="utf-8") as fh:
            base = json.load(fh).get("files", {})
        have_base = True
    except (OSError, ValueError):
        base, have_base = {}, False
    out, new_base = [], {}
    for p in lua_files(ctx.cfg):
        key = _lua_key(p)
        if re.search(r"_on_post\.lua$", p):  # test-switch files (written by *_switch.py on / off)
            continue
        try:
            with open(p, "rb") as fh:
                src = fh.read()
            err, globs = lua_check_source(src, os.path.basename(p))
        except Exception as e:  # noqa: BLE001
            err, globs = "%s: %s" % (type(e).__name__, e), []
        names = sorted({g for g, _ in globs})
        new_base[key] = names
        if err:
            out.append(item("lua", key, RED, "syntax: " + err, [p]))
            continue
        if have_base and key in base:
            new = [g for g in names if g not in base[key]]
        elif have_base:
            new = names  # a new file: every global it makes is new
        else:
            new = []
        if new:
            lines = ["%s (line %s)" % (g, ln) for g, ln in globs if g in new]
            out.append(item("lua", key, RED, "NEW global(s): %s - a bare global silently stops the whole UI file; "
                            "make it local (or add it to %s if it is meant)" % (", ".join(new), baseline_path), lines))
        else:
            out.append(item("lua", key, GREEN, "Lua 5.1 OK, %d known global(s)" % len(names)))
    if not have_base:
        os.makedirs(os.path.dirname(baseline_path), exist_ok=True)
        with open(baseline_path, "w", encoding="utf-8") as fh:
            json.dump({"_about": "globals each Lua file already sets (Test Everything 12-01). A global NOT listed "
                       "here = red. Add a name only when the global is meant.", "files": new_base}, fh, indent=1)
        out.append(item("lua", "globals baseline", YELLOW, "first run: baseline written with %d files (%d globals)" % (
            len(new_base), sum(len(v) for v in new_base.values())), [baseline_path]))
    return out


# ------------------------------------------------------------------------------------- release / publish -------
def suite_release_check(ctx):
    t0 = time.time()
    rc, text = run_cmd([py_exe(), os.path.join(HERE, "release_check.py")], timeout=600)
    warns = [ln.strip() for ln in text.splitlines() if re.search(r"(?i)warn|fail|refus|ON\b", ln)]
    st = GREEN if rc == 0 else (YELLOW if rc == 1 else RED)
    det = "clean (exit 0)" if rc == 0 else "exit %d: %d warning line(s) - a release must not go out like this" % (
        rc, len(warns))
    return [item("release_check", "release_check.py", st, det, warns[:40] or [text.strip()[-1500:]],
                 secs=time.time() - t0)]


def suite_collision(ctx):
    """Automatic collision repairs, measured per map with the module that generates them (UCE-1213).

    For every plan the pipeline can find it reports the three things the Giant's collision work established:
    a floor guard exists (a plan without one ships with scripted floor collision OFF), stair treads are generated
    for edges a player cannot step up, and the builder's own ray test says what fraction of waypoints stand.
    A map with more than 1% of its waypoints standing on nothing is a finding, not a pass.
    """
    import json
    import os
    t0 = time.time()
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    try:
        import bw_collision_auto as CA
    except Exception as exc:
        return [item("collision", "bw_collision_auto importable", RED, "%s: %s" % (type(exc).__name__, exc))]
    roots = [os.path.join(os.path.dirname(HERE), 'staged', 'uce_v1_1213'),
             os.path.join('E:' + os.sep, 'zm_bo7_custom_ff', '_own')]
    rows, checked = [], 0
    for root in roots:
        if not os.path.isdir(root):
            continue
        where = 'staged' if 'staged' in root.replace(os.sep, '/') else 'live'
        for name in sorted(os.listdir(root)):
            plan_path = os.path.join(root, name, 'out', '_own', name, 'solid.json')
            if not os.path.isfile(plan_path):
                plan_path = os.path.join(root, name, 'solid.json')
            if not os.path.isfile(plan_path):
                continue
            try:
                with open(plan_path, encoding='utf-8-sig') as f:
                    plan = json.load(f)
            except (OSError, ValueError):
                continue
            checked += 1
            problems = CA.guard_problems(plan)
            guard_bad = [p for p in problems if 'NO guard' in p or 'guard_box' in p]
            st = RED if guard_bad else (YELLOW if problems else GREEN)
            rows.append(item("collision", '%s floor guard [%s]' % (name, where), st,
                             '; '.join(guard_bad) if guard_bad else ('; '.join(problems) if problems else 'ok'),
                             [plan_path], secs=0.0))
            rec_candidates = [os.path.join(os.path.dirname(root), 'uce_v1_1213', name, 'recipes', name + '.json'),
                              os.path.join(root, name, 'recipes', name + '.json'),
                              os.path.join(os.path.dirname(HERE), 'data', 'recipes', name + '.json')]
            at = None
            for rc in rec_candidates:
                if os.path.isfile(rc):
                    try:
                        with open(rc, encoding='utf-8-sig') as f:
                            at = (json.load(f) or {}).get('at')
                    except (OSError, ValueError):
                        at = None
                    break
            if not at:
                continue
            treads, refused = CA.stair_treads(plan, at)
            standing = CA.standing(plan, at)
            share = (standing.get('not_standing', 0) / standing['points']) if standing.get('points') else 0
            rows.append(item("collision", '%s stair treads [%s]' % (name, where), GREEN if treads else YELLOW,
                             '%d tread(s), %d long link(s) refused (never filled)' % (len(treads), len(refused)),
                             secs=0.0))
            rows.append(item("collision", '%s waypoints standing [%s]' % (name, where),
                             GREEN if share <= 0.01 else RED,
                             '%d of %d stand on the collision geometry (%.2f%% not)'
                             % (standing.get('points', 0) - standing.get('not_standing', 0),
                                standing.get('points', 0), share * 100),
                             [str(standing.get('indices'))[:400]], secs=0.0))
    if not checked:
        return [item("collision", "plans found", SKIP, "no solid plan on disk", secs=time.time() - t0)]
    return rows


def release_set():
    """what really goes out: the newest public release zip of toolso7_release.py (data
elease    bo7_release_plans.json); when there is none, the shipped mod folders of the release maker"""
    try:
        with open(os.path.join(PROTO, "data", "release", "bo7_release_plans.json"), encoding="utf-8") as fh:
            plans = json.load(fh)
        for rec in reversed(plans if isinstance(plans, list) else []):
            if rec.get("zip") and os.path.isfile(rec["zip"]):
                return [rec["zip"]], "public release zip %s" % rec.get("version", "")
    except (OSError, ValueError):
        pass
    import release_maker_core as R
    paths = [os.path.join(R.MODS, m) for m in R.shipped_mods() if os.path.isdir(os.path.join(R.MODS, m))]
    return paths, "shipped mod folders (no bo7_release zip yet)"


def suite_publish_safety(ctx):
    t0 = time.time()
    try:
        import publish_safety as PS
        paths, what = release_set()
        if not paths:
            return [item("publish_safety", "release set", YELLOW, "no release zip / shipped mod folders found")]
        rep = PS.scan(paths)
        code = rep.get("code", 2)
        groups = {}
        for f in rep.get("findings") or []:
            if f.get("sev") in ("BLOCK", "WARN"):
                groups.setdefault((f["sev"], f.get("why", "")), []).append(f.get("path", ""))
        ev = ["%s x%d %s  e.g. %s" % (sev, len(ps), why, ps[0]) for (sev, why), ps in
              sorted(groups.items(), key=lambda kv: (kv[0][0] != "BLOCK", -len(kv[1])))][:40]
        st = {0: GREEN, 1: YELLOW}.get(code, RED)
        c = rep.get("counts") or {}
        return [item("publish_safety", what, st, "%s: %d files, block %s, warn %s" % (
            rep.get("verdict"), len(rep.get("files") or []), c.get("BLOCK", 0), c.get("WARN", 0)),
            ev + ["scanned: " + "; ".join(paths)], secs=time.time() - t0)]
    except Exception as e:  # noqa: BLE001
        return [item("publish_safety", "release set", RED, "%s: %s" % (type(e).__name__, e),
                     [traceback.format_exc()[-1200:]])]


# ------------------------------------------------------------------------------------------- tool start --------
def pyw_tools():
    found = {os.path.normcase(p): p for p in glob.glob(os.path.join(HERE, "*.pyw"))}
    for rj in glob.glob(os.path.join(HERE, "registry", "*.json")):
        try:
            with open(rj, encoding="utf-8") as fh:
                s = json.load(fh).get("script") or ""
        except (OSError, ValueError, AttributeError):
            continue
        p = os.path.join(PROTO, s)
        if s.lower().endswith(".pyw") and os.path.isfile(p):
            found.setdefault(os.path.normcase(p), p)
    return [found[k] for k in sorted(found)]


SMOKE_TAG = "TESTALL_SMOKE "


def smoke_pyw(path, ms=2500, dump_after=0):
    """child-process body: start a .pyw with hidden windows, run its main loop ~ms, close. Exit 0 = fine,
    3 = Python error at start, 4 = error inside a Tk callback. Prints SMOKE_TAG json lines."""
    import runpy
    import tkinter as tk
    if dump_after:  # a tool that never gets back to its event loop: print where it is stuck, then end
        import faulthandler
        faulthandler.dump_traceback_later(dump_after, exit=True)
    from tkinter import filedialog, messagebox, simpledialog
    notes, cb_errors = [], []

    def hide(w):
        try:
            w.attributes("-alpha", 0.0)
        except Exception:  # noqa: BLE001
            pass

    o_tk, o_top, o_loop = tk.Tk.__init__, tk.Toplevel.__init__, tk.Misc.mainloop

    def tk_init(self, *a, **k):
        o_tk(self, *a, **k)
        hide(self)

    def top_init(self, *a, **k):
        o_top(self, *a, **k)
        hide(self)

    def report(self, et, ev, tb):
        cb_errors.append("".join(traceback.format_exception(et, ev, tb))[-1500:])

    state = {"loops": 0}

    def mainloop(self, n=0):
        state["loops"] += 1
        try:
            self.after(int(ms), self.destroy)
        except Exception:  # noqa: BLE001
            return None
        return o_loop(self, n)

    tk.Tk.__init__, tk.Toplevel.__init__, tk.Misc.mainloop = tk_init, top_init, mainloop
    tk.Tk.report_callback_exception = report
    for name in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askquestion", "askyesnocancel",
                 "askretrycancel"):
        def fake(*a, _n=name, **k):
            notes.append("%s: %s" % (_n, " | ".join(str(x) for x in a)[:300]))
            return None if _n == "askyesnocancel" else False
        setattr(messagebox, name, fake)
    for name in ("askopenfilename", "asksaveasfilename", "askdirectory", "askopenfilenames"):
        setattr(filedialog, name, lambda *a, **k: "")
    for name in ("askstring", "askinteger", "askfloat"):
        setattr(simpledialog, name, lambda *a, **k: None)
    os.startfile = lambda *a, **k: notes.append("startfile blocked")
    import webbrowser
    webbrowser.open = lambda *a, **k: notes.append("webbrowser blocked")
    sys.argv = [path]
    sys.path.insert(0, os.path.dirname(path))
    os.chdir(os.path.dirname(path))
    code = 0
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit as e:
        if e.code not in (None, 0):
            notes.append("SystemExit %s" % e.code)
            code = 3 if not isinstance(e.code, int) else (3 if e.code else 0)
    except BaseException:  # noqa: BLE001
        print(SMOKE_TAG + json.dumps({"error": traceback.format_exc()[-2500:]}), flush=True)
        code = 3
    if cb_errors:
        print(SMOKE_TAG + json.dumps({"callback_errors": cb_errors[:5]}), flush=True)
        code = code or 4
    print(SMOKE_TAG + json.dumps({"notes": notes[:10], "mainloops": state["loops"]}), flush=True)
    sys.stdout.flush()
    os._exit(code)


def suite_tool_start(ctx, tools=None):
    out = []
    skip = {s.lower() for s in ctx.cfg.get("tool_start_skip") or []}
    for p in tools or pyw_tools():
        if ctx.stopped():
            break
        name = os.path.basename(p)
        if name.lower() in skip:
            out.append(item("tool_start", name, SKIP, "skipped (config tool_start_skip)"))
            continue
        t0 = time.time()
        tmo = int(ctx.cfg["tool_start_timeout_s"])
        rc, text = run_cmd([py_exe(), os.path.abspath(__file__), "--smoke-pyw", p, "--ms",
                            str(ctx.cfg["tool_start_ms"]), "--dump-after", str(max(5, tmo - 10))], timeout=tmo)
        stuck = re.search(r"Timeout \(0:[0-9:]+\)!.*", text, re.S)
        info = {}
        for ln in text.splitlines():
            if ln.startswith(SMOKE_TAG):
                try:
                    info.update(json.loads(ln[len(SMOKE_TAG):]))
                except ValueError:
                    pass
        ev = []
        if info.get("error"):
            ev.append(info["error"])
        ev += info.get("callback_errors") or []
        ev += ["dialog/notes: " + n for n in info.get("notes") or []]
        if rc == 0 and not info.get("error"):
            st = GREEN
            det = "started + closed (%.1f s)" % (time.time() - t0)
            if any(n.startswith("showerror") for n in info.get("notes") or []):
                st, det = YELLOW, "started, but showed an error box at start"
            if not info.get("mainloops"):
                det += " (no Tk main loop: CLI-style tool)"
        elif rc == -9 or stuck:
            st, det = YELLOW, "did not close within %ss (stuck at start: event loop busy or blocking work)" % tmo
            frames = re.findall(r'File "([^"]+)", line (\d+) in (\w+)', stuck.group(0)) if stuck else []
            ours = [f for f in frames if "\\Lib\\" not in f[0] and "test_everything_core" not in f[0]]
            if ours:
                det += " - in %s line %s (%s)" % (os.path.basename(ours[0][0]), ours[0][1], ours[0][2])
            ev.append((stuck.group(0) if stuck else text.strip())[-1500:])
        else:
            st = RED
            last = (info.get("error") or (info.get("callback_errors") or [""])[0] or text).strip().splitlines()
            det = "crashed at start: %s" % (last[-1] if last else "rc %s" % rc)
            if not info:
                ev.append(text.strip()[-1500:])
        out.append(item("tool_start", name, st, det, ev, secs=time.time() - t0))
        ctx.log("  start %-38s %s %s" % (name, st.upper(), det))
    return out


# ------------------------------------------------------------------------------------------ data integrity ------
def suite_data_integrity(ctx):
    out = []
    # perks
    try:
        import perks_gen as G
        with open(os.path.join(PROTO, "data", "perks", "perks.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        perks = d["perks"] if isinstance(d, dict) else d
        unknown = ["%s kind %s" % (p.get("id"), p.get("kind")) for p in perks if _int(p.get("kind")) not in G.KINDS]
        ids = [p.get("id") for p in perks]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        idx = [p.get("idx") for p in perks if p.get("idx") is not None]
        dupi = sorted({i for i in idx if idx.count(i) > 1})
        st = RED if (unknown or dup or dupi) else GREEN
        out.append(item("data_integrity", "perks.json", st, "%d perks, kinds known to perks_gen: %s%s%s" % (
            len(perks), "no" if unknown else "yes", ", duplicate ids %s" % dup if dup else "",
            ", duplicate idx %s" % dupi if dupi else ""), unknown[:30]))
    except Exception as e:  # noqa: BLE001
        out.append(item("data_integrity", "perks.json", RED, "%s: %s" % (type(e).__name__, e)))
    for kind in ("ammo", "field"):
        p = os.path.join(PROTO, "data", "perks", "items_%s.json" % kind)
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as fh:
                    json.load(fh)
                out.append(item("data_integrity", "items_%s.json" % kind, GREEN, "valid JSON"))
            except ValueError as e:
                out.append(item("data_integrity", "items_%s.json" % kind, RED, str(e)))
    # gums
    try:
        import gum_core
        res = gum_core.check_all(gum_core.load())
        errs = ["%s: %s" % (k, m) for k, v in res.items() for lv, m in v if lv == "ERROR"]
        warns = ["%s: %s" % (k, m) for k, v in res.items() for lv, m in v if lv in ("WARN", "WARNING")]
        out.append(item("data_integrity", "gums.json", RED if errs else (YELLOW if warns else GREEN),
                        "%d gums, %d errors, %d warnings" % (len(res), len(errs), len(warns)), (errs + warns)[:30]))
    except Exception as e:  # noqa: BLE001
        out.append(item("data_integrity", "gums.json", RED, "%s: %s" % (type(e).__name__, e)))
    # relics
    try:
        import relic_maker_core as RM
        errs, warns = RM.validate(RM.load())
        out.append(item("data_integrity", "relics", RED if errs else (YELLOW if warns else GREEN),
                        "%d errors, %d warnings" % (len(errs), len(warns)), (list(errs) + list(warns))[:30]))
    except Exception as e:  # noqa: BLE001
        out.append(item("data_integrity", "relics", RED, "%s: %s" % (type(e).__name__, e)))
    # easter eggs
    try:
        import ee_core
        for p in sorted(glob.glob(os.path.join(PROTO, "data", "ee", "*.json"))):
            key = os.path.splitext(os.path.basename(p))[0]
            try:
                ee_core.load(key)
                out.append(item("data_integrity", "ee " + key, GREEN, "loads"))
            except Exception as e:  # noqa: BLE001
                out.append(item("data_integrity", "ee " + key, RED, str(e)[:600]))
    except ImportError as e:
        out.append(item("data_integrity", "ee", YELLOW, "ee_core not importable: %s" % e))
    out += _box_items()
    out += _map_project_items(ctx)
    return out


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def known_weapon_names():
    names = set()
    for p in (os.path.join(PROTO, "data", "weapons_map.json"), os.path.join(PROTO, "data", "box_wonder_weapons.json")):
        try:
            with open(p, encoding="utf-8") as fh:
                _collect_names(json.load(fh), names)
        except (OSError, ValueError):
            pass
    return names


def _collect_names(obj, names):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                names.add(k.lower())
            _collect_names(v, names)
    elif isinstance(obj, list):
        for v in obj:
            _collect_names(v, names)
    elif isinstance(obj, str) and len(obj) < 80:
        names.add(obj.lower())


def _box_items():
    core = os.path.join(HERE, "box_maker_core.py")
    if os.path.isfile(core):
        try:
            import importlib
            B = importlib.import_module("box_maker_core")
            for fn in ("check_all", "validate_all", "validate", "check"):
                f = getattr(B, fn, None)
                if callable(f):
                    try:
                        r = f()
                    except TypeError:
                        r = f(B.load()) if hasattr(B, "load") else None
                    errs = _flatten_problems(r)
                    return [item("data_integrity", "box lists (box_maker_core.%s)" % fn, RED if errs else GREEN,
                                 "%d problem(s)" % len(errs), errs[:30])]
        except Exception as e:  # noqa: BLE001
            return [item("data_integrity", "box lists", RED, "box_maker_core: %s: %s" % (type(e).__name__, e))]
    p = os.path.join(PROTO, "data", "box_lists.json")
    if not os.path.isfile(p):
        return [item("data_integrity", "box lists", YELLOW, "data\\box_lists.json not there yet (Mystery Box Maker "
                     "being built)")]
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except ValueError as e:
        return [item("data_integrity", "box lists", RED, "box_lists.json: %s" % e)]
    known = known_weapon_names()
    bad = []
    lists = d.get("lists", d) if isinstance(d, dict) else {}
    for lname, entries in (lists.items() if isinstance(lists, dict) else []):
        for en in entries if isinstance(entries, list) else []:
            n = en.get("weapon") or en.get("name") or en.get("id") if isinstance(en, dict) else en
            if isinstance(n, str) and known and n.lower() not in known:
                bad.append("%s: unknown weapon %r" % (lname, n))
    return [item("data_integrity", "box lists", RED if bad else GREEN, "%d unknown name(s)" % len(bad), bad[:30])]


def _flatten_problems(r):
    if not r:
        return []
    if isinstance(r, (list, tuple)):
        if len(r) == 2 and all(isinstance(x, (list, tuple)) for x in r):  # (errors, warnings)
            return [str(x) for x in r[0]]
        return [str(x) for x in r]
    if isinstance(r, dict):
        if "errors" in r:
            return [str(x) for x in r["errors"]]
        return ["%s: %s" % (k, v) for k, v in r.items() if v]
    return [str(r)]


def _map_project_items(ctx):
    out = []
    try:
        import map_maker_core as M
    except Exception as e:  # noqa: BLE001
        return [item("data_integrity", "map projects", RED, "map_maker_core: %s" % e)]
    files = sorted(glob.glob(os.path.join(PROTO, "data", "maps", "*.json")))
    n_ok, n_cached, bad = 0, 0, []
    t0 = time.time()
    cache_p = os.path.join(DATA, "map_project_cache.json")
    try:
        with open(cache_p, encoding="utf-8") as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        cache = {}
    code_sig = "%s" % os.path.getmtime(os.path.join(HERE, "map_maker_core.py"))
    for p in files:
        if ctx.stopped():
            break
        try:
            stt = os.stat(p)
            sig = "%s|%s|%s" % (stt.st_mtime, stt.st_size, code_sig)
        except OSError:
            continue
        if cache.get(os.path.basename(p)) == sig:   # unchanged project + unchanged map_maker_core: passed before
            n_ok += 1
            n_cached += 1
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                head = json.load(fh)
        except ValueError as e:
            bad.append("%s: not valid JSON (%s)" % (os.path.basename(p), e))
            continue
        except OSError:
            continue
        if not isinstance(head, dict) or head.get("format") != "blackwing_map_maker":
            continue
        try:
            proj = M.load_project(p)
            M.derive_plan(proj)
            n_ok += 1
            cache[os.path.basename(p)] = sig
        except Exception as e:  # noqa: BLE001
            bad.append("%s: %s: %s" % (os.path.basename(p), type(e).__name__, str(e)[:200]))
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(cache_p, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, indent=0)
    except OSError:
        pass
    out.append(item("data_integrity", "map projects (load + derive_plan)", RED if bad else GREEN,
                    "%d project(s) build their plan (%d unchanged since they passed), %d fail" % (
                        n_ok, n_cached, len(bad)), bad[:40], secs=time.time() - t0))
    return out


# --------------------------------------------------------------------------------------------- BO3 outputs -----
def bo3_targets(cfg):
    """[None (= the BO3 project, the checker's default)] + every package folder our BO3 exports wrote"""
    out = [None]
    for d in cfg.get("bo3_output_dirs") or []:
        d = d if os.path.isabs(d) else os.path.join(PROTO, d)
        if not os.path.isdir(d):
            continue
        if _is_bo3_package(d):
            out.append(d)
            continue
        subs = [os.path.join(d, x) for x in sorted(os.listdir(d)) if os.path.isdir(os.path.join(d, x))]
        out += [x for x in subs if _is_bo3_package(x) or not x.endswith("_selftest")] or [d]
    return out


def _is_bo3_package(d):
    return any(os.path.isdir(os.path.join(d, x)) for x in ("zone", "source_data", "zone_source"))


def suite_bo3_outputs(ctx):
    cfg = ctx.cfg.get("bo3_checker") or {}
    script = None
    for s in cfg.get("scripts") or []:
        p = os.path.join(PROTO, s)
        if os.path.isfile(p):
            script = p
            break
    if not script:
        return [item("bo3_outputs", "BO3 checker", YELLOW, r"tools\bo3_map_checker.py not built yet (agent "
                     "claude-bo3-checker)")]
    out = []
    for tgt in bo3_targets(ctx.cfg):
        if ctx.stopped():
            break
        t0 = time.time()
        name = os.path.basename(tgt) if tgt else "BO3 project (default)"
        jp = os.path.join(ctx.out, "bo3check_%s.json" % re.sub(r"[^\w\-]+", "_", name))
        args = [py_exe(), script] + ([tgt] if tgt else []) + list(cfg.get("args") or []) + ["--json", jp, "--quiet"]
        rc, text = run_cmd(args, timeout=cfg.get("timeout_s", 900), cwd=os.path.dirname(script))
        ev = []
        try:
            with open(jp, encoding="utf-8") as fh:
                js = json.load(fh)
            fs = js.get("findings") or js.get("items") or []
            for f in fs:
                if isinstance(f, dict) and str(f.get("level", "")).lower() in ("red", "yellow"):
                    ev.append("%s %s: %s %s" % (f.get("level"), f.get("check", ""), f.get("message") or f.get("msg", ""),
                                                ("[%s]" % f.get("file")) if f.get("file") else ""))
        except (OSError, ValueError):
            ev = [ln for ln in text.splitlines() if ln.strip()][-20:]
        st = {0: GREEN, 1: YELLOW, 2: RED}.get(rc, YELLOW)
        det = {0: "green", 1: "yellow only", 2: "RED findings", 3: "could not run"}.get(rc, "exit %s" % rc)
        out.append(item("bo3_outputs", name, st, det + (" (%s)" % tgt if tgt else ""),
                        sorted(ev, key=lambda x: not x.lower().startswith("red"))[:40], secs=time.time() - t0))
    return out


# ---------------------------------------------------------------------------------------- in-game readiness ----
def suite_ingame_ready(ctx):
    out = []
    try:
        import auto_tester_core as C
    except Exception as e:  # noqa: BLE001
        return [item("ingame_ready", "auto_tester_core", RED, str(e))]
    pts = C.load_points()
    need = {"testall_startroom": "mustafar_startroom", "testall_f7_menu": "f7_menu", "testall_match": "bots / box",
            "testall_relics": "relics", "testall_newstuff": "newstuff", "testall_ownart": "ownart", "testall_caplab": "caplab", "testall_botbutton": "bot_button",
            "switch_test": "perkfx", "pack_match": "imported_maps"}
    for script, what in need.items():
        try:
            sc = C.load_script(script)
            probs = C.validate_script(sc, pts)
            cal = []
            for st in sc.get("steps") or []:
                at = st.get("at")
                if isinstance(at, str) and pts["points"].get(at, {}).get("calibrate") and not st.get("optional"):
                    cal.append(at)
            optcal = sorted({st.get("at") for st in sc.get("steps") or [] if isinstance(st.get("at"), str)
                             and pts["points"].get(st.get("at"), {}).get("calibrate") and st.get("optional")})
            if probs:
                out.append(item("ingame_ready", "script " + script, RED, "; ".join(probs)))
            elif cal:
                out.append(item("ingame_ready", "script " + script, YELLOW, "%s needs calibrated points first: %s "
                                "(Auto Tester > Calibrate point)" % (what, ", ".join(sorted(set(cal))))))
            else:
                out.append(item("ingame_ready", "script " + script, YELLOW if optcal else GREEN, "valid" + (
                    "; optional points still guesses: %s" % ", ".join(optcal) if optcal else "")))
        except Exception as e:  # noqa: BLE001
            out.append(item("ingame_ready", "script " + script, RED, str(e)))
    try:
        import kronos_folder_check as KF
        r = KF.scan()
        bad = [t for k, t in r["problems"] if k == "bad"]
        out.append(item("ingame_ready", "pictures and sounds in the game", YELLOW if bad else GREEN,
                        "%d of %d pictures, %d sounds, %s" % (r["images"], KF.CAP, r["audio"], "%d clashes or wrong files" % len(bad) if bad else "no clashes"), bad[:20]))
    except Exception as e:  # noqa: BLE001
        out.append(item("ingame_ready", "pictures and sounds in the game", RED, str(e)))
    mins = ctx.cfg.get("safety_minimums") or {}
    s = C.SAFETY
    weak = []
    if float(s.get("idle_seconds", 0)) < float(mins.get("idle_seconds", 120)):
        weak.append("idle_seconds %s < %s (raised in memory for our runs)" % (s.get("idle_seconds"),
                                                                             mins.get("idle_seconds")))
    for k in ("require_landscape", "block_remote_session"):
        if mins.get(k) and not s.get(k):
            weak.append("%s is off in safety.json (forced on for our runs)" % k)
    out.append(item("ingame_ready", "safety.json minimums", YELLOW if weak else GREEN,
                    "idle %ss, landscape %s, remote block %s" % (s.get("idle_seconds"), s.get("require_landscape"),
                                                                 s.get("block_remote_session")), weak))
    if C.IS_WIN:
        scr = C.screen_size()
        exp = C.expected_screen()
        ptsz = tuple(pts.get("screen") or ())
        ev = ["screen now %dx%d, safety expected %s, points.json drawn for %s" % (scr[0], scr[1], exp, ptsz)]
        st = GREEN
        if exp and tuple(exp) != tuple(scr):
            st = YELLOW
            ev.append("the input gate will WAIT until the screen is %s" % (exp,))
        if ptsz and tuple(ptsz) != tuple(scr):
            st = YELLOW
            ev.append("click points were measured on %s, screen is %dx%d: re-calibrate" % (ptsz, scr[0], scr[1]))
        out.append(item("ingame_ready", "screen", st, "%dx%d%s" % (scr[0], scr[1], " PORTRAIT" if C.screen_portrait()
                                                                    else ""), ev))
        pids = C.game_pids()
        out.append(item("ingame_ready", "BO7 closed", YELLOW if pids else GREEN,
                        "BO7 running (pid %s): in-game items wait / skip, never touch it" % pids if pids else
                        "BO7 not running"))
        ls = C.launcher_windows()
        out.append(item("ingame_ready", "Kronos launcher", GREEN if ls else YELLOW,
                        "launcher window open" if ls else "no launcher window: launch steps will fail (start it)"))
        rep = C.security_report()
        out.append(item("ingame_ready", "security prompts", RED if rep else GREEN,
                        "OPEN (owner must answer, never touched): " + rep if rep else "none"))
    try:
        import testmode_switch as T
        tm = T.read_store()
        out.append(item("ingame_ready", "test mode", RED if tm else GREEN,
                        "TEST MODE IS ON (testmode_switch.py off)" if tm else "off"))
    except Exception as e:  # noqa: BLE001
        out.append(item("ingame_ready", "test mode", YELLOW, str(e)))
    return out


# ============================================================================================ IN-GAME SUITES ====
class GameBusy(Exception):
    pass


class LiveTestAuthorizationRequired(Exception):
    """Raised before live suites do any work without explicit owner approval."""
    pass


def assert_game_closed(what):
    """the rule: nothing is written into kronos\\mods (switches, installs) while BO7 runs"""
    import auto_tester_core as C
    pids = C.game_pids() if C.IS_WIN else []
    if pids:
        raise GameBusy("BO7 is running (pid %s): not doing '%s' (never write kronos\\mods while BO7 runs)" % (
            pids, what))


def enforce_safety_minimums(cfg):
    """raise the shared Auto Tester safety settings to our minimums IN MEMORY (same dict object, so every
    Safety.wait_input_ok sees them): idle >= 120 s, landscape, remote sessions block."""
    import auto_tester_core as C
    mins = cfg.get("safety_minimums") or DEFAULT_CONFIG["safety_minimums"]
    s = C.SAFETY
    s["idle_seconds"] = max(float(s.get("idle_seconds") or 0), float(mins.get("idle_seconds", 120)))
    if mins.get("require_landscape", True):
        s["require_landscape"] = True
    if mins.get("block_remote_session", True):
        s["block_remote_session"] = True
    rp = [p.lower() for p in s.get("remote_processes") or []]
    for p in mins.get("remote_processes") or ["remoting_desktop"]:
        if p.lower() not in rp:
            s.setdefault("remote_processes", []).append(p)
    return s


def gate_status(cfg=None):
    """(open, why) for STARTING an in-game item: BO7 closed, no security prompt, user idle >= minimum, landscape,
    expected screen, no remote session. Read-only."""
    import auto_tester_core as C
    if not C.IS_WIN:
        return False, "not Windows"
    s = enforce_safety_minimums(cfg or load_config())
    pids = C.game_pids()
    if pids:
        return False, "BO7 is running (pid %s) - someone may be playing; never touched" % pids
    rep = C.security_report()
    if rep:
        return False, "security / UAC / firewall prompt open (owner answers it): " + rep
    ok, why = C.input_gate(C.user_idle_seconds(), "", C.screen_size(), C.remote_session_report(), s, None,
                           C.expected_screen())
    return ok, why


def wait_gate(ctx, poll=None, limit=None):
    """wait until gate_status is open; False when stopped / limit reached"""
    poll = poll or (ctx.cfg.get("watch") or {}).get("gate_poll_s", 10)
    t0, last = time.time(), None
    while not ctx.stopped():
        ok, why = gate_status(ctx.cfg)
        if ok:
            return True
        if why != last:
            ctx.log("  waiting before starting BO7: " + why)
            last = why
        if limit and time.time() - t0 > limit:
            return False
        ctx.stop.wait(poll)
    return False


def testmode(on):
    """-> (ok, text). OFF is verified: the store file must be gone."""
    import testmode_switch as T
    rc, text = run_cmd([py_exe(), os.path.join(HERE, "testmode_switch.py"), "on" if on else "off"], timeout=60)
    st = T.read_store()
    ok = (st is not None) if on else (st is None)
    return ok, (text.strip().splitlines() or ["rc %d" % rc])[0]


def switch_cmd(tool, args, timeout=120):
    assert_game_closed("%s %s" % (tool, " ".join(args)))
    return run_cmd([py_exe(), os.path.join(HERE, tool)] + list(args), timeout=timeout)


def close_game(log):
    import auto_tester_core as C
    if not C.game_pids():
        return
    for w in C.game_windows():
        try:
            C.user32.PostMessageW(w[0], C.WM_CLOSE, 0, 0)
        except Exception:  # noqa: BLE001
            pass
    for _ in range(40):
        if not C.game_pids():
            break
        time.sleep(1)
    if C.game_pids():
        import bo7_test_runner as TR
        TR.stop_game(log)
    log("  BO7 closed")


def log_since(pos):
    import auto_tester_core as C
    try:
        with open(C.LOG_FILE, "rb") as fh:
            fh.seek(pos)
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


def run_script_item(ctx, suite, name, script_name, overrides=None, pre=None, post=None, verify=None,
                    script_edit=None):
    """one in-game item through the Auto Tester: gate -> pre switches + test mode ON -> Runner (no 'finally' while
    BO7 may run) -> close BO7 -> post switches + test mode OFF (verified) -> verify(text_of_log, runner) -> item"""
    import auto_tester_core as C
    t0 = time.time()
    folder = os.path.join(ctx.out, re.sub(r"[^\w\-]+", "_", "%s_%s" % (suite, name)))
    script = C.load_script(script_name)
    if script_edit:
        script = script_edit(json.loads(json.dumps(script)))
    finals = script.pop("finally", None) or []
    if ctx.dry:
        r = C.Runner(script, overrides or {}, dry=True)
        rows = ["%2d. %s%s" % (i + 1, txt, "  [NOT CALIBRATED]" if cal else "") for part, i, txt, _p, cal in r.dry_run()]
        cal = [ln for ln in rows if "NOT CALIBRATED" in ln]
        return item(suite, name, YELLOW if cal else SKIP, "dry run: %d steps%s; pre %s; post %s" % (
            len(rows), ", %d click(s) not calibrated" % len(cal) if cal else "", pre or [], post or []), rows)
    if not wait_gate(ctx, limit=(ctx.cfg.get("ingame_gate_limit_s") or 0) or None):
        return item(suite, name, SKIP, "not started: stopped while waiting for the gate")
    ev, shots = [], []
    res, verdict = "ERROR", None
    pos = 0
    tm_ok = True
    try:
        for tool, args in pre or []:
            rc, text = switch_cmd(tool, args)
            ev.append("pre %s %s -> rc %d %s" % (tool, " ".join(args), rc, text.strip()[:300]))
            if rc != 0:
                raise RuntimeError("pre switch failed: %s %s" % (tool, " ".join(args)))
        assert_game_closed("test mode on")
        ok, text = testmode(True)
        ev.append("test mode ON: %s" % text)
        runner = C.Runner(script, overrides or {}, emit=lambda kind, **kw: kw.get("text") and ctx.log("    " + kw[
            "text"]) if kind == "log" else None, safety=ctx.get_safety(), folder=folder,
            gate_evidence=True)   # TESTER-EVIDENCE-244: a PASS needs gameplay evidence (else UNVERIFIED)
        try:
            pos = 0
            res = runner.run()
        finally:
            close_game(ctx.log)
        shots = [os.path.join(folder, os.path.basename(s)) for s in runner.shots]
        ev += ["%s %s: %s" % (r.get("status", "").upper(), r.get("label"), r.get("detail", ""))
               for r in runner.records if r.get("status") != "ok"][:20]
        if verify:
            verdict = verify(log_since(pos), runner, folder)
    except GameBusy as e:
        res = "BUSY"
        ev.append(str(e))
    except Exception as e:  # noqa: BLE001
        res = "ERROR"
        ev.append("%s: %s" % (type(e).__name__, e))
        ev.append(traceback.format_exc()[-800:])
    finally:
        try:
            close_game(ctx.log)
            for st in finals:
                if st.get("type") == "switch":
                    swname = str(C.expand(st, C.script_vars(script, overrides)).get("name"))
                    rc, text = switch_cmd(swname + "_switch.py", ["off"])
                    ev.append("finally %s_switch off -> rc %d" % (swname, rc))
            for tool, args in post or []:
                rc, text = switch_cmd(tool, args)
                ev.append("post %s %s -> rc %d" % (tool, " ".join(args), rc))
        except GameBusy as e:
            ev.append("post switches NOT run: %s" % e)
        tm_ok, text = testmode(False)
        ev.append("test mode OFF %s: %s" % ("verified" if tm_ok else "NOT VERIFIED", text))
    reason = ctx.safety.reason if ctx.safety else ""
    if res == "STOPPED":
        _after_stop(ctx)
    if res == "BUSY":
        st, det = SKIP, "BO7 busy - not touched"
    elif res == "STOPPED":
        st, det = YELLOW, "stopped (owner active too long / STOP / prompt): %s" % reason
    elif res.startswith(("UNVERIFIED", "STATIC-OK")):   # TESTER-EVIDENCE-244: no gameplay evidence, never GREEN
        st, det = YELLOW, "script %s" % res[:300]
    elif res.startswith("PASS"):
        st, det = (GREEN if res == "PASS" else YELLOW), "script %s" % res
    else:
        st, det = RED, "script %s" % res
    if verdict:
        vst, vdet, vev = verdict
        st = worst([st, vst]) if st != SKIP else st
        det += "; " + vdet
        ev = list(vev) + ev
    if not tm_ok:
        st = RED
        det += "; TEST MODE STILL ON"
    if any("not calibrated" in e for e in ev) and st == RED:
        st, det = YELLOW, det + " (click points not calibrated yet)"
    return item(suite, name, st, det, ev, shots, secs=time.time() - t0)


def _after_stop(ctx):
    """after an item stopped: a security prompt or STOP ends the whole run; anything else (owner busy too long,
    front window) only that item - the next item gets a fresh Safety"""
    s = ctx.safety
    if s is not None and s.stopped() and re.search(r"(?i)security|firewall|uac|STOP pressed|Esc held", s.reason or ""):
        ctx.stop.set()
    ctx.safety = None


def suite_mustafar_startroom(ctx):
    cfg = ctx.cfg["startroom"]
    dbg = os.path.join(KRONOS, cfg["dbg_file"])
    before = os.path.getmtime(dbg) if os.path.isfile(dbg) else 0

    def verify(_text, _runner, _folder):
        if not os.path.isfile(dbg) or os.path.getmtime(dbg) <= before:
            return YELLOW, "imp_startroom.json not updated by this run", [dbg]
        with open(dbg, encoding="utf-8") as fh:
            v = (json.load(fh).get("values") or {})
        moves = {k: v[k] for k in v if k.startswith("imp_startroom.start_move")}
        bad = {k: m for k, m in moves.items() if re.search(cfg["bad_regex"], str(m))}
        if not moves:
            return YELLOW, "no start_move line (player never moved onto the pad?)", [dbg]
        if bad:
            return RED, "player put back by the host (left the pad)", ["%s = %s" % kv for kv in bad.items()]
        return GREEN, "stayed on the pad", ["%s = %s" % kv for kv in moves.items()]
    return [run_script_item(ctx, "mustafar_startroom", "MUSTAFAR (Starting Room row 7)", cfg["script"],
                            verify=verify)]


def suite_imported_maps(ctx):
    import auto_tester_core as C
    import bo7_test_runner as TR
    import map_pick
    cfg = ctx.cfg["imported_maps"]
    maps = map_pick.list_maps()
    only = ctx.only.get("imported_maps")
    if only:
        maps = [m for m in maps if m["key"] in only]
    if not maps:
        return [item("imported_maps", "import bundle", YELLOW, "no imported maps listed (map_pick list)")]
    out = []
    prev = (map_pick.installed() or {}).get("key") or "none"
    bundle = os.path.basename(_import_bundle_dir() or "").replace("blackwing_import_", "") or None
    entries = {}
    try:
        import overnight_tester as OT
        entries = {e["key"]: e for e in OT.map_entries(OT.bundle_info(bundle), OT.config({}))} if bundle else {}
    except (Exception, SystemExit) as e:  # noqa: BLE001
        ctx.log("  (overnight_tester rows not read: %s)" % e)
    for m in maps:
        if ctx.stopped():
            break
        key = m["key"]
        t0 = time.time()
        ent = entries.get(key) or {}
        if ent.get("skip"):
            out.append(item("imported_maps", key, YELLOW, "not testable: %s" % ent["skip"]))
            continue
        try:
            plan = TR.make_plan(bundle=bundle, key=key, row=ent.get("row"), mode=ent.get("mode", "solo"),
                                minutes=cfg["minutes"], match_timeout=cfg["match_timeout"],
                                after="keep", out=os.path.join(ctx.out, "map_" + key))
        except (Exception, SystemExit) as e:  # noqa: BLE001
            out.append(item("imported_maps", key, RED, "no test plan: %s" % e))
            continue
        if ctx.dry:
            out.append(item("imported_maps", key, SKIP, "dry run: map_pick install %s, then %s row %s on %s, watch "
                            "%.0f min" % (key, plan["mode"], plan["row"], plan["host"], plan["minutes"])))
            continue
        if not wait_gate(ctx):
            break
        ev, shots, st, det = [], [], RED, ""
        try:
            assert_game_closed("map_pick install " + key)
            r = map_pick.install(key, dry_run=False, log=lambda s: ev.append(str(s)[:300]))
            if not (r or {}).get("ok", False):
                raise RuntimeError("map_pick install %s: %s" % (key, (r or {}).get("message")))
            testmode(True)
            saf = ctx.get_safety()
            match, pid, _att = TR.launch_and_wait(plan, ctx.log, saf, None)
            end, shots = TR.watch(plan, pid, ctx.log, saf, None) if match == "match" else ("no match", [])
            col = TR.collect(plan, t0, ctx.log)
            stp = TR.parse_selftest(col.get("selftest"))
            v = TR.verdict(match, end, stp)
            st = {"PASS": GREEN, "FAIL": RED}.get(v, YELLOW)
            det = "verdict %s (match %s, end %s)" % (v, match, end)
            ev += [str(x)[:400] for x in (col.get("status_lines") or col.get("lines") or [])][:20]
        except C.StopRun as e:
            st, det = YELLOW, "stopped: %s" % e
            _after_stop(ctx)
        except GameBusy as e:
            st, det = SKIP, str(e)
        except Exception as e:  # noqa: BLE001
            st, det = RED, "%s: %s" % (type(e).__name__, e)
        finally:
            close_game(ctx.log)
            ok, _t = testmode(False)
            if not ok:
                st, det = RED, det + "; TEST MODE STILL ON"
        out.append(item("imported_maps", key, st, det, ev, [s if isinstance(s, str) else s[0] for s in shots or []],
                        secs=time.time() - t0))
    if not ctx.dry:
        try:
            assert_game_closed("map_pick restore " + prev)
            map_pick.install(prev, dry_run=False, log=lambda s: None)
        except Exception as e:  # noqa: BLE001
            out.append(item("imported_maps", "restore pick", YELLOW, "could not restore %s: %s" % (prev, e)))
    return out


def suite_f7_menu(ctx):
    def verify(text, _r, _f):
        if "toggle v3.0 open=true" not in text:
            return YELLOW, "F7 did not open the menu (it only opens while bw_dev_menu is 1, so players don't see it)", []
        bad = re.findall(r"(?im)^.*(?:lua.*error|attempt to (?:call|index)).*$", text)
        return (RED, "%d Lua error line(s)" % len(bad), bad[:10]) if bad else (GREEN, "no Lua errors", [])
    return [run_script_item(ctx, "f7_menu", "F7 menu tabs", ctx.cfg["f7_menu"]["script"], verify=verify)]


def suite_perkfx(ctx):
    ids = ctx.only.get("perkfx") or []
    on_args = ["--only", ",".join(ids)] if ids else []

    def verify(_text, _r, folder):
        cmd = [py_exe(), os.path.join(HERE, ctx.cfg["perkfx"]["report_cmd"][0])] + ctx.cfg["perkfx"]["report_cmd"][1:]
        rc, rep = run_cmd(cmd + ["--out", os.path.join(folder, "perkfx_report.md")], timeout=300)
        fails = [ln for ln in rep.splitlines() if re.search(r"\bFAIL\b", ln)]
        try:
            with open(os.path.join(folder, "perkfx_report.md"), encoding="utf-8") as fh:
                md = fh.read()
            fails = [ln for ln in md.splitlines() if re.search(r"\|\s*FAIL\s*\|", ln)] or fails
            n_pass = len(re.findall(r"\|\s*PASS\s*\|", md))
        except OSError:
            md, n_pass = rep, 0
        if rc != 0 and not md:
            return YELLOW, "perktest_report --fx gave no table (rc %d)" % rc, [rep[-800:]]
        return (RED if fails else GREEN), "perk fx: %d PASS, %d FAIL%s" % (n_pass, len(fails), (
            " (perks %s)" % ",".join(ids)) if ids else ""), fails[:40]
    return [run_script_item(ctx, "perkfx", "perk fx sweep" + (" (%d changed)" % len(ids) if ids else " (all)"),
                            "switch_test", {"switch": "perkfx", "switch_on_args": on_args}, verify=verify)]


def suite_bots(ctx):
    c = ctx.cfg["bots"]

    def verify(text, _r, _f):
        dbg = re.findall(r"(?m)^.*%s.*$" % c["dbg_regex"], text)
        bought = [ln for ln in dbg if re.search(c["perk_regex"], ln)] or \
            re.findall(r"(?m)^.*bot \d+ bought .*$", text)
        if not dbg:
            return YELLOW, "no bw_bb_dbg lines in the log", []
        return (GREEN if bought else RED), "bots: %d bw_bb_dbg line(s), bought perks %s" % (
            len(dbg), "yes" if bought else "NO"), (bought or dbg)[-10:]
    return [run_script_item(ctx, "bots", "%d bots buy perks" % c["count"], c["script"],
                            {"watch_s": int(c["minutes"] * 60)},
                            pre=[("bot_brain_core.py", ["switch", "on", "--spawn", str(c["count"])])],
                            post=[("bot_brain_core.py", ["switch", "off"])], verify=verify)]


def suite_box_rounds(ctx):
    c = ctx.cfg["box_rounds"]

    def verify(text, _r, _f):
        sts, ev = [], []
        for ck in c.get("checks") or []:
            hits = re.findall(r"(?m)^.*(?:%s).*$" % ck["regex"], text)
            if ck.get("absent"):
                ok = not hits
            else:
                ok = bool(hits)
            sts.append(GREEN if ok else (RED if ck.get("need") else YELLOW))
            ev.append("%s %s: %s" % ("OK " if ok else "NO ", ck["name"], (hits[-1] if hits else "-")[:200]))
        return worst(sts), "; ".join(e.split(":")[0] for e in ev), ev
    return [run_script_item(ctx, "box_rounds", "box + rounds", c["script"], {"watch_s": int(c["minutes"] * 60)},
                            verify=verify)]


def relic_results(text):
    """the tester's lines "bw_rt_test_st = RESULT 1/13 n=1 ash_1 main=.. ..." -> [dict], one for each trial (the log may repeat a line)"""
    out = {}
    for no, of, n, rest in re.findall(r"(?m)bw_rt_test_st = RESULT (\d+)/(\d+) n=(\d+) (.*)$", text):
        d = dict(re.findall(r"(\w+)=(\S+)", rest))
        d.update(no=no, of=of, n=n, id=rest.split(" ")[0] if "=" not in rest.split(" ")[0] and rest[0] != "-" else "relic " + n)
        out[int(no)] = d
    return [out[k] for k in sorted(out)]


def relic_faults(r):
    """one RESULT -> (faults that make it red, faults that make it yellow)"""
    red, yel = [], []
    if r.get("ok") != "1":
        red.append({"noportal": "no portal opened", "60s": "not over after 60 s", "120s": "not over after 120 s", "lost": "the trial was lost"}.get(
            r.get("stop", ""), "stopped: " + r.get("stop", "?")))
    a, _s, b = r.get("refused", "0/0").partition("/")
    if a != b:
        red.append("a wrong hit counted (%s of %s refused)" % (a, b))
    for key, bad in (("perks", "perks did not come back"), ("shops", "shops stayed closed"), ("relics", "equipped relics did not come back"),
                     ("home", "not moved back"), ("reward", "no reward")):
        if r.get(key) == "NO" and not (key == "reward" and r.get("ok") != "1"):
            red.append(bad)
    if r.get("gun", "").endswith("/NO"):
        red.append("the handed out gun was not taken back")
    if r.get("ok") == "1":
        if r.get("there") == "here":
            yel.append("the trial stayed at the portal")
        elif r.get("there") != "yes":
            red.append("not moved to the trial place")
        if r.get("main") in ("boom", "sniper") and r.get("gun") == "-":
            yel.append("the gun did not come")
        if r.get("strong") == "0":
            yel.append("no strong enemies came")
        if r.get("kills") == "0" and r.get("main") != "hold":
            yel.append("no kill counted")
        if r.get("colour", "").endswith("-glow"):
            yel.append("our small glow instead of BO7's portal")
    return red, yel


def relic_verdict(text):
    """poi_reg.log of the relic portal test (relictest_switch.py) -> (status, plain words, evidence)"""
    ev = re.findall(r"(?m)^.*blackwing status: bw_(?:rt|ph)_\w+ = .*$", text)
    res = relic_results(text)
    if res:
        lines = re.findall(r"(?m)^.*bw_rt_test_st = RESULT .*$", text)
        want = max(int(r["of"]) for r in res)
        red = [r for r in res if relic_faults(r)[0]]
        yel = [r for r in res if r not in red and relic_faults(r)[1]]
        words = "%d of %d relic trials ran, %d without a fault" % (len(res), want, len(res) - len(red) - len(yel))
        for r in red + yel:
            words += "; %s (%s%s): %s" % (r["id"], r.get("main", "?"), "" if r.get("second", "-") == "-" else " + " + r["second"],
                                          ", ".join(relic_faults(r)[0] + relic_faults(r)[1]))
        if len(res) < want:
            words += "; the test stopped before the end of the list"
        return RED if red or len(res) < want else YELLOW if yel else GREEN, words, lines
    m = re.search(r"bw_rt_test_st = DONE (\S+) zombies=(\d+) paused=(\d) resumed=(\d)", text)
    if m:
        notes = []
        if m.group(2) == "0":
            notes.append("no trial zombies of ours spawned")
        if m.group(3) != "1":
            notes.append("the round was not paused")
        if m.group(4) != "1":
            notes.append("the round did not go on after")
        if "bw_rt_test_st = STEP" not in text:
            notes.append("no steps before the portal")
        if "BO7's own portal is there" not in text:
            notes.append("our small glow instead of BO7's portal")
        if "bo7 place 1" not in text:
            notes.append("the trial was not at BO7's own trial place")
        st = RED if m.group(4) != "1" else YELLOW if notes else GREEN
        return st, "steps done, portal opened, trial ran and ended (%s, %s zombies)%s" % (m.group(1), m.group(2), "".join(
            "; " + n for n in notes)), ev[-12:]
    if "bw_rt_gsc = loaded" not in text:
        return RED, "the relic script did not load", ev[-12:]
    if "bw_rt_test_st = TRIAL" in text:
        return RED, "the trial started but never ended", ev[-12:]
    if "bw_rt_test_st = PORTAL" in text:
        return RED, "the portal opened but the trial did not start", ev[-12:]
    return RED, "no relic portal opened (portals are off while an imported map is picked)", ev[-12:]


def suite_relics(ctx):
    return [run_script_item(ctx, "relics", "relic portal + trial", ctx.cfg["relics"]["script"],
                            pre=[("relictest_switch.py", ["on"])], post=[("relictest_switch.py", ["off"])],
                            verify=lambda text, _r, _f: relic_verdict(text))]


def newstuff_verdict(text):
    """poi_reg.log of the traps / lighting / power-ups test (newtest_switch.py) -> (status, plain words, evidence)"""
    ev = re.findall(r"(?m)^.*blackwing status: bw_(?:nt|tfx|pu|fx)_\w+ = .*$", text)[-20:]
    if "bw_tfx_gsc = loaded" not in text:
        return RED, "the traps + lighting script did not load", ev
    good, bad = [], []
    lights = re.findall(r"bw_nt_st = LIGHT (\w+) set=(\w*)", text)
    n = sum(a == b for a, b in lights)
    (good if n >= 6 else bad).append("lighting %d of 6 presets set" % n)
    m = re.search(r"bw_nt_st = POWERUP before=(\d+) after=(\d+)", text)
    if m and int(m.group(2)) > int(m.group(1)):
        good.append("power-up gave %d points" % (int(m.group(2)) - int(m.group(1))))
    else:
        bad.append("the points power-up gave nothing" if m else "the power-up test did not run")
    m = re.search(r"bw_nt_st = THEMED dropped=(\w+)", text)
    (good if m and m.group(1) != "nothing" else bad).append("Star Wars power-up %s" % (m.group(1) if m else "did not run"))
    m = re.search(r"bw_nt_st = TRAP near=(\d+) killed=(\d+)", text)
    if m and m.group(2) != "0":
        good.append("trap killed %s zombies" % m.group(2))
    elif m and m.group(1) == "0":
        bad.append("trap: no zombie came close, not proven")
    else:
        bad.append("the trap killed nothing" if m else "the trap test did not run")
    return RED if bad else GREEN, "; ".join(bad + good), ev


def suite_newstuff(ctx):
    return [run_script_item(ctx, "newstuff", "traps, lighting, power-ups", ctx.cfg["newstuff"]["script"],
                            pre=[("newtest_switch.py", ["on"])], post=[("newtest_switch.py", ["off"])],
                            verify=lambda text, _r, _f: newstuff_verdict(text))]


def ownart_verdict(text):
    """the log only proves the game took the icons; whether our picture shows is in the screenshots -> never green by itself"""
    ev = re.findall(r"(?m)^.*(?:blackwing status: bw_oa_\w+ = |images: bw_oa_).*$", text)[-20:]
    if "bw_oa_st = PLACED" in text:
        tex = len(re.findall(r"images: bw_oa_\w+ texture (?!0{8})[0-9a-f]{8}", text))
        return YELLOW, "2 pictures pinned in the world, %d of our pictures loaded: LOOK at the screenshots ownart_1 / ownart_2" % tex, ev
    if "bw_oa_st = NOICON" in text:
        return RED, "BO7 gave no icon for a spot in the world", ev
    return RED, "the own art script did not run", ev


def suite_ownart(ctx):
    return [run_script_item(ctx, "ownart", "pictures of our own model", ctx.cfg["ownart"]["script"],
                            pre=[("ownart_switch.py", ["on"])], post=[("ownart_switch.py", ["off"])],
                            verify=lambda text, _r, _f: ownart_verdict(text))]


def caplab_verdict(text):
    """the script's own answers; pictures are judged by a person -> yellow at best"""
    ev = re.findall(r"(?m)^.*blackwing status: bw_cl_\w+ = .*$", text)[-30:]
    last = re.findall(r"bw_cl_st = ([^\r\n]*)", text)
    if not last:
        return RED, "the lab script did not run", ev
    if "DONE" not in last[-1]:
        return RED, "the lab stopped in step: " + last[-1], ev
    if "stock 1 nonsense 0" not in text:
        return RED, "the model check itself gives wrong answers", ev
    return YELLOW, "lab finished, answers saved: LOOK at the screenshots caplab_1 (pink numbers = our pictures work) and caplab_2", ev


def suite_caplab(ctx):
    return [run_script_item(ctx, "caplab", "what can BO7 do with our own files", ctx.cfg["caplab"]["script"],
                            pre=[("bo7_capability_lab.py", ["on"])], post=[("bo7_capability_lab.py", ["off"]), ("bo7_capability_lab.py", ["learn"])],
                            verify=lambda text, _r, _f: caplab_verdict(text))]


def suite_bot_button(ctx):
    def verify(text, _r, _f):
        ev = re.findall(r"(?m)^.*blackwing playerbots: real bots: .*$", text)[-12:]
        if "small BOTS button shown" not in text:
            return RED, "the BOTS button never showed in the lobby", ev
        if "CLICK 'BOTS" not in text:
            return RED, "the BOTS button did not react to the click", ev
        if "real bots: target reached" not in text:
            return RED, "the box opened but no bot joined", ev
        return GREEN, "button opens, one bot joined", ev
    return [run_script_item(ctx, "bot_button", "BOTS button in the lobby", ctx.cfg["bot_button"]["script"], verify=verify)]


# ============================================================================================ REGISTRY + RUN ====
SUITES = [
    # id, group, title, function
    ("unit_tests", "offline", "Unit tests (tools\\tests)", suite_unit_tests),
    ("gsc_pool", "offline", "GSC pool (4 MB + 64 slots)", suite_gsc_pool),
    ("gsc_compile", "offline", "GSC compile (bundles, start room, map packs)", suite_gsc_compile),
    ("game_log", "offline", "Did BO7 take our scripts in the last match", suite_game_log),
    ("lua", "offline", "Lua syntax + no new globals", suite_lua),
    ("collision", "offline", "Collision (guard, stair treads, walk test)", suite_collision),
    ("release_check", "offline", "release_check", suite_release_check),
    ("publish_safety", "offline", "publish_safety on the release set", suite_publish_safety),
    ("tool_start", "offline", "Every tool window starts", suite_tool_start),
    ("data_integrity", "offline", "Data integrity (perks, gums, relics, EE, box, maps)", suite_data_integrity),
    ("bo3_outputs", "offline", "BO3 outputs (BO3 checker)", suite_bo3_outputs),
    ("ingame_ready", "offline", "In-game readiness (read-only)", suite_ingame_ready),
    ("mustafar_startroom", "ingame", "MUSTAFAR start room (stays on pad, N/E/S/W)", suite_mustafar_startroom),
    ("imported_maps", "ingame", "Imported maps, one at a time", suite_imported_maps),
    ("f7_menu", "ingame", "F7 menu smoke (each tab)", suite_f7_menu),
    ("bot_button", "ingame", "BOTS button in the lobby", suite_bot_button),
    ("relics", "ingame", "Relic portal + trial", suite_relics),
    ("newstuff", "ingame", "Traps, lighting presets, power-ups", suite_newstuff),
    ("ownart", "ingame", "Pictures of our own model in the world", suite_ownart),
    ("caplab", "ingame", "Capability lab (our pictures on objects, camos, paths)", suite_caplab),
    ("perkfx", "ingame", "Perk FX sweep (215 perks)", suite_perkfx),
    ("bots", "ingame", "Bots (add 4, bought perks)", suite_bots),
    ("box_rounds", "ingame", "Box + rounds", suite_box_rounds),
]
SUITE_BY_ID = {s[0]: s for s in SUITES}
OFFLINE_IDS = [s[0] for s in SUITES if s[1] == "offline"]
INGAME_IDS = [s[0] for s in SUITES if s[1] == "ingame"]


def run_suites(ids, log=print, cfg=None, out=None, overnight=False, dry_ingame=False, stop=None, only=None,
               on_item=None, title="Test Everything", chat=None, allow_live=False):
    """run the suites in `ids` (SUITES order) -> report dict; writes report.html / report.md / report.json"""
    ingame = any(i in INGAME_IDS for i in ids) and not dry_ingame
    if ingame and not allow_live:
        raise LiveTestAuthorizationRequired(
            "in-game suites require an explicit owner confirmation; pass allow_live=True only after confirmation")
    # chat: True / False = post the plain report to the group chat or not; None = only after an overnight run
    cfg = cfg or load_config()
    if chat is None:
        chat = overnight and bool((cfg.get("group_chat") or {}).get("overnight", True))
    ctx = Ctx(log, cfg, out, dry=dry_ingame, stop=stop, only=only)
    if ingame:
        enforce_safety_minimums(cfg)
        os.environ["BW_TESTALL_RUNNING"] = "1"
    try:
        rep = _run_suites(ids, log, cfg, ctx, overnight, on_item, title)
        if chat and not dry_ingame and rep["suites"]:
            try:
                import chat_report
                rep["chat"] = chat_report.post(rep, log=log)
            except Exception as e:  # noqa: BLE001
                log("group chat: not posted (%s: %s)" % (type(e).__name__, e))
        return rep
    finally:
        if ingame:
            os.environ.pop("BW_TESTALL_RUNNING", None)


def _run_suites(ids, log, cfg, ctx, overnight, on_item, title):
    t_start = time.time()
    rep = {"title": title, "started": datetime.datetime.now().isoformat(timespec="seconds"), "folder": ctx.out,
           "overnight": overnight, "suites": []}
    for sid, group, stitle, fn in SUITES:
        if sid not in ids or ctx.stopped():
            continue
        log("== %s" % stitle)
        t0 = time.time()
        try:
            items = fn(ctx)
        except Exception as e:  # noqa: BLE001
            items = [item(sid, stitle, RED, "suite crashed: %s: %s" % (type(e).__name__, e),
                          [traceback.format_exc()[-1500:]])]
        if overnight and sid in (cfg.get("flaky_suites") or []) and not ctx.stopped():
            items = _retry_flaky(ctx, sid, fn, items, log)
        srep = {"id": sid, "group": group, "title": stitle, "items": items, "secs": round(time.time() - t0, 1),
                "status": worst([i["status"] for i in items]) if items else SKIP}
        rep["suites"].append(srep)
        log("   -> %s  (%s)" % (srep["status"].upper(), counts_text(items)))
        if on_item:
            on_item(srep)
        write_report(rep)
    rep["secs"] = round(time.time() - t_start, 1)
    rep["status"] = worst([s["status"] for s in rep["suites"]]) if rep["suites"] else SKIP
    rep["stopped"] = ctx.stopped()
    paths = write_report(rep)
    log("REPORT %s" % paths["html"])
    return rep


def _retry_flaky(ctx, sid, fn, items, log):
    """overnight: rerun a suite whose items went red, once; an item that passes the second time = yellow 'flaky'"""
    if not any(i["status"] == RED for i in items):
        return items
    red = {i["name"] for i in items if i["status"] == RED}
    log("   retrying %d red item(s) of %s once (overnight)" % (len(red), sid))
    if sid == "unit_tests":
        again = {}
        for it in suite_unit_tests(ctx, [os.path.join(HERE, "tests", n + ".py") for n in red]):
            again[it["name"]] = it["status"] != RED
    elif sid == "tool_start":
        again = {}
        tools = [p for p in pyw_tools() if os.path.basename(p) in red]
        for it in suite_tool_start(ctx, tools):
            again[it["name"]] = it["status"] != RED
    else:
        again = {}
        if sid == "imported_maps":
            ctx.only["imported_maps"] = sorted(red)
        for it in fn(ctx):
            again[it["name"]] = it["status"] != RED
    for i in items:
        if i["status"] == RED and again.get(i["name"]):
            i["status"] = YELLOW
            i["detail"] = "FLAKY: red, passed on the retry - " + i["detail"]
        elif i["status"] == RED:
            i["detail"] = "red twice (retried once) - " + i["detail"]
    return items


def counts_text(items):
    c = {}
    for i in items:
        c[i["status"]] = c.get(i["status"], 0) + 1
    return ", ".join("%d %s" % (c[k], k) for k in (GREEN, YELLOW, RED, SKIP) if c.get(k))


# ================================================================================================= REPORT ======
COLORS = {GREEN: "#1f9d55", YELLOW: "#d69e2e", RED: "#e3342f", SKIP: "#8795a1"}


def write_report(rep):
    folder = rep["folder"]
    os.makedirs(folder, exist_ok=True)
    paths = {"html": os.path.join(folder, "report.html"), "md": os.path.join(folder, "report.md"),
             "json": os.path.join(folder, "report.json")}
    with open(paths["json"], "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    with open(paths["md"], "w", encoding="utf-8") as fh:
        fh.write(report_md(rep))
    with open(paths["html"], "w", encoding="utf-8") as fh:
        fh.write(report_html(rep))
    # the day folder's report.html = the newest run (D:\zm_bo7_logs\testall_<date>\report.html)
    day = os.path.dirname(folder)
    try:
        with open(os.path.join(day, "report.html"), "w", encoding="utf-8") as fh:
            fh.write(report_html(rep, prefix=os.path.basename(folder) + "/"))
        with open(os.path.join(day, "report.md"), "w", encoding="utf-8") as fh:
            fh.write(report_md(rep))
    except OSError:
        pass
    return paths


def report_md(rep):
    L = ["# %s - %s" % (rep.get("title", "Test Everything"), rep.get("started")), "",
         "Overall: **%s**%s  -  folder `%s`" % (str(rep.get("status", "running")).upper(),
                                                 " (overnight, flaky retried once)" if rep.get("overnight") else "",
                                                 rep["folder"]), ""]
    for s in rep["suites"]:
        L.append("## %s %s - %s (%s)" % (_dot_md(s["status"]), s["title"], s["status"].upper(), counts_text(s["items"])))
        items = sorted(s["items"], key=lambda x: RANK[x["status"]])
        ng = sum(1 for i in items if i["status"] == GREEN)
        for i in items:
            if ng > 12 and i["status"] == GREEN:
                continue
            L.append("- %s **%s** - %s" % (_dot_md(i["status"]), i["name"], i["detail"]))
            if i["status"] in (RED, YELLOW):
                for e in i["evidence"][:6]:
                    L.append("    - `%s`" % e.replace("`", "'").replace("\n", " | ")[:300])
        L.append("")
    return "\n".join(L) + "\n"


def _dot_md(st):
    return {GREEN: "[G]", YELLOW: "[Y]", RED: "[R]", SKIP: "[-]"}[st]


def report_html(rep, prefix=""):
    e = html.escape
    rows = []
    for s in rep["suites"]:
        rows.append('<section><h2><span class="dot %s"></span>%s <small>%s &middot; %s &middot; %.0f s</small></h2>' % (
            s["status"], e(s["title"]), s["status"].upper(), e(counts_text(s["items"])), s["secs"]))
        rows.append("<table>")
        items = sorted(s["items"], key=lambda x: RANK[x["status"]])
        greens = [i for i in items if i["status"] == GREEN]
        fold = len(greens) > 12
        for i in items:
            if fold and i is greens[0]:
                rows.append('</table><details><summary>%d green items</summary><table>' % len(greens))
            ev = ""
            if i["evidence"] or i["shots"]:
                pre = e("\n".join(i["evidence"]))
                imgs = "".join('<a href="%s"><img src="%s" loading="lazy"></a>' % (
                    e(_rel(p, rep["folder"], prefix)), e(_rel(p, rep["folder"], prefix))) for p in i["shots"])
                ev = '<details%s><summary>evidence</summary><pre>%s</pre>%s</details>' % (
                    " open" if i["status"] == RED else "", pre, imgs)
            rows.append('<tr><td><span class="dot %s"></span></td><td class="n">%s</td><td>%s%s</td><td class="t">%s s</td>'
                        '</tr>' % (i["status"], e(i["name"]), e(i["detail"]), ev, i["secs"]))
        rows.append("</table>%s</section>" % ("</details>" if fold else ""))
    st = rep.get("status", "running")
    return """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Test Everything</title><style>
:root{--bg:#fff;--fg:#1a202c;--mut:#718096;--line:#e2e8f0;--pre:#f7fafc}
@media (prefers-color-scheme:dark){:root{--bg:#16181d;--fg:#e2e8f0;--mut:#a0aec0;--line:#2d3748;--pre:#1e2128}}
body{background:var(--bg);color:var(--fg);font:14px/1.45 Segoe UI,system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:16px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 6px}small{color:var(--mut);font-weight:400}
table{border-collapse:collapse;width:100%%}td{border-top:1px solid var(--line);padding:5px 6px;vertical-align:top}
td.n{font-weight:600;white-space:nowrap}td.t{color:var(--mut);white-space:nowrap;text-align:right}
.dot{display:inline-block;width:11px;height:11px;border-radius:50%%;margin-right:6px}
.green{background:#1f9d55}.yellow{background:#d69e2e}.red{background:#e3342f}.skip{background:#8795a1}
pre{background:var(--pre);padding:8px;overflow:auto;max-height:320px;white-space:pre-wrap;font-size:12px}
img{max-width:320px;margin:4px;border:1px solid var(--line)}summary{cursor:pointer;color:var(--mut)}
</style></head><body><h1><span class="dot %s"></span>%s</h1><div><small>%s &middot; overall %s%s &middot; %s</small></div>
%s</body></html>""" % (st, e(rep.get("title", "Test Everything")), e(rep.get("started", "")), str(st).upper(),
                       " &middot; overnight (flaky retried once)" if rep.get("overnight") else "",
                       e(rep["folder"]), "\n".join(rows))


def _rel(p, folder, prefix):
    try:
        return prefix + os.path.relpath(p, folder).replace("\\", "/")
    except ValueError:
        return "file:///" + p.replace("\\", "/")


def notify(title, text):
    """a desktop balloon (no install needed); never raises"""
    ps = ("Add-Type -AssemblyName System.Windows.Forms; $n = New-Object System.Windows.Forms.NotifyIcon; "
          "$n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true; "
          "$n.ShowBalloonTip(10000, '%s', '%s', 'Info'); Start-Sleep 11; $n.Dispose()" % (
              title.replace("'", "''")[:60], text.replace("'", "''")[:250]))
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps], creationflags=NOWIN)
    except OSError:
        pass


# ================================================================================================= QUEUE =======
def _qlock(path, wait=10.0):
    lk = path + ".lock"
    t0 = time.time()
    while True:
        try:
            fd = os.open(lk, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return lk
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lk) > 30:
                    os.remove(lk)
                    continue
            except OSError:
                pass
            if time.time() - t0 > wait:
                return None
            time.sleep(0.1)


def read_queue(path=None):
    try:
        with open(path or QUEUE_FILE, encoding="utf-8") as fh:
            q = json.load(fh)
        return q if isinstance(q, dict) and isinstance(q.get("items"), list) else {"items": []}
    except (OSError, ValueError):
        return {"items": []}


def _write_queue(q, path=None):
    path = path or QUEUE_FILE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    q["items"] = q["items"][-200:]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(q, fh, indent=1)
    os.replace(tmp, path)


def update_queue(fn, path=None):
    """fn(queue_dict) under the queue lock; -> fn's return"""
    path = path or QUEUE_FILE
    lk = _qlock(path)
    try:
        q = read_queue(path)
        r = fn(q)
        _write_queue(q, path)
        return r
    finally:
        if lk:
            try:
                os.remove(lk)
            except OSError:
                pass


KIND_TO_SUITE = {"startroom": "mustafar_startroom", "map": "imported_maps", "perks": "perkfx", "menu": "f7_menu",
                 "box": "box_rounds", "rounds": "box_rounds", "bots": "bots", "other": "box_rounds"}


def enqueue(kind, target="", ids=(), source="", note="", path=None):
    """for makers / build scripts: queue a targeted test. kind: startroom | map | perks | menu | box | rounds | bots |
    other. A queued (not yet run) item of the same kind + target is merged (ids added). Never raises."""
    if os.environ.get("BW_TESTALL_RUNNING") and source != "watch":
        return None  # our own in-game run installs / switches: never queue a test of the test
    try:
        kind = kind if kind in KIND_TO_SUITE else "other"

        def add(q):
            for it in q["items"]:
                if it.get("state") == "queued" and it.get("kind") == kind and it.get("target", "") == (target or ""):
                    it["ids"] = sorted(set(it.get("ids") or []) | set(ids or []))
                    it["ts"] = time.time()
                    it["source"] = ", ".join(sorted(set(filter(None, (it.get("source", "") + ", " + source)
                                                                .split(", ")))))
                    return it["id"]
            iid = "%s_%d" % (datetime.datetime.now().strftime("%m%d_%H%M%S"), len(q["items"]))
            q["items"].append({"id": iid, "ts": time.time(), "when": datetime.datetime.now().isoformat(
                timespec="seconds"), "kind": kind, "target": target or "", "ids": sorted(set(ids or [])),
                "source": source, "note": note, "state": "queued"})
            return iid
        return update_queue(add, path)
    except Exception:  # noqa: BLE001
        return None


def next_queued(path=None):
    for it in read_queue(path)["items"]:
        if it.get("state") == "queued":
            return it
    return None


def set_item_state(iid, state, result=None, path=None):
    def f(q):
        for it in q["items"]:
            if it["id"] == iid:
                it["state"] = state
                it["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
                if result is not None:
                    it["result"] = result
    update_queue(f, path)


# ------------------------------------------------------------------------------------------------ state ---------
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"watch": False}


def save_state(**kw):
    st = load_state()
    st.update(kw)
    os.makedirs(DATA, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)
    return st


# ================================================================================================= WATCH =======
WATCH_EXT = (".gsc", ".lua", ".json", ".csv", ".gscc")


def watch_roots():
    roots = [MODS]
    roots += glob.glob(os.path.join(STAGING_MODS, "blackwing_startroom*"))
    return roots


def snapshot(roots=None, extra_files=None):
    """{path: (mtime, size)} of the files whose change means 'something was built / installed'"""
    snap = {}
    for root in roots or watch_roots():
        if not os.path.isdir(root):
            continue
        for d, dirs, fs in os.walk(root):
            dirs[:] = [x for x in dirs if x.lower() not in ("compiled", "__pycache__", "backup", "backups")]
            for f in fs:
                if not f.lower().endswith(WATCH_EXT) or f.lower().endswith("_on_post.lua"):
                    continue
                p = os.path.join(d, f)
                try:
                    stt = os.stat(p)
                    snap[p] = (stt.st_mtime, stt.st_size)
                except OSError:
                    pass
    for p in extra_files if extra_files is not None else [os.path.join(PROTO, "data", "perks", "perks.json"),
                                                          os.path.join(PROTO, "data", "box_lists.json")]:
        try:
            stt = os.stat(p)
            snap[p] = (stt.st_mtime, stt.st_size)
        except OSError:
            pass
    return snap


def diff_snap(old, new):
    return sorted(p for p in set(old) | set(new) if old.get(p) != new.get(p))


def classify(paths, mods=None):
    """changed files -> [(kind, target)] (unique)"""
    mods = os.path.normcase(mods or MODS)
    out = []
    for p in paths:
        n = os.path.normcase(p)
        low = n.replace("/", "\\")
        base = os.path.basename(low)
        if base == "perks.json" or "zm_blackwing_perks" in base or "perks_data" in base or "\\custom_perks\\" in low:
            k = ("perks", "")
        elif "box_lists" in base or "\\bo6box" in low or "zm_blackwing_box" in base:
            k = ("box", "")
        elif "startroom" in low:
            k = ("startroom", "mustafar")
        elif "\\blackwing_import_" in low:
            m = re.search(r"\\blackwing_import_([^\\]+)", low)
            k = ("map", _pack_key(p, m.group(1) if m else ""))
        elif "botbrain" in low or "playerbots" in low:
            k = ("bots", "")
        elif low.endswith(".lua") and "\\blackwing_menu\\" in low:
            k = ("menu", "")
        elif "round" in base:
            k = ("rounds", "")
        elif low.startswith(mods):
            k = ("other", "")
        else:
            continue
        if k not in out:
            out.append(k)
    return out


def _pack_key(path, folder):
    """the import pack key of a changed file under mods\\blackwing_import_<x> (pack.json 'key' when there)"""
    d = path
    while d and os.path.basename(os.path.dirname(d)).lower() != "mods":
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    try:
        with open(os.path.join(d, "pack.json"), encoding="utf-8") as fh:
            return json.load(fh).get("key") or ("imp_" + folder)
    except (OSError, ValueError):
        return folder if folder.startswith("imp_") else "imp_" + folder


def perk_ids_changed(old_text, new_text):
    def by_id(t):
        try:
            d = json.loads(t)
            ps = d["perks"] if isinstance(d, dict) else d
            return {p.get("id"): json.dumps(p, sort_keys=True) for p in ps}
        except (ValueError, KeyError, TypeError):
            return {}
    a, b = by_id(old_text or ""), by_id(new_text or "")
    return sorted(k for k in set(a) | set(b) if k and a.get(k) != b.get(k) and k in b)


class Watcher:
    """the WATCH / AUTO loop (runs in a thread of the window): see the module doc"""

    def __init__(self, log=print, cfg=None, on_report=None, blocked=None):
        self.log, self.cfg = log, cfg or load_config()
        self.blocked = blocked or (lambda: False)   # e.g. the window's own manual run is going on
        self.stop = threading.Event()
        self.busy = threading.Event()
        self.on_report = on_report
        self.thread = None
        self._perks_text = self._read_perks()

    @staticmethod
    def _read_perks():
        try:
            with open(os.path.join(PROTO, "data", "perks", "perks.json"), encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def halt(self):
        self.stop.set()

    def loop(self):
        w = self.cfg.get("watch") or {}
        snap = snapshot()
        pending, last_change = set(), 0.0
        self.log("WATCH on: watching %d files (kronos\\mods + start room staging + perks.json); queue %s" % (
            len(snap), QUEUE_FILE))
        while not self.stop.is_set():
            self.stop.wait(w.get("poll_s", 15))
            if self.stop.is_set():
                break
            if self.busy.is_set():
                continue
            new = snapshot()
            ch = diff_snap(snap, new)
            snap = new
            if ch:
                pending |= set(ch)
                last_change = time.time()
                self.log("watch: %d file(s) changed (%s ...)" % (len(ch), os.path.basename(ch[0])))
            if pending and time.time() - last_change >= w.get("settle_s", 30):
                self.queue_changes(sorted(pending))
                pending = set()
            it = None if self.blocked() else next_queued()
            if it:
                self.run_item(it)
                snap = snapshot()  # our own run's switch files must not queue another run
        self.log("WATCH off")

    def queue_changes(self, paths):
        for kind, target in classify(paths):
            ids = []
            if kind == "perks":
                txt = self._read_perks()
                ids = perk_ids_changed(self._perks_text, txt)
                self._perks_text = txt
            iid = enqueue(kind, target, ids, source="watch", note="%d changed file(s): %s" % (
                len(paths), ", ".join(os.path.basename(p) for p in paths[:5])))
            self.log("watch: queued %s %s%s (%s)" % (kind, target, " ids %s" % ",".join(ids[:10]) if ids else "", iid))

    def run_item(self, it):
        suite = KIND_TO_SUITE.get(it["kind"], "box_rounds")
        if suite in INGAME_IDS:
            reason = "automatic watch cannot start BO7; open Test Everything and confirm the live suite manually"
            set_item_state(it["id"], "blocked", {"status": SKIP, "error": reason})
            self.log("watch: blocked %s; explicit in-game confirmation is required" % it["id"])
            return
        only = {}
        if suite == "imported_maps" and it.get("target"):
            only["imported_maps"] = [it["target"]]
        if suite == "perkfx" and it.get("ids"):
            only["perkfx"] = it["ids"]
        self.busy.set()
        set_item_state(it["id"], "running")
        self.log("watch: running queued %s -> offline quick checks, then %s" % (it["id"], suite))
        try:
            rep = run_suites(["gsc_pool", "lua", "data_integrity", suite], log=self.log, cfg=self.cfg,
                             stop=self.stop, only=only, title="Watch: %s %s" % (it["kind"], it.get("target", "")))
            st = rep.get("status", SKIP)
            state = "done" if st in (GREEN, YELLOW) else ("stopped" if rep.get("stopped") else "failed")
            set_item_state(it["id"], state, {"status": st, "report": os.path.join(rep["folder"], "report.html")})
            notify("Blackwing Test Everything", "%s %s: %s - %s" % (it["kind"], it.get("target", ""), st.upper(),
                                                                   rep["folder"]))
            if self.on_report:
                self.on_report(rep)
        except Exception as e:  # noqa: BLE001
            set_item_state(it["id"], "failed", {"error": str(e)})
            self.log("watch: item failed: %s" % e)
        finally:
            self.busy.clear()


# =================================================================================================== CLI ========
def main(argv):
    if "--help" in argv or "-h" in argv:
        print("""Blackwing Test Everything

Usage:
  py -3.12 tools\\test_everything_core.py --help
  py -3.12 tools\\test_everything_core.py --list
  py -3.12 tools\\test_everything_core.py --queue
  py -3.12 tools\\test_everything_core.py --suites <comma-separated-suite-ids>
  py -3.12 tools\\test_everything_core.py --all --authorize-ingame [--overnight]
  py -3.12 tools\\test_everything_core.py --ingame-dry-run

With no suite option, only offline checks run. Any live suite requires the
--authorize-ingame flag after explicit owner approval. --ingame-dry-run only
prints the in-game plan.
This help command only prints this text and exits; it does not run suites,
launch BO7, install or deploy files, or change the test queue.""")
        return 0
    if "--smoke-pyw" in argv:
        p = argv[argv.index("--smoke-pyw") + 1]
        ms = int(argv[argv.index("--ms") + 1]) if "--ms" in argv else 2500
        da = int(argv[argv.index("--dump-after") + 1]) if "--dump-after" in argv else 0
        smoke_pyw(p, ms, da)
        return 0
    if "--list" in argv:
        for sid, group, title, _fn in SUITES:
            print("%-20s %-8s %s" % (sid, group, title))
        return 0
    if "--queue" in argv:
        for it in read_queue()["items"][-30:]:
            print("%-18s %-8s %-9s %-24s %s %s" % (it["id"], it.get("state"), it["kind"], it.get("target", ""),
                                                   ",".join(it.get("ids") or [])[:40], it.get("result") or ""))
        return 0
    if "--enqueue" in argv:
        kind = argv[argv.index("--enqueue") + 1]
        target = argv[argv.index("--target") + 1] if "--target" in argv else ""
        ids = argv[argv.index("--ids") + 1].split(",") if "--ids" in argv else []
        src = argv[argv.index("--source") + 1] if "--source" in argv else "cli"
        print(enqueue(kind, target, ids, src))
        return 0
    if "--suites" in argv:
        ids = argv[argv.index("--suites") + 1].split(",")
    elif "--all" in argv:
        ids = OFFLINE_IDS + INGAME_IDS
    elif "--ingame-dry-run" in argv:
        ids = INGAME_IDS
    else:
        ids = OFFLINE_IDS
    unknown = [i for i in ids if i not in SUITE_BY_ID]
    if unknown:
        print("unknown suite(s): %s (see --list)" % ", ".join(unknown))
        return 2
    live_requested = any(i in INGAME_IDS for i in ids) and "--ingame-dry-run" not in argv
    if live_requested and "--authorize-ingame" not in argv:
        print("BLOCKED: live BO7 suites require explicit owner approval; rerun with --authorize-ingame only after approval.")
        return 3
    rep = run_suites(ids, log=lambda s: print(s, flush=True), overnight="--overnight" in argv,
                     dry_ingame="--ingame-dry-run" in argv,
                     allow_live=live_requested and "--authorize-ingame" in argv,
                     chat=True if "--chat" in argv else False if "--no-chat" in argv else None)
    print("OVERALL %s  %s" % (rep["status"].upper(), os.path.join(rep["folder"], "report.html")))
    return {GREEN: 0, YELLOW: 1, SKIP: 0}.get(rep["status"], 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
