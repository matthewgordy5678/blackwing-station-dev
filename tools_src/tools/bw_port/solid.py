"""Simple collision for a map: boxes and convex bodies (planes [nx, ny, nz, d], inside: n*x <= d) from the shapes that count as solid.
A closed convex part becomes that body, a flat convex face a slab behind it, a prop one body of 26 directions unless somebody stands inside,
and what is left small boxes (model_convert.collision_boxes). check() then asks both walkers' floor: is there ground, is the way free?"""
import itertools

import numpy as np

import model_convert as MC

VOXEL, THICK, FLAT = 16.0, 8.0, .5                               # a step of 16 can be walked up (18 is the limit)
FINE, NEAR = 8.0, 128.0                                          # within 128 of a place somebody stands on the small boxes are half as thick
FACE = 1024.0                                                    # a flat face under 32 x 32 is no plate of its own: small boxes do for it
DIRS = np.array([d for d in itertools.product((-1, 0, 1), repeat=3) if any(d)], float)
DIRS /= np.linalg.norm(DIRS, axis=1)[:, None]


def groups(n, f):
    """the smallest corner number of the connected piece every corner belongs to"""
    p = np.arange(n)
    while True:
        m, q = p[f].min(1), p.copy()
        for k in range(f.shape[1]):
            np.minimum.at(q, f[:, k], m)
        q = q[q]
        if (q == p).all():
            return p
        p = q


def split(key):
    """rows with the same key -> list of index arrays"""
    o = np.argsort(key, kind="stable")
    return np.split(o, np.flatnonzero(np.diff(key[o])) + 1) if len(o) else []


def number(rows):
    """equal rows get equal numbers"""
    return np.unique(rows, axis=0, return_inverse=True)[1].reshape(-1)


def outline(q):
    """convex outline of points (x, y) in a plane, counter-clockwise"""
    q = sorted({(round(x, 3), round(y, 3)) for x, y in q})
    if len(q) < 3:
        return q

    def half(p):
        h = []
        for a in p:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (a[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (a[0] - h[-2][0]) <= 1e-6:
                h.pop()
            h.append(a)
        return h[:-1]
    return half(q) + half(q[::-1])


def slab(v, n, area):
    """a flat face with a convex outline -> planes of a plate behind it and its axis box, else None (plain numbers: there are 100,000s)"""
    x, y, z = n
    k = (x * x + y * y) ** .5 if abs(z) < .9 else (z * z + y * y) ** .5
    a = (y / k, -x / k, 0.0) if abs(z) < .9 else (0.0, z / k, -y / k)
    b = (y * a[2] - z * a[1], z * a[0] - x * a[2], x * a[1] - y * a[0])
    d = max(p[0] * x + p[1] * y + p[2] * z for p in v)
    o = outline([(p[0] * a[0] + p[1] * a[1] + p[2] * a[2], p[0] * b[0] + p[1] * b[1] + p[2] * b[2]) for p in v])
    if not 3 <= len(o) <= 24:
        return None
    e = list(zip(o, o[1:] + o[:1]))
    if area < .98 * abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in e)) / 2:
        return None
    P = [(x, y, z, d), (-x, -y, -z, THICK - d)]
    for p, q in e:
        s, c = q[1] - p[1], p[0] - q[0]
        w = (s * s + c * c) ** .5
        s, c = s / w, c / w
        P.append((*(s * a[i] + c * b[i] for i in range(3)), s * p[0] + c * p[1]))
    lo, hi = [min(p[i] for p in v) for i in range(3)], [max(p[i] for p in v) for i in range(3)]
    return np.array(P), [*(lo[i] - max(0, n[i] * THICK) for i in range(3)), *(hi[i] - min(0, n[i] * THICK) for i in range(3))]


