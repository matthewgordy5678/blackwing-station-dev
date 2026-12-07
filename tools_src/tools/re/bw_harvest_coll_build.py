r"""bw_harvest_coll_build.py (Claude 2, 2026-12-07, task HARVEST-COLL-014): the own (BO3-model) Harvest Feast floor as collision
tiles over Ashes, the coll2c route (own tile names + collision_tiles_off, the first tile defines 'base'). OFFLINE ONLY, UNPROVEN:
use it only after probe3b passes and Kino's coll2c B-PASS.
  py -3.12 -I tools\re\bw_harvest_coll_build.py <out folder> [--stage X Y Z] [--no-apron]

Where Harvest stands (installed own-maps GSC bw_m1_set, 12-04): stage bw_kib_o (14159,-5989,4500), centre bw_m_c (1014,116,-2).
Its boxes span x 6432 and fall in Ashes cells 497 (slot 7), 498 (slot 8) and 465. Cell 465 has NO Ashes tile, and 43 of Harvest's
walk points are there, so dropping those 63 boxes would leave real holes. This build therefore MOVES THE STAGE (default
(13059,-5389,4500): -1100 x, +600 y), which puts every box inside cell 497 alone (margins >= 109). Then only one Ashes cell is replaced.
The own-maps GSC must place Harvest at the SAME stage (data/research/harvest_stage_move.patch: a per-map "stage" row the generator reads).
Doors: Harvest has no door to Ashes (it floats 4400+ high, no ground row); its 7 inner doorways are open in solid.json (rays 20/60/100),
so nothing is cut out. Apron: Ashes ground in the replaced cell comes back as navmesh-height boxes (as Kino), with no Harvest exclusion
(Harvest is 3600+ above Ashes' ground there)."""
import argparse, json, os, re, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import bo7_native_map as N, bo7_collision_boxes as B, own_map_collision_tiles as T, bo7_map_inspect as I
import bw_kino_coll3_build as K

ROOT = os.path.dirname(os.path.dirname(HERE))
HOST = K.HOST
OODLE = K.OODLE
SOLID = r"E:/zm_bo7_custom_ff/_own/zm_harvest_feast/solid.json"
GSC = r"C:/BO7 Kronos/cod25/kronos/mods/blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc"
OLD_STAGE = (14159.0, -5989.0, 4500.0)
STAGE = (13059.0, -5389.0, 4500.0)
CENTRE = (1014.0, 116.0, -2.0)                # bw_m1_set level.bw_m_c
HOST_SLOTS = {497: 7, 498: 8}                 # Ashes col_map list at byte 9292 (slot k = entry k-1); 465 has no Ashes tile
CELL = 8192.0


def cell_box(c):
    col, row = c % 32, c // 32
    return col * CELL - 131072, row * CELL - 131072, (col + 1) * CELL - 131072, (row + 1) * CELL - 131072


def doors(stage):
    """Harvest's inner doors from the installed GSC (bw_m1_*): (name, plane, world origin, width)"""
    def num(s):
        s = s.strip()
        if s == "level.bw_kia_z":
            return 0.0
        m = re.fullmatch(r"level\.bw_kia_z - ([\d.]+)", s)
        return -float(m.group(1)) if m else float(s)
    t = open(GSC, encoding="utf-8", errors="replace").read()
    out = []
    for f in re.finditer(r"\nbw_m1_\w+\(\)\n\{(.*?)\n\}", t, re.S):
        for m in re.finditer(r'bw_kib_door\("([^"]+)", ([^,]+), ([^,]+), ([^,]+), ([^,]+), ([^,]+), (\d+), "', f.group(1)):
            out.append((m.group(1), int(num(m.group(3))), (stage[0] + num(m.group(4)), stage[1] + num(m.group(5)), stage[2] + num(m.group(6))),
                        float(m.group(7))))
    return out


def door_rays(tiles, stage):
    res = {}
    for name, pl, o, w in doors(stage):
        row = []
        for dz in (20, 60, 100):
            n = 0
            for f in (-0.25, 0.0, 0.25):
                if pl:
                    a, b = (o[0] + f * w, o[1] - 60, o[2] + dz), (o[0] + f * w, o[1] + 60, o[2] + dz)
                else:
                    a, b = (o[0] - 60, o[1] + f * w, o[2] + dz), (o[0] + 60, o[1] + f * w, o[2] + dz)
                n += any(B.hit(v, a, b) is not None for v in tiles)
            row.append(n)
        res[name] = {"plane": pl, "width": w, "blocked_of_3_at_20_60_100": row}
    return res


