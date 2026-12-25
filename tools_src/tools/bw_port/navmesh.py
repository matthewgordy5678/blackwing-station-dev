"""navmesh.py: the walkable net of a map, made from the simple collision (boxes and convex bodies) every adapter's map ends in. Files only.

The way of Recast, in numpy: solid columns -> places to stand -> kept a body's width from walls and edges -> regions without holes -> outlines
that neighbours share corner by corner -> convex pieces of at most 6 corners. Doors are part of the net and carry their own mark, so one net
serves both states: closed = without the marked pieces. Ways that are no walking (jump up, drop down, over a window sill, across a gap, and the
climbs Extinction brings along) are links. report() asks the net the questions of the tour report, for every spawner.

Written: navmesh.obj (Z up, inches), navmesh.bin (Detour tiles in the box of RecastDemo, Y up: x, z, -y), navmesh.json (pieces, links, report).
None of them is the walk mesh file of BO7 itself: nobody has written that one yet (tools/bw_navmesh.py reads it)."""
import collections
import heapq
import itertools
import math
import os
import struct

import numpy as np

from . import PortError, schema as S
from .solid import bounds_of

AGENT = {"radius": 15.0, "height": 72.0, "climb": 18.0, "slope": 46.0, "jump": 64.0, "drop": 256.0, "crouch": 40.0}
WALL = 512.0                                                     # Extinction: a Cryptid climbs and drops this far
CELLS, MOST = (4.0, 8.0), 2.5e6                                  # the fine grid, unless the map would have more places than this
TILE = 512.0
DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))                        # east, north, west, south
BIG = 1e7
NEAR = 80.0                                                      # the planning net has a point every 96
CRYPTID = "alien_spawn"
WALK, DOOR, JUMP, CLIMB = 1, 2, 4, 8                             # the marks in navmesh.bin