def body(v, f, n, area):
    """a closed convex part, or one with a single flat side missing -> planes and axis box, else None"""
    d = (n * v[f[:, 0]]).sum(1)
    k = number(np.c_[(n * 200).round(), (d * 2).round()])
    first = np.unique(k, return_index=True)[1]
    P = np.c_[n[first], d[first]]
    if not 3 < len(P) <= 48 or (v @ P[:, :3].T - P[:, 3]).max() > .6:
        return None
    gap = (n * area[:, None]).sum(0)
    miss = float(np.linalg.norm(gap))
    e = np.sort(np.r_[f[:, :2], f[:, 1:], f[:, ::2]], 1)
    q, c = np.unique(e, axis=0, return_counts=True)
    box = [*v.min(0), *v.max(0)]
    if miss > .02 * area.sum():                                  # open: only a flat lid of modest size may be missing
        rim, up = v[np.unique(q[c == 1])], -gap / miss
        if miss > .3 * area.sum() or not len(rim) or np.ptp(rim @ up) > FLAT:
            return None
        P = np.r_[P, [[*up, float((rim @ up).max())]]]
    if (c == 1).any():                                           # small faces are missing: nothing goes on through them
        P = np.r_[P, box_sides(box)]
    return P, box


def pieces(v, f):
    """one mesh -> (bodies [(planes, axis box)], triangles that are left)"""
    v, f = np.asarray(v, float), np.asarray(f, np.int64).reshape(-1, 3)
    at = number((v * 8).round().astype(np.int64))
    w = np.zeros((at.max() + 1 if len(at) else 0, 3))
    w[at] = v
    f = at[f]
    c = np.cross(w[f[:, 1]] - w[f[:, 0]], w[f[:, 2]] - w[f[:, 0]])
    s = np.linalg.norm(c, axis=1)
    f, c, s = f[s > 1e-3], c[s > 1e-3], s[s > 1e-3]
    n, area, out, rest = c / s[:, None], s / 2, [], []
    if not len(f):
        return out, np.zeros((0, 3, 3))
    part = groups(len(w), f)[f[:, 0]]
    loose = []
    for t in split(part):
        P = body(w[np.unique(f[t])], np.unique(f[t], return_inverse=True)[1].reshape(-1, 3), n[t], area[t]) if 4 <= len(t) <= 400 else None
        if P is None:
            loose.append(t)
        else:
            out.append(P)
    if loose:
        t = np.sort(np.concatenate(loose))
        f, n, area = f[t], n[t], area[t]
        face = number(np.c_[(n * 100).round(), ((n * w[f[:, 0]]).sum(1)).round(), part[t]])
        kc = number(np.c_[np.repeat(face, 3), f.reshape(-1)])    # corners count once per plane, so only neighbours in one plane join
        g = kc.reshape(-1, 3)
        whole = number(groups(kc.max() + 1, g)[g[:, 0]])
        big = (np.bincount(whole, area) >= FACE)[whole]
        rest.append(w[f[~big]])
        for t in split(np.where(big, whole, -1)):
            if not big[t[0]]:
                continue
            m = area[t] @ n[t]
            m = (m / np.linalg.norm(m)).tolist()
            P = slab(w[np.unique(f[t])].tolist(), m, float(area[t].sum()))
            if P is not None:
                out.append(P)
                continue
            wide = area[t] >= FACE                               # an L or a floor with holes: its large triangles are exact plates, only the crumbs are boxes
            for q in t[wide]:
                P = slab(w[f[q]].tolist(), m, float(area[q]))
                out.append(P) if P is not None else rest.append(w[f[q:q + 1]])
            rest.append(w[f[t[~wide]]])
    return out, np.concatenate(rest) if rest else np.zeros((0, 3, 3))


def small(t, side=6 * VOXEL):
    """triangles cut in half until no edge is longer than the sampling of collision_boxes can follow"""
    out = []
    while len(t):
        e = np.linalg.norm(t - np.roll(t, -1, 1), axis=2)
        big = e.max(1) > side
        out.append(t[~big])
        t, k = t[big], e[big].argmax(1)
        i = np.arange(len(t))
        a, b, c = t[i, k], t[i, (k + 1) % 3], t[i, (k + 2) % 3]
        m = (a + b) / 2
        t = np.concatenate([np.stack([a, m, c], 1), np.stack([m, b, c], 1)])
    return np.concatenate(out) if out else t


def near(t, floor):
    """which triangles lie beside a floor place (their middle, in cells of NEAR)"""
    if floor is None or not len(floor) or not len(t):
        return np.zeros(len(t), bool)
    c = np.floor(np.asarray(floor, float)[:, :3] / NEAR).astype(np.int64)
    c = np.unique(np.concatenate([c + d for d in itertools.product((-1, 0, 1), repeat=3)]), axis=0)
    q = np.concatenate([c, np.floor(t.mean(1) / NEAR).astype(np.int64)])
    k = number(q)
    return np.isin(k[len(c):], k[:len(c)])


