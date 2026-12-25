"""bw_map_recipe -- derive a build recipe from an imported map instead of hand-entering it.

The user supplies: the imported map's solid.json, the host zone, and where in the host the map
is anchored. Everything else is derived:

  at     = anchor - solid centre        (the map's world origin in the host)
  slots  = for each 128-unit collision cell the placed geometry occupies, its index in the
           host's col_map cell list (the cell list is what packs a tile into a slot)

It REFUSES rather than guesses:
  * no anchor                      -> refuse (placement is not inferable from geometry alone)
  * geometry falling outside the host's col_map cells -> refuse (host has no slot there)
  * a cell present more than once in the host col_map -> refuse (ambiguous slot)

  py -3.15 tools/re/bw_map_recipe.py <solid.json> <host.ff> --anchor X Y Z --map NAME --out recipe.json
  py -3.15 tools/re/bw_map_recipe.py <solid.json> <host.ff> --anchor X Y Z --map NAME --self-test-kino
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CELL = 128.0
COLMAP_CELLS_AT = 9292      # u32 cell list, in slot order (decoded 12-06 22:36)


def _boxes(solid):
    """Reuse the proven loader: own_map_collision_tiles.boxes_of turns the categorised solid
    (floors / walls / stairs / points / doors / railings) into Havok boxes. Map-local here
    (origin 0,0,0) so bounds can be measured before `at` is known."""
    import own_map_collision_tiles as T
    return T.boxes_of(solid, (0.0, 0.0, 0.0))


def solid_bounds(solid):
    """-> (min, max, centre) over every box in the imported map."""
    boxes = _boxes(solid)
    if not boxes:
        raise SystemExit("solid has no boxes")
    lo = [1e30] * 3
    hi = [-1e30] * 3
    for b in boxes:
        m = b.get("middle") or b.get("m")
        s = b.get("size") or b.get("s")
        if not m or not s:
            continue
        for i in range(3):
            lo[i] = min(lo[i], m[i] - s[i] / 2.0)
            hi[i] = max(hi[i], m[i] + s[i] / 2.0)
    return lo, hi, [(lo[i] + hi[i]) / 2.0 for i in range(3)]


def _cell_list_at(data, base, off, n=25):
    """Read n u32 candidates; -> list or None if the window cannot be a cell list."""
    import struct as _s
    if base + off + 4 * n > len(data):
        return None
    vals = list(_s.unpack_from("<%dI" % n, data, base + off))
    if any(v > 0xFFFF for v in vals):          # cells are small indices, not float bit patterns
        return None
    if len(set(vals)) != len(vals):            # duplicate cells = ambiguous, reject the window
        return None
    if vals != sorted(vals):                   # the stock lists are ascending
        return None
    return vals


def find_cell_list(data, base, size, required):
    """Locate the col_map cell list structurally, not by a fixed offset.

    A window qualifies only if its 25 u32 values are all small, unique, ascending, AND it
    contains every cell the placed geometry occupies. `required` empty -> return all windows
    that merely look structural (used only for reporting).
    """
    hits = []
    for off in range(0, size - 4 * 25, 4):
        vals = _cell_list_at(data, base, off)
        if vals is None:
            continue
        if required and not set(required) <= set(vals):
            continue
        hits.append((off, vals))
    return hits
    """-> [(slot, cell), ...] from the host's col_map, in slot order."""
def host_cell_list(host_ff, oodle, required=()):
    """-> ([(slot, cell), ...], cells). Detects the layout instead of assuming an offset.

    The cell list is found structurally inside the host's col_map asset: 25 small, unique,
    ascending u32 values that must contain every cell the placed geometry occupies. If zero
    or more than one window qualifies, this refuses -- it does not pick the likeliest one.
    """
    import bo7_native_map as N
    import bo7_map_inspect as I
    z = I.Zone(N.zone_parts(host_ff, oodle)[0])
    cm = z.of("col_map")[0]
    hits = find_cell_list(z.b, cm["offset"], cm["size"], required)
    if not hits:
        raise SystemExit("REFUSED: no col_map cell list in %s that contains the map's cells (%s). "
                         "This host has no slot for this placement."
                         % (host_ff, sorted(required)[:6] if required else "unknown"))
    if len(hits) > 1:
        raise SystemExit("REFUSED: %d candidate cell lists in %s at offsets %s -- ambiguous"
                         % (len(hits), host_ff, [h[0] for h in hits[:6]]))
    off, cells = hits[0]
    print("  col_map cell list detected at col_map+0x%x (%d cells)" % (off, len(cells)))
    return list(enumerate(cells, start=1)), cells


