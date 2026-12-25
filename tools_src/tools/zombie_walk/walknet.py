"""walknet.py: BO7's own walk net for one of our maps, made from the boxes of its finished floor pack (what a zombie really stands on in the game)
and the walk points of its script. Files only; nothing here was loaded by BO7 yet (12-24).

  py -3.12 -B walknet.py <own maps script .gsc> <map name, like zm_prototype> <its floor pack mod.ff> <new folder> [<name of the net> [<dx,dy,dz>]]

The net stands at the map's place in the world (level.bw_kib_o), as the floor pack does; dx,dy,dz moves it, when the level of its own has the map in
another place (Nacht on zm_bw_nacht: -8192,0,0). Doors are not in the floor pack, so the net runs through them;
the script shuts them with BO7's own obstacles while they stand. Written: walk.asset (three sizes of walker) and walk.json (what was found)."""
import heapq
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = next(p for p in (os.path.join(HERE, "..", "..", "tools"), os.path.join(HERE, ".."), HERE, *sys.path) if os.path.isfile(os.path.join(p, "newmap_codec_navmesh.py")))
WRITER = next((p for p in (HERE, os.path.join(HERE, "..", "nuketown_look_1224"), TOOLS) if os.path.isfile(os.path.join(p, "bo7_nav_write.py"))), HERE)
for _p in (os.path.join(TOOLS, "re"), WRITER, TOOLS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LAYERS = ((0, 15.0, 72.0, 18.0), (5, 24.0, 72.0, 18.0), (4, 55.0, 96.0, 38.0))                     # BO7's number, radius, height, step
NEAR = 48.0                                                                                        # a walk point this near to the net is on it


def shapes(ff):
    """a finished floor pack -> (axis boxes [x0 y0 z0 x1 y1 z1], turned boxes as six planes each), places of the world"""
    from map_port import floor
    flat, turned = [], []
    for c, m, h, e in floor.boxes(ff):
        if (np.abs(np.abs(m) - np.round(np.abs(m))) < 1e-4).all():
            flat.append([*(c - e), *(c + e)])
        else:
            turned.append([[*(s * m[:, a]), float(s * m[:, a] @ c + h[a])] for a in range(3) for s in (1.0, -1.0)])
    return flat, turned


def plan(E, text, name):
    """what the script knows of a map -> dict: place, walk points and links, start, doors (all in places of the world)"""
    from map_port import gate, gsc
    i = gsc.maps_in(text)[name]
    fs = gsc.functions(text)
    part = "\n".join(text[f["start"]:f["end"]] for n, f in fs.items() if n.startswith("bw_m%d_" % i))
    o = gate.vec(part, "bw_kib_o")
    if not o:
        raise ValueError("the script does not say where %s stands" % name)
    P = gate._points(E, part)
    if not P:
        raise ValueError("%s has no walk points in the script" % name)
    names, spots = gate._spots(part)
    return {"o": o, "points": [[a + b for a, b in zip(p, o)] for p, _l in P], "links": [list(q) for _p, q in P], "starts": [[a + b for a, b in zip(p, o)] for p in spots],
            "doors": gate._doors(part), "part": part, "index": i}


def door_box(at, plane, wide, o):
    """the block of one shut opening, as the script makes it: middle and half size"""
    c = [at[0] + o[0], at[1] + o[1], at[2] + o[2] + 34]
    return c, ([wide / 2, 24, 36] if plane else [24, wide / 2, 36])


def openings(part, o):
    """every opening of every door with its full width -> [(door, middle, half size)]"""
    from map_port import gate
    out = []
    for i, _cost, pl, x, y, z, w, _cells, _after in gate.DOOR.findall(part):
        at = [gate._number(q) or 0 for q in (x, y, z)]
        out.append((i, *door_box(at, gate._number(pl) or 0, float(w), o)))
    return out


def along(points, links, every=48.0):
    """the walk points and places on the ways between them: some maps have a point only every 250"""
    P = np.asarray(points, float)
    out = [tuple(p) for p in P.tolist()]
    for i, l in enumerate(links):
        for j in l:
            if 0 <= j < len(P) and (i < j or i not in links[j]):
                d = float(np.linalg.norm(P[j] - P[i]))
                if d > 1000:                                    # a lift: its two ends are joined, nothing is between them
                    continue
                n = int(d // every)
                out += [tuple((P[i] + (P[j] - P[i]) * k / (n + 1)).tolist()) for k in range(1, n + 1)]
    return out


def thin_gaps(NM, c, f, t, ok, g, climb, height, reach=12.0):
    """Joints between two plates of the floor pack: nobody falls into them, a body is 30 wide. -> columns with a small plate in each joint"""
    free = ok & (t - f >= height)
    s, most, out = np.flatnonzero(free), int(reach / g.cell), []

    def floor_at(col, z):
        a, b = np.searchsorted(c, col, "left"), np.searchsorted(c, col, "right")
        best, how = np.full(len(col), np.nan), np.full(len(col), NM.BIG)
        for m in range(int((b - a).max()) if len(col) else 0):
            r = np.minimum(a + m, len(c) - 1)
            d = np.abs(f[r] - z)
            w = (a + m < b) & free[r] & (d <= climb) & (d < how)
            best[w], how[w] = f[r][w], d[w]
        return best
    for d in ((1, 0), (0, 1), (1, 1), (1, -1)):
        q = NM._beside(c[s], g, d)
        rim = s[(q >= 0) & np.isnan(floor_at(q, f[s]))]
        for k in range(2, most + 2):
            if not len(rim):
                break
            z = floor_at(NM._beside(c[rim], g, (d[0] * k, d[1] * k)), f[rim])
            hit = ~np.isnan(z)
            for m in range(1, k):
                h = f[rim][hit] + (z[hit] - f[rim][hit]) * m / k
                out.append((NM._beside(c[rim][hit], g, (d[0] * m, d[1] * m)), (h - 4).astype(np.float32), h.astype(np.float32), np.ones(int(hit.sum()), bool)))
            rim = rim[~hit]
    return [q for q in out if len(q[0])]


def passage(NM, g, col, f, loose, keep, a, b, wide, room=110.0):
    """a way for one body from place a to place b over every floor that is there, however steep: as far from walls as it can. -> cells of the way or None"""
    a, b = np.asarray(a, float), np.asarray(b, float)
    x, y = g.xy(col)
    w = b[:2] - a[:2]
    u = np.clip(((x - a[0]) * w[0] + (y - a[1]) * w[1]) / max(float(w @ w), 1.0), 0, 1)
    d = np.hypot(x - a[0] - u * w[0], y - a[1] - u * w[1])
    z = a[2] + u * (b[2] - a[2])
    here = (d <= room) & (np.abs(f - z) <= 90)
    n = int(here.sum())
    if not n:
        return None
    new = np.cumsum(here) - 1
    back = np.flatnonzero(here)
    con = [np.where(q[here] >= 0, np.where(here[np.maximum(q[here], 0)], new[q[here]], -1), -1) for q in loose]
    edge = np.any([q[here] < 0 for q in loose], 0)                      # beside a wall or a rim
    far, bad = np.full(n, wide + 1), edge
    far[bad] = 0
    for m in range(1, wide + 1):
        bad = NM.shrink(con, bad, m)
        far[bad & (far > wide)] = m
    X, Y, F, K = x[here], y[here], f[here], keep[here]

    def ends(p):
        for only in (K, np.ones(n, bool)):
            q = np.hypot(X - p[0], Y - p[1]) + 2 * np.abs(F - p[2])
            q = np.where(only, q, 1e9)
            if q.min() < NEAR:
                return np.flatnonzero(q <= q.min() + 8)
        return []
    go, to = ends(a), set(int(v) for v in ends(b))
    if not len(go) or not to:
        return None
    cost = 1 + 12.0 * np.maximum(wide - far, 0) / max(wide, 1)
    best, came, todo = np.full(n, 1e18), np.full(n, -1), []
    for s in go:
        best[s] = 0
        todo.append((0.0, int(s)))
    heapq.heapify(todo)
    N = [q.tolist() for q in con]
    while todo:
        c, k = heapq.heappop(todo)
        if c > best[k]:
            continue
        if k in to:
            way = [k]
            while came[way[-1]] >= 0:
                way.append(int(came[way[-1]]))
            return back[way[::-1]]
        for q in N:
            j = q[k]
            if j >= 0:
                e = c + cost[j] + abs(F[j] - F[k]) * .1
                if e < best[j]:
                    best[j], came[j] = e, k
                    heapq.heappush(todo, (e, j))
    return None


def ground(flat, turned, points, cell=None, slope=46.0):
    """the columns of a floor pack: they are the same for all three walkers"""
    from bw_port import navmesh as NM
    from bw_port.solid import bounds_of
    P = np.asarray(points, float).reshape(-1, 3)
    lo, hi = P.min(0) - 300, P.max(0) + 300
    B = np.asarray(flat, float).reshape(-1, 6)
    H = [np.asarray(q, float) for q in turned]
    hb = bounds_of(H)
    size = len(np.unique(np.floor(P[:, :2] / 96), axis=0)) * 96.0 ** 2
    g = NM.Grid(lo, hi, float(cell or next((c for c in (2.0, 4.0) if size / c ** 2 <= 6e6), 8.0)))
    near = [(q[:, 5] > lo[2] - 200) & (q[:, 2] < hi[2] + 200) & (q[:, 3] > lo[0]) & (q[:, 0] < hi[0]) & (q[:, 4] > lo[1]) & (q[:, 1] < hi[1]) for q in (B, hb)]
    return g, NM.columns(B[near[0]], [H[i] for i in np.flatnonzero(near[1])], hb[near[1]], g, slope)


def net_of(earth, points, radius, height, climb, ways=(), log=print):
    """boxes of a floor pack and places somebody walks -> net object of tools/bw_port/navmesh.py (corners, polys). The same steps as its build(), with two
    more: joints between plates are floor, and the grid is 2 units fine, because a way between two rails is only a little wider than a zombie"""
    from bw_port import PortError, navmesh as NM
    g, cols = earth
    P, cell, leaps = np.asarray(points, float).reshape(-1, 3), g.cell, []
    c, f, t, ok = NM.merge(cols)
    more = thin_gaps(NM, c, f, t, ok, g, climb, height)
    if more:
        c, f, t, ok = NM.merge(cols + more)
    ok = NM.kerbs(c, f, t, ok, g, climb, height)
    k = np.flatnonzero((ok | bool(len(ways))) & (t - f >= height))
    if not len(k):
        raise PortError("nobody can stand anywhere on this map")
    col, fl, ce, good = c[k], f[k], t[k], ok[k]
    con = NM.without(NM.joined(col, fl, ce, g, climb, height), good)
    bad, width = np.any([q < 0 for q in con], 0), max(1, int(radius / cell + .3))
    for m in range(1, width):
        bad = NM.shrink(con, bad, m)
    keep = ~bad
    if len(ways):                                                       # places somebody walks, but the rules above left out: too steep, too narrow
        loose = NM.joined(col, fl, ce, g, climb * 1.5, height)
        extra = np.zeros(len(col), bool)
        for a, b in ways:
            w = passage(NM, g, col, fl, loose, keep, a, b, width)
            if w is None:
                leaps.append((list(a), list(b)))
                continue
            for _ in range(2):                                          # the way and the places beside it
                w = np.unique(np.concatenate([w] + [q[w] for q in loose]))
                w = w[w >= 0]
            extra[w] = True
        keep |= extra
        con = [np.where(extra | ((q >= 0) & extra[np.maximum(q, 0)]) | (e >= 0), np.where(e >= 0, e, q), -1) for q, e in zip(loose, con)]
    net = NM.Net()
    net.leaps = leaps
    net.g, net.names = g, ["map"]
    zone = NM._zones(net, col, fl, {"points": P})
    part = NM.groups(NM.without(con, keep))
    many, play = np.bincount(part[keep], minlength=len(col)), np.bincount(part[keep & (zone >= 0)], minlength=len(col))
    whole = play >= .3 * many
    keep &= (play > 0)[part] & (whole[part] | (zone >= 0))
    part = NM.groups(NM.without(con, keep))
    keep &= (np.bincount(part[keep], minlength=len(col)) * cell ** 2 >= 32 * 32)[part]
    if not keep.any():
        raise PortError("no part of the net lies on the floor that is played on")
    new = np.cumsum(keep) - 1
    net.col, net.f, net.c = col[keep], fl[keep], ce[keep]
    net.con = [np.where(q[keep] >= 0, new[q[keep]], -1) for q in NM.without(con, keep)]
    net.corners, net.polys, net.reg, net.own, net.made = NM.pieces(net.col, net.f, net.con, np.zeros(int(keep.sum()), np.int64), g, climb, log)
    net.cell = cell
    return net


def torn(net, points, links):
    """the ways between two walk points that this net does not make -> [(i, j)]"""
    P = np.asarray(points, float)
    on = [net.at(p)[0] for p in P]
    isl, n = [-1] * len(net.R), 0
    for k in range(len(net.R)):
        if isl[k] < 0:
            for j in net.flood(k):
                isl[j] = n
            n += 1
    out = []
    for i, l in enumerate(links):
        for j in l:
            if 0 <= j < len(P) and (i < j or i not in links[j]) and np.linalg.norm(P[j] - P[i]) <= 1000 and (on[i] < 0 or on[j] < 0 or isl[on[i]] != isl[on[j]]):
                out.append((i, j))
    return out


def nets(ff, points, links=None, log=print, cell=None, rounds=2):
    """-> ({layer: rings}, the net of a walking zombie; its .leaps are the ways BO7 needs a jump for)"""
    from bw_port import PortError
    flat, turned = shapes(ff)
    links = links or [[] for _ in points]
    P, out, small = along(points, links), {}, None
    earth = ground(flat, turned, P, cell)
    for layer, radius, height, climb in LAYERS:
        ways, n = [], None
        try:
            for turn in range(rounds + 1):
                n = net_of(earth, P, radius, height, climb, [(points[i], points[j]) for i, j in ways], log=log)
                X = np.asarray(n.corners, np.float32)
                rings = [X[p] for p in n.polys]
                open_ = torn(Walk(rings), points, links)
                more = [w for w in open_ if w not in ways]
                log("radius %g, round %d: %d pieces, %d ways not made, %d of them jumps" % (radius, turn, len(rings), len(open_), len(n.leaps)))
                if not more or turn == rounds or layer == 4:
                    break
                ways += more
        except PortError as e:
            if layer == 0:
                raise
            log("the net for radius %g is left out: %s" % (radius, e))
            continue
        out[layer] = rings
        small = small or n
    return out, small


class Walk:
    """the finished net as BO7 has it: pieces, neighbours; asks it for ways"""

    def __init__(self, rings):
        self.R = [np.asarray(r, float) for r in rings]
        self.mid = np.array([r.mean(0) for r in self.R])
        lo, hi = np.array([r.min(0) for r in self.R]), np.array([r.max(0) for r in self.R])
        self.lo, self.hi = lo, hi
        side = {}
        for k, r in enumerate(rings):
            t = [np.asarray(p, np.float32).tobytes() for p in r]
            for a, b in zip(t, t[1:] + t[:1]):
                side[a, b] = k
        self.next = [[] for _ in rings]
        for (a, b), k in side.items():
            o = side.get((b, a))
            if o is not None:
                self.next[k].append(o)

    def at(self, p, far=NEAR, up=40.0):
        """the piece under or nearest to a place (at most far away along the floor) -> (piece, distance) or (-1, None)"""
        p = np.asarray(p, float)
        d = np.maximum(np.maximum(self.lo[:, :2] - p[:2], p[:2] - self.hi[:, :2]), 0)
        near = np.flatnonzero((np.hypot(d[:, 0], d[:, 1]) <= far) & (self.lo[:, 2] - up <= p[2]) & (self.hi[:, 2] + up >= p[2]))
        best = (-1, None)
        for k in near.tolist():
            q = self.R[k]
            a, b = q[:, :2], np.roll(q[:, :2], -1, 0)
            e, w = b - a, p[:2] - a
            inside = (e[:, 0] * w[:, 1] - e[:, 1] * w[:, 0] >= -1e-6).all()
            if inside:
                dist = 0.0
            else:
                t = np.clip((w * e).sum(1) / np.maximum((e * e).sum(1), 1e-9), 0, 1)
                dist = float(np.hypot(*(w - t[:, None] * e).T).min())
            if dist <= far and (best[0] < 0 or dist < best[1]):
                best = (k, dist)
        return best

    def cut(self, c, h):
        """the pieces an obstacle takes away (BO7 cuts them exactly; here a piece counts as gone when its middle is in it or it is crossed whole)"""
        lo, hi = np.asarray(c, float) - h, np.asarray(c, float) + h
        return set(np.flatnonzero(((self.lo[:, :2] < hi[:2]) & (self.hi[:, :2] > lo[:2])).all(1) & (self.lo[:, 2] < hi[2]) & (self.hi[:, 2] > lo[2] - 8)).tolist())

    def flood(self, start, shut=()):
        seen, todo = {start}, [start]
        while todo:
            for j in self.next[todo.pop()]:
                if j not in seen and j not in shut:
                    seen.add(j)
                    todo.append(j)
        return seen


def judge(net, S):
    """does the net serve this map? -> report with ok and the reasons"""
    P = np.array(S["points"], float)
    at = [net.at(p) for p in P]
    on = [k for k, _d in at]
    st = [net.at(p, 64, 64)[0] for p in S["starts"]]
    st = [k for k in st if k >= 0]
    r = {"points": len(P), "on_the_net": sum(k >= 0 for k in on), "pieces": len(net.R), "starts": len(S["starts"]), "starts_on_the_net": len(st)}
    seen = net.flood(st[0]) if st else set()
    r["reached"] = sum(k in seen for k in on)
    # steps of the walk points the net does not make: both ends on the net, but no way between them inside 6 pieces' reach
    lost = [i for i, k in enumerate(on) if k < 0]
    apart = [i for i, k in enumerate(on) if k >= 0 and k not in seen]
    r["off_the_net"] = [[int(i), *(round(float(v)) for v in P[i] - S["o"])] for i in lost]
    r["not_reached"] = [[int(i), *(round(float(v)) for v in P[i] - S["o"])] for i in apart]
    need = .9                                                           # the rest: tops of crates, other side of a window; a zombie there is carried by the script
    r["ok"] = bool(st) and r["reached"] >= need * len(P)
    r["why"] = None if r["ok"] else "no start place on the net" if not st else "%d of %d walk points are reached on the net" % (r["reached"], len(P))
    return r


def main(a):
    if len(a) not in (4, 5, 6):
        print(__doc__)
        return 2
    script, name, ff, folder = a[:4]
    import bo7_nav_write as W
    from map_port import env as V
    E = V.Env()
    S = plan(E, V.read(script), name)
    os.makedirs(folder)
    L, _n = nets(ff, S["points"], S["links"])
    move = np.array([float(v) for v in a[5].split(",")], np.float32) if len(a) == 6 else np.zeros(3, np.float32)
    b = W.asset({k: [q + move for q in v] for k, v in L.items()}, a[4] if len(a) > 4 else "kmod_" + os.path.basename(os.path.dirname(os.path.abspath(ff))) + "_nav")
    rows, bad = W.report(b)
    with open(os.path.join(folder, "walk.asset"), "xb") as f:
        f.write(b)
    r = judge(Walk(L[0]), S)
    r.update(map=name, moved=move.tolist(), floor=ff, bytes=len(b), nets=rows, faults=bad, level="offline only, never loaded in BO7")
    with open(os.path.join(folder, "walk.json"), "w", encoding="utf-8") as f:
        json.dump(r, f, indent=1, default=lambda v: v.item() if hasattr(v, "item") else str(v))
    print(json.dumps({k: v for k, v in r.items() if k not in ("off_the_net", "not_reached")}, indent=1, default=lambda v: v.item() if hasattr(v, "item") else str(v)))
    print("off the net:", r["off_the_net"][:20])
    print("not reached:", r["not_reached"][:20])
    return 0 if r["ok"] and not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
