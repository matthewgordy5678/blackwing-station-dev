r"""relic_heads.py - draws the tier heads (skulls) for the relic page. Our own art: a small ray-marched 3D shape, no game files.
    py -3.12 tools\relic_heads.py            -> data\relics\art\bw_head_<doomed|eternal>_<off|on>.png (512 x 512, clear background)
"""
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "relics", "art")
N = 512


def ln(v):
    return np.sqrt((v * v).sum(-1))


def ell(p, c, r):
    q = (p - np.array(c)) / np.array(r)
    k = ln(q)
    return (k - 1.0) * min(r)


def cap(p, a, b, ra, rb=None):
    a, b = np.array(a, float), np.array(b, float)
    rb = ra if rb is None else rb
    ba = b - a
    h = np.clip(((p - a) @ ba) / (ba @ ba), 0, 1)
    return ln(p - a - h[..., None] * ba) - (ra + (rb - ra) * h)


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


def scene(p, kind):
    """-> distance, material 0 bone / 1 metal"""
    q = p.copy()
    q[..., 0] = np.abs(q[..., 0])
    d = ell(q, (0, .30, -.12), (.66, .64, .74))                           # skull cap
    d = smin(d, ell(q, (0, .0, .22), (.46, .42, .40)), .16)                # face
    d = smin(d, cap(q, (.16, .16, .60), (.50, .18, .36), .085), .07)        # brow
    d = smin(d, cap(q, (.22, -.17, .55), (.55, -.04, .15), .085, .06), .07)  # cheek bone
    d = smin(d, cap(q, (0, -.02, .64), (0, .12, .62), .05), .05)            # nose bridge
    d = smin(d, ell(q, (0, -.33, .40), (.27, .15, .24)), .07)               # upper jaw
    d = smax(d, -ell(q, (.245, .035, .66), (.165, .145, .30)), .035)        # eye
    d = smax(d, -cap(q, (.0, -.05, .68), (.060, -.20, .64), .050, .062), .025)  # nose
    d = smax(d, -ell(q, (.60, .06, .06), (.10, .16, .20)), .06)            # temple
    d = smax(d, -ell(q, (.40, -.31, .42), (.10, .12, .20)), .05)             # under the cheek
    jaw = cap(q, (.0, -.80, .40), (.24, -.74, .34), .085)
    jaw = smin(jaw, cap(q, (.24, -.74, .34), (.50, -.08, -.02), .075, .065), .05)
    jaw = smin(jaw, ell(q, (0, -.68, .42), (.22, .10, .12)), .05)
    d = np.minimum(d, jaw)
    for i in range(4):                                                       # teeth
        x = .035 + i * .066
        z = .605 - .9 * x * x * 1.5
        up = ell(q, (x, -.450 + .008 * (i % 2), z), (.032, .078 - .006 * (i % 3), .040))
        lo = ell(q, (x, -.608 - .007 * (i % 2), z - .035), (.030, .064 + .006 * (i % 2), .036))
        if i == 2:
            up = np.where(p[..., 0] > 0, up + .05, up)                       # a missing tooth
        if i == 1:
            lo = np.where(p[..., 0] < 0, lo + .05, lo)
        d = np.minimum(d, np.minimum(up, lo))
    crack = cap(p, (.10, .88, .30), (.20, .62, .48), .012)
    crack = np.minimum(crack, cap(p, (.20, .62, .48), (.10, .45, .57), .012))
    crack = np.minimum(crack, cap(p, (.20, .62, .48), (.33, .50, .50), .010))
    d = smax(d, -crack, .02)
    if kind == "doomed":                                                     # horns and an iron band
        pts = [((.50, .60, .02), .135), ((.74, .74, -.06), .125), ((.93, .58, -.04), .11), ((.97, .30, .06), .092), ((.86, .08, .20), .07),
               ((.72, .04, .34), .045), ((.64, .14, .44), .012)]
        h = np.full(p.shape[:-1], 9.0)
        for (a, ra), (b, rb) in zip(pts, pts[1:]):
            h = smin(h, cap(q, a, b, ra, rb), .035)
        h = h + .011 * np.sin(np.arctan2(q[..., 1] - .36, q[..., 0] - .70) * 24)
        m = np.maximum(np.abs(ell(p, (0, .30, -.12), (.70, .68, .78))) - .03, np.abs(p[..., 1] - .48 - .10 * p[..., 2]) - .055)
        m = np.minimum(m, ell(q, (0, .55, .64), (.085, .11, .06)))
        m = np.minimum(m, h + .0)
    elif kind == "kyber":                                                    # crystals growing out of the cap (middle head)
        m = np.full(p.shape[:-1], 9.0)
        for bx, by, bz, tx, ty, tz, w in ((0, .80, .12, .02, 1.60, .10, .14), (.22, .78, .02, .31, 1.42, .02, .11), (-.21, .78, .05, -.29, 1.47, .08, .115),
                                          (.42, .66, -.02, .57, 1.18, -.04, .095), (-.42, .66, -.02, -.60, 1.12, .0, .10), (.12, .82, .34, .16, 1.20, .42, .08),
                                          (-.12, .84, .32, -.17, 1.12, .44, .075), (.56, .50, -.05, .74, .88, .0, .065), (-.56, .50, -.05, -.75, .82, .02, .065)):
            a, b = np.array((bx, by, bz)), np.array((tx, ty, tz))
            ax = (b - a) / ln(b - a)
            e1 = np.cross(ax, (0, 0, 1.0)); e1 /= ln(e1)
            e2 = np.cross(ax, e1)
            v = p - a
            h = v @ ax / ln(b - a)
            x1, x2 = v @ e1, v @ e2
            hexa = np.maximum(np.abs(x1), np.maximum(np.abs(.5 * x1 + .866 * x2), np.abs(.5 * x1 - .866 * x2)))
            rad = w * np.clip(np.minimum(1.0, (1.0 - h) / .38), 0, 1)
            m = np.minimum(m, np.maximum((hexa - rad) * .80, np.maximum(-.25 - h, h - 1.0) * ln(b - a)))
        band = np.maximum(np.abs(ell(p, (0, .30, -.12), (.70, .68, .78))) - .028, np.abs(p[..., 1] - .50 - .10 * p[..., 2]) - .05)
        m = np.minimum(m, np.minimum(band, ell(q, (0, .56, .64), (.075, .12, .07))))
    else:                                                                    # halo of spikes + a crown ring
        ang = np.arctan2(p[..., 0], p[..., 1] - .25)
        s = np.pi / 8
        a = (ang + s / 2) % s - s / 2
        r = np.hypot(p[..., 0], p[..., 1] - .25)
        g = np.stack([r * np.sin(a), r * np.cos(a), p[..., 2] + .30], -1)
        m = cap(g, (0, .78, 0), (0, .97, 0), .042, .006)
        m = np.minimum(m, np.hypot(r - .76, p[..., 2] + .30) - .038)
        m = np.minimum(m, np.hypot(r - .85, p[..., 2] + .30) - .014)
        t = cap(q, (0, .50, .66), (0, .78, .60), .035, .02)
        t = np.minimum(t, ell(p, (0, .55, .645), (.06, .09, .05)))
        band = np.maximum(np.abs(ell(p, (0, .30, -.12), (.69, .67, .77))) - .024, np.abs(p[..., 1] - .52 - .12 * p[..., 2]) - .04)
        m = np.minimum(np.minimum(m, t), band)
    return np.minimum(d, m), (m < d)


