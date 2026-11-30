"""Switch the Blackwing BO7 TEST MODE on / off with no clicks (god mode + lots of points for every player).

    py -3 testmode_switch.py on [--points N]
    py -3 testmode_switch.py off
    py -3 testmode_switch.py status
    py -3 testmode_switch.py log          the last "blackwing testmode:" lines of cod25\\poi_reg.log

'on' writes the nengine store file kronos\\blackwing_testmode\\settings.json (values.run = 1, values.points = N,
default 500000). scripts\\zm_blackwing_testmode.gsc reads it once at each match load (nengine_store_load /
nengine_store_get, same pattern as the self-test and the geo probe). 'off' removes it.
Dvar bw_testmode 1 / 0 (BO7 Settings > BLACKWING STATION: TEST MODE) wins over the file; bw_test_points wins over
values.points.
In a match a red "TEST MODE" tag shows at the top of the screen and poi_reg.log gets "k1 mod: blackwing testmode: ..."
lines. TURN IT OFF BEFORE A RELEASE: tools\\release_check.py warns while the file is there.
"""
import json
import os
import re
import sys

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
STORE_DIR = os.path.join(KRONOS, "blackwing_testmode")
STORE = os.path.join(STORE_DIR, "settings.json")
LOG = os.path.join(os.path.dirname(KRONOS), "poi_reg.log")
DEFAULT_POINTS = 500000


def read_store():
    if not os.path.isfile(STORE):
        return None
    try:
        with open(STORE, encoding="utf-8") as fh:
            return json.load(fh).get("values", {})
    except (OSError, ValueError):
        return {"run": "unreadable"}


def last_log_lines(n=8):
    if not os.path.isfile(LOG):
        return []
    try:
        with open(LOG, encoding="utf-8", errors="replace") as fh:
            lines = [ln.rstrip("\r\n") for ln in fh if "blackwing testmode:" in ln]
    except OSError:
        return []
    return lines[-n:]


def status():
    v = read_store()
    if v is None:
        print("test mode   : OFF (no %s)" % STORE)
    else:
        print("test mode   : ON  run=%s points=%s  %s" % (v.get("run"), v.get("points", DEFAULT_POINTS), STORE))
    # kept free of other ON/OFF words: blackwing_control_panel.pyw reads this output (log lines: the "log" command)
    print("dvar        : bw_testmode 1 or 0 in the game wins over the file (BO7 Settings, Test Mode row)")


def show_log():
    lines = last_log_lines(16)
    if not lines:
        print("no blackwing testmode lines in %s yet (they appear after the next match load)" % LOG)
    for ln in lines:
        print(ln)


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status", "log"):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "log":
        show_log()
        return 0
    if cmd == "on":
        points = DEFAULT_POINTS
        if "--points" in argv:
            i = argv.index("--points")
            if i + 1 >= len(argv) or not re.fullmatch(r"[1-9][0-9]{0,8}", argv[i + 1]):
                print("--points needs a whole number from 1 to 999999999")
                return 2
            points = int(argv[i + 1])
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1, "points": points}, "version": 1}, fh, indent=4)
            fh.write("\n")
        print("test mode ON for the next match load (god mode + %d points)." % points)
    elif cmd == "off":
        if os.path.isfile(STORE):
            os.remove(STORE)
        try:
            os.rmdir(STORE_DIR)
        except OSError:
            pass
        print("test mode OFF (store file removed; a running match keeps it until the next match load,"
              " or set bw_testmode 0 in Settings).")
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