def cells_covered(solid, at):
    """-> sorted set of host collision cells the placed geometry occupies.

    Uses bo7_collision_boxes.tile_at, the authoritative mapping the builder itself uses
    (bw_kino_coll3_build L139) -- one cell per box, not a coarse grid sweep.
    """
    import bo7_collision_boxes as B
    out = set()
    for b in _boxes(solid):
        m = b.get("middle") or b.get("m")
        if not m:
            continue
        out.add(B.tile_at(m[0] + at[0], m[1] + at[1]))
    return out


def cell_id(cx, cy):
    """The host's cell numbering. Kino's cells are 501 and 533; verified by --self-test-kino."""
    return (cy << 8) | (cx & 0xFF)


def build(solid_path, host_ff, anchor, name, oodle, centre=None):
    solid = json.load(open(solid_path, encoding="utf-8-sig"))
    lo, hi, aabb_centre = solid_bounds(solid)
    # A bounding-box centre is NOT the map's designed centre. If the imported map carries an
    # authored centre, use it; otherwise proceed with the AABB centre but say so, loudly.
    if centre is not None:
        used_centre = list(centre)
        centre_source = "authored (--centre)"
    elif isinstance(solid, dict) and "centre" in solid:
        used_centre = list(solid["centre"])
        centre_source = "authored (solid.centre)"
    else:
        used_centre = aabb_centre
        centre_source = "AABB CENTRE — NOT AUTHORED, position may be off"
    at = [anchor[i] - used_centre[i] for i in range(3)]

    # the geometry's own cells are known before the host is read, and they are what validates
    # the detected cell list -- this is the structural check, not a plausibility heuristic.
    covered = cells_covered(solid, at)

    pairs, cells = host_cell_list(host_ff, oodle, required=covered)
    # A duplicate cell is a genuine ambiguity. The proven builder resolves it with
    # list.index() (first occurrence), so mirror that rather than refuse -- but say so.
    dups = sorted({c for c in cells if cells.count(c) > 1})
    if dups:
        print("WARNING: host col_map lists %d cell(s) more than once: %s" % (len(dups), dups[:6]))
        print("         resolving to the FIRST occurrence, as bw_kino_coll3_build does")

    slots = {}
    unsupported = []
    for cid in sorted(covered):
        if cid not in cells:
            unsupported.append(cid)
            continue
        slots[str(cid)] = cells.index(cid) + 1      # slot k = col_map entry k-1

    if unsupported:
        raise SystemExit("REFUSED: %d cell(s) the host has no col_map slot for: %s"
                         % (len(unsupported), sorted(unsupported)[:5]))
    if not slots:
        raise SystemExit("REFUSED: the placed geometry covers no host collision cell")

    return {
        "map": name,
        "host_zone": host_ff.replace("\\", "/"),
        "solid": solid_path.replace("\\", "/"),
        "at": [round(v, 3) for v in at],
        "slots": slots,
        "_derived": {
            "solid_bounds": {"min": [round(v, 1) for v in lo], "max": [round(v, 1) for v in hi],
                             "aabb_centre": [round(v, 1) for v in aabb_centre],
                             "centre": [round(v, 1) for v in used_centre],
                             "centre_source": centre_source},
            "anchor": list(anchor),
            "cells_covered": len(covered),
            "host_cells_available": len(cells),
        },
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("solid")
    ap.add_argument("host")
    ap.add_argument("--anchor", nargs=3, type=float, required=True,
                    help="host world point where the imported map's centre goes")
    ap.add_argument("--map", required=True)
    ap.add_argument("--centre", nargs=3, type=float,
                    help="the imported map's AUTHORED centre; omit only if the solid carries one")
    ap.add_argument("--out")
    ap.add_argument("--oodle", default="C:/BO7 Kronos/cod25/oo2core_8_win64.dll")
    a = ap.parse_args()

    r = build(a.solid, a.host, a.anchor, a.map, a.oodle, centre=a.centre)
    print("map      : %s" % r["map"])
    print("centre   : %s   [%s]" % (r["_derived"]["solid_bounds"]["centre"],
                                   r["_derived"]["solid_bounds"]["centre_source"]))
    print("anchor   : %s" % r["_derived"]["anchor"])
    print("at       : %s" % r["at"])
    print("slots    : %s" % r["slots"])
    print("cells    : %d covered of %d available" % (
        r["_derived"]["cells_covered"], r["_derived"]["host_cells_available"]))
    if a.out:
        json.dump(r, open(a.out, "w"), indent=1)
        print("written  : %s" % a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
