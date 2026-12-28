"""The faster light and picture code must give the same bytes as the plain way it replaced (Ghosts build speed, 2026-12-27)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import bo3_map_light as L
import bo3_map_room_to_ff as R


class Mask:
    def free(self, o, d, far):
        return np.arange(len(o)) % 3 != 1


def plain_direct(sc, p, n, lamps, cap=4.0):
    out = np.zeros((len(p), 3), np.float32)
    for l in lamps:
        d = l[:3] - p
        r2 = (d * d).sum(1)
        i = np.flatnonzero(r2 < l[9] ** 2)
        if not len(i):
            continue
        r = np.sqrt(r2[i]) + 1e-6
        u = d[i] / r[:, None]
        c = (u * n[i]).sum(1)
        f = np.clip(c, 0, 1) * np.clip(1 - (r / l[9]) ** 4, 0, 1) ** 2 / np.maximum(r, 12) ** 2
        if l[11] > -1:
            k = u @ l[3:6]
            f = f * np.clip((k - l[11]) / max(l[10] - l[11], 1e-4), 0, 1) ** 2 if l[10] > l[11] else f * (k > l[11])
        j = f * l[6:9].max() > 1e-4
        if not j.any():
            continue
        i, f, u, r = i[j], f[j], u[j], r[j]
        ok = sc.free(p[i] + n[i] * .6, u, r - 2.0)
        e = (f * ok)[:, None] * l[6:9]
        out[i] += np.minimum(e, cap * l[6:9] / l[6:9].max())
    return out


def plain_near(x, c):
    return ((x[:, None] - c[None]) ** 2).sum(2).argmin(1)


def plain_smooth(q, n, w, e, rounds):
    k = np.column_stack([np.round(q.reshape(-1, 3) * 2), np.repeat(np.round(n * 1.6), 3, axis=0)]).astype(np.int32)
    _u, inv = np.unique(k, axis=0, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    a = np.repeat(np.sqrt(w) + 1e-3, 3)
    tot = np.bincount(inv, a)
    x = np.log(e + 1e-3)
    for _ in range(rounds):
        v = np.column_stack([np.bincount(inv, a * np.repeat(x[:, i], 3)) / tot for i in range(3)])
        x = .3 * x + .7 * v[inv].reshape(-1, 3, 3).mean(1)
    return np.maximum(np.exp(x) - 1e-3, 0)


class SameBytes(unittest.TestCase):
    def same(self, a, b):
        self.assertEqual((a.shape, a.dtype), (b.shape, b.dtype))
        self.assertEqual(a.tobytes(), b.tobytes())

    def setUp(self):
        self.rng = g = np.random.default_rng(7)
        self.p = g.uniform(-900, 900, (4000, 3))
        n = g.normal(size=self.p.shape)
        self.n = n / np.linalg.norm(n, axis=1)[:, None]
        z = np.zeros((12, 12))
        z[:, :3] = g.uniform(-900, 900, (12, 3)); z[:, 5] = -1
        z[:, 6:9] = g.uniform(1e3, 1e6, (12, 3)); z[:, 9] = g.uniform(5, 1500, 12)
        z[:, 10] = .9; z[:, 11] = [-2, .4, .95] * 4                       # round lamps, soft spots, hard spots
        self.z = z

    def test_lamps(self):
        for t in (np.float64, np.float32):
            p, n = self.p.astype(t), self.n.astype(t)
            got = L.direct(Mask(), p, n, self.z)
            self.assertTrue(got.any())
            self.same(got, plain_direct(Mask(), p, n, self.z))

    def test_no_lamps_no_points(self):
        self.same(L.direct(Mask(), self.p, self.n, self.z[:0]), np.zeros((len(self.p), 3), np.float32))
        self.same(L.direct(Mask(), self.p[:0], self.n[:0], self.z), np.zeros((0, 3), np.float32))

    def test_near_with_ties(self):
        x = self.rng.integers(-3, 4, (5000, 3)).astype(np.float32)
        c = np.vstack([x[:10], x[:10]])                                  # every colour twice: the first one wins
        k = L.near(x, c)
        self.same(k, plain_near(x, c))
        self.assertLess(k.max(), 10)

    def test_palette_with_empty_groups(self):
        e = np.repeat(self.rng.uniform(0, 5, (9, 3)), 40, 0).astype(np.float32)
        w = np.ones(len(e))
        li = L.Light('none', [0] * 3, [1] * 3, later=True)
        got = li.palette(e, w, 32)
        g = np.random.default_rng(115)
        x = L.Light.space(e); s = x[g.choice(len(x), len(x), p=w / w.sum())]
        c = s[g.choice(len(s), 32, replace=len(s) < 32)]
        for _ in range(20):
            k = plain_near(s, c)
            for j in range(32):
                if (k == j).any():
                    c[j] = s[k == j].mean(0)
        self.same(got, c)

    def test_palette_after_rays(self):
        e = self.rng.uniform(0, 5, (3000, 3)).astype(np.float32)          # light just worked out (rays drawn) and light that was kept: the same colours
        w, kept, fresh = np.ones(len(e)), L.Light('none', [0] * 3, [1] * 3, later=True), L.Light('none', [0] * 3, [1] * 3, later=True)
        L.around(self.n, fresh.rng)
        self.same(kept.palette(e, w, 32), fresh.palette(e, w, 32))

    def test_smooth(self):
        q = self.rng.integers(-6, 7, (3000, 3, 3)) / 2.0
        n, w, e = self.n[:3000], self.rng.uniform(0, 50, 3000), self.rng.uniform(0, 7, (3000, 3))
        self.same(R.smooth_light(q, n, w, e, 4), plain_smooth(q, n, w, e, 4))


if __name__ == '__main__':
    unittest.main()
