"""Can a player fall through the finished floor file? Read-only.

The older test drops one ray on every walk point. A floor made of slabs can pass that and still have gaps between the slabs in which a
whole player disappears (Blackwing Station 12-22: all 848 points stood, and there were hundreds of such places). So here a player of 30
units stands on a 4-unit grid everywhere in every floor cell of the map's plan, and something must be under some part of him.

What it does not see: ways out of the map over or through its walls, and anything that happens while he moves or jumps."""
import collections
import json
import os

G, CELL, R = 4, 32, 14                        # grid, floor cell, half a player (a little less: no false alarm for a gap he just does not fit in)
DOWN, UP = 1000, 68                           # a lower floor of the map catches him; a block at his body means he can not be there at all


def cells_of(solid, recipe=None):
    """the middles of the floor cells of a map's plan, in the map's own units"""
    import bo3_solid_map as B
    lo = solid.get('guard_box') or (recipe or {}).get('box')
    if not lo or not solid.get('guard'):
        return []
    return [(lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * 8) for x, y, z in B.decode_guard(solid['guard'], lo[:3])]


def boxes(ff):
    """the boxes inside a finished file: middle, turn (columns = its own axes), half size, reach along the world axes"""
    import numpy as np
    import bw_coll_standings as S
    (codec, GV), why = S._import_codec()
    if codec is None:
        raise RuntimeError(why)
    out = []
    for _t, _i, b in S._blocks(GV.tiles_of(ff)):
        m = np.array(codec.matrix(b['rotation']), float)
        h = np.array(S._half_world(b, codec), float)
        c = np.array(b['place'], float) * codec.UNIT
        out.append((c, m, h, np.abs(m) @ h))
    return out


def falls(cells, bs, at=(0, 0, 0)):
    """-> {cell index: [(x, y) in map units]} of the places where nothing at all is under the player"""
    import numpy as np
    big = 256
    bins = collections.defaultdict(list)
    for k, (c, _m, _h, e) in enumerate(bs):
        for x in range(int((c[0] - e[0] - 32) // big), int((c[0] + e[0] + 32) // big) + 1):
            for y in range(int((c[1] - e[1] - 32) // big), int((c[1] + e[1] + 32) // big) + 1):
                bins[x, y].append(k)
    n = (CELL + 2 * 16) // G
    off = np.arange(n) * G + G / 2 - CELL / 2 - 16
    ox, oy = (q.reshape(-1) for q in np.meshgrid(off, off, indexing='ij'))
    r = R // G + 1
    disc = [(i, j) for i in range(-r, r + 1) for j in range(-r, r + 1) if (i * G) ** 2 + (j * G) ** 2 <= R * R]
    e0, e1 = 16 // G, (16 + CELL) // G
    out = {}
    for i, q in enumerate(cells):
        x, y, z = (q[k] + at[k] for k in range(3))
        near = [bs[k] for k in bins[int(x // big), int(y // big)]]
        near = [b for b in near if abs(b[0][0] - x) <= b[3][0] + 32 and abs(b[0][1] - y) <= b[3][1] + 32 and b[0][2] - b[3][2] <= z + UP and b[0][2] + b[3][2] >= z - DOWN]
        if any(np.allclose(b[1], np.round(b[1]), atol=1e-3) and abs(b[0][0] - x) <= b[3][0] - 16 and abs(b[0][1] - y) <= b[3][1] - 16 for b in near):
            continue                          # one straight box under the whole cell
        got = np.zeros(n * n, bool)
        for c, m, h, _e in near:              # does the upright line through each grid point meet the box between DOWN and UP?
            p = np.stack([ox + x - c[0], oy + y - c[1], np.full(n * n, z - DOWN - c[2])], 1) @ m
            d = m[2] * (DOWN + UP)
            t0, t1 = np.zeros(n * n), np.ones(n * n)
            for a in range(3):
                if abs(d[a]) < 1e-9:
                    t1 = np.where(np.abs(p[:, a]) <= h[a], t1, -1.)
                    continue
                u, v = (-h[a] - p[:, a]) / d[a], (h[a] - p[:, a]) / d[a]
                t0, t1 = np.maximum(t0, np.minimum(u, v)), np.minimum(t1, np.maximum(u, v))
            got |= t0 <= t1
        got = got.reshape(n, n)
        if got[e0 - r:e1 + r, e0 - r:e1 + r].all():
            continue
        some = np.zeros((e1 - e0, e1 - e0), bool)
        for a, b in disc:
            some |= got[e0 + a:e1 + a, e0 + b:e1 + b]
        if not some.all():
            out[i] = [(round(q[0] + off[e0 + a]), round(q[1] + off[e0 + b])) for a, b in np.argwhere(~some)]
    return out


def measure(ff, solid, at, recipe=None):
    """-> {'cells', 'bad_cells', 'spots', 'groups': [(how many spots, x, y, z)]}; neighbouring bad cells are one group"""
    cells = cells_of(solid, recipe)
    bad = falls(cells, boxes(ff), at)
    key = {(round(cells[i][0] / CELL), round(cells[i][1] / CELL), round(cells[i][2] / CELL)): i for i in bad}
    left, groups = dict(key), []
    while left:
        k, i = left.popitem()
        todo, mine = [k], [i]
        while todo:
            a = todo.pop()
            for b in [(a[0] + x, a[1] + y, a[2] + z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]:
                if b in left:
                    mine.append(left.pop(b))
                    todo.append(b)
        w = max(mine, key=lambda j: len(bad[j]))
        groups.append((sum(len(bad[j]) for j in mine), *bad[w][len(bad[w]) // 2], round(cells[w][2])))
    return {'cells': len(cells), 'bad_cells': len(bad), 'spots': sum(map(len, bad.values())), 'groups': sorted(groups, reverse=True)}


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 4:
        sys.exit('floor.py <mod.ff> <solid.json> <collision.json with "at">')
    sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
    s, a = (json.load(open(p, encoding='utf-8-sig')) for p in sys.argv[2:4])
    print(json.dumps(measure(sys.argv[1], s, a['at'])))
