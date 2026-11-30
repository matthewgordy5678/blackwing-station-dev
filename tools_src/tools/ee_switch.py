"""Switch the Blackwing BO7 EASTER EGG RUNNER on / off with no clicks (main pc helper EE MAKER, 11-29).

    py -3 ee_switch.py on [--map zm_sat_firefly] [--start N] [--no-debug]
    py -3 ee_switch.py off
    py -3 ee_switch.py status

'on' writes the Kronos store file kronos\\blackwing_ee_cfg\\settings.json (values.run = 1, debug = 1, start = N,
map = the EE to run; empty map = the BO7 map's own, level.script). scripts\\zm_blackwing_ee_runner.gsc reads it once at
each match load and starts the Easter egg at step N; debug shows markers for the next steps, a glow on every step spot
and step lines (dvar bw_ee_skip 1 in the console finishes the current step). 'off' removes the file.
Dvar bw_ee 1 / 0 wins over the file. Never starts or touches the game. TURN IT OFF BEFORE A RELEASE.
"""
import json
import os
import re
import sys

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
STORE_DIR = os.path.join(KRONOS, "blackwing_ee_cfg")
STORE = os.path.join(STORE_DIR, "settings.json")


def read_store():
    if not os.path.isfile(STORE):
        return None
    try:
        with open(STORE, encoding="utf-8") as fh:
            return json.load(fh).get("values", {})
    except (OSError, ValueError):
        return {"run": "unreadable"}


def status():
    v = read_store()
    if v is None:
        print("ee test    : OFF (no %s)" % STORE)
    else:
        print("ee test    : ON  run=%s map=%s start=%s debug=%s  %s" % (v.get("run"), v.get("map") or "(the map's own)",
                                                                     v.get("start"), v.get("debug"), STORE))
    # kept free of other ON/OFF words: blackwing_control_panel.pyw reads this output
    print("dvar       : bw_ee 1 or 0 in the game wins over the file; dvar bw_ee_skip 1 finishes a step")


def turn_on(map_key="", start=1, debug=True):
    os.makedirs(STORE_DIR, exist_ok=True)
    with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"dvars": {}, "values": {"run": "1", "debug": "1" if debug else "0", "start": str(int(start)),
                                           "map": map_key or ""}, "version": 1}, fh, indent=4)
        fh.write("\n")


def turn_off():
    if os.path.isfile(STORE):
        os.remove(STORE)
    try:
        os.rmdir(STORE_DIR)
    except OSError:
        pass


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status"):
        print(__doc__)
        return 2
    if argv[0] == "on":
        m, start = "", 1
        if "--map" in argv:
            i = argv.index("--map")
            m = argv[i + 1] if i + 1 < len(argv) else ""
            if not re.fullmatch(r"[a-z0-9_]*", m):
                print("--map must be a BO7 map name like zm_sat_firefly")
                return 2
        if "--start" in argv:
            i = argv.index("--start")
            if i + 1 >= len(argv) or not argv[i + 1].isdigit() or int(argv[i + 1]) < 1:
                print("--start needs a step number (1 or more)")
                return 2
            start = int(argv[i + 1])
        turn_on(m, start, "--no-debug" not in argv)
        print("EE test ON for the next match load (step %d%s)." % (start, ", map " + m if m else ""))
    elif argv[0] == "off":
        turn_off()
        print("EE test OFF (store file removed; a running match keeps it until the next match load).")
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
