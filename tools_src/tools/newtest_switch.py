"""newtest_switch.py on | off | status - the TRAPS + LIGHTING + POWER-UPS TEST for the next match (used by Test Everything).

on = kronos/blackwing_newtest/settings.json (values.run = 1). zm_blackwing_traps_fx.gsc then sets the 5 light presets, drops a
bonus points power-up on the player and counts the points, drops a Star Wars one, waits for zombies and fires a trap.
poi_reg.log: blackwing status: bw_nt_st = START / LIGHT x set=x / POWERUP before=N after=N / THEMED dropped=x / TRAP near=N killed=N / DONE
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_paths  # noqa: E402

STORE = os.path.join(bw_paths.kronos(), "blackwing_newtest", "settings.json")


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status"):
        print(__doc__)
        return 2
    if argv[0] == "on":
        os.makedirs(os.path.dirname(STORE), exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1}, "version": 1}, fh, indent=4)
    elif argv[0] == "off" and os.path.isfile(STORE):
        os.remove(STORE)
    print("traps / lighting / power-ups test: %s" % ("ON for the next match" if os.path.isfile(STORE) else "off"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
