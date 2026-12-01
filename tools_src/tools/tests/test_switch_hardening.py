#!/usr/bin/env python3
"""Tests for switch_hardening: the test switches must not crash with a raw
traceback when the mod (or its Lua folder / data file) is not installed yet.

Each case runs a patched switch copy in a subprocess against a fake Kronos
root (BW_TOOLS_SETTINGS -> {"kronos_root": <tmp>}), the way the Control Panel
runs them (python -I <script> on|off|status). No BO7, no game files.

Adapted from Muse's switch_hardening zip (2026-12-01): runs the REAL switches
from tools/ (parent of tests/) in a temp staging copy.
Usage: python test_switch_hardening.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
SWITCHES = ("selftest_switch.py", "perktest_switch.py", "modetest_switch.py")

PASS = 0
FAIL = 0


def check(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL += 1
        print("FAIL %s%s" % (name, (" - " + detail) if detail else ""))


def run_switch(staging, name, args, kronos_root):
    """run one patched switch in a subprocess; returns (returncode, stdout+stderr)"""
    cfg = os.path.join(staging, "bw_tools_config.json")
    with open(cfg, "w", encoding="utf-8") as fh:
        json.dump({"kronos_root": kronos_root}, fh)
    env = dict(os.environ)
    env["BW_TOOLS_SETTINGS"] = cfg
    env.pop("BW_WORKBENCH", None)
    env.pop("BW_KRONOS_ROOT", None)
    r = subprocess.run([sys.executable, "-I", os.path.join(staging, name)] + args,
                       capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def stage_switches(staging, bw_paths_src):
    os.makedirs(staging, exist_ok=True)
    for n in SWITCHES:
        shutil.copy2(os.path.join(TOOLS, n), os.path.join(staging, n))
    shutil.copy2(bw_paths_src, os.path.join(staging, "bw_paths.py"))


def fake_kronos(with_mod=False, with_lua=False):
    """a fake Kronos root: bw_paths.kronos() is <root>/cod25/kronos, so the
    mod lives under <root>/cod25/kronos/mods/blackwing_menu"""
    root = tempfile.mkdtemp(prefix="bw_fake_kronos_")
    base = os.path.join(root, "cod25", "kronos")
    if with_mod:
        os.makedirs(os.path.join(base, "mods", "blackwing_menu"), exist_ok=True)
    if with_lua:
        os.makedirs(os.path.join(base, "mods", "blackwing_menu", "lua"), exist_ok=True)
    return root


def mod_path(k, *parts):
    return os.path.join(k, "cod25", "kronos", *parts)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def main():
    bw_src = os.path.join(TOOLS, "bw_paths.py")
    staging = tempfile.mkdtemp(prefix="bw_switch_test_")
    stage_switches(staging, bw_src)

    # --- selftest_switch -------------------------------------------------
    k = fake_kronos(with_mod=False)
    rc, out = run_switch(staging, "selftest_switch.py", ["on"], k)
    check("selftest on, no blackwing_menu: exit 1, names the missing mod",
          rc == 1 and "blackwing_menu" in out and "install" in out.lower(), out.strip()[-200:])
    check("selftest on, no blackwing_menu: no trigger file left behind",
          not os.path.exists(mod_path(k, "mods", "blackwing_menu", "lua", "blackwing_selftest_on_post.lua")))
    shutil.rmtree(k, ignore_errors=True)

    k = fake_kronos(with_mod=True, with_lua=False)
    rc, out = run_switch(staging, "selftest_switch.py", ["on"], k)
    trig = mod_path(k, "mods", "blackwing_menu", "lua", "blackwing_selftest_on_post.lua")
    store = mod_path(k, "blackwing_selftest", "settings.json")
    check("selftest on, mod present but no lua dir: exit 0, lua dir created",
          rc == 0 and os.path.isfile(trig) and os.path.isfile(store), out.strip()[-200:])
    rc, out = run_switch(staging, "selftest_switch.py", ["off"], k)
    check("selftest off: exit 0, trigger + store removed",
          rc == 0 and not os.path.exists(trig) and not os.path.exists(store), out.strip()[-200:])
    rc, out = run_switch(staging, "selftest_switch.py", ["status"], k)
    check("selftest status with nothing installed: OFF, exit 0",
          rc == 0 and "off (no" in out, out.strip()[-200:])
    shutil.rmtree(k, ignore_errors=True)

    # --- perktest_switch -------------------------------------------------
    k = fake_kronos(with_mod=False)
    rc, out = run_switch(staging, "perktest_switch.py", ["on"], k)
    check("perktest on, no blackwing_menu: exit 1, names the missing mod",
          rc == 1 and "blackwing_menu" in out and "install" in out.lower(), out.strip()[-200:])
    shutil.rmtree(k, ignore_errors=True)

    k = fake_kronos(with_mod=True, with_lua=False)
    rc, out = run_switch(staging, "perktest_switch.py", ["on"], k)
    trig = mod_path(k, "mods", "blackwing_menu", "lua", "blackwing_perktest_on_post.lua")
    store = mod_path(k, "blackwing_perktest", "settings.json")
    check("perktest on, mod present but no lua dir: exit 0, trigger + store written",
          rc == 0 and os.path.isfile(trig) and os.path.isfile(store), out.strip()[-200:])
    with open(store, encoding="utf-8") as fh:
        vals = json.load(fh)["values"]
    check("perktest on (full): store run=1", vals.get("run") == 1, str(vals))
    shutil.rmtree(k, ignore_errors=True)

    k = fake_kronos(with_mod=True, with_lua=True)
    rc, out = run_switch(staging, "perktest_switch.py", ["on", "--only", "lavaheart"], k)
    check("perktest --only, perks Lua not installed: exit 1, names the missing file (no traceback)",
          rc == 1 and "blackwing_perks_data_post.lua" in out and "Traceback" not in out, out.strip()[-300:])
    write(mod_path(k, "mods", "blackwing_menu", "lua", "blackwing_perks_data_post.lua"),
          'local P = {\n    { idx=213, id="lavaheart", name="Lava Heart" },\n    { idx=12, id="cornucopia", name="Cornucopia" },\n}\n')
    rc, out = run_switch(staging, "perktest_switch.py", ["on", "--only", "lavaheart"], k)
    store = mod_path(k, "blackwing_perktest", "settings.json")
    ok = rc == 0 and os.path.isfile(store)
    if ok:
        with open(store, encoding="utf-8") as fh:
            vals = json.load(fh)["values"]
        ok = vals.get("run") == 3 and vals.get("only") == "213"
    check("perktest --only lavaheart with perks Lua: exit 0, store run=3 only=213", ok, out.strip()[-200:])
    rc, out = run_switch(staging, "perktest_switch.py", ["on", "--only", "nosuchperk"], k)
    check("perktest --only unknown perk: still refused by name (regression)",
          rc != 0 and "unknown perk" in out.lower(), out.strip()[-200:])
    shutil.rmtree(k, ignore_errors=True)

    # --- modetest_switch -------------------------------------------------
    k = fake_kronos(with_mod=True, with_lua=True)
    gsc = mod_path(k, "mods", "blackwing_menu", "gsc_src", "zm_blackwing_modemaker.gsc")
    modes = os.path.join(staging, "modes.json")
    write(modes, json.dumps({"modes": [{"id": "hunt", "name": "Hunt", "rules": {"bw_zombie_speed": "2"}}]}))
    rc, out = run_switch(staging, "modetest_switch.py", ["on", "--mode", "hunt", "--data", modes], k)
    check("modetest on, no GSC: exit 1, 'Write to mod' message (no traceback)",
          rc == 1 and "Write to mod" in out and "Traceback" not in out, out.strip()[-200:])
    write(gsc, "// zm_blackwing_modemaker.gsc without the test hook\n")
    rc, out = run_switch(staging, "modetest_switch.py", ["on", "--mode", "hunt", "--data", modes], k)
    check("modetest on, GSC without the hook: exit 1, 'Write to mod' message",
          rc == 1 and "Write to mod" in out, out.strip()[-200:])
    write(gsc, "// zm_blackwing_modemaker.gsc\n// reads blackwing_modetest at match load\n")
    rc, out = run_switch(staging, "modetest_switch.py", ["on", "--mode", "nope", "--data", modes], k)
    check("modetest on, unknown mode: exit 1, names the mode (regression)",
          rc == 1 and "unknown mode" in out, out.strip()[-200:])
    rc, out = run_switch(staging, "modetest_switch.py", ["on", "--mode", "hunt", "--data", modes], k)
    store = mod_path(k, "blackwing_modetest", "settings.json")
    ok = rc == 0 and os.path.isfile(store)
    if ok:
        with open(store, encoding="utf-8") as fh:
            vals = json.load(fh)["values"]
        ok = vals.get("mode") == "hunt" and vals.get("k1") == "bw_enabled"
    check("modetest on --mode hunt: exit 0, store mode=hunt with the mode dvars", ok, out.strip()[-200:])
    shutil.rmtree(k, ignore_errors=True)

    shutil.rmtree(staging, ignore_errors=True)
    print("-" * 60)
    print("%d checks, %d passed, %d failed" % (PASS + FAIL, PASS, FAIL))
    print("ALL TESTS PASSED" if FAIL == 0 else "TESTS FAILED")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
