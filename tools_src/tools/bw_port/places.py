"""Where a machine may stand (owner, 12-24: "some of the perks need to be moved, you can clearly see how they are in the way"). The squares of the
scaffold only know "something is behind it": a tunnel mouth with a railing, the foot of the stairs and a shop door all passed. Here the real shapes
are asked: a flat wall behind the whole back and up to its height, the machine turned the way the wall looks, level floor in front with nothing
standing on it, room to walk past, and nothing the map names as a door, a tunnel or a stop within reach. A park has hardly any walls: there the
edge of the floor will do (rims), the machine looks to the open side and nobody can walk behind it. Offline, numpy only."""
import math
import re

import numpy as np

THIN = re.compile(r"cutout|leaf|leaves|foliage|tree_|bush|curtain|fence_picket|glass|water|sky", re.I)      # no wall to lean on
DEEP, LANE, SIDE, FAR = 19.0, 120.0, 34.0, 84.0                             # the middle of a machine in front of the wall; free floor in front of the player who buys; half of it across; wall to floor


class Walls:
    """steep triangles in squares of 128, asked with level rays"""
    S = 128.0

    def __init__(self, meshes):
        t, solid = [], []
        for m in meshes:
            if not len(m.f) or "clip" in str(m.name).lower():     # what nobody sees keeps people off, but it is no wall to lean on: a machine may stand behind it
                continue
            v, f = np.asarray(m.v, float), np.asarray(m.f, int)
            q = v[f]
            n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
            k = np.linalg.norm(n, axis=1)
            ok = (k > 1e-6) & (np.abs(n[:, 2]) < .5 * np.maximum(k, 1e-9))
            t.append(q[ok])
            solid.append(np.full(int(ok.sum()), not THIN.search(str(m.name))))
        self.t = np.concatenate(t) if t else np.zeros((0, 3, 3))
        self.solid = np.concatenate(solid) if solid else np.zeros(0, bool)
        self.at, self.seen = {}, {}
        lo, hi = np.floor(self.t[:, :, :2].min(1) / self.S).astype(int), np.floor(self.t[:, :, :2].max(1) / self.S).astype(int)
        for i, (a, b) in enumerate(zip(lo, hi)):
            if (b - a).max() > 200:
                continue
            for x in range(a[0], b[0] + 1):
                for y in range(a[1], b[1] + 1):
                    self.at.setdefault((x, y), []).append(i)

    def near(self, p, far):
        a, b = np.floor((np.asarray(p[:2]) - far) / self.S).astype(int), np.floor((np.asarray(p[:2]) + far) / self.S).astype(int)
        s = {i for x in range(a[0], b[0] + 1) for y in range(a[1], b[1] + 1) for i in self.at.get((x, y), ())}
        return np.fromiter(s, int, len(s))

    def cast(self, P, d, which, far):
        """rays from the points P the same way d -> (how far or inf, the triangle) for each"""
        if not len(which):
            return np.full(len(P), np.inf), np.full(len(P), -1)
        a, b, c = (self.t[which, i] for i in range(3))
        e1, e2 = b - a, c - a
        h = np.cross(np.asarray(d, float), e2)
        det = (e1 * h).sum(1)
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        s = np.asarray(P, float)[:, None] - a[None]
        u = (s * h[None]).sum(2) * inv
        q = np.cross(s, e1[None])
        v = (q @ np.asarray(d, float)) * inv
        t = (q * e2[None]).sum(2) * inv
        t = np.where(ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > 1e-3) & (t < far), t, np.inf)
        i = t.argmin(1)
        r = t[np.arange(len(P)), i]
        return r, np.where(np.isfinite(r), which[i], -1)


    def behind(self, x, y, z):
        """the shapes near a place and the nearest solid wall in sixteen directions; asked once, the machines of every size stand on the same places"""
        if (x, y, z) not in self.seen:
            near, best = self.near((x, y), 96), None
            if self.solid[near].any():
                for k in range(16):
                    r, i = self.cast([(x, y, z + 50)], (math.cos(k * math.pi / 8), math.sin(k * math.pi / 8), 0), near, FAR + 20)
                    if np.isfinite(r[0]) and self.solid[i[0]] and (best is None or r[0] < best[0]):
                        best = r[0], i[0]
            self.seen[x, y, z] = near, best
        return self.seen[x, y, z]


WHY = {}                                                        # the last search: how many places failed at what


