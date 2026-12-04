"""bo7_test_runner.py - ONE-BUTTON BO7 TEST RUNNER (12-01) for import packs and bundle packs.

    py -3.12 tools\\bo7_test_runner.py --project <project.json> [--row N] [--dry-run | --confirm-live-run]
    py -3.12 tools\\bo7_test_runner.py --bundle maps_v10 --key imp_mustafar_m_lf_v2 [--row N] [--dry-run | --confirm-live-run]
    py -3.12 tools\\bo7_test_runner.py --overnight [--dry-run | --confirm-live-run] [--maps k1,k2] [--bundle B] [--plan maps|walls|both]
             [--minutes 8] [--hours 9] [--apply] [--no-resume]      (12-01 OVERNIGHT ALL-MAPS: tools\\overnight_tester.py)

    options: --mode solo|survival   --minutes 6   --match-timeout 6   --shots-every 60   --tour (bundle room tour)
             --handoff <AbacusAI room-test folder> (writes results.json there)   --after restore|off|keep
             --no-stop-on-selftest   --out <folder>   --dry-run (prints every step, changes nothing)

Steps: plan -> preflight -> backup -> install/switch -> desktop (prompts, landscape, launcher, minimize) -> launch +
menu clicks (Auto Tester script data\\autotest\\pack_match.json) -> wait for the match (pid-checked log, one retry on a
lobby failure) -> watch + collect (status lines, geo_port_dbg json, screenshots) -> stop BO7 -> restore / switch off ->
results.json + report.md.

ONE TESTER (12-01 merge): this file is the MAP PACK TEST of the Auto Tester (tools\\auto_tester_core.py step type
"pack_test", script data\\autotest\\map_pack_test.json). It has no click, screenshot, process or prompt code of its
own: launch + clicks run as an Auto Tester sub-script (front-window + click-point checks before every click), and the
whole real run sits under one auto_tester_core.Safety: STOP button (Auto Tester window) or Esc held 2 s stops it, a
Windows Security / firewall / UAC prompt (list: data\\autotest\\safety.json) stops it and is never touched. After a
stop it still stops BO7 and restores the backup.

From other tools (Map Maker / Studio / Map Test Tools):
    import bo7_test_runner as tr
    plan = tr.make_plan(project="data/maps/imp_x.json")            # or bundle="maps_v10", key="imp_x"
    res = tr.run(plan, dry_run=True, log=print)                     # -> dict (verdict, files, steps, ...)
    (optional: safety=auto_tester_core.Safety() to share a STOP flag, on_shot=fn(full, small) for screenshots)

Host rows (solo Standard list): 1 Astra, 2 Ashes, 3 Paradox, 4 Totenreich, 5 Kowakujo, 6 Rex. Survival rows differ:
give --row. The click script clicks by screen position, so the runner minimizes other windows first and refuses a
portrait screen or an open Windows Security / firewall / UAC prompt (never touched).

Starting straight into a match without clicks - what is on disk (12-01, not tried):
  * KronosLauncher.exe contains the format string  --launch "%s" "%s"  (two quoted arguments, purpose not documented;
    probably the launcher re-starting itself / the game with a folder + exe). No map / playlist / autostart switch found.
  * cod25\\kronos\\settings.json has no map, playlist or autostart key (graphics, server, game.carryForward, player,
    keys, logging only).
  * Nothing else found; the runner therefore still uses the menu clicks.
"""
import argparse
import contextlib
import datetime
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
import bw_paths  # noqa: E402
import auto_tester_core as C  # noqa: E402  (the one copy of clicks, screenshots, process + prompt checks, STOP)

HELPERS = os.path.join(TOOLS, "test_runner")
CLICK_SCRIPT = "pack_match"   # data\autotest\pack_match.json
SOLO_ROW_Y = {1: 167, 2: 219, 3: 272, 4: 324, 5: 377, 6: 430}   # 1400-wide space, Standard list
LIST_Y = {"solo": 165, "survival": 270}
HOST_ROWS = {"zm_sat_ruby": 1, "zm_sat_firefly": 2, "zm_sat_mantis": 3, "zm_sat_locust": 4, "zm_sat_hornet": 5}
ROW_NAMES = {1: "Astra", 2: "Ashes", 3: "Paradox", 4: "Totenreich", 5: "Kowakujo", 6: "Rex"}
LOBBY_FAIL = ("lobby: private party down", "party services not ready")
SELFTEST_RX = r"walls (\d+)/(\d+) blocked, door ([^,]*), pad ([^,]*), nav rooms (\d+)/(\d+)"
BUTTON_LABEL = "Test in BO7 (one button)"


def _mi():
    import map_import  # lazy: only for its pack helpers (mod_name, live_dir, switch, bundle_switch ...)
    return map_import


def paths():
    cod25 = bw_paths.cod25()
    kronos = bw_paths.kronos()
    return {
        "cod25": cod25, "kronos": kronos, "mods": bw_paths.kronos_mods(),
        "log": os.path.join(cod25, "poi_reg.log"),
        "dbg": os.path.join(kronos, "geo_port_dbg"),
        "statuslog": os.path.join(bw_paths.kronos_mods(), "blackwing_menu", "lua", "blackwing_statuslog_post.lua"),
        "backups": bw_paths.backups(), "logs": bw_paths.logs(),
        "launcher": os.path.join(bw_paths.kronos_root(), "KronosLauncher.exe"),
        "compile": os.environ.get("BO3BO7_COMPILE_DIR", os.path.join(os.environ.get("TEMP", "."), "bo3_room_to_bo7_geo")),
    }