def noise(p, f):
    v = np.zeros(p.shape[:-1])
    amp = .5
    for i in range(5):
        a = p * f
        v += amp * np.sin(a[..., 0] * 1.7 + 2.1 * np.sin(a[..., 1] * 1.3 + i)) * np.sin(a[..., 1] * 1.9 + 1.7 * np.sin(a[..., 2] * 1.1 + 2 * i)) \
            * np.sin(a[..., 2] * 1.5 + 1.3 * np.sin(a[..., 0] * 1.2 + 3 * i))
        f *= 2.03
        amp *= .55
    return v


_RS = np.random.RandomState(7)
_PERM = _RS.permutation(4096)
_VAL = _RS.rand(4096)


def vn(p):
    """plain 3D value noise 0..1"""
    i = np.floor(p).astype(int)
    f = p - i
    f = f * f * (3 - 2 * f)

    def h(a, b, c):
        return _VAL[_PERM[(_PERM[(_PERM[(i[..., 0] + a) & 4095] + i[..., 1] + b) & 4095] + i[..., 2] + c) & 4095]]
    x, y, z = f[..., 0], f[..., 1], f[..., 2]
    lo = (h(0, 0, 0) * (1 - x) + h(1, 0, 0) * x) * (1 - y) + (h(0, 1, 0) * (1 - x) + h(1, 1, 0) * x) * y
    hi = (h(0, 0, 1) * (1 - x) + h(1, 0, 1) * x) * (1 - y) + (h(0, 1, 1) * (1 - x) + h(1, 1, 1) * x) * y
    return lo * (1 - z) + hi * z


