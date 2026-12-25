"""Is there a solid block in the way where the map is open? Read-only.

The floor of a map is made of blocks, and a coarse one can reach into a room: the player sees nothing and stands before an invisible wall
(Nacht, first own level, 12-24). The walkways of the plan come from BO3, so between two neighbours there was a way. Here a body of player size
goes along every one of them, with room to step aside; where it can not get through, something of ours is in the way.

What it does not see: blockers in a part of a room where no walkway runs, and doors (they are no part of the floor file)."""
import collections
import math

R, STEP, SIDE = 14, 8, 48                     # half a player (he is 15) | along the way | how far he may step aside
LOW, HIGH = 26, 64                            # what counts is in the way of his body: a step up to 26 he climbs


def pairs(points):
    """[(position, [neighbours])] -> every way once"""
    return sorted({(min(i, k), max(i, k)) for i, (_p, l) in enumerate(points) for k in l if 0 <= k < len(points) and k != i})


def blocked(points, bs, at=(0, 0, 0)):
    """-> [(i, k, box number)] of the ways a player can not walk. bs = floor.boxes(ff)"""
    import numpy as np
    big, bins, out = 256, collections.defaultdict(list), []
    for n, (c, _m, _h, e) in enumerate(bs):
        for x in range(int((c[0] - e[0] - 80) // big), int((c[0] + e[0] + 80) // big) + 1):
            for y in range(int((c[1] - e[1] - 80) // big), int((c[1] + e[1] + 80) // big) + 1):
                bins[x, y].append(n)
    turn = [(R * math.cos(a * math.pi / 4), R * math.sin(a * math.pi / 4)) for a in range(8)] + [(0, 0)]
    lanes = np.arange(-SIDE, SIDE + 1, STEP)
    for i, k in pairs(points):
        p, q = (np.array(points[j][0], float) + at for j in (i, k))
        d = q - p
        far = math.hypot(d[0], d[1])
        if far < 1:
            continue
        n = max(2, int(far // STEP) + 1)
        t = np.linspace(0, 1, n)
        mid = p + d * t[:, None]
        side = np.array([-d[1], d[0]]) / far
        # steps x lanes x round the body x heights
        X = np.zeros((n, len(lanes), len(turn), 3, 3))
        X[..., :2] = mid[:, None, None, None, :2] + side * lanes[None, :, None, None, None] + np.array(turn)[None, None, :, None, :]
        X[..., 2] = mid[:, None, None, None, 2] + np.array([LOW, 45, HIGH])[None, None, None, :]
        lo, hi = X.reshape(-1, 3).min(0), X.reshape(-1, 3).max(0)
        near = {b for m in mid[::4].tolist() + [q.tolist()] for b in bins[int(m[0] // big), int(m[1] // big)]}
        hit, who = np.zeros(X.shape[:2], bool), collections.Counter()
        for b in near:
            c, m, h, e = bs[b]
            if (c - e > hi).any() or (c + e < lo).any():
                continue
            on = (np.abs((X - c) @ m) <= h).all(-1).any((2, 3))
            if on.any():
                hit |= on
                who[b] += int(on.sum())
        if not who:
            continue
        way = ~hit[0] & (np.abs(lanes) <= SIDE / 2)
        if not way.any():
            way = ~hit[0]
        for s in range(1, n):                 # one lane to the left or right with every step
            wide = way | np.roll(way, 1) & (np.arange(len(lanes)) > 0) | np.roll(way, -1) & (np.arange(len(lanes)) < len(lanes) - 1)
            way = wide & ~hit[s]
            if not way.any():
                break
        if not way.any():
            out.append((i, k, who.most_common(1)[0][0]))
    return out


def measure(E, map_text, ff):
    """-> dict(ways, blocked, places [(x, y, z) in the map's own numbers])"""
    from . import floor, gate
    P, o = gate._points(E, map_text), gate.vec(map_text, 'bw_kib_o')
    if not P or not o:
        raise ValueError('no walk points or no place in the script')
    bad = blocked(P, floor.boxes(ff), o)
    return {'ways': len(pairs(P)), 'blocked': len(bad), 'places': [[round((a + b) / 2) for a, b in zip(P[i][0], P[k][0])] for i, k, _b in bad], 'boxes': sorted({b for _i, _k, b in bad})}


def rows(E, map_text, ff):
    """for the report of One-Click; a note, it stops no map"""
    from . import gate
    out = []
    try:
        r = measure(E, map_text, ff)
    except Exception as e:  # noqa: BLE001
        gate.row(out, 'invisible walls', False, 'whether a solid block stands in the way could not be measured: %s: %s' % (type(e).__name__, e), must=False)
        return out, {}
    gate.row(out, 'invisible walls', not r['blocked'], 'nothing solid stands in one of the %d walkways' % r['ways'] if not r['blocked'] else
             '%d of %d walkways are blocked by a solid block, maybe an invisible wall: near %s' % (r['blocked'], r['ways'], '; '.join('%d %d %d' % tuple(q) for q in r['places'][:5])), must=False)
    return out, r