# ===================================================================================================== plan
def make_plan(project=None, bundle=None, key=None, row=None, mode="solo", minutes=6.0, match_timeout=6.0,
              shots_every=60, handoff=None, tour=False, after="restore", stop_on_selftest=True, out=None):
    """-> plan dict. project = import project json; or bundle = bundle name (maps_v10) + key = pack key."""
    mi = _mi()
    P = paths()
    plan = {"mode": mode, "minutes": float(minutes), "match_timeout": float(match_timeout),
            "shots_every": int(shots_every), "handoff": handoff, "tour": bool(tour), "after": after,
            "stop_on_selftest": bool(stop_on_selftest)}
    if project:
        project = os.path.abspath(project)
        proj = json.load(open(project, encoding="utf-8"))
        key = proj["map"]
        plan.update(kind="project", project=project, key=key, bo7map=proj.get("bo7map", ""),
                    title=proj.get("title", key), staging=mi.mod_dir(proj), live=[mi.live_dir(proj)],
                    scripts=["zm_blackwing_import_%s.gsc" % key], cfg_keys=[key])
    elif bundle:
        d = mi.bundle_dir(bundle)
        bj = os.path.join(d, "bundle.json")
        if not os.path.isfile(bj):
            raise SystemExit("no bundle %s (%s)" % (bundle, bj))
        info = json.load(open(bj, encoding="utf-8"))
        packs = {k["key"]: k for k in info["packs"]}
        if key not in packs:
            raise SystemExit("%s is not in bundle %s (%s)" % (key, bundle, ", ".join(packs)))
        live = [os.path.join(P["mods"], os.path.basename(d))]
        live += [os.path.join(P["mods"], "blackwing_import_" + k.replace("imp_", "", 1)) for k in packs]
        plan.update(kind="bundle", bundle=bundle, key=key, bo7map=packs[key].get("bo7map", ""),
                    title=packs[key].get("title", key), staging=d, live=live,
                    scripts=sorted({k.get("script") or "zm_blackwing_import_%s.gsc" % bundle for k in info["packs"]}),
                    cfg_keys=sorted(packs))
    else:
        raise SystemExit("give a project json, or a bundle name + key")
    if row is None and mode == "solo":
        row = HOST_ROWS.get(plan["bo7map"])
    plan["row"] = row
    plan["host"] = ROW_NAMES.get(row, "?") if mode == "solo" else "survival row %s" % row
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    plan["stamp"] = stamp
    plan["backup"] = os.path.join(P["backups"], "%s_runner_%s" % (stamp, plan["key"]))
    plan["out"] = out or os.path.join(P["logs"], "runner_%s_%s" % (plan["key"], stamp))
    return plan


def plan_args(d):
    """make_plan keyword args from a dict (Auto Tester pack_test step / vars): '' / 0 / None = not given"""
    def val(k):
        v = d.get(k)
        return None if v in (None, "", 0, "0") else v
    out = {}
    if val("project"):
        out["project"] = val("project")
    elif val("key"):
        out["bundle"], out["key"] = val("bundle"), val("key")
    if val("row") is not None:
        out["row"] = int(val("row"))
    for k, conv in (("mode", str), ("minutes", float), ("match_timeout", float), ("shots_every", int),
                    ("handoff", str), ("after", str), ("out", str)):
        if val(k) is not None:
            out[k] = conv(val(k))
    if "tour" in d:
        out["tour"] = str(d["tour"]).strip().lower() in ("1", "true", "yes", "on")
    if "stop_on_selftest" in d:
        out["stop_on_selftest"] = str(d["stop_on_selftest"]).strip().lower() in ("1", "true", "yes", "on")
    return out


def click_vars(plan):
    """vars for the click script data\\autotest\\pack_match.json (the one place of the row table)"""
    row = int(plan["row"])
    row_y = SOLO_ROW_Y.get(row) if plan["mode"] == "solo" else 167 + int(52.5 * (row - 1))
    if row_y is None:
        raise RuntimeError("unknown row %s for %s" % (row, plan["mode"]))
    return {"mode": plan["mode"], "row": row, "row_y": row_y, "list_y": LIST_Y[plan["mode"]]}


