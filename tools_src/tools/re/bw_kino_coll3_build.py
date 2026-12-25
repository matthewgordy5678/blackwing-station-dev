r"""bw_kino_coll3_build.py (Claude 2, 12-06 23:3x, task OM-KINO-FLOOR-003): the full Kino floor as IN-PLACE replacements of Ashes' tiles.

Assumes probe6 (same name + slot, no collision_tiles_off) works live. UNPROVEN: nothing here has been loaded by BO7.
  py -3.12 -I tools\re\bw_kino_coll3_build.py <out folder> [--apron]

Kino's floors and walls (solid.json, every piece one Havok box, as tools/own_map_collision_tiles.py) at the hybrid's spot
(stage (46479,-549,148) - centre (67,209,88) = (46412,-758,60), read from the installed own-maps GSC) fall in Ashes cells 501 and 533 only.
Each cell's tile is written under Ashes' OWN name, slot and hashes (bo7_native_map.pack_tiles in_place=True). The host tile's whole
collision in that cell is then gone (ground, walls, props), not only under Kino.
--apron adds Ashes ground back as flat boxes: one 136 x 136 x 16 box (top = the navmesh height) per point of
data/nav_survey/zm_sat_firefly.json in the two cells (128-unit grid), skipped where a Kino floor box is within 128 units.
That is navmesh height only (walkable ground), not Ashes' real walls, props or bullet collision.
Checks: every tile reads back, pack_tiles' walk + container + SMZ admission, the slots against the col_map cell list (byte 9292),
Kino's 760 walk points stand on the written tiles (ray as own_map_collision_tiles), the ground height under the exit_out point (navmesh there is ~-130, 20 below it)."""
import argparse, hashlib, json, os, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import bo7_native_map as N, bo7_collision_boxes as B, own_map_collision_tiles as T, bo7_map_inspect as I

ROOT = os.path.dirname(os.path.dirname(HERE))
HOST = r"C:/BO7 Kronos/cod25/zm_sat_firefly.ff"
OODLE = r"C:/BO7 Kronos/cod25/oo2core_8_win64.dll"
SOLID = r"E:/zm_bo7_custom_ff/_own/zm_theater/solid.json"
AT = (46412.0, -758.0, 60.0)
SLOTS = {501: 11, 533: 20}
COLMAP_CELLS_AT = 9292                      # firefly col_map: u32 cell list in slot order (decoded 12-06 22:36)
NAV_SURVEY = "zm_sat_firefly"               # host map's nav survey name; overridden by bw_geometry_builder from a recipe
EXIT_OUT = (46412.0, -2658.0, -110.0)       # data/own_map_ground.json zm_theater exit_out
# 12-07 COLL-DOORGAP-010: Kino's door to Ashes (own_map_ground.json zm_theater door, BO3 units of our map): gap = the wall pieces the
# script build already leaves out; the tile build must leave them out too, or the bought door opens onto real wall.
DOOR_GAP = (-150.0, -1535.0, 150.0, -1425.0)  # x0 y0 x1 y1 (BO3)
STAIR_X = (-90.0, 90.0)                       # BO3 x span (the door ramp's half width 90)
STAIR_Y0 = -1420.0                            # BO3 y where Kino's floor at the door ends (measured on coll2b: floor top 148 world to y -1415)
STAIR_LANDING = 80.0                          # flat top landing at the door floor height before the first step
STAIR_RISE, STAIR_TREAD = 16.0, 28.0          # under the player step height (18)
STAIR_TOP_Z, STAIR_END_Z = 148.0, -126.0  # standalone Kino defaults only
STAIR_BOTTOM = -170.0                         # world z the step boxes reach down to (below the lowest navmesh there, -154)


def door_out(kino):
    """drop Kino's wall boxes in the door gap (as bo3_own_map_script.data does for the script pieces)"""
    gx0, gy0, gx1, gy1 = DOOR_GAP
    keep = [b for b in kino if not (b["part"] == "walls" and gx0 <= b["middle"][0] - AT[0] <= gx1 and gy0 <= b["middle"][1] - AT[1] <= gy1)]
    return keep, len(kino) - len(keep)


