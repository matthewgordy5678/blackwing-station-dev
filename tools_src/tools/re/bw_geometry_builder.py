"""bw_geometry_builder -- ONE geometry builder, driven by a map recipe.

Replaces the per-map script. The proven collision internals stay where they are; this module
supplies every map-specific value from a recipe so no coordinates are typed by hand and no map
needs its own builder.

    py -3.15 tools/re/bw_geometry_builder.py <recipe.json> <out folder> [--apron] [--door]
              [--define-base] [--own-names LABEL] [--ground-patches FILE]

Recipe keys (all required unless marked):
    map            short name, e.g. "kino"
    host_zone      full path to the host .ff the tiles are packed into
    solid          full path to the imported map's solid.json
    at             [x, y, z] world origin of the imported map inside the host
    slots          {"<cell>": <slot>, ...} collision cells and their col_map slots
    nav_survey     host frame name, e.g. "zm_sat_firefly"          (optional)
    exit_out       [x, y, z] exit point of the imported map        (optional, door-stairs only)
    door_gap       [x0, y0, x1, y1] in imported-map units          (optional, --door only)
    stair          {x:[x0,x1], y0, landing, rise, tread, bottom, top_z, end_z}
                   top_z and end_z are the upper and lower landing heights in world units (--door)

Anything missing that the requested flags need is reported and the build is refused -- the
builder does not silently guess a coordinate.
"""
import argparse
import math
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bw_kino_coll3_build as CORE   # the proven internals, unrenamed for history


REQUIRED = ("map", "host_zone", "solid", "at", "slots")


def load_recipe(path):
    r = json.load(open(path, encoding="utf-8-sig"))
    missing = [k for k in REQUIRED if k not in r]
    if missing:
        raise SystemExit("recipe %s is missing required key(s): %s" % (path, ", ".join(missing)))
    return r


def _survey(r):
    survey = r.get("nav_survey")
    if isinstance(survey, str) and survey.strip() and survey.replace("_", "").isalnum():
        return survey
    host = os.path.basename(str(r.get("host_zone", "")).replace("\\", "/")).lower()
    if "nav_survey" not in r and host == "zm_sat_firefly.ff":
        return "zm_sat_firefly"
    return None


def apply_recipe(r):
    """Push the recipe into the builder's module globals and report what was set."""
    CORE.HOST = r["host_zone"]
    CORE.SOLID = r["solid"]
    CORE.AT = tuple(float(v) for v in r["at"])
    CORE.SLOTS = {int(k): int(v) for k, v in r["slots"].items()}
    CORE.NAV_SURVEY = _survey(r)
    if "exit_out" in r:
        CORE.EXIT_OUT = tuple(float(v) for v in r["exit_out"])
    if "door_gap" in r:
        CORE.DOOR_GAP = tuple(float(v) for v in r["door_gap"])
    if "stair" in r:
        s = r["stair"]
        CORE.STAIR_X = tuple(float(v) for v in s["x"])
        CORE.STAIR_Y0 = float(s["y0"])
        CORE.STAIR_LANDING = float(s["landing"])
        CORE.STAIR_RISE = float(s["rise"])
        CORE.STAIR_TREAD = float(s["tread"])
        CORE.STAIR_BOTTOM = float(s["bottom"])
        CORE.STAIR_TOP_Z = float(s["top_z"]) if "top_z" in s else None
        CORE.STAIR_END_Z = float(s["end_z"]) if "end_z" in s else None
    return {
        "HOST": CORE.HOST, "SOLID": CORE.SOLID, "AT": CORE.AT, "SLOTS": CORE.SLOTS,
        "NAV_SURVEY": CORE.NAV_SURVEY, "EXIT_OUT": CORE.EXIT_OUT,
        "DOOR_GAP": CORE.DOOR_GAP,
    }


def check_flags(r, want_door, want_apron=False):
    """Refuse rather than guess when a requested feature has no data in the recipe.

    This used to WARN for a missing door_gap/stair and then let the build continue, which meant
    the builder silently used whatever values the module already held -- Kino's doorway geometry.
    Any other map built with --door without its own door data would have inherited Kino's gap
    and stairs. That is cross-map contamination, so it is now a hard refusal.
    """
    fatal = []
    if want_door:
        for k in ("door_gap", "stair", "exit_out"):
            if k not in r:
                fatal.append("--door needs recipe key %r (refusing rather than reusing another map's values)" % k)
        if "stair" in r:
            stair = r["stair"]
            try:
                top, end, bottom, rise, tread, landing = (
                    float(stair[k]) for k in ("top_z", "end_z", "bottom", "rise", "tread", "landing"))
                if not all(map(math.isfinite, (top, end, bottom, rise, tread, landing))):
                    raise ValueError
                if not (top > end > bottom and rise > 0 and tread > 0 and landing > 0):
                    raise ValueError
                if top - rise >= top or (top - end) / rise > 10000:
                    raise ValueError
            except (KeyError, TypeError, ValueError, OverflowError):
                fatal.append("--door needs finite stair.top_z > end_z > bottom and positive rise, tread and landing (max 10000 steps)")
    warnings = []
    if want_apron and not _survey(r):
        fatal.append("--apron requires a valid nav_survey for this host")
    return fatal, warnings


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("recipe")
    ap.add_argument("out")
    ap.add_argument("--apron", action="store_true")
    ap.add_argument("--door", action="store_true")
    ap.add_argument("--define-base", action="store_true")
    ap.add_argument("--own-names", metavar="LABEL")
    ap.add_argument("--ground-patches")
    a = ap.parse_args()

    r = load_recipe(a.recipe)
    fatal, warnings = check_flags(r, a.door, a.apron)
    for w in warnings:
        print("WARNING: %s" % w)
    if fatal:
        for f in fatal:
            print("REFUSED: %s" % f)
        raise SystemExit("refusing to build: the recipe lacks data for a requested feature")

    applied = apply_recipe(r)
    print("recipe   : %s" % os.path.basename(a.recipe))
    print("map      : %s" % r["map"])
    for k, v in applied.items():
        print("  %-11s %s" % (k, v))

    argv = [sys.argv[0], a.out]
    if a.apron: argv.append("--apron")
    if a.door: argv.append("--door")
    if a.define_base: argv.append("--define-base")
    if a.own_names: argv += ["--own-names", a.own_names]
    if a.ground_patches: argv += ["--ground-patches", a.ground_patches]
    print("flags    : %s" % " ".join(argv[1:]))
    print()

    sys.argv = argv
    return CORE.main()


if __name__ == "__main__":
    raise SystemExit(main() or 0)