# ===================================================================================================== small helpers
def _ps(script, args, timeout=900):
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(HELPERS, script)] + \
          [str(a) for a in args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
    return r.returncode, (r.stdout + r.stderr).strip()


game_pids = C.game_pids          # one copy: auto_tester_core
crash_window = C.crash_window


def _shot(plan, name, on_shot=None):
    """1400-wide screenshot of BO7's monitor -> <out>\\<name>.png (auto_tester_core.save_screenshot)"""
    try:
        full, small = C.save_screenshot(os.path.join(plan["out"], name + ".png"), small_only=True)
    except Exception:  # noqa: BLE001
        return None
    if on_shot:
        on_shot(full, small)
    return full


def read_log(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def log_pid(text):
    m = re.match(r"---- pid (\d+)", text)
    return int(m.group(1)) if m else None


def stop_game(log):
    for im in ("cod25-cod.exe", "codCrashHandler.exe"):
        subprocess.run(["taskkill", "/F", "/IM", im], capture_output=True)
    time.sleep(5)
    log("BO7 stopped (cod25-cod + codCrashHandler)")


def _call(fn, *a, **kw):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = fn(*a, **kw)
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
        buf.write(str(e.code))
    return (rc or 0), buf.getvalue().strip()


# ===================================================================================================== preflight
def preflight(plan, log=print):
    """read-only checks -> (ok, list of (level, text)); level ok | warn | fail"""
    P = paths()
    res = []
    add = lambda lv, t: res.append((lv, t))  # noqa: E731
    pids = game_pids()
    add("fail" if pids else "ok", "BO7 running (pid %s): close it first" % pids if pids else "BO7 not running")
    if plan["row"] is None:
        add("fail", "no host row for %s: give --row" % (plan["bo7map"] or plan["mode"]))
    else:
        add("ok", "host: %s (%s row %s)" % (plan["host"], plan["mode"], plan["row"]))
    add("ok" if os.path.isdir(plan["staging"]) else "fail", "built pack in staging: %s" % plan["staging"])
    for s in plan["scripts"]:
        gsc = os.path.join(plan["staging"], "scripts", s)
        gscc = os.path.join(P["compile"], os.path.splitext(s)[0] + ".gscc")
        if not os.path.isfile(gscc):
            add("fail", "no compile check result %s (run the build / bundle again)" % gscc)
        elif os.path.isfile(gsc) and os.path.getmtime(gscc) < os.path.getmtime(gsc):
            add("warn", "compile check %s is OLDER than %s (pack changed after the check)" % (gscc, gsc))
        else:
            add("ok", "compile check result %s" % gscc)
    lua = read_log(P["statuslog"])
    for suf in ("st", "dbg"):
        dv = "geo_%s_%s" % (plan["key"], suf)
        add("ok" if ('"%s"' % dv) in lua else "warn",
            "statuslog lists %s" % dv if ('"%s"' % dv) in lua else
            "%s NOT in %s: its lines will not reach poi_reg.log (only the geo_port_dbg json)" % (dv, P["statuslog"]))
    # 12-01 GSC BYTE POOL: Kronos skips any script that does not fit its 4 MB custom region ("does not fit");
    # predict the match with this pack installed (it replaces the installed import packs). Our own pack refused = fail.
    try:
        import gsc_pool_check
        cand = [plan["staging"]] if os.path.isdir(plan["staging"]) else []
        pr = gsc_pool_check.predict(P["kronos"], cand)
        own = [r for r in pr["refused"] if cand and r["source"] == os.path.basename(plan["staging"])]
        if pr["refused"]:
            add("fail" if own else "warn", "GSC pool: %d script(s) would NOT load (4 MB region, demand %s bytes): %s%s" % (
                len(pr["refused"]), "{:,}".format(pr["demand"]),
                ", ".join("%s\\%s" % (r["source"], r["file"]) for r in pr["refused"][:12]),
                "  - fix: one map at a time (tools\\map_pick.py install <key>)" if own else ""))
        else:
            add("ok" if pr["status"] == "OK" else "warn", "GSC pool: all %d scripts fit, %s bytes free%s" % (
                pr["scripts"], "{:,}".format(pr["free"]), (" (%d sizes estimated)" % pr["estimates"]) if pr["estimates"] else ""))
    except Exception as e:  # noqa: BLE001 - the pool check never blocks on its own error
        add("warn", "GSC pool not checked (tools\\gsc_pool_check.py: %s)" % e)
    ours = {os.path.basename(x) for x in plan["live"]}
    others = [d for d in sorted(os.listdir(P["mods"])) if d.startswith("blackwing_import_") and d not in ours] \
        if os.path.isdir(P["mods"]) else []
    if others:
        add("warn", "other import packs in mods (64 GSC scripts per match): %s" % ", ".join(others))
    if plan.get("handoff"):
        h = plan["handoff"]
        ok = os.path.isfile(os.path.join(h, "handoff.json")) and os.path.isfile(os.path.join(h, "results.template.json"))
        add("ok" if ok else "fail", "handoff folder %s (handoff.json + results.template.json)" % h)
    add("ok" if os.path.isfile(os.path.join(HELPERS, "prep_desktop.ps1")) else "fail", "helper prep_desktop.ps1")
    add("ok" if os.path.isfile(C.SAFETY_FILE) else "warn", "prompt list %s%s" % (
        C.SAFETY_FILE, "" if os.path.isfile(C.SAFETY_FILE) else " missing: built-in list used, prep_desktop.ps1 will stop"))
    try:
        cs = C.load_script(CLICK_SCRIPT)
        probs = C.validate_script(cs)
        add("fail" if probs else "ok", "click script data\\autotest\\%s.json%s" % (
            CLICK_SCRIPT, ": " + "; ".join(probs) if probs else ""))
    except (OSError, ValueError) as e:
        add("fail", "click script data\\autotest\\%s.json unreadable: %s" % (CLICK_SCRIPT, e))
    if plan["row"] is not None:
        try:
            click_vars(plan)
        except (RuntimeError, ValueError, KeyError) as e:
            add("fail", str(e))
    if C.IS_WIN:
        rep = C.security_report()
        add("fail" if rep else "ok", ("security prompt open (owner must answer it, never touched): " + rep)
            if rep else "no security / firewall / UAC prompt")
        add("fail" if C.screen_portrait() else "ok", "primary screen %dx%d%s" % (
            C.screen_size() + (" is PORTRAIT: the click script needs landscape" if C.screen_portrait() else "",)))
    for lv, t in res:
        log("  [%s] %s" % (lv.upper(), t))
    return not any(lv == "fail" for lv, _ in res), res


# ===================================================================================================== backup / restore
def _backup_items(plan):
    P = paths()
    items = list(plan["live"])
    items += [os.path.join(P["kronos"], "geo_%s_cfg" % k) for k in plan["cfg_keys"]]
    items.append(os.path.join(P["kronos"], "geo_imp_cfg", "settings.json"))
    return items


def backup(plan, log=print):
    dest = plan["backup"]
    os.makedirs(dest, exist_ok=True)
    man = []
    for i, src in enumerate(_backup_items(plan)):
        e = {"path": src, "existed": os.path.exists(src), "dir": os.path.isdir(src), "copy": None}
        if e["existed"]:
            cp = os.path.join(dest, "%02d_%s" % (i, os.path.basename(src)))
            (shutil.copytree if e["dir"] else shutil.copy2)(src, cp)
            e["copy"] = cp
        man.append(e)
    with open(os.path.join(dest, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"made": datetime.datetime.now().isoformat(timespec="seconds"), "items": man}, f, indent=1)
    log("backup %s: %d items (%d existed)" % (dest, len(man), sum(e["existed"] for e in man)))
    return dest


def restore(backup_dir, log=print):
    man = json.load(open(os.path.join(backup_dir, "manifest.json"), encoding="utf-8"))
    for e in man["items"]:
        p = e["path"]
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.exists(p):
            os.remove(p)
        if e["existed"]:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            (shutil.copytree if e["dir"] else shutil.copy2)(e["copy"], p)
    log("restored %d items from %s" % (len(man["items"]), backup_dir))


# ===================================================================================================== install / switch
def install(plan, log=print):
    mi = _mi()
    if plan["kind"] == "project":
        proj = mi.M.load_project(plan["project"])
        rc, out = _call(mi.switch, proj, "on", selftest=True)
        log(out)
        if rc or "test: ON" not in out:
            raise RuntimeError("SWITCH: switch on failed (%s)" % rc)
    else:
        rc, out = _call(mi.bundle_switch, "on", plan["bundle"])
        log(out)
        rc2, out2 = _call(mi.bundle_selftest, plan["key"], plan["tour"], plan["bundle"])
        log(out2)
        if rc or rc2:
            raise RuntimeError("SWITCH: bundle-switch failed (%s / %s)" % (rc, rc2))


def switch_off(plan, log=print):
    mi = _mi()
    if plan["kind"] == "project":
        rc, out = _call(mi.switch, mi.M.load_project(plan["project"]), "off")
    else:                       # bundle stays installed, every pack back to run 0 (as zs_run.ps1 did)
        rc, out = _call(mi.bundle_switch, "on", plan["bundle"])
    log(out)


# ===================================================================================================== game
def prep_desktop(log=print, safety=None):
    """prompt + landscape check (auto_tester_core, raises StopRun on a prompt), then prep_desktop.ps1 (launcher open,
    every other window minimized; it re-checks prompts from the same data\\autotest\\safety.json)"""
    (safety or C.Safety()).check_security()
    if C.screen_portrait():
        raise RuntimeError("SCREEN: the screen is portrait; the click script needs landscape")
    rc, out = _ps("prep_desktop.ps1", ["-Launcher", paths()["launcher"]], timeout=180)
    for ln in out.splitlines():
        log("  " + ln)
    if rc == 3:
        raise RuntimeError("BLOCKED: a Windows Security / firewall / UAC prompt is open - the owner must answer it")
    if rc == 2:
        raise RuntimeError("SCREEN: the screen is portrait; the click script needs landscape")
    if rc != 0:
        raise RuntimeError("DESKTOP: prep_desktop.ps1 exit %s" % rc)


def click_to_match(plan, attempt, log=print, safety=None, on_shot=None):
    """launch + menu clicks = Auto Tester script data\\autotest\\pack_match.json under the shared Safety.
    -> (result, launch_ok). StopRun when STOP / Esc / a prompt / a wrong front window stopped it."""
    safety = safety or C.Safety()

    def emit(kind, **kw):
        if kind == "log":
            log("  [clicks] " + kw["text"])
        elif kind == "shot" and on_shot:
            on_shot(kw["path"], kw.get("small"))
    sub = C.Runner(C.load_script(CLICK_SCRIPT), click_vars(plan), emit=emit, safety=safety,
                   folder=os.path.join(plan["out"], "clicks_%d" % attempt), report=False)
    result = sub.run()
    if result == "STOPPED" or safety.stopped():
        raise C.StopRun(safety.reason or "stopped during the menu clicks")
    launch = [r for r in sub.records if r.get("type") == "launch"]
    return result, bool(launch and launch[0]["status"] == "ok")


def launch_and_wait(plan, log=print, safety=None, on_shot=None):
    """launch + clicks (click_to_match) -> wait for 'in-match loop running' in a log whose pid line matches the game.
    One retry on a lobby failure / BO7 not starting. -> (status, pid, attempts)"""
    P = paths()
    safety = safety or C.Safety()
    status, pid = "none", None
    for attempt in (1, 2):
        result, launched = click_to_match(plan, attempt, log, safety, on_shot)
        log("menu clicks (attempt %d): %s%s" % (attempt, result, "" if launched else ", BO7 did not start"))
        status, pid = "timeout", None
        if not launched:
            status = "not_started"
        else:
            t0 = time.time()
            while time.time() - t0 < plan["match_timeout"] * 60:
                safety.sleep(5)
                safety.check_security()
                if crash_window():
                    status = "crash"
                    break
                pids = game_pids()
                text = read_log(P["log"])
                lp = log_pid(text)
                if not pids:
                    status = "gone"
                    break
                if lp in pids:
                    pid = lp
                    if "in-match loop running" in text:
                        status = "match"
                        break
                    if "CRASH code" in text:
                        status = "crash"
                        break
            if status == "timeout" and pid and any(s in read_log(P["log"]) for s in LOBBY_FAIL):
                status = "lobby_fail"
        log("match wait: %s (pid %s)" % (status, pid))
        if status in ("lobby_fail", "not_started") and attempt == 1:
            log("retrying once")
            stop_game(log)
            continue
        return status, pid, attempt
    return status, pid, 2


def watch(plan, pid, log=print, safety=None, on_shot=None):
    """watch the match for plan['minutes']: screenshots, crash, match end, self-test summary -> (end, shots).
    Nothing is clicked; STOP / Esc / a security prompt end it (StopRun)."""
    P = paths()
    safety = safety or C.Safety()
    st_rx = re.compile(r"(?:geo_)?%s_st = selftest: ((?:walls \d+/\d+ blocked|FAIL)[^\r\n]*)" % re.escape(plan["key"]))
    t0 = time.time()
    shots, last_shot, end = [], -1e9, "time up"
    while time.time() - t0 < plan["minutes"] * 60:
        safety.sleep(10)
        safety.check_security()
        el = int(time.time() - t0)
        if el - last_shot >= plan["shots_every"]:
            s = _shot(plan, "shot_%04d" % el, on_shot)
            if s:
                shots.append(s)
            last_shot = el
        text = read_log(P["log"])
        after = text[text.find("in-match loop running"):]
        w = crash_window()
        if w or "CRASH code" in after:
            end = "CRASH (%s)" % (w or "CRASH code in log")
            _shot(plan, "crash_%04d" % el, on_shot)
            break
        if pid not in game_pids():
            end = "CRASH (BO7 exited)"
            break
        if "back from a match" in after:
            end = "match ended"
            break
        if plan["stop_on_selftest"] and st_rx.search(after):
            log("%d s: self-test summary written" % el)
            safety.sleep(20)
            end = "self-test done"
            break
    log("watch end after %d s: %s" % (int(time.time() - t0), end))
    return end, shots


def collect(plan, t_start, log=print):
    P = paths()
    text = read_log(P["log"])
    out = plan["out"]
    with open(os.path.join(out, "poi_reg.log"), "w", encoding="utf-8") as f:
        f.write(text)
    status = [ln for ln in text.splitlines() if "blackwing status:" in ln]
    mine = [ln.split("blackwing status:", 1)[1].strip() for ln in status if plan["key"] in ln]
    crash = [ln for ln in text.splitlines() if "CRASH code" in ln]
    with open(os.path.join(out, "status_lines.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(status))
    dbg_src = os.path.join(P["dbg"], plan["key"] + ".json")
    values, fresh = {}, False
    if os.path.isfile(dbg_src):
        fresh = os.path.getmtime(dbg_src) >= t_start
        shutil.copy2(dbg_src, os.path.join(out, "geo_port_dbg_%s.json" % plan["key"]))
        try:
            values = json.load(open(dbg_src, encoding="utf-8")).get("values", {})
        except ValueError:
            pass
    pre = plan["key"] + "."
    v = {k[len(pre):]: val for k, val in values.items() if k.startswith(pre)}
    summary = v.get("selftest") if fresh else None
    if not summary:
        for ln in reversed(mine):
            m = re.search(r"_st = selftest: (.*)", ln)
            if m:
                summary = m.group(1)
                break
    log("collected: %d status lines (%d for %s), geo_port_dbg json %s, self-test: %s" % (
        len(status), len(mine), plan["key"], "fresh" if fresh else ("STALE" if values else "missing"), summary))
    return {"status_lines": mine, "crash_lines": crash, "dbg_fresh": fresh, "dbg_values": v if fresh else {},
            "selftest": summary, "log_pid": log_pid(text)}


# ===================================================================================================== results
def parse_selftest(s):
    m = re.search(SELFTEST_RX, s or "")
    if not m:
        return None
    return {"walls_blocked": int(m.group(1)), "walls_tested": int(m.group(2)), "door": m.group(3).strip(),
            "pad": m.group(4).strip(), "nav_ok": int(m.group(5)), "nav_rooms": int(m.group(6))}


def verdict(match, end, st):
    if match != "match":
        return "FAIL" if match in ("crash", "gone") else "INCONCLUSIVE"
    if end.startswith("CRASH"):
        return "FAIL"
    if not st:
        return "INCONCLUSIVE"
    if st["walls_blocked"] < st["walls_tested"] or st["nav_ok"] < st["nav_rooms"]:
        return "FAIL"
    return "PASS"


def abacus_results(plan, res, near=160.0):
    """AbacusAI room-test results (results.template.json format) from the self-test"""
    h = plan["handoff"]
    tpl = json.load(open(os.path.join(h, "results.template.json"), encoding="utf-8"))
    ho = json.load(open(os.path.join(h, "handoff.json"), encoding="utf-8"))
    pos = {c["id"]: c.get("positions") or [] for c in ho.get("checks", [])}
    st = res.get("selftest_parsed")
    bad = [[float(a), float(b)] for a, b in re.findall(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?);",
                                                       res.get("dbg_values", {}).get("selftest_badspots", ""))]
    ran = res["match"] == "match" and not res["end"].startswith("CRASH")
    summ = res.get("selftest") or "no self-test summary"
    for c in tpl["checks"]:
        cid, note, status, p = c["id"], "", "Inconclusive", None
        if not ran:
            note = "Match did not run cleanly (%s / %s)." % (res["match"], res["end"])
        elif cid == "floor":
            if st and st["nav_rooms"] and st["nav_ok"] == st["nav_rooms"]:
                status, note = "Pass", "Automated self-test: nav rooms %d/%d, no crash, match ran %s." % (
                    st["nav_ok"], st["nav_rooms"], res["end"])
            else:
                note = "Self-test: %s" % summ
        elif cid.startswith("block:"):
            hit = None
            for q in pos.get(cid, []):
                for b in bad:
                    if math.hypot(q[0] - b[0], q[1] - b[1]) <= near:
                        hit = [b[0], b[1], q[2] if len(q) > 2 else None]
            if hit:
                status, p = "Fail", hit
                note = "Self-test: player got through a tile at %d %d (within %d of this wall). %s" % (
                    hit[0], hit[1], near, summ)
            else:
                note = "Self-test: %s. This wall id is not logged by the self-test (no bad spot near it)." % summ
        elif cid.startswith("mantle:"):
            note = "Not tested (self-test does not try jumps or mantles)."
        else:
            note = "Not tested by the automated self-test (%s)." % summ
        c.update(status=status, position=p, note=note)
    tpl["date"] = datetime.date.today().isoformat()
    tpl["tester"] = "bo7_test_runner.py (automated pack self-test, no hand walk test)"
    tpl["summary"] = "BO7 %s %s: %s; watch end: %s; self-test: %s; verdict %s." % (
        plan["mode"], plan["host"], res["match"], res["end"], summ, res["verdict"])
    return tpl


def write_report(plan, res, log=print):
    out = plan["out"]
    with open(os.path.join(out, "run.json"), "w", encoding="utf-8") as f:
        json.dump({"plan": plan, "result": res}, f, indent=1, default=str)
    if plan.get("handoff") and os.path.isfile(os.path.join(plan["handoff"], "results.template.json")):
        rj = abacus_results(plan, res)
        dst = os.path.join(plan["handoff"], "results.json")
        if os.path.isfile(dst):
            shutil.copy2(dst, os.path.join(plan["handoff"], "results.before_runner_%s.json" % plan["stamp"]))
        for p in (dst, os.path.join(out, "results.json")):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rj, f, indent=2)
        res["results_json"] = dst
    md = ["# BO7 test run: %s" % plan["key"], "",
          "- **Verdict: %s**" % res["verdict"],
          "- Pack: %s (%s)" % (plan["title"], plan["kind"] + (" " + plan.get("bundle", "") if plan["kind"] == "bundle" else "")),
          "- Host: %s, mode %s, row %s" % (plan["host"], plan["mode"], plan["row"]),
          "- Match: %s (attempts %s, pid %s); watch end: %s" % (res["match"], res.get("attempts"), res.get("pid"), res["end"]),
          "- Self-test: %s" % (res.get("selftest") or "none"),
          "- Status lines for the key: %d; crash lines: %d" % (len(res.get("status_lines", [])), len(res.get("crash_lines", []))),
          "- Screenshots: %d in %s" % (len(res.get("shots", [])), out),
          "- Backup: %s; after: %s" % (plan["backup"], plan["after"])]
    if res.get("results_json"):
        md.append("- AbacusAI results: %s" % res["results_json"])
    if res.get("error"):
        md.append("- Error: %s" % res["error"])
    md += ["", "## Preflight"] + ["- %s: %s" % (lv, t) for lv, t in res.get("preflight", [])]
    if res.get("status_lines"):
        md += ["", "## Status lines"] + ["    " + s[:300] for s in res["status_lines"][-40:]]
    p = os.path.join(out, "report.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    res["report"] = p
    log("report %s" % p)


# ===================================================================================================== run
def _testmode(on, log=print):
    """12-01 owner rule: test mode (god + points, tools\\testmode_switch.py) is ON only during our test runs and
    always switched OFF again afterwards, so the owner never plays with it on."""
    import subprocess
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "testmode_switch.py")
    try:
        r = subprocess.run([sys.executable, tool, "on" if on else "off"], capture_output=True, text=True, timeout=60)
        log("test mode %s: %s" % ("ON" if on else "OFF", (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr) else "rc %d" % r.returncode))
    except Exception as e:  # noqa: BLE001
        log("test mode switch failed (%s) - check tools\\testmode_switch.py status" % e)


def run(plan, dry_run=True, log=print, safety=None, on_shot=None, launch_authorized=False):
    """the whole test -> result dict (verdict PASS / FAIL / INCONCLUSIVE / ERROR / STOPPED / DRY-RUN). dry_run:
    preflight only (read-only) and every other step printed, nothing changed. safety: a shared
    auto_tester_core.Safety (the Auto Tester passes its own; else one is made here with the Esc-held-2-s watcher).
    on_shot(full, small): called for every screenshot."""
    if not dry_run and not launch_authorized:
        message = "live BO7 run refused: explicit owner authorization is required"
        log("AUTHORIZATION REQUIRED: " + message)
        return {"verdict": "AUTHORIZATION_REQUIRED", "match": "none", "end": "", "shots": [],
                "steps": [], "error": message, "authorization_required": True}
    P = paths()
    res = {"verdict": "ERROR", "match": "none", "end": "", "shots": [], "steps": []}
    pre = "[dry-run] " if dry_run else ""

    def step(n, text):
        res["steps"].append(text)
        log("%sstep %d: %s" % (pre, n, text))

    step(1, "plan: %s %s (key %s) on %s, %s row %s, %.1f min, shots every %d s, after=%s%s" % (
        plan["kind"], plan.get("bundle") or plan.get("project"), plan["key"], plan["host"], plan["mode"], plan["row"],
        plan["minutes"], plan["shots_every"], plan["after"], ", handoff " + plan["handoff"] if plan.get("handoff") else ""))
    step(2, "preflight (read-only checks run now)")
    ok, checks = preflight(plan, log)
    res["preflight"] = checks
    step(3, "backup to %s:" % plan["backup"])
    for it in _backup_items(plan):
        log("      %s %s" % ("copy" if os.path.exists(it) else "note-missing", it))
    if plan["kind"] == "project":
        step(4, "install: map_import switch %s on --selftest  (staging %s -> %s)" % (plan["project"], plan["staging"], plan["live"][0]))
    else:
        step(4, "install: map_import bundle-switch on --name %s, then bundle-switch selftest --key %s%s --name %s" % (
            plan["bundle"], plan["key"], "" if plan["tour"] else " --no-tour", plan["bundle"]))
    step(5, "desktop: stop on a security prompt (data\\autotest\\safety.json, never touched) or portrait screen; "
            "tools\\test_runner\\prep_desktop.ps1 opens %s if closed and minimizes every other window" % P["launcher"])
    try:
        cv = click_vars(plan)
    except (RuntimeError, ValueError, KeyError, TypeError) as e:
        cv = None
        log("      (no click vars: %s)" % e)
    step(6, "launch + menu clicks: Auto Tester script data\\autotest\\%s.json vars %s (front-window + click-point "
            "check before every click; STOP / Esc 2 s); wait up to %.0f min for 'in-match loop running' with log pid "
            "= game pid; retry once on lobby failure" % (CLICK_SCRIPT, json.dumps(cv), plan["match_timeout"]))
    if cv:
        try:
            for part, i, txt, _pt, _cal in C.Runner(C.load_script(CLICK_SCRIPT), cv, dry=True).dry_run():
                log("      %2d. %s" % (i + 1, txt))
        except (OSError, ValueError, C.StepFail) as e:
            log("      (click script not readable: %s)" % e)
    step(7, "watch %.1f min: screenshot every %d s to %s; stop on crash window / CRASH code / BO7 exit / 'back from a "
            "match'%s" % (plan["minutes"], plan["shots_every"], plan["out"],
                          " / self-test summary" if plan["stop_on_selftest"] else ""))
    step(8, "collect: blackwing status lines for %s, %s, poi_reg.log copy" % (
        plan["key"], os.path.join(P["dbg"], plan["key"] + ".json")))
    step(9, "stop BO7 (taskkill cod25-cod + codCrashHandler)")
    step(10, {"restore": "restore everything from the backup (mods + stores exactly as before)",
              "off": "switch off (project: switch off; bundle: bundle-switch on = every pack run 0)",
              "keep": "leave the pack installed"}[plan["after"]])
    step(11, "write %s (run.json, report.md%s)" % (plan["out"], ", results.json in the handoff folder" if plan.get("handoff") else ""))
    if dry_run:
        res["verdict"] = "DRY-RUN" if ok else "DRY-RUN (preflight would stop the run)"
        return res
    if not ok:
        res["error"] = "preflight failed"
        log("PREFLIGHT FAILED - nothing changed")
        return res
    os.makedirs(plan["out"], exist_ok=True)
    t_start = time.time()
    backed = None
    own = safety is None
    safety = safety or C.Safety()
    watching = own and safety.watch_esc()
    if watching:
        log("STOP: hold Esc for 2 s (the run then stops BO7 and restores)")
    try:
        backed = backup(plan, log)
        safety.check()
        install(plan, log)
        _testmode(True, log)        # 12-01 owner: test mode ON while we test, OFF again afterwards (finally below)
        prep_desktop(log, safety)
        res["match"], res["pid"], res["attempts"] = launch_and_wait(plan, log, safety, on_shot)
        if res["match"] == "match":
            res["end"], res["shots"] = watch(plan, res["pid"], log, safety, on_shot)
        else:
            res["end"] = "no match"
            _shot(plan, "no_match", on_shot)
    except C.StopRun as e:
        res["error"] = "STOPPED: %s" % e
        res["stopped"] = True
        log("STOPPED: %s" % e)
    except Exception as e:  # noqa: BLE001
        res["error"] = str(e)
        log("ERROR: %s" % e)
    finally:
        if watching:
            safety.end_watch()
        if plan.get("final_shot") and game_pids():      # overnight: one last picture before BO7 is closed
            s = _shot(plan, "final", on_shot)
            if s:
                res["shots"].append(s)
        try:
            res.update(collect(plan, t_start, log))
        except Exception as e:  # noqa: BLE001
            log("collect failed: %s" % e)
        stop_game(log)
        _testmode(False, log)
        try:
            if plan["after"] == "restore" and backed:
                restore(backed, log)
            elif plan["after"] == "off":
                switch_off(plan, log)
        except Exception as e:  # noqa: BLE001
            res["error"] = (res.get("error", "") + " | restore failed: %s" % e).strip(" |")
            log("RESTORE FAILED: %s (backup kept at %s)" % (e, backed))
    res["selftest_parsed"] = parse_selftest(res.get("selftest"))
    if res.get("stopped"):
        res["verdict"] = "STOPPED"
    elif not res.get("error") or res["match"] == "match":
        res["verdict"] = verdict(res["match"], res["end"], res["selftest_parsed"])
    write_report(plan, res, log)
    log("VERDICT %s" % res["verdict"])
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--project", help="import project json (map_import build output)")
    g.add_argument("--bundle", help="bundle name, e.g. maps_v10 (with --key; with --overnight: default = installed)")
    ap.add_argument("--overnight", action="store_true",
                    help="OVERNIGHT ALL-MAPS TEST (tools\\overnight_tester.py): every pack of the bundle, report "
                         "data\\autotest\\reports\\overnight_<date>.md")
    ap.add_argument("--maps", default="", help="--overnight: only these pack keys (k1,k2)")
    ap.add_argument("--plan", choices=["maps", "walls", "both"], default="maps",
                    help="--overnight: maps = pack self-tests, walls = wall piece check on every host, both")
    ap.add_argument("--hours", type=float, default=9.0, help="--overnight: overall time budget")
    ap.add_argument("--apply", action="store_true", help="--overnight walls: really apply the proven sources")
    ap.add_argument("--no-auto-fix", action="store_true", help="--overnight: disable automatic repair of broken maps/bundles")
    ap.add_argument("--no-retest", action="store_true", help="--overnight: skip re-testing a map after auto-fixing it")
    ap.add_argument("--no-resume", action="store_true", help="--overnight: start fresh (ignore the state file)")
    ap.add_argument("--key", help="pack key inside the bundle")
    ap.add_argument("--row", type=int, help="map row (solo: 1 Astra .. 6 Rex; default from the pack's host map)")
    ap.add_argument("--mode", choices=["solo", "survival"], default="solo")
    ap.add_argument("--minutes", type=float, default=6.0, help="how long to watch the match")
    ap.add_argument("--match-timeout", type=float, default=6.0, help="minutes to wait for the match after the clicks")
    ap.add_argument("--shots-every", type=int, default=60)
    ap.add_argument("--handoff", help="AbacusAI room-test folder (handoff.json + results.template.json)")
    ap.add_argument("--tour", action="store_true", help="bundle self-test with the room tour")
    ap.add_argument("--after", choices=["restore", "off", "keep"], default="restore")
    ap.add_argument("--no-stop-on-selftest", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--confirm-live-run", action="store_true",
                    help="explicitly authorize installing the test package and launching BO7")
    a = ap.parse_args(argv)
    if not a.dry_run and not a.confirm_live_run:
        ap.error("a live BO7 test requires --confirm-live-run; use --dry-run for read-only checks")
    if a.overnight:
        import overnight_tester as OT
        cfg = OT.config(bundle=a.bundle or "", maps=a.maps, plan=a.plan, minutes=a.minutes if a.minutes != 6.0 else
                        None, match_timeout=a.match_timeout, hours=a.hours, shots_every=a.shots_every,
                        after="off" if a.after == "restore" and "--after" not in (argv or sys.argv) else a.after,
                        apply=a.apply, resume=not a.no_resume, auto_fix=not a.no_auto_fix,
                        fix_retest=not a.no_retest)
        rep = OT.run(cfg, dry_run=a.dry_run, log=lambda s: print(s, flush=True),
                     launch_authorized=a.confirm_live_run)
        return 0 if rep.get("finished") or a.dry_run else 1
    if not (a.project or a.bundle):
        ap.error("give --project, --bundle + --key, or --overnight")
    if a.bundle and not a.key:
        ap.error("--bundle needs --key")
    plan = make_plan(project=a.project, bundle=a.bundle, key=a.key, row=a.row, mode=a.mode, minutes=a.minutes,
                     match_timeout=a.match_timeout, shots_every=a.shots_every, handoff=a.handoff, tour=a.tour,
                     after=a.after, stop_on_selftest=not a.no_stop_on_selftest, out=a.out)
    res = run(plan, dry_run=a.dry_run, log=lambda s: print(s, flush=True),
              launch_authorized=a.confirm_live_run)
    return 0 if res["verdict"] in ("PASS", "DRY-RUN") else 1


if __name__ == "__main__":
    sys.exit(main())