def spots(g, nodes, walls, keep=(), half=24.0, high=112.0):
    """nodes = places both walkers accept. keep = [(x, y, z, r)]. -> [(node, yaw to the room, [x, y, z])]"""
    out, up = [], np.array([14.0, high * .5, high - 6.0])
    good = set(nodes)
    WHY.clear()
    no = lambda w: WHY.__setitem__(w, WHY.get(w, 0) + 1)
    for n in sorted(good):
        x, y, z = g.xyz(n)
        if any(math.hypot(x - q[0], y - q[1]) < q[3] and abs(z - q[2]) < 200 for q in keep) or (g.roof[n] is not None and g.roof[n] < z + high + 6):
            no("door, tunnel or low roof")
            continue
        near, best = walls.behind(x, y, z)
        if not len(near):
            no("no shape near")
            continue
        if best is None:
            no("no wall")
            continue
        a = walls.t[best[1]]
        w = np.cross(a[1] - a[0], a[2] - a[0])[:2]
        w = w / np.linalg.norm(w)
        if (w @ (np.array([x, y]) - a[0, :2])) < 0:              # out of the wall, to where one stands
            w = -w
        side = np.array([-w[1], w[0]])
        # the wall behind the whole back, flat
        P = np.array([[*(np.array([x, y]) + side * s), z + h] for s in (-half, 0, half) for h in up])
        r, i = walls.cast(P, (*-w, 0), near, 90)
        if not np.isfinite(r).all() or not walls.solid[i].all() or np.ptp(r) > 6 or r.min() > FAR:
            no("wall not flat")
            continue
        at = np.array([x, y]) - w * (r.min() - DEEP)
        yaw = math.degrees(math.atan2(w[1], w[0])) % 360
        if any(math.hypot(at[0] - q[0], at[1] - q[1]) < q[3] and abs(z - q[2]) < 200 for q in keep):
            no("door, tunnel")
            continue
        # the floor under it and the lane in front of it: level, known to both walkers
        z0, ok = z, True
        wide = max(half + 10, SIDE)
        off = max(DEEP + 22, r.min())                            # where the floor of the player begins
        for f in np.arange(off, off + LANE - 30, 22):
            for s in np.arange(-wide, wide + 1, wide / 2):
                q = at + w * (f - DEEP) + side * s
                m = g.near((q[0], q[1], z), reach=0, up=40)
                if m is None or m not in good or abs(g.at[m][2] - z0) > 10:
                    ok = False
                    break
            if not ok:
                break
        if not ok:
            no("floor")
            continue
        # nothing stands in front of it, thin things count too
        P = np.array([[*(at + side * s), z + h] for s in (-half, 0, half) for h in (30.0, 60.0, high - 20)])
        r, _i = walls.cast(P, (*w, 0), walls.near(at + w * 60, 110), LANE)
        if np.isfinite(r).any():
            no("in front")
            continue
        out.append((n, round(yaw, 1), [round(float(at[0]), 1), round(float(at[1]), 1), z]))
    return out


def rims(g, nodes, walls, keep=(), half=24.0, high=112.0, back=96.0):
    """places at the edge of the floor: behind the machine nobody walks, in front of it all is open. The same rows as spots"""
    out, good = [], set(nodes)
    at = np.array([g.xyz(n) for n in sorted(good)]) if good else np.zeros((0, 3))
    box = {}
    for i, q in enumerate(at):
        box.setdefault((int(q[0] // 256), int(q[1] // 256)), []).append(i)

    def there(q, z, up):
        m = g.near((q[0], q[1], z), reach=0, up=up)
        return m if m in good else None

    for n in sorted(good):
        x, y, z = g.xyz(n)
        if g.roof[n] is not None and g.roof[n] < z + high + 6 or any(math.hypot(x - q[0], y - q[1]) < q[3] + half and abs(z - q[2]) < 200 for q in keep):
            continue
        i = [k for a in (-1, 0, 1) for b in (-1, 0, 1) for k in box.get((int(x // 256) + a, int(y // 256) + b), ())]
        d = at[i][:, :2] - (x, y)
        d = d[(np.hypot(*d.T) < 200) & (np.abs(at[i][:, 2] - z) < 60)]
        w = d.mean(0) if len(d) else np.zeros(2)
        k = np.linalg.norm(w)
        if k < 50:                                               # floor all round: not the edge (a straight edge gives 85)
            continue
        w = w / k
        side, here = np.array([-w[1], w[0]]), np.array([x, y])
        if any(there(here - w * b + side * s, z, 72) is not None for b in np.arange(40, back + 1, 28) for s in (-half - 8, 0, half + 8)):
            continue
        mid, wide, ok = here - w * 6, max(half + 14, SIDE), True
        for f in np.arange(DEEP + 6, LANE + 41, 22):
            for s in np.arange(-wide, wide + 1, wide / 2):
                q = mid + w * f + side * s
                m = there(q, z, 40)
                if m is None or abs(g.at[m][2] - z) > (6 if f < 70 else 16):
                    ok = False
                    break
            if not ok:
                break
        if not ok:
            continue
        # nothing sticks in it: from the lane to its back, thin things count too
        P = np.array([[*(mid + w * 110 + side * s), z + h] for s in (-half - 6, -half / 2, half / 2, half + 6) for h in (30.0, 60.0, high - 10)])
        r, _i = walls.cast(P, (*-w, 0), walls.near(mid + w * 40, 140), 110 + DEEP - 3)
        if np.isfinite(r).any():
            continue
        out.append((n, round(math.degrees(math.atan2(w[1], w[0])) % 360, 1), [round(float(mid[0]), 1), round(float(mid[1]), 1), z]))
    return out


def hang(rows, walls, far=60.0):
    """the same places for something that hangs on a wall or a fence: moved back until it touches what one sees there, 40 to 60 over the floor.
    Places with nothing behind them within reach of a hand fall out"""
    out = []
    for n, yaw, (x, y, z) in rows:
        w = np.array([math.cos(math.radians(yaw)), math.sin(math.radians(yaw))])
        side = np.array([-w[1], w[0]])
        r, _i = walls.cast(np.array([[*(np.array([x, y]) + side * s), z + h] for s in (-14, 14) for h in (42.0, 58.0)]), (*-w, 0), walls.near((x, y), far + 20), far)
        if np.isfinite(r).all() and np.ptp(r) < 12:
            at = np.array([x, y]) - w * (r.min() - 2)
            out.append((n, yaw, [round(float(at[0]), 1), round(float(at[1]), 1), z]))
    return out
