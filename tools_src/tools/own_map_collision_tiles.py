r"""own_map_collision_tiles.py (Claude 1, 12-06): an own map's solid plan (solid.json) -> real BO7 collision tiles (box compounds).

  py -3.12 tools\own_map_collision_tiles.py E:\zm_bo7_custom_ff\_own\zm_theater\solid.json [--at X Y Z] [--out DIR]

Every floor and wall piece of the plan ('C' = 32 x 85 x 134 units, Quake pitch/yaw/roll, centre) becomes one Havok box in the
tile (bo7_collision_boxes.tile), the same box the hybrid route spawns as a script brush, but as world collision the game owns.
--at moves the map's (0, 0, 0) to that place of the BO7 world; without it the map is centred in one 8192-unit tile.
Then the check: every walk point of the plan is hit from above by a ray through the written, read-back tiles, the way the game
walks the tree (bo7_collision_boxes.hit). The report says how many points stand on a floor within --tol units.
OFFLINE ONLY. Nothing here has been loaded by BO7; the tiles reach the game only through Claude 2's repacker (native route)."""
import argparse, json, math, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo7_collision_boxes as B

STOCK = r'E:\zm_bo7_custom_ff\_newmap\tiles\zm_sat_ruby_12.bin'


def boxes_of(plan, at):
    size = {k: tuple(float(x) for x in v) for k, v in plan['tiles'].items()}
    out = []
    for part in ('floors', 'walls'):
        for r in plan.get(part, []):
            k, x, y, z, p, yw, rl = r[:7]
            out.append({'middle': (x + at[0], y + at[1], z + at[2]), 'size': size[k], 'turn': (yw, p, rl), 'part': part})
    return out


def centred(plan):
    xs = [r[1] for r in plan['floors'] + plan['walls']]
    ys = [r[2] for r in plan['floors'] + plan['walls']]
    w, d = max(xs) - min(xs), max(ys) - min(ys)
    if w > B.TILE - 400 or d > B.TILE - 400:
        raise SystemExit('the map is %d x %d units, more than one tile; give --at' % (w, d))
    # the middle of tile column/row 17 (x, y 4096): away from the world's centre lines, so the whole map is in one tile
    return (B.TILE / 2 - (max(xs) + min(xs)) / 2, B.TILE / 2 - (max(ys) + min(ys)) / 2, 0.0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('solid')
    ap.add_argument('--at', nargs=3, type=float)
    ap.add_argument('--out')
    ap.add_argument('--tol', type=float, default=18.0)
    ap.add_argument('--file-under', nargs='*', default=[], metavar='CELL:FREECELL',
                    help='file the tile of CELL under the registry slot FREECELL; boxes keep their world places (stock tiles store '
                         'bodies in world units). For a cell the host map already uses, so its own tile is not replaced. UNPROVEN live.')
    a = ap.parse_args()
    plan = json.load(open(a.solid, encoding='utf-8'))
    if plan.get('format') != 'blackwing_solid_map':
        raise SystemExit('not a blackwing_solid_map plan')
    at = tuple(a.at) if a.at else centred(plan)
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.solid)), 'collision_tiles')
    os.makedirs(out, exist_ok=True)
    stock = B.decode(open(STOCK, 'rb').read())
    boxes = boxes_of(plan, at)
    by = {}
    for b in boxes:
        by.setdefault(B.tile_at(*b['middle'][:2]), []).append(b)
    under = {int(a): int(b) for a, b in (x.split(':') for x in a.file_under)}
    tiles, files = {}, []
    for n, (t, bs) in enumerate(sorted(by.items())):
        v = B.tile([{k: b[k] for k in ('middle', 'size', 'turn')} for b in bs], stock, order=n)
        if t in under:
            v['tile'] = under[t]
            v['centre'] = [((under[t] % B.WIDE) - B.WIDE // 2 + .5) * B.TILE, (under[t] // B.WIDE - B.WIDE // 2 + .5) * B.TILE]
        raw = B.encode(v)
        back = B.decode(raw)
        if B.encode(back) != raw:
            raise SystemExit('tile %d does not read back the same' % t)
        tiles[t] = back
        f = os.path.join(out, 'tile_%03d.bin' % back['tile'])
        open(f, 'wb').write(raw)
        files.append({'tile': back['tile'], 'boxes_in_cell': t, 'file': f, 'boxes': len(bs), 'floors': sum(b['part'] == 'floors' for b in bs), 'bytes': len(raw)})

    # check: each walk point stands on a box top within tol (ray from 64 above to 96 below)
    good, bad, worst = 0, [], 0.0
    for px, py, pz in plan['points']:
        x, y, z = px + at[0], py + at[1], pz + at[2]
        # every tile: a box near a tile border belongs to the tile of its middle, and the game's physics sees all bodies
        hs = [h for h in (B.hit(v, (x, y, z + 64), (x, y, z - 96)) for v in tiles.values()) if h is not None]
        h = min(hs) if hs else None
        if h is None:
            bad.append([px, py, pz, 'no floor'])
            continue
        top = z + 64 - h[0] * 160
        if abs(top - z) <= a.tol:
            good += 1
            worst = max(worst, abs(top - z))
        else:
            bad.append([px, py, pz, round(top - z, 1)])
    rep = {'made': time.strftime('%Y-%m-%d %H:%M'), 'solid': a.solid, 'at': at, 'boxes': len(boxes), 'tiles': files,
           'walk_points': len(plan['points']), 'standing': good, 'not_standing': bad[:60], 'not_standing_count': len(bad),
           'worst_offset_of_standing': round(worst, 2), 'tol': a.tol, 'status': 'OFFLINE ONLY: not loaded by BO7'}
    json.dump(rep, open(os.path.join(out, 'report.json'), 'w', encoding='utf-8'), indent=1)
    for f in files:
        print('tile %3d (boxes in cell %3d): %4d boxes (%d floors), %d bytes' % (f['tile'], f['boxes_in_cell'], f['boxes'], f['floors'], f['bytes']))
    print('walk points standing on a box top within %g: %d of %d (worst %.1f); not: %d' % (a.tol, good, len(plan['points']), worst, len(bad)))
    print('report:', os.path.join(out, 'report.json'))


if __name__ == '__main__':
    main()
