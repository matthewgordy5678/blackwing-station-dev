r"""bw_tiles_verdict.py (Claude 8, 12-07, NACHT-144-CHECK) - READ-ONLY post-run checker.

Reads the t_tiles value from blackwing_own_maps_results.json (the copy in a session folder, or the live
kronos/blackwing_own_maps_out/results.json) and prints PASS / FAIL for the expected tiles mode.
Writes nothing. Exit code: 0 PASS, 1 FAIL, 2 cannot decide (missing file / value / wrong map).

  py -3.12 bw_tiles_verdict.py <session folder or results.json> --expect refused|on [--map zm_prototype] [--after <unix s>]

  --expect refused  package ABSENT run (a): pass = "tiles mode REFUSED (...)"   <- the cell-529 proof / rollback trigger
  --expect on       package PRESENT run (b): pass = "tiles mode ON (...)"
  --map             b_picked must name this map ("picked <map> on ..."); default zm_prototype (Nacht)
  --after           the file must be newer than this time (stale results from an older run are refused)

The values come from bw_x_say in zm_blackwing_own_maps.gsc: "<text> | <gettime ms>".
  t_tiles: "tiles mode ON (rays H of N hit the tiles) <pkg>" / "tiles mode REFUSED (rays H of N, classic hold stays) <pkg>" /
           "tiles mode off (...)".
"""
import argparse
import json
import os
import re
import sys

NAMES = ("blackwing_own_maps_results.json", "results.json")


def find(path):
    if os.path.isfile(path):
        return path
    for n in NAMES:
        p = os.path.join(path, n)
        if os.path.isfile(p):
            return p
    return None


def verdict(values, expect, want_map):
    """-> (code, text); pure function on the 'values' dict"""
    pick = values.get("b_picked", "")
    if want_map and not re.search(r"\bpicked %s on\b" % re.escape(want_map), pick):
        return 2, "UNDECIDED: b_picked is %r, not map %s" % (pick, want_map)
    t = values.get("t_tiles")
    if not t:
        return 2, "UNDECIDED: no t_tiles value (the tile check did not report)"
    text = t.split(" | ")[0]
    m = re.match(r"tiles mode (ON|REFUSED|off)\b", text)
    if not m:
        return 2, "UNDECIDED: t_tiles not understood: %r" % text
    got = m.group(1).lower()
    rays = re.search(r"rays (\d+) of (\d+)", text)
    ray_txt = " (rays %s of %s)" % rays.groups() if rays else ""
    if got == expect:
        return 0, "PASS: expected %s, t_tiles = %r%s" % (expect.upper(), text, ray_txt)
    return 1, "FAIL: expected %s, t_tiles = %r%s" % (expect.upper(), text, ray_txt)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--expect", required=True, choices=("refused", "on"))
    ap.add_argument("--map", default="zm_prototype")
    ap.add_argument("--after", type=float, default=None)
    a = ap.parse_args(argv)
    f = find(a.path)
    if not f:
        print("UNDECIDED: no results file at %s" % a.path)
        return 2
    if a.after is not None and os.path.getmtime(f) < a.after:
        print("UNDECIDED: %s is older than --after (stale run)" % f)
        return 2
    try:
        values = json.load(open(f, encoding="utf-8")).get("values", {})
    except (OSError, ValueError) as e:
        print("UNDECIDED: cannot read %s: %s" % (f, e))
        return 2
    code, text = verdict(values, a.expect, a.map)
    print("%s  [%s]" % (text, f))
    return code


if __name__ == "__main__":
    sys.exit(main())