# --------------------------------------------------------------------------------------------- shapes -> columns
class Grid:
    def __init__(self, lo, hi, cell):
        self.cell, t = float(cell), TILE
        self.x0, self.y0 = math.floor((lo[0] - 1) / t) * t + .5, math.floor((lo[1] - 1) / t) * t + .5      # half a unit aside: walls stand on whole numbers
        self.w, self.h = (int(math.ceil((hi[i] - (self.x0, self.y0)[i]) / t)) * int(t / cell) for i in (0, 1))
        self.per = int(t / cell)

    def xy(self, col):
        return self.x0 + (col % self.w + .5) * self.cell, self.y0 + (col // self.w + .5) * self.cell

    def col(self, x, y):
        i, j = np.floor((np.asarray(x) - self.x0) / self.cell).astype(np.int64), np.floor((np.asarray(y) - self.y0) / self.cell).astype(np.int64)
        return np.where((i >= 0) & (j >= 0) & (i < self.w) & (j < self.h), i + j * self.w, -1)


def _touched(b, g):
    """axis boxes -> first and last column in x and y, and which of them touch the grid"""
    def low(v, o):
        return np.floor((v - o) / g.cell + 1e-3).astype(np.int64)

    def high(v, o):
        return np.ceil((v - o) / g.cell - 1e-3).astype(np.int64) - 1
    i0, j0, i1, j1 = low(b[:, 0], g.x0), low(b[:, 1], g.y0), high(b[:, 3], g.x0), high(b[:, 4], g.y0)
    i1, j1 = np.maximum(i0, i1), np.maximum(j0, j1)
    ok = (i1 >= 0) & (j1 >= 0) & (i0 < g.w) & (j0 < g.h)
    return np.maximum(i0, 0), np.minimum(i1, g.w - 1), np.maximum(j0, 0), np.minimum(j1, g.h - 1), ok


def _spread(i0, i1, j0, j1):
    ni = i1 - i0 + 1
    n = ni * (j1 - j0 + 1)
    own = np.repeat(np.arange(len(n)), n)
    k = np.arange(len(own)) - np.repeat(np.cumsum(n) - n, n)
    return own, i0[own] + k % ni[own], j0[own] + k // ni[own]


def _chunks(n, most):
    """index ranges whose sum stays under most"""
    a, c = 0, np.cumsum(n)
    while a < len(n):
        b = max(a + 1, int(np.searchsorted(c, (c[a - 1] if a else 0) + most, "right")))
        yield slice(a, b)
        a = b


def columns(boxes, hulls, hb, g, slope):
    """-> [(column, low, high, can be stood on)] of every solid piece; a body counts in every column it touches"""
    out, flat = [], math.cos(math.radians(slope))
    b = np.asarray(boxes, float).reshape(-1, 6)
    i0, i1, j0, j1, ok = _touched(b, g)
    b, i0, i1, j0, j1 = (q[ok] for q in (b, i0, i1, j0, j1))
    for s in _chunks((i1 - i0 + 1) * (j1 - j0 + 1), 4e6):
        own, i, j = _spread(i0[s], i1[s], j0[s], j1[s])
        out.append((i + j * g.w, b[s][own, 2].astype(np.float32), b[s][own, 5].astype(np.float32), np.ones(len(own), bool)))
    if not len(hulls):
        return out
    keep = np.isfinite(hb[:, 0])
    i0, i1, j0, j1, ok = _touched(np.where(keep[:, None], hb, 0), g)
    pick = np.flatnonzero(ok & keep)
    # sides along the axes are in the axis box already; only a flat top is remembered, because one stands on it
    if isinstance(hulls, np.ndarray):                            # thin faces, all alike (n, rows, 4): the first row is the face itself and says whether one stands on it
        cap, rows = np.abs(hulls[pick, 0, 2]) >= flat, hulls[pick]
        size = np.full(len(pick), hulls.shape[1], np.int64)
    else:
        cap = np.array([(hulls[k][:, 2] > .99999).any() for k in pick.tolist()], bool)
        rows = [hulls[k][np.abs(hulls[k][:, :3]).max(1) <= .99999] for k in pick.tolist()]
        size = np.array([len(q) for q in rows], np.int64)
    for many in np.unique(size).tolist():
        who = np.flatnonzero(size == many)
        P = rows[who] if isinstance(rows, np.ndarray) else np.array([rows[k] for k in who.tolist()], float).reshape(len(who), many, 4)
        for s in _chunks((i1[pick[who]] - i0[pick[who]] + 1) * (j1[pick[who]] - j0[pick[who]] + 1), 2e6):
            k = pick[who[s]]
            own, i, j = _spread(i0[k], i1[k], j0[k], j1[k])
            low, high, stand = hb[k][own, 2], hb[k][own, 5], cap[who[s]][own]
            for m in range(many):
                nx, ny, nz, d = (P[s, m, q] for q in range(4))
                e = (d - nx * g.x0 - ny * g.y0 + g.cell / 2 * (np.abs(nx) + np.abs(ny) - nx - ny))[own] - (nx * g.cell)[own] * i - (ny * g.cell)[own] * j
                z = nz[own]
                with np.errstate(divide="ignore", invalid="ignore"):
                    t = e / z
                up, down = z > 1e-4, z < -1e-4
                cut = up & (t < high)
                high, stand = np.where(cut, t, high), np.where(cut, z >= flat, stand)
                low = np.where(down & (t > low), t, low)
                ok = np.where(up | down, high >= low, e >= 0)
                if len(ok) and ok.mean() < .8:                            # who is outside already is not asked again
                    own, i, j, low, high, stand = (q[ok] for q in (own, i, j, low, high, stand))
                else:
                    low = np.where(ok, low, BIG)
            ok = high >= low
            out.append(((i + j * g.w)[ok], low[ok].astype(np.float32), high[ok].astype(np.float32), stand[ok]))
    return out


def merge(cols):
    """pieces of a column that touch become one -> the room above each: (column, floor, ceiling, floor can be stood on), sorted"""
    c, lo, hi, ok = (np.concatenate([q[i] for q in cols]) if cols else np.zeros(0) for i in range(4))
    if not len(c):
        return np.zeros(0, np.int64), np.zeros(0), np.zeros(0), np.zeros(0, bool)
    o = np.lexsort((lo, c))
    c, lo, hi, ok = c[o], lo[o].astype(float), hi[o].astype(float), ok[o]
    top = np.maximum.accumulate(c * BIG + hi) - c * BIG
    new = np.r_[True, (c[1:] != c[:-1]) | (lo[1:] > top[:-1] + 1)]
    a = np.flatnonzero(new)
    f = top[np.r_[a[1:], len(c)] - 1]
    grp = np.cumsum(new) - 1
    walk = np.zeros(len(a), bool)
    np.logical_or.at(walk, grp, ok & (hi >= f[grp] - 2))
    c, lo = c[a], lo[a]
    return c, f, np.where(np.r_[c[1:] == c[:-1], False], np.r_[lo[1:], 0], BIG), walk


def kerbs(c, f, t, ok, g, climb, height, reach=16.0):
    """A bevelled kerb is a strip too steep to stand on, but one steps over it: floor on both sides, no further apart in height than one step.
    Without this rule every bevel of a detailed map was a wall, and a zombie kept a body's width away from it"""
    bad, ok = np.flatnonzero(~ok & (t - f >= height)), ok.copy()
    if not len(bad):
        return ok
    floor, hit = ok.copy(), np.zeros(len(bad), bool)

    def side(d):
        """the height of the nearest floor this way, nan if there is none"""
        z = np.full(len(bad), np.nan)
        for k in range(1, max(1, int(reach / g.cell)) + 1):
            q = _beside(c[bad], g, (d[0] * k, d[1] * k))
            a, b, near = np.searchsorted(c, q, "left"), np.searchsorted(c, q, "right"), np.full(len(bad), BIG)
            new = np.isnan(z)
            for m in range(int((b - a).max())):
                r = np.minimum(a + m, len(c) - 1)
                df = np.abs(f[r] - f[bad])
                w = new & (a + m < b) & floor[r] & (t[r] - f[r] >= height) & (df <= climb) & (df < near)
                z[w], near[w] = f[r][w], df[w]
        return z
    for d in ((1, 0), (0, 1), (1, 1), (1, -1)):
        a, b = side(d), side((-d[0], -d[1]))
        with np.errstate(invalid="ignore"):
            hit |= (np.abs(a - b) <= climb) & (f[bad] <= np.maximum(a, b) + 2) & (f[bad] >= np.minimum(a, b) - 2)
    ok[bad[hit]] = True
    return ok


# --------------------------------------------------------------------------------------------- places to stand
def _beside(col, g, d):
    """the column next door, -1 at the rim"""
    i, j = col % g.w + d[0], col // g.w + d[1]
    return np.where((col >= 0) & (i >= 0) & (j >= 0) & (i < g.w) & (j < g.h), i + j * g.w, -1)


def joined(col, f, c, g, climb, height):
    """for each of the four sides the place one steps onto, or -1; always both ways"""
    con, n = [], len(col)
    for d in DIRS:
        q = _beside(col, g, d)
        a, b = np.searchsorted(col, q, "left"), np.searchsorted(col, q, "right")
        best, how = np.full(n, -1), np.full(n, BIG)
        for k in range(int((b - a).max()) if n else 0):
            q = np.minimum(a + k, n - 1)
            df = np.abs(f[q] - f)
            ok = (a + k < b) & (df <= climb) & (np.minimum(c[q], c) - np.maximum(f[q], f) >= height) & (df < how)
            best[ok], how[ok] = q[ok], df[ok]
        con.append(best)
    me = np.arange(n)
    for a, b in ((0, 2), (2, 0), (1, 3), (3, 1)):
        con[a] = np.where((con[a] >= 0) & (con[b][con[a]] == me), con[a], -1)
    return con


def without(con, keep):
    """the same joints between kept places only"""
    return [np.where(keep & (q >= 0) & keep[q], q, -1) for q in con]


def shrink(con, bad, k):
    """one row more is too near to a wall; every second time across the corner too, so the reach is an octagon"""
    new = bad.copy()
    for d, q in enumerate(con):
        new |= (q >= 0) & bad[q]
        if k % 2:
            r = np.where(q >= 0, con[(d + 1) % 4][q], -1)
            new |= (r >= 0) & bad[r]
    return new


def label(n, pairs):
    """the smallest number of the joined group everybody belongs to"""
    p = np.arange(n)
    if not pairs:
        return p
    a, b = (np.concatenate(q) for q in zip(*pairs))
    while len(a):
        x, y = p[a], p[b]
        k = x != y
        a, b, x, y = a[k], b[k], x[k], y[k]
        if not len(a):
            break
        np.minimum.at(p, np.maximum(x, y), np.minimum(x, y))
        while True:
            q = p[p]
            if (q == p).all():
                break
            p = q
    return p


def groups(con, tag=None):
    pairs = []
    for q in con[:2]:
        a = np.flatnonzero(q >= 0)
        if tag is not None:
            a = a[tag[a] == tag[q[a]]]
        pairs.append((a, q[a]))
    return label(len(con[0]), pairs)


# --------------------------------------------------------------------------------------------- regions, outlines, pieces
def regions(col, con, tag, g, apart):
    """every row of places is a run; runs that lie on each other one to one are a region, so no region has a hole. No region leaves its tile or its
    door. apart = runs that must stay alone -> (region, run) of every place"""
    n = len(col)
    i, j = col % g.w, col // g.w
    tile = i // g.per + j // g.per * (g.w // g.per + 1)

    def same(d):
        return (con[d] >= 0) & (tile[con[d]] == tile) & (tag[con[d]] == tag)
    p = np.where(same(2), con[2], np.arange(n))
    while True:
        q = p[p]
        if (q == p).all():
            break
        p = q
    first, last = np.full(n, 1 << 40), np.full(n, -1)
    np.minimum.at(first, p, i)
    np.maximum.at(last, p, i)
    s = np.flatnonzero(same(1))
    key, cnt = np.unique(p[s] * n + p[con[1][s]], return_counts=True)
    a, b = key // n, key % n
    one = (np.bincount(a, minlength=n)[a] == 1) & (np.bincount(b, minlength=n)[b] == 1) & (cnt == np.minimum(last[a], last[b]) - np.maximum(first[a], first[b]) + 1)
    one &= ~(apart[a] | apart[b])
    return label(n, [(a[one], b[one])])[p], p


def corners(con):
    """the corner numbers of every place: neighbours share them, floors above each other do not -> (n, 4): south west, south east, north east, north west"""
    pairs = []
    for d, ((a, b), (e, f)) in ((0, ((1, 0), (2, 3))), (1, ((3, 0), (2, 1)))):
        s = np.flatnonzero(con[d] >= 0)
        pairs += [(4 * s + a, 4 * con[d][s] + b), (4 * s + e, 4 * con[d][s] + f)]
    return label(4 * len(con[0]), pairs).reshape(-1, 4)


def thin(P, tol, tz):
    """Douglas and Peucker over a chain of (x, y, z): which points stay"""
    keep, todo = {0, len(P) - 1}, [(0, len(P) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        d, q = P[b] - P[a], P[a + 1:b] - P[a]
        l2 = float(d[0] * d[0] + d[1] * d[1])
        t = np.clip((q[:, 0] * d[0] + q[:, 1] * d[1]) / l2, 0, 1) if l2 > 0 else np.zeros(len(q))
        e = q - t[:, None] * d
        w = np.maximum(np.hypot(e[:, 0], e[:, 1]) / tol, np.abs(e[:, 2]) / tz)
        k = int(w.argmax())
        if w[k] > 1:
            keep.add(a + 1 + k)
            todo += [(a, a + 1 + k), (a + 1 + k, b)]
    return sorted(keep)


def _area2(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])


def triangles(loop, at):
    """ear cutting of a simple outline (corner numbers, counter-clockwise) -> triangles, None if it crosses itself"""
    v, out = list(loop), []
    want = sum(at[a][0] * at[b][1] - at[b][0] * at[a][1] for a, b in zip(v, v[1:] + v[:1]))
    if want <= 1e-6:
        return None
    while len(v) > 3:
        best = None
        for k in range(len(v)):
            a, b, c = v[k - 1], v[k], v[(k + 1) % len(v)]
            A, B, C = at[a], at[b], at[c]
            if _area2(A, B, C) <= 1e-6:
                continue
            d = (A[0] - C[0]) ** 2 + (A[1] - C[1]) ** 2
            if best is not None and d >= best[0]:
                continue
            if any(q not in (a, b, c) and _area2(A, B, at[q]) >= 0 and _area2(B, C, at[q]) >= 0 and _area2(C, A, at[q]) >= 0 for q in v):
                continue
            best = d, k
        if best is None:
            return None
        k = best[1]
        out.append((v[k - 1], v[k], v[(k + 1) % len(v)]))
        del v[k]
    if _area2(*(at[q] for q in v)) <= 1e-6:
        return None
    out.append(tuple(v))
    return out if abs(sum(_area2(*(at[q] for q in t)) for t in out) - want) < 1e-3 * want else None


def convex(tris, at, most=6):
    """neighbouring triangles joined while the piece stays convex, the longest common side first"""
    P = [list(t) for t in tris]
    while len(P) > 1:
        side = {(a, b): n for n, p in enumerate(P) for a, b in zip(p, p[1:] + p[:1])}
        best = None
        for (a, b), n in side.items():
            m = side.get((b, a))
            if m is None or m <= n or len(P[n]) + len(P[m]) - 2 > most:
                continue
            p, q = P[n], P[m]
            i, k = p.index(b), q.index(a)
            r = p[i:] + p[:i] + (q[k:] + q[:k])[1:-1]
            if len(set(r)) == len(r) and all(_area2(at[r[x - 2]], at[r[x - 1]], at[r[x]]) > 1e-6 for x in range(len(r))):
                d = math.dist(at[a][:2], at[b][:2])
                if best is None or d > best[0]:
                    best = d, n, m, r
        if best is None:
            break
        _d, n, m, r = best
        P[n] = r
        del P[m]
    return P


def _split(loop):
    """an outline that touches itself in a corner is two"""
    parts, seen, path = [], {}, []
    for c in loop:
        if c in seen:
            a = seen[c]
            parts.append(path[a:])
            for x in path[a:]:
                seen.pop(x)
            path = path[:a]
        seen[c] = len(path)
        path.append(c)
    return parts + [path]


def _rings(col, f, con, tag, g):
    """the outlines of all regions as closed chains of sides -> region of every place, corner numbers, corner heights and the chains"""
    n = len(col)
    apart, cid = np.zeros(n, bool), corners(con)
    way = (3, 0, 1, 2)                                           # the neighbour behind a side; sides go round: south, east, north, west
    while True:
        reg, run = regions(col, con, tag, g, apart)
        num, edges, k = np.full((n, 4), -1), [], 0
        for s in range(4):
            o = con[way[s]]
            q = np.flatnonzero((o < 0) | (reg[o] != reg))
            num[q, s] = np.arange(k, k + len(q))
            edges.append(q)
            k += len(q)
        nxt, start, other, owner = (np.zeros(k, np.int64) for _ in range(4))
        for s, q in enumerate(edges):
            e, t = num[q, s], (s + 1) % 4
            o = con[way[s]][q]
            start[e], owner[e], other[e] = cid[q, s], reg[q], np.where(o >= 0, reg[o], -1)
            r = num[q, t]                                        # round the corner of the same place,
            a = np.where(r < 0, con[way[t]][q], -1)              # or straight on beside the next one,
            r2 = np.where(a >= 0, num[a, s], -1)
            b = np.where((r < 0) & (r2 < 0), con[way[s]][a], -1)  # or outwards round the one after it
            nxt[e] = np.where(r >= 0, r, np.where(r2 >= 0, r2, np.where(b >= 0, num[b, (s + 3) % 4], -1)))
        if (nxt < 0).any():
            raise PortError("an outline of the net has an open end")
        ring = label(k, [(np.arange(k), nxt)])
        head = np.flatnonzero(ring == np.arange(k))
        many = np.bincount(owner[head], minlength=n) > 1         # a hole after all: its rows stay single
        bad = run[many[reg]]
        if apart[bad].all():
            break
        apart[bad] = True
    busy = np.zeros(4 * n, bool)                                 # a corner where the neighbour changes, for either side, stays
    busy[start[nxt]] |= other[nxt] != other
    z = np.full(4 * n, -BIG)
    np.maximum.at(z, cid.ravel(), np.repeat(f, 4))
    X, i, j = np.c_[np.zeros((4 * n, 2)), z], col % g.w, col // g.w
    X[cid.ravel(), 0] = (g.x0 + (i[:, None] + (0, 1, 1, 0)) * g.cell).ravel()
    X[cid.ravel(), 1] = (g.y0 + (j[:, None] + (0, 0, 1, 1)) * g.cell).ravel()
    nx, rings = nxt.tolist(), []
    for e in head.tolist():
        q, a = [e], nx[e]
        while a != e:
            q.append(a)
            a = nx[a]
        rings.append(q)
    return reg, X, rings, start.tolist(), other.tolist(), owner.tolist(), busy.tolist()


def pieces(col, f, con, tag, g, climb, log=print):
    """places -> (corners [(x, y, z)], pieces [corner numbers], region of every place, region of every piece, faults)"""
    reg, X, rings, st, ot, ow, busy = _rings(col, f, con, tag, g)

    def chain(q, exact):
        """corner numbers from the first to the last point, thinned the same way from both sides"""
        turn = q[-1] < q[0] or q[0] == q[-1] and q[1] > q[-2]
        q = q[::-1] if turn else q
        q = [q[a] for a in thin(X[q], .01 if exact else 1.3 * g.cell, climb / 2)]
        return q[::-1] if turn else q

    def outline(q, hard):
        c = [st[e] for e in q]
        cut = [k for k in range(len(q)) if busy[c[k]]]
        if not cut:                                              # one neighbour all round: two far corners hold it
            P = X[c]
            a = int((P[:, 0] + P[:, 1]).argmin())
            cut = sorted({a, int(((P - P[a])[:, :2] ** 2).sum(1).argmax())})
        out, must = [], []
        for a, b in zip(cut, cut[1:] + [cut[0] + len(q)]):
            o = ot[q[a]]
            r = chain([c[k % len(q)] for k in range(a, b + 1)], ow[q[0]] in hard or o in hard)
            out += r[:-1]
            must += zip(r, r[1:]) if o >= 0 else ()
        return out, must
    near, of = {}, {}
    for a, b in set(zip(ow, ot)):
        near.setdefault(b, set()).add(a)
    for k, q in enumerate(rings):
        of.setdefault(ow[q[0]], []).append(k)
    hard, done, todo, bad = set(), {}, range(len(rings)), set()
    for _turn in range(8):
        bad = set()
        for k in todo:
            loop, must = outline(rings[k], hard)
            P = []
            for part in _split(loop):
                t = triangles(part, X) if len(part) > 2 else None
                if t is None:
                    bad.add(ow[rings[k][0]])
                else:
                    P += convex(t, X)
            done[k] = P, must
        new = bad - hard                                         # a thin one collapsed: it and its neighbours are drawn exactly
        if not new:
            break
        hard |= new
        todo = sorted({k for r in new for q in (r, *near.get(r, ())) for k in of.get(q, ())})
    polys, own, must = [], [], []
    for k in sorted(done):
        polys += done[k][0]
        own += [ow[rings[k][0]]] * len(done[k][0])
        must += done[k][1]
    used = sorted({c for p in polys for c in p})
    num = {c: k for k, c in enumerate(used)}
    polys = [[num[c] for c in p] for p in polys]
    side, twice = sides(polys)
    slit = sum((num.get(b), num.get(a)) not in side or (num.get(a), num.get(b)) not in side for a, b in must)
    log("net: %d places, %d regions (%d of them drawn exactly), %d pieces, %d corners" % (len(col), len(rings), len(hard), len(polys), len(used)))
    return X[used], polys, reg, np.array(own, np.int64), {"regions": len(rings), "lost": len(bad), "double": twice, "slits": slit}


def sides(polys):
    """-> {(a, b): piece} of every side, number of sides used twice in the same direction (must be none)"""
    out, twice = {}, 0
    for n, p in enumerate(polys):
        for a, b in zip(p, p[1:] + p[:1]):
            twice += (a, b) in out
            out[a, b] = n
    return out, twice


# --------------------------------------------------------------------------------------------- the net
class Net:
    """everything the report asks about"""


def _doors(ents):
    """entity list -> [(name, models of the blocker, axis box)]; a door with two triggers is one door"""
    by, out = {e.get("id"): e for e in ents}, {}
    for e in ents:
        if e.get("role") == "door" and e.get("subtype") != "blocker" and (e.get("clip_mins") or e.get("blockers")):
            m = [by[b].get("model") for b in e.get("blockers") or () if b in by]
            out.setdefault(e.get("target") or e.get("targetname") or e["id"], (m, [*(e.get("clip_mins") or ()), *(e.get("clip_maxs") or ())]))
    return [(k, *v) for k, v in out.items()]


def _zones(net, col, f, nav):
    """which zone of the planning net a place lies in, -1 = nowhere near"""
    P, g = np.array(nav["points"], float).reshape(-1, 3), net.g
    num = np.array([net.names.index(z) for z in nav["zone"]]) if nav.get("zone") else np.zeros(len(P), int)
    r = int(math.ceil(NEAR / g.cell))
    dx, dy = (q.ravel() for q in np.meshgrid(np.arange(-r, r + 1), np.arange(-r, r + 1)))
    d = np.hypot(dx, dy) * g.cell
    zone, how, home = np.full(len(col), -1), np.full(len(col), BIG), g.col(P[:, 0], P[:, 1])
    for x, y, d in zip(dx[d <= NEAR], dy[d <= NEAR], d[d <= NEAR]):
        q = _beside(home, g, (x, y))
        a, b = np.searchsorted(col, q, "left"), np.searchsorted(col, q, "right")
        for m in range(int((b - a).max()) if len(a) else 0):
            q = np.minimum(a + m, len(col) - 1)
            dz = np.abs(f[q] - P[:, 2])
            w = d + 2 * dz
            hit = np.flatnonzero((a + m < b) & (dz <= 24 + .6 * d) & (w < how[q]))
            hit = hit[np.argsort(-w[hit], kind="stable")]         # the nearest one is written last
            zone[q[hit]], how[q[hit]] = num[hit], w[hit]
    return zone


def build(coll, nav=None, ents=None, agent=None, cell=None, log=print):
    """coll = collision.json, nav = nav.json (what is played on), ents = the rows of entities.json -> Net"""
    a = {**AGENT, **{k: float(v) for k, v in (agent or {}).items() if v is not None}}
    if not all(0 < v < 1e5 for v in a.values()) or a["slope"] >= 89:
        raise PortError("the measures of the walker have to be more than 0, the slope under 89 degrees")
    net, ents = Net(), list(ents or ())
    net.agent, net.doors = a, _doors(ents)
    net.windows = [e for e in ents if e.get("role") == "window" and e.get("clip_mins")]
    movers = {m["model"]: m for m in coll.get("movers") or ()}
    owned = {m for d in net.doors for m in d[1]}
    still = [m for k, m in movers.items() if k not in owned]     # a lift or a bridge that no door owns is ground
    net.boxes = np.concatenate([np.asarray(m["boxes"], float).reshape(-1, 6) for m in (coll, *still)])
    net.hulls = [np.asarray(q, float) for m in (coll, *still) for q in m["hulls"]]
    net.hb = bounds_of(net.hulls)
    P = np.array(nav["points"], float).reshape(-1, 3) if nav and nav.get("points") else None
    if P is not None:
        lo, hi = P.min(0) - 300, P.max(0) + 300
        size = len(P) * 96.0 ** 2
    else:
        q = np.concatenate([net.boxes, net.hb[np.isfinite(net.hb[:, 0])]])
        if not len(q):
            raise PortError("the map has no solid shape")
        lo, hi = q[:, :3].min(0), q[:, 3:].max(0)
        size = (hi[0] - lo[0]) * (hi[1] - lo[1])
    cell = float(cell or next((c for c in CELLS if size / c ** 2 <= MOST), CELLS[-1]))
    if cell not in (2, 4, 8, 16):
        raise PortError("the cell has to be 2, 4, 8 or 16")
    net.g = g = Grid(lo, hi, cell)
    log("walkable net: %d boxes, %d bodies, %d x %d columns of %g" % (len(net.boxes), len(net.hulls), g.w, g.h, cell))
    near = [(q[:, 5] > lo[2] - WALL) & (q[:, 2] < hi[2] + WALL) for q in (net.boxes, net.hb)]       # the sky is not asked
    c, f, t, ok = merge(columns(net.boxes[near[0]], [net.hulls[i] for i in np.flatnonzero(near[1])], net.hb[near[1]], g, a["slope"]))
    ok = kerbs(c, f, t, ok, g, a["climb"], a["height"])
    k = np.flatnonzero(ok & (t - f >= a["height"]))
    if not len(k):
        raise PortError("nobody can stand anywhere on this map")
    col, fl, ce = c[k], f[k], t[k]
    con, door = joined(col, fl, ce, g, a["climb"], a["height"]), np.full(len(col), -1)
    for n, (_name, models, clip) in enumerate(net.doors):
        q = [movers[m] for m in models if m in movers]
        B = np.concatenate([np.asarray(m["boxes"], float).reshape(-1, 6) for m in q]) if q else np.array([clip], float)
        H = [np.asarray(h, float) for m in q for h in m["hulls"]]
        for cc, l, h, _o in columns(B, H, bounds_of(H), g, 89):
            x, y = np.searchsorted(col, cc, "left"), np.searchsorted(col, cc, "right")
            for m in range(int((y - x).max()) if len(cc) else 0):
                r = np.minimum(x + m, len(col) - 1)
                door[r[(x + m < y) & (l < fl[r] + a["height"]) & (h > fl[r] + a["climb"])]] = n
    width = max(1, int(a["radius"] / cell + .3))
    for _k in range(width):                                      # who stands beside the closed door touches it
        was = door.copy()
        for q in con:
            grow = (q >= 0) & (door < 0) & (was[q] >= 0)
            door[grow] = was[q[grow]]
    bad = np.any([q < 0 for q in con], 0)
    for m in range(1, width):
        bad = shrink(con, bad, m)
    keep = ~bad
    net.names = sorted(set(nav["zone"]), key=lambda z: (z != "start_zone", len(z), z)) if P is not None and nav.get("zone") else ["map"]
    zone = _zones(net, col, fl, nav) if P is not None else np.zeros(len(col), int)
    part = groups(without(con, keep))
    many, play = np.bincount(part[keep], minlength=len(col)), np.bincount(part[keep & (zone >= 0)], minlength=len(col))
    whole = play >= .3 * many                                    # a part most of which is played on stays whole; of a hill behind the map only its foot
    net.outside = int(((many > 0) & (play == 0)).sum())
    keep &= (play > 0)[part] & (whole[part] | (zone >= 0))
    part = groups(without(con, keep))
    keep &= (np.bincount(part[keep], minlength=len(col)) * cell ** 2 >= 32 * 32)[part]            # crumbs nobody can use
    if not keep.any():
        raise PortError("no part of the net lies on the floor that is played on")
    new = np.cumsum(keep) - 1
    net.col, net.f, net.c, net.door, net.zone = col[keep], fl[keep], ce[keep], door[keep], zone[keep]
    net.con = [np.where(q[keep] >= 0, new[q[keep]], -1) for q in without(con, keep)]
    net.gaps, net.place = (c, f, t), np.full(len(c), -1)
    net.place[k[keep]] = np.arange(keep.sum())
    while (net.zone < 0).any():                                  # floor between two points takes the zone of its neighbour
        was = net.zone.copy()
        for q in net.con:
            m = (net.zone < 0) & (q >= 0) & (was[q] >= 0)
            net.zone[m] = was[q[m]]
        if (was == net.zone).all():
            break
    net.zone[net.zone < 0] = 0
    net.nodes = np.unique(groups(net.con, net.door), return_inverse=True)[1].reshape(-1)        # floor that hangs together without a door; every door's strip is its own
    net.node_door = np.full(net.nodes.max() + 1, -1)
    net.node_door[net.nodes] = net.door
    net.corners, net.polys, net.reg, own, net.made = pieces(net.col, net.f, net.con, (net.door + 1) * 4096 + net.zone, g, a["climb"], log)
    net.sides = sides(net.polys)[0]
    first = np.full(len(net.col), -1)
    first[net.reg[::-1]] = np.arange(len(net.col))[::-1]
    net.of, net.own = first[own], own                            # a place of every piece's region: it knows zone, door and node
    net.links, net.told, net.alien, net.steps = [], {"used": 0, "off": []}, any((e.get("gameplay") or {}).get("mode") == "extinction" for e in ents), None
    return net


def _cut(coll, P, Z, mid, half, ents, agent):
    """the net round one place only, solid all round (past the edge of the cut-out there is floor, but not the walls on it)
    -> (net or None, the points in it, their zones, the place of the net each of them stands on)"""
    B, H, hb = coll["_b"], coll["hulls"], coll["_hb"]
    lo, hi = mid - (half, half, 200), mid + (half, half, 200)
    see = lambda q: ((q[:, 3:] > lo) & (q[:, :3] < hi)).all(1)
    near = np.flatnonzero((np.abs(P - mid) < (half - 64, half - 64, 160)).all(1))
    (x, y, z), (X, Y, T) = lo - (0, 0, 400), hi + (0, 0, 400)
    ring = [[x - 900, y - 900, z, x, Y + 900, T], [X, y - 900, z, X + 900, Y + 900, T], [x, y - 900, z, X, y, T], [x, Y, z, X, Y + 900, T]]
    cut = {"boxes": B[see(B)].tolist() + ring, "hulls": [H[i] for i in np.flatnonzero(see(hb))], "movers": coll.get("movers") or []}
    try:
        net = build(cut, {"points": P[near].tolist(), "zone": Z[near].tolist()}, ents, agent, log=lambda *a: None)
    except PortError:
        return None, P[near], Z[near], None
    return net, P[near], Z[near], np.array([snap(net, q, 16, 40) for q in P[near]], np.int64)


def _ready(coll, nav):
    c = dict(coll, _b=np.asarray(coll["boxes"], float).reshape(-1, 6))
    c["_hb"] = bounds_of([np.asarray(q, float) for q in c["hulls"]])
    return c, np.array(nav.get("points") or [], float).reshape(-1, 3), np.array(nav.get("zone") or [])


def dead_doors(coll, nav, ents, agent=None, wide=480.0):
    """doors a zombie does not get through once they are open: a lamp or a barricade beside them leaves less than its width. The scaffold plans
    on squares of 32 units and cannot see that. Asked on the real shapes, but only round each door, so it takes a second and no whole net
    -> [(name, [x, y, z])]"""
    out, (c, P, Z) = [], _ready(coll, nav)
    for name, _models, clip in _doors(ents):
        if len(clip) != 6 or not len(Z):
            continue
        mid = (np.array(clip[:3]) + clip[3:]) / 2
        net, p, zone, at = _cut(c, P, Z, mid, wide, ents, agent)
        sides = sorted(set(zone), key=lambda z: np.linalg.norm(p[zone == z] - mid, axis=1).min())[:2]
        if len(sides) < 2:
            continue
        ok = False
        if net is not None:
            home = {}                                            # the zones a part of the floor lies in: what the plan says of the points on it
            for n, z in zip(net.nodes[at[at >= 0]].tolist(), zone[at >= 0].tolist()):
                home.setdefault(n, []).append(z)
            way = set(np.flatnonzero(net.node_door == next((n for n, d in enumerate(net.doors) if d[0] == name), -1)).tolist())
            steps = _steps(net)
            touch = {n for d in way for n, w, _k in steps.get(d, ()) if w == "walk"}
            ok = set(sides) <= {z for n in touch for z in home.get(n, ())} and (clearance(net, clip) or 0) >= 2 * net.agent["radius"] + 8
        if not ok:
            out.append((name, [round(float(v), 1) for v in mid]))
    return out


def ways_round(coll, nav, ents, agent=None, side=256.0):
    """with every door shut, places where one still comes from one zone into another. Such a way crosses the border of two zones, so only the
    floor along the borders is asked. -> gaps, hops
    gaps [([x, y, z] of the narrowest place, width there)]: beside a tree, just wide enough for a zombie, too narrow for the squares of the scaffold
    hops [([x, y, z], [x, y, z])]: down a bank too steep to stand on, over a railing: the scaffold only knows ledges between two squares"""
    (c, P, Z), out, hops = _ready(coll, nav), [], {}
    if not len(Z):
        return out, []
    todo, reach = set(), side / 2 + 96
    tiles = collections.defaultdict(lambda: collections.defaultdict(list))
    for q, z in zip(P, Z):
        for i in {int((q[0] + d) // side) for d in (-96, 0, 96)}:
            for j in {int((q[1] + d) // side) for d in (-96, 0, 96)}:
                tiles[i, j][z].append(q[2])
    for (i, j), v in tiles.items():
        for a, b in itertools.combinations(sorted(v), 2):
            A, B = np.unique(np.round(v[a])), np.unique(np.round(v[b]))
            m = np.abs(A[:, None] - B[None])
            todo |= {(i, j, int(round(h / 128))) for h in A[m.min(1) < 128].tolist()}
    for i, j, k in sorted(todo):
        mid = np.array([(i + .5) * side, (j + .5) * side, k * 128.0])
        net, _p, zone, at = _cut(c, P, Z, mid, reach + 64, ents, agent)
        if net is None:
            continue
        for q, w in _gaps(net, zone, at):
            if all(math.dist(q, r[0]) > 48 for r in out):
                out.append((q, w))
        for q, t in _hops(net, zone, at):
            hops.setdefault(hop_key(q, t), (q, t))
    return out, list(hops.values())


def hop_key(p, q):
    return tuple(int(v // 32) for v in (*p, *q))


def _hops(net, zone, at):
    """jumps, climbs and drops from the floor of one zone to that of another, not through a door"""
    name = np.zeros(len(net.node_door), np.int64)                # the points of the plan know the zone of a floor; the place nearest to a border may lie behind a wall
    for n in range(len(name)):
        q = [net.names.index(z) for z in zone[(at >= 0) & (net.nodes[at] == n)]]
        name[n] = np.bincount(q if q else net.zone[net.nodes == n]).argmax()
    a = net.agent
    R = rays(net, 2 * a["radius"] + 64 + 4 * net.g.cell, a["jump"], a["drop"])
    s, t, top = R[:, 0].astype(np.int64), R[:, 1].astype(np.int64), R[:, 2]
    k = (name[net.nodes[s]] != name[net.nodes[t]]) & (net.door[s] < 0) & (net.door[t] < 0) & (top - net.f[t] <= a["drop"]) & (top - net.f[s] <= a["jump"])
    A, B = xyz(net, s[k]), xyz(net, t[k])
    w = A[:, None] + np.linspace(0, 1, 17)[None, :, None] * (B - A)[:, None]
    ok = np.ones(len(A), bool)
    for _name, _models, c in net.doors:
        if len(c) == 6:
            ok &= ~(((w[..., :2] > np.array(c[:2]) - a["radius"]) & (w[..., :2] < np.array(c[3:5]) + a["radius"])).all(-1).any(1) & (np.maximum(A[:, 2], B[:, 2]) + a["height"] > c[2]) & (np.minimum(A[:, 2], B[:, 2]) < c[5]))
    out = {}
    for p, q in zip(np.round(A[ok], 1).tolist(), np.round(B[ok], 1).tolist()):
        out.setdefault(hop_key(p, q)[:3], (p, q))
    return list(out.values())


def _gaps(net, zone, at, few=3):
    """the narrowest places between points of different zones that hang together although every door is shut"""
    out, con = [], without(net.con, net.door < 0)
    zs = sorted(set(zone))
    for _k in range(8):
        part = groups(con)
        by = collections.defaultdict(lambda: collections.defaultdict(list))
        for n, z in zip(at.tolist(), zone.tolist()):
            if n >= 0:
                by[int(part[n])][z].append(n)
        pair = next(((v[a], v[b]) for v in by.values() for a, b in itertools.combinations(zs, 2) if len(v.get(a, ())) >= few and len(v.get(b, ())) >= few), None)
        if pair is None:
            break
        bad = np.any([q < 0 for q in con], 0)
        layer = np.where(bad, 1, 0)
        for n in range(2, 200):
            new = shrink(con, bad, n)
            if (new == bad).all():
                break
            layer[new & ~bad] = n
            bad = new
        layer[layer == 0] = 200

        def joined_at(n):
            free = layer > n
            g = groups(without(con, free))
            a, b = ({int(g[x]): x for x in q if free[x]} for q in pair)
            return next(((a[x], b[x]) for x in a if x in b), None)
        n = next(n for n in range(int(layer.max()) - 1, -1, -1) if joined_at(n))
        a, b = joined_at(n)
        free, came, cost, line = without(con, layer > n), {a: -1}, {a: 0}, collections.deque([a])
        while line:                                              # through as few tight places as there are: across the open floor, not along its walls
            x = line.popleft()
            if x == b:
                break
            for q in free:
                y = int(q[x])
                if y >= 0:
                    w = cost[x] + int(layer[y] == n + 1)
                    if w < cost.get(y, 1 << 30):
                        came[y], cost[y] = x, w
                        (line.append if w > cost[x] else line.appendleft)(y)
        way = [b]
        while came[way[-1]] >= 0:
            way.append(came[way[-1]])
        runs = [list(q) for tight, q in itertools.groupby(way, lambda x: layer[x] == n + 1) if tight]
        tight = max([q for q in runs if a not in q and b not in q] or runs, key=len)            # not the edge of the floor where a point stands
        x = tight[len(tight) // 2]
        q = xyz(net, np.array([x]))[0]
        out.append(([round(float(v), 1) for v in q], round(float((2 * n + 1) * net.g.cell + 2 * net.agent["radius"]), 1)))
        X = xyz(net, np.arange(len(net.col)))                    # shut it here as well and ask again
        con = without(con, ~((np.abs(X[:, :2] - q[:2]).max(1) <= plug(out[-1][1]) + net.agent["radius"]) & (np.abs(X[:, 2] - q[2]) < 72)))
    return out


def plug(width):
    """half the side of the box that shuts a gap"""
    return width / 2 + 4


def snap(net, p, reach=48.0, up=48.0):
    """the place of the net nearest to a point, -1 if there is none"""
    g, r = net.g, int(math.ceil(reach / net.g.cell))
    c = int(g.col(p[0], p[1]))
    if c < 0:
        return -1
    best, at, i = BIG, -1, c % g.w
    for y in range(-r, r + 1):
        m = c // g.w + y
        if not 0 <= m < g.h:
            continue
        a, b = np.searchsorted(net.col, [m * g.w + max(0, i - r), m * g.w + min(g.w - 1, i + r) + 1])
        if a == b:
            continue
        x, yy = g.xy(net.col[a:b])
        d, dz = np.hypot(x - p[0], yy - p[1]), np.abs(net.f[a:b] - p[2])
        w = np.where((d <= reach) & (dz <= up), d + dz, BIG)
        k = int(w.argmin())
        if w[k] < best:
            best, at = float(w[k]), int(a + k)
    return at


def xyz(net, n):
    x, y = net.g.xy(net.col[n])
    return np.stack([x, y, net.f[n]], -1)


# --------------------------------------------------------------------------------------------- ways that are no walking
def rays(net, far, up, drop):
    """from the rim of the net straight on: over a sill, down an edge, across a gap. -> rows (from, to, highest point on the way)"""
    g, a, rows = net.g, net.agent, []
    gc, gf, gt = net.gaps
    beside = max(1, int(.7 * a["radius"] / g.cell))              # his shoulders need air too

    def room(c, base, most):
        """the lowest way through a column: -> (row of the gap, or -1; how high one is then; can one pass)"""
        lo, hi = np.searchsorted(gc, c, "left"), np.searchsorted(gc, c, "right")
        pick, best = np.full(len(c), -1), np.full(len(c), BIG)
        for m in range(int((hi - lo).max()) if len(c) else 0):
            q = np.minimum(lo + m, len(gc) - 1)
            b = np.maximum(gf[q], base)
            fits = (lo + m < hi) & (gf[q] <= most) & (gt[q] - b >= a["crouch"]) & (b < best)
            pick[fits], best[fits] = q[fits], b[fits]
        air = (hi == lo) & (c >= 0)                              # nothing at all in this column: one flies over it
        return pick, np.where(pick >= 0, best, base), (pick >= 0) | air
    for d, con in zip(DIRS, net.con):
        s = np.flatnonzero(con < 0)
        c, base, hole = net.col[s], net.f[s], np.zeros(len(s), bool)
        for k in range(1, int(far / g.cell) + 1):
            c, most = _beside(c, g, d), net.f[s] + up
            pick, base, ok = room(c, base, most)
            for o in (-beside, beside):
                ok &= room(_beside(c, g, (d[1] * o, d[0] * o)), base, most)[2]
            hole |= np.where(pick >= 0, gf[pick], -BIG) < np.minimum(net.f[s], base) - a["climb"]
            s, c, base, pick, hole = s[ok], c[ok], base[ok], pick[ok], hole[ok]
            if not len(s):
                break
            t = np.where(pick >= 0, net.place[pick], -1)         # is it a place of the net?
            good = t >= 0
            f = net.f[np.maximum(t, 0)]
            row = good & (base - f <= drop) & ((np.abs(f - net.f[s]) > a["climb"]) | (base > np.maximum(net.f[s], f) + a["climb"]) | hole)
            rows.append(np.c_[s[row], t[row], base[row]])
            s, c, base, hole = s[~good], c[~good], base[~good], hole[~good]
    return np.concatenate(rows) if rows else np.zeros((0, 3))


def _short(side, mid, a, b, most):
    """is piece b nearer to a than most on foot?"""
    best, todo = {a: 0.0}, [(0.0, a)]
    while todo:
        d, n = heapq.heappop(todo)
        if n == b:
            return True
        if d > best[n]:
            continue
        for m in side[n]:
            e = d + math.dist(mid[n], mid[m])
            if e <= most and e < best.get(m, BIG):
                best[m] = e
                heapq.heappush(todo, (e, m))
    return False


def links(net, ents=None, log=print):
    """every way that is no walking -> rows {kind, from, to, rise, both ways, who can}"""
    a, g, ents, near = net.agent, net.g, list(ents or ()), 64.0
    R = rays(net, 2 * a["radius"] + 64 + 4 * g.cell, a["jump"], max(a["drop"], WALL if net.alien else 0))
    s, t, top = R[:, 0].astype(np.int64), R[:, 1].astype(np.int64), R[:, 2]
    A, B = xyz(net, s), xyz(net, t)
    rise, way = B[:, 2] - A[:, 2], np.hypot(*(A - B)[:, :2].T)
    kind = np.where(top > np.maximum(A[:, 2], B[:, 2]) + a["climb"], 0, np.where(np.abs(rise) > a["climb"], 1, 2))
    other = net.nodes[s] != net.nodes[t]
    o = np.lexsort((way + np.abs(rise), kind, ~other))           # between two parts of the net first, then the easy ones
    key = np.floor(np.c_[A, B][o] / 32).astype(np.int64)
    o = o[np.sort(np.unique(key, axis=0, return_index=True)[1])] if len(o) else o
    out, taken = [], {}
    side = [[] for _ in net.polys]
    for (x, y), n in net.sides.items():
        if (y, x) in net.sides:
            side[n].append(net.sides[y, x])
    mid, piece = [net.corners[p].mean(0).tolist() for p in net.polys], {}
    for n, r in enumerate(net.own.tolist()):
        piece.setdefault(r, n)

    def spare(p, q):
        """is there one like it already?"""
        k = [int(v // near) for v in p[:2]]
        return any(math.dist(u, p) < near and math.dist(v, q) < near for x in (-1, 0, 1) for y in (-1, 0, 1) for u, v in taken.get((k[0] + x, k[1] + y), ()))

    def take(p, q):
        for u, v in ((p, q), (q, p)):
            taken.setdefault(tuple(int(x // near) for x in u[:2]), []).append((u, v))

    def put(m, n, **row):
        p, q = xyz(net, m), xyz(net, n)
        w = p + np.linspace(0, 1, 17)[:, None] * (q - p)
        door = next((name for name, _m, c in net.doors if len(c) == 6 and ((w[:, :2] > np.array(c[:2]) - a["radius"]) & (w[:, :2] < np.array(c[3:5]) + a["radius"])).all(1).any() and max(p[2], q[2]) + a["height"] > c[2] and min(p[2], q[2]) < c[5]), None)
        out.append({**row, "door": door, "from": [round(float(x), 1) for x in p], "to": [round(float(x), 1) for x in q], "nodes": (int(net.nodes[m]), int(net.nodes[n]))})
    end = {e.get("targetname"): e for e in ents if e.get("classname") == "node_negotiation_end"}
    for e in ents:                                               # the climbs of the map's own AI
        q = end.get(e.get("target")) if e.get("classname") == "node_negotiation_begin" else None
        if q is None:
            continue
        m, n = snap(net, e["origin"], 64, 64), snap(net, q["origin"], 64, 64)
        if m < 0 or n < 0:
            net.told["off"].append(e["origin"] if m < 0 else q["origin"])
            continue
        net.told["used"] += 1
        take(xyz(net, m).tolist(), xyz(net, n).tolist())
        put(m, n, kind="source climb", rise=round(float(net.f[n] - net.f[m]), 1), both=False, who="cryptid", what=(e.get("kv") or {}).get("animscript", ""))
    A, B, spent = A.tolist(), B.tolist(), 0
    for k in o.tolist():
        p, q = A[k], B[k]
        if spare(p, q):
            continue
        take(p, q)                                               # also when it is not worth it: the next place beside it is not either
        if not other[k] and _short(side, mid, piece[int(net.reg[s[k]])], piece[int(net.reg[t[k]])], max(200.0, 4 * way[k] + 2 * abs(rise[k]))):
            spent += 1
            continue
        up, down = float(top[k] - p[2]), float(top[k] - q[2])    # to climb from this end, to fall on the other
        there, back = down <= a["drop"], down <= a["jump"] and up <= a["drop"]
        what = ("over", "jump up" if back else "drop", "gap")[kind[k]]
        for w in net.windows if what == "over" else ():
            if all(w["clip_mins"][i] - 48 < (p[i] + q[i]) / 2 < w["clip_maxs"][i] + 48 for i in (0, 1)):
                what = "window"
        put(s[k], t[k], kind=what, rise=round(float(rise[k]), 1), both=bool(back), who="zombie" if there else "cryptid", what="")
        if net.alien and not back:                               # up the wall again, only for them
            put(t[k], s[k], kind="wall climb", rise=round(-float(rise[k]), 1), both=False, who="cryptid", what="")
    net.links = out
    log("ways that are no walking: %d (%d looked at, %d of them have a short way round)" % (len(out), len(o), spent))
    return out


# --------------------------------------------------------------------------------------------- the questions
def _steps(net):
    if net.steps is None:
        net.steps = {}
        for q in net.con[:2]:
            m = np.flatnonzero(q >= 0)
            m = m[net.nodes[m] != net.nodes[q[m]]]
            for x, y in {*zip(net.nodes[m].tolist(), net.nodes[q[m]].tolist())}:
                net.steps.setdefault(x, set()).add((y, "walk", -1))
                net.steps.setdefault(y, set()).add((x, "walk", -1))
        for r in net.links:
            x, y = r["nodes"]
            d = next((n for n, q in enumerate(net.doors) if q[0] == r["door"]), -1) if r["door"] else -1
            net.steps.setdefault(x, set()).add((y, r["who"], d))
            if r["both"]:
                net.steps.setdefault(y, set()).add((x, r["who"], d))
    return net.steps


def reach(net, start, shut=(), who=("zombie",), back=False):
    """the nodes one comes to from these; shut = numbers of closed doors, () = all are open; back = the ones one comes from"""
    steps = _steps(net)
    if back:
        turned = {}
        for x, row in steps.items():
            for y, *w in row:
                turned.setdefault(y, set()).add((x, *w))
        steps = turned
    seen = {n for n in start if net.node_door[n] not in shut}
    todo = list(seen)
    while todo:
        for m, w, d in steps.get(todo.pop(), ()):
            if m not in seen and (w == "walk" or w in who) and net.node_door[m] not in shut and d not in shut:
                seen.add(m)
                todo.append(m)
    return seen


def spots(P, wide=160.0, most=12):
    """points -> a few that stand for all: x, y, z, how many"""
    left, out = np.asarray(P, float).reshape(-1, 3), []
    while len(left):
        d = np.linalg.norm(left[:, None] - left[None, :400], axis=2) <= wide
        k = int(d.sum(0).argmax())
        out.append([*(round(float(x)) for x in left[k]), int(d[:, k].sum())])
        left = left[~d[:, k]]
    return sorted(out, key=lambda q: -q[3])[:most]


def clearance(net, clip, cell=2.0, side=176.0, far=40.0):
    """the width of the narrowest place on the way through a hole (axis box of its blocker), on a fine grid; None if nobody gets through.
    The way may turn a corner in the hole: what counts is that it joins two floors that hang together only through it"""
    if len(clip) != 6:
        return None
    lo, hi = np.array(clip[:3], float), np.array(clip[3:], float)
    ax = int(np.argmin((hi - lo)[:2]))                           # one goes through the thin side
    a, b = lo - side, hi + side

    def touch(q):
        with np.errstate(invalid="ignore"):
            return (q[:, 0] < b[0]) & (q[:, 3] > a[0]) & (q[:, 1] < b[1]) & (q[:, 4] > a[1]) & (q[:, 5] > lo[2] - 128) & (q[:, 2] < hi[2] + 128)
    g, h = Grid(a, b, cell), np.flatnonzero(touch(net.hb))
    c, f, t, ok = merge(columns(net.boxes[touch(net.boxes)], net.hulls[h] if isinstance(net.hulls, np.ndarray) else [net.hulls[i] for i in h], net.hb[h], g, net.agent["slope"]))
    ok = kerbs(c, f, t, ok, g, net.agent["climb"], net.agent["height"])
    p = np.stack(g.xy(c), 1)
    k = np.flatnonzero(ok & (t - f >= net.agent["height"]) & (p > a[:2]).all(1) & (p < b[:2]).all(1) & (f > lo[2] - 128) & (f < hi[2]))
    if not len(k):
        return None
    c, f, t, p = c[k], f[k], t[k], p[k]
    con = joined(c, f, t, g, net.agent["climb"], net.agent["height"])
    bad = np.any([q < 0 for q in con], 0) & (np.minimum(p - a[:2], b[:2] - p).min(1) > 1.5 * cell)      # the edge of the cut-out is no wall
    layer = np.where(bad, 1, 0)
    for n in range(2, 66):
        new = shrink(con, bad, n)
        if (new == bad).all():
            break
        layer[new & ~bad] = n
        bad = new
    layer[layer == 0] = 66
    v, inside = p[:, ax], ((p >= lo[:2]) & (p <= hi[:2])).all(1)
    away = np.maximum(np.maximum(lo[:2] - p, p - hi[:2]), 0).max(1) > far

    def through(n):
        free = layer > n
        out = groups(without(con, free & ~inside))               # floors without the hole; those that go on for a while and touch it
        big, meet = set(out[free & ~inside & away].tolist()), {}
        whole = groups(without(con, free))
        for q in con:
            m = np.flatnonzero(free & ~inside & (q >= 0) & inside[q] & free[q])
            for x, y in {*zip(whole[m].tolist(), out[m].tolist())}:
                if y in big:
                    meet.setdefault(x, set()).add(y)
        if any(len(q) > 1 for q in meet.values()):
            return True
        part = groups(without(con, free))
        zone = [set(part[free & q].tolist()) for q in (v < lo[ax] - far, v > hi[ax] + far, (v >= lo[ax]) & (v <= hi[ax]))]
        return bool(zone[0] & zone[1] & zone[2])
    # from wide to narrow, not halving: a slit of 3 units between two boxes beside the hole joins its two sides for a point, and for nobody wider
    return next(((2 * n + 1) * cell for n in range(65, -1, -1) if through(n)), None)


def _spawners(net, ents, goal, lost):
    """every zombie and Cryptid spawner -> which zones it does not come to with all doors open. A zone no player reaches either (lost) is the
    fault of its doorway, not of every spawner of the map"""
    out, seen, whole = [], {}, len([q for q in goal.values() if q])
    for e in ents:
        play = e.get("gameplay") or {}
        cr = e.get("classname") == "script_struct" and play.get("kind") == "cryptid_spawn" and CRYPTID in (e.get("targetname") or "")
        if e.get("role") != "zombie_spawn" and not cr:
            continue
        k = snap(net, e["origin"], 64, 96)
        r = {"id": e["id"], "kind": "cryptid" if cr else "zombie", "at": [round(float(x)) for x in e["origin"]], "zone": (play.get("zone") or "").removesuffix("_zone") or None, "state": "ok", "missing": []}
        if k < 0:
            r["state"] = "off the net"
        else:
            n = int(net.nodes[k]), cr
            if n not in seen:
                to = reach(net, n[:1], who=("zombie", "cryptid") if cr else ("zombie",))
                seen[n] = [net.names[z] for z, q in goal.items() if q and not q & to]
            r["missing"] = seen[n]
            r["state"] = "ok" if not set(seen[n]) - lost else "dead" if len(seen[n]) >= max(1, whole - 1) else "part of the map"
        out.append(r)
    return out


def report(net, nav=None, ents=None, log=print):
    """-> what the tour report says about the net, with the places that have to be repaired"""
    ents, area, n_nodes = list(ents or ()), net.g.cell ** 2, len(net.node_door)
    many = np.bincount(net.nodes)
    who = ("zombie", "cryptid") if net.alien else ("zombie",)
    P = np.array(nav["points"], float).reshape(-1, 3) if nav and nav.get("points") else np.zeros((0, 3))
    at = np.array([snap(net, p, 40, 40) for p in P], np.int64)
    start = {int(net.nodes[k]) for e in ents if e.get("role") == "spawn_player" for k in [snap(net, e["origin"], 64, 96)] if k >= 0} or {int(many.argmax())}
    walk, full, home = reach(net, start, who=()), reach(net, start, who=who), reach(net, start, who=who, back=True)
    is_in = np.isin(np.arange(n_nodes), list(full))
    on, inn, inw = at >= 0, np.zeros(len(P), bool), np.zeros(len(P), bool)
    inn[on], inw[on] = is_in[net.nodes[at[on]]], np.isin(net.nodes[at[on]], list(walk))

    def share(q):
        return round(100 * float(q.mean()), 2) if len(q) else None
    zs, goal = [], {}
    for k, z in enumerate(net.names):
        q = net.nodes[net.zone == k]
        zs.append({"zone": z, "area": int(len(q) * area), "reached_pct": share(is_in[q]) or 0.0})
        q = np.bincount(q, minlength=n_nodes)
        goal[k] = {int(n) for n in np.flatnonzero(q >= .2 * max(1, q.max()))} if q.any() else set()
    isl, by, cut = [], np.argsort(net.nodes, kind="stable"), np.cumsum(many)
    for n in range(n_nodes):                                     # parts nobody comes to, or cannot leave
        if net.node_door[n] < 0 and (n not in full or n not in home):
            q = by[cut[n] - many[n]:cut[n]]
            m = xyz(net, q)
            isl.append({"at": [round(float(x)) for x in m[np.linalg.norm(m - np.median(m, 0), axis=1).argmin()]], "area": int(len(q) * area), "zone": net.names[net.zone[q[0]]], "why": "no way in" if n not in full else "no way back"})
    isl.sort(key=lambda r: -r["area"])
    lost = [z["zone"] for z in zs if z["reached_pct"] < 50]
    sp = _spawners(net, ents, goal, set(lost))
    early = reach(net, start, set(range(len(net.doors))))        # without buying anything
    first = {net.names[net.zone[by[cut[n] - 1]]] for n in start}
    ez = sorted({net.names[z] for z, q in goal.items() if q & early} - first)
    need, gaps = 2 * net.agent["radius"], []
    for n, (name, _m, clip) in enumerate(net.doors):
        w = clearance(net, clip)
        gaps.append({"door": name, "at": [round((clip[i] + clip[i + 3]) / 2) for i in range(3)] if len(clip) == 6 else [], "width": w, "in_net": bool((net.door == n).any()),
                     "state": "closed for zombies" if w is None or w < need else "tight" if w < need + 8 else "ok"})
    whole, broken = groups(net.con), []
    for a, b, h in (nav or {}).get("links", ()):                 # steps of the planning net this one does not make: stairs, kerbs, narrow places
        if h == "walk" and a < b and at[a] >= 0 and at[b] >= 0 and whole[at[a]] != whole[at[b]]:
            broken.append((P[a] + P[b]) / 2)
    kinds = {}
    for r in net.links:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    dead = [r for r in sp if r["state"] != "ok"]
    zomb = sum(r["kind"] == "zombie" for r in dead)
    big = [r for r in isl if r["area"] >= 128 * 128]
    m = net.made
    closed = not (m["double"] or m["slits"] or m["lost"])
    tight = [q["door"] for q in gaps if q["state"] != "ok"]

    def pct(v):
        return "-" if v is None else "%.1f%%" % v

    def places(q):
        return ", ".join("%d %d %d" % tuple(r[:3]) for r in q)
    rows = [("navmesh is closed", closed, "%d pieces, %d corners; %d open seams, %d double sides, %d regions lost" % (len(net.polys), len(net.corners), m["slits"], m["double"], m["lost"])),
            ("navmesh coverage", None if not len(P) else share(inn) >= 90 and not lost, "%s of the play area is on the net and reached (%s on foot), %d of %d zones%s" % (pct(share(inn)), pct(share(inw)), len(zs) - len(lost), len(zs), "; not: " + ", ".join(lost) if lost else "")),
            ("navmesh spawners", None if not sp else not zomb, "%d of %d spawners reach every zone%s%s" % (len(sp) - len(dead), len(sp), " a player reaches" if lost else "", "; %d zombie and %d Cryptid spawners do not" % (zomb, len(dead) - zomb) if dead else "")),
            ("navmesh door gaps", None if not gaps else not tight, "%d doors, narrowest way %g units (a zombie is %g wide)%s" % (len(gaps), min((q["width"] or 0 for q in gaps), default=0), need, "; too narrow: " + ", ".join(tight) if tight else "")),
            ("navmesh islands", None, "%d parts without a way in or back, %d of them bigger than 128 x 128%s" % (len(isl), len(big), ": " + places([r["at"] for r in big[:6]]) if big else "")),
            ("navmesh closed doors", None, "with every door closed the net leads into %s" % (", ".join(ez) or "no other zone")),
            ("navmesh links", None, "%d: %s" % (len(net.links), ", ".join("%s %d" % q for q in sorted(kinds.items(), key=lambda q: -q[1])) or "none")),
            ("navmesh stairs and ledges", None, "%d steps of the walk grid the net does not make%s" % (len(broken), ": " + places(spots(broken, most=6)) if broken else ""))]
    return {"result": "PASS" if all(r[1] is not False for r in rows) else "FAIL", "scope": "offline: made and asked on this PC, never loaded by BO7", "agent": dict(net.agent, cell=net.g.cell),
            "coverage_pct": share(inn), "coverage_on_foot_pct": share(inw), "floor_with_net_pct": share(on), "zones": zs, "pieces": len(net.polys), "corners": len(net.corners), "area": int(len(net.col) * area),
            "watertight": dict(m, ok=closed), "islands": {"count": len(isl), "area": sum(r["area"] for r in isl), "rows": isl[:40]}, "links": {"count": len(net.links), "kinds": kinds, "source_climbs_off_the_net": spots(net.told["off"])},
            "spawners": {"count": len(sp), "ok": len(sp) - len(dead), "zombies": sum(r["kind"] == "zombie" for r in sp), "rows": dead}, "doors": gaps, "early_zones": ez,
            "repair": {"floor_without_net": spots(P[~on]), "floor_nobody_reaches": spots(P[on & ~inn]), "stairs_and_ledges": spots(broken), "dead_spawners": [[*r["at"], r["kind"], r["state"]] for r in dead][:60],
                       "narrow_doors": [[*q["at"], q["door"], q["width"]] for q in gaps if q["state"] != "ok"]},
            "rows": [{"check": a, "ok": b, "found": c} for a, b, c in rows]}


# --------------------------------------------------------------------------------------------- files
def write_obj(net, path):
    """Z up, inches; one object for every zone, every door and the links, so a mistake can be seen and repaired in Blender"""
    group = {}
    for p, k in zip(net.polys, net.of.tolist()):
        group.setdefault("door_" + net.doors[net.door[k]][0] if net.door[k] >= 0 else net.names[net.zone[k]], []).append(p)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# bw_port navmesh: Z up, inches\n" + "".join("v %.3f %.3f %.3f\n" % tuple(c) for c in net.corners.tolist()))
        for k in sorted(group):
            f.write("o %s\n" % k + "".join("f %s\n" % " ".join(str(c + 1) for c in p) for p in group[k]))
        n = len(net.corners)
        for k, r in enumerate(net.links):
            f.write(("" if k else "o links\n") + "v %.3f %.3f %.3f\nv %.3f %.3f %.3f\nl %d %d\n" % (*r["from"], *r["to"], n + 2 * k + 1, n + 2 * k + 2))


CLASS = {1: 0, 3: 1, 2: 2, 6: 3, 4: 4, 12: 5, 8: 6, 9: 7}          # which neighbour tile a jump ends in
HEADER = "<iiiiiIiiiiiiiii3f3f3ff"


def _tree(boxes):
    """the box tree of a Detour tile: [(low, high, piece, or minus the way over it)]"""
    out = []

    def go(q):
        at = len(out)
        out.append(None)
        lo, hi = boxes[q, :3].min(0), boxes[q, 3:].max(0)
        if len(q) == 1:
            out[at] = (*lo, *hi, int(q[0]))
            return
        q = q[np.argsort(boxes[q, int((hi - lo).argmax())], kind="stable")]
        go(q[: len(q) // 2])
        go(q[len(q) // 2:])
        out[at] = (*lo, *hi, at - len(out))
    go(np.arange(len(boxes)))
    return out


def detour(net):
    """-> bytes: 'MSET' 1 (the file of RecastDemo) with one Detour 7 tile for every 512 x 512. Marks of a piece: 1 walk, 2 door, 4 jump, 8 Cryptid;
    area: 1 + zone, 40 + door. All doors closed = leave out mark 2"""
    g, a = net.g, net.agent
    V = np.c_[net.corners[:, 0], net.corners[:, 2], -net.corners[:, 1]].astype(np.float32)
    ox, oz, oy = float(g.x0), -float(g.y0 + g.h * g.cell), float(V[:, 1].min())

    def tile(x, z):
        return min(max(int((x - ox) // TILE), 0), g.w // g.per - 1), min(max(int((z - oz) // TILE), 0), g.h // g.per - 1)
    by, home, hops = {}, [], {}
    for n, p in enumerate(net.polys):
        m = V[p].mean(0)
        t = tile(m[0], m[2])
        home.append((t, len(by.setdefault(t, []))))
        by[t].append(n)
    for r in net.links:
        s, e = ((q[0], q[2], -q[1]) for q in (r["from"], r["to"]))
        hops.setdefault(tile(s[0], s[2]), []).append((s, e, r))
    if not set(hops) <= set(by):
        raise PortError("a jump starts where the net has no piece")
    pb, tb = max(1, int(max(len(q) + len(hops.get(t, ())) for t, q in by.items()) - 1).bit_length()), int(len(by) - 1).bit_length()
    if pb + tb > 22:
        raise PortError("the net is too big for one Detour file")
    out = [struct.pack("<iii", 0x4D534554, 1, len(by)) + struct.pack("<3f2f2i", ox, oy, oz, TILE, TILE, 1 << tb, 1 << pb)]
    for num, t in enumerate(sorted(by, key=lambda t: t[::-1])):
        ids, jump = by[t], hops.get(t, [])
        used = sorted({c for n in ids for c in net.polys[n]})
        at = {c: k for k, c in enumerate(used)}
        if len(used) + 2 * len(jump) >= 0xFFFF:
            raise PortError("too many corners in one tile")
        polys, total, outer, box = [], 0, 0, []
        for n in ids:
            p, nei = net.polys[n][::-1], []                      # Detour goes round the other way
            for c, d in zip(p, p[1:] + p[:1]):
                m = net.sides.get((c, d))                        # the neighbour walks this side in the direction we do now
                u = None if m is None else (home[m][0][0] - t[0], home[m][0][1] - t[1])
                nei.append(0 if m is None else home[m][1] + 1 if u == (0, 0) else 0x8000 | {(1, 0): 0, (0, 1): 2, (-1, 0): 4, (0, -1): 6}[u])
            outer += sum(q >= 0x8000 for q in nei)
            total += len(p)
            k, pad = int(net.of[n]), [0] * (6 - len(p))
            door, zone = int(net.door[k]), int(net.zone[k])
            polys.append(struct.pack("<I6H6HHBB", 0xFFFFFFFF, *(at[c] for c in p), *pad, *nei, *pad, DOOR if door >= 0 else WALK, len(p), min(63, 40 + door) if door >= 0 else 1 + min(zone, 38)))
            q = V[p]
            box.append([*q.min(0), *q.max(0)])
        box = np.array(box)
        lo = np.array([ox + t[0] * TILE, box[:, 1].min(), oz + t[1] * TILE])
        hi = np.array([lo[0] + TILE, box[:, 4].max(), lo[2] + TILE])
        verts, cons = [V[c] for c in used], []
        for k, (s, e, r) in enumerate(jump):
            polys.append(struct.pack("<I6H6HHBB", 0xFFFFFFFF, len(used) + 2 * k, len(used) + 2 * k + 1, *([0] * 10), (JUMP if r["who"] == "zombie" else CLIMB) | (DOOR if r["door"] else 0), 2, 1 << 6))
            verts += [s, e]
            code = int(e[0] >= hi[0]) | int(e[2] >= hi[2]) << 1 | int(e[0] < lo[0]) << 2 | int(e[2] < lo[2]) << 3
            cons.append(struct.pack("<6ffHBBI", *s, *e, a["radius"], len(ids) + k, int(r["both"]), CLASS[code] if code else 0xFF, 1000 + k))
        q = 1 / g.cell
        tree = _tree(np.clip(np.c_[np.floor((box[:, :3] - lo) * q), np.ceil((box[:, 3:] - lo) * q)], 0, 0xFFFF))
        det, tri = [], []
        for n in ids:
            k = len(net.polys[n])
            det.append(struct.pack("<IIBBxx", 0, len(tri), 0, k - 2))
            tri += [bytes((0, j - 1, j, 1 << 2 | (j == 2) | (j == k - 1) << 4)) for j in range(2, k)]
        more = total + 2 * outer + 4 * len(jump)
        d = struct.pack(HEADER, 0x444E4156, 7, *t, 0, 0, len(polys), len(verts), more, len(det), 0, len(tri), len(tree), len(cons), len(ids), a["height"], a["radius"], a["climb"], *lo, *hi, q)
        d += np.array(verts, np.float32).tobytes() + b"".join(polys) + bytes(12 * more) + b"".join(det) + b"".join(tri) + b"".join(struct.pack("<6Hi", *map(int, w)) for w in tree) + b"".join(cons)
        out.append(struct.pack("<Ii", 1 << (pb + tb) | num << pb, len(d)) + d)
    return b"".join(out)


def read_detour(b):
    """the file back -> [{corners, pieces, sides, marks, areas, jumps}] for every tile, all counts checked against the length"""
    if struct.unpack_from("<ii", b, 0) != (0x4D534554, 1):
        raise PortError("no Detour set")
    o, out = 40, []
    for _k in range(struct.unpack_from("<i", b, 8)[0]):
        ref, size = struct.unpack_from("<Ii", b, o)
        d, o = b[o + 8:o + 8 + size], o + 8 + size
        h = struct.unpack_from(HEADER, d, 0)
        pc, nv, nl, nd, ndv, nt, nb, nc = h[6:14]
        if h[0] != 0x444E4156 or h[1] != 7 or not ref or 100 + 12 * nv + 32 * pc + 12 * nl + 12 * nd + 12 * ndv + 4 * nt + 16 * nb + 36 * nc != size:
            raise PortError("a tile of the net is damaged")
        p = [struct.unpack_from("<I6H6HHBB", d, 100 + 12 * nv + 32 * k) for k in range(pc)]
        out.append({"tile": h[2:4], "low": h[18:21], "high": h[21:24], "corners": np.frombuffer(d, np.float32, 3 * nv, 100).reshape(-1, 3), "pieces": [q[1:1 + q[14]] for q in p], "sides": [q[7:7 + q[14]] for q in p],
                    "marks": [q[13] for q in p], "areas": [q[15] & 63 for q in p], "jumps": [struct.unpack_from("<6ffHBBI", d, size - 36 * (nc - k)) for k in range(nc)]})
    if o != len(b):
        raise PortError("the file is longer than its tiles")
    return out


def data(net, rep, name):
    return {"schema": "blackwing_navmesh", "version": "1.0", "map": name, "units": "inches", "up": "z", "note": "for planning and checks; not the walk mesh file of BO7. All doors closed = without the pieces that have a door",
            "corners": [[round(x, 2) for x in c] for c in net.corners.tolist()], "zones": net.names, "doors": [d[0] for d in net.doors],
            "pieces": [{"corners": p, "zone": int(net.zone[k]), "door": int(net.door[k]) if net.door[k] >= 0 else None} for p, k in zip(net.polys, net.of.tolist())],
            "links": [{k: v for k, v in r.items() if k != "nodes"} for r in net.links], "report": rep}


def make(coll, nav=None, ents=None, folder=None, name="map", agent=None, cell=None, log=print):
    """the whole step; folder = None writes nothing -> (net, report)"""
    net = build(coll, nav, ents, agent, cell, log)
    links(net, ents, log)
    rep = report(net, nav, ents, log)
    b = detour(net)
    back = read_detour(b)
    if sum(m in (WALK, DOOR) for t in back for m in t["marks"]) != len(net.polys) or sum(len(t["jumps"]) for t in back) != len(net.links):
        raise PortError("the Detour file does not read back as written")
    if folder:
        os.makedirs(folder, exist_ok=True)
        write_obj(net, os.path.join(folder, "navmesh.obj"))
        with open(os.path.join(folder, "navmesh.bin"), "wb") as f:
            f.write(b)
        S.write(os.path.join(folder, "navmesh.json"), data(net, rep, name))
    return net, rep


WORD = {True: "PASS", False: "FAIL", None: "note"}
HEAD = "\n## Walkable net (navmesh)\n"


def spare(net, nav, ents, rep, keep, log=print):
    """a few spawners on a roof or a ledge no zombie gets off: they are taken out when every zone keeps enough others. More than one in ten is
    no slip, then the finding stays -> (report, ids that went)"""
    rows = [r for r in rep["spawners"]["rows"] if r["kind"] == "zombie"]
    left = {}
    for e in ents:
        if e.get("role") == "zombie_spawn":
            z = (e.get("gameplay") or {}).get("zone")
            left[z] = left.get(z, 0) + (e["id"] not in {r["id"] for r in rows})
    if not rows or not left or len(rows) > .1 * rep["spawners"]["zombies"] or min(left.values()) < keep:
        return rep, set()
    gone = {r["id"] for r in rows}
    rep = report(net, nav, [e for e in ents if e["id"] not in gone], log)
    for q in rep["rows"]:
        if q["check"] == "navmesh spawners":
            q["found"] += "; %d more stood where no zombie gets away and were taken out: %s" % (len(rows), ", ".join("%d %d %d" % tuple(r["at"]) for r in rows[:6]))
    return rep, gone


def take_out(home, ents, gone):
    """these entities leave entities.json and every .map_ents of the folder"""
    import import_sources as IS
    from map_port import mp_source as SRC
    d = S.read(os.path.join(home, "entities.json"))
    at = {(e.get("targetname"), *(round(float(x)) for x in e["origin"])) for e in ents if e["id"] in gone}
    d["entities"] = [e for e in d["entities"] if e["id"] not in gone]
    S.write(os.path.join(home, "entities.json"), d)
    for top, _dirs, files in os.walk(home):
        for f in files:
            if f.endswith(".map_ents"):
                f = os.path.join(top, f)
                with open(f, encoding="utf-8", errors="replace") as h:
                    q = IS.parse_entities(h.read())
                SRC.write_ents(f, [e for e in q if not e.get("origin") or (e.get("targetname"), *(round(float(x)) for x in e["origin"].split())) not in at])


def into(home, agent=None, cell=None, dry=False, log=print, keep=0):
    """a finished map folder (collision.json, entities.json, nav.json) -> navmesh.obj / .bin / .json beside them and the answers in its tour report.
    dry = only the answers. keep = take single dead spawners out, but leave this many in every zone (0 = change nothing).
    -> (report, the row for the map's manifest)"""
    rd = lambda f: S.read(os.path.join(home, f))
    has = lambda f: os.path.isfile(os.path.join(home, f))
    name, nav = os.path.basename(os.path.abspath(home)), rd("nav.json") if has("nav.json") else None
    try:
        net, rep = make(rd("collision.json"), nav, rd("entities.json")["entities"], None if dry else home, name, agent, cell, log)
        if keep and not dry:
            ents = rd("entities.json")["entities"]
            rep, rep_gone = spare(net, nav, ents, rep, keep, log)
            if rep_gone:
                take_out(home, ents, rep_gone)
                rep["taken_out"] = sorted(rep_gone)
                S.write(os.path.join(home, "navmesh.json"), data(net, rep, name))
    except PortError as e:                                       # a map without a floor is a finding, no reason to throw the map away
        rep = {"result": "NOT RUN", "rows": [{"check": "navmesh is closed", "ok": False, "found": str(e)}]}
        net = None
    if not dry and has("tour_report.json"):
        t = rd("tour_report.json")
        t["rows"] = [q for q in t["rows"] if not q["check"].startswith("navmesh ")] + rep["rows"]
        t["navmesh"] = {k: v for k, v in rep.items() if k != "rows"}
        S.write(os.path.join(home, "tour_report.json"), t)
        md = os.path.join(home, "tour_report.md")
        if os.path.isfile(md):
            with open(md, encoding="utf-8") as f:
                old = f.read().split(HEAD)[0].rstrip("\n")
            with open(md, "w", encoding="utf-8", newline="\n") as f:
                f.write(old + "\n" + HEAD + "\n" + "\n".join(text(rep)) + "\n")
    man = {"result": rep["result"], "path": "navmesh.json" if net and not dry else None, "obj": "navmesh.obj" if net and not dry else None, "detour": "navmesh.bin" if net and not dry else None,
           "coverage_pct": rep.get("coverage_pct"), "on_foot_pct": rep.get("coverage_on_foot_pct"), "pieces": len(net.polys) if net else 0, "links": len(net.links) if net else 0,
           "islands": rep["islands"]["count"] if net else 0, "narrow_doors": len(rep["repair"]["narrow_doors"]) if net else 0, "dead_spawners": len(rep["repair"]["dead_spawners"]) if net else 0}
    return rep, man


def text(rep):
    """the report for people: the table, then every place to repair"""
    out = ["**%s** offline. This is no walk mesh file of BO7." % rep["result"], "", "| Check | Result | Found |", "|---|---|---|"]
    out += ["| %s | %s | %s |" % (q["check"], WORD[q["ok"]], q["found"]) for q in rep["rows"]]
    title = {"floor_without_net": "Floor of the walk test without a net (x y z, number of points)", "floor_nobody_reaches": "Net nobody reaches (x y z, number of points)",
             "stairs_and_ledges": "Stairs and ledges the net does not climb (x y z, number)", "dead_spawners": "Spawners that do not reach every zone", "narrow_doors": "Doorways too narrow for a zombie (x y z, door, width)"}
    for k, t in title.items():
        rows = (rep.get("repair") or {}).get(k)
        if rows:
            out += ["", "%s:" % t, ""] + ["- " + " ".join(str(x) for x in r) for r in rows[:30]]
    return out