def fbm(p, f, o=5):
    v, a, t = 0, .5, 0
    for k in range(o):
        v = v + a * vn(p * f + 17.3 * k)
        t += a
        f, a = f * 2.07, a * .55
    return v / t


def cracks(p):
    """thin dark lines 0..1"""
    w = p + .10 * np.stack([fbm(p + 3, 7., 3), fbm(p + 8, 7., 3), fbm(p + 13, 7., 3)], -1)
    a = np.abs(fbm(w, 2.6, 2) - .5)
    return np.clip(1 - a / .011, 0, 1) * np.clip((fbm(p + 21, 2., 2) - .42) * 7, 0, 1)


def relief(p):
    pits = np.clip(.40 - vn(p * 15 + 5), 0, 1) * 1.8
    return .050 * fbm(p, 7., 5) + .014 * fbm(p + 9, 38., 3) - .020 * pits - .016 * cracks(p)


def render(kind, on):
    S = N * 2
    y, x = np.mgrid[0:S, 0:S]
    u = (x + .5) / S * 2 - 1
    v = 1 - (y + .5) / S * 2
    ext = 1.20 if kind == "eternal" else 1.28
    cy = .25 if kind == "eternal" else (.36 if kind == "kyber" else .28)
    yaw, pit = {"doomed": -.30, "eternal": .30}.get(kind, 0.0), .05
    Ry = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
    Rx = np.array([[1, 0, 0], [0, np.cos(pit), -np.sin(pit)], [0, np.sin(pit), np.cos(pit)]])
    R = Ry @ Rx
    o = np.stack([u * ext, v * ext + cy, np.full_like(u, 2.4)], -1) @ R.T
    d = np.array([0, 0, -1.0]) @ R.T
    t = np.zeros((S, S))
    live = np.ones((S, S), bool)
    hit = np.zeros((S, S), bool)
    for _ in range(90):
        idx = np.nonzero(live)
        if not len(idx[0]):
            break
        ds, _m = scene(o[idx] + t[idx][:, None] * d, kind)
        h = ds < .0015
        hit[idx[0][h], idx[1][h]] = True
        t[idx] += np.where(h, 0, ds * .8)
        live[idx] = ~h & (t[idx] < 4.6)
    idx = np.nonzero(hit)
    p = o[idx] + t[idx][:, None] * d
    _d, metal = scene(p, kind)
    e = .004
    n = np.stack([scene(p + np.eye(3)[i] * e, kind)[0] - scene(p - np.eye(3)[i] * e, kind)[0] for i in range(3)], -1)
    nz = noise(p, 9.0)
    n = n / (ln(n)[:, None] + 1e-9)
    e2, r0 = .006, relief(p)
    g3 = np.stack([relief(p + np.eye(3)[i] * e2) - r0 for i in range(3)], -1) / e2
    g3 -= (g3 * n).sum(-1)[:, None] * n
    n = n - np.where(metal, .45, 1.0)[:, None] * g3
    n /= ln(n)[:, None]
    ao = np.ones(len(p))
    for i in range(1, 7):
        s = .035 * i
        ao -= (s - np.clip(scene(p + n * s, kind)[0], 0, s)) / s * .17
    ao = np.clip(ao, .03, 1)
    vdir = -d
    key = np.array([-.45, .75, .65]) @ R.T
    key /= ln(key)
    rim = np.array([.9, .25, -.35]) @ R.T
    rim /= ln(rim)
    sh = np.ones(len(p))
    for s in np.linspace(.05, .7, 12):
        sh = np.minimum(sh, np.clip(scene(p + n * .01 + key * s, kind)[0] / (s * .10), 0, 1))
    kd = np.clip(n @ key, 0, 1) * (.25 + .75 * sh)
    hv = key + vdir
    hv /= ln(hv)
    sp = np.clip(n @ hv, 0, 1)
    grain = fbm(p + 2, 9., 5)
    bone = np.array([.60, .51, .39]) * (.35 + 1.25 * grain[:, None])
    stain = np.clip((fbm(p + 5, 2.6, 5) - .44) * 5 + 1.1 * (1 - ao), 0, 1)[:, None]
    bone = bone * (1 - .78 * stain) + np.array([.12, .085, .055]) * .78 * stain
    bone *= (1 - .75 * cracks(p))[:, None]
    met = ({"doomed": np.array([.16, .15, .16]), "kyber": np.array([.26, .025, .03])}.get(kind, np.array([.42, .31, .13]))) * (.30 + 1.2 * grain[:, None])
    alb = np.where(metal[:, None], met, bone)
    glow = {"doomed": np.array([1.0, .32, .03]), "kyber": np.array([1.0, .04, .05])}.get(kind, np.array([.45, .65, 1.0]))
    rimc = np.array([.55, .65, .95])
    c = alb * (kd[:, None] * np.array([1.95, 1.80, 1.60]) + ao[:, None] * np.array([.07, .085, .12]) + np.clip(n @ rim, 0, 1)[:, None] * rimc * .50 * ao[:, None])
    c += np.where(metal, .9 * sp ** 40, (.30 * sp ** 24) * grain)[:, None] * (.3 + .7 * sh[:, None])
    c *= (.12 + .88 * ao[:, None] ** 1.3)
    if kind == "kyber":                                                      # light inside the crystals
        c += (metal & (p[:, 1] > .62))[:, None] * np.array([.75, .03, .04]) * ((.9 if on else .12) * np.clip(1.5 - p[:, 1], .15, 1))[:, None]
    q = np.abs(p[:, 0])
    eye = ((q - .245) / .20) ** 2 + ((p[:, 1] - .035) / .18) ** 2
    inside = np.clip(1.25 - eye, 0, 1) * (p[:, 2] < .56) * (~metal) * (p[:, 2] > .1)
    mouth = np.exp(-((p[:, 1] + .53) / .06) ** 2) * (q < .30) * (p[:, 2] < .52) * (p[:, 2] > 0)
    nose = np.exp(-(q / .07) ** 2 - ((p[:, 1] + .14) / .10) ** 2) * (p[:, 2] < .53)
    g = np.clip(inside * 1.2 + mouth * .9 + nose * .5, 0, 1.2)[:, None]
    if on:
        c = c * (1 - np.clip(g, 0, 1) * .85) + glow * g * (.55 + .9 * fbm(p + 4, 5., 3)[:, None])
        near = np.exp(-np.maximum(eye - 1, 0) * 1.6)[:, None] * ao[:, None]
        c += glow * near * .22
    else:
        c *= 1 - np.clip(g, 0, 1) * .80
        c = c * .72
    c = 1 - np.exp(-c * 1.25)
    c = np.clip(c, 0, 1) ** (1 / 1.9)
    img = np.zeros((S, S, 4))
    img[idx[0], idx[1], :3] = c
    img[idx[0], idx[1], 3] = 1
    im = Image.fromarray((img * 255).astype("uint8"), "RGBA").resize((N, N), Image.LANCZOS)
    if on:
        a = np.zeros((S, S))
        a[idx[0], idx[1]] = np.clip(g[:, 0], 0, 1)
        b = Image.fromarray((a * 255).astype("uint8")).resize((N, N), Image.LANCZOS).filter(ImageFilter.GaussianBlur(9))
        b = np.asarray(b) / 255.0 * .6
        base = np.asarray(im) / 255.0
        al = np.maximum(base[..., 3], b)
        rgb = np.clip(base[..., :3] * base[..., 3:] + glow * b[..., None], 0, 1) / np.maximum(al, 1e-4)[..., None]
        im = Image.fromarray((np.dstack([np.clip(rgb, 0, 1), al]) * 255).astype("uint8"), "RGBA")
    return im


