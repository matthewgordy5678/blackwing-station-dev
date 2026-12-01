"""perk_wall.py - the perk wall, as the game draws it (Blackwing Station, 2D/HUD).

The in-game perk wall is perkRowLayout() in
mods/blackwing_menu/lua/blackwing_menu_post.lua (lines 1263-1297 at dev commit
700d62e). Since 11-29 it is NOT one row any more:

  * past 40 perks the icons shrink to 70% at most ("many" wall);
  * the wall stops at 3 rows along the bottom;
  * what does not fit becomes one "+N more" tile (L.shown / L.more), drawn in
    the next box slot after the shown icons (menu_post.lua ~L1445, L1474-1477).

tools/hud_maker.pyw still models the OLD layout (perk_layout / perk_boxes,
lines 348-372 at 700d62e): no 70% cap, no 3-row stop, no "+N more" tile, and
its checks default to 12 perks (warnings() / piece_boxes() perk_n=12; the GUI
spinbox defaults to 12 and caps at 90, hud_maker.pyw L878, L1286) while the
live game has 215 perks. So the tool's overlap / off-screen warnings are
computed on a layout the game never draws.

This module is the Lua maths, ported 1:1 to Python (same constants, same
floor(x + 0.5) rounding, same box order), plus a checker. It is stdlib-only
so it can live in tools/ next to hud_maker.pyw and be imported by it (see
patches/hud_maker.pyw.patch). It does not touch the game, BO7, or any model:
2D only.

  py -3.12 perk_wall.py check --menu-lua <blackwing_menu_post.lua>
                              --hud-json <hud.json> [--perks N]
      parse the live Lua constants, build the wall for the live perk count at
      every PERK ICON SIZE choice in hud.json, and report geometry + whether
      the OLD tool maths agrees (it should not, until the patch is merged).

  py -3.12 perk_wall.py wall [N] [pct] [--menu-lua ...]
      print one wall's geometry (size/step/cols/shown/more/rows/top/bottom).
"""

import json
import math
import os
import re
import sys

# The wall rule, from blackwing_menu_post.lua perkRowLayout (11-29 comment):
# "past 40 perks the icons shrink to 70% at most and the wall stops at 3 rows
# along the bottom; what does not fit becomes one '+N more' tile".
MANY_N = 40
MAX_ROWS = 3
MAX_SCALE_MANY = 0.7
CANVAS = (1920, 1080)

# The 100% row's constants, from the same function (step, size, cols + top y).
# Defaults are the live values at 700d62e; check --menu-lua re-reads them.
DEF_STEP, DEF_SIZE, DEF_COLS, DEF_TOP_Y = 51, 48, 34, 948

STEP_RE = re.compile(r"local\s+step,\s*size,\s*cols\s*=\s*(\d+),\s*(\d+),\s*(\d+)")
TOP_Y_RE = re.compile(r"local\s+iy\s*=\s*(\d+)\s*-\s*row\s*\*\s*step")
MANY_RE = re.compile(r"local\s+many\s*=\s*\(tonumber\(n\)\s*or\s*0\)\s*>\s*(\d+)")
CAP_RE = re.compile(r"if\s+many\s+and\s+sc\s*>\s*([0-9.]+)\s*then\s+sc\s*=\s*[0-9.]+\s*end")
ROWS_RE = re.compile(r"if\s+many\s+and\s+n\s*>\s*cols\s*\*\s*(\d+)\s*then")


def parse_menu_lua(text):
    """(step, size, cols, top_y, many_n, cap, max_rows) from menu Lua text.

    Raises ValueError naming the pattern that no longer matches, so a Lua
    edit that moves the constants fails loudly instead of silently checking
    stale numbers (same rule as hud_maker's settings patterns).
    """
    m = STEP_RE.search(text)
    if not m:
        raise ValueError("perkRowLayout step/size/cols line not found in menu Lua")
    step, size, cols = (int(v) for v in m.groups())
    m = TOP_Y_RE.search(text)
    if not m:
        raise ValueError("perkRowLayout top-y line (local iy = N - row * step) not found")
    top_y = int(m.group(1))
    many_n = int(MANY_RE.search(text).group(1)) if MANY_RE.search(text) else MANY_N
    cap = float(CAP_RE.search(text).group(1)) if CAP_RE.search(text) else MAX_SCALE_MANY
    max_rows = int(ROWS_RE.search(text).group(1)) if ROWS_RE.search(text) else MAX_ROWS
    return {"step": step, "size": size, "cols": cols, "top_y": top_y,
            "many_n": many_n, "cap": cap, "max_rows": max_rows}


