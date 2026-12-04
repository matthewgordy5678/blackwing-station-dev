"""relictest_switch.py on [numbers | all] | off | status | list - the RELIC PORTAL TEST for the next match (Test Everything, overnight).

on = kronos\\blackwing_relictest\\settings.json (values.run = 1, values.list = relic numbers, the order in data\\relics\\hunt.json).
    on               the default list: every one of the 22 rules and the 3 portal colours comes at least once
    on 1 13 25       only these relics ("on 1,13,25" works too), "on all" = every relic with a trial
zm_blackwing_relic_trials.gsc then plays one relic after the other by itself: steps, portal, trial with real right and wrong
hits, back to the portal. Each takes about 1 to 1.5 minutes and writes one line into poi_reg.log:
    blackwing status: bw_rt_test_st = RESULT 1/13 n=1 ash_1 main=.. second=.. colour=.. there=yes waves=4/4 kills=12 refused=4/4
        strong=4 gun=yes/yes perks=yes shops=yes relics=yes home=yes reward=yes s=48 ok=1          (ok=0 stop=... = it got stuck)
    blackwing status: bw_rt_test_st = DONE <last relic> zombies=N paused=1 resumed=1               (the whole list is over)
In the match the same list is dvar bw_rt_test_list. Nothing is saved: no relic gets unlocked by the test. off clears all of it.
release_check.py warns while the file is there.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_paths  # noqa: E402

STORE = os.path.join(bw_paths.kronos(), "blackwing_relictest", "settings.json")


def relics():
    """[(number, relic)] of every relic that has a trial (not the Eternal ones)"""
    import relic_hunt_core as RH
    return [(i + 1, r) for i, (_m, r) in enumerate(RH.rows(RH.load())) if r["class"] <= 4]


def facts(r):
    """what one relic shows: its main rule, its second rule, the colour of its portal"""
    import relic_hunt_core as RH
    out = {"main " + r["trial"], "colour " + RH.COLOURS[r["class"]]}
    if r.get("twist"):
        out.add("second " + r["twist"])
    return out


def default_list():
    """few relics that show every rule and colour; the short trials (fewest waves) first"""
    import relic_hunt_core as RH
    left = {"main " + k for k in RH.RULES} | {"second " + k for k in RH.TWISTS if k} | {"colour " + c for c in RH.COLOURS.values()}
    pool, out = relics(), []
    while left:
        n, r = max(pool, key=lambda q: (len(facts(q[1]) & left), -q[1]["class"], -q[0]))
        if not facts(r) & left:
            raise SystemExit("no relic has: " + ", ".join(sorted(left)))
        out.append(n)
        left -= facts(r)
    return sorted(out)


def parse(args):
    """the numbers after on -> list (empty = the default list)"""
    words = " ".join(args).replace(",", " ").split()
    if not words:
        return default_list()
    good = [n for n, _r in relics()]
    if words == ["all"]:
        return good
    bad = [w for w in words if not w.isdigit() or int(w) not in good]
    if bad:
        raise SystemExit("no relic with a trial has the number: " + ", ".join(bad))
    return [int(w) for w in words]


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status", "list"):
        print(__doc__)
        return 2
    if argv[0] == "list":
        for n, r in relics():
            print("%2d %-11s %s" % (n, r["id"], ", ".join(sorted(facts(r)))))
        print("default list: " + " ".join(map(str, default_list())))
        return 0
    if argv[0] == "on":
        nums = parse(argv[1:])
        os.makedirs(os.path.dirname(STORE), exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1, "list": " ".join(map(str, nums))}, "version": 1}, fh, indent=4)
        print("relics: " + " ".join(map(str, nums)))
    elif argv[0] == "off" and os.path.isfile(STORE):
        os.remove(STORE)
    print("relic portal test: %s" % ("ON for the next match" if os.path.isfile(STORE) else "off"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