def stairs(top_z, end_z):
    """a landing at the door floor height, then steps down along -y to the host ground height end_z (world). Solid down to STAIR_BOTTOM."""
    out = []
    x0, x1 = STAIR_X[0] + AT[0], STAIR_X[1] + AT[0]
    y = STAIR_Y0 + AT[1]
    def box(ya, yb, top):
        out.append({"middle": ((x0 + x1) / 2, (ya + yb) / 2, (top + STAIR_BOTTOM) / 2), "size": (x1 - x0, abs(ya - yb), top - STAIR_BOTTOM),
                    "turn": (0.0, 0.0, 0.0), "part": "stairs"})
    box(y, y - STAIR_LANDING, top_z)
    y -= STAIR_LANDING
    z = top_z
    while z - STAIR_RISE > end_z:
        z -= STAIR_RISE
        box(y, y - STAIR_TREAD, z)
        y -= STAIR_TREAD
    box(y, y - 320.0, end_z)                  # bottom landing at the host ground height (320 long: the nav survey has a gap just past 160)
    return out


def apron(kino):
    nav = json.load(open(os.path.join(ROOT, "data", "nav_survey", NAV_SURVEY + ".json"), encoding="utf-8-sig"))
    floors = [b["middle"] for b in kino if b["part"] == "floors"]
    out = []
    for x, y, hits in nav["points"]:
        if not hits or B.tile_at(x, y) not in SLOTS:
            continue
        z = hits[0][2]
        if any(abs(fx - x) < 128 and abs(fy - y) < 128 for fx, fy, _fz in floors):
            continue
        out.append({"middle": (x, y, z - 8.0), "size": (136.0, 136.0, 16.0), "turn": (0.0, 0.0, 0.0), "part": "apron"})
    return out


def stands(tiles, x, y, z, tol=18.0):
    hs = [h for h in (B.hit(v, (x, y, z + 64), (x, y, z - 96)) for v in tiles) if h is not None]
    return bool(hs) and abs(z + 64 - min(hs)[0] * 160 - z) <= tol


def ground_under(tiles, x, y, z, drop=256.0):
    """height of the first box top below (x, y, z + 64), down to z - drop, or None"""
    hs = [h for h in (B.hit(v, (x, y, z + 64), (x, y, z - drop)) for v in tiles) if h is not None]
    return round(z + 64 - min(hs)[0] * (64 + drop), 1) if hs else None


