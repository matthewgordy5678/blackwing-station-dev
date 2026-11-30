#!/usr/bin/env python3
"""Blackwing Station: our OWN symbol art for the Augments icons (11-29).
Every symbol here is drawn in code from plain shapes (polygons, circles, arcs, strokes). No font, no emoji, no outside
picture is read, so the result is original art that is safe to share.
    render(name, mono=False) -> RGBA picture cropped to the symbol (None when the name is unknown)
    NAMES                    -> every symbol name
A symbol name may be "main+badge": the main symbol with a small second symbol at the lower right.
mono=True gives the grey / white version used on the dark research-slot emblems.
Needs Pillow."""
import math
from PIL import Image, ImageChops, ImageDraw, ImageFilter

N = 400     # the drawing grid: every symbol is laid out on 400 x 400, centre (200, 200)
K = 2       # drawn K times larger for smooth edges

W = (255, 255, 255); OFF = (232, 238, 246); GREY = (160, 170, 186); STEEL = (118, 132, 154); DSTEEL = (66, 76, 94)
DK = (22, 25, 32); GOLD = (255, 204, 60); DGOLD = (216, 142, 22); YEL = (255, 232, 110); RED = (236, 62, 62)
DRED = (158, 26, 38); ORANGE = (255, 140, 38); GREEN = (70, 208, 114); DGREEN = (28, 134, 72); BLUE = (64, 152, 255)
DBLUE = (32, 86, 190); CYAN = (96, 224, 242); ICE = (196, 238, 255); PURPLE = (166, 104, 234); DPURPLE = (92, 48, 158)
PINK = (255, 126, 164); BROWN = (156, 102, 60); DBROWN = (98, 60, 34); TAN = (240, 206, 158); LIME = (176, 226, 70)


def rp(cx, cy, r, a):
    """point at radius r, angle a (degrees, 0 = right, 90 = down)"""
    return (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))


def chaikin(pts, n=2, closed=True):
    for _ in range(n):
        out = []
        m = len(pts)
        for i in range(m if closed else m - 1):
            a, b = pts[i], pts[(i + 1) % m]
            out.append((a[0] * .75 + b[0] * .25, a[1] * .75 + b[1] * .25))
            out.append((a[0] * .25 + b[0] * .75, a[1] * .25 + b[1] * .75))
        if not closed:
            out = [pts[0]] + out + [pts[-1]]
        pts = out
    return pts


def rel(x, y, s, pts):
    return [(x + px * s, y + py * s) for px, py in pts]


def mirror(pts, cx=200):
    return pts + [(2 * cx - x, y) for x, y in reversed(pts)]