def corners(P):
    """axis box of a convex body"""
    from import_sources import brush_faces
    q = brush_faces(P)
    return None if q is None else np.r_[q[0].min(0), q[0].max(0)]


def box_sides(b):
    return np.array([[*(-1.0 * (k == q) for q in range(3)), -b[k]] for k in range(3)] + [[*(1.0 * (k == q) for q in range(3)), b[k + 3]] for k in range(3)])


def bounds_of(hulls):
    """axis box of every convex body, not a number where nothing is inside. Straight sides say it themselves, for the rest the corners are worked out"""
    out, size = np.full((len(hulls), 6), np.nan), np.array([len(q) for q in hulls], np.int64)
    for k in np.unique(size).tolist():
        who = np.flatnonzero(size == k)
        P = np.array([hulls[i] for i in who], float).reshape(len(who), k, 4)
        box = np.empty((len(who), 6))
        for ax in range(3):
            for s, c in ((-1, ax), (1, ax + 3)):
                d = np.where(P[:, :, ax] * s > .99999, P[:, :, 3], np.inf).min(1, initial=np.inf)
                box[:, c] = np.where(np.isfinite(d), s * d, np.nan)
        T = np.array(list(itertools.combinations(range(k), 3)), np.int64).reshape(-1, 3)
        rest = np.flatnonzero(np.isnan(box).any(1))
        for s in range(0, len(rest) if len(T) else 0, max(1, int(3e7 / (len(T) * k)) or 1)):
            r = rest[s:s + max(1, int(3e7 / (len(T) * k)) or 1)]
            A, B, C = (P[r][:, T[:, i]] for i in range(3))
            x, y, z = (np.cross(u[..., :3], v[..., :3]) for u, v in ((B, C), (C, A), (A, B)))
            det = (A[..., :3] * x).sum(-1)
            with np.errstate(divide="ignore", invalid="ignore"):
                q = (A[..., 3:] * x + B[..., 3:] * y + C[..., 3:] * z) / np.where(np.abs(det) > 1e-7, det, np.nan)[..., None]
                ok = (np.einsum("nti,nki->ntk", q, P[r][:, :, :3]) <= P[r][:, None, :, 3] + .05).all(-1)
            some = ok.any(1)
            q = np.where(ok[..., None], q, np.nan)[some]
            if len(q):
                box[r[some]] = np.c_[np.nanmin(q, 1), np.nanmax(q, 1)]
        box[np.isnan(box).any(1) | (box[:, 3:] < box[:, :3]).any(1)] = np.nan
        out[who] = box
    return out


class Shapes:
    def __init__(self):
        self.boxes, self.hulls, self.bounds, self.lost, self.movers = [], [], [], 0, {}

    def add(self, P, b=None):
        """planes; b = the axis box, if it is known"""
        P = np.asarray(P, float)
        b = corners(P) if b is None else np.asarray(b, float)
        if b is None:
            self.lost += 1
        elif (np.abs(P[:, :3]).max(1) > .9999).all():
            self.boxes.append(b.tolist())
        else:
            self.hulls.append(P)
            self.bounds.append(b)

    def close(self):
        """a rod or a rail without its two small end faces has only its long sides: such a body would go on through the whole map. Where the corners
        do not say what the axis box says, the box itself closes it -> how many were open"""
        n = 0
        for i, B in enumerate(bounds_of(self.hulls)):
            if not np.abs(B - self.bounds[i]).max() <= 1:
                self.hulls[i] = np.r_[self.hulls[i], box_sides(self.bounds[i])]
                n += 1
        return n

    def hits(self, pts):
        """which points lie inside any shape"""
        o = np.argsort(pts[:, 0])
        p, hit = pts[o], np.zeros(len(pts), bool)
        for B, planes in ((np.array(self.boxes, float).reshape(-1, 6), None), (np.array(self.bounds, float).reshape(-1, 6), self.hulls)):
            lo, hi = np.searchsorted(p[:, 0], B[:, 0], "left"), np.searchsorted(p[:, 0], B[:, 3], "right")
            for i in np.flatnonzero(hi > lo):
                q = p[lo[i]:hi[i]]
                ok = (q[:, 1] >= B[i, 1]) & (q[:, 1] <= B[i, 4]) & (q[:, 2] >= B[i, 2]) & (q[:, 2] <= B[i, 5])
                if planes is not None and ok.any():
                    ok &= (q @ planes[i][:, :3].T <= planes[i][:, 3] + .01).all(1)
                hit[lo[i]:hi[i]] |= ok
        out = np.zeros(len(pts), bool)
        out[o] = hit
        return out