def wall(w=1034, h=564):
    """the stone INSIDE BO7's own diamond frame, plus its lower beams (covers BO7's heads on our tier pages; the frame itself stays BO7's)"""
    S = 2
    y, x = np.mgrid[0:h * S, 0:w * S] / float(S)
    cx = np.abs(x - w / 2)
    p = np.stack([x / 60., y / 60., np.zeros_like(x) + .37], -1)
    up = (98 + y * 1.555 - cx) / 1.85                                       # inner edge of BO7's upper beams
    low = (490 - cx - (y - 293) * 1.49) / 1.79                               # inner edge of its lower beams
    field = np.minimum(up, low)
    # slabs of broken stone: nearest of some points
    rr = np.random.RandomState(11)
    c = np.stack([rr.uniform(0, w, 60), rr.uniform(0, h, 60)], -1)
    wx, wy = x + 34 * (fbm(p + 3, 1.5, 4) - .5), y + 34 * (fbm(p + 8, 1.5, 4) - .5)
    ds = np.sort(np.stack([np.hypot(wx - a, wy - b) + 12 * (k % 3) for k, (a, b) in enumerate(c)], 0), 0)
    which = np.argmin(np.stack([np.hypot(wx - a, wy - b) + 12 * (k % 3) for k, (a, b) in enumerate(c)], 0), 0)
    gap = ds[1] - ds[0]
    hgt = 24 * fbm(p, .9, 6) + 7 * fbm(p + 7, 7., 4) + 5 * np.clip(gap / 5., 0, 1)
    hgt += (rr.uniform(-.22, .22, 60)[which] * x + rr.uniform(-.22, .22, 60)[which] * y)

    def beam(d, half):
        """ridged stone beam like BO7's: d = distance from its middle"""
        a = np.abs(d)
        return np.clip((half - a) / 3., 0, 1), 16 * np.clip((half - a) / 4., 0, 1) + 3.5 * np.cos(d / half * 3.1416 * 2.5) + 5 * fbm(p + 4, 6., 4)
    hexd = np.maximum((cx - 33 - y * .537) * .881, (cx - 176 + (y - 267) * .34) * .947)   # the long hexagon round the middle head
    m1, h1 = beam(hexd, 15)
    hgt = np.where(m1 > 0, 10 + h1 + hgt * .12, hgt)
    inner = np.clip(-(hexd + 14) / 10, 0, 1)
    m2, h2 = beam(low + 17, 18)
    m2 = m2 * (up > 0)
    m3, h3 = beam(up + 4, 14)                                                # a thin part of the upper beam (hides the old heads' spikes)
    hgt = np.where(m3 > 0, 12 + h3 + hgt * .12, hgt)
    hgt = np.where(m2 > 0, 12 + h2 + hgt * .12, hgt)
    gy, gx = np.gradient(hgt, 1. / S)
    n = np.stack([-gx * .75, -gy * .75, np.ones_like(gx)], -1)
    n /= ln(n)[..., None]
    key = np.array([-.35, -.72, .60]); key /= ln(key)
    rim = np.array([.80, .30, .35]); rim /= ln(rim)
    beams = np.clip(m1 + m2 + m3, 0, 1)
    c = np.array([.060, .068, .080]) * (.35 + 1.3 * fbm(p + 6, 1.6, 5)[..., None]) * (1 + 1.0 * beams[..., None])
    c = c * (np.clip(n @ key, 0, 1)[..., None] * 1.5 + .06) + np.array([.010, .020, .045]) * np.clip(n @ rim, 0, 1)[..., None]
    c *= (1 - .75 * np.clip(1 - gap / 3., 0, 1) * (1 - beams))[..., None]
    c *= (1 - .60 * inner)[..., None]                                        # the middle niche is deep and dark
    c *= (1 - .65 * np.exp(-np.clip(field, 0, 99) / 14.) * (1 - m2) * (1 - m3))[..., None]   # shadow under the frame
    c *= (1 - .65 * np.exp(-np.clip(hexd - 14, 0, 99) / 10.) * (hexd > 14))[..., None]
    for hx, hy, rx, ry in ((258, 320, 115, 150), (778, 320, 115, 150)):       # shade behind the side heads
        c = c * (1 - .70 * np.exp(-(((x - hx) / rx) ** 2 + ((y - hy) / ry) ** 2) ** 2))[..., None]
    c *= np.clip(1.05 - .55 * np.clip((y - 400) / 150., 0, 1), 0, 1)[..., None]
    c *= .50
    a = np.clip(np.minimum(np.minimum(up + 17, low + 35), (399 - cx + 8 * (fbm(p + 1, 3., 3) - .5)) * .5) / 3., 0, 1)
    im = np.dstack([np.clip(1 - np.exp(-c * 1.6), 0, 1) ** .5, a])
    return Image.fromarray((im * 255).astype("uint8"), "RGBA").resize((w, h), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    kinds = sys.argv[1:] or ("wall", "doomed", "eternal", "kyber")
    if "wall" in kinds:
        wall().save(os.path.join(OUT, "bw_head_wall.png"))
    for kind in [k for k in kinds if k != "wall"]:
        for on in (False, True):
            p = os.path.join(OUT, "bw_head_%s_%s.png" % (kind, "on" if on else "off"))
            render(kind, on).save(p)
            print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