def apron(cells, harvest):
    nav = json.load(open(os.path.join(ROOT, "data", "nav_survey", "zm_sat_firefly.json"), encoding="utf-8-sig"))
    floors = [b["middle"] for b in harvest if b["part"] == "floors"]
    out = []
    for x, y, hits in nav["points"]:
        if not hits or B.tile_at(x, y) not in cells:
            continue
        z = hits[0][2]
        if any(abs(fx - x) < 128 and abs(fy - y) < 128 and abs(fz - z) < 300 for fx, fy, fz in floors):
            continue
        out.append((x, y, z))
    # merge neighbours along x (128 grid) into strips while the ground stays within 4 units: one tile with ~3600 single squares is
    # bigger than anything tried; strips keep the same ground (top = the run's highest point) with far fewer bodies
    rows, strips = {}, []
    for x, y, z in sorted(out):
        rows.setdefault(y, []).append((x, z))
    for y, run in rows.items():
        cur = [run[0]]
        for x, z in run[1:]:
            zs = [q for _p, q in cur] + [z]
            if x - cur[-1][0] <= 128.5 and max(zs) - min(zs) <= 4.0:
                cur.append((x, z))
                continue
            strips.append((y, cur))
            cur = [(x, z)]
        strips.append((y, cur))
    res = []
    for y, cur in strips:
        x0, x1, top = cur[0][0] - 68.0, cur[-1][0] + 68.0, max(z for _x, z in cur)
        res.append({"middle": ((x0 + x1) / 2, y, top - 8.0), "size": (x1 - x0, 136.0, 16.0), "turn": (0.0, 0.0, 0.0), "part": "apron",
                    "points": len(cur)})
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--stage", nargs=3, type=float, default=STAGE, help="Harvest's stage (bw_kib_o) the own-maps GSC will use")
    ap.add_argument("--no-apron", action="store_true")
    ap.add_argument("--ground-slabs", help="HARVEST-PATH-010: JSON of extra flat ground boxes (world coords) closing the gaps between the floor plates")
    a = ap.parse_args()
    folder = os.path.abspath(a.out)
    if os.path.exists(folder):
        raise SystemExit("%s exists: refusing to overwrite" % folder)
    stage = tuple(a.stage)
    at = tuple(s - c for s, c in zip(stage, CENTRE))
    plan = json.load(open(SOLID, encoding="utf-8"))
    harvest = T.boxes_of(plan, at)
    cells = sorted({B.tile_at(*b["middle"][:2]) for b in harvest})
    if not set(cells) <= set(HOST_SLOTS):
        raise SystemExit("boxes fall in cells %s; only %s have an Ashes tile (move the stage)" % (cells, sorted(HOST_SLOTS)))
    slots = {c: HOST_SLOTS[c] for c in cells}
    # every box must lie wholly inside its cell (the tile is the cell)
    over = 0
    for b in harvest:
        x0, y0, x1, y1 = cell_box(B.tile_at(*b["middle"][:2]))
        r = max(b["size"][:2]) / 2
        over += not (x0 <= b["middle"][0] - r and b["middle"][0] + r <= x1 and y0 <= b["middle"][1] - r and b["middle"][1] + r <= y1)
    if over:
        raise SystemExit("%d boxes cross a cell edge" % over)
    extra = [] if a.no_apron else apron(cells, harvest)
    if a.ground_slabs:
        extra += [dict(s, part="groundslab") for s in json.load(open(a.ground_slabs, encoding="utf-8"))["slabs"]]
    like = B.decode(open(T.STOCK, "rb").read())
    by = {}
    for b in harvest + extra:
        by.setdefault(B.tile_at(*b["middle"][:2]), []).append(b)
    tiles = [B.encode(B.tile([{k: b[k] for k in ("middle", "size", "turn")} for b in by[c]], like, order=slots[c])) for c in sorted(by)]
    z = I.Zone(N.zone_parts(HOST, OODLE)[0])
    cm = z.of("col_map")[0]
    lst = struct.unpack_from("<25I", z.b, cm["offset"] + K.COLMAP_CELLS_AT)
    colmap_ok = {c: lst[s - 1] == c for c, s in slots.items()}
    if not all(colmap_ok.values()):
        raise SystemExit("slot/col_map mismatch: %s" % colmap_ok)
    os.makedirs(folder)
    zone = "kmod_" + os.path.basename(folder)
    rep = N.pack_tiles(tiles, zone, "harvest", "E:/zm_bo7_custom_ff/bw_mv_zombie/mod.ff", os.path.join(folder, "mod.ff"), OODLE,
                       orders=slots, host_ff=HOST, in_place=False, define_base_string=True)
    nb = open(os.path.join(folder, "mod.ff"), "rb").read()
    back = I.Zone(N.W.raw_of(nb, N.W.parse(nb), OODLE))

    def plain(tb):
        return tb[:0x20] + struct.pack("<Q", N.BASE_KEY) + tb[0x28:0x80] + tb[0x85:] if tb[0x80:0x85] == b"base" + bytes(1) else tb
    written = [B.decode(plain(back.b[t["offset"]:t["offset"] + t["size"]])) for t in back.assets]
    pts = plan["points"]
    stand = [K.stands(written, x + at[0], y + at[1], zz + at[2]) for x, y, zz in pts]
    # 8 walk points for a walk-helper variant: spread over the map (farthest-point picks among standing points), floor top from the tiles
    good = [(x + at[0], y + at[1], zz + at[2], (x, y, zz)) for (x, y, zz), s in zip(pts, stand) if s]
    pick = [max(good, key=lambda p: p[2])]
    while len(pick) < 8:
        pick.append(max(good, key=lambda p: min((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + 4 * (p[2] - q[2]) ** 2 for q in pick)))
    walk = [{"world": [p[0], p[1]], "floor_top": K.ground_under(written, p[0], p[1], p[2]), "cell": B.tile_at(p[0], p[1]),
             "bo3": [int(v) for v in p[3]]} for p in pick]
    json.dump(walk, open(os.path.join(folder, "walk_points.json"), "w"), indent=1)
    lost = ", ".join("%d (x %d..%d, y %d..%d)" % ((c,) + tuple(int(v) for v in (cell_box(c)[0], cell_box(c)[2], cell_box(c)[1], cell_box(c)[3])))
                     for c in cells)
    rep.update({"task": "HARVEST-COLL-014", "made": time.strftime("%Y-%m-%d %H:%M:%S"), "solid": SOLID, "stage": stage,
                "old_stage": OLD_STAGE, "centre": CENTRE, "at": at, "harvest_boxes": len(harvest),
                "apron_boxes": sum(b["part"] == "apron" for b in extra), "apron_nav_points": sum(b.get("points", 1) for b in extra if b["part"] == "apron"),
                "ground_slab_boxes": sum(b["part"] == "groundslab" for b in extra),
                "boxes_per_cell": {str(c): {"harvest": sum(b["part"] != "apron" for b in by[c]), "apron": sum(b["part"] == "apron" for b in by[c]),
                                       "of_harvest_groundslab": sum(b["part"] == "groundslab" for b in by[c])}
                                   for c in sorted(by)},
                "colmap_cell_list_check": {str(c): "slot %d = col_map entry %d = cell %d" % (s, s - 1, lst[s - 1]) for c, s in slots.items()},
                "walk_points_standing": "%d of %d" % (sum(stand), len(pts)),
                "inner_door_rays": door_rays(written, stage),
                "walk_points_8": walk,
                "lost": "Ashes' own collision in cell " + lost + " is switched off (collision_tiles_off) while this package is on; "
                        "only navmesh-height apron ground comes back. Arm it ONLY for Harvest sessions.",
                "status": "OFFLINE ONLY: not loaded by BO7; own names + collision_tiles_off (the probe3b/coll2c route). Needs the own-maps GSC "
                          "regenerated with stage %s (harvest_stage_move.patch)" % (stage,)})
    desc = ("HARVEST FLOOR (Claude 2, HARVEST-COLL-014): Harvest Feast's %d floor/wall boxes + %d Ashes-ground apron boxes (navmesh heights)%s "
            "under OWN tile names in slot(s) %s with collision_tiles_off for Ashes' tile(s) in cell(s) %s; the first tile defines 'base'. "
            "Needs the own-maps script with Harvest's stage at %s (moved from %s). Run ONLY after probe3b passes and Kino coll2c works. "
            "TEST ONLY: switch off after the session (Ashes' own walls in that cell are gone while it is on)."
            % (len(harvest), rep["apron_boxes"],
               " + %d flat ground slabs between the floor plates (HARVEST-PATH-010)" % rep["ground_slab_boxes"] if rep["ground_slab_boxes"] else "", "/".join(str(s) for s in slots.values()), "/".join(str(c) for c in cells),
               tuple(int(v) for v in stage), tuple(int(v) for v in OLD_STAGE)))
    json.dump({"name": "Blackwing Harvest floor " + os.path.basename(folder).replace("bw_own_", ""), "author": "Blackwing (Claude 2)", "version": "1",
               "type": "script", "requires": ["stock_mod_zones"], "zone_load": "per_map", "zone_maps": ["zm_sat_firefly"],
               "collision_tiles_off": rep["collision_tiles_off"], "description": desc},
              open(os.path.join(folder, "mod.json"), "w"), indent=4)
    json.dump(rep, open(os.path.join(folder, "build_report.json"), "w"), indent=1)
    print(json.dumps({k: rep[k] for k in ("out", "bytes", "sha256", "boxes_per_cell", "colmap_cell_list_check", "walk_points_standing",
                                          "base_string", "collision_tiles_off", "smz_admission", "inner_door_rays") if k in rep}, indent=1))


if __name__ == "__main__":
    main()
