"""Blackwing BO7 WEAPON TEST: give one of our guns at the next match, with no clicks (main pc helper WEAPON MAKER, 11-29).

    py -3 weapontest_switch.py on --only-weapon <key>   every real player gets that gun once the match is up
    py -3 weapontest_switch.py off
    py -3 weapontest_switch.py status
    py -3 weapontest_switch.py report                   the last result

Same store-file pattern as perktest_switch.py --only: 'on' writes the Kronos store file
kronos\\blackwing_weapontest\\settings.json (values.give = the gun key). zm_blackwing_weapons.gsc (bw_wp_test_main,
generated from tools\\bo3_weapons_to_bo7_template.gsc) reads it at match start, waits until a player is alive and the
self-test / perk sweep are not running, gives the gun (first BO7 stem this map can build), and writes
kronos\\blackwing_weapontest_out\\results.json: key, name, stem, held, shown (the name label), fx, verdict PASS / FAIL.
The poi_reg.log line is "k1 mod: weapons: dbg weapontest PASS: ...". It runs at every match load until 'off'.
The self-test (selftest_switch.py) has its own weapons step, but with 4 fixed BO7 guns; this one gives the gun you pick.
It never starts or touches the game. The trigger is outside kronos\\mods, so it never ships in the Drive zip.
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
KRONOS = os.environ.get("BW_WEAPONMAKER_KRONOS") or KRONOS
STORE_DIR = os.path.join(KRONOS, "blackwing_weapontest")
STORE = os.path.join(STORE_DIR, "settings.json")
OUT_DIR = os.path.join(KRONOS, "blackwing_weapontest_out")
RESULTS = os.path.join(OUT_DIR, "results.json")
GSC = os.path.join(KRONOS, "mods", "blackwing_menu", "gsc_src", "zm_blackwing_weapons.gsc")  # GSC 64 LIMIT: source
LOG = os.path.join(os.path.dirname(KRONOS), "poi_reg.log")


def installed_guns():
    """key -> our name, from the installed GSC (only guns that are in the game can be given)"""
    try:
        with open(GSC, encoding="utf-8") as fh:
            t = fh.read()
    except OSError:
        return {}
    if "bw_wp_test_main" not in t:
        return None
    return {d.split("|")[0]: d.split("|")[1] for d in re.findall(r'level\.bw_wp_def\[level\.bw_wp_def\.size\] = "([^"]*)";', t)}


def read_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def status():
    d = read_json(STORE)
    v = (d or {}).get("values", {})
    if v.get("give"):
        print("weapon test : ON  give %s (%s), asked %s  [%s]" % (v.get("give"), v.get("name", "?"), v.get("asked", "?"), STORE))
    else:
        print("weapon test : off (no %s)" % STORE)
    report()


def report():
    r = read_json(RESULTS)
    v = (r or {}).get("values", {})
    if not v:
        print("last result : (none yet)")
    else:
        print("last result : %s  %s (%s)  BO7 gun %s, held %s, label '%s', effect %s" % (
            v.get("verdict", "?"), v.get("key", "?"), v.get("name", "?"), v.get("stem", "?"), v.get("held", "?"), v.get("shown", ""),
            v.get("fx", "-")))
        if v.get("detail"):
            print("              %s" % v["detail"])
    if os.path.isfile(LOG):
        try:
            with open(LOG, encoding="utf-8", errors="replace") as fh:
                lines = [ln.rstrip() for ln in fh if "weapontest" in ln]
            for ln in lines[-4:]:
                print("log         : " + ln[-220:])
        except OSError:
            pass


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status", "report"):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "on":
        if "--only-weapon" not in argv or argv.index("--only-weapon") + 1 >= len(argv):
            print("on needs --only-weapon <key>, e.g. on --only-weapon sw_e11")
            return 2
        key = argv[argv.index("--only-weapon") + 1].strip()
        guns = installed_guns()
        if guns is None:
            print("the installed zm_blackwing_weapons.gsc has no weapon-test hook yet: press Save & Build in the Weapon Maker once")
            return 1
        if key not in guns:
            print("unknown gun '%s': it is not in the installed zm_blackwing_weapons.gsc (Save & Build it first)" % key)
            return 1
        import datetime
        os.makedirs(STORE_DIR, exist_ok=True)
        os.makedirs(OUT_DIR, exist_ok=True)
        if os.path.isfile(RESULTS):
            os.remove(RESULTS)        # an old result must not look like this test's
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"give": key, "name": guns[key],
                                               "asked": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}, "version": 1}, fh, indent=4)
            fh.write("\n")
        print("weapon test ON: %s (%s) is given at the next match load (after the self-test / perk sweep if they run)." % (guns[key], key))
    elif cmd == "off":
        if os.path.isfile(STORE):
            os.remove(STORE)
            print("weapon test OFF (removed %s). A match that is already up keeps what it gave." % STORE)
        else:
            print("weapon test was already off")
    elif cmd == "status":
        status()
    else:
        report()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