def lua_wall(n, pct=100, step=DEF_STEP, size=DEF_SIZE, cols=DEF_COLS,
             top_y=DEF_TOP_Y, many_n=MANY_N, cap=MAX_SCALE_MANY, max_rows=MAX_ROWS):
    """The wall exactly as perkRowLayout(n, pct) draws it.

    Returns {"size","step","cols","shown","more","boxes","more_box","rows",
    "top","bottom","scale"} where boxes are (x0, y0, x1, y1) in 1920x1080,
    in draw order, and more_box is the "+N more" tile (None when more == 0).
    Ports the Lua line by line: floor(size*sc+0.5) rounding, maxW never wider
    than the 100% row, rows grow upward from top_y, each row centred.
    """
    n = int(n or 0)
    sc = (float(pct) if pct is not None else 100.0) / 100.0
    many = n > many_n
    if many and sc > cap:
        sc = cap
    max_w = cols * step
    bottom = top_y + size
    s2 = max(8, int(math.floor(size * sc + 0.5)))
    st2 = max(s2 + 1, int(math.floor(step * sc + 0.5)))
    c2 = max(1, int(math.floor(max_w / st2)))
    lift = max(0, s2 - size)
    shown, more = n, 0
    nn = n
    if many and n > c2 * max_rows:
        shown = c2 * max_rows - 1
        more = n - shown
        nn = c2 * max_rows
    boxes = []
    for i in range(1, nn + 1):
        col = (i - 1) % c2
        row = (i - 1) // c2
        row_count = min(c2, nn - row * c2)
        ix = int(math.floor((1920 - row_count * st2) / 2)) + col * st2
        iy = top_y - row * st2 - lift
        boxes.append((ix, iy, ix + s2, iy + s2))
    rows = (len(boxes) + c2 - 1) // c2 if boxes else 0
    return {"size": s2, "step": st2, "cols": c2, "shown": shown, "more": more,
            "boxes": boxes, "more_box": boxes[shown] if more else None,
            "rows": rows, "top": min((b[1] for b in boxes), default=top_y),
            "bottom": bottom, "scale": sc}


