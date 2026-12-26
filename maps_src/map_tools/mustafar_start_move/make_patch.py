"""make_patch.py - regenerate mustafar_start_move.patch from a fresh fetch.

Usage (on the PC, from the repo root, or anywhere with the repo tools):
    py -3.12 make_patch.py [path/to/map_import.py]   # default: tools_src/tools/map_import.py
    # writes mustafar_start_move.patch next to this script

The patch inserts one block into map_import.py clear_start() (L5126):
a hand-set import.start_offset that still validates (in a room, 24+ clear
of every tile footprint -- the same bar clear_start already uses) is kept
instead of being recomputed. build_pack L5168 overwrites start_offset
with list(clear_start(proj)) on every build, so without this patch a
rebuild silently undoes the Mustafar start move.
"""

import difflib
import os
import sys

OLD = (
    "    def ok(x, y):\n"
    "        return all(abs(x - q[0]) > q[2] + 24 or abs(y - q[1]) > q[3] + 24 for q in near_r)\n"
    "    if ok(a3[0], a3[1]) and ok(a3[0] + 40, a3[1]):\n"
)

NEW = (
    "    def ok(x, y):\n"
    "        return all(abs(x - q[0]) > q[2] + 24 or abs(y - q[1]) > q[3] + 24 for q in near_r)\n"
    "    # 12-01 mustafar_start_move: a hand-set start_offset (e.g. the most-open\n"
    "    # start spot) survives rebuilds. build_pack overwrites start_offset with\n"
    "    # clear_start() every time, so without this the move is silently undone.\n"
    "    # An explicit offset that still validates (in a room, 24+ clear of every\n"
    "    # tile, same bar as below) is kept; an unset / invalid one falls through\n"
    "    # to the old behaviour.\n"
    "    so = (proj.get(\"import\", {}) or {}).get(\"start_offset\")\n"
    "    if so:\n"
    "        sx, sy = a3[0] + so[0], a3[1] + so[1]\n"
    "        if M.room_at(proj[\"rooms\"], sx, sy) and ok(sx, sy) and ok(sx + 40, sy):\n"
    "            return (round(float(so[0]), 1), round(float(so[1]), 1))\n"
    "    if ok(a3[0], a3[1]) and ok(a3[0] + 40, a3[1]):\n"
)


def main(argv):
    src = argv[1] if len(argv) > 1 else os.path.join(
        "tools_src", "tools", "map_import.py")
    with open(src, "rb") as f:
        raw = f.read()
    crlf = raw.count(b"\r\n") > raw.count(b"\n") // 2
    eol = "\r\n" if crlf else "\n"
    text = raw.decode("utf-8")
    if NEW.split("\n")[3].strip() in text:
        print("patch already applied to %s" % src)
        return 1
    if OLD.replace("\n", eol) not in text:
        print("anchor not found in %s -- file has moved, re-read clear_start()" % src)
        return 1
    patched = text.replace(OLD.replace("\n", eol), NEW.replace("\n", eol), 1)
    old_lines = text.splitlines(keepends=True)
    new_lines = patched.splitlines(keepends=True)
    diff = difflib.unified_diff(
        old_lines, new_lines,
        fromfile="a/tools_src/tools/map_import.py",
        tofile="b/tools_src/tools/map_import.py")
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "mustafar_start_move.patch")
    with open(out, "w", encoding="utf-8", newline="") as f:
        f.writelines(diff)
    print("wrote %s (%s line endings)" % (out, "CRLF" if crlf else "LF"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
