"""bw_char_preflight -- is the character test actually armed? Read-only, one answer.

Every failure this project has had with "I installed it and nothing happened" was a wiring gap that a check could have
caught: the mod switched off, Stock Mod Zones off, the wrong map, a `.gsc` with no `.gscc` beside it, a model that is not
in the zone the menu points at, or a custom-script slot past Kronos's 64. This runs all of those checks and prints one
verdict per character zone that is installed.

    py -3.12 tools\\bw_char_preflight.py                every character zone in the Library
    py -3.12 tools\\bw_char_preflight.py bw_ch_proof_01   one of them
    py -3.12 tools\\bw_char_preflight.py --json

Exit 0 = every check passed. Exit 1 = at least one FAILED line. Exit 2 = could not check (refuses rather than guesses).

It never writes, never starts the game and never changes a switch.
"""
from __future__ import annotations

import argparse
import sys
import json
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_paths  # noqa: E402
import custom_ff_core as C  # noqa: E402

GAME = ("cod25-cod.exe", "cod25.exe", "cod.exe", "KronosLauncher.exe", "acts.exe")
SLOT_LIMIT = 64
LUA = "blackwing_operators_post.lua"


def running():
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=60,
                           creationflags=0x08000000)
    except Exception:  # noqa: BLE001
        return []
    out = (r.stdout or "").lower()
    return [g for g in GAME if ('"%s"' % g.lower()) in out]


def own_map_hosts():
    """{stock map: [own map names hosted on it]} from E:\\zm_bo7_custom_ff\\_own\\*\\recipe.json.
    Every own map in this project is hosted on zm_sat_firefly - The Giant (zm_factory) and Kino (zm_theater) included."""
    out = {}
    root = r"E:\zm_bo7_custom_ff\_own"
    if not os.path.isdir(root):
        return out
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d, "recipe.json")
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            continue
        host = r.get("host") or r.get("host_map")
        if host:
            out.setdefault(host, []).append(d)
    return out


def char_mods(mods):
    out = []
    for d in sorted(os.listdir(mods)):
        p = os.path.join(mods, d, "bw_models.json")
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                j = json.load(f)
        except (OSError, ValueError):
            continue
        names = [m.get("name") for m in j.get("models", [])]
        if any(str(n).startswith("bw_ch_") for n in names):
            out.append((d, j.get("zone"), names))
    return out


def slot_use(mods, zone_folder, switches):
    """(all scripts, [slots]): which custom-script slots this mod's scripts land in, counted the way Kronos counts them: ENABLED mods only (a
    mod missing from mods.json counts as on), alphabetical, each mod's scripts\\ in name order"""
    order = []
    for d in sorted(os.listdir(mods)):
        if switches.get(d) is False:                 # switched off: Kronos does not load it, so it costs no slot
            continue
        sp = os.path.join(mods, d, "scripts")
        if not os.path.isdir(sp):
            continue
        names = [f for f in sorted(os.listdir(sp)) if f.lower().endswith((".gsc", ".gscc"))]
        stems_cc = {os.path.splitext(f)[0].lower() for f in names if f.lower().endswith(".gscc")}
        for f in names:
            low = f.lower()
            if low.endswith(".gscc") or (low.endswith(".gsc") and os.path.splitext(low)[0] not in stems_cc):
                order.append((d, f))
    mine = [i + 1 for i, (d, _f) in enumerate(order) if d == zone_folder]
    return len(order), mine


def offered(text):
    """the characters a menu file offers: its lines  [number] = "bw_ch_..." """
    return set(re.findall(r'^\s*\[\d+\]\s*=\s*"(bw_ch_[a-z0-9_]+)"', text, re.M))


def map_scope(meta):
    """Distinguish an absent optional filter from a malformed or empty allowlist."""
    if meta.get("zone_load") != "per_map":
        return "FAILED", [], "expected per_map loading"
    if "zone_maps" not in meta:
        return "NOTE", [], "unfiltered per-map pack, may consume memory in the lobby and on every map"
    maps = meta["zone_maps"]
    if (not isinstance(maps, list) or not 1 <= len(maps) <= 4 or
            not all(isinstance(m, str) and m.strip() and m == m.strip() for m in maps)):
        return "FAILED", [], "invalid zone_maps filter"
    return "PASS", maps, ", ".join(maps)