def old_tool_wall(n, pct=100, step=DEF_STEP, size=DEF_SIZE, cols=DEF_COLS, top_y=DEF_TOP_Y):
    """The PRE-PATCH hud_maker.pyw maths (perk_layout + perk_boxes, L348-372
    at 700d62e), kept only so the checker and the tests can show the
    before/after. Do not use for new code: no many-cap, no 3-row stop, no
    "+N more" tile, rows climb the screen without limit."""
    n = int(n or 0)
    sc = (float(pct) if pct is not None else 100.0) / 100.0
    s2 = max(8, int(math.floor(size * sc + 0.5)))
    st2 = max(s2 + 1, int(math.floor(step * sc + 0.5)))
    c2 = max(1, (cols * step) // st2)
    lift = max(0, s2 - size)
    boxes = []
    for i in range(n):
        col, row = i % c2, i // c2
        cnt = min(c2, n - row * c2)
        ix = (1920 - cnt * st2) // 2 + col * st2
        iy = top_y - row * st2 - lift
        boxes.append((ix, iy, ix + s2, iy + s2))
    rows = (len(boxes) + c2 - 1) // c2 if boxes else 0
    return {"size": s2, "step": st2, "cols": c2, "shown": n, "more": 0,
            "boxes": boxes, "more_box": None,
            "rows": rows, "top": min((b[1] for b in boxes), default=top_y),
            "bottom": top_y + s2, "scale": sc}


def check_wall(wall, n=None):
    """[(level, code, text)] for one built wall. Checks only what the wall
    itself guarantees: inside the canvas, at most MAX_ROWS rows, and a
    "+N more" tile exists exactly when icons were hidden. It does NOT check
    overlap with BO7's own HUD: the wall lives in the menu overlay, and
    whether the menu covers BO7's points/ammo bar in game is an in-game
    question for main-pc Claude, not something this checker can settle."""
    out = []
    w, h = canvas = CANVAS
    for b in wall["boxes"]:
        if b[0] < 0 or b[1] < 0 or b[2] > w or b[3] > h:
            out.append(("ERROR", "off_screen",
                        "wall box %s leaves the %dx%d canvas" % (b, w, h)))
            break
    if wall["rows"] > MAX_ROWS:
        out.append(("ERROR", "too_many_rows",
                    "%d rows (the wall stops at %d)" % (wall["rows"], MAX_ROWS)))
    if wall["more"] and wall["more_box"] is None:
        out.append(("ERROR", "more_tile_missing",
                    "%d perks hidden but no '+N more' tile box" % wall["more"]))
    if wall["more"]:
        if len(wall["boxes"]) != wall["shown"] + 1:
            out.append(("ERROR", "more_tile_slot",
                        "%d boxes for %d shown + the '+N more' tile" % (len(wall["boxes"]), wall["shown"])))
    elif len(wall["boxes"]) != wall["shown"]:
        out.append(("ERROR", "shown_mismatch",
                    "%d boxes for %d shown perks" % (len(wall["boxes"]), wall["shown"])))
    if n is not None and wall["shown"] + wall["more"] != n:
        out.append(("ERROR", "count_mismatch",
                    "shown %d + more %d != %d perks" % (wall["shown"], wall["more"], n)))
    return out


def live_perk_count(tools_dir):
    """Perk count from data/research/icons.json (counts.perk); None when the
    file is absent, so callers can say so instead of guessing."""
    try:
        with open(os.path.join(tools_dir, "data", "research", "icons.json"),
                  encoding="utf-8") as fh:
            return int(json.load(fh)["counts"]["perk"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def check(menu_lua_text, hud_json, perk_count):
    """Full report for the live wall. Returns a dict with the parsed Lua
    constants, one row per PERK ICON SIZE choice, and a verdict."""
    consts = parse_menu_lua(menu_lua_text)
    choices = (hud_json.get("perk_scale") or {}).get("choices") or [100]
    rows = []
    for pct in choices:
        new = lua_wall(perk_count, pct, **{k: consts[k] for k in
                                           ("step", "size", "cols", "top_y", "many_n", "cap", "max_rows")})
        old = old_tool_wall(perk_count, pct, consts["step"], consts["size"],
                            consts["cols"], consts["top_y"])
        probs = check_wall(new, perk_count)
        rows.append({"pct": pct, "wall": {k: new[k] for k in
                                          ("size", "step", "cols", "shown", "more", "rows", "top", "bottom")},
                     "old_tool": {"size": old["size"], "step": old["step"], "cols": old["cols"],
                                  "boxes": len(old["boxes"]), "rows": old["rows"], "top": old["top"]},
                     "diverges": (old["boxes"] != new["boxes"] or old["more"] != new["more"]),
                     "problems": probs})
    return {"constants": consts, "perks": perk_count, "scales": rows,
            "verdict": "OK" if all(not r["problems"] for r in rows) else "PROBLEMS"}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="perk wall checker (see module docstring)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--menu-lua", required=True)
    c.add_argument("--hud-json", required=True)
    c.add_argument("--perks", type=int, default=None)
    w = sub.add_parser("wall")
    w.add_argument("n", type=int, nargs="?", default=215)
    w.add_argument("pct", type=int, nargs="?", default=100)
    w.add_argument("--menu-lua", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "wall":
        consts = {"step": DEF_STEP, "size": DEF_SIZE, "cols": DEF_COLS, "top_y": DEF_TOP_Y,
                  "many_n": MANY_N, "cap": MAX_SCALE_MANY, "max_rows": MAX_ROWS}
        if a.menu_lua:
            consts = parse_menu_lua(open(a.menu_lua, encoding="utf-8").read())
        wall = lua_wall(a.n, a.pct, **consts)
        print("perks %d at %d%%: size %d step %d cols %d shown %d more %d rows %d top y %d bottom y %d"
              % (a.n, a.pct, wall["size"], wall["step"], wall["cols"], wall["shown"],
                 wall["more"], wall["rows"], wall["top"], wall["bottom"]))
        print("problems: %s" % (check_wall(wall, a.n) or "none"))
        return 0
    menu = open(a.menu_lua, encoding="utf-8").read()
    hud = json.load(open(a.hud_json, encoding="utf-8"))
    n = a.perks
    if n is None:
        # hud.json lives at <tools_src>/data/hud/hud.json; icons.json is at
        # <tools_src>/data/research/icons.json (three levels up from the file)
        tools_src = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(a.hud_json))))
        n = live_perk_count(tools_src)
    if n is None:
        print("cannot find the live perk count (icons.json counts.perk): pass --perks N")
        return 2
    rep = check(menu, hud, n)
    print("Lua constants: step %(step)d size %(size)d cols %(cols)d top_y %(top_y)d many>%(many_n)d cap %(cap)g rows %(max_rows)d"
          % rep["constants"])
    for r in rep["scales"]:
        wl, old = r["wall"], r["old_tool"]
        print("%3d%%: wall size %d step %d cols %d shown %d more %d rows %d y %d-%d | old tool: %d boxes %d rows top y %d | %s%s"
              % (r["pct"], wl["size"], wl["step"], wl["cols"], wl["shown"], wl["more"], wl["rows"],
                 wl["top"], wl["bottom"], old["boxes"], old["rows"], old["top"],
                 "DIVERGES" if r["diverges"] else "agrees",
                 (" | " + "; ".join(t for _l, _c, t in r["problems"])) if r["problems"] else ""))
    print("verdict: %s (%d perks)" % (rep["verdict"], n))
    return 0 if rep["verdict"] == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
