r"""bo3_solid_map.py (12-04): which floors of an ORIGINAL BO3 map can be walked on, and the solid tiles + zombie paths for BO7 out of them.

  py -3.12 tools\bo3_solid_map.py <maps\zm_theater.glb> --start -176 -1328 79 --box -3000 -2700 -300 2600 3000 800 [--out plan.json] [--png map.png]

Reads the map export of GrayWolf. The result is a plan in BO3 units: {cells: [[x, y, z]], floors: [tile], walls: [tile], ...}.
Only reads BO3, writes only the plan and the picture."""
import argparse, collections, json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo3_map_room_to_ff as R
CELL, VZ = 32, 8
SKIP = ('sky', 'decal', 'light_', 'fog', 'vista', 'curtain_cloth')


def grids(mp, lo, hi, skip=SKIP, log=print):
    """-> floor (a surface that looks up) and full (anything) as [x, y, z] boxes of CELL x CELL x VZ"""
    lo, hi = np.array(lo, float), np.array(hi, float)
    n = np.ceil((hi - lo) / (CELL, CELL, VZ)).astype(int)
    floor, full, cache = np.zeros(n, bool), np.zeros(n, bool), {}
    for k, nd in enumerate(mp.j['nodes']):
        if 'mesh' not in nd:
            continue
        M, name = R.matrix(nd), (nd.get('name') or '').lower()
        if any(s in name for s in skip):
            continue
        for q in mp.j['meshes'][nd['mesh']]['primitives']:
            mt = mp.j['materials'][q['material']].get('name', '').lower() if 'material' in q else ''
            if any(s in mt for s in skip):
                continue
            a = mp.j['accessors'][q['attributes']['POSITION']]
            cs = np.array([[x, y, z] for x in (a['min'][0], a['max'][0]) for y in (a['min'][1], a['max'][1]) for z in (a['min'][2], a['max'][2])]) @ M[:3, :3].T + M[:3, 3]
            if (cs.max(0) < lo).any() or (cs.min(0) > hi).any() or np.ptp(cs, axis=0).max() < 14:
                continue
            key = (q['attributes']['POSITION'], q['indices'])
            if key not in cache:
                cache[key] = (mp.acc(q['attributes']['POSITION']).astype(float), mp.acc(q['indices']).reshape(-1, 3).astype(np.int64))
            v, f = cache[key]
            T = (v @ M[:3, :3].T + M[:3, 3])[f]
            T = T[((T.max(1) >= lo) & (T.min(1) <= hi)).all(1)]
            if not len(T):
                continue
            nr = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
            ar = np.linalg.norm(nr, axis=1)
            T, nr = T[ar > 1e-6], nr[ar > 1e-6] / ar[ar > 1e-6, None]
            up = np.abs(nr[:, 2]) > .6
            e = np.linalg.norm(T - np.roll(T, 1, 1), axis=2).max(1)
            s = np.clip(np.ceil(e / 7), 1, 4000).astype(int)
            for m in np.unique(s):                                             # points on the triangle, at most 7 inches apart
                w = np.flatnonzero(s == m)
                i, j = np.meshgrid(np.arange(m + 1), np.arange(m + 1), indexing='ij')
                o = i + j <= m
                b = np.stack([i[o], j[o], m - i[o] - j[o]], 1) / m
                for c in range(0, len(w), max(1, 3000000 // len(b))):
                    u = w[c:c + max(1, 3000000 // len(b))]
                    P = np.einsum('kb,tbx->tkx', b, T[u])
                    I = np.floor((P - lo) / (CELL, CELL, VZ)).astype(int)
                    ok = ((I >= 0) & (I < n)).all(2)
                    full[tuple(I[ok].T)] = True
                    g = ok & up[u][:, None]
                    floor[tuple(I[g].T)] = True
        if k % 4000 == 0:
            log('  %d / %d' % (k, len(mp.j['nodes'])))
    return floor, full


def walk(floor, full, lo, start, step=24, high=56):
    """flood from the start -> {(i, j): [k ...]} the floors that are reached, k = box of the floor"""
    H, S = int(high // VZ), int(step // VZ)
    nx, ny, nz = floor.shape
    c = np.concatenate([np.zeros((nx, ny, 1), np.int16), np.cumsum(full, 2, dtype=np.int16)], 2)
    top = np.minimum(np.arange(nz) + H + 1, nz)
    low = np.minimum(np.arange(nz) + 3, nz)
    free = floor & ((c[:, :, top] - c[:, :, low]) <= 0)                        # two boxes above the floor may be dirt, then nothing up to the head
    free[:, :, :-1] &= ~free[:, :, 1:]                                         # only the top one of a thick floor
    i, j, k = (np.floor((np.array(start, float) - np.array(lo, float)) / (CELL, CELL, VZ))).astype(int)
    ks = [z for z in range(max(0, k - 4), min(nz, k + 5)) if free[i, j, z]]
    if not ks:
        raise SystemExit('no floor at the start')
    q, seen = collections.deque([(i, j, min(ks, key=lambda z: abs(z - k)))]), set()
    seen.add(q[0])
    while q:
        a, b, z = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            x, y = a + dx, b + dy
            if 0 <= x < nx and 0 <= y < ny:
                h = np.flatnonzero(free[x, y, max(0, z - S):z + S + 1]) + max(0, z - S)
                if len(h):
                    p = (x, y, int(h[np.argmin(np.abs(h - z))]))
                    if p not in seen:
                        seen.add(p)
                        q.append(p)
    return seen, free


# solid pieces the BO7 map has (brushes that were tried with a player): name -> width x, width y, height
# 12-04 live: the big one of Ashes (70 x 151 x 173) does NOT hold a player in its middle. 'C' holds. L = the same C lying on its side
TILES = {'C': (32, 85, 134), 'L': (134, 85, 32)}


def rect(cx, cy, w, d, yaw, X, Y, grow=0.0):
    c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    u, v = (X - cx) * c + (Y - cy) * s, -(X - cx) * s + (Y - cy) * c
    return (np.abs(u) <= w / 2 + grow) & (np.abs(v) <= d / 2 + grow)


def angles_of(n, yaw):
    """pitch, yaw, roll of a piece whose top looks along n and whose long side is turned by yaw"""
    n = n / np.linalg.norm(n)
    f = np.array([np.cos(np.radians(yaw)), np.sin(np.radians(yaw)), 0.0])
    f -= n * (f @ n)
    f /= np.linalg.norm(f)
    l = np.cross(n, f)
    return np.degrees(np.arctan2(-f[2], np.hypot(f[0], f[1]))), np.degrees(np.arctan2(f[1], f[0])), np.degrees(np.arctan2(l[2], n[2]))


def lying(n, yaw):
    """angles of the piece C when it lies: its thin side looks along n, its long side is turned by yaw"""
    n = n / np.linalg.norm(n)
    f = np.array([np.cos(np.radians(yaw)), np.sin(np.radians(yaw)), 0.0])
    f -= n * (f @ n)
    f /= np.linalg.norm(f)
    X, Y, Z = n, np.cross(n, f), -f
    h = np.hypot(X[0], X[1])
    if h < 1e-3:
        return -90.0, np.degrees(np.arctan2(-Y[0], Y[1])), 0.0
    return np.degrees(np.arctan2(-X[2], h)), np.degrees(np.arctan2(X[1], X[0])), np.degrees(np.arctan2(Y[2], Z[2]))


def floors(seen, lo, tol=11.0, log=print):
    """-> [(kind, centre x y z, pitch yaw roll)] pieces whose tops are the floor"""
    S = np.array(sorted(seen, key=lambda p: (p[2], p[0], p[1])))
    P = np.column_stack([lo[0] + (S[:, 0] + .5) * CELL, lo[1] + (S[:, 1] + .5) * CELL, lo[2] + (S[:, 2] + .5) * VZ]).astype(float)
    grid = collections.defaultdict(list)
    for i, (x, y, _z) in enumerate(S):
        grid[x, y].append(i)
    done, out, cells = np.zeros(len(P), bool), [], columns(seen)
    shapes = [('L', 134, 85, 0), ('L', 134, 85, 90), ('C', 32, 85, 0), ('C', 32, 85, 90)]
    order = np.lexsort((P[:, 0], P[:, 1]))
    for i0 in order:
        if done[i0]:
            continue
        a, b = S[i0][:2]
        near = np.array([i for x in range(a - 6, a + 7) for y in range(b - 6, b + 7) for i in grid.get((x, y), ())])
        N, best = P[near], None
        for k, w, d, yaw in shapes:
            W, D = (w, d) if yaw == 0 else (d, w)
            for cx in np.arange(P[i0, 0] - W / 2 + 2, P[i0, 0] + W / 2, 16):
                for cy in np.arange(P[i0, 1] - D / 2 + 2, P[i0, 1] + D / 2, 16):
                    m = rect(cx, cy, w, d, yaw, N[:, 0], N[:, 1], 1)
                    Q, q = N[m], near[m]
                    s = np.abs(Q[:, 2] - P[i0, 2]) < 130
                    Q, q = Q[s], q[s]
                    if len(Q) < 3:
                        g = np.array([0, 0, P[i0, 2]])
                    else:
                        A = np.column_stack([Q[:, 0] - cx, Q[:, 1] - cy, np.ones(len(Q))])
                        g = np.linalg.lstsq(A, Q[:, 2], rcond=None)[0]
                    r = Q[:, 2] - ((Q[:, 0] - cx) * g[0] + (Q[:, 1] - cy) * g[1] + g[2])
                    if np.abs(r).max() > tol or np.hypot(g[0], g[1]) > 1.1:
                        continue
                    v = int((~done[q]).sum())
                    if best is None or v > best[0]:
                        best = (v, k, cx, cy, g, yaw, q)
        if best is None:                                                          # a single step
            done[i0] = True
            out.append(single(cells, lo, tuple(int(v) for v in S[i0])))
            continue
        _v, k, cx, cy, g, yaw, q = best
        done[q] = True
        done[i0] = True
        n = np.array([-g[0], -g[1], 1.0])
        n /= np.linalg.norm(n)
        c = np.array([cx, cy, g[2]]) - n * TILES[k][2] / 2
        out.append(('C', *c, *(lying(n, yaw) if k == 'L' else angles_of(n, yaw))))
    return out


def matrix(p, y, r):
    """Quake angles -> columns forward, left, up"""
    p, y, r = np.radians([p, y, r])
    cp, sp, cy, sy, cr, sr = np.cos(p), np.sin(p), np.cos(y), np.sin(y), np.cos(r), np.sin(r)
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], [-sp, sr * cp, cr * cp]])


class Tops:
    """where is the top of the pieces under a point"""
    def __init__(self, rows):
        self.C = np.array([q[1:4] for q in rows], float)
        self.R = np.array([matrix(*q[4:7]) for q in rows])
        self.H = np.array([TILES[q[0]] for q in rows], float) / 2

    def all(self, x, y, far=110):
        d = np.hypot(self.C[:, 0] - x, self.C[:, 1] - y) < far
        C, R, H = self.C[d], self.R[d], self.H[d]
        if not len(C):
            return np.zeros(0)
        a = np.einsum('nji,nj->ni', R, np.array([x, y, 0.0]) - C)
        b = R[:, 2, :]
        with np.errstate(divide='ignore', invalid='ignore'):
            s, e = (-H - a) / b, (H - a) / b
        flat = np.abs(b) < 1e-6
        out = flat & (np.abs(a) > H)
        s, e = np.where(flat, -1e9, s), np.where(flat, 1e9, e)
        lo_, hi = np.minimum(s, e).max(1), np.maximum(s, e).min(1)
        return hi[(hi > lo_) & ~out.any(1)]

    def at(self, x, y, z, up=40):
        h = self.all(x, y)
        h = h[h < z + up]
        return h.max() if len(h) else None


def slope(cells, p, reach=2):
    """how the floor leans at this cell, out of the cells around it (stairs: up to three boxes from cell to cell) -> units per unit in x and y"""
    S, got, q = int(24 // VZ) + 1, {(0, 0): p[2]}, [(0, 0)]
    for a, b in q:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (a + dx, b + dy)
            if n in got or max(abs(n[0]), abs(n[1])) > reach:
                continue
            k = [z for z in cells.get((p[0] + n[0], p[1] + n[1]), ()) if abs(z - got[a, b]) <= S]
            if k:
                got[n] = min(k, key=lambda z: abs(z - got[a, b]))
                q.append(n)
    if len(got) < 4:
        return np.zeros(2)
    A = np.array([(x * CELL, y * CELL, 1) for x, y in got], float)
    h = np.array(list(got.values()), float) * VZ
    g = np.linalg.lstsq(A, h, rcond=None)[0]
    return g[:2] if np.hypot(*g[:2]) < 1.1 and np.abs(h - A @ g).max() < 15 else np.zeros(2)                 # an edge is no stairs


def single(cells, lo, p, at=None):
    """one small piece for the cell p: leaning like the stairs or flat, turned and pushed so that it stands out of the floor around it as little as possible
    (12-04: flat ones stood up to 35 units out of Kino's stairs, nobody could walk up)"""
    x, y, z = p
    X, Y, Z_ = lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ
    if at is not None:
        X, Y, Z_ = at
    N = np.array([(lo[0] + (a + .5) * CELL, lo[1] + (b + .5) * CELL, lo[2] + (k + .5) * VZ)
                  for a in range(x - 3, x + 4) for b in range(y - 3, y + 4) for k in cells.get((a, b), ())])
    g, best = slope(cells, p), None
    for s in (tuple(g),) if np.hypot(*g) > .3 else ((0.0, 0.0), tuple(g)) if np.hypot(*g) > .05 else ((0.0, 0.0),):      # stairs: never flat, that is a step too high
        n = np.array([-s[0], -s[1], 1.0])
        n /= np.linalg.norm(n)
        for yaw in (0, 90):
            for d in (0, -13, 13, -26, 26):
                cx, cy = (X, Y + d) if yaw == 0 else (X + d, Y)
                top = Z_ + (cx - X) * s[0] + (cy - Y) * s[1]
                m = rect(cx, cy, 32, 85, yaw, N[:, 0], N[:, 1], 14)
                over = top + (N[m, 0] - cx) * s[0] + (N[m, 1] - cy) * s[1] - N[m, 2]
                over = over[(over > 8) & (over < 130)]
                v = (over ** 2).sum() + abs(d) * .1
                if best is None or v < best[0]:
                    best = (v, np.array([cx, cy, top]) - n * TILES['C'][2] / 2, angles_of(n, yaw))
    return ('C', *best[1], *best[2])


def columns(seen):
    c = collections.defaultdict(list)
    for x, y, z in seen:
        c[x, y].append(z)
    return c


def patch(rows, seen, lo, log=print):
    """a small piece for every cell that has nothing under it or stands too deep"""
    T, add, high, cells = Tops(rows), [], 0, columns(seen)
    for x, y, z in sorted(seen):
        X, Y, Z_ = lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ
        h = T.at(X, Y, Z_)
        high += h is not None and h > Z_ + 14
        if h is None or h < Z_ - 14:
            add.append(single(cells, lo, (x, y, z)))
    log('cells without a floor %d, too high %d' % (len(add), high))
    return rows + add


def seams(rows, seen, lo, log=print):
    """stairs: the leaning pieces leave a notch where two of them meet, deep enough to stop a player. A piece goes over every notch, and then once more"""
    cells = columns(seen)
    for turn in range(2):
        T, add = Tops(rows), []
        for x, y, z in sorted(seen):
            for dx, dy in ((1, 0), (0, 1)):
                k = [q for q in cells.get((x + dx, y + dy), ()) if abs(q - z) <= 3]
                if not k:
                    continue
                q = min(k, key=lambda v: abs(v - z))
                g = slope(cells, (x, y, z))
                if abs(g[0] * dx + g[1] * dy) < .3:
                    continue
                for part in (.25, .5, .75):
                    X, Y = lo[0] + (x + .5 + dx * part) * CELL, lo[1] + (y + .5 + dy * part) * CELL
                    Z_ = lo[2] + (z + .5 + (q - z) * part) * VZ
                    h = T.at(X, Y, Z_, 24)
                    if h is None or h < Z_ - 13:
                        add.append(single(cells, lo, (x, y, z), (X, Y, Z_ - 2)))
                        break
        log('notches in the stairs %d' % len(add))
        rows = rows + add
    return rows


def walls(seen, lo, log=print):
    """pieces that stand around the floor, where it ends"""
    col = collections.defaultdict(list)
    for x, y, z in seen:
        col[x, y].append(z)
    need = {}
    for x, y, z in seen:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if not any(z - 8 <= h for h in col.get((x + dx, y + dy), ())) and not col.get((x + dx, y + dy)):
                need.setdefault((x + dx, y + dy), []).append(z)
    items = [(x, y, z) for (x, y), zs in need.items() for z in sorted(set(round(q / 12) * 12 for q in zs))]
    items = [(x, y, z) for x, y, z in items]
    I = np.array(items, float)
    W = np.column_stack([lo[0] + (I[:, 0] + .5) * CELL, lo[1] + (I[:, 1] + .5) * CELL, lo[2] + (I[:, 2] + .5) * VZ])
    R_ = np.array([(lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ) for x, y, z in seen])
    done, out = np.zeros(len(W), bool), []
    for i in range(len(W)):
        if done[i]:
            continue
        c = W[i]
        nw = np.flatnonzero((np.abs(W[:, :2] - c[:2]) < 130).all(1) & (np.abs(W[:, 2] - c[2]) < 60))
        nr = R_[(np.abs(R_[:, :2] - c[:2]) < 130).all(1) & (np.abs(R_[:, 2] - c[2]) < 110)]
        best = None
        for yaw in (0, 90, 45, 135):
            for t in (0, 16, -16, 32, -32):
                for s in (0, 8, -8):
                    e = np.radians(yaw + 90)
                    cx, cy = c[0] + np.cos(e) * t + np.cos(e - np.pi / 2) * s, c[1] + np.sin(e) * t + np.sin(e - np.pi / 2) * s
                    bad = int(rect(cx, cy, 32, 85, yaw, nr[:, 0], nr[:, 1], 2).sum())
                    m = nw[rect(cx, cy, 32, 85, yaw, W[nw, 0], W[nw, 1], 4)]
                    v = int((~done[m]).sum()) - 3 * bad
                    if i in m and (best is None or v > best[0]):
                        best = (v, cx, cy, yaw, m)
        _v, cx, cy, yaw, m = best
        done[m] = True
        out.append(('C', cx, cy, float(np.median(W[m, 2])) - 14 + 67, 0.0, float(yaw), 0.0))
    return out


def top(seen, room=8):
    """a second floor close under another one (a slab under the ground) is no place to stand"""
    S = {}
    for x, y, z in seen:
        S.setdefault((x, y), []).append(z)
    return type(seen)((x, y, z) for x, y, z in seen if not any(0 < q - z < room for q in S[x, y]))


def graph(seen, lo, every=3, big=False):
    """way points for the zombies: every third cell and all joints -> (points, next door numbers)"""
    S = {}
    for x, y, z in seen:
        S.setdefault((x, y), []).append(z)
    pick, owner = [], {}
    level = {(x, y): z[0] for (x, y), z in S.items() if len(z) == 1}
    def wide(p, r):
        return all(abs(level.get((p[0] + i, p[1] + j), -99) - p[2]) <= 2 for i in range(-r, r + 1) for j in range(-r, r + 1))
    for p in sorted(seen):
        if p[0] % every == every // 2 and p[1] % every == every // 2:
            if big and not (p[0] % (3 * every) == every // 2 and p[1] % (3 * every) == every // 2) and wide(p, every + 1):
                continue                                                      # an open flat field: one point for nine
            owner[p] = len(pick)
            pick.append(p)
    q = collections.deque(pick)
    def nb(p):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            h = [z for z in S.get((p[0] + dx, p[1] + dy), ()) if abs(z - p[2]) <= 3]
            if h:
                yield (p[0] + dx, p[1] + dy, min(h, key=lambda z: abs(z - p[2])))
    links = [set() for _ in pick]
    while q:
        p = q.popleft()
        for o in nb(p):
            if o not in owner:
                owner[o] = owner[p]
                q.append(o)
    for p in owner:
        for o in nb(p):
            if o in owner and owner[o] != owner[p]:
                links[owner[p]].add(owner[o])
                links[owner[o]].add(owner[p])
    P = [(lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ) for x, y, z in pick]
    return P, [sorted(l) for l in links]


class Body:
    """does a player's body at a place touch a solid piece (steps up to 18 are fine)"""
    G = np.array([(x, y, z) for x in (-14, 0, 14) for y in (-14, 0, 14) for z in range(20, 70, 8)], float)

    def __init__(self, rows):
        self.C = np.array([q[1:4] for q in rows], float).reshape(-1, 3)
        self.R = np.array([matrix(*q[4:7]) for q in rows]).reshape(-1, 3, 3)
        self.H = np.array([TILES[q[0]] for q in rows], float).reshape(-1, 3) / 2

    def hit(self, p):
        n = np.flatnonzero(np.linalg.norm(self.C - p, axis=1) < 190)
        q = np.einsum('nji,knj->kni', self.R[n], (np.array(p, float) + self.G)[:, None] - self.C[n])
        return bool((np.abs(q) < self.H[n] - .5).all(2).any())


def clear(points, rows, log=print):
    """live 12-04: a point at the edge of a floor can lie in the wall piece beside it; it moves to the nearest free place on the same floor"""
    B, T, out, bad, left = Body(rows), Tops(rows), [], 0, 0
    tries = sorted(((x, y) for x in range(-64, 65, 8) for y in range(-64, 65, 8)), key=lambda o: o[0] ** 2 + o[1] ** 2)
    for p in points:
        n = tuple(p)
        if B.hit(p):
            bad += 1
            for x, y in tries:
                h = T.at(p[0] + x, p[1] + y, p[2], up=14)
                if h is not None and abs(h - p[2]) < 14 and not B.hit((p[0] + x, p[1] + y, h)):
                    n = (p[0] + x, p[1] + y, h)
                    break
            else:
                left += 1
        out.append(n)
    log('way points in a wall %d, still %d' % (bad, left))
    return out


def plan(seen, lo, log=print):
    f = floors(seen, lo, log=log)
    f = seams(patch(f, seen, lo, log), seen, lo, log)
    patch(f, seen, lo, log)
    log('floor pieces %d' % len(f))
    w = walls(seen, lo, log=log)
    log('wall pieces %d' % len(w))
    P, L = graph(seen, lo)
    if len(P) > 1000:                                                         # the script looks through them all: open fields need fewer
        P, L = graph(seen, lo, big=True)
    P = clear(P, f + w, log)
    log('way points %d, alone %d' % (len(P), sum(not l for l in L)))
    rd = lambda r: [r[0]] + [round(float(v), 1) for v in r[1:]]
    return {'format': 'blackwing_solid_map', 'tiles': TILES, 'floors': [rd(r) for r in f], 'walls': [rd(r) for r in w], 'points': [[round(v) for v in p] for p in P], 'links': L}


def guard(seen):
    """the floor guard of the script: {(block x, block y): ["cell,height,how far below it is still fine,...", ...]}, 4 x 4 cells in a block. Heights are from the bottom of the box.
    Stairs: a cell is as high as its highest step, so the lower neighbour counts"""
    S, out = {}, {}
    for x, y, z in seen:
        S.setdefault((x, y), []).append(z)
    for (x, y), zs in sorted(S.items()):
        s = str(x % 4 * 4 + y % 4)
        for z in sorted(zs):
            d = [z - q for a in (-1, 0, 1) for b in (-1, 0, 1) for q in S.get((x + a, y + b), ()) if 0 <= z - q <= 4]
            s += ',%d,%d' % ((z + .5) * VZ, 14 + max(d) * VZ)
        out.setdefault((x // 4, y // 4), []).append(s)
    return out


def picture(seen, free, lo, path, marks=()):
    from PIL import Image, ImageDraw
    nx, ny, nz = free.shape
    im = np.zeros((ny, nx, 3), np.uint8)
    any_ = free.any(2).T
    im[any_] = (50, 50, 60)
    zs = [z for _a, _b, z in seen]
    a, b = min(zs), max(zs)
    for x, y, z in sorted(seen, key=lambda p: p[2]):
        t = (z - a) / max(1, b - a)
        im[y, x] = (int(60 + 195 * t), 200, int(255 - 195 * t))
    g = Image.fromarray(im[::-1]).resize((nx * 6, ny * 6), 0)
    d = ImageDraw.Draw(g)
    for n, x, y in marks:
        X, Y = (x - lo[0]) / CELL * 6, (ny - (y - lo[1]) / CELL) * 6
        d.ellipse((X - 4, Y - 4, X + 4, Y + 4), fill=(255, 0, 0))
        d.text((X + 5, Y - 6), n, fill=(255, 255, 255))
    g.save(path)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('glb')
    ap.add_argument('--start', type=float, nargs=3, required=True)
    ap.add_argument('--box', type=float, nargs=6, required=True)
    ap.add_argument('--grid', default='solid_grid.npz')
    ap.add_argument('--png')
    ap.add_argument('--out')
    o = ap.parse_args()
    lo, hi = o.box[:3], o.box[3:]
    if os.path.isfile(o.grid):
        z = np.load(o.grid); fl, fu = z['fl'], z['fu']
    else:
        fl, fu = grids(R.Map(o.glb), lo, hi)
        np.savez_compressed(o.grid, fl=fl, fu=fu)
    seen, free = walk(fl, fu, lo, o.start)
    print('reached', len(seen), 'of', int(free.sum()), 'floor cells')
    if o.png:
        picture(seen, free, lo, o.png)
    if o.out:
        with open(o.out, 'w', encoding='utf-8') as f:
            json.dump(plan(seen, lo), f)