def check(mods, folder, zone, names, switches, menu):
    res = []

    def ok(label, cond, detail=""):
        res.append(("PASS" if cond else "FAILED", label, detail))

    mod_dir = os.path.join(mods, folder)
    ok("the mod folder exists", os.path.isdir(mod_dir), mod_dir)
    ok("switched on in mods.json", switches.get(folder) is True, "enabled=%r" % switches.get(folder))
    ok("Stock Mod Zones is on (it serves the .ff)",
       switches.get("stock_mod_zones") is True, "enabled=%r" % switches.get("stock_mod_zones"))

    try:
        with open(os.path.join(mod_dir, "mod.json"), encoding="utf-8") as f:
            mj = json.load(f)
        if not isinstance(mj, dict):
            raise ValueError("not a table")
        status, maps, detail = map_scope(mj)
    except (OSError, ValueError) as e:                                       # one broken pack must not hide the others
        status, maps, detail = "FAILED", [], "mod.json cannot be read (%s)" % e
    res.append((status, "map scope (per_map)", detail))

    # 12-13 correction: EVERY own map is hosted on zm_sat_firefly (zm_factory = The Giant, zm_theater = Kino, and the
    # rest), so a character zone on firefly DOES load during an own-map run, the Giant's included. This used to be a
    # check that always passed and that I read as "it cannot reach the Giant test" - it was wrong. State it instead.
    hosts = own_map_hosts()
    shared = sorted(set(maps) & set(hosts))
    if shared:
        who = ", ".join(sorted({z for m in shared for z in hosts.get(m, [])}))
        res.append(("NOTE", "names a map that hosts own maps (%s)" % who,
                    "it will load during those own-map runs too, including the Giant: about 389 MB of zone memory. "
                    "Switch it off before a Giant test if memory is tight."))

    ff = os.path.join(mod_dir, "mod.ff")
    good, checks, _inner = (False, {}, None)
    if os.path.isfile(ff):
        good, checks, _inner = C.check_zone_file(ff, zone)
    ok("mod.ff passes the game's own zone checks", good,
       "%d bytes" % os.path.getsize(ff) if os.path.isfile(ff) else "missing")

    sp = os.path.join(mod_dir, "scripts")
    loose = []
    if os.path.isdir(sp):
        for dp, _dn, fn in os.walk(sp):
            for f in fn:
                if f.lower().endswith(".gsc"):
                    stem = os.path.splitext(f)[0]
                    if not os.path.isfile(os.path.join(dp, stem + ".gscc")) and \
                       not os.path.isfile(os.path.join(dp, "compiled", stem + ".gscc")):
                        loose.append(f)
    ok("every script has a compiled .gscc (an uncompiled one is inert)", not loose, ", ".join(loose) or "all compiled")

    total, slots = slot_use(mods, folder, switches)
    ok("its scripts land inside Kronos's %d-slot limit" % SLOT_LIMIT,
       all(s <= SLOT_LIMIT for s in slots), "slot %s of %d" % (", ".join(map(str, slots)) or "None", total))

    if "O.ownModel = function" in menu:                                      # since 12-22 the pack says itself what it holds
        lst = os.path.join(mod_dir, "lua", folder + "_list_post.lua")
        with open(lst if os.path.isfile(lst) else os.devnull, encoding="utf-8") as f:
            menu = f.read()
    there = offered(menu)
    missing = [n for n in names if str(n).startswith("bw_ch_") and n not in there]
    ok("every model is offered by the Operators menu", not missing,
       "missing from the menu: " + ", ".join(missing) if missing else "%d model(s) in the menu list" % len(names))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    mods = bw_paths.kronos_mods()
    mods_json = os.path.join(os.path.dirname(mods), "mods.json")
    if not os.path.isdir(mods):
        print("refused: no mods folder at %s" % mods)
        return 2
    try:
        with open(mods_json, encoding="utf-8") as f:
            switches = json.load(f).get("enabled", {})
    except (OSError, ValueError) as e:
        print("refused: mods.json will not parse (%s)" % e)
        return 2

    lua_path = os.path.join(mods, "blackwing_menu", "lua", LUA)
    menu = ""
    try:
        with open(lua_path, encoding="utf-8") as f:
            menu = f.read()
    except OSError:
        pass

    busy = running()
    zones = char_mods(mods)
    if a.folder:
        zones = [z for z in zones if z[0] == a.folder]
        if not zones:
            print("refused: requested character pack not found", file=sys.stderr)
            return 2
    report = {"game_running": busy, "mods_json": mods_json, "zones": {}}
    worst = 0
    for folder, zone, names in zones:
        res = check(mods, folder, zone, names, switches, menu)
        report["zones"][folder] = {"zone": zone, "models": names, "checks": res}
        bad = [r for r in res if r[0] == "FAILED"]
        worst = max(worst, 1 if bad else 0)

    if a.json:
        print(json.dumps(report, indent=1))
        return worst
    print("mods.json : %s" % mods_json)
    print("game      : %s" % (", ".join(busy) if busy else "not running"))
    if not zones:
        print("no character zone installed (tools\\bw_install_charzone.py)")
        return 0
    for folder, data in report["zones"].items():
        print("\n== %s   zone %s   %d model(s)" % (folder, data["zone"], len(data["models"])))
        for state, label, detail in data["checks"]:
            print("  %-6s %-58s %s" % (state, label, detail))
        print("  -> %s" % ("OFFLINE CHECKS PASSED - appearance unverified" if not any(c[0] == "FAILED" for c in data["checks"]) else "NOT ARMED"))
    if busy:
        print("\nThe game or Kronos is running: close it before installing anything, but playing is the test.")
    return worst


if __name__ == "__main__":
    sys.exit(main())