class G:
    """a small drawing surface on the 400 grid"""

    def __init__(self, mono=False):
        self.mono = mono
        self.im = Image.new("RGBA", (N * K, N * K), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def c(self, col):
        if col is None:
            return (0, 0, 0, 0)
        if self.mono:
            lum = 0.3 * col[0] + 0.59 * col[1] + 0.11 * col[2]
            v = 30 if lum < 70 else int(128 + lum / 255 * 127)
            return (v, v, min(255, v + 4), 255)
        return tuple(col[:3]) + (255,)

    def _p(self, pts):
        return [(x * K, y * K) for x, y in pts]

    def poly(self, pts, col):
        self.d.polygon(self._p(pts), fill=self.c(col))

    def spoly(self, pts, col, n=2):
        self.poly(chaikin(list(pts), n), col)

    def circ(self, x, y, r, col):
        self.d.ellipse(((x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K), fill=self.c(col))

    def ell(self, x, y, rx, ry, col):
        self.d.ellipse(((x - rx) * K, (y - ry) * K, (x + rx) * K, (y + ry) * K), fill=self.c(col))

    def ring(self, x, y, r, w, col):
        self.d.ellipse(((x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K), outline=self.c(col), width=int(w * K))

    def rect(self, x0, y0, x1, y1, col, rad=0):
        self.d.rounded_rectangle((x0 * K, y0 * K, x1 * K, y1 * K), radius=rad * K, fill=self.c(col))

    def line(self, pts, w, col, closed=False):
        pts = list(pts)
        if closed:
            pts = pts + [pts[0]]
        self.d.line(self._p(pts), fill=self.c(col), width=int(w * K), joint="curve")
        for x, y in pts:
            self.circ(x, y, w / 2 - 0.25, col)

    def sline(self, pts, w, col, n=2):
        self.line(chaikin(list(pts), n, closed=False), w, col)

    def arc(self, x, y, r, a0, a1, w, col):
        """stroke centred on radius r, from a0 clockwise to a1 (degrees, 0 = right, 90 = down)"""
        ro = r + w / 2
        self.d.arc(((x - ro) * K, (y - ro) * K, (x + ro) * K, (y + ro) * K), a0, a1, fill=self.c(col), width=int(w * K))
        for a in (a0, a1):
            px, py = rp(x, y, r, a)
            self.circ(px, py, w / 2 - 0.25, col)

    def pie(self, x, y, r, a0, a1, col):
        self.d.pieslice(((x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K), a0, a1, fill=self.c(col))

    def star(self, x, y, ro, ri, n, col, rot=-90):
        pts = []
        for i in range(n * 2):
            pts.append(rp(x, y, ro if i % 2 == 0 else ri, rot + i * 180.0 / n))
        self.poly(pts, col)

    def ngon(self, x, y, r, n, col, rot=-90):
        self.poly([rp(x, y, r, rot + i * 360.0 / n) for i in range(n)], col)

    def sub(self):
        return G(self.mono)

    def put(self, other, ang=0, sc=1.0, dx=0, dy=0):
        """lay another surface on top: turned ang degrees clockwise about the centre, scaled, moved"""
        im = other.im
        if ang:
            im = im.rotate(-ang, resample=Image.BICUBIC)
        if sc != 1.0:
            side = max(1, int(round(N * K * sc)))
            im = im.resize((side, side), Image.LANCZOS)
        layer = Image.new("RGBA", (N * K, N * K), (0, 0, 0, 0))
        off = (N * K - im.width) // 2
        layer.paste(im, (int(off + dx * K), int(off + dy * K)))
        self.im.alpha_composite(layer)
        self.d = ImageDraw.Draw(self.im)

    # ---- shared parts -------------------------------------------------------------------------------------------
    def heart(self, x, y, s, col):
        pts = []
        for i in range(60):
            t = math.radians(i * 6)
            hx = 16 * math.sin(t) ** 3
            hy = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            pts.append((x + hx * s / 17.0, y - hy * s / 17.0 - s * 0.12))
        self.poly(pts, col)

    def drop(self, x, y, s, col):
        r = s * 0.62
        cy = y + s * 0.36
        self.poly([(x, y - s)] + [rp(x, cy, r, a) for a in range(-38, 219, 8)], col)

    def bolt(self, x, y, s, col):
        self.poly(rel(x, y, s, [(.12, -1), (-.52, .14), (-.06, .14), (-.3, 1), (.52, -.22), (.08, -.22), (.44, -1)]), col)

    def flame(self, x, y, s, col=ORANGE, inner=YEL):
        shape = [(0.02, -1), (0.04, -1), (.3, -.5), (.62, -.05), (.64, .5), (.36, .92), (0, 1), (-.36, .92), (-.64, .5),
                 (-.56, 0), (-.34, -.2), (-.3, -.55)]
        self.spoly(rel(x, y, s, shape), col)
        if inner is not None:
            self.spoly(rel(x, y + s * .42, s * .52, shape), inner)

    def coin(self, x, y, r, mark=True):
        self.circ(x, y, r, DGOLD)
        self.circ(x, y, r * .82, GOLD)
        self.ring(x, y, r * .66, r * .07, DGOLD)
        if mark:
            self.star(x, y, r * .44, r * .16, 4, DGOLD)

    def plus(self, x, y, s, w, col):
        self.rect(x - s, y - w / 2, x + s, y + w / 2, col, rad=w * .22)
        self.rect(x - w / 2, y - s, x + w / 2, y + s, col, rad=w * .22)

    def skull(self, x, y, s, col=OFF, eye=DK):
        self.circ(x, y - s * .2, s * .68, col)
        self.rect(x - s * .4, y + s * .1, x + s * .4, y + s * .78, col, rad=s * .12)
        for sx in (-1, 1):
            self.ell(x + sx * s * .28, y - s * .12, s * .19, s * .22, eye)
        self.poly([(x, y + s * .12), (x - s * .09, y + s * .32), (x + s * .09, y + s * .32)], eye)
        for tx in (-.2, 0, .2):
            self.rect(x + tx * s - s * .025, y + s * .5, x + tx * s + s * .025, y + s * .78, eye)

    def bullet(self, x, y, w, h, body=GOLD, tip=ORANGE, rim=DGOLD):
        """upright cartridge, (x, y) = its middle"""
        top, bot = y - h / 2, y + h / 2
        self.ell(x, top + h * .3, w / 2, h * .3, tip)
        self.rect(x - w / 2, top + h * .3, x + w / 2, bot - h * .08, body)
        self.rect(x - w / 2, top + h * .3, x + w / 2, top + h * .37, rim)
        self.rect(x - w * .58, bot - h * .1, x + w * .58, bot, rim, rad=w * .08)

    def snow(self, x, y, r, w, col=ICE):
        for i in range(6):
            a = i * 60 - 90
            self.line([(x, y), rp(x, y, r, a)], w, col)
            bx, by = rp(x, y, r * .62, a)
            for da in (-48, 48):
                self.line([(bx, by), rp(bx, by, r * .3, a + da)], w * .8, col)
        self.circ(x, y, w * .9, col)

    def shield(self, x, y, s, col=STEEL, face=OFF, border=.8):
        shape = [(-.8, -.82), (-.4, -.88), (0, -1), (.4, -.88), (.8, -.82), (.8, 0), (.64, .44), (.36, .78), (0, 1),
                 (-.36, .78), (-.64, .44), (-.8, 0)]
        self.poly(rel(x, y, s, shape), col)
        if face is not None:
            self.poly(rel(x, y, s * border, shape), face)

    def gear(self, x, y, r, col=GREY, teeth=8, hole=DK):
        for i in range(teeth):
            a = i * 360.0 / teeth
            p0, p1 = rp(x, y, r * .7, a - 13), rp(x, y, r * .7, a + 13)
            p2, p3 = rp(x, y, r, a + 8), rp(x, y, r, a - 8)
            self.poly([p0, p1, p2, p3], col)
        self.circ(x, y, r * .78, col)
        if hole is not None:
            self.circ(x, y, r * .32, hole)

    def arrow(self, x0, y0, x1, y1, w, col, head=2.6):
        a = math.degrees(math.atan2(y1 - y0, x1 - x0))
        hl = w * head
        bx, by = rp(x1, y1, hl * .9, a + 180)
        self.line([(x0, y0), (bx, by)], w, col)
        self.poly([(x1, y1), rp(bx, by, hl * .72, a + 90), rp(bx, by, hl * .72, a - 90)], col)

    def person(self, x, y, s, col):
        """head and shoulders; (x, y) = the middle of the chest"""
        self.circ(x, y - s * .62, s * .34, col)
        self.spoly([(x - s * .62, y + s * .7), (x - s * .6, y + s * .05), (x - s * .3, y - s * .2), (x + s * .3, y - s * .2),
                    (x + s * .6, y + s * .05), (x + s * .62, y + s * .7)], col, 1)

    def cup(self, x, y, w, h, col, liquid, straw=True):
        """a tall paper cup with a lid; (x, y) = its middle"""
        t, b = y - h / 2, y + h / 2
        self.poly([(x - w / 2, t + h * .16), (x + w / 2, t + h * .16), (x + w * .36, b), (x - w * .36, b)], col)
        self.poly([(x - w * .47, t + h * .42), (x + w * .47, t + h * .42), (x + w * .42, t + h * .7), (x - w * .42, t + h * .7)],
                  liquid)
        self.rect(x - w * .58, t + h * .06, x + w * .58, t + h * .19, OFF, rad=h * .04)
        if straw:
            self.line([(x + w * .1, t + h * .08), (x + w * .26, t - h * .22), (x + w * .5, t - h * .26)], w * .1, liquid)

    def sparkle(self, x, y, s, col=YEL):
        self.star(x, y, s, s * .26, 4, col)

    def burst(self, x, y, ro, ri, n, col):
        self.star(x, y, ro, ri, n, col, rot=-90 + 180.0 / n / 2)

    def cloud(self, x, y, s, col=OFF):
        self.circ(x - s * .5, y + s * .1, s * .34, col)
        self.circ(x - s * .12, y - s * .18, s * .44, col)
        self.circ(x + s * .38, y, s * .38, col)
        self.rect(x - s * .82, y + s * .05, x + s * .76, y + s * .44, col, rad=s * .2)

    def qmark(self, x, y, s, w, col):
        self.arc(x, y - s * .38, s * .42, 190, 80, w, col)
        ex, ey = rp(x, y - s * .38, s * .42, 80)
        self.line([(ex, ey), (x, y + s * .3)], w, col)
        self.circ(x, y + s * .78, w * .66, col)


# ================================================== the symbols ====================================================
SYM = {}


def sym(f):
    SYM[f.__name__[2:]] = f
    return f


# ---- the general effect marks (also the research-slot set) ----
@sym
def s_bolt(g):
    g.bolt(200, 200, 180, YEL)


@sym
def s_flame(g):
    g.flame(200, 205, 175)


@sym
def s_snowflake(g):
    g.snow(200, 200, 170, 22)


@sym
def s_shield(g):
    g.shield(200, 200, 178, STEEL, OFF)
    g.poly([(130, 150), (200, 215), (270, 150), (270, 205), (200, 270), (130, 205)], STEEL)


@sym
def s_heart(g):
    g.heart(200, 205, 175, RED)
    g.ell(140, 135, 30, 20, PINK)


@sym
def s_heart_plus(g):
    g.heart(200, 205, 175, GREEN)
    g.plus(200, 185, 62, 36, W)


@sym
def s_plus(g):
    g.plus(200, 200, 160, 82, GOLD)
    g.plus(200, 200, 132, 40, YEL)


@sym
def s_medcross(g):
    g.rect(40, 40, 360, 360, W, rad=60)
    g.plus(200, 200, 118, 70, GREEN)


@sym
def s_coin(g):
    g.coin(200, 200, 172)


@sym
def s_coins(g):
    for i, y in enumerate((330, 285, 240)):
        g.ell(150, y, 120, 40, DGOLD)
        g.ell(150, y - 14, 120, 40, GOLD)
    g.coin(275, 150, 100)


@sym
def s_moneybag(g):
    g.spoly([(150, 120), (250, 120), (330, 230), (340, 320), (290, 372), (110, 372), (60, 320), (70, 230)], BROWN)
    g.spoly([(140, 40), (175, 60), (200, 38), (225, 60), (260, 40), (245, 110), (155, 110)], BROWN, 1)
    g.rect(140, 100, 260, 132, DBROWN, rad=14)
    g.coin(200, 262, 64)


@sym
def s_skull(g):
    g.skull(200, 185, 205)


@sym
def s_target(g):
    g.circ(200, 200, 178, W)
    g.circ(200, 200, 140, RED)
    g.circ(200, 200, 100, W)
    g.circ(200, 200, 58, RED)
    g.circ(200, 200, 20, W)


@sym
def s_crosshair(g):
    g.ring(200, 200, 150, 28, W)
    for a in (0, 90, 180, 270):
        g.line([rp(200, 200, 96, a), rp(200, 200, 188, a)], 26, W)
    g.circ(200, 200, 30, RED)


@sym
def s_scope(g):
    g.circ(200, 200, 182, DSTEEL)
    g.circ(200, 200, 150, ICE)
    g.rect(196, 50, 204, 350, DK)
    g.rect(50, 196, 350, 204, DK)
    for i in (1, 2, 3):
        g.circ(200, 200 + i * 36, 7, DK)
    g.circ(200, 200, 12, RED)
    for a in (0, 90, 180, 270):
        g.line([rp(200, 200, 112, a), rp(200, 200, 150, a)], 14, DK)


@sym
def s_bullets(g):
    for x in (95, 200, 305):
        g.bullet(x, 200, 78, 300)


@sym
def s_bullet(g):
    g.burst(200, 210, 190, 120, 12, YEL)
    g.bullet(200, 200, 96, 310)


@sym
def s_clock(g):
    g.circ(200, 200, 178, GREY)
    g.circ(200, 200, 146, W)
    for i in range(12):
        g.line([rp(200, 200, 118, i * 30), rp(200, 200, 134, i * 30)], 9, DSTEEL)
    g.line([(200, 200), (200, 96)], 16, DK)
    g.line([(200, 200), (262, 236)], 16, DK)
    g.circ(200, 200, 15, RED)


@sym
def s_stopwatch(g):
    g.rect(170, 14, 230, 56, GREY, rad=10)
    g.rect(186, 40, 214, 80, GREY)
    g.line([(318, 92), (346, 64)], 26, GREY)
    g.circ(200, 222, 160, GREY)
    g.circ(200, 222, 128, W)
    g.pie(200, 222, 128, -90, 30, CYAN)
    for i in range(12):
        g.line([rp(200, 222, 104, i * 30), rp(200, 222, 118, i * 30)], 8, DSTEEL)
    g.line([(200, 222), rp(200, 222, 96, 30)], 15, DK)
    g.circ(200, 222, 15, DK)


@sym
def s_hourglass(g):
    g.rect(70, 22, 330, 62, BROWN, rad=12)
    g.rect(70, 338, 330, 378, BROWN, rad=12)
    g.poly([(100, 62), (300, 62), (300, 110), (218, 200), (300, 290), (300, 338), (100, 338), (100, 290), (182, 200),
            (100, 110)], ICE)
    g.poly([(128, 112), (272, 112), (206, 186), (194, 186)], GOLD)
    g.rect(196, 186, 204, 300, GOLD)
    g.poly([(118, 338), (282, 338), (282, 320), (200, 262), (118, 320)], GOLD)


@sym
def s_droplet(g):
    g.drop(200, 200, 180, BLUE)
    g.ell(160, 250, 22, 38, ICE)


@sym
def s_blood(g):
    g.drop(200, 200, 180, RED)
    g.line([(110, 262), (160, 262), (182, 216), (212, 310), (236, 262), (290, 262)], 15, W)


@sym
def s_star(g):
    g.star(200, 212, 188, 80, 5, GOLD)
    g.star(200, 212, 120, 50, 5, YEL)


@sym
def s_eye(g):
    g.spoly([(20, 200), (20, 200), (110, 100), (200, 76), (290, 100), (380, 200), (380, 200), (290, 300), (200, 324),
             (110, 300)], W)
    g.circ(200, 200, 88, BLUE)
    g.circ(200, 200, 44, DK)
    g.circ(226, 174, 18, W)


@sym
def s_magnet(g):
    s = g.sub()
    s.arc(200, 190, 105, 180, 360, 80, RED)
    s.rect(55, 190, 135, 330, RED)
    s.rect(265, 190, 345, 330, RED)
    s.rect(55, 290, 135, 362, OFF)
    s.rect(265, 290, 345, 362, OFF)
    g.put(s, ang=180 + 25)
    g.bolt(85, 80, 46, YEL)
    g.bolt(140, 44, 34, YEL)


@sym
def s_bomb(g):
    g.sline([(250, 110), (280, 60), (330, 60), (345, 30)], 16, TAN)
    g.burst(348, 30, 46, 20, 8, ORANGE)
    g.circ(348, 30, 14, YEL)
    g.rect(205, 86, 285, 150, DSTEEL, rad=10)
    g.circ(180, 240, 142, DSTEEL)
    g.arc(180, 240, 100, 190, 250, 22, GREY)


@sym
def s_wave(g):
    g.spoly([(20, 330), (20, 250), (70, 150), (150, 80), (240, 70), (310, 110), (330, 170), (290, 200), (250, 180), (255, 150),
             (220, 140), (190, 180), (210, 250), (290, 290), (380, 290), (380, 370), (20, 370)], BLUE)
    g.sline([(60, 300), (100, 200), (170, 118), (250, 104)], 16, ICE)
    for x, y in ((330, 110), (352, 150), (300, 70)):
        g.circ(x, y, 12, W)


@sym
def s_saber(g):
    s = g.sub()
    s.rect(182, 10, 218, 268, W, rad=18)
    s.rect(174, 262, 226, 392, GREY, rad=8)
    s.rect(166, 262, 234, 284, DSTEEL, rad=6)
    for y in (316, 338, 360):
        s.rect(174, y, 226, y + 10, DSTEEL)
    s.circ(214, 300, 9, RED)
    glow = g.sub()
    glow.rect(166, 0, 234, 270, CYAN, rad=32)
    g.put(glow, ang=40)
    g.put(s, ang=40)


@sym
def s_sabers(g):
    for ang, col in ((38, CYAN), (-38, GREEN)):
        glow = g.sub()
        glow.rect(170, 4, 230, 262, col, rad=30)
        s = g.sub()
        s.rect(184, 14, 216, 262, W, rad=16)
        s.rect(176, 258, 224, 380, GREY, rad=8)
        s.rect(168, 258, 232, 278, DSTEEL, rad=6)
        g.put(glow, ang=ang)
        g.put(s, ang=ang)


@sym
def s_holocron(g):
    top, left, right = (200, 40), (52, 124), (348, 124)
    mid, bl, br, bot = (200, 208), (52, 292), (348, 292), (200, 376)
    g.poly([top, right, mid, left], ICE)
    g.poly([left, mid, bot, bl], BLUE)
    g.poly([mid, right, br, bot], DBLUE)
    for a, b in ((top, right), (right, mid), (mid, left), (left, top), (left, bl), (bl, bot), (bot, mid), (bot, br), (br, right)):
        g.line([a, b], 12, GOLD)
    g.poly([(126, 200), (160, 222), (126, 300), (92, 278)], CYAN)
    g.poly([(274, 200), (308, 278), (274, 300), (240, 222)], CYAN)
    g.ngon(200, 124, 34, 4, W, rot=0)


@sym
def s_chevrons(g):
    for y in (60, 170):
        g.poly([(200, y), (350, y + 130), (350, y + 200), (200, y + 72), (50, y + 200), (50, y + 130)], CYAN)


@sym
def s_refresh(g):
    for a0 in (20, 200):
        g.arc(200, 200, 130, a0, a0 + 130, 44, BLUE)
        tip = rp(200, 200, 130, a0 + 168)
        b = a0 + 128
        g.poly([tip, rp(200, 200, 74, b), rp(200, 200, 186, b)], BLUE)


@sym
def s_cycle3(g):
    for a0 in (-80, 40, 160):
        g.arc(200, 200, 128, a0, a0 + 70, 46, GREEN)
        tip = rp(200, 200, 128, a0 + 108)
        b = a0 + 68
        g.poly([tip, rp(200, 200, 68, b), rp(200, 200, 188, b)], GREEN)


@sym
def s_die(g):
    g.rect(40, 40, 360, 360, W, rad=62)
    for x, y in ((115, 115), (285, 115), (200, 200), (115, 285), (285, 285)):
        g.circ(x, y, 32, PURPLE)


@sym
def s_rings(g):
    g.ring(200, 200, 180, 22, BLUE)
    g.ring(200, 200, 120, 22, CYAN)
    g.circ(200, 200, 48, W)


@sym
def s_fist(g):
    for i in range(4):
        x = 78 + i * 62
        g.rect(x, 70 + (10 if i in (0, 3) else 0), x + 58, 220, TAN, rad=24)
    g.rect(78, 170, 322, 340, TAN, rad=40)
    g.rect(52, 214, 250, 286, TAN, rad=34)
    g.sline([(64, 250), (64, 216), (240, 222), (246, 250), (240, 280), (150, 282)], 9, DBROWN)
    for i in (1, 2, 3):
        g.line([(77 + i * 62, 96), (77 + i * 62, 200)], 7, DBROWN)


@sym
def s_knife(g):
    s = g.sub()
    s.poly([(200, 8), (238, 90), (238, 232), (166, 232), (166, 110)], OFF)
    s.poly([(200, 8), (238, 90), (238, 232), (206, 232), (206, 30)], GREY)
    s.rect(132, 228, 268, 258, DSTEEL, rad=10)
    s.rect(170, 254, 234, 388, DBROWN, rad=16)
    for y in (284, 312, 340):
        s.rect(170, y, 234, y + 10, BROWN)
    g.put(s, ang=40)


@sym
def s_crown(g):
    g.poly([(40, 300), (30, 110), (120, 196), (200, 70), (280, 196), (370, 110), (360, 300)], GOLD)
    g.rect(40, 290, 360, 346, DGOLD, rad=12)
    for x, y in ((30, 104), (200, 62), (370, 104)):
        g.circ(x, y, 26, YEL)
    g.circ(200, 318, 18, RED)
    g.circ(120, 318, 14, CYAN)
    g.circ(280, 318, 14, CYAN)


@sym
def s_diamond(g):
    g.poly([(200, 20), (345, 200), (200, 380), (55, 200)], BLUE)
    g.poly([(200, 20), (345, 200), (200, 200)], CYAN)
    g.poly([(200, 200), (55, 200), (200, 380)], DBLUE)
    g.poly([(200, 20), (200, 200), (55, 200)], ICE)


@sym
def s_lock(g):
    g.arc(200, 150, 82, 180, 360, 44, GREY)
    g.rect(96, 150, 140, 200, GREY)
    g.rect(260, 150, 304, 200, GREY)
    g.rect(60, 180, 340, 376, GOLD, rad=30)
    g.circ(200, 256, 32, DK)
    g.poly([(184, 262), (216, 262), (226, 336), (174, 336)], DK)


@sym
def s_sparkles(g):
    g.sparkle(160, 220, 150, YEL)
    g.sparkle(310, 90, 76, W)
    g.sparkle(318, 318, 56, W)


@sym
def s_chain(g):
    s = g.sub()
    s.d.rounded_rectangle((20 * K, 140 * K, 190 * K, 260 * K), radius=60 * K, outline=s.c(GREY), width=34 * K)
    s.d.rounded_rectangle((210 * K, 140 * K, 380 * K, 260 * K), radius=60 * K, outline=s.c(GREY), width=34 * K)
    s.rect(130, 182, 270, 218, OFF, rad=18)
    g.put(s, ang=-40)


@sym
def s_stun(g):
    g.arc(200, 200, 150, 200, 340, 18, GREY)
    g.arc(200, 200, 150, 20, 160, 18, GREY)
    g.star(200, 200, 96, 42, 5, YEL)
    g.star(70, 110, 56, 24, 5, W, rot=-70)
    g.star(336, 284, 56, 24, 5, W, rot=-110)
    g.star(330, 96, 40, 17, 5, GOLD)
    g.star(70, 300, 40, 17, 5, GOLD)


@sym
def s_team(g):
    g.person(96, 190, 120, GREY)
    g.person(304, 190, 120, GREY)
    g.person(200, 232, 170, GREEN)


@sym
def s_twin(g):
    g.person(262, 190, 180, DBLUE)
    g.person(142, 214, 190, CYAN)


@sym
def s_burst(g):
    g.burst(200, 200, 192, 110, 11, RED)
    g.burst(200, 200, 136, 76, 11, ORANGE)
    g.burst(200, 200, 80, 44, 9, YEL)


# ---- themed symbols (perks, ammo mods, field upgrades) ----
@sym
def s_hand(g):
    for x, top in ((122, 96), (172, 52), (224, 60), (274, 104)):
        g.rect(x - 22, top, x + 22, 260, TAN, rad=22)
    g.rect(98, 186, 298, 372, TAN, rad=44)
    g.line([(118, 300), (48, 214)], 46, TAN)
    g.arc(200, 300, 46, 200, 340, 8, DBROWN)


@sym
def s_wind(g):
    for y, x1, col in ((120, 250, W), (200, 320, ICE), (280, 220, W)):
        g.line([(30, y), (x1, y)], 26, col)
        g.arc(x1, y - 40, 40, -90, 90, 26, col)
    g.line([(30, 340), (120, 340)], 22, ICE)


@sym
def s_wallet(g):
    g.coin(250, 96, 70)
    g.rect(30, 110, 370, 350, BROWN, rad=34)
    g.rect(30, 110, 370, 182, DBROWN, rad=30)
    g.rect(240, 196, 380, 280, DBROWN, rad=24)
    g.circ(282, 238, 20, GOLD)
    g.line([(60, 320), (340, 320)], 6, DBROWN)


@sym
def s_plate_armor(g):
    g.shield(200, 200, 180, DSTEEL, GREY)
    g.rect(190, 60, 210, 344, DSTEEL)
    g.rect(74, 150, 326, 170, DSTEEL)
    for x, y in ((110, 108), (290, 108), (110, 212), (290, 212), (156, 290), (244, 290)):
        g.circ(x, y, 13, OFF)


@sym
def s_trap(g):
    g.arc(200, 230, 150, 180, 360, 30, GREY)
    for i in range(7):
        a = 180 + 14 + i * 25.3
        b0, b1 = rp(200, 230, 138, a - 9), rp(200, 230, 138, a + 9)
        g.poly([b0, b1, rp(200, 230, 82, a)], OFF)
    g.rect(30, 226, 370, 264, DSTEEL, rad=14)
    for i in range(6):
        x = 70 + i * 52
        g.poly([(x - 20, 262), (x + 20, 262), (x, 318)], OFF)
    g.circ(200, 245, 30, RED)
    g.rect(140, 330, 260, 356, DSTEEL, rad=10)


@sym
def s_charge(g):
    for i in range(12):
        g.line([rp(200, 200, 150, i * 30), rp(200, 200, 188, i * 30)], 20, ORANGE)
    g.circ(200, 200, 132, GOLD)
    g.circ(200, 200, 108, YEL)
    g.bolt(200, 200, 92, DK)


@sym
def s_spotlight(g):
    g.poly([(150, 150), (20, 380), (330, 380), (236, 190)], YEL)
    s = g.sub()
    s.rect(120, 90, 280, 210, DSTEEL, rad=26)
    s.rect(104, 190, 296, 226, GREY, rad=10)
    g.put(s, ang=-28, dx=40, dy=-56)
    g.line([(300, 60), (372, 28)], 16, GREY)
    g.ell(176, 372, 150, 22, W)


@sym
def s_boot(g):
    g.spoly([(120, 30), (240, 30), (240, 30), (244, 190), (330, 232), (372, 280), (372, 316), (372, 316), (96, 316),
             (96, 316), (104, 200)], BROWN, 2)
    g.rect(80, 300, 382, 346, DBROWN, rad=12)
    g.rect(80, 330, 170, 376, DBROWN, rad=8)
    g.rect(112, 30, 248, 66, DBROWN, rad=10)
    for y in (120, 160, 200):
        g.line([(196, y), (240, y + 12)], 9, TAN)


@sym
def s_stomp(g):
    s = g.sub()
    s_boot(s)
    g.put(s, sc=.78, dy=-46)
    for x0, x1 in ((20, 90), (310, 380)):
        g.line([(x0, 340), (x1, 340)], 16, YEL)
    g.burst(200, 350, 80, 30, 9, ORANGE)


@sym
def s_mask(g):
    g.spoly([(60, 50), (200, 30), (340, 50), (350, 200), (300, 320), (200, 376), (100, 320), (50, 200)], OFF)
    for sx in (-1, 1):
        g.spoly([(200 + sx * 40, 150), (200 + sx * 90, 122), (200 + sx * 136, 150), (200 + sx * 90, 186)], DK, 1)
    g.pie(200, 236, 88, 0, 180, DK)
    g.pie(200, 236, 60, 0, 180, PURPLE)


@sym
def s_popcorn(g):
    for x, y, r in ((110, 130, 44), (170, 90, 50), (240, 92, 48), (296, 134, 44), (200, 140, 52), (140, 160, 40),
                    (262, 160, 40)):
        g.circ(x, y, r, YEL)
    for x, y in ((170, 84), (244, 100), (120, 128)):
        g.circ(x, y, 16, W)
    g.poly([(70, 160), (330, 160), (290, 380), (110, 380)], W)
    for i in range(3):
        x0 = 70 + 26 + i * 86.6 - 4
        g.poly([(x0, 160), (x0 + 44, 160), (x0 + 44 - (x0 + 22 - 200) * .3, 380), (x0 - (x0 + 22 - 200) * .3 + 8, 380)], RED)


@sym
def s_straps(g):
    for ang in (35, -35):
        s = g.sub()
        s.rect(-40, 164, 440, 236, TAN, rad=6)
        s.rect(-40, 172, 440, 180, BROWN)
        s.rect(-40, 220, 440, 228, BROWN)
        g.put(s, ang=ang)
    g.rect(140, 140, 260, 260, GREY, rad=20)
    g.rect(166, 166, 234, 234, DK, rad=10)
    g.rect(190, 150, 210, 250, OFF, rad=8)


@sym
def s_collar(g):
    g.ell(200, 190, 170, 110, GREY)
    g.ell(200, 176, 134, 78, None)
    g.im.paste((0, 0, 0, 0), (0, 0, N * K, 150 * K)) if False else None
    g.rect(140, 250, 260, 350, DSTEEL, rad=16)
    g.bolt(200, 300, 40, YEL)
    for x in (70, 330):
        g.circ(x, 222, 12, DK)


@sym
def s_cushion(g):
    g.rect(40, 40, 360, 360, OFF, rad=50)
    for i in range(1, 6):
        t = 40 + i * 53.3
        g.line([(t, 40), (40, t)], 7, GREY)
        g.line([(360, t), (t, 360)], 7, GREY)
        g.line([(400 - t, 40), (360, t)], 7, GREY)
        g.line([(40, t), (400 - t, 360)], 7, GREY)
    for x in (93, 200, 307):
        for y in (93, 200, 307):
            g.circ(x, y, 15, RED)
    g.d.rounded_rectangle((40 * K, 40 * K, 360 * K, 360 * K), radius=50 * K, outline=g.c(GREY), width=14 * K)


@sym
def s_plug(g):
    s = g.sub()
    s.rect(150, 20, 176, 110, GREY, rad=8)
    s.rect(224, 20, 250, 110, GREY, rad=8)
    s.rect(110, 100, 290, 230, OFF, rad=26)
    s.poly([(140, 228), (260, 228), (232, 280), (168, 280)], GREY)
    s.sline([(200, 270), (200, 330), (150, 380), (150, 420)], 26, DSTEEL)
    g.put(s, ang=35)
    g.bolt(92, 96, 70, YEL)


@sym
def s_moon(g):
    g.circ(190, 200, 170, YEL)
    g.circ(262, 150, 150, None)
    g.star(300, 110, 56, 23, 5, W)
    g.star(336, 230, 30, 12, 5, W)


@sym
def s_bus(g):
    g.rect(60, 40, 340, 340, GOLD, rad=40)
    g.rect(84, 90, 316, 210, ICE, rad=14)
    g.rect(194, 90, 206, 210, GOLD)
    g.rect(130, 54, 270, 78, DK, rad=8)
    g.rect(60, 262, 340, 290, DGOLD)
    g.circ(110, 250, 22, W)
    g.circ(290, 250, 22, W)
    g.rect(80, 330, 140, 380, DK, rad=10)
    g.rect(260, 330, 320, 380, DK, rad=10)
    g.rect(24, 110, 58, 170, DSTEEL, rad=8)
    g.rect(342, 110, 376, 170, DSTEEL, rad=8)


@sym
def s_road(g):
    g.poly([(20, 190), (380, 190), (380, 60), (20, 60)], BLUE)
    g.circ(290, 130, 48, YEL)
    g.rect(20, 180, 380, 200, GREEN)
    g.poly([(170, 190), (230, 190), (380, 380), (20, 380)], DSTEEL)
    g.poly([(197, 200), (203, 200), (206, 232), (194, 232)], W)
    g.poly([(192, 256), (208, 256), (213, 304), (187, 304)], W)
    g.poly([(184, 328), (216, 328), (222, 380), (178, 380)], W)


@sym
def s_medal(g):
    g.poly([(96, 16), (176, 16), (236, 180), (156, 180)], RED)
    g.poly([(224, 16), (304, 16), (244, 180), (164, 180)], BLUE)
    g.circ(200, 262, 122, DGOLD)
    g.circ(200, 262, 98, GOLD)
    g.star(200, 266, 70, 29, 5, W)


@sym
def s_bank(g):
    g.poly([(200, 24), (376, 130), (24, 130)], OFF)
    g.circ(200, 96, 20, GOLD)
    g.rect(40, 130, 360, 160, GREY)
    for x in (70, 150, 230, 310):
        g.rect(x - 22, 160, x + 22, 310, OFF)
    g.rect(40, 310, 360, 340, GREY)
    g.rect(20, 340, 380, 376, OFF, rad=6)


@sym
def s_bars(g):
    g.rect(40, 40, 360, 360, DSTEEL, rad=26)
    g.rect(72, 72, 328, 328, DK, rad=10)
    for x in (120, 200, 280):
        g.rect(x - 15, 60, x + 15, 340, GREY, rad=8)
    g.rect(60, 186, 340, 214, GREY, rad=8)
    g.bolt(200, 200, 96, YEL)


@sym
def s_ghost(g):
    pts = [(70, 370), (70, 170), (90, 90), (150, 36), (250, 36), (310, 90), (330, 170), (330, 370), (286, 330), (244, 372),
           (200, 330), (156, 372), (114, 330)]
    g.spoly(pts, OFF, 2)
    g.ell(152, 170, 26, 38, DK)
    g.ell(248, 170, 26, 38, DK)
    g.ell(200, 252, 24, 30, DK)


@sym
def s_key(g):
    s = g.sub()
    s.circ(200, 100, 86, GOLD)
    s.circ(200, 88, 36, None)
    s.rect(182, 170, 218, 380, GOLD, rad=10)
    s.rect(214, 300, 270, 326, GOLD, rad=6)
    s.rect(214, 344, 254, 370, GOLD, rad=6)
    s.ring(200, 100, 86, 12, DGOLD)
    g.put(s, ang=40)


@sym
def s_drum(g):
    g.circ(200, 200, 180, DSTEEL)
    g.circ(200, 200, 150, GREY)
    for i in range(8):
        x, y = rp(200, 200, 104, i * 45)
        g.circ(x, y, 30, GOLD)
        g.circ(x, y, 13, DGOLD)
    g.circ(200, 200, 44, DSTEEL)
    g.circ(200, 200, 16, OFF)


@sym
def s_spiral(g):
    pts = []
    for i in range(0, 1000, 12):
        pts.append(rp(200, 200, 12 + i * 0.165, i))
    g.line(pts, 30, W)
    g.line(pts[:40], 30, CYAN)


@sym
def s_tower(g):
    g.rect(40, 200, 130, 380, GREY)
    g.rect(270, 150, 360, 380, GREY)
    g.rect(120, 60, 280, 380, OFF)
    g.rect(190, 10, 210, 60, GREY)
    for y in range(86, 340, 46):
        for x in (144, 188, 232):
            g.rect(x, y, x + 26, y + 28, BLUE if (x + y) % 3 else YEL)
    for y in (224, 270, 316):
        g.rect(60, y, 100, y + 22, DK)
    for y in (176, 222, 268, 314):
        g.rect(296, y, 336, y + 22, DK)
    g.rect(20, 372, 380, 388, DSTEEL)


@sym
def s_note(g):
    g.poly([(150, 60), (340, 24), (340, 90), (150, 126)], W)
    g.rect(150, 60, 176, 300, W)
    g.rect(314, 30, 340, 264, W)
    g.ell(118, 304, 62, 46, W)
    g.ell(282, 268, 62, 46, W)


@sym
def s_peak(g):
    g.poly([(20, 372), (160, 110), (240, 240), (280, 190), (380, 372)], STEEL)
    g.poly([(160, 110), (204, 182), (176, 206), (150, 180), (120, 210), (112, 200)], W)
    g.poly([(280, 190), (312, 250), (290, 240), (270, 262), (256, 222)], W)
    g.rect(156, 28, 164, 112, OFF)
    g.poly([(164, 28), (240, 52), (164, 78)], RED)


@sym
def s_glass(g):
    g.pie(200, 110, 130, 0, 180, ICE)
    g.pie(200, 126, 112, 0, 180, GOLD)
    g.rect(70, 100, 330, 122, ICE, rad=6)
    g.rect(190, 236, 210, 350, ICE)
    g.rect(110, 344, 290, 372, ICE, rad=12)
    for x, y, r in ((170, 70, 14), (226, 40, 18), (250, 84, 10), (196, 16, 10)):
        g.circ(x, y, r, W)


@sym
def s_anchor(g):
    g.ring(200, 70, 46, 22, OFF)
    g.rect(184, 108, 216, 350, OFF, rad=8)
    g.rect(110, 150, 290, 180, OFF, rad=12)
    g.arc(200, 220, 138, 10, 170, 32, OFF)
    for sx in (-1, 1):
        x = 200 + sx * 138
        g.poly([(x - sx * 44, 250), (x + sx * 34, 262), (x + sx * 6, 180)], OFF)
    g.poly([(170, 340), (230, 340), (200, 388)], OFF)


@sym
def s_icecube(g):
    g.poly([(200, 60), (340, 130), (200, 200), (60, 130)], W)
    g.poly([(60, 130), (200, 200), (200, 360), (60, 290)], ICE)
    g.poly([(200, 200), (340, 130), (340, 290), (200, 360)], CYAN)
    g.line([(90, 180), (90, 250)], 12, W)
    g.line([(120, 196), (120, 236)], 10, W)
    g.drop(290, 60, 34, RED)


@sym
def s_trident(g):
    s = g.sub()
    s.rect(188, 120, 212, 392, TAN, rad=8)
    s.rect(100, 150, 300, 180, GREY, rad=10)
    for x in (112, 200, 288):
        s.rect(x - 14, 60, x + 14, 170, GREY)
        s.poly([(x - 34, 70), (x + 34, 70), (x, 4)], OFF)
    g.put(s, ang=35)


@sym
def s_ship(g):
    g.rect(192, 30, 204, 280, BROWN)
    g.poly([(210, 40), (340, 250), (210, 250)], W)
    g.poly([(184, 80), (184, 250), (80, 250)], OFF)
    g.poly([(30, 272), (370, 272), (310, 350), (90, 350)], BROWN)
    g.poly([(204, 30), (252, 46), (204, 62)], RED)
    g.sline([(20, 372), (70, 356), (120, 372), (170, 356), (220, 372), (270, 356), (320, 372), (380, 356)], 16, BLUE, 1)


@sym
def s_lighthouse(g):
    g.poly([(240, 96), (390, 40), (390, 160)], YEL)
    g.poly([(160, 96), (10, 40), (10, 160)], YEL)
    g.poly([(150, 150), (250, 150), (280, 372), (120, 372)], W)
    g.poly([(144, 196), (256, 196), (263, 250), (137, 250)], RED)
    g.poly([(131, 300), (269, 300), (276, 350), (124, 350)], RED)
    g.rect(140, 132, 260, 152, DSTEEL, rad=4)
    g.rect(160, 64, 240, 134, GOLD)
    g.poly([(146, 66), (254, 66), (200, 16)], DSTEEL)


@sym
def s_card(g):
    s = g.sub()
    s.rect(96, 26, 304, 374, W, rad=24)
    s.star(200, 200, 74, 30, 5, PURPLE)
    s.ngon(128, 62, 16, 4, PURPLE)
    s.ngon(272, 338, 16, 4, PURPLE)
    b = g.sub()
    b.rect(96, 26, 304, 374, RED, rad=24)
    b.d.rounded_rectangle((112 * K, 42 * K, 288 * K, 358 * K), radius=14 * K, outline=b.c(W), width=6 * K)
    g.put(b, ang=-16, dx=-40)
    g.put(s, ang=12, dx=34)


@sym
def s_cards(g):
    for ang, col in ((-34, RED), (-12, DK), (12, RED), (34, DK)):
        s = g.sub()
        s.rect(130, 20, 270, 240, W, rad=18)
        if col == RED:
            s.heart(200, 124, 44, RED)
        else:
            s.ngon(200, 124, 42, 4, DK)
        s.circ(152, 46, 9, col)
        s.d.rounded_rectangle((130 * K, 20 * K, 270 * K, 240 * K), radius=18 * K, outline=s.c(GREY), width=4 * K)
        r = g.sub()
        r.put(s, dy=20)
        im = r.im.rotate(-ang, resample=Image.BICUBIC, center=(200 * K, 370 * K))
        g.im.alpha_composite(im)
    g.d = ImageDraw.Draw(g.im)


@sym
def s_scales(g):
    g.shield(200, 200, 182, DBROWN, None)
    m = Image.new("L", g.im.size, 0)
    shape = [(-.8, -.82), (-.4, -.88), (0, -1), (.4, -.88), (.8, -.82), (.8, 0), (.64, .44), (.36, .78), (0, 1), (-.36, .78),
             (-.64, .44), (-.8, 0)]
    ImageDraw.Draw(m).polygon([(x * K, y * K) for x, y in rel(200, 200, 160, shape)], fill=255)
    t = g.sub()
    for row in range(8, -1, -1):
        y = 50 + row * 40
        for i in range(-1, 8):
            x = 40 + i * 54 + (27 if row % 2 else 0)
            t.circ(x, y, 34, DBROWN)
            t.circ(x, y - 5, 29, TAN if (row + i) % 3 else BROWN)
    t.im.putalpha(ImageChops.multiply(t.im.getchannel("A"), m))
    g.put(t)


@sym
def s_sneaker(g):
    for y, x0 in ((150, 20), (200, 6), (250, 26)):
        g.line([(x0, y), (x0 + 70, y)], 14, W)
    g.spoly([(120, 130), (190, 120), (190, 120), (240, 190), (330, 226), (384, 262), (384, 300), (384, 300), (110, 300),
             (110, 300)], BLUE, 2)
    g.rect(100, 288, 390, 330, W, rad=18)
    g.poly([(196, 172), (238, 150), (250, 168), (210, 192)], W)
    g.poly([(226, 200), (268, 180), (280, 198), (240, 222)], W)
    g.rect(112, 120, 196, 150, DBLUE, rad=12)


@sym
def s_plate(g):
    g.circ(200, 200, 132, W)
    g.circ(200, 200, 92, OFF)
    g.ring(200, 200, 92, 6, GREY)
    g.rect(24, 150, 36, 360, GREY, rad=6)
    for x in (10, 30, 50):
        g.rect(x - 5, 40, x + 5, 150, GREY, rad=4)
    g.rect(5, 136, 55, 160, GREY, rad=8)
    g.rect(364, 150, 376, 360, GREY, rad=6)
    g.spoly([(352, 40), (384, 60), (388, 170), (352, 170)], GREY, 1)
    g.sparkle(200, 200, 50, GOLD)


@sym
def s_mudboot(g):
    s = g.sub()
    s_boot(s)
    g.put(s, sc=.86, dy=-26)
    g.spoly([(30, 372), (60, 330), (120, 344), (190, 326), (260, 346), (330, 328), (372, 372)], DBROWN, 2)
    g.drop(56, 262, 26, DBROWN)
    g.drop(350, 236, 22, DBROWN)


@sym
def s_worm(g):
    pts = [(80, 330), (60, 240), (130, 180), (220, 220), (290, 200), (310, 120), (270, 70)]
    g.sline(pts, 76, DRED, 3)
    g.sline(pts, 44, RED, 3)
    g.circ(270, 70, 20, DK)
    g.drop(330, 290, 46, RED)


@sym
def s_hut(g):
    g.rect(100, 200, 300, 370, TAN)
    g.poly([(200, 30), (380, 220), (20, 220)], BROWN)
    for i in range(7):
        x = 60 + i * 47
        g.line([(200, 50), (x, 216)], 6, DBROWN)
    g.rect(166, 262, 234, 370, DBROWN, rad=30)
    g.rect(166, 320, 234, 370, DBROWN)
    g.rect(80, 362, 320, 380, DBROWN, rad=6)


@sym
def s_balloon(g):
    g.sline([(200, 250), (190, 300), (214, 340), (200, 390)], 8, OFF)
    g.ell(200, 136, 118, 132, RED)
    g.poly([(184, 262), (216, 262), (200, 284)], RED)
    g.ell(156, 90, 22, 36, PINK)


@sym
def s_rocket(g):
    s = g.sub()
    s.flame(200, 350, 60)
    s.poly([(130, 220), (70, 330), (140, 300)], RED)
    s.poly([(270, 220), (330, 330), (260, 300)], RED)
    s.spoly([(200, 6), (200, 6), (262, 110), (270, 240), (250, 310), (150, 310), (130, 240), (138, 110)], OFF, 2)
    s.circ(200, 150, 36, BLUE)
    s.ring(200, 150, 36, 10, GREY)
    s.rect(150, 286, 250, 312, GREY, rad=6)
    g.put(s, ang=40)


@sym
def s_monkey(g):
    for sx in (-1, 1):
        g.circ(200 + sx * 150, 170, 56, BROWN)
        g.circ(200 + sx * 150, 170, 32, TAN)
    g.circ(200, 190, 150, BROWN)
    g.circ(152, 160, 62, TAN)
    g.circ(248, 160, 62, TAN)
    g.ell(200, 260, 104, 78, TAN)
    g.circ(152, 160, 20, DK)
    g.circ(248, 160, 20, DK)
    g.circ(186, 232, 8, DBROWN)
    g.circ(214, 232, 8, DBROWN)
    g.arc(200, 250, 54, 30, 150, 9, DBROWN)


@sym
def s_comet(g):
    g.poly([(20, 30), (300, 170), (190, 300)], BLUE)
    g.poly([(60, 70), (290, 190), (210, 280)], CYAN)
    g.poly([(120, 130), (280, 210), (230, 268)], ICE)
    g.circ(270, 260, 96, W)
    g.circ(250, 244, 26, ICE)
    g.sparkle(340, 70, 40, W)
    g.sparkle(70, 300, 34, W)


@sym
def s_lotus(g):
    petal = [(0, -1), (0, -1), (.42, -.3), (.36, .4), (0, .7), (-.36, .4), (-.42, -.3)]
    for ang, col in ((-72, DPURPLE), (72, DPURPLE), (-40, PURPLE), (40, PURPLE), (0, PINK)):
        s = g.sub()
        s.spoly(rel(200, 200, 170, petal), col)
        im = s.im.rotate(-ang, resample=Image.BICUBIC, center=(200 * K, 320 * K))
        g.im.alpha_composite(im)
    g.d = ImageDraw.Draw(g.im)
    g.spoly([(60, 330), (200, 300), (340, 330), (200, 380)], GREEN, 1)
    g.circ(200, 120, 18, YEL)


@sym
def s_footprints(g):
    for dx, dy, ang in ((-70, 60, -14), (70, -50, 14)):
        s = g.sub()
        s.ell(200, 170, 62, 100, OFF)
        s.ell(200, 320, 46, 44, OFF)
        for y in (130, 164, 198):
            s.rect(150, y, 250, y + 12, DK)
        g.put(s, ang=ang, sc=.72, dx=dx, dy=dy)


@sym
def s_spikes(g):
    for i, h in enumerate((150, 230, 300, 230, 150)):
        x = 60 + i * 70
        g.poly([(x - 34, 330), (x + 34, 330), (x, 330 - h)], OFF)
        g.poly([(x, 330), (x + 34, 330), (x, 330 - h)], GREY)
    g.rect(14, 322, 386, 372, DSTEEL, rad=12)
    for x in (50, 200, 350):
        g.circ(x, 347, 10, GREY)


@sym
def s_gate(g):
    g.spoly([(10, 60), (10, 60), (200, 86), (390, 60), (390, 60), (380, 104), (200, 128), (20, 104)], RED, 1)
    g.rect(50, 150, 350, 184, RED, rad=6)
    for x in (110, 290):
        g.poly([(x - 20, 110), (x + 20, 110), (x + 26, 372), (x - 26, 372)], RED)
        g.rect(x - 36, 356, x + 36, 380, DK, rad=6)
    g.rect(184, 120, 216, 184, DRED)
    g.coin(200, 280, 46)


@sym
def s_cloud(g):
    g.cloud(200, 170, 200, OFF)
    for x in (120, 200, 280):
        g.arrow(x, 280, x, 372, 14, CYAN, head=2.2)


@sym
def s_terminal(g):
    g.rect(50, 40, 350, 270, GREY, rad=18)
    g.rect(70, 60, 330, 250, DK, rad=8)
    g.line([(110, 120), (150, 155), (110, 190)], 16, GREEN)
    g.line([(176, 196), (250, 196)], 16, GREEN)
    g.poly([(30, 290), (370, 290), (396, 356), (4, 356)], OFF)
    g.rect(150, 312, 250, 336, GREY, rad=6)


@sym
def s_hatch(g):
    g.rect(40, 30, 360, 370, DSTEEL, rad=40)
    g.circ(200, 200, 136, GREY)
    g.circ(200, 200, 106, OFF)
    for i in range(8):
        x, y = rp(200, 200, 121, i * 45 + 22)
        g.circ(x, y, 9, DK)
    g.ring(200, 200, 58, 16, DSTEEL)
    for a in (0, 60, 120):
        g.line([rp(200, 200, 56, a), rp(200, 200, 56, a + 180)], 14, DSTEEL)
    g.circ(200, 200, 18, RED)


@sym
def s_cratermoon(g):
    g.circ(200, 200, 176, OFF)
    for x, y, r in ((140, 130, 40), (270, 160, 28), (230, 270, 46), (110, 250, 24), (300, 250, 16), (200, 80, 16)):
        g.circ(x, y, r, GREY)
        g.circ(x + r * .14, y + r * .14, r * .76, STEEL)


@sym
def s_eclipse(g):
    for i in range(16):
        g.poly([rp(200, 200, 130, i * 22.5 - 7), rp(200, 200, 130, i * 22.5 + 7), rp(200, 200, 196 if i % 2 else 168, i * 22.5)],
               ORANGE)
    g.circ(200, 200, 148, YEL)
    g.circ(200, 200, 128, DK)
    g.arc(200, 200, 104, 200, 250, 10, DSTEEL)


@sym
def s_coat(g):
    g.spoly([(130, 30), (270, 30), (300, 60), (372, 110), (372, 290), (322, 290), (310, 160), (300, 376), (100, 376), (90, 160),
             (78, 290), (28, 290), (28, 110), (100, 60)], BROWN, 1)
    g.poly([(150, 30), (200, 130), (250, 30), (280, 60), (214, 190), (186, 190), (120, 60)], TAN)
    g.rect(194, 180, 206, 376, DBROWN)
    for y in (220, 270, 320):
        g.circ(176, y, 10, GOLD)
        g.circ(224, y, 10, GOLD)
    g.rect(100, 232, 300, 258, DBROWN)
    g.rect(182, 226, 218, 264, GOLD, rad=6)


@sym
def s_runner(g):
    g.circ(250, 56, 40, OFF)
    g.line([(236, 110), (180, 216)], 44, OFF)
    g.line([(228, 126), (300, 170), (350, 140)], 26, OFF)
    g.line([(220, 122), (140, 126), (100, 180)], 26, OFF)
    g.line([(184, 220), (250, 280), (230, 372)], 32, OFF)
    g.line([(176, 220), (110, 280), (40, 280)], 32, OFF)
    for y, x in ((80, 40), (130, 20), (330, 80)):
        g.line([(x, y), (x + 60, y)], 12, CYAN)


@sym
def s_swords(g):
    for ang in (40, -40):
        s = g.sub()
        s.poly([(200, 0), (224, 40), (224, 270), (176, 270), (176, 40)], OFF)
        s.poly([(200, 0), (224, 40), (224, 270), (200, 270)], GREY)
        s.rect(130, 266, 270, 294, GOLD, rad=10)
        s.rect(184, 290, 216, 360, DBROWN)
        s.circ(200, 372, 22, GOLD)
        g.put(s, ang=ang)


@sym
def s_pickaxe(g):
    s = g.sub()
    s.rect(184, 60, 216, 392, BROWN, rad=10)
    s.spoly([(20, 150), (20, 150), (110, 70), (200, 44), (290, 70), (380, 150), (380, 150), (290, 116), (200, 104),
             (110, 116)], GREY, 2)
    s.rect(170, 50, 230, 116, DSTEEL, rad=8)
    g.put(s, ang=38)
    g.sparkle(64, 330, 44, GOLD)


@sym
def s_shell(g):
    g.burst(200, 200, 196, 128, 12, ORANGE)
    s = g.sub()
    s.spoly([(200, 20), (200, 20), (250, 110), (254, 180), (146, 180), (150, 110)], DSTEEL, 2)
    s.rect(146, 176, 254, 196, GOLD)
    s.rect(146, 196, 254, 350, GREEN)
    s.rect(140, 340, 260, 372, GOLD, rad=6)
    g.put(s, ang=35, sc=.9)


@sym
def s_barricade(g):
    for x in (90, 310):
        g.rect(x - 14, 60, x + 14, 376, DSTEEL, rad=6)
        g.circ(x, 50, 26, ORANGE)
    for y in (110, 230):
        g.rect(20, y, 380, y + 70, W, rad=8)
        for i in range(5):
            x = 30 + i * 74
            g.poly([(x, y + 70), (x + 34, y + 70), (x + 70, y), (x + 36, y)], ORANGE)
    g.rect(50, 364, 130, 384, DSTEEL, rad=6)
    g.rect(270, 364, 350, 384, DSTEEL, rad=6)


@sym
def s_candle(g):
    g.circ(200, 110, 96, ORANGE)
    g.circ(200, 110, 96, None)
    g.flame(200, 96, 86)
    g.rect(194, 170, 206, 210, DK)
    g.rect(140, 200, 260, 350, OFF, rad=10)
    g.spoly([(140, 200), (260, 200), (260, 240), (236, 262), (224, 230), (200, 250), (176, 226), (160, 270), (140, 250)], W, 1)
    g.rect(90, 340, 310, 376, GOLD, rad=14)


@sym
def s_rat(g):
    g.sline([(110, 290), (40, 300), (30, 230), (80, 190)], 14, PINK)
    g.ell(180, 260, 120, 86, GREY)
    g.spoly([(220, 190), (300, 190), (384, 262), (384, 262), (300, 310), (230, 320)], GREY, 2)
    g.circ(268, 172, 44, GREY)
    g.circ(268, 172, 26, PINK)
    g.circ(318, 236, 12, DK)
    g.circ(380, 262, 13, PINK)
    g.rect(120, 330, 170, 352, PINK, rad=10)
    g.rect(240, 322, 290, 344, PINK, rad=10)
    g.line([(350, 276), (390, 300)], 5, OFF)
    g.line([(350, 270), (394, 280)], 5, OFF)


@sym
def s_sunrise(g):
    for i in range(7):
        a = 180 + i * 30
        g.line([rp(200, 270, 150, a), rp(200, 270, 194, a)], 20, ORANGE)
    g.pie(200, 270, 124, 180, 360, YEL)
    g.rect(10, 264, 390, 292, BLUE, rad=12)
    g.rect(60, 316, 340, 338, CYAN, rad=10)
    g.rect(120, 360, 280, 380, CYAN, rad=10)


@sym
def s_mirror(g):
    g.rect(184, 240, 216, 390, BROWN, rad=12)
    g.ell(200, 140, 116, 132, GOLD)
    g.ell(200, 140, 94, 110, ICE)
    g.line([(150, 110), (210, 60)], 14, W)
    g.line([(170, 160), (250, 96)], 10, W)
    g.cloud(300, 280, 110, GREY)


@sym
def s_taxi(g):
    g.rect(160, 30, 240, 76, GOLD, rad=8)
    for i in range(4):
        g.rect(166 + i * 18, 40 + (i % 2) * 13, 184 + i * 18, 53 + (i % 2) * 13, DK)
    g.spoly([(110, 80), (290, 80), (330, 180), (70, 180)], GOLD, 1)
    g.poly([(128, 100), (272, 100), (300, 172), (100, 172)], ICE)
    g.rect(30, 170, 370, 320, GOLD, rad=30)
    g.rect(120, 230, 280, 280, DK, rad=10)
    g.circ(76, 226, 26, W)
    g.circ(324, 226, 26, W)
    g.rect(50, 310, 120, 370, DK, rad=10)
    g.rect(280, 310, 350, 370, DK, rad=10)


@sym
def s_cat(g):
    g.poly([(60, 30), (170, 110), (70, 190)], DSTEEL)
    g.poly([(340, 30), (230, 110), (330, 190)], DSTEEL)
    g.poly([(84, 70), (140, 112), (88, 150)], PINK)
    g.poly([(316, 70), (260, 112), (312, 150)], PINK)
    g.ell(200, 220, 160, 140, DSTEEL)
    for sx in (-1, 1):
        g.spoly([(200 + sx * 40, 200), (200 + sx * 84, 168), (200 + sx * 130, 196), (200 + sx * 84, 226)], LIME, 1)
        g.ell(200 + sx * 84, 197, 9, 26, DK)
        for dy in (-12, 14):
            g.line([(200 + sx * 50, 280), (200 + sx * 150, 280 + dy)], 5, OFF)
    g.poly([(184, 256), (216, 256), (200, 276)], PINK)


@sym
def s_chips(g):
    for i, (y, col) in enumerate(((330, RED), (290, DK), (250, BLUE))):
        g.ell(140, y, 110, 40, OFF)
        g.ell(140, y - 12, 110, 40, col)
    g.circ(264, 136, 110, RED)
    for i in range(8):
        g.pie(264, 136, 110, i * 45 - 9, i * 45 + 9, W)
    g.circ(264, 136, 80, RED)
    g.ring(264, 136, 62, 7, W)
    g.star(264, 138, 40, 17, 5, W)


@sym
def s_skateboard(g):
    s = g.sub()
    s.spoly([(20, 150), (60, 190), (340, 190), (380, 150), (384, 172), (350, 220), (50, 220), (16, 172)], ORANGE, 1)
    s.rect(84, 218, 130, 240, GREY)
    s.rect(270, 218, 316, 240, GREY)
    s.circ(107, 262, 32, W)
    s.circ(293, 262, 32, W)
    s.circ(107, 262, 12, DSTEEL)
    s.circ(293, 262, 12, DSTEEL)
    g.put(s, ang=-14)
    for y, x in ((300, 10), (340, 40)):
        g.line([(x, y), (x + 90, y - 22)], 12, CYAN)


@sym
def s_castle(g):
    g.rect(110, 170, 290, 376, OFF)
    for x in (30, 290):
        g.rect(x, 90, x + 80, 376, GREY)
        for i in range(3):
            g.rect(x - 8 + i * 34, 50, x + 20 + i * 34, 100, GREY)
    for i in range(4):
        g.rect(112 + i * 50, 136, 138 + i * 50, 176, OFF)
    g.rect(162, 250, 238, 376, DBROWN, rad=38)
    g.rect(162, 300, 238, 376, DBROWN)
    g.rect(56, 150, 84, 200, DK, rad=12)
    g.rect(316, 150, 344, 200, DK, rad=12)
    g.rect(194, 30, 200, 136, OFF)
    g.poly([(200, 30), (260, 50), (200, 72)], RED)


@sym
def s_bow(g):
    s = g.sub()
    s.arc(90, 200, 190, -62, 62, 26, BROWN)
    a, b = rp(90, 200, 190, -62), rp(90, 200, 190, 62)
    s.line([a, (130, 200), b], 6, OFF)
    s.rect(110, 192, 360, 208, TAN, rad=6)
    s.poly([(396, 200), (336, 166), (336, 234)], GREY)
    s.poly([(110, 200), (80, 170), (130, 170), (150, 200), (130, 230), (80, 230)], RED)
    g.put(s, ang=-45, dx=-10, dy=10)


@sym
def s_rampart(g):
    for i in range(4):
        g.rect(20 + i * 98, 70, 86 + i * 98, 160, OFF)
    g.rect(20, 140, 380, 376, OFF)
    for row in range(5):
        y = 150 + row * 46
        g.rect(20, y, 380, y + 6, GREY)
        for i in range(5):
            x = 30 + i * 80 + (40 if row % 2 else 0)
            g.rect(x, y, x + 6, y + 46, GREY)
    g.arrow(200, 330, 200, 200, 22, RED, head=2.0)


@sym
def s_leaf(g):
    s = g.sub()
    s.spoly([(200, 10), (200, 10), (300, 100), (330, 220), (270, 330), (200, 372), (130, 330), (70, 220), (100, 100)], GREEN, 2)
    s.poly([(200, 10), (200, 372), (130, 330), (70, 220), (100, 100)], DGREEN) if False else None
    s.rect(194, 40, 206, 396, DGREEN, rad=6)
    for y in (120, 180, 240, 300):
        s.line([(200, y), (270, y - 50)], 9, DGREEN)
        s.line([(200, y), (130, y - 50)], 9, DGREEN)
    g.put(s, ang=35)


@sym
def s_mushroom(g):
    g.spoly([(160, 200), (240, 200), (262, 340), (236, 376), (164, 376), (138, 340)], OFF, 2)
    g.pie(200, 220, 180, 180, 360, RED)
    g.ell(200, 220, 180, 34, RED)
    for x, y, r in ((200, 100, 34), (110, 160, 26), (290, 160, 26), (150, 90, 14), (262, 96, 14)):
        g.circ(x, y, r, W)


@sym
def s_bug(g):
    for sx in (-1, 1):
        g.ell(200 + sx * 96, 150, 96, 44, ICE)
        for y, y2 in ((200, 180), (240, 250), (280, 320)):
            g.line([(200 + sx * 30, y), (200 + sx * 130, y2)], 10, DK)
    g.ell(200, 230, 52, 110, DGREEN)
    for y in (200, 240, 280):
        g.rect(152, y, 248, y + 10, LIME)
    g.circ(200, 106, 44, DGREEN)
    g.circ(180, 96, 12, RED)
    g.circ(220, 96, 12, RED)
    g.bolt(330, 290, 76, YEL)


@sym
def s_testtubes(g):
    for x, col, lvl in ((100, GREEN, 190), (200, PURPLE, 150), (300, CYAN, 220)):
        g.rect(x - 34, 30, x + 34, 330, ICE, rad=34)
        g.rect(x - 34, lvl, x + 34, 330, col, rad=34)
        g.rect(x - 34, lvl, x + 34, lvl + 40, col)
        g.rect(x - 44, 20, x + 44, 50, OFF, rad=10)
        g.circ(x - 8, lvl - 24, 9, col)
    g.rect(30, 250, 370, 282, BROWN, rad=8)
    g.rect(20, 350, 380, 380, BROWN, rad=8)


@sym
def s_vest(g):
    g.spoly([(110, 30), (150, 30), (200, 90), (250, 30), (290, 30), (350, 120), (330, 372), (70, 372), (50, 120)], DGREEN, 1)
    g.poly([(150, 30), (200, 90), (250, 30), (228, 30), (200, 62), (172, 30)], DK)
    g.rect(194, 90, 206, 372, DK)
    for x in (90, 226):
        g.rect(x, 170, x + 84, 250, GREEN, rad=8)
        g.rect(x, 270, x + 84, 350, GREEN, rad=8)
        g.rect(x, 170, x + 84, 194, LIME, rad=8)
        g.rect(x, 270, x + 84, 294, LIME, rad=8)


@sym
def s_crate(g):
    g.rect(40, 60, 360, 360, BROWN, rad=10)
    g.rect(66, 86, 334, 334, TAN)
    g.line([(66, 86), (334, 334)], 26, BROWN)
    g.line([(334, 86), (66, 334)], 26, BROWN)
    g.d.rounded_rectangle((40 * K, 60 * K, 360 * K, 360 * K), radius=10 * K, outline=g.c(DBROWN), width=12 * K)
    for x, y in ((56, 76), (344, 76), (56, 344), (344, 344)):
        g.circ(x, y, 8, GREY)


@sym
def s_globe(g):
    g.circ(200, 200, 178, BLUE)
    g.spoly([(110, 80), (190, 70), (220, 130), (170, 190), (190, 260), (150, 320), (90, 250), (60, 160)], GREEN, 2)
    g.spoly([(260, 150), (330, 130), (364, 200), (330, 280), (270, 250)], GREEN, 2)
    g.ring(200, 200, 178, 12, ICE)
    g.d.ellipse(((200 - 80) * K, 22 * K, (200 + 80) * K, 378 * K), outline=g.c(ICE), width=5 * K)
    g.rect(22, 197, 378, 203, ICE)


@sym
def s_planet(g):
    back = g.sub()
    back.d.ellipse((6 * K, 150 * K, 394 * K, 250 * K), outline=back.c(GOLD), width=22 * K)
    g.put(back, ang=-20)
    g.circ(200, 200, 120, PURPLE)
    g.ell(170, 160, 60, 30, PINK)
    g.rect(110, 226, 290, 246, DPURPLE, rad=10)
    front = g.sub()
    front.arc(200, 200, 0, 0, 0, 0, GOLD) if False else None
    front.d.arc((6 * K, 150 * K, 394 * K, 250 * K), 0, 180, fill=front.c(GOLD), width=22 * K)
    g.put(front, ang=-20)


@sym
def s_crystal(g):
    g.poly([(200, 10), (270, 110), (250, 360), (150, 360), (130, 110)], CYAN)
    g.poly([(200, 10), (270, 110), (250, 360), (200, 360)], BLUE)
    g.poly([(200, 10), (200, 110), (130, 110)], ICE)
    g.poly([(80, 150), (124, 210), (130, 360), (60, 360), (40, 220)], PURPLE)
    g.poly([(80, 150), (124, 210), (130, 360), (86, 360)], DPURPLE)
    g.poly([(320, 180), (360, 240), (346, 360), (276, 360), (280, 230)], PURPLE)
    g.poly([(320, 180), (360, 240), (346, 360), (316, 360)], DPURPLE)
    g.sparkle(330, 80, 44, W)


@sym
def s_gift(g):
    g.rect(40, 130, 360, 210, RED, rad=10)
    g.rect(60, 210, 340, 372, RED)
    g.rect(60, 210, 340, 230, DRED)
    g.rect(176, 130, 224, 372, GOLD)
    for sx in (-1, 1):
        g.spoly([(200, 130), (200 + sx * 40, 50), (200 + sx * 110, 36), (200 + sx * 130, 96)], GOLD, 2)
        g.spoly([(200 + sx * 20, 118), (200 + sx * 56, 76), (200 + sx * 96, 70), (200 + sx * 98, 96)], DGOLD, 2)
    g.circ(200, 124, 24, YEL)


@sym
def s_galaxy(g):
    for off, col in ((0, PURPLE), (180, CYAN)):
        pts = [rp(200, 200, 14 + i * 0.36, i + off) for i in range(0, 470, 10)]
        g.line(pts, 34, col)
    g.circ(200, 200, 42, W)
    for x, y, s in ((60, 80, 26), (340, 320, 26), (330, 60, 18), (60, 330, 18)):
        g.sparkle(x, y, s, W)


@sym
def s_mute(g):
    g.rect(30, 140, 130, 260, GREY, rad=10)
    g.poly([(100, 140), (230, 40), (230, 360), (100, 260)], OFF)
    g.line([(270, 140), (380, 260)], 30, RED)
    g.line([(380, 140), (270, 260)], 30, RED)


@sym
def s_helmet(g):
    g.pie(200, 220, 176, 180, 360, DGREEN)
    g.rect(24, 210, 376, 262, DGREEN, rad=10)
    g.spoly([(10, 250), (390, 250), (396, 290), (4, 290)], GREEN, 1)
    g.arc(200, 220, 130, 200, 250, 14, GREEN)
    g.line([(110, 288), (140, 350), (200, 366), (260, 350), (290, 288)], 12, TAN)
    g.star(200, 150, 44, 18, 5, OFF)


@sym
def s_dna(g):
    n = 26
    a = [(200 + 90 * math.sin(i / (n - 1) * math.pi * 2.5), 14 + i * 372 / (n - 1)) for i in range(n)]
    b = [(400 - x, y) for x, y in a]
    for i in range(1, n - 1, 2):
        if abs(a[i][0] - b[i][0]) > 40:
            g.line([a[i], b[i]], 10, OFF)
    g.line(a, 28, CYAN)
    g.line(b, 28, PINK)


@sym
def s_demon(g):
    for sx in (-1, 1):
        g.spoly([(200 + sx * 90, 140), (200 + sx * 130, 60), (200 + sx * 186, 14), (200 + sx * 180, 100), (200 + sx * 150, 170)],
                OFF, 2)
    g.spoly([(70, 130), (200, 90), (330, 130), (340, 250), (270, 350), (200, 380), (130, 350), (60, 250)], RED, 2)
    for sx in (-1, 1):
        g.poly([(200 + sx * 30, 220), (200 + sx * 130, 170), (200 + sx * 120, 232), (200 + sx * 60, 244)], YEL)
        g.circ(200 + sx * 84, 218, 12, DK)
    g.poly([(140, 290), (260, 290), (240, 330), (160, 330)], DK)
    for x in (160, 190, 220):
        g.poly([(x, 290), (x + 20, 290), (x + 10, 312)], W)


@sym
def s_vibro(g):
    s = g.sub()
    s.poly([(200, 8), (236, 80), (236, 240), (164, 240), (164, 100)], OFF)
    s.poly([(200, 8), (236, 80), (236, 240), (204, 240), (204, 30)], CYAN)
    s.rect(140, 236, 260, 262, DSTEEL, rad=8)
    s.rect(172, 258, 228, 390, DK, rad=14)
    s.circ(200, 300, 12, RED)
    for sx in (-1, 1):
        s.arc(200 + sx * 20, 130, 80, -30 if sx > 0 else 150, 30 if sx > 0 else 210, 12, YEL)
        s.arc(200 + sx * 20, 130, 126, -24 if sx > 0 else 156, 24 if sx > 0 else 204, 12, YEL)
    g.put(s, ang=40)


@sym
def s_warp(g):
    for i in range(16):
        a = i * 22.5 + 6
        g.poly([rp(200, 200, 50, a), rp(200, 200, 196 if i % 2 else 160, a - 3.2), rp(200, 200, 196 if i % 2 else 160, a + 3.2)],
               ICE if i % 2 else CYAN)
    g.circ(200, 200, 30, W)
    g.ring(200, 200, 60, 6, BLUE)


@sym
def s_pocket(g):
    for x, ang in ((140, -14), (200, 0), (260, 14)):
        s = g.sub()
        s.bullet(200, 110, 46, 190)
        g.put(s, ang=ang, dx=x - 200)
    g.spoly([(50, 150), (350, 150), (350, 150), (350, 290), (200, 380), (50, 290), (50, 150)], DBLUE, 1)
    g.rect(50, 150, 350, 190, BLUE)
    for sx in (-1, 1):
        g.circ(200 + sx * 128, 170, 10, GOLD)
    g.line([(76, 204), (76, 280), (200, 352), (324, 280), (324, 204)], 5, GOLD)


@sym
def s_mug(g):
    g.ring(300, 230, 62, 26, OFF)
    g.rect(70, 110, 290, 372, ICE, rad=20)
    g.rect(90, 150, 270, 352, GOLD, rad=10)
    for x in (140, 200):
        g.rect(x, 180, x + 16, 320, YEL, rad=8)
    for x, y, r in ((100, 110, 44), (160, 90, 50), (230, 96, 48), (280, 120, 36)):
        g.circ(x, y, r, W)
    g.rect(70, 110, 300, 150, W, rad=20)
    g.spoly([(100, 140), (140, 140), (136, 200), (120, 216), (104, 200)], W, 1)


@sym
def s_mugs(g):
    for ang, dx in ((-14, -70), (14, 70)):
        s = g.sub()
        s.rect(110, 130, 290, 372, ICE, rad=18)
        s.rect(128, 170, 272, 352, GOLD, rad=10)
        for x, y, r in ((130, 130, 38), (190, 112, 44), (250, 120, 40)):
            s.circ(x, y, r, W)
        s.rect(110, 126, 290, 166, W, rad=18)
        g.put(s, ang=ang, sc=.78, dx=dx, dy=30)
    g.burst(200, 70, 60, 26, 8, YEL)


@sym
def s_lungs(g):
    g.rect(188, 20, 212, 170, OFF, rad=10)
    g.line([(200, 160), (150, 200)], 20, OFF)
    g.line([(200, 160), (250, 200)], 20, OFF)
    for sx in (-1, 1):
        g.spoly([(200 + sx * 30, 120), (200 + sx * 100, 80), (200 + sx * 170, 180), (200 + sx * 180, 310), (200 + sx * 120, 370),
                 (200 + sx * 40, 330), (200 + sx * 26, 220)], PINK, 2)
        g.sline([(200 + sx * 50, 210), (200 + sx * 90, 240), (200 + sx * 130, 230)], 9, RED)
        g.sline([(200 + sx * 90, 240), (200 + sx * 100, 300)], 9, RED)


@sym
def s_bone(g):
    s = g.sub()
    s.rect(80, 172, 320, 228, OFF, rad=10)
    for x in (70, 330):
        s.circ(x, 160, 46, OFF)
        s.circ(x, 240, 46, OFF)
    g.put(s, ang=-40)
    g.sparkle(320, 300, 44, GOLD)


@sym
def s_bricks(g):
    g.rect(20, 50, 380, 350, DBROWN, rad=8)
    for row in range(5):
        y = 58 + row * 58
        for i in range(-1, 4):
            x = 28 + i * 118 + (59 if row % 2 else 0)
            x0, x1 = max(28, x), min(372, x + 108)
            if x1 - x0 > 8:
                g.rect(x0, y, x1, y + 48, RED if (row + i) % 3 else ORANGE, rad=4)


@sym
def s_train(g):
    for x in (110, 170, 240):
        g.circ(x, 60 - (x - 110) * .3, 34 - (x - 110) * .08, OFF)
    g.rect(84, 96, 136, 170, DK, rad=6)
    g.rect(70, 86, 150, 108, DK, rad=6)
    g.rect(40, 160, 270, 310, RED, rad=30)
    g.rect(230, 90, 370, 310, DRED, rad=12)
    g.rect(214, 70, 386, 100, DK, rad=8)
    g.rect(262, 130, 338, 200, ICE, rad=8)
    g.rect(30, 220, 380, 244, GOLD)
    g.poly([(40, 300), (40, 340), (6, 340)], GREY)
    for x, r in ((100, 40), (190, 40), (310, 52)):
        g.circ(x, 372 - r, r, DK)
        g.circ(x, 372 - r, r * .45, GREY)
    g.circ(64, 200, 18, YEL)


@sym
def s_roast(g):
    g.ell(200, 330, 186, 40, OFF)
    g.ell(190, 220, 150, 110, BROWN)
    g.ell(170, 190, 90, 50, ORANGE)
    for sx, x in ((-1, 90), (1, 290)):
        s = g.sub()
        s.ell(200, 230, 54, 76, DBROWN)
        s.rect(188, 110, 212, 180, OFF, rad=6)
        s.circ(186, 108, 18, OFF)
        s.circ(214, 108, 18, OFF)
        g.put(s, ang=sx * 50, dx=x - 200, dy=10)
    for x in (150, 200, 250):
        g.sline([(x, 80), (x - 14, 54), (x + 10, 30), (x, 6)], 9, OFF)


@sym
def s_gear(g):
    g.gear(200, 200, 186, GREY, teeth=10, hole=None)
    g.circ(200, 200, 100, DSTEEL)
    g.gear(200, 200, 80, OFF, teeth=6, hole=DK)


@sym
def s_wrench(g):
    s = g.sub()
    s.rect(170, 110, 230, 310, GREY, rad=10)
    s.circ(200, 80, 80, GREY)
    s.rect(172, -10, 228, 84, None)
    s.circ(200, 330, 60, GREY)
    s.circ(200, 336, 24, DK)
    g.put(s, ang=40)
    g.sparkle(320, 300, 40, GOLD)
    g.sparkle(84, 96, 32, GOLD)


@sym
def s_burst_cells(g):
    g.burst(200, 200, 190, 104, 10, CYAN)
    g.circ(200, 200, 84, GREEN)
    for i in range(6):
        x, y = rp(200, 200, 150, i * 60 + 12)
        g.circ(x, y, 26, GREEN)
        g.circ(x - 6, y - 6, 9, LIME)
    g.circ(176, 176, 26, LIME)
    g.circ(226, 220, 16, DGREEN)


@sym
def s_jar(g):
    g.rect(110, 20, 290, 80, RED, rad=12)
    g.rect(130, 76, 270, 110, ICE)
    g.rect(70, 100, 330, 376, ICE, rad=50)
    g.rect(86, 170, 314, 360, ORANGE, rad=40)
    g.rect(86, 170, 314, 220, ORANGE)
    g.rect(110, 210, 290, 320, W, rad=10)
    g.qmark(200, 262, 46, 16, RED)


@sym
def s_berries(g):
    g.sline([(200, 130), (220, 70), (280, 30)], 12, DGREEN)
    g.spoly([(220, 76), (280, 20), (360, 30), (330, 90), (260, 104)], GREEN, 2)
    for x, y in ((130, 190), (270, 190), (200, 150), (90, 280), (200, 270), (310, 280), (150, 340), (254, 340)):
        g.circ(x, y, 60, DRED)
        g.circ(x, y, 52, RED)
        g.circ(x - 18, y - 18, 13, PINK)


@sym
def s_blaster(g):
    g.rect(40, 110, 340, 190, DSTEEL, rad=14)
    g.rect(300, 126, 390, 174, GREY, rad=8)
    g.rect(60, 80, 240, 116, GREY, rad=8)
    g.poly([(70, 180), (170, 180), (140, 360), (50, 360)], BROWN)
    g.arc(210, 200, 44, 20, 160, 12, GREY)
    g.rect(100, 136, 280, 164, DK, rad=10)
    g.rect(110, 142, 230, 158, ORANGE, rad=8)
    g.bolt(300, 290, 86, YEL)


@sym
def s_parachute(g):
    g.pie(200, 190, 180, 180, 360, RED)
    for x in (80, 200, 320):
        g.pie(x, 190, 60, 0, 180, None) if False else None
    g.pie(200, 190, 108, 180, 360, W)
    g.pie(200, 190, 36, 180, 360, RED)
    for x in (22, 110, 290, 378):
        g.line([(x, 190), (200, 300)], 6, OFF)
    g.rect(140, 280, 260, 384, BROWN, rad=8)
    g.line([(150, 290), (250, 374)], 12, DBROWN)
    g.line([(250, 290), (150, 374)], 12, DBROWN)


@sym
def s_wisp(g):
    for x, y, r in ((70, 340, 22), (120, 300, 34), (170, 250, 50)):
        g.circ(x, y, r, BLUE)
    g.circ(240, 160, 140, BLUE)
    g.circ(240, 160, 104, CYAN)
    g.circ(240, 160, 62, W)
    for x, y, sz in ((60, 80, 30), (350, 330, 30), (50, 200, 18)):
        g.sparkle(x, y, sz, W)


@sym
def s_pumpkin(g):
    g.spoly([(190, 80), (190, 30), (230, 14), (240, 40), (216, 50), (214, 84)], DGREEN, 1)
    for x, rx, col in ((90, 80, DGOLD), (310, 80, DGOLD), (140, 86, ORANGE), (260, 86, ORANGE), (200, 80, ORANGE)):
        g.ell(x, 220, rx, 148, col)
    g.ell(200, 220, 60, 148, ORANGE)
    g.poly([(110, 190), (170, 190), (140, 140)], DK)
    g.poly([(230, 190), (290, 190), (260, 140)], DK)
    g.poly([(100, 250), (300, 250), (260, 320), (230, 290), (200, 320), (170, 290), (140, 320)], DK)


@sym
def s_web(g):
    for i in range(8):
        g.line([(200, 200), rp(200, 200, 190, i * 45 + 22.5)], 8, OFF)
    for r in (64, 122, 180):
        pts = []
        for i in range(8):
            a = i * 45 + 22.5
            pts.append(rp(200, 200, r, a))
            pts.append(rp(200, 200, r * .84, a + 22.5))
        g.line(pts, 7, OFF, closed=True)
    g.ell(200, 214, 30, 38, DK)
    g.circ(200, 172, 20, DK)
    for sx in (-1, 1):
        for dy in (-30, 0, 30):
            g.line([(200 + sx * 20, 210), (200 + sx * 62, 204 + dy)], 6, DK)
    g.poly([(188, 206), (212, 206), (200, 236)], RED)


@sym
def s_dome(g):
    g.pie(200, 300, 186, 180, 360, CYAN)
    g.pie(200, 300, 160, 180, 360, BLUE)
    for x, y in ((200, 190), (128, 232), (272, 232), (200, 274)):
        g.ngon(x, y, 44, 6, CYAN, rot=0)
        g.ngon(x, y, 34, 6, BLUE, rot=0)
    g.rect(10, 290, 390, 322, OFF, rad=10)
    g.person(200, 250, 54, W)


@sym
def s_swoosh(g):
    g.spoly([(10, 130), (140, 220), (300, 250), (300, 200), (396, 290), (290, 372), (290, 320), (120, 300)], CYAN, 2)
    g.spoly([(40, 70), (150, 140), (260, 160), (150, 172)], ICE, 2)
    g.burst(340, 130, 56, 22, 8, YEL)


@sym
def s_forked(g):
    g.bolt(200, 200, 190, PURPLE)
    g.bolt(200, 200, 150, W)
    g.poly([(150, 220), (40, 300), (86, 300), (20, 388), (130, 292), (92, 292)], PURPLE)
    g.poly([(260, 170), (372, 250), (330, 250), (386, 340), (290, 250), (326, 250)], PURPLE)


@sym
def s_bandage(g):
    for ang in (45, -45):
        s = g.sub()
        s.rect(10, 140, 390, 260, TAN, rad=60)
        s.rect(140, 140, 260, 260, OFF)
        for x in (166, 200, 234):
            for y in (170, 200, 230):
                s.circ(x, y, 7, TAN)
        for x in (50, 80, 320, 350):
            for y in (180, 220):
                s.circ(x, y, 5, BROWN)
        g.put(s, ang=ang)


@sym
def s_wishbone(g):
    g.sline([(70, 372), (110, 230), (170, 130), (200, 60)], 34, OFF, 3)
    g.sline([(330, 372), (290, 230), (230, 130), (200, 60)], 34, OFF, 3)
    g.rect(182, 16, 218, 100, OFF, rad=16)
    g.sparkle(200, 250, 60, GOLD)
    g.sparkle(330, 90, 36, YEL)


@sym
def s_roulette(g):
    g.circ(200, 200, 188, DSTEEL)
    for a, col in ((180, ORANGE), (270, CYAN), (0, YEL), (90, PURPLE)):
        g.pie(200, 200, 164, a, a + 90, col)
    g.rect(194, 36, 206, 364, DSTEEL)
    g.rect(36, 194, 364, 206, DSTEEL)
    g.flame(120, 120, 46, RED, None)
    g.snow(280, 120, 40, 8, W)
    g.bolt(280, 280, 46, DK)
    g.burst(120, 280, 44, 20, 8, W)
    g.circ(200, 200, 34, OFF)
    g.poly([(200, 150), (222, 204), (178, 204)], RED)


@sym
def s_battery(g):
    g.rect(150, 14, 250, 56, GREY, rad=8)
    g.rect(80, 46, 320, 384, OFF, rad=30)
    g.rect(104, 70, 296, 360, DK, rad=14)
    g.rect(116, 150, 284, 348, GREEN, rad=8)
    g.bolt(200, 220, 104, YEL)


@sym
def s_hood(g):
    g.spoly([(200, 10), (310, 70), (350, 200), (372, 380), (28, 380), (50, 200), (90, 70)], DSTEEL, 2)
    g.spoly([(200, 70), (270, 110), (290, 200), (250, 290), (200, 310), (150, 290), (110, 200), (130, 110)], DK, 2)
    for sx in (-1, 1):
        g.spoly([(200 + sx * 20, 200), (200 + sx * 50, 180), (200 + sx * 78, 196), (200 + sx * 50, 214)], CYAN, 1)
    for i in range(9):
        a = 200 + i * 17.5
        if i % 2 == 0:
            g.line([rp(200, 220, 196, a), rp(200, 220, 196, a + 8)], 8, CYAN)


@sym
def s_push(g):
    s = g.sub()
    s_hand(s)
    g.put(s, sc=.72, dx=-64, dy=20)
    for r in (120, 180, 240):
        g.arc(120, 200, r, -34, 34, 22, CYAN)


@sym
def s_leap(g):
    g.arc(200, 380, 150, 190, 300, 26, CYAN)
    g.arrow(200, 250, 200, 20, 54, W, head=1.5)
    g.arrow(310, 290, 310, 130, 34, CYAN, head=1.6)
    g.arrow(90, 290, 90, 130, 34, CYAN, head=1.6)
    g.rect(120, 350, 280, 376, OFF, rad=12)


@sym
def s_snake(g):
    pts = [(330, 90), (240, 60), (130, 90), (110, 170), (200, 210), (290, 240), (290, 320), (190, 350), (70, 330)]
    g.sline(pts, 56, DGREEN, 3)
    g.sline(pts, 30, GREEN, 3)
    g.ell(330, 90, 50, 38, DGREEN)
    g.circ(340, 78, 9, YEL)
    g.line([(374, 96), (396, 84)], 6, RED)
    g.line([(374, 96), (396, 110)], 6, RED)
    g.snow(70, 110, 40, 8, ICE)


@sym
def s_datachip(g):
    for i in range(4):
        t = 110 + i * 60
        g.rect(t - 9, 20, t + 9, 380, GOLD, rad=6)
        g.rect(20, t - 9, 380, t + 9, GOLD, rad=6)
    g.rect(60, 60, 340, 340, DK, rad=24)
    g.rect(84, 84, 316, 316, DSTEEL, rad=12)
    g.line([(110, 210), (150, 210), (172, 150), (204, 262), (230, 190), (250, 210), (290, 210)], 14, GREEN)
    g.circ(290, 110, 12, RED)


@sym
def s_discharge(g):
    g.ring(200, 200, 170, 14, CYAN)
    for i in range(6):
        s = g.sub()
        s.bolt(200, 80, 74, YEL)
        g.put(s, ang=i * 60)
    g.circ(200, 200, 50, W)
    g.circ(200, 200, 26, CYAN)


@sym
def s_kyber(g):
    g.ring(200, 200, 170, 20, W)
    for a in (0, 90, 180, 270):
        g.line([rp(200, 200, 140, a), rp(200, 200, 194, a)], 18, W)
    g.poly([(200, 50), (250, 130), (250, 270), (200, 350), (150, 270), (150, 130)], RED)
    g.poly([(200, 50), (250, 130), (250, 270), (200, 350)], DRED)
    g.poly([(200, 50), (200, 130), (150, 130)], PINK)


@sym
def s_syringe(g):
    s = g.sub()
    s.rect(196, 0, 204, 80, GREY)
    s.rect(180, 70, 220, 96, GREY, rad=4)
    s.rect(150, 90, 250, 290, ICE, rad=12)
    s.rect(162, 150, 238, 280, GREEN, rad=6)
    for y in (130, 170, 210, 250):
        s.rect(150, y, 190, y + 7, DSTEEL)
    s.rect(120, 284, 280, 308, GREY, rad=8)
    s.rect(188, 300, 212, 370, GREY)
    s.rect(140, 362, 260, 390, GREY, rad=10)
    g.put(s, ang=-140)
    g.drop(70, 330, 32, GREEN)


@sym
def s_hoverbot(g):
    g.rect(194, 20, 206, 90, GREY)
    g.circ(200, 22, 16, RED)
    g.circ(200, 200, 130, GREY)
    g.pie(200, 200, 130, 0, 180, DSTEEL)
    g.rect(64, 186, 336, 214, DK)
    g.circ(200, 190, 56, DK)
    g.circ(200, 190, 36, CYAN)
    g.circ(212, 178, 11, W)
    for sx in (-1, 1):
        g.rect(200 + sx * 150 - 22, 150, 200 + sx * 150 + 22, 250, DSTEEL, rad=10)
    g.poly([(150, 330), (250, 330), (226, 384), (174, 384)], CYAN)


@sym
def s_robot(g):
    g.rect(194, 14, 206, 70, GREY)
    g.circ(200, 18, 16, YEL)
    g.rect(60, 64, 340, 290, OFF, rad=40)
    g.rect(90, 110, 310, 200, DK, rad=30)
    g.circ(146, 155, 28, CYAN)
    g.circ(254, 155, 28, CYAN)
    for i in range(5):
        g.rect(130 + i * 30, 230, 150 + i * 30, 264, DSTEEL, rad=4)
    for sx in (-1, 1):
        g.rect(200 + sx * 164 - 18, 130, 200 + sx * 164 + 18, 220, GREY, rad=10)
    g.rect(150, 286, 250, 320, GREY)
    g.rect(90, 316, 310, 384, BLUE, rad=20)


@sym
def s_ticket(g):
    s = g.sub()
    s.rect(20, 100, 380, 300, GOLD, rad=18)
    s.circ(20, 200, 34, None)
    s.circ(380, 200, 34, None)
    for y in range(116, 290, 30):
        s.rect(262, y, 270, y + 16, DGOLD)
    s.star(150, 200, 62, 26, 5, W)
    s.rect(296, 150, 340, 166, DGOLD, rad=6)
    s.rect(296, 190, 340, 206, DGOLD, rad=6)
    s.rect(296, 230, 340, 246, DGOLD, rad=6)
    g.put(s, ang=-24)


@sym
def s_radar(g):
    g.circ(200, 200, 186, DSTEEL)
    g.circ(200, 200, 164, DK)
    g.pie(200, 200, 164, -70, -10, DGREEN)
    for r in (56, 110, 164):
        g.ring(200, 200, r, 6, GREEN)
    g.rect(197, 36, 203, 364, GREEN)
    g.rect(36, 197, 364, 203, GREEN)
    g.line([(200, 200), rp(200, 200, 160, -10)], 9, LIME)
    g.circ(270, 130, 16, RED)
    g.circ(120, 260, 11, LIME)


@sym
def s_bullet_ice(g):
    s = g.sub()
    s.bullet(200, 200, 110, 340, body=CYAN, tip=ICE, rim=BLUE)
    g.put(s, ang=30, dx=-40)
    g.snow(300, 110, 76, 14, W)


@sym
def s_flask(g):
    g.rect(150, 16, 250, 46, OFF, rad=10)
    g.poly([(166, 40), (234, 40), (234, 150), (350, 340), (330, 380), (70, 380), (50, 340), (166, 150)], ICE)
    g.poly([(128, 250), (272, 250), (330, 344), (318, 364), (82, 364), (70, 344)], CYAN)
    for x, y, r in ((170, 300, 16), (232, 320, 11), (210, 270, 8)):
        g.circ(x, y, r, W)
    g.snow(200, 150, 44, 9, BLUE)


@sym
def s_volcano(g):
    g.flame(200, 80, 76)
    for x, y in ((100, 60), (300, 70), (60, 130), (340, 140)):
        g.circ(x, y, 13, ORANGE)
    g.poly([(140, 130), (260, 130), (384, 376), (16, 376)], DBROWN)
    g.spoly([(140, 130), (260, 130), (270, 190), (240, 260), (224, 200), (200, 300), (176, 190), (150, 230), (136, 170)],
            ORANGE, 1)
    g.rect(134, 118, 266, 146, ORANGE, rad=14)


@sym
def s_shield_flame(g):
    g.shield(200, 200, 182, STEEL, OFF)
    g.flame(200, 200, 112)


@sym
def s_shield_snow(g):
    g.shield(200, 200, 182, STEEL, DBLUE)
    g.snow(200, 192, 96, 15, W)


@sym
def s_shield_cross(g):
    g.shield(200, 200, 182, GREY, W)
    g.rect(176, 70, 224, 330, RED)
    g.rect(86, 130, 314, 178, RED)


@sym
def s_shield_star(g):
    g.shield(200, 200, 182, STEEL, DRED)
    g.star(200, 190, 92, 38, 5, W)


@sym
def s_shield_back(g):
    g.shield(200, 200, 182, STEEL, OFF)
    g.arc(200, 210, 70, 120, 420, 26, RED)
    g.poly([(120, 150), (190, 170), (130, 226)], RED)


@sym
def s_thermo(g):
    g.rect(160, 14, 240, 300, OFF, rad=40)
    g.circ(200, 300, 84, OFF)
    g.rect(184, 120, 216, 300, RED, rad=12)
    g.circ(200, 300, 58, RED)
    for y in (70, 110, 150, 190):
        g.rect(250, y, 290, y + 10, OFF, rad=4)
    g.flame(84, 150, 70)


@sym
def s_factory(g):
    for x, y, r in ((110, 60, 30), (150, 30, 24), (250, 70, 26)):
        g.circ(x, y, r, GREY)
    g.rect(70, 90, 130, 240, DSTEEL)
    g.rect(210, 110, 262, 240, DSTEEL)
    g.rect(70, 90, 130, 112, RED)
    g.rect(210, 110, 262, 132, RED)
    g.poly([(30, 372), (30, 230), (140, 170), (140, 230), (250, 170), (250, 230), (370, 170), (370, 372)], OFF)
    for x in (70, 170, 270):
        g.rect(x, 270, x + 56, 320, ORANGE, rad=4)
    g.rect(20, 362, 380, 384, DSTEEL, rad=4)


@sym
def s_crucible(g):
    g.spoly([(250, 120), (330, 150), (360, 230), (340, 320), (330, 380), (300, 320), (300, 240), (270, 180)], ORANGE, 2)
    g.drop(336, 340, 34, YEL)
    s = g.sub()
    s.poly([(80, 110), (320, 110), (290, 300), (110, 300)], DSTEEL)
    s.ell(200, 110, 120, 34, ORANGE)
    s.ell(200, 110, 86, 20, YEL)
    s.rect(60, 96, 100, 124, GREY, rad=8)
    g.put(s, ang=24, dx=-50, dy=-10)
    g.ell(160, 372, 110, 16, ORANGE)


@sym
def s_nut(g):
    g.ngon(200, 200, 186, 6, GREY, rot=0)
    g.ngon(200, 200, 150, 6, OFF, rot=0)
    g.circ(200, 200, 82, DK)
    g.ring(200, 200, 96, 12, GREY)
    for i in range(3):
        g.arc(200, 200, 66 - i * 18, 200, 300, 6, DSTEEL)


@sym
def s_scissors(g):
    for sx in (-1, 1):
        t = g.sub()
        t.poly([(200, 10), (226, 70), (214, 250), (186, 250)], OFF)
        t.ring(200, 310, 60, 24, RED)
        im = t.im.rotate(-sx * 22, resample=Image.BICUBIC, center=(200 * K, 200 * K))
        g.im.alpha_composite(im)
    g.d = ImageDraw.Draw(g.im)
    g.circ(200, 200, 14, DSTEEL)


@sym
def s_bell(g):
    g.circ(200, 46, 30, DGOLD)
    g.spoly([(200, 50), (290, 90), (310, 240), (370, 320), (30, 320), (90, 240), (110, 90)], GOLD, 2)
    g.rect(24, 300, 376, 336, DGOLD, rad=16)
    g.circ(200, 356, 30, DGOLD)
    g.arc(200, 200, 110, 200, 250, 14, YEL)
    for sx in (-1, 1):
        g.arc(200 + sx * 20, 170, 190, -20 if sx > 0 else 160, 20 if sx > 0 else 200, 12, W)


@sym
def s_stairs(g):
    pts = [(20, 376), (20, 300), (110, 300), (110, 220), (200, 220), (200, 140), (290, 140), (290, 60), (380, 60), (380, 376)]
    g.poly(pts, OFF)
    g.line([(20, 300), (110, 300), (110, 220), (200, 220), (200, 140), (290, 140), (290, 60), (380, 60)], 14, GREY)
    g.arrow(60, 210, 210, 50, 24, RED, head=2.2)


@sym
def s_chart(g):
    for i, h in enumerate((90, 150, 220, 300)):
        x = 50 + i * 82
        g.rect(x, 360 - h, x + 58, 360, GREEN if i < 3 else GOLD, rad=6)
    g.rect(20, 356, 380, 380, OFF, rad=8)
    g.arrow(40, 220, 250, 40, 20, W, head=2.4)


@sym
def s_horseshoe(g):
    g.arc(200, 180, 130, 150, 390, 64, GREY)
    for a in (150, 30):
        x, y = rp(200, 180, 130, a)
        g.rect(x - 32, y, x + 32, y + 110, GREY, rad=8)
        g.rect(x - 44, y + 96, x + 44, y + 130, GREY, rad=8)
    for a in (180, 225, 270, 315, 360):
        x, y = rp(200, 180, 130, a)
        g.circ(x, y, 12, DK)
    g.bullet(200, 230, 50, 150)


@sym
def s_cocktail(g):
    g.poly([(40, 60), (360, 60), (212, 220), (188, 220)], ICE)
    g.poly([(96, 100), (304, 100), (206, 206), (194, 206)], LIME)
    g.rect(190, 210, 210, 340, ICE)
    g.rect(110, 336, 290, 366, ICE, rad=14)
    g.line([(150, 150), (330, 10)], 9, BROWN)
    g.circ(170, 136, 26, RED)
    g.circ(300, 70, 50, YEL)
    g.circ(300, 70, 36, LIME)


@sym
def s_soda(g):
    g.cup(200, 220, 220, 300, RED, W)


@sym
def s_teacup(g):
    for x in (140, 200, 260):
        g.sline([(x, 120), (x - 16, 86), (x + 12, 56), (x, 20)], 11, OFF)
    g.ring(320, 220, 50, 24, OFF)
    g.pie(190, 160, 150, 0, 180, OFF)
    g.rect(40, 150, 340, 176, OFF, rad=10)
    g.ell(190, 164, 132, 16, BROWN)
    g.ell(190, 350, 170, 26, GREY)
    g.rect(110, 300, 270, 340, OFF, rad=8)


@sym
def s_bat(g):
    half = [(200, 150), (214, 116), (232, 160), (300, 104), (390, 150), (352, 184), (340, 240), (300, 206), (276, 258),
            (244, 220), (200, 290)]
    g.poly(mirror(half)[::-1], DPURPLE)
    g.ell(200, 200, 40, 70, DPURPLE)
    g.circ(184, 176, 9, RED)
    g.circ(216, 176, 9, RED)
    g.poly([(188, 206), (196, 206), (192, 226)], W)
    g.poly([(204, 206), (212, 206), (208, 226)], W)
    g.drop(200, 330, 34, RED)


@sym
def s_dewdrop(g):
    g.drop(200, 200, 186, CYAN)
    g.ring(200, 264, 74, 14, W)
    for a in (0, 90, 180, 270):
        g.line([rp(200, 264, 50, a), rp(200, 264, 100, a)], 12, W)
    g.circ(200, 264, 16, RED)


@sym
def s_trail(g):
    for x, s in ((80, 60), (170, 90)):
        g.flame(x, 372 - s, s, RED, ORANGE)
    g.flame(290, 220, 150)
    for y in (240, 300, 350):
        g.line([(10, y), (80, y)], 12, YEL)


@sym
def s_dynamite(g):
    for x, col in ((120, DRED), (200, RED), (280, DRED)):
        g.rect(x - 40, 120, x + 40, 372, col, rad=10)
    g.rect(60, 190, 340, 226, TAN)
    g.rect(60, 280, 340, 316, TAN)
    g.sline([(200, 120), (200, 80), (240, 60), (270, 40)], 10, OFF)
    g.burst(280, 36, 46, 18, 8, YEL)


@sym
def s_abacus(g):
    g.rect(30, 40, 370, 360, BROWN, rad=18)
    g.rect(56, 66, 344, 334, DK, rad=6)
    for y, n, off in ((110, 3, 0), (200, 4, 1), (290, 2, 0)):
        g.rect(56, y - 4, 344, y + 4, GREY)
        for i in range(n):
            x = (92 + i * 46) if not off else (308 - i * 46)
            g.ell(x, y, 21, 32, GOLD if y != 200 else RED)


@sym
def s_banknote(g):
    for dy, col in ((40, DGREEN), (0, GREEN)):
        g.rect(20, 100 + dy, 380, 280 + dy, col, rad=14)
    g.d.rounded_rectangle((38 * K, 118 * K, 362 * K, 262 * K), radius=8 * K, outline=g.c(W), width=6 * K)
    g.circ(200, 190, 54, W)
    g.star(200, 192, 36, 15, 5, GREEN)
    g.circ(80, 190, 14, W)
    g.circ(320, 190, 14, W)
    g.arc(310, 80, 50, 180, 330, 16, GOLD)
    g.poly(([rp(310, 80, 50, 350), rp(310, 80, 22, 322), rp(310, 80, 78, 322)]), GOLD)


@sym
def s_medkit(g):
    g.arc(200, 100, 54, 180, 360, 22, GREY)
    g.rect(30, 100, 370, 360, W, rad=30)
    g.plus(200, 230, 84, 56, RED)
    g.rect(30, 100, 370, 132, OFF, rad=20)


@sym
def s_lemon(g):
    g.circ(200, 200, 182, GOLD)
    g.circ(200, 200, 160, W)
    for i in range(8):
        a = i * 45
        g.poly([rp(200, 200, 14, a + 22.5), rp(200, 200, 142, a + 5), rp(200, 200, 150, a + 22.5), rp(200, 200, 142, a + 40)], YEL)
    g.circ(200, 200, 12, W)


@sym
def s_keg(g):
    g.sline([(200, 60), (220, 20), (270, 20)], 10, TAN)
    g.burst(286, 20, 34, 14, 8, YEL)
    g.spoly([(110, 50), (290, 50), (340, 200), (290, 372), (110, 372), (60, 200)], BROWN, 2)
    for x in (140, 200, 260):
        g.line([(x, 60), (x + (x - 200) * .16, 200), (x, 364)], 5, DBROWN)
    for y, w in ((100, 114), (200, 142), (300, 114)):
        g.rect(200 - w, y - 14, 200 + w, y + 14, DSTEEL, rad=8)
    g.flame(200, 200, 44, ORANGE, YEL)


@sym
def s_fountain(g):
    for sx in (-1, 1):
        g.arc(200 + sx * 62, 150, 62, 180 if sx > 0 else 180, 360, 16, CYAN)
        g.arc(200 + sx * 44, 110, 44, 180, 360, 12, ICE)
    g.rect(186, 60, 214, 260, OFF, rad=10)
    g.pie(200, 130, 0, 0, 0, None) if False else None
    g.rect(110, 180, 290, 206, OFF, rad=12)
    g.pie(200, 250, 170, 0, 180, OFF)
    g.rect(30, 240, 370, 268, GREY, rad=12)
    g.pie(200, 262, 130, 0, 180, BLUE) if False else None
    g.coin(200, 40, 36)
    g.rect(150, 360, 250, 384, GREY, rad=8)


@sym
def s_float(g):
    g.circ(160, 110, 76, W)
    g.circ(250, 120, 66, PINK)
    g.circ(206, 60, 30, RED)
    g.poly([(70, 150), (330, 150), (286, 372), (114, 372)], ICE)
    g.poly([(96, 200), (304, 200), (274, 356), (126, 356)], BROWN)
    g.rect(56, 140, 344, 172, OFF, rad=12)
    g.line([(280, 150), (330, 20)], 14, CYAN)


@sym
def s_halo(g):
    g.d.ellipse((90 * K, 14 * K, 310 * K, 90 * K), outline=g.c(YEL), width=18 * K)
    g.poly([(90, 130), (310, 130), (290, 372), (110, 372)], ICE)
    g.poly([(104, 230), (296, 230), (284, 356), (116, 356)], GOLD)
    g.rect(140, 196, 200, 256, W, rad=10)
    g.rect(196, 216, 256, 276, OFF, rad=10)
    g.rect(84, 122, 316, 144, OFF, rad=8)


@sym
def s_dumbbell(g):
    s = g.sub()
    s.rect(110, 180, 290, 220, GREY, rad=8)
    for sx in (-1, 1):
        s.rect(200 + sx * 110 - 30, 100, 200 + sx * 110 + 30, 300, DSTEEL, rad=14)
        s.rect(200 + sx * 164 - 24, 130, 200 + sx * 164 + 24, 270, GREY, rad=12)
    g.put(s, ang=-35)
    g.bolt(310, 300, 60, YEL)
    g.bolt(90, 96, 60, YEL)


@sym
def s_can(g):
    g.rect(110, 40, 290, 372, RED, rad=30)
    g.rect(110, 40, 290, 90, GREY, rad=24)
    g.rect(110, 330, 290, 372, GREY, rad=24)
    g.rect(110, 76, 290, 90, GREY)
    g.rect(110, 330, 290, 344, GREY)
    g.spoly([(110, 170), (190, 150), (290, 190), (290, 250), (200, 220), (110, 250)], W, 2)
    g.ell(200, 50, 56, 10, DSTEEL)
    g.bullet(330, 250, 44, 150)
    g.bullet(60, 250, 44, 150)


@sym
def s_mysterybox(g):
    g.poly([(40, 170), (360, 170), (340, 372), (60, 372)], BROWN)
    g.poly([(20, 110), (380, 110), (360, 176), (40, 176)], DBROWN)
    g.rect(184, 110, 216, 372, GOLD)
    g.burst(200, 140, 0, 0, 3, None) if False else None
    g.circ(200, 230, 84, DK)
    g.qmark(200, 226, 62, 22, CYAN)
    for x, y, s in ((90, 60, 30), (310, 50, 36), (200, 30, 24)):
        g.sparkle(x, y, s, CYAN)


@sym
def s_gauge(g):
    g.pie(200, 250, 186, 180, 360, DSTEEL)
    g.pie(200, 250, 160, 180, 240, GREEN)
    g.pie(200, 250, 160, 240, 300, YEL)
    g.pie(200, 250, 160, 300, 360, RED)
    g.pie(200, 250, 96, 180, 360, DK)
    g.rect(14, 244, 386, 290, DSTEEL, rad=14)
    g.line([(200, 250), rp(200, 250, 150, -32)], 16, W)
    g.circ(200, 250, 26, W)


@sym
def s_hammer(g):
    s = g.sub()
    s.rect(182, 130, 218, 392, BROWN, rad=10)
    s.rect(80, 40, 320, 150, GREY, rad=14)
    s.rect(80, 40, 130, 150, DSTEEL, rad=10)
    s.rect(270, 40, 320, 150, DSTEEL, rad=10)
    g.put(s, ang=-35, dy=-20)
    g.burst(90, 330, 60, 24, 8, YEL)
    g.line([(20, 380), (170, 380)], 12, OFF)


@sym
def s_heart_lava(g):
    g.heart(200, 205, 180, DRED)
    g.heart(200, 205, 150, ORANGE)
    g.line([(200, 120), (170, 170), (214, 210), (180, 260), (200, 320)], 12, YEL)
    g.line([(170, 170), (120, 180)], 9, YEL)
    g.line([(214, 210), (270, 196)], 9, YEL)
    g.flame(200, 60, 54)


@sym
def s_cornucopia(g):
    g.spoly([(30, 80), (90, 60), (200, 110), (300, 190), (350, 290), (300, 372), (210, 360), (220, 290), (170, 210), (90, 150)],
            BROWN, 3)
    for pts in ([(110, 100), (90, 150)], [(180, 120), (150, 200)], [(250, 160), (200, 250)]):
        g.line(pts, 9, DBROWN)
    g.ell(290, 310, 70, 66, DBROWN)
    for x, y, r, col in ((300, 290, 40, RED), (350, 330, 34, ORANGE), (290, 350, 30, PURPLE), (340, 270, 22, PURPLE),
                         (250, 330, 24, GOLD)):
        g.circ(x, y, r, col)
    g.spoly([(300, 250), (330, 220), (360, 232), (330, 258)], GREEN, 1)


# ---- ammo mods ----
@sym
def s_coffin(g):
    g.poly([(140, 14), (260, 14), (320, 130), (270, 386), (130, 386), (80, 130)], DBROWN)
    g.poly([(152, 34), (248, 34), (298, 132), (254, 366), (146, 366), (102, 132)], BROWN)
    s = g.sub()
    s.rect(150, 60, 250, 86, OFF, rad=8)
    s.rect(188, 80, 212, 280, OFF)
    s.poly([(188, 280), (212, 280), (200, 340)], OFF)
    g.put(s, ang=0, sc=.9, dy=10)


@sym
def s_rocks(g):
    g.poly([(150, 30), (250, 20), (300, 90), (250, 150), (140, 140), (110, 80)], GREY)
    g.poly([(150, 30), (250, 20), (220, 80), (110, 80)], OFF)
    g.poly([(60, 200), (160, 180), (200, 260), (150, 340), (50, 320), (20, 260)], STEEL)
    g.poly([(60, 200), (160, 180), (130, 250), (20, 260)], GREY)
    g.poly([(240, 200), (340, 190), (386, 270), (340, 370), (240, 370), (200, 290)], STEEL)
    g.poly([(240, 200), (340, 190), (310, 270), (200, 290)], GREY)
    for x in (80, 200, 320):
        g.line([(x, 60 if x != 200 else 160), (x, 110 if x != 200 else 176)], 0.1, OFF) if False else None
    g.line([(40, 60), (40, 150)], 10, OFF)
    g.line([(350, 40), (350, 150)], 10, OFF)


@sym
def s_rune(g):
    g.circ(200, 200, 186, DPURPLE)
    g.ring(200, 200, 186, 14, PURPLE)
    g.ring(200, 200, 150, 5, PURPLE)
    g.line([(200, 70), (200, 330)], 22, W)
    g.line([(200, 110), (280, 170), (200, 230)], 22, W)
    g.line([(200, 190), (120, 130)], 22, W)
    g.line([(200, 300), (130, 250)], 22, W)
    for a in (45, 135, 225, 315):
        x, y = rp(200, 200, 168, a)
        g.ngon(x, y, 11, 4, W)


@sym
def s_rot(g):
    g.spoly([(60, 90), (200, 40), (340, 90), (360, 210), (330, 250), (320, 360), (290, 384), (270, 300), (240, 270), (220, 330),
             (196, 350), (176, 300), (140, 280), (120, 372), (90, 384), (70, 300), (40, 220)], LIME, 2)
    g.skull(200, 160, 96, DK, LIME)
    for x, y, r in ((90, 130, 14), (316, 150, 18), (300, 230, 10)):
        g.circ(x, y, r, DGREEN)


@sym
def s_megaphone(g):
    s = g.sub()
    s.poly([(60, 150), (250, 60), (250, 300), (60, 210)], OFF)
    s.rect(240, 40, 280, 320, RED, rad=14)
    s.rect(30, 140, 80, 220, GREY, rad=10)
    s.poly([(96, 216), (150, 240), (140, 330), (96, 330)], GREY)
    for r in (40, 80):
        s.arc(290, 180, r, -40, 40, 16, YEL)
    g.put(s, ang=-16, dx=-10)


@sym
def s_lightstar(g):
    for i in range(12):
        g.poly([rp(200, 200, 60, i * 30 - 7), rp(200, 200, 60, i * 30 + 7), rp(200, 200, 194 if i % 3 == 0 else 150, i * 30)], YEL)
    g.circ(200, 200, 112, GOLD)
    g.circ(200, 200, 94, W)
    g.plus(200, 200, 60, 38, GREEN)


@sym
def s_rift(g):
    g.spoly([(200, 6), (240, 120), (300, 200), (236, 280), (200, 394), (160, 280), (100, 200), (164, 120)], PURPLE, 1)
    g.spoly([(200, 50), (226, 130), (268, 200), (222, 270), (200, 350), (176, 270), (132, 200), (176, 130)], DK, 1)
    for x, y, s in ((200, 200, 30), (190, 130, 14), (212, 270, 14)):
        g.sparkle(x, y, s, W)
    for sx in (-1, 1):
        g.line([(200 + sx * 130, 110), (200 + sx * 180, 60)], 12, PURPLE)
        g.line([(200 + sx * 140, 300), (200 + sx * 190, 340)], 12, PURPLE)
        g.line([(200 + sx * 150, 200), (200 + sx * 194, 200)], 12, PINK)


@sym
def s_shatter(g):
    g.burst(200, 200, 150, 90, 9, ORANGE)
    for i, (a, d) in enumerate(((20, 150), (80, 140), (150, 156), (210, 146), (268, 150), (326, 144))):
        x, y = rp(200, 200, d, a)
        pts = [rp(x, y, 50, a - 10), rp(x, y, 34, a + 110), rp(x, y, 40, a + 230)]
        g.poly(pts, ICE if i % 2 else CYAN)
    g.ngon(200, 200, 70, 6, W, rot=10)
    g.line([(160, 170), (200, 204), (190, 250)], 7, BLUE)
    g.line([(200, 204), (250, 190)], 7, BLUE)


@sym
def s_pill(g):
    s = g.sub()
    s.rect(30, 130, 370, 270, W, rad=70)
    s.rect(200, 130, 370, 270, GREEN, rad=70)
    s.rect(200, 130, 260, 270, GREEN)
    s.rect(70, 156, 170, 176, OFF, rad=10)
    g.put(s, ang=-40)
    g.plus(310, 310, 44, 28, W)
    g.plus(80, 80, 30, 20, W)


# ---- field upgrades ----
@sym
def s_atom(g):
    for ang in (0, 60, 120):
        s = g.sub()
        s.d.ellipse((14 * K, 130 * K, 386 * K, 270 * K), outline=s.c(CYAN), width=14 * K)
        g.put(s, ang=ang)
    g.circ(200, 200, 60, BLUE)
    g.circ(200, 200, 40, W)
    for x, y in ((372, 200), (112, 50), (112, 350)):
        g.circ(x, y, 18, YEL)


@sym
def s_heal_aura(g):
    g.ring(200, 200, 186, 12, GREEN)
    g.arc(200, 200, 150, 200, 250, 12, LIME)
    g.arc(200, 200, 150, 290, 340, 12, LIME)
    g.arc(200, 200, 150, 20, 70, 12, LIME)
    g.arc(200, 200, 150, 110, 160, 12, LIME)
    g.heart(200, 205, 112, GREEN)
    g.plus(200, 192, 44, 26, W)


@sym
def s_guard(g):
    g.shield(200, 200, 182, DRED, RED)
    g.poly([(120, 130), (200, 190), (280, 130), (280, 190), (200, 250), (120, 190)], W)
    g.poly([(140, 240), (200, 284), (260, 240), (260, 280), (200, 324), (140, 280)], W)


@sym
def s_mist(g):
    g.person(200, 190, 150, PURPLE)
    g.circ(170, 96, 12, W)
    g.circ(230, 96, 12, W)
    for y, x0, x1, col in ((250, 20, 300, OFF), (300, 90, 380, GREY), (350, 30, 330, OFF)):
        g.line([(x0, y), (x1, y)], 28, col)
    for x, y, s in ((60, 80, 26), (340, 110, 30)):
        g.sparkle(x, y, s, PINK)


@sym
def s_pulse(g):
    g.ring(200, 200, 186, 14, YEL)
    g.ring(200, 200, 140, 10, GOLD)
    g.bolt(200, 200, 150, YEL)
    g.bolt(206, 196, 96, W)


@sym
def s_scarecrow(g):
    g.rect(190, 150, 210, 390, BROWN)
    g.rect(40, 196, 360, 222, BROWN, rad=8)
    g.poly([(120, 180), (280, 180), (300, 330), (240, 310), (200, 340), (160, 310), (100, 330)], ORANGE)
    for sx in (-1, 1):
        for dy in (-18, 0, 18):
            g.line([(200 + sx * 160, 209), (200 + sx * 194, 209 + dy)], 6, YEL)
    g.circ(200, 130, 62, TAN)
    g.poly([(110, 80), (290, 80), (240, 6), (160, 6)], DBROWN)
    g.rect(80, 70, 320, 96, DBROWN, rad=10)
    g.line([(168, 116), (188, 136)], 7, DK)
    g.line([(188, 116), (168, 136)], 7, DK)
    g.line([(212, 116), (232, 136)], 7, DK)
    g.line([(232, 116), (212, 136)], 7, DK)
    g.line([(170, 160), (186, 168), (200, 160), (214, 168), (230, 160)], 5, DK)


@sym
def s_sun(g):
    for i in range(12):
        g.poly([rp(200, 200, 110, i * 30 - 9), rp(200, 200, 110, i * 30 + 9), rp(200, 200, 194, i * 30)], ORANGE)
    g.circ(200, 200, 122, GOLD)
    g.circ(200, 200, 100, YEL)
    g.ring(200, 200, 64, 8, GOLD)
    g.circ(200, 200, 22, GOLD)


@sym
def s_wolf(g):
    g.circ(110, 110, 96, ICE)
    g.poly([(338, 40), (352, 76), (300, 116), (262, 176), (250, 230), (290, 310), (300, 384), (80, 384), (92, 270), (120, 190),
            (138, 140), (120, 40), (196, 104), (240, 92)], GREY)
    g.poly([(138, 140), (120, 40), (166, 110)], DSTEEL)
    g.poly([(250, 230), (290, 310), (300, 384), (200, 384), (210, 300)], OFF)
    g.poly([(338, 40), (352, 76), (322, 84)], DK)
    g.line([(218, 126), (246, 116)], 9, DK)
    g.line([(300, 116), (330, 100)], 5, DK)


@sym
def s_drone(g):
    for sx in (-1, 1):
        g.spoly([(200 + sx * 50, 190), (200 + sx * 120, 110), (200 + sx * 194, 80), (200 + sx * 180, 150), (200 + sx * 150, 200),
                 (200 + sx * 90, 240)], OFF, 1)
        g.line([(200 + sx * 110, 140), (200 + sx * 170, 110)], 6, GREY)
        g.line([(200 + sx * 96, 180), (200 + sx * 160, 160)], 6, GREY)
        g.rect(200 + sx * 130 - 44, 40, 200 + sx * 130 + 44, 54, CYAN, rad=6)
        g.rect(200 + sx * 130 - 5, 50, 200 + sx * 130 + 5, 100, GREY)
    g.rect(120, 170, 280, 280, DSTEEL, rad=40)
    g.circ(200, 226, 40, DK)
    g.circ(200, 226, 26, RED)
    g.circ(208, 218, 8, W)
    g.poly([(160, 280), (176, 280), (150, 350), (134, 350)], GREY)
    g.poly([(240, 280), (224, 280), (250, 350), (266, 350)], GREY)
    g.rect(110, 344, 290, 360, GREY, rad=8)


@sym
def s_spring(g):
    g.arrow(200, 150, 200, 6, 40, LIME, head=1.5)
    g.rect(70, 150, 330, 186, GREEN, rad=12)
    pts = []
    for i in range(7):
        pts.append((120 if i % 2 == 0 else 280, 190 + i * 26))
    g.line(pts, 18, GREY)
    g.rect(50, 346, 350, 384, DSTEEL, rad=12)


@sym
def s_vault(g):
    g.rect(20, 20, 380, 380, DSTEEL, rad=30)
    g.circ(200, 200, 150, GREY)
    g.circ(200, 200, 122, OFF)
    for i in range(12):
        x, y = rp(200, 200, 136, i * 30)
        g.circ(x, y, 8, DK)
    for a in (0, 45, 90, 135):
        g.line([rp(200, 200, 80, a), rp(200, 200, 80, a + 180)], 16, DSTEEL)
    g.circ(200, 200, 44, GOLD)
    g.circ(200, 200, 18, DGOLD)
    g.rect(350, 150, 392, 190, GREY, rad=6)
    g.rect(350, 220, 392, 260, GREY, rad=6)


@sym
def s_thorns(g):
    pts = [(40, 372), (90, 280), (190, 240), (240, 160), (330, 110), (372, 30)]
    c = chaikin(pts, 3, closed=False)
    for i in range(6, len(c) - 4, 7):
        x, y = c[i]
        dx, dy = c[i + 1][0] - c[i - 1][0], c[i + 1][1] - c[i - 1][1]
        a = math.degrees(math.atan2(dy, dx)) + (90 if (i // 7) % 2 else -90)
        g.poly([rp(x, y, 16, a - 90), rp(x, y, 16, a + 90), rp(x, y, 64, a)], OFF)
    g.line(c, 28, DGREEN)
    g.line(c, 12, GREEN)
    g.spoly([(120, 250), (60, 200), (30, 120), (110, 150), (140, 210)], GREEN, 2)
    g.spoly([(280, 150), (340, 190), (384, 260), (300, 240), (262, 190)], GREEN, 2)


@sym
def s_tesla(g):
    g.bolt(80, 110, 80, YEL)
    s = g.sub()
    s.bolt(200, 200, 80, YEL)
    g.put(s, ang=-50, dx=120, dy=-90)
    g.poly([(170, 190), (230, 190), (270, 372), (130, 372)], DSTEEL)
    for y in (220, 256, 292, 328):
        w = 36 + (y - 190) * .22
        g.rect(200 - w, y, 200 + w, y + 16, ORANGE, rad=8)
    g.ell(200, 150, 110, 50, GREY)
    g.ell(200, 136, 84, 26, OFF)
    g.rect(100, 362, 300, 388, GREY, rad=8)
    g.circ(200, 40, 0, None) if False else None


@sym
def s_mine(g):
    for i in range(8):
        a = i * 45
        g.poly([rp(200, 210, 120, a - 10), rp(200, 210, 120, a + 10), rp(200, 210, 190, a)], GREY)
    g.circ(200, 210, 140, DSTEEL)
    g.circ(200, 210, 110, GREY)
    g.circ(200, 210, 56, DK)
    g.circ(200, 210, 38, RED)
    g.circ(190, 200, 12, PINK)
    for r in (70, 110):
        pass
    for a in (-60, 0, 60, 120, 180, 240):
        x, y = rp(200, 210, 86, a)
        g.circ(x, y, 9, DK)


@sym
def s_glove(g):
    g.spoly([(110, 230), (90, 120), (150, 40), (260, 30), (330, 90), (340, 200), (300, 270), (130, 280)], RED, 2)
    g.spoly([(70, 140), (50, 200), (80, 260), (140, 260), (130, 170)], RED, 2)
    g.sline([(140, 250), (150, 180), (130, 150)], 8, DRED)
    g.rect(120, 270, 310, 370, W, rad=14)
    g.rect(120, 300, 310, 316, RED)
    g.ell(250, 90, 40, 24, PINK)


@sym
def s_darkflare(g):
    for i in range(10):
        a = i * 36
        g.poly([rp(200, 200, 80, a - 10), rp(200, 200, 80, a + 10), rp(200, 200, 196 if i % 2 else 150, a)], PURPLE)
    g.circ(200, 200, 110, PURPLE)
    g.circ(200, 200, 92, DK)
    g.ring(200, 200, 60, 8, PINK)
    g.sparkle(200, 200, 44, W)


@sym
def s_frostburst(g):
    g.burst(200, 200, 194, 130, 12, CYAN)
    g.circ(200, 200, 124, DBLUE)
    g.snow(200, 200, 104, 15, W)


def _outline(im, px, col=(10, 11, 15)):
    a = im.getchannel("A")
    grown = a.filter(ImageFilter.GaussianBlur(px * K * 0.55)).point(lambda v: 255 if v > 26 else int(v * 9.8))
    grown = grown.filter(ImageFilter.GaussianBlur(K * 0.6))
    base = Image.new("RGBA", im.size, col + (0,))
    base.putalpha(grown)
    base.alpha_composite(im)
    return base


def _draw(name, mono):
    g = G(mono)
    SYM[name](g)
    return g.im


NAMES = sorted(SYM)


def has(name):
    return all(p in SYM for p in name.split("+"))


def render(name, mono=False, outline=5):
    """the symbol as an RGBA picture cropped to its own edges; None when a name is unknown"""
    parts = name.split("+")
    if not all(p in SYM for p in parts):
        return None
    pad = 24 * K
    im = Image.new("RGBA", (N * K + pad * 2, N * K + pad * 2), (0, 0, 0, 0))
    im.paste(_draw(parts[0], mono), (pad, pad))
    im = _outline(im, outline)
    if len(parts) > 1:
        b = Image.new("RGBA", im.size, (0, 0, 0, 0))
        b.paste(_draw(parts[1], mono), (pad, pad))
        b = _outline(b, 9)
        box = b.getchannel("A").getbbox()
        b = b.crop(box)
        k = 0.46 * N * K / max(b.size)
        b = b.resize((max(1, int(b.width * k)), max(1, int(b.height * k))), Image.LANCZOS)
        im.alpha_composite(b, (im.width - b.width - pad // 2, im.height - b.height - pad // 2))
    box = im.getchannel("A").getbbox()
    return im.crop(box) if box else None


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "augment_symbols_sheet.png"
    cols, cell = 14, 150
    rows = (len(NAMES) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * cell * 2), (40, 44, 54))
    for half, mono in ((0, False), (1, True)):
        for i, n in enumerate(NAMES):
            im = render(n, mono)
            k = (cell - 20) / max(im.size)
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            x = (i % cols) * cell + (cell - im.width) // 2
            y = (i // cols) * cell + half * rows * cell + (cell - im.height) // 2
            sheet.paste(im, (x, y), im)
    sheet.save(out)
    print(len(NAMES), "symbols ->", out)