def door_checks(tiles):
    """rays through the door gap (20/60/100 over the door floor) and the floor heights down the stairs (max rise between samples)"""
    door_z = STAIR_TOP_Z
    x = sum(STAIR_X) / 2 + AT[0]
    start_y = STAIR_Y0 + AT[1] + 40.0
    rays = {}
    for dz in (20, 60, 100):
        a, b = (x, start_y, door_z + dz), (x, DOOR_GAP[1] + AT[1] - 65.0, door_z + dz)
        rays[str(dz)] = "blocked" if any(B.hit(v, a, b) is not None for v in tiles) else "open"
    prof = []
    y = start_y
    while y > EXIT_OUT[1] - 120:
        prof.append((round(y), ground_under(tiles, x, y, door_z + 52.0, drop=door_z + 82.0 - STAIR_BOTTOM)))
        y -= 8.0
    zs = [z for _y, z in prof if z is not None]
    rises = [abs(p - q) for p, q in zip(zs, zs[1:])]     # either way: a drop walking out is a rise walking back in
    return {"gap_rays": rays, "stair_profile_samples": len(prof), "stair_profile_missing": sum(z is None for _y, z in prof),
            "stair_top": zs[0] if zs else None, "stair_bottom": zs[-1] if zs else None, "max_rise_between_8u_samples": max(rises) if rises else None,
            "exit_out_ground_below": ground_under(tiles, *EXIT_OUT)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--apron", action="store_true")
    ap.add_argument("--define-base", action="store_true", help="12-06 23:5x COLL-PROPPARTS-004: the first tile defines the 'base' string (stock form)")
    ap.add_argument("--door", action="store_true", help="12-07 COLL-DOORGAP-010: leave the door-gap walls out and add stairs from the door down to Ashes' ground")
    ap.add_argument("--own-names", metavar="LABEL", help="12-07: own tile names + collision_tiles_off (the coll2 route) instead of in place")
    ap.add_argument("--ground-patches", help="12-07 KINO-COLL2D: JSON of extra flat ground boxes (world coords) under the capsule-size holes HARVEST-PATH-010 found in coll2c")
    a = ap.parse_args()
    folder = os.path.abspath(a.out)
    if os.path.exists(folder):
        raise SystemExit("%s exists: refusing to overwrite" % folder)
    plan = json.load(open(SOLID, encoding="utf-8"))
    kino = T.boxes_of(plan, AT)
    gap_dropped, steps = 0, []
    if a.door:
        kino, gap_dropped = door_out(kino)
        steps = stairs(STAIR_TOP_Z, STAIR_END_Z)
    extra = apron(kino) if a.apron else []
    if steps:                                 # no apron box inside the stair footprint (it would poke through a low step)
        sx0, sx1 = STAIR_X[0] + AT[0] - 68, STAIR_X[1] + AT[0] + 68
        sy1 = STAIR_Y0 + AT[1] + 68
        sy0 = steps[-1]["middle"][1] + steps[-1]["size"][1] / 2   # apron stays around the bottom landing (both at Ashes' ground height)
        extra = [b for b in extra if not (sx0 <= b["middle"][0] <= sx1 and sy0 <= b["middle"][1] <= sy1)]
    extra = steps + extra
    if a.ground_patches:
        extra += [{"middle": p["middle"], "size": p["size"], "turn": p["turn"], "part": "groundpatch"} for p in json.load(open(a.ground_patches, encoding="utf-8"))["patches"]]
    like = B.decode(open(T.STOCK, "rb").read())
    by = {}
    for b in kino + extra:
        by.setdefault(B.tile_at(*b["middle"][:2]), []).append(b)
    if set(by) != set(SLOTS):
        raise SystemExit("boxes fall in cells %s, expected %s" % (sorted(by), sorted(SLOTS)))
    tiles = [B.encode(B.tile([{k: b[k] for k in ("middle", "size", "turn")} for b in by[c]], like, order=SLOTS[c])) for c in sorted(by)]
    # the slots against Ashes' col_map compound list (slot k = entry k-1)
    z = I.Zone(N.zone_parts(HOST, OODLE)[0])
    cm = z.of("col_map")[0]
    cells = struct.unpack_from("<25I", z.b, cm["offset"] + COLMAP_CELLS_AT)
    colmap_ok = {c: cells[s - 1] == c for c, s in SLOTS.items()}
    if not all(colmap_ok.values()):
        raise SystemExit("slot/col_map mismatch: %s" % colmap_ok)
    os.makedirs(folder)
    zone = "kmod_" + os.path.basename(folder)
    rep = N.pack_tiles(tiles, zone, a.own_names or "kino", "E:/zm_bo7_custom_ff/bw_mv_zombie/mod.ff", os.path.join(folder, "mod.ff"), OODLE,
                       orders=SLOTS, host_ff=HOST, in_place=not a.own_names,
                       define_base_string=a.define_base)
    nb = open(os.path.join(folder, "mod.ff"), "rb").read()
    back = I.Zone(N.W.raw_of(nb, N.W.parse(nb), OODLE))
    def plain(tb):                          # a defining first tile carries "base" after its header: decode without it
        return tb[:0x20] + struct.pack("<Q", N.BASE_KEY) + tb[0x28:0x80] + tb[0x85:] if tb[0x80:0x85] == b"base" + bytes(1) else tb
    written = [B.decode(plain(back.b[t["offset"]:t["offset"] + t["size"]])) for t in back.assets]
    pts = plan["points"]
    good = sum(stands(written, x + AT[0], y + AT[1], z + AT[2]) for x, y, z in pts)
    rep.update({"task": "OM-KINO-FLOOR-003", "made": time.strftime("%Y-%m-%d %H:%M:%S"), "solid": SOLID, "at": AT,
                "kino_boxes": len(kino), "apron_boxes": sum(b["part"] == "apron" for b in extra), "stair_boxes": len(steps),
                "door_gap_walls_dropped": gap_dropped, "ground_patch_boxes": sum(b["part"] == "groundpatch" for b in extra),
                "boxes_per_cell": {str(c): {"kino": sum(b["part"] not in ("apron", "stairs") for b in by[c]), "apron": sum(b["part"] == "apron" for b in by[c]),
                                            "stairs": sum(b["part"] == "stairs" for b in by[c]), "of_kino_groundpatch": sum(b["part"] == "groundpatch" for b in by[c])} for c in sorted(by)},
                "colmap_cell_list_check": {str(c): "slot %d = col_map entry %d = cell %d" % (s, s - 1, cells[s - 1]) for c, s in SLOTS.items()},
                "kino_walk_points_standing": "%d of %d" % (good, len(pts)),
                "exit_out_ground_below": ground_under(written, *EXIT_OUT),
                "lost": "Ashes' own collision in cells 501 and 533 (x 40960..49152, y -8192..8192) is REPLACED, see claude2_kino_coll3_cells_lost.json",
                "status": "OFFLINE ONLY: not loaded by BO7; " + ("own names + collision_tiles_off (the probe3b route)" if a.own_names else "in place, assumes probe6 works")})
    if a.door:
        rep["door"] = door_checks(written)
    n_apron = sum(b["part"] == "apron" for b in extra)
    n_patch = sum(b["part"] == "groundpatch" for b in extra)
    route = ("under OWN tile names in slots 11/20 with collision_tiles_off for Ashes' tiles 1711024bfaa90e11 and 35f4ae9dd6661180 (the probe3b route). "
             "Run ONLY after probe3b passes." if a.own_names else
             "as IN-PLACE replacements of Ashes' tiles for cells 501 (1711024bfaa90e11, slot 11) and 533 (35f4ae9dd6661180, slot 20), no collision_tiles_off. "
             "Run ONLY after probe6 passes.")
    desc = ("KINO FLOOR (Claude 2): Kino's %d floor/wall boxes%s%s%s %s Ashes' own collision in x 40960..49152, y -8192..8192 is replaced.%s"
            % (len(kino), " + %d stair boxes from the door down to Ashes' ground (door gap walls left out)" % len(steps) if steps else "",
               " + %d Ashes-ground apron boxes (navmesh heights only)" % n_apron if n_apron else "",
               " + %d flat ground patches under walk-link holes (KINO-COLL2D)" % n_patch if n_patch else "", route,
               " The first tile DEFINES the 'base' string (stock form)." if a.define_base else ""))
    json.dump({"name": "Blackwing Kino floor " + os.path.basename(folder).replace("bw_own_theater_", ""), "author": "Blackwing (Claude 2)", "version": "1", "type": "script",
               "requires": ["stock_mod_zones"], "zone_load": "per_map", "zone_maps": ["zm_sat_firefly"],
               # 12-07 fix (Claude 4's pre-live gate): the own-names route needs SMZ to switch Ashes' tiles off; the in-place one must not
               "collision_tiles_off": rep["collision_tiles_off"], "description": desc},
              open(os.path.join(folder, "mod.json"), "w"), indent=4)
    json.dump(rep, open(os.path.join(folder, "build_report.json"), "w"), indent=1)
    print(json.dumps({k: rep[k] for k in ("out", "bytes", "sha256", "boxes_per_cell", "colmap_cell_list_check", "kino_walk_points_standing",
                                          "exit_out_ground_below", "base_string", "collision_tiles_off", "smz_admission", "door_gap_walls_dropped", "door") if k in rep}, indent=1))


if __name__ == "__main__":
    main()
