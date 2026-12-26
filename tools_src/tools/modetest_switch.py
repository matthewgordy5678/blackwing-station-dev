"""Blackwing BO7 MODE TEST: the next match plays with one Mode Maker mode, with no clicks (main pc helper MODE MAKER, 11-29).

    py -3 modetest_switch.py on --mode <id> [--data <modes.json>]   every match load uses that mode's rules
    py -3 modetest_switch.py on --last                              the mode tested last time
    py -3 modetest_switch.py off
    py -3 modetest_switch.py status
    py -3 modetest_switch.py release     exit 1 while the switch is on (for release scripts)

'on' writes the Kronos store file kronos\\blackwing_modetest\\settings.json: values.mode = id, values.n = N,
values.k1..kN = dvar names, values.v1..vN = values (the mode's rules: bw_enabled 1, the plain base when the mode has
it, then its own). scripts\\zm_blackwing_modemaker.gsc (written by the Mode Maker's Write to mod) reads it at every
match load, sets those dvars before the mode scripts read them, and keeps the old values; after 'off' the next match
load puts them back. Any Zombies match works (Standard is fine); our Select Match mode rows also work.
In the game: dvar bw_mm_dbg says what happened ("TEST mode hunt: set 15 dvars ...").
It never starts or touches the game. The switch file is outside kronos\\mods, so it never ships in the Drive zip.
TURN IT OFF before a release (release time: the Control Panel / release check).
"""
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    WORKBENCH = os.path.dirname(HERE)
KRONOS = os.environ.get("BW_MODEMAKER_KRONOS") or KRONOS
WORKBENCH = os.environ.get("BW_MODEMAKER_WORKBENCH") or WORKBENCH
STORE_DIR = os.path.join(KRONOS, "blackwing_modetest")
STORE = os.path.join(STORE_DIR, "settings.json")
GSC = os.path.join(KRONOS, "mods", "blackwing_menu", "gsc_src", "zm_blackwing_modemaker.gsc")  # GSC 64 LIMIT: source
DATA_JSON = os.path.join(WORKBENCH, "data", "modes", "modes.json")
LAST = os.path.join(WORKBENCH, "data", "modes", "last_test.txt")


def read_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def mode_dvars(data, m):
    out = {"bw_enabled": "1"}
    if m.get("plain"):
        out.update(data.get("plain_rules") or {})
    out.update(m.get("rules") or {})
    return out


def extinction_script(kronos):
    return os.path.join(kronos, "mods", "bw_extinction_mode", "scripts", "compiled", "zm_blackwing_extinction.gscc")


def has_extinction_script(kronos):
    """The compiled script is there and its mod is not switched off. The old timer script shipped as source alone."""
    path = extinction_script(kronos)
    try:
        if not os.path.isfile(path) or not os.path.getsize(path):
            return False
        with open(os.path.join(kronos, "mods.json"), encoding="utf-8-sig") as fh:
            return (json.load(fh).get("enabled") or {}).get("bw_extinction_mode") is not False
    except FileNotFoundError:
        return True  # no switch file: Kronos loads every mod
    except (OSError, ValueError, AttributeError):
        return False


def turn_on(mode_id, data_path=None):
    try:
        with open(GSC, encoding="utf-8") as fh:
            has_hook = "blackwing_modetest" in fh.read()
    except OSError:
        has_hook = False
    if not has_hook:
        print("the mod has no %s yet: press Write to mod in the Mode Maker once" % os.path.basename(GSC))
        return 1
    data = read_json(data_path or DATA_JSON)
    if not data:
        print("cannot read the mode data %s" % (data_path or DATA_JSON))
        return 1
    m = next((x for x in data.get("modes") or [] if x.get("id") == mode_id), None)
    if not m:
        print("unknown mode '%s' (modes: %s)" % (mode_id, ", ".join(x.get("id", "?") for x in data.get("modes") or [])))
        return 1
    dv = mode_dvars(data, m)
    if str(dv.get("bw_ext")) == "1" and not has_extinction_script(KRONOS):
        print("Extinction needs its compiled game script, with its mod switched on. The test switch was left unchanged.")
        return 1
    vals = {"mode": mode_id, "name": m.get("name", ""), "n": str(len(dv)),
            "asked": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
    for i, (k, v) in enumerate(dv.items(), 1):
        vals["k%d" % i] = k
        vals["v%d" % i] = str(v)
    os.makedirs(STORE_DIR, exist_ok=True)
    with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"dvars": {}, "values": vals, "version": 1}, fh, indent=4)
        fh.write("\n")
    try:
        with open(LAST, "w", encoding="utf-8") as fh:
            fh.write(mode_id)
    except OSError:
        pass
    print("mode test ON: %s (%s) at every match load, %d dvars: %s" % (
        m.get("name"), mode_id, len(dv), ", ".join("%s=%s" % kv for kv in dv.items())))
    return 0


def status():
    d = read_json(STORE)
    v = (d or {}).get("values", {}) if isinstance(d, dict) else {}
    if os.path.isfile(STORE):
        print("*** TEST SWITCH IS ON *** every match plays the test mode. Turn it off before a release:  modetest_switch.py off")
    if os.path.isfile(STORE) and not v.get("mode"):
        print("mode test   : ON but its file is broken: turn it off  [%s]" % STORE)
    elif v.get("mode"):
        print("mode test   : ON  %s (%s), %s dvars, asked %s  [%s]" % (v.get("mode"), v.get("name", "?"), v.get("n", "?"),
                                                                    v.get("asked", "?"), STORE))
    else:
        print("mode test   : OFF (no %s)" % STORE)
    print("in the game : dvar bw_mm_dbg tells what the GSC did")


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status", "release"):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "release":
        on = os.path.isfile(STORE)
        print("RELEASE BLOCKED: the mode test switch is ON" if on else "release: the mode test switch is off")
        return 1 if on else 0
    if cmd == "on":
        data_path = argv[argv.index("--data") + 1] if "--data" in argv and argv.index("--data") + 1 < len(argv) else None
        if "--mode" in argv and argv.index("--mode") + 1 < len(argv):
            mode_id = argv[argv.index("--mode") + 1].strip()
        elif "--last" in argv or len(argv) == 1:
            try:
                mode_id = open(LAST, encoding="utf-8").read().strip()
            except OSError:
                print("no mode tested yet: pick one in the Mode Maker (Test in BO7)")
                return 1
        else:
            print("on needs --mode <id> or --last")
            return 2
        rc = turn_on(mode_id, data_path)
        status()
        return rc
    if cmd == "off":
        if os.path.isfile(STORE):
            os.remove(STORE)
            try:
                os.rmdir(STORE_DIR)
            except OSError:
                pass
            print("mode test OFF (removed the switch file). The next match load puts the old dvar values back.")
        else:
            print("mode test was already off")
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
