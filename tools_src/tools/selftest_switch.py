"""Switch the Blackwing BO7 self-test on / off with no clicks (run it BEFORE the owner presses Play).

    py -3 selftest_switch.py on [--open] [--no-pass-claim] [--keep-perks]
    py -3 selftest_switch.py off
    py -3 selftest_switch.py status

'on' writes two small files (Kronos reads both at game start):
  1. kronos\\mods\\blackwing_menu\\lua\\blackwing_selftest_on_post.lua  - sets BLACKWING_SELFTEST_ON = true; the self-test
     Lua (blackwing_selftest_post.lua) then sets dvar bw_selftest 1: front-end checks at the menu + the in-match tour.
  2. kronos\\blackwing_selftest\\settings.json  - nengine store read by zm_blackwing_selftest.gsc: values.run = 1 runs
     the match tour even if the Lua side is not there.
'off' removes both. --open also sets BLACKWING_SELFTEST_OPEN (experimental: open BO7 pages by name at the menu).
--no-pass-claim / --keep-perks add flags to the same Lua file; the self-test Lua then sets bw_selftest_bp 0 /
bw_selftest_cleanup 0.
Results: py -3 selftest_report.py
"""
import json
import os
import sys

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
TRIGGER = os.path.join(KRONOS, "mods", "blackwing_menu", "lua", "blackwing_selftest_on_post.lua")
STORE_DIR = os.path.join(KRONOS, "blackwing_selftest")
STORE = os.path.join(STORE_DIR, "settings.json")
RESULTS = os.path.join(KRONOS, "blackwing_selftest_out", "results.json")


def lua_text(open_pages, no_claim, keep_perks):
    lines = [
        "-- Blackwing self-test TRIGGER (made by blackwing_bo7_prototype\\tools\\selftest_switch.py; delete = off).",
        "-- Only flags; blackwing_selftest_post.lua does the work and sets the dvars.",
        "do",
        "  rawset(_G, \"BLACKWING_SELFTEST_ON\", true)",
    ]
    if open_pages:
        lines.append("  rawset(_G, \"BLACKWING_SELFTEST_OPEN\", true)")
    if no_claim:
        lines.append("  rawset(_G, \"BLACKWING_SELFTEST_NOCLAIM\", true)")
    if keep_perks:
        lines.append("  rawset(_G, \"BLACKWING_SELFTEST_KEEP\", true)")
    lines.append("end")
    return "\n".join(lines) + "\n"


def status():
    print("trigger lua : %s" % ("ON  " + TRIGGER if os.path.isfile(TRIGGER) else "off (no " + TRIGGER + ")"))
    run = None
    if os.path.isfile(STORE):
        try:
            with open(STORE, encoding="utf-8") as fh:
                run = json.load(fh).get("values", {}).get("run")
        except (OSError, ValueError):
            run = "unreadable"
    print("store file  : %s" % (("run=%s  %s" % (run, STORE)) if run is not None else "off (no " + STORE + ")"))
    print("last results: %s" % (RESULTS if os.path.isfile(RESULTS) else "(none yet)"))


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status"):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "on":
        mod_dir = os.path.dirname(os.path.dirname(TRIGGER))  # kronos/mods/blackwing_menu
        if not os.path.isdir(mod_dir):
            print("no %s - install blackwing_menu first (One-Click Release / Write to mod), then try again" % mod_dir)
            return 1
        os.makedirs(os.path.dirname(TRIGGER), exist_ok=True)
        with open(TRIGGER, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(lua_text("--open" in argv, "--no-pass-claim" in argv, "--keep-perks" in argv))
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1}, "version": 1}, fh, indent=4)
            fh.write("\n")
        print("self-test ON for the next game start.")
    elif cmd == "off":
        for p in (TRIGGER, STORE):
            if os.path.isfile(p):
                os.remove(p)
        print("self-test OFF (trigger files removed; dvar bw_selftest stays as it is in a running game).")
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