def at_heights(floor, hs):
    return np.concatenate([floor + (0, 0, h) for h in hs])


def make(meshes, floor=None, extra=(), log=print):
    """meshes = import_sources.Mesh list in inches (kind prop / world), floor = places somebody stands on, extra = bodies the source brought
    -> Shapes, {"covered", "blocked"} (shares of the floor places, None without them)"""
    s, rest, moving = Shapes(), [], []
    for P in extra:
        s.add(P)
    people = at_heights(floor, (24, 44, 64)) if floor is not None and len(floor) else None
    if people is not None:
        people = people[np.argsort(people[:, 0])]
    for m in meshes:
        v = np.asarray(m.v, float).reshape(-1, 3)
        if not len(v) or not len(m.f):
            continue
        if m.name.startswith("brushmodel_"):                     # doors, boards, lifts: they go away, so they are no part of the still collision
            moving.append((m.name.split("/")[0][11:], v, m.f))
            continue
        if m.kind == "prop":
            P = np.c_[DIRS, (v @ DIRS.T).max(0) + 1e-3]
            a, b = np.searchsorted(people[:, 0], (v[:, 0].min(), v[:, 0].max())) if people is not None else (0, 0)
            if a == b or not (people[a:b] @ P[:, :3].T <= P[:, 3]).all(1).any():
                s.add(P, np.r_[v.min(0), v.max(0)])
                continue
        out, left = pieces(v, m.f)
        for P, b in out:
            s.add(P, b)
        rest.append(left)
    rest = np.concatenate(rest) if rest else np.zeros((0, 3, 3))
    for k, v, f in moving:
        q = s.movers.setdefault("*" + k, Shapes())
        out, left = pieces(v, f)
        for P, b in out:
            q.add(P, b)
        q.boxes += [[float(x) for x in b] for b in MC.collision_boxes(small(left, 6 * FINE), FINE, 10 ** 9)[0]]
    close = near(rest, floor)
    boxes = MC.collision_boxes(small(rest[~close]), VOXEL, 10 ** 9)[0] + MC.collision_boxes(small(rest[close], 6 * FINE), FINE, 10 ** 9)[0]
    s.boxes += [[float(x) for x in b] for b in boxes]
    ends = sum(q.close() for q in (s, *s.movers.values()))
    log("collision: %d boxes (%d of them small steps for %d triangles), %d convex bodies, %d moving parts, %d open rods closed" % (len(s.boxes), len(boxes), len(rest), len(s.hulls), len(s.movers), ends))
    return s, check(s, floor)


def check(s, floor):
    if floor is None or not len(floor):
        return {"covered": None, "blocked": None}
    k = len(floor)                                               # somebody is 32 wide: on an edge or a slope the ground is beside his middle
    feet = np.concatenate([floor + (x, y, 0) for x in (0, -14, 14) for y in (0, -14, 14)])
    down = at_heights(feet, range(-40, 12, 4))                   # the walk net has cells of 32: on a slope or a kerb its height is the highest in the cell
    ground = np.any([q.hits(down) for q in (s, *s.movers.values())], 0).reshape(-1, k).any(0)
    way = s.hits(at_heights(floor, (24, 44, 64))).reshape(3, k).any(0)
    return {"covered": round(float(ground.mean()), 4), "blocked": round(float(way.mean()), 4)}


def data(s, name, origin, res):
    r = lambda q: [round(float(x), 5) for x in q]
    shapes = lambda s: {"boxes": [[round(float(x), 3) for x in b] for b in s.boxes], "hulls": [[r(q) for q in P] for P in s.hulls]}
    return {"schema": "blackwing_map_collision", "version": "1.0", "map": name, "units": "inches", "up": "z", "origin": origin, "note": "box = min x y z, max x y z; hull = planes nx ny nz d, inside: n*x <= d",
            "movers_note": "doors, boards and lifts where the closed map has them; model = the entity's model key",
            **res, **shapes(s), "movers": [{"model": k, **shapes(q)} for k, q in sorted(s.movers.items())]}
