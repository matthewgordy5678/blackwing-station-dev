r"""bw_ui.py - the ONE shared look of every Blackwing tool: "Blackwing Station" (owner 2026-12-22: "upgrade my weapon tool ...
and all my other tools", "make it more star wars themed", "do not copy the other guy's design").
Black space with stars, gold titles, hologram-blue panels with cut corners, light-blade highlights, a lava planet.
Own layout and own drawings (bw_ui_art_build.py draws them); no picture, logo or font of a film, a game or another tool is used.

HOW A TOOL GETS IT
  packaged exe : bw_paths.boot() calls bw_ui.install(<exe name>) before the tool's own code runs. Nothing to do.
  from source  : two lines above the tool's first tkinter import:   import bw_ui; bw_ui.install()
  switched off : start the tool with --classic, or set the environment variable BW_UI=0 (old look, same tool).

WHAT install() DOES (works on old tools without rewriting them)
  1. colours   : every colour a tool gives to a window part goes through remap(): the old grey-blue palette becomes the
                 space one. Drawings (map rooms, walls, rarity colours, swatches) keep their own colours; only the exact
                 old background / text colours are swapped there.
  2. parts     : tk.Button and tk.Scrollbar are replaced by new ones that take the same options and calls; tick boxes,
                 fields, lists, tabs and progress bars get the new style; windows get a dark title bar; message boxes match.
  3. pages     : a tool whose window is one big tab book gets the side bar (tabs = pages, all tab code keeps working).
                 Other tools get a slim header. Both show the logo and whether BO7 is running. Menu bars move into it.
Every step is guarded: if something in here fails, the tool still opens with its own old look.

FOR NEW WINDOWS: Shell (side bar + pages + console), Rack (tiles), CardList (rows), PageHead, Panel, Search, dialog(), Tip, status().
Standard library only, no Pillow needed: the shapes are made here as small PNGs (png(), cut(), rounded(), blade()).
Test pictures of every tool: tools\tests\ui_shots.py (invisible desktop, nothing pops up).
"""
import base64
import colorsys
import functools
import json
import os
import re
import struct
import sys
import threading
import tkinter as tk
import zlib
from tkinter import font as tkfont
from tkinter import messagebox, ttk

VERSION = "1.0"

# ---------------------------------------------------------------- the colours ------------------------------------------
BG = "#05070c"          # space
SIDE = "#070b13"        # side bar, header
LINE = "#14283c"        # thin lines
CARD = "#0b131f"        # panels
CARD_HI = "#101d2e"
CARD_LINE = "#1c3a56"
FIELD = "#070d16"       # text fields, lists
FIELD_LINE = "#1e3c5a"
BTN = "#0f2233"
BTN_LINE = "#2a5f8a"
BTN_HI = "#16364f"
BTN_HI_LINE = "#62cbff"
NAV = "#0e2740"         # the page you are on
NAV_LINE = "#255a86"
NAV_HI = "#0b1a2a"
SEL = "#174a72"         # marked rows / text
FG = "#eef6ff"
DIM = "#8fa8c0"
FAINT = "#56708a"
GOLD = "#ffd54a"        # titles
GOLD_SOFT = "#e6c25a"
HOLO = "#62cbff"        # hologram blue
HEAD = GOLD
GOOD = "#5cf08f"
WARN = "#ffb13d"
BAD = "#ff5f57"
THUMB = "#23577f"
THUMB_HI = "#62cbff"
TITLE = "#05070c"

SABERS = {"blue": "#2fa8ff", "green": "#35e06a", "red": "#ff3a2f", "purple": "#a45cff", "gold": "#ffc21f", "white": "#dcecff"}

KINDS = {   # button kinds: (fill, line) normal / hot / down / off, text, text when off     (primary: fill runs to the 2nd colour)
    "neutral": ((BTN, BTN_LINE), (BTN_HI, BTN_HI_LINE), ("#0b1a28", "#3f7fb0"), ("#0a121c", "#16293b"), "#dff1ff", "#4f667d"),
    "soft": (("#123a5c", "#3d8fca"), ("#185080", "#7fd0ff"), ("#0e2d48", "#3d8fca"), ("#0a121c", "#16293b"), "#eef6ff", "#4f667d"),
    "go": (("#0b2c1d", "#2a8a55"), ("#114029", "#5cf08f"), ("#082216", "#2a8a55"), ("#0a1611", "#17382a"), "#9dffc2", "#47705a"),
    "danger": (("#2e0d10", "#8f2a2a"), ("#47131a", "#ff5f57"), ("#230a0c", "#8f2a2a"), ("#170b0e", "#3a191c"), "#ffb3ad", "#7d4a4a"),
    "warn": (("#2e1d08", "#8a5a1c"), ("#452b0c", "#ffb13d"), ("#231606", "#8a5a1c"), ("#17110a", "#3a2a14"), "#ffd08a", "#7d6748"),
    "ghost": ((None, None), ("#0f2233", "#1e3c5a"), ("#0b1a28", "#2a5f8a"), (None, None), FG, "#4f667d"),
    "on": ((NAV, "#3d8fca"), ("#143a58", "#8fdcff"), (NAV, "#3d8fca"), ("#0a1826", "#1e3c5a"), "#ffe27a", "#8a7a4a"),
    "primary": (("#ffdf6b", "#ffa928"), ("#fff0a8", "#ffc04d"), ("#f0c040", "#e08c10"), ("#2a2412", "#4a3c18"), "#1a1202", "#8f7f4c"),
}
PILLS = {"dim": ("#101d2e", "#9fb6cc"), "good": ("#0b2c1d", "#5cf08f"), "warn": ("#2e1d08", "#ffb13d"),
         "bad": ("#2e0d10", "#ff8f88"), "info": ("#0e2740", "#8fdcff")}

_OWN = set()
for _v in list(globals().values()):
    if isinstance(_v, str) and _v[:1] == "#":
        _OWN.add(_v)
for _k in KINDS.values():
    for _p in _k:
        _OWN.update(x for x in ((_p,) if isinstance(_p, str) else _p) if x)
for _p in PILLS.values():
    _OWN.update(_p)

# ---------------------------------------------------------------- old palette -> new palette ---------------------------
_BG_EXACT = {
    "#1b1f27": BG, "#1f232d": BG, "#14161c": BG, "#111622": BG, "#0e111a": BG, "#0e1320": BG, "#1d2127": BG,
    "#202228": BG, "#242a35": CARD, "#161d30": CARD, "#2a303b": CARD_HI, "#2a3140": CARD_HI, "#24304d": BTN,
    "#2f3746": CARD_HI, "#2f3644": CARD_HI, "#334155": BTN, "#3a4056": BTN, "#2d3650": BTN, "#475569": BTN_HI,
    "#4a5270": BTN_HI, "#3a4252": CARD_LINE, "#323a48": CARD_HI,
    "#0e7490": "#17639a", "#0891b2": "#1d78b8", "#38bdf8": HOLO, "#22d3ee": HOLO, "#6dd3ff": HOLO,
    "#1d5fa8": "#15507f", "#2d5a88": "#14405f", "#31566a": "#123a5c", "#2a5a8a": "#14405f", "#1f4e79": "#14405f",
    "#1e40af": "#15507f", "#1d4ed8": "#17639a", "#2563eb": "#1d78b8", "#4a90d9": "#1d78b8", "#1f6feb": "#1d78b8",
    "#5a2fd0": "#1d78b8", "#7c3aed": "#1d78b8", "#2a7a4b": "#0f4a2e", "#2f7d4f": "#0f4a2e", "#15803d": "#115a36", "#16a34a": "#178a50",
    "#f4f5f7": BG, "#f3f4f7": BG, "#f3f4f6": BG, "#dde8ff": NAV,
    "systembuttonface": BG, "systemwindow": FIELD, "#f0f0f0": BG, "systemwindowframe": LINE,
}
_FG_EXACT = {
    "#e8edf5": FG, "#f2f4f8": FG, "#e6edf7": FG, "#e8eefc": FG, "#e8e8ea": FG, "#e5e7eb": FG, "#e2e8f0": FG,
    "#9aa5b8": DIM, "#9aa3b5": DIM, "#94a3b8": DIM, "#9ca3af": DIM, "#8b939f": DIM, "#b8c4d6": "#b4c8dc", "#aab2c0": DIM,
    "#cfd6e4": "#cfe0f0", "#d1d5db": "#cfe0f0", "#c9ced8": "#cfe0f0", "#8795a1": DIM,
    "#6b7487": FAINT, "#64748b": "#6f8aa5", "#6b7280": "#6f8aa5", "#5d6475": FAINT, "#475569": FAINT, "#465478": FAINT,
    "#38bdf8": GOLD, "#22d3ee": HOLO, "#6dd3ff": GOLD, "#4dc8f0": GOLD, "#4aa3ff": HOLO, "#7dd3fc": "#9fdcff",
    "#93c5fd": "#9fdcff", "#7fb3ff": HOLO, "#cde7ff": "#cfeaff", "#4a90d9": HOLO, "#a5b4fc": "#9fdcff", "#a78bfa": HOLO,
    "systembuttontext": FG, "systemwindowtext": FG, "systemgraytext": FAINT, "systemhighlighttext": "#ffffff",
}
_ITEM_EXACT = {   # drawings: only the exact old background / panel / text colours
    "#1b1f27": BG, "#242a35": CARD, "#2a303b": CARD_HI, "#334155": BTN_LINE, "#3a4252": CARD_LINE, "#e8edf5": FG,
    "#9aa5b8": DIM, "#6b7487": FAINT, "#38bdf8": HOLO, "#0e7490": "#1d78b8",
}
_L_IN = (0.0, .055, .09, .129, .175, .20, .267, .345, .42, .50)
_L_OUT = (.010, .020, .027, .033, .082, .118, .135, .200, .28, .37)


def _hex(c):
    """'#rgb' / '#rrggbb' / names -> '#rrggbb' or None"""
    s = str(c).strip().lower()
    if len(s) == 7 and s[0] == "#":
        return s
    if len(s) == 4 and s[0] == "#":
        return "#" + "".join(x * 2 for x in s[1:])
    if len(s) == 13 and s[0] == "#":
        return "#" + s[1:3] + s[5:7] + s[9:11]
    return {"white": "#ffffff", "black": "#000000"}.get(s)


def _hls(c):
    return colorsys.rgb_to_hls(int(c[1:3], 16) / 255.0, int(c[3:5], 16) / 255.0, int(c[5:7], 16) / 255.0)


def _from_hls(h, l, s):
    return "#%02x%02x%02x" % tuple(int(round(max(0.0, min(1.0, x)) * 255)) for x in colorsys.hls_to_rgb(h, l, s))


def mix(a, b, t):
    """colour between a and b (t = 0 .. 1)"""
    return "#%02x%02x%02x" % tuple(int(round(int(a[i:i + 2], 16) + (int(b[i:i + 2], 16) - int(a[i:i + 2], 16)) * t)) for i in (1, 3, 5))


@functools.lru_cache(maxsize=4096)
def remap(value, role):
    """one colour of an old tool -> the new look. role: 'bg' (surfaces, borders), 'fg' (text), 'item' (drawings)"""
    raw = str(value).strip().lower()
    if not raw or raw in _OWN:
        return value
    if role == "item":
        return _ITEM_EXACT.get(raw, value)
    table = _BG_EXACT if role == "bg" else _FG_EXACT
    if raw in table:
        return table[raw]
    c = _hex(raw)
    if c is None or c in _OWN:
        return value
    if c in table:
        return table[c]
    h, l, s = _hls(c)
    hue = h * 360.0
    cool = s < .14 or 185.0 <= hue <= 262.0
    if role == "bg":
        if cool and l < .42 and s < .52 and not (l < .02):      # dark chrome of any tool: same order of darkness, space tint
            i = 1
            while i < len(_L_IN) - 1 and l > _L_IN[i]:
                i += 1
            t = (l - _L_IN[i - 1]) / (_L_IN[i] - _L_IN[i - 1])
            nl = _L_OUT[i - 1] + (_L_OUT[i] - _L_OUT[i - 1]) * max(0.0, min(1.0, t))
            return _from_hls(211 / 360.0, nl, .46 if nl < .12 else .52)
        if l > .80 and max(_rgb(c)) - min(_rgb(c)) < 26:         # a light grey / white panel or page
            return FIELD
        return value
    if cool and .02 < l < .52 and s >= .35 and hue >= 190:       # dark blue text of a light tool: unreadable on black
        return HOLO
    if cool and s < .35:                                         # greyish text
        if l > .80:
            return FG
        if l > .52:
            return DIM
        if l > .30:
            return FAINT
        return value
    return value


# option name -> what kind of colour it is
_ROLE = {}
for _n in ("bg", "background", "activebackground", "highlightbackground", "troughcolor", "selectcolor", "fieldbackground",
           "readonlybackground", "disabledbackground", "buttonbackground", "lightcolor", "darkcolor", "bordercolor"):
    _ROLE["-" + _n] = "bg"
for _n in ("fg", "foreground", "activeforeground", "disabledforeground", "selectforeground", "insertbackground", "arrowcolor",
           "insertcolor", "highlightcolor"):
    _ROLE["-" + _n] = "fg"
for _n in ("fill", "outline", "activefill", "activeoutline", "disabledfill", "disabledoutline"):
    _ROLE["-" + _n] = "item"


def _role_colour(key, v):
    role = _ROLE.get(key)
    if role and isinstance(v, str):
        return remap(v, role)
    if key == "-selectbackground" and isinstance(v, str):
        return SEL
    return v


# big bold headings of old tools get the title font (same size)
_HEAD_RE = re.compile(r"^\{?(?:Segoe UI|Segoe UI Semibold|Arial|Helvetica|Calibri|Tahoma|Verdana|Bahnschrift)\}? (\d+) bold$")
_head_font = [None]


def _head(v):
    """'{Segoe UI} 14 bold' -> the title font when it is a heading (12 or bigger)"""
    if _head_font[0] and isinstance(v, str):
        m = _HEAD_RE.match(v)
        if m and int(m.group(1)) >= 12:
            return "{%s} %s" % (_head_font[0], m.group(1))
    return v


def button_kind(colour, parent=None):
    """which new button a flat coloured button of an old tool becomes"""
    c = _hex(colour) if colour else None
    raw = str(colour or "").strip().lower()
    if c is None:
        return "neutral"
    if raw in ("#0e7490", "#0891b2", "#38bdf8", "#22d3ee", "#7c3aed", "#5a2fd0", "#2563eb", "#1d4ed8", "#6d28d9", "#a78bfa",
               "#9333ea", "#8b3fe0", "#1f6feb", "#4a90d9", "#6dd3ff"):
        return "primary"
    if parent and remap(c, "bg") == parent:
        return "ghost"
    h, l, s = _hls(c)
    hue = h * 360.0
    if s < .30 or l < .13:
        return "neutral"
    if 80 <= hue < 172:
        return "go"
    if hue < 18 or hue >= 335:
        return "danger"
    if 18 <= hue < 62:
        return "warn"
    if 185 <= hue < 300:
        return "soft" if s >= .36 else "neutral"
    return "neutral"


# ---------------------------------------------------------------- small PNG maker (no Pillow) ---------------------------
def png(w, h, rows):
    """RGBA rows (bytes, w * 4 each) -> PNG bytes"""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\0" + bytes(r) for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


def _rgb(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _shape(w, h, dist, edge, fill, line, fill2, lw, alpha):
    """a filled and outlined shape as PNG bytes. dist(x, y) = distance to the edge (inside is negative); edge = size of the corners.
    Only the corners are worked out pixel by pixel, the straight parts are repeated."""
    f1 = _rgb(fill) if fill else None
    f2 = _rgb(fill2) if fill2 else None
    ln = _rgb(line) if line else None
    lw = float(lw) if ln else 0.0
    cols = [tuple(int(f1[i] + (f2[i] - f1[i]) * x / max(1, w - 1)) for i in range(3)) for x in range(w)] if f1 and f2 else None

    def pixel(x, y):
        d = dist(x, y)
        co = max(0.0, min(1.0, .5 - d))
        if co <= 0.0:
            return b"\0\0\0\0"
        ci = max(0.0, min(1.0, .5 - d - lw)) if ln else co
        fa = alpha * ci if f1 else 0.0
        la = max(0.0, co - ci) if ln else 0.0
        a = fa + la
        if a <= 0.0:
            return b"\0\0\0\0"
        f = (cols[x] if cols else f1) or (0, 0, 0)
        c = [int((f[i] * fa + (ln[i] if ln else 0) * la) / a + .5) for i in range(3)]
        return bytes((c[0], c[1], c[2], int(min(1.0, a) * 255 + .5)))

    rows, body = [], None
    for y in range(h):
        mid_y = edge <= y < h - edge
        if mid_y and body is not None:
            rows.append(body)
            continue
        if w <= 2 * edge + 2:
            row = b"".join(pixel(x, y) for x in range(w))
        else:
            left = b"".join(pixel(x, y) for x in range(edge))
            right = b"".join(pixel(x, y) for x in range(w - edge, w))
            if cols:
                mid = b"".join(pixel(x, y) for x in range(edge, w - edge))
            else:
                mid = pixel(w // 2, y) * (w - 2 * edge)
            row = left + mid + right
        if mid_y:
            body = row
        rows.append(row)
    return png(w, h, rows)


def rounded(w, h, r=8, fill=None, line=None, fill2=None, lw=1.0, alpha=1.0, pad=0):
    """a rounded box (or a circle) as PNG bytes. fill2 = the colour runs to it from left to right; pad = empty edge"""
    w, h = max(1, int(w)), max(1, int(h))
    hx, hy = w / 2.0 - pad, h / 2.0 - pad
    r = max(0.0, min(float(r), hx, hy))

    def dist(x, y):
        dx, dy = abs(x + .5 - w / 2.0) - (hx - r), abs(y + .5 - h / 2.0) - (hy - r)
        return (max(dx, 0.0) ** 2 + max(dy, 0.0) ** 2) ** .5 + min(max(dx, dy), 0.0) - r
    return _shape(w, h, dist, int(pad + r) + 2, fill, line, fill2, lw, alpha)


def cut(w, h, c=8, fill=None, line=None, fill2=None, lw=1.0, alpha=1.0, pad=0):
    """the panel shape of this look: a box with the top left and the bottom right corner cut off, as PNG bytes"""
    w, h = max(1, int(w)), max(1, int(h))
    hx, hy = w / 2.0 - pad, h / 2.0 - pad
    c = max(0.0, min(float(c), hx, hy))
    diag = hx + hy - c

    def dist(x, y):
        px, py = x + .5 - w / 2.0, y + .5 - h / 2.0
        d = max(abs(px) - hx, abs(py) - hy)
        return max(d, (abs(px + py) - diag) * .70710678) if c else d
    return _shape(w, h, dist, int(pad + c) + 2, fill, line, fill2, lw, alpha)


BLADE_H = 19


def blade(n, colour, tip0=False, tip1=True, vertical=False, core=2.8, glow=9.0, dim=1.0):
    """a light blade as PNG bytes: white core, coloured glow. n = length, tips are round; BLADE_H pixels thick"""
    n, col = max(4, int(n)), _rgb(colour)
    cy = BLADE_H / 2.0
    a0 = glow * .8 if tip0 else -99.0
    a1 = n - glow * .8 if tip1 else n + 99.0

    def pixel(x, y):
        x += .5
        dx = a0 - x if x < a0 else x - a1 if x > a1 else 0.0
        d = (dx * dx + (y + .5 - cy) ** 2) ** .5
        k = max(0.0, min(1.0, core / 2.0 - d + .5))
        g = max(0.0, 1.0 - d / glow) ** 1.35
        a = k + (1 - k) * g
        if a <= .004:
            return b"\0\0\0\0"
        hot = max(0.0, min(1.0, 1 - (d - core / 2.0) / 1.7)) * .5
        c = [int((255 * k + (col[i] + (255 - col[i]) * hot) * (1 - k) * g) / a) for i in range(3)]
        return bytes((min(255, c[0]), min(255, c[1]), min(255, c[2]), int(min(1.0, a * dim) * 255)))
    e = int(glow) + 3
    rows = []
    for y in range(BLADE_H):
        if n <= 2 * e + 2:
            rows.append(b"".join(pixel(x, y) for x in range(n)))
        else:
            rows.append(b"".join(pixel(x, y) for x in range(e)) + pixel(n // 2, y) * (n - 2 * e)
                        + b"".join(pixel(x, y) for x in range(n - e, n)))
    if vertical:
        rows = [b"".join(rows[x][y * 4:y * 4 + 4] for x in range(BLADE_H)) for y in range(n)]
        return png(BLADE_H, n, rows)
    return png(n, BLADE_H, rows)


def _tick(on, round_=False, size=16, gap=7, hot=False, off=False):
    """tick box / round button picture with a transparent gap on the right"""
    line = "#23384c" if off else HOLO if (on or hot) else "#3a6488"
    if round_:
        base = rounded(size, size, size / 2.0, "#081420", line, lw=1.3)
    else:
        base = cut(size, size, 4.5, "#1a6aa5" if on else "#081420", line, lw=1.2)
    rows = _rows(base, size, size)                       # unpacked again to draw the mark (small, so pure python is fine)
    if on:
        for y in range(size):
            for x in range(size):
                if round_:
                    d = ((x + .5 - size / 2.0) ** 2 + (y + .5 - size / 2.0) ** 2) ** .5
                    c = max(0.0, min(1.0, size * .235 - d + .5))
                    col = (150, 224, 255)
                else:
                    c = max(_seg(x + .5, y + .5, .25, .52, .43, .70, size), _seg(x + .5, y + .5, .43, .70, .76, .30, size))
                    col = (255, 255, 255)
                if c > 0:
                    i = x * 4
                    for j in range(3):
                        rows[y][i + j] = int(rows[y][i + j] * (1 - c) + col[j] * c)
                    rows[y][i + 3] = max(rows[y][i + 3], int(255 * c))
    if off:
        for r in rows:
            for x in range(size):
                r[x * 4 + 3] = r[x * 4 + 3] * 6 // 10
    return png(size + gap, size, [bytes(r) + b"\0" * (gap * 4) for r in rows])


def _seg(px, py, x0, y0, x1, y1, n, thick=.95):
    x0, y0, x1, y1 = x0 * n, y0 * n, x1 * n, y1 * n
    dx, dy = x1 - x0, y1 - y0
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)))
    d = ((px - x0 - dx * t) ** 2 + (py - y0 - dy * t) ** 2) ** .5
    return max(0.0, min(1.0, thick - d + .5))


def _rows(data, w, h):
    raw = zlib.decompress(data[data.index(b"IDAT") + 4:-16])
    return [bytearray(raw[y * (w * 4 + 1) + 1:(y + 1) * (w * 4 + 1)]) for y in range(h)]


def _arrow(size=9, colour=DIM, up=False, padx=4):
    c = _rgb(colour)
    w = size + 2 * padx
    rows = []
    for y in range(size):
        r = bytearray(w * 4)
        for x in range(size):
            yy = size - 1 - y if up else y
            a = max(_seg(x + .5, yy + .5, .14, .34, .5, .70, size, .7), _seg(x + .5, yy + .5, .5, .70, .86, .34, size, .7))
            if a > 0:
                i = (x + padx) * 4
                r[i:i + 4] = bytes((c[0], c[1], c[2], int(a * 255)))
        rows.append(r)
    return png(w, size, rows)


# ---------------------------------------------------------------- the owner's own choice (blade colour) -----------------
def look_file():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "BlackwingTools", "look.json")


def look_settings():
    try:
        with open(look_file(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def saber_name():
    n = str(look_settings().get("saber", "blue"))
    return n if n in SABERS else "blue"


def set_saber(name, root=None):
    """remember the blade colour for every tool; an open window (root) shows it at once"""
    if name not in SABERS:
        raise ValueError(name)
    d = look_settings()
    d["saber"] = name
    p = look_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, p)
    look = look_of(root) if root is not None else None
    if look is not None:
        look.saber = SABERS[name]
        q = [root]
        while q:
            w = q.pop()
            q.extend(w.winfo_children())
            if hasattr(w, "_bw_draw"):
                w._bw_draw()


# ---------------------------------------------------------------- one Look per window tree -----------------------------
_o = {}            # the original tkinter functions
_done = [False]
_app = [None]


def look_of(w):
    try:
        r = w._root() if w is not None else tk._default_root
    except Exception:  # noqa: BLE001
        r = getattr(tk, "_default_root", None)
    return getattr(r, "_bw_look", None) if r is not None else None


class Look:
    def __init__(self, root):
        self.root = root
        self.photos = {}
        self.sized = []            # pictures whose size follows a window (old ones are dropped)
        self.kind = {}             # ttk button style -> kind
        self.made = set()
        self.names = {}
        self.fonts = {}
        self.saber = SABERS[saber_name()]
        fams = set(tkfont.families(root))
        self.head_font = "Bahnschrift SemiBold" if "Bahnschrift SemiBold" in fams else "Segoe UI Semibold"
        _head_font[0] = self.head_font
        self.st = ttk.Style(root)
        self._theme()
        self._defaults()

    # ------------------------------------------------------------ pictures
    def photo(self, key, make):
        p = self.photos.get(key)
        if p is None:
            p = tk.PhotoImage(master=self.root, data=base64.b64encode(make()))
            self.photos[key] = p
            if len(key) > 2 and key[0] in ("cut", "blade") and max(key[1], key[2] if isinstance(key[2], int) else 0) > 120:
                self.sized.append(key)
                if len(self.sized) > 60:
                    self.photos.pop(self.sized.pop(0), None)
        return p

    def box(self, w, h, c=8, fill=None, line=None, fill2=None, lw=1.0, alpha=1.0, pad=0):
        """cut-corner panel picture"""
        return self.photo(("cut", int(w), int(h), c, fill, line, fill2, lw, alpha, pad),
                          lambda: cut(w, h, c, fill, line, fill2, lw, alpha, pad))

    def ball(self, d, fill, line=None, lw=1.0):
        return self.photo(("ball", int(d), fill, line, lw), lambda: rounded(d, d, d / 2.0, fill, line, lw=lw))

    def blade(self, n, colour=None, tip0=False, tip1=True, vertical=False, core=2.8, dim=1.0):
        colour = colour or self.saber
        return self.photo(("blade", int(n), colour, tip0, tip1, vertical, core, dim),
                          lambda: blade(n, colour, tip0, tip1, vertical, core, dim=dim))

    def art(self, name):
        """a picture from bw_ui_art.py: SKY, PLANET, HILT, PAD, PAD_ON"""
        import bw_ui_art
        return self.photo(("art", name), lambda: base64.b64decode(getattr(bw_ui_art, name)))

    def space(self):
        """one big picture of the stars, shared by every canvas"""
        p = self.photos.get("space")
        if p is None:
            import bw_ui_art
            tile = self.art("SKY")
            tw, th = bw_ui_art.SKY_SIZE
            W = -(-max(self.root.winfo_screenwidth(), 1600) // tw) * tw
            H = -(-max(self.root.winfo_screenheight(), 1000) // th) * th
            p = tk.PhotoImage(master=self.root, width=W, height=H)
            p.tk.call(p, "copy", tile, "-to", 0, 0, W, H)
            self.photos["space"] = p
        return p

    def font(self, size, bold=False, semi=False):
        """semi = the title / button font"""
        fam = self.head_font if semi else "Segoe UI"
        key = (fam, size, bold)
        f = self.fonts.get(key)
        if f is None:
            f = tkfont.Font(root=self.root, family=fam, size=size, weight="bold" if bold else "normal")
            self.fonts[key] = f
        return f

    # ------------------------------------------------------------ ttk theme
    def _theme(self):
        st, cfg, mp, hf = self.st, _o["s_configure"], _o["s_map"], self.head_font
        if "blackwing" not in st.theme_names():
            _o["theme_create"](st, "blackwing", parent="clam")
        _o["theme_use"](st, "blackwing")

        def c(name, **kw):
            cfg(st, name, None, **kw)

        def m(name, **kw):
            mp(st, name, None, **kw)

        def el(name, base, *states, **kw):
            kw.setdefault("padding", 0)
            try:
                st.element_create(name, "image", base, *states, **kw)
            except tk.TclError:
                pass
        c(".", background=BG, foreground=FG, fieldbackground=FIELD, bordercolor=CARD_LINE, lightcolor=CARD_LINE,
          darkcolor=CARD_LINE, troughcolor=CARD, selectbackground=SEL, selectforeground="#ffffff", insertcolor=FG,
          arrowcolor=DIM, focuscolor=BG, font=("Segoe UI", 10), relief="flat")
        # buttons
        for k in KINDS:
            n, hot, down, off = [self._kind_photo(k, i) for i in range(4)]
            el("BW.b.%s" % k, n, ("disabled", off), ("pressed", down), ("active", hot), border=(10, 10, 10, 10), sticky="nsew",
               width=1, height=1)
        c("TButton", padding=(14, 7), anchor="center", background=BG, foreground=KINDS["neutral"][4], relief="flat", borderwidth=0,
          font=(hf, 10))
        m("TButton", background=[], relief=[], foreground=[("disabled", KINDS["neutral"][5])], bordercolor=[], lightcolor=[], darkcolor=[])
        st.layout("TButton", self._button_layout("neutral"))
        self.kind["TButton"] = "neutral"
        # tabs as cut plates
        t0 = self.box(30, 30, 8, None, None)
        t1 = self.box(30, 30, 8, NAV, "#3d8fca")
        t2 = self.box(30, 30, 8, NAV_HI, FIELD_LINE)
        el("BW.tab", t0, ("selected", t1), ("active", t2), border=(10, 10, 10, 10), sticky="nsew", width=1, height=1)
        c("TNotebook", background=BG, borderwidth=0, bordercolor=BG, lightcolor=BG, darkcolor=BG, tabmargins=(2, 4, 2, 8), padding=0)
        c("TNotebook.Tab", background=BG, foreground=DIM, padding=(14, 7), borderwidth=0, font=(hf, 10))
        m("TNotebook.Tab", background=[], lightcolor=[], bordercolor=[], padding=[], expand=[],
          foreground=[("selected", GOLD), ("active", FG), ("disabled", FAINT)])
        st.layout("TNotebook.Tab", [("BW.tab", {"sticky": "nswe", "children": [("Notebook.padding", {
            "side": "top", "sticky": "nswe", "children": [("Notebook.label", {"side": "top", "sticky": ""})]})]})])
        st.layout("BWPages.TNotebook.Tab", [])      # the tab row is gone, the side bar shows the pages
        c("BWPages.TNotebook", background=BG, borderwidth=0, tabmargins=0, padding=0, bordercolor=BG, lightcolor=BG, darkcolor=BG)
        # fields
        f0 = self.box(28, 28, 6, FIELD, FIELD_LINE)
        f1 = self.box(28, 28, 6, "#081523", HOLO)
        f2 = self.box(28, 28, 6, "#060a11", "#122233")
        el("BW.field", f0, ("disabled", f2), ("focus", f1), border=(8, 8, 8, 8), sticky="nsew", width=1, height=1)
        ar = self.photo(("arrow_dn",), lambda: _arrow(9, DIM))
        ar_hi = self.photo(("arrow_dn_hi",), lambda: _arrow(9, HOLO))
        el("BW.arrow", ar, ("active", ar_hi), sticky="")
        el("BWs.uparrow", self.photo(("arrow_up_s",), lambda: _arrow(8, DIM, True, 3)), sticky="")
        el("BWs.downarrow", self.photo(("arrow_dn_s",), lambda: _arrow(8, DIM, False, 3)), sticky="")
        st.layout("TEntry", [("BW.field", {"sticky": "nswe", "children": [("Entry.padding", {"sticky": "nswe", "children": [
            ("Entry.textarea", {"sticky": "nswe"})]})]})])
        st.layout("TCombobox", [("BW.field", {"sticky": "nswe", "children": [("BW.arrow", {"side": "right", "sticky": ""}),
                                ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [
                                    ("Combobox.textarea", {"sticky": "nswe"})]})]})])
        st.layout("TSpinbox", [("BW.field", {"sticky": "nswe", "children": [
            ("null", {"side": "right", "sticky": "", "children": [("BWs.uparrow", {"side": "top", "sticky": "e"}),
                                                                 ("BWs.downarrow", {"side": "bottom", "sticky": "e"})]}),
            ("Spinbox.padding", {"sticky": "nswe", "children": [("Spinbox.textarea", {"sticky": "nswe"})]})]})])
        for n in ("TEntry", "TCombobox", "TSpinbox"):
            c(n, foreground=FG, padding=(9, 5), background=BG, insertcolor=FG, selectbackground=SEL, selectforeground="#ffffff")
            m(n, background=[], fieldbackground=[], bordercolor=[], lightcolor=[], darkcolor=[], arrowcolor=[],
              foreground=[("disabled", FAINT)])
        m("TCombobox", selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", FG)])
        # scroll bars: a thin light, nothing else
        for o, side in (("Vertical", "ns"), ("Horizontal", "we")):
            v = o == "Vertical"
            tr = self.box(10, 24, 0) if v else self.box(24, 10, 0)
            th, t_hi = [self.photo(("thumb", v, x), lambda x=x: rounded(10, 24, 2, x, pad=3) if v else rounded(24, 10, 2, x, pad=3))
                        for x in (THUMB, THUMB_HI)]
            t_off = self.box(10, 24, 0) if v else self.box(24, 10, 0)
            el("BW%s.Scrollbar.trough" % o, tr, sticky=side, border=0)
            el("BW%s.Scrollbar.thumb" % o, th, ("disabled", t_off), ("pressed", t_hi), ("active", t_hi), sticky="nswe",
               border=(4, 8, 4, 8) if v else (8, 4, 8, 4))
            st.layout("%s.TScrollbar" % o, [("BW%s.Scrollbar.trough" % o, {"sticky": side, "children": [
                ("BW%s.Scrollbar.thumb" % o, {"expand": "1", "sticky": "nswe"})]})])
            c("%s.TScrollbar" % o, background=BG, troughcolor=BG, borderwidth=0, relief="flat")
            m("%s.TScrollbar" % o, background=[], bordercolor=[], lightcolor=[], darkcolor=[], arrowcolor=[])
        # tick boxes and round buttons
        for nm, rnd in (("check", False), ("radio", True)):
            el("BW.%s" % nm, self.tick(False, rnd), ("disabled", "selected", self.tick(True, rnd, off=True)), ("disabled", self.tick(False, rnd, off=True)),
               ("selected", self.tick(True, rnd)), ("active", self.tick(False, rnd, True)), sticky="")
        for n, e, pre in (("TCheckbutton", "BW.check", "Checkbutton"), ("TRadiobutton", "BW.radio", "Radiobutton")):
            st.layout(n, [("%s.padding" % pre, {"sticky": "nswe", "children": [
                (e, {"side": "left", "sticky": ""}), ("%s.label" % pre, {"side": "left", "sticky": "nswe"})]})])
            c(n, background=BG, foreground=FG, padding=(2, 3), indicatorcolor=FIELD)
            m(n, background=[], indicatorcolor=[], foreground=[("disabled", FAINT), ("active", "#ffffff")])
        # lists
        st.layout("Treeview", [("Treeview.padding", {"sticky": "nswe", "children": [("Treeview.treearea", {"sticky": "nswe"})]})])
        c("Treeview", background=FIELD, fieldbackground=FIELD, foreground=FG, borderwidth=0, relief="flat", rowheight=26, padding=2)
        m("Treeview", background=[("disabled", FIELD), ("selected", SEL)], foreground=[("disabled", FAINT), ("selected", "#ffffff")])
        c("Treeview.Heading", background=CARD_HI, foreground=GOLD_SOFT, relief="flat", borderwidth=0, padding=(8, 5),
          bordercolor=CARD_HI, lightcolor=CARD_HI, darkcolor=CARD_HI, font=(hf, 9))
        m("Treeview.Heading", background=[("active", BTN)], relief=[], bordercolor=[], lightcolor=[], darkcolor=[])
        # frames, bars
        c("TLabelframe", background=BG, bordercolor=CARD_LINE, lightcolor=BG, darkcolor=BG, relief="solid", borderwidth=1)
        c("TLabelframe.Label", background=BG, foreground=GOLD_SOFT, font=(hf, 10))
        c("TSeparator", background=LINE)
        c("TPanedwindow", background=BG)
        c("Sash", background=BG, sashthickness=7, gripcount=0, bordercolor=BG, lightcolor=BG, darkcolor=BG)
        # progress = a light blade that grows
        for o, v in (("Horizontal", False), ("Vertical", True)):
            b = self.blade(30, HOLO, tip0=False, tip1=True, vertical=v)
            tr = (self.photo(("trough", v), lambda: rounded(24, BLADE_H, 2, "#0e2233", pad=6)) if not v
                  else self.photo(("trough", v), lambda: rounded(BLADE_H, 24, 2, "#0e2233", pad=6)))
            el("BW%s.Progressbar.trough" % o, tr, border=(8, 0, 8, 0) if not v else (0, 8, 0, 8), sticky="we" if not v else "ns")
            el("BW%s.Progressbar.pbar" % o, b, border=(4, 0, 12, 0) if not v else (0, 4, 0, 12), sticky="we" if not v else "ns",
               **({"width": 1} if not v else {"height": 1}))
            c("%s.TProgressbar" % o, background=BG, troughcolor=BG, borderwidth=0, thickness=BLADE_H)
            st.layout("%s.TProgressbar" % o, [("BW%s.Progressbar.trough" % o, {"sticky": "nswe", "children": [
                ("BW%s.Progressbar.pbar" % o, {"side": "left" if not v else "bottom", "sticky": "ns" if not v else "we"})]})])
        c("TScale", background="#3d8fca", troughcolor=CARD, bordercolor=CARD, lightcolor="#3d8fca", darkcolor="#3d8fca")
        m("TScale", background=[("active", HOLO)])
        c("TMenubutton", background=BTN, foreground=FG, padding=(12, 5), arrowcolor=DIM, bordercolor=BTN_LINE, lightcolor=BTN,
          darkcolor=BTN, relief="flat", font=(hf, 10))
        m("TMenubutton", background=[("active", BTN_HI)])
        c("Card.TFrame", background=CARD)
        c("BWCard.TLabel", background=CARD, foreground=FG)

    def _button_layout(self, kind, element=None):
        return [(element or "BW.b.%s" % kind, {"sticky": "nswe", "children": [("Button.padding", {
            "sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})]

    def _kind_photo(self, kind, i, w=32, h=32):
        a, b = KINDS[kind][i]
        if a is None:
            return self.box(w, h, 8, None, None)
        if kind == "primary" and i != 3:
            return self.box(w, h, 8, a, None, b)
        return self.box(w, h, 8, a, b)

    def tick(self, on, rnd=False, hot=False, off=False):
        return self.photo(("tick", on, rnd, hot, off), lambda: _tick(on, rnd, hot=hot, off=off))

    def _defaults(self):
        """what a window part looks like when the tool gives no colour itself"""
        add = _o["option_add"]
        r = self.root
        menu = "#0a1420"
        for pat, val in (("*Background", BG), ("*background", BG), ("*foreground", FG), ("*Foreground", FG),
                         ("*activeBackground", BTN_HI), ("*activeForeground", "#ffffff"), ("*highlightBackground", BG),
                         ("*highlightColor", HOLO), ("*selectBackground", SEL), ("*selectForeground", "#ffffff"),
                         ("*insertBackground", FG), ("*disabledForeground", FAINT), ("*troughColor", CARD),
                         ("*Entry.background", FIELD), ("*Entry.disabledBackground", CARD), ("*Entry.readonlyBackground", CARD),
                         ("*Spinbox.disabledBackground", CARD), ("*Spinbox.readonlyBackground", CARD), ("*Text.background", FIELD), ("*Listbox.background", FIELD),
                         ("*Spinbox.background", FIELD), ("*Spinbox.buttonBackground", BTN), ("*Menu.background", menu),
                         ("*Menu.foreground", FG), ("*Menu.activeBackground", SEL), ("*Menu.activeForeground", "#ffffff"),
                         ("*Menu.relief", "flat"), ("*Menu.borderWidth", 0), ("*Menu.activeBorderWidth", 4), ("*Menu.font", "{Segoe UI} 10"),
                         ("*Menu.selectColor", HOLO), ("*TCombobox*Listbox.background", menu),
                         ("*TCombobox*Listbox.foreground", FG), ("*TCombobox*Listbox.selectBackground", SEL),
                         ("*TCombobox*Listbox.selectForeground", "#ffffff"), ("*TCombobox*Listbox.font", "{Segoe UI} 10"),
                         ("*TCombobox*Listbox.borderWidth", 0)):
            try:
                add(r, pat, val, 40)
            except tk.TclError:
                pass

    # ------------------------------------------------------------ what old code asks ttk.Style for
    def style_kw(self, style, kw):
        fam = style.rsplit(".", 1)[-1]
        if isinstance(kw.get("font"), (tuple, list)):
            f = kw["font"]
            if len(f) >= 3 and "bold" in str(f[2]) and isinstance(f[1], int) and f[1] >= 12 and "mono" not in str(f[0]).lower() and "consol" not in str(f[0]).lower():
                kw["font"] = (self.head_font, f[1])
        if fam == "TButton":
            bg = kw.pop("background", None)
            for k in ("bordercolor", "lightcolor", "darkcolor", "relief", "borderwidth", "focuscolor", "focusthickness", "fieldbackground"):
                kw.pop(k, None)
            if isinstance(kw.get("font"), (tuple, list)):
                kw["font"] = (self.head_font, kw["font"][1] if len(kw["font"]) > 1 else 10)
            if bg is not None and style != "TButton":
                k = button_kind(bg)
                self.kind[style] = k
                try:
                    self.st.layout(style, self._button_layout(k))
                except tk.TclError:
                    pass
                if k in ("primary", "go", "danger", "warn"):
                    kw["foreground"] = KINDS[k][4]
                    self._o_map(style, foreground=[("disabled", KINDS[k][5])])
            if "foreground" in kw:
                kw["foreground"] = remap(kw["foreground"], "fg")
            return kw
        if fam == "Tab":
            for k in ("background", "bordercolor", "lightcolor", "darkcolor", "borderwidth", "focuscolor", "relief", "font"):
                kw.pop(k, None)
            if "foreground" in kw:
                kw["foreground"] = DIM
            if "padding" in kw:
                kw["padding"] = (14, 7)
            return kw
        if fam in ("TEntry", "TCombobox", "TSpinbox"):
            for k in ("fieldbackground", "background", "bordercolor", "lightcolor", "darkcolor", "borderwidth", "relief", "arrowcolor",
                      "arrowsize", "selectbackground", "selectforeground"):
                kw.pop(k, None)
            if "padding" in kw:
                kw["padding"] = (9, 5)
        if fam == "TScrollbar":
            return {}
        if fam == "Heading":
            for k in ("relief", "bordercolor", "lightcolor", "darkcolor", "borderwidth", "font"):
                kw.pop(k, None)
            kw = {k: (CARD_HI if k == "background" else GOLD_SOFT if k == "foreground" else v) for k, v in kw.items()}
            return kw
        if fam == "TProgressbar":
            for k in ("background", "bordercolor", "lightcolor", "darkcolor", "troughcolor", "thickness", "borderwidth"):
                kw.pop(k, None)
            return kw
        if style == ".":
            for k in ("bordercolor", "lightcolor", "darkcolor", "focuscolor"):
                kw.pop(k, None)
        out = {k: _role_colour("-" + k, v) for k, v in kw.items()}
        if fam == "Treeview":
            for k in ("background", "fieldbackground"):
                if k in out:
                    out[k] = FIELD
        if fam == "TLabelframe":
            out.pop("relief", None)
            out.pop("borderwidth", None)
        return out

    def _o_map(self, style, **kw):
        _o["s_map"](self.st, style, None, **kw)

    def on(self, base, under):
        """the same ttk style for a part that stands on another colour (panels)"""
        if under == BG:
            return base
        name = "bwon%s.%s" % (under[1:], base)
        if name not in self.made:
            self.made.add(name)
            _o["s_configure"](self.st, name, None, background=under)
        return name

    def style_map(self, style, kw):
        fam = style.rsplit(".", 1)[-1]
        drop = ("background", "bordercolor", "lightcolor", "darkcolor", "relief", "fieldbackground", "arrowcolor", "focuscolor", "indicatorcolor")
        if fam in ("TButton", "Tab", "TEntry", "TCombobox", "TSpinbox", "TScrollbar", "TCheckbutton", "TRadiobutton", "TProgressbar"):
            for k in drop + ("selectbackground", "selectforeground"):
                kw.pop(k, None)
            if fam in ("TButton", "Tab", "TScrollbar"):
                kw.pop("foreground", None)
        out = {}
        for k, v in kw.items():
            if fam == "Treeview" and k == "background":
                v = [tuple(x[:-1]) + (SEL if "selected" in x else _role_colour("-background", x[-1]),) for x in v]
            elif fam == "Treeview" and k == "foreground":
                v = [tuple(x[:-1]) + ("#ffffff" if "selected" in x else _role_colour("-foreground", x[-1]),) for x in v]
            elif isinstance(v, (list, tuple)):
                try:
                    v = [tuple(x[:-1]) + (_role_colour("-" + k, x[-1]),) for x in v]
                except TypeError:
                    pass
            out[k] = v
        return out

    # ------------------------------------------------------------ buttons
    def button_style(self, kind, under, base="TButton", size=None, **opt):
        """name of a ttk style for one button: kind + the colour under it (the cut corners) + font / padding / text colour"""
        opt = {k: v for k, v in opt.items() if v is not None}
        key = (kind, under, base, size) + tuple(sorted((k, str(v)) for k, v in opt.items()))
        name = self.names.get(key)
        if name:
            return name
        name = "bw%d.%s" % (len(self.names), base)
        self.names[key] = name
        element = None
        if kind == "primary" and size:
            w, h = size
            element = "BW.p.%dx%d" % size
            if element not in self.made:
                self.made.add(element)
                n, hot, down, off = [self._kind_photo("primary", i, w, h) for i in range(4)]
                self.photos[("keep", element)] = (n, hot, down, off)
                try:
                    self.st.element_create(element, "image", n, ("disabled", off), ("pressed", down), ("active", hot), sticky="nsew",
                                           width=1, height=1, padding=0)
                except tk.TclError:
                    pass
        self.st.layout(name, self._button_layout(kind, element))
        _o["s_configure"](self.st, name, None, **dict({"background": under}, **opt))
        self._o_map(name, background=[("!invalid", under)], foreground=[("disabled", KINDS[kind][5])])
        return name


def _under(w):
    """the colour behind a widget (its nearest parent with one)"""
    p = getattr(w, "master", None)
    look = look_of(w)
    while p is not None:
        try:
            if isinstance(p, ttk.Widget):
                s = str(_o["cget"](p, "style") or "") or p.winfo_class()
                c = look.st.lookup(s, "background") if look else ""
            else:
                c = str(_o["cget"](p, "background"))
            c = _hex(remap(c, "bg")) if c else None
            if c:
                return c
        except (tk.TclError, AttributeError):
            pass
        p = getattr(p, "master", None)
    return BG


def _size_primary(w):
    """the main button's gold runs over its real width"""
    try:
        if not w.winfo_exists():
            return
        size = (w.winfo_width(), w.winfo_height())
        if size[0] < 8 or size[1] < 8 or size == getattr(w, "_bw_size", None):
            return
        w._bw_size = size
        w._bw_restyle()
    except tk.TclError:
        pass


def _watch_size(w):
    if getattr(w, "_bw_watch", False):
        return
    w._bw_watch = True

    def later(_e):
        if getattr(w, "_bw_job", None):
            return
        w._bw_job = w.after_idle(run)

    def run():
        w._bw_job = None
        _size_primary(w)
    w.bind("<Configure>", later, add="+")


# ---------------------------------------------------------------- the parts that replace tk.Button / tk.Scrollbar -------
_BTN_KEEP = ("command", "compound", "cursor", "image", "takefocus", "text", "textvariable", "underline", "width", "state", "class_", "name")
_ALIAS = {"bg": "background", "fg": "foreground", "bd": "borderwidth"}


class Button(ttk.Button):
    """tk.Button in the new look: takes tk.Button's options and calls (bg, fg, font, padx, relief, wraplength ...)"""
    _bw = True

    def __init__(self, master=None, cnf={}, **kw):  # noqa: B006
        kw = dict(tk._cnfmerge((cnf, kw)))
        self._op = {}
        self._bw_kind = kw.pop("kind", None)
        native = self._take(kw)
        ttk.Widget.__init__(self, master, "ttk::button", native)
        self._bw_restyle()

    def _take(self, kw):
        native = {}
        for k, v in kw.items():
            k = _ALIAS.get(k, k)
            if k in _BTN_KEEP:
                if k == "width":
                    try:
                        if int(v) > 0 and ("image" not in kw or int(v) < 60):
                            native[k] = int(v)
                    except (TypeError, ValueError):
                        pass
                    self._op[k] = v
                    continue
                native[k] = v
            else:
                self._op[k] = v
        return native

    def _bw_restyle(self):
        look = look_of(self)
        if look is None:
            return
        op = self._op
        under = _under(self)
        raw = op.get("background")
        kind = self._bw_kind or (button_kind(raw, under) if raw is not None else "neutral")
        if str(op.get("relief", "")) == "sunken" and kind in ("neutral", "ghost", "soft"):
            kind = "on"
        fg = op.get("foreground")
        if fg is not None:
            fg = remap(fg, "fg")
        if fg is None or kind in ("primary", "on") or str(fg).lower() in (FG, "#ffffff", "white") or _dark(fg):
            fg = KINDS[kind][4]

        def num(k, d):
            try:
                return int(float(str(op.get(k, d))))
            except (TypeError, ValueError):
                return d
        padx = max(num("padx", 12), 9) if "padx" in op else 12
        pady = max(num("pady", 5), 4) if "pady" in op else 5
        if op.get("width") is not None and "padx" not in op:
            padx = 6
        lines = num("height", 1)
        if 1 < lines < 12:
            pady += (lines - 1) * 8
        size = getattr(self, "_bw_size", None) if kind == "primary" else None
        style = look.button_style(kind, under, "TButton", size, foreground=fg, font=self._bw_font(look), padding=(padx, pady),
                                  anchor=op.get("anchor"), justify=op.get("justify"),
                                  wraplength=op.get("wraplength") if num("wraplength", 0) else None)
        ttk.Widget.configure(self, style=style)
        if kind == "primary":
            _watch_size(self)

    def _bw_font(self, look):
        """the tool's font size in the button font (fixed-width and named fonts stay)"""
        f = self._op.get("font")
        if f is None:
            return (look.head_font, 9)
        if isinstance(f, (tuple, list)) and f and str(f[0]).lower().startswith(("segoe ui", "arial", "helvetica", "calibri", "tahoma", "verdana")) \
                and not str(f[0]).lower().startswith(("segoe ui symbol", "segoe ui emoji")):
            return (look.head_font, f[1] if len(f) > 1 else 9)
        return f

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, str):
            return (cnf, "", "", "", self.cget(cnf))
        kw = dict(tk._cnfmerge((cnf, kw))) if cnf else kw
        if not kw:
            return {k: (k, "", "", "", self.cget(k)) for k in self.keys()}
        if "kind" in kw:
            self._bw_kind = kw.pop("kind")
            self._op.setdefault("_kind", 1)
        native = self._take(kw)
        if native:
            ttk.Widget.configure(self, native)
        self._bw_restyle()
        return None

    config = configure

    def cget(self, key):
        k = _ALIAS.get(key, key)
        if k in self._op:
            return self._op[k]
        if k in _BTN_KEEP or k == "style":
            return ttk.Widget.cget(self, k)
        return {"background": BTN, "foreground": FG, "activebackground": BTN_HI, "activeforeground": "#ffffff", "relief": "flat",
                "borderwidth": 0, "padx": 12, "pady": 5, "font": "TkDefaultFont", "height": 0, "anchor": "center",
                "justify": "center", "wraplength": 0, "highlightthickness": 0}.get(k, "")

    __getitem__ = cget

    def __setitem__(self, key, value):
        self.configure({key: value})

    def keys(self):
        return sorted(set([k for k in self._op if k[0] != "_"] + ["text", "command", "state", "image", "width", "background", "foreground", "font", "relief"]))

    def flash(self):
        pass


class Scrollbar(ttk.Scrollbar):
    """tk.Scrollbar drawn as the thin blue one"""

    def __init__(self, master=None, cnf={}, **kw):  # noqa: B006
        kw = dict(tk._cnfmerge((cnf, kw)))
        ttk.Widget.__init__(self, master, "ttk::scrollbar", {k: v for k, v in kw.items() if k in ("command", "orient", "cursor", "takefocus", "name", "class_")})

    def configure(self, cnf=None, **kw):
        kw = dict(tk._cnfmerge((cnf, kw))) if isinstance(cnf, dict) else kw
        kw = {k: v for k, v in kw.items() if k in ("command", "orient", "cursor", "takefocus")}
        return ttk.Widget.configure(self, **kw) if kw else None

    config = configure

    def __setitem__(self, key, value):
        self.configure({key: value})


def _dark(c):
    c = _hex(c)
    return bool(c) and _hls(c)[1] < .32


# ---------------------------------------------------------------- patches ----------------------------------------------
def _patch():
    M = tk.Misc
    _o.update(options=M._options, option_add=M.option_add, cget=M.cget, configure=M.configure, mainloop=M.mainloop, tk_init=tk.Tk.__init__,
              top_init=tk.Toplevel.__init__, check_init=tk.Checkbutton.__init__, radio_init=tk.Radiobutton.__init__,
              text_init=tk.Text.__init__, list_init=tk.Listbox.__init__, entry_init=tk.Entry.__init__, spin_init=tk.Spinbox.__init__,
              lf_init=tk.LabelFrame.__init__, pan_init=tk.PanedWindow.__init__, scale_init=tk.Scale.__init__,
              s_configure=ttk.Style.configure, s_map=ttk.Style.map, theme_use=ttk.Style.theme_use, theme_create=ttk.Style.theme_create,
              tag=ttk.Treeview.tag_configure, b_init=ttk.Button.__init__, tk_mainloop=tk.mainloop, tk_Button=tk.Button,
              tk_Scrollbar=tk.Scrollbar, show=messagebox._show, wm_title=tk.Wm.wm_title)
    for n in ("tab", "add", "insert", "hide", "forget"):
        _o["nb_" + n] = getattr(ttk.Notebook, n)
    for n in ("add", "insert", "delete", "entryconfigure"):
        _o["m_" + n] = getattr(tk.Menu, n)

    def _options(self, cnf, kw=None):
        res = _o["options"](self, cnf, kw)
        for i in range(0, len(res) - 1, 2):
            if res[i] in _ROLE or res[i] == "-selectbackground" or res[i] == "-font":
                out = list(res)
                for j in range(i, len(out) - 1, 2):
                    out[j + 1] = _head(out[j + 1]) if out[j] == "-font" else _role_colour(out[j], out[j + 1])
                return tuple(out)
        return res
    M._options = _options

    def option_add(self, pattern, value, priority=None):
        if isinstance(value, str) and value[:1] == "#":
            p = pattern.lower()
            if p.endswith("selectbackground"):
                value = SEL
            else:
                value = remap(value, "fg" if p.endswith(("foreground", "insertbackground")) else "bg")
        return _o["option_add"](self, pattern, value, priority)
    M.option_add = option_add

    def s_configure(self, style, query_opt=None, **kw):
        look = look_of(self.master)
        if look is not None and kw and query_opt is None:
            n = len(kw)
            kw = look.style_kw(style, dict(kw))
            if n and not kw:
                return None
        return _o["s_configure"](self, style, query_opt, **kw)
    ttk.Style.configure = s_configure

    def s_map(self, style, query_opt=None, **kw):
        look = look_of(self.master)
        if look is not None and kw and query_opt is None:
            kw = look.style_map(style, dict(kw))
            if not kw:
                return None
        return _o["s_map"](self, style, query_opt, **kw)
    ttk.Style.map = s_map

    def theme_use(self, themename=None):
        if themename is None or look_of(self.master) is None:
            return _o["theme_use"](self, themename)
        return None                       # the tools ask for clam / vista: the Blackwing theme stays
    ttk.Style.theme_use = theme_use

    def tag(self, tagname, option=None, **kw):
        kw = {k: _role_colour("-" + k, v) for k, v in kw.items()}
        return _o["tag"](self, tagname, option, **kw)
    ttk.Treeview.tag_configure = tag

    def tk_init(self, *a, **kw):
        embed = os.environ.pop("BW_EMBED", "") if threading.current_thread() is threading.main_thread() else ""
        if embed and "use" not in kw and len(a) < 6:          # this window is a page of another one (see page_of)
            kw["use"] = embed
        _o["tk_init"](self, *a, **kw)
        if kw.get("use") == embed != "":
            page_of(self, int(embed, 0))
        try:
            self._bw_look = Look(self)
            self.configure(bg=BG)
            if not getattr(sys, "frozen", False):
                self.iconphoto(True, logo(self._bw_look, 48), logo(self._bw_look, 32))
            self.bind("<Map>", lambda e, w=self: e.widget is w and dark_title(w), add="+")
        except Exception as e:  # noqa: BLE001 - never stop a tool because of its looks
            _complain(e)
    tk.Tk.__init__ = tk_init

    def top_init(self, master=None, cnf={}, **kw):  # noqa: B006
        _o["top_init"](self, master, cnf, **kw)
        try:
            self.bind("<Map>", lambda e, w=self: e.widget is w and dark_title(w), add="+")
        except tk.TclError:
            pass
    tk.Toplevel.__init__ = top_init

    # the menu bar of the main window (Windows paints its own one white): kept here and shown by MenuStrip
    def tk_configure(self, cnf=None, **kw):
        if getattr(self, "_bw_look", None) is None or getattr(self, "_bw_native_menu", False):
            return _o["configure"](self, cnf, **kw)
        if cnf == "menu":
            return ("menu", "menu", "Menu", "", str(getattr(self, "_bw_menu", None) or ""))
        if isinstance(cnf, dict) and "menu" in cnf:
            cnf = dict(cnf)
            kw.setdefault("menu", cnf.pop("menu"))
        if "menu" in kw:
            m = kw.pop("menu")
            self._bw_menu = self.nametowidget(m) if isinstance(m, str) and m else (m or None)
            strip = getattr(self, "_bw_strip", None)
            if strip is not None:
                strip.use(self._bw_menu)
            if not kw and not cnf:
                return None
        return _o["configure"](self, cnf, **kw)
    tk.Tk.configure = tk.Tk.config = tk_configure

    def tk_cget(self, key):
        if key == "menu" and getattr(self, "_bw_look", None) is not None and not getattr(self, "_bw_native_menu", False):
            return str(getattr(self, "_bw_menu", None) or "")
        return _o["cget"](self, key)
    tk.Tk.cget = tk.Tk.__getitem__ = tk_cget

    for n in ("add", "insert", "delete", "entryconfigure"):
        def mcall(self, *a, _f=_o["m_" + n], **kw):
            r = _f(self, *a, **kw)
            strip = getattr(self, "_bw_menu_strip", None)
            if strip is not None:
                strip.changed()
            return r
        setattr(tk.Menu, n, mcall)
    tk.Menu.entryconfig = tk.Menu.entryconfigure

    def ticker(orig, rnd):
        def init(self, master=None, cnf={}, **kw):  # noqa: B006
            kw = dict(tk._cnfmerge((cnf, kw)))
            look = look_of(master)
            if look is not None and not any(k in kw for k in ("image", "indicatoron", "bitmap")):
                bg = kw.get("bg", kw.get("background"))
                bg = remap(bg, "bg") if bg else None
                if bg is None:
                    fake = type("P", (), {"master": master, "_root": (master or tk._default_root)._root})()
                    bg = _under(fake)
                    kw["bg"] = bg
                if kw.get("width"):
                    try:
                        kw["width"] = int(kw["width"]) * 7 + 23
                    except (TypeError, ValueError):
                        kw.pop("width")
                kw.pop("height", None)
                kw.update(indicatoron=False, image=look.tick(False, rnd), selectimage=look.tick(True, rnd), compound="left",
                          relief="flat", offrelief="flat", bd=0, highlightthickness=0, selectcolor=bg, activebackground=bg)
                kw.setdefault("cursor", "hand2")
                kw["activeforeground"] = "#ffffff"
            orig(self, master, **kw)
        return init
    tk.Checkbutton.__init__ = ticker(_o["check_init"], False)
    tk.Radiobutton.__init__ = ticker(_o["radio_init"], True)

    def soften(orig, **defaults):
        def init(self, master=None, cnf={}, **kw):  # noqa: B006
            kw = dict(tk._cnfmerge((cnf, kw)))
            if look_of(master) is not None:
                for k, v in defaults.items():
                    alias = {"bd": "borderwidth"}.get(k)
                    if k not in kw and alias not in kw:
                        kw[k] = v
                if "relief" in kw and kw["relief"] not in ("flat",):
                    kw["relief"] = "flat"
            orig(self, master, **kw)
        return init
    edge = {"relief": "flat", "highlightthickness": 1, "highlightbackground": FIELD_LINE, "highlightcolor": HOLO}
    tk.Text.__init__ = soften(_o["text_init"], bd=0, padx=8, pady=6, **edge)
    tk.Listbox.__init__ = soften(_o["list_init"], bd=4, activestyle="none", **edge)
    tk.Entry.__init__ = soften(_o["entry_init"], bd=4, **edge)
    tk.Spinbox.__init__ = soften(_o["spin_init"], bd=3, buttonuprelief="flat", buttondownrelief="flat", **edge)
    tk.LabelFrame.__init__ = soften(_o["lf_init"], bd=0, relief="flat", highlightthickness=1, highlightbackground=CARD_LINE, fg=GOLD_SOFT)
    tk.PanedWindow.__init__ = soften(_o["pan_init"], bd=0, sashrelief="flat", relief="flat")
    tk.Scale.__init__ = soften(_o["scale_init"], bd=1, highlightthickness=0, sliderrelief="raised", activebackground="#3d8fca")

    def b_init(self, master=None, **kw):
        _o["b_init"](self, master, **kw)
        self._bw_base = str(kw.get("style") or "TButton")
        self._bw_restyle = functools.partial(_restyle_ttk, self)
        try:
            self._bw_restyle()
        except Exception as e:  # noqa: BLE001
            _complain(e)
    ttk.Button.__init__ = b_init

    def b_configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = dict(cnf, **kw)
            cnf = None
        if "style" in kw and hasattr(self, "_bw_base"):
            self._bw_base = str(kw.pop("style") or "TButton")
            if kw:
                ttk.Widget.configure(self, None, **kw)
            self._bw_restyle()
            return None
        return ttk.Widget.configure(self, cnf, **kw)
    ttk.Button.configure = ttk.Button.config = b_configure

    def on_panel(cls, base):
        """tick boxes and bars without an own style take the colour of the panel they stand on"""
        orig = cls.__init__

        def init(self, master=None, **kw):
            orig(self, master, **kw)
            if not kw.get("style"):
                try:
                    look = look_of(self)
                    if look is not None:
                        b = base if base else "%s.TProgressbar" % str(self.cget("orient")).capitalize()
                        n = look.on(b, _under(self))
                        if n != b:
                            ttk.Widget.configure(self, style=n)
                except Exception as e:  # noqa: BLE001
                    _complain(e)
        cls.__init__ = init
    on_panel(ttk.Checkbutton, "TCheckbutton")
    on_panel(ttk.Radiobutton, "TRadiobutton")
    on_panel(ttk.Progressbar, None)

    def mainloop(self, n=0):
        _ready(self._root())
        return _o["mainloop"](self, n)
    M.mainloop = mainloop

    def tk_mainloop(n=0):
        _ready(getattr(tk, "_default_root", None))
        return _o["tk_mainloop"](n)
    tk.mainloop = tk_mainloop

    for n in ("tab", "add", "insert", "hide", "forget"):
        def call(self, *a, _f=_o["nb_" + n], **kw):
            r = _f(self, *a, **kw)
            side = getattr(self, "_bw_side", None)
            if side is not None:
                side.tabs_changed()
            return r
        setattr(ttk.Notebook, n, call)

    tk.Button = Button
    tk.Scrollbar = Scrollbar
    messagebox._show = _show


def _restyle_ttk(w):
    """a ttk.Button of an old tool: same style name, new shape, with the right colour behind the cut corners"""
    look = look_of(w)
    if look is None:
        return
    base = w._bw_base
    kind, probe = None, base
    while kind is None and probe:
        kind = look.kind.get(probe)
        probe = probe.split(".", 1)[1] if "." in probe else ""
    kind = kind or "neutral"
    if not base.endswith("TButton"):
        return
    under = _under(w)
    size = getattr(w, "_bw_size", None) if kind == "primary" else None
    if kind == "primary":
        _watch_size(w)
    ttk.Widget.configure(w, style=look.button_style(kind, under, base, size))


_complained = set()


def _complain(e):
    k = "%s: %s" % (type(e).__name__, e)
    if k not in _complained:
        _complained.add(k)
        try:
            print("bw_ui: %s" % k, file=sys.stderr)
        except Exception:  # noqa: BLE001
            pass


def install(app=None):
    """switch the shared look on for this process (safe to call twice). Returns True when it is on."""
    if app:
        _app[0] = app
    if "--classic" in sys.argv:
        sys.argv = [a for a in sys.argv if a != "--classic"]
        os.environ["BW_UI"] = "0"
    if os.environ.get("BW_UI") == "0":
        return False
    if _done[0]:
        return True
    try:
        _patch()
        _done[0] = True
        os.environ["BW_WINDOW"] = "1"      # a program this window starts may ask the user something
        tk.Tk._bw_ui = True          # a tool with colour schemes of its own can ask for this
        return True
    except Exception as e:  # noqa: BLE001 - an unknown tkinter: keep the old look
        _complain(e)
        return False


# ---------------------------------------------------------------- windows ----------------------------------------------
def dark_title(win):
    """dark title bar + blue edge (Windows 11; older Windows keeps its own bar)"""
    if os.name != "nt" or getattr(win, "_bw_titled", False):
        return
    try:
        import ctypes
        u, d = ctypes.windll.user32, ctypes.windll.dwmapi
        u.GetAncestor.restype = ctypes.c_void_p
        u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        h = u.GetAncestor(win.winfo_id(), 2)
        win._bw_titled = True

        def bgr(c):
            r, g, b = _rgb(c)
            return r | g << 8 | b << 16
        for attr, val in ((20, 1), (35, bgr(TITLE)), (36, bgr(GOLD)), (34, bgr(CARD_LINE))):
            v = ctypes.c_int(val)
            d.DwmSetWindowAttribute(ctypes.c_void_p(h), attr, ctypes.byref(v), 4)
    except Exception:  # noqa: BLE001
        pass


def bo7_running():
    """is cod25.exe / the game open? (a quick look at the process list, nothing is touched)"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        import ctypes.wintypes as w

        class PE(ctypes.Structure):
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                        ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD), ("szExeFile", w.WCHAR * 260)]
        k = ctypes.windll.kernel32
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
        k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(PE)]
        k.CloseHandle.argtypes = [w.HANDLE]
        s = k.CreateToolhelp32Snapshot(2, 0)
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok, hit = k.Process32FirstW(s, ctypes.byref(e)), False
        while ok:
            if e.szExeFile.lower().startswith("cod25"):
                hit = True
                break
            ok = k.Process32NextW(s, ctypes.byref(e))
        k.CloseHandle(s)
        return hit
    except Exception:  # noqa: BLE001
        return False


def spaced(text):
    """HEADINGS with a little air between the letters"""
    return " ".join(str(text).upper())


def fit(text, font, room):
    """the text, cut with ... when it does not fit"""
    text = str(text)
    if font.measure(text) <= room:
        return text
    while text and font.measure(text + "…") > room:
        text = text[:-1]
    return text.rstrip() + "…"


def logo(look, size=48):
    import bw_ui_art
    s = min((k for k in bw_ui_art.LOGO if k >= size), default=max(bw_ui_art.LOGO))
    return look.photo(("logo", s), lambda: base64.b64decode(bw_ui_art.LOGO[s]))


def sky(canvas, x=0, y=0):
    """the stars on a canvas (draw this first; tag 'sky')"""
    return canvas.create_image(x, y, image=look_of(canvas).space(), anchor="nw", tags="sky")


def planet(canvas, x, y):
    """the lava planet, bottom right corner at x, y (tag 'planet')"""
    return canvas.create_image(x, y, image=look_of(canvas).art("PLANET"), anchor="se", tags="planet")


def saber(canvas, x, y, n, colour=None, tags="saber"):
    """hilt + light blade, n pixels long, the middle of it at height y"""
    L = look_of(canvas)
    canvas.create_image(x + 61, y, image=L.blade(max(20, n - 61), colour), anchor="w", tags=tags)
    canvas.create_image(x, y, image=L.art("HILT"), anchor="w", tags=tags)


_LIGHT = {"good": GOOD, "warn": WARN, "bad": BAD, "info": HOLO, "dim": FAINT}


def tool_name(root):
    """'Perk / Augment Maker' out of the exe name or the window title"""
    name = _app[0]
    if not name:
        try:
            name = root.title()
        except tk.TclError:
            name = ""
        for sep in (" - ", " – ", " — ", " | ", " ("):
            name = name.split(sep)[0]
    if name.lower().startswith("blackwing "):
        name = name[10:]
    return name.strip() or "Tools"


class Tip:
    """a small note next to the mouse"""

    def __init__(self, root):
        self.root, self.win, self.job = root, None, None

    def show(self, text, wait=350):
        self.hide()
        if text:
            self.job = self.root.after(wait, lambda: self._open(text))

    def _open(self, text):
        self.job = None
        x, y = self.root.winfo_pointerxy()
        self.win = w = tk.Toplevel(self.root)
        w.wm_overrideredirect(True)
        w.configure(bg=BTN_LINE)
        tk.Label(w, text=text, bg="#0a1420", fg=FG, justify="left", wraplength=380, padx=10, pady=6, font=("Segoe UI", 9)).pack(padx=1, pady=1)
        w.update_idletasks()
        x = min(x + 14, w.winfo_screenwidth() - w.winfo_reqwidth() - 6)
        w.wm_geometry("+%d+%d" % (x, y + 18))

    def hide(self):
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        if self.win is not None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None


class Sidebar(tk.Canvas):
    """badge + tool name + the pages (the one you are on has a light blade); foot = show the BO7 light at the bottom"""

    def __init__(self, parent, title="Blackwing", subtitle="", width=208, item_h=40, on_select=None, foot=True):
        super().__init__(parent, width=width, bg=SIDE, highlightthickness=0, bd=0)
        self.look = look_of(self)
        self.wd, self.item_h, self.on_select, self.foot = width, item_h, on_select, foot
        self.title_text, self.sub_text = title, subtitle
        self.items, self.sel, self.hot = [], None, None
        self.actions = []
        self.stat, self.stat_kind = "", "dim"
        self.top = 0
        self.tip = Tip(self)
        self.bind("<Configure>", lambda e: self._bw_draw())
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.bind("<MouseWheel>", self._wheel)

    def set_items(self, items):
        """[(key, label)] or [(key, label, enabled)]"""
        self.items = [tuple(i) + (True,) * (3 - len(i)) for i in items]
        self._bw_draw()

    def select(self, key):
        self.sel = key
        self._bw_draw()

    def add_action(self, label, command):
        self.actions.append((label, command))
        self._bw_draw()

    def status(self, text, kind="dim"):
        if (text, kind) != (self.stat, self.stat_kind):
            self.stat, self.stat_kind = text, kind
            self._bw_draw()

    @property
    def step(self):
        return self.item_h + (7 if self.item_h > 34 else 3)

    def _room(self):
        """(top, bottom) of the page list; the big badge only when there is room for it"""
        h = self.winfo_height()
        if in_page(self):                              # the window around it has the badge and the BO7 light
            self.big = None
            return 12, max(52, h - 14 - 26 * len(self.actions))
        foot = (44 if self.foot else 14) + 26 * len(self.actions)
        self.big = h >= 162 + len(self.items) * self.step + foot
        top = 162 if self.big else 86
        return top, max(top + 40, h - foot)

    def _bw_draw(self):
        L, w, h = self.look, self.wd, self.winfo_height()
        self.delete("all")
        if h < 10:
            return
        sky(self)
        self.create_line(w - 1, 0, w - 1, h, fill=LINE)
        y0, y1 = self._room()
        if self.big:
            self.create_image(w // 2, 14, image=logo(L, 84), anchor="n")
            self.create_text(w // 2, 115, text=spaced(self.title_text), fill=GOLD, font=L.font(14, semi=True))
            f = L.font(9)
            self.create_text(w // 2, 136, text=fit(self.sub_text, f, w - 20), fill="#b4c8dc", font=f)
        elif self.big is False:
            self.create_image(12, 14, image=logo(L, 48), anchor="nw")
            f = L.font(12, semi=True)
            self.create_text(70, 29, text=fit(spaced(self.title_text), f, w - 76), anchor="w", fill=GOLD, font=f)
            f = L.font(9)
            self.create_text(70, 50, text=fit(self.sub_text, f, w - 78), anchor="w", fill="#b4c8dc", font=f)
        full = len(self.items) * self.step
        self.top = max(0, min(self.top, full - (y1 - y0)))
        for i, (key, label, on) in enumerate(self.items):
            y = y0 + i * self.step - self.top
            if y < y0 - 2 or y + self.item_h > y1 + 2:
                continue
            tag = ("nav", "n%d" % i)
            if key == self.sel:
                self.create_image(18, y, image=L.box(w - 30, self.item_h, 10, NAV, NAV_LINE), anchor="nw", tags=tag)
                self.create_image(11, y + self.item_h // 2, image=L.blade(self.item_h + 8, None, True, True, True), tags=tag)
            elif self.hot == i and on:
                self.create_image(18, y, image=L.box(w - 30, self.item_h, 10, NAV_HI, FIELD_LINE), anchor="nw", tags=tag)
            f = L.font(11 if self.item_h > 34 else 10, semi=True)
            self.create_text(34, y + self.item_h // 2, text=fit(label, f, w - 58), anchor="w", font=f, tags=tag,
                             fill=GOLD if key == self.sel else (FG if self.hot == i else "#a9c0d6") if on else "#3f5468")
        if full > y1 - y0:
            a, b = self.top / full, (self.top + (y1 - y0)) / full
            self.create_rectangle(w - 6, y0 + a * (y1 - y0), w - 3, y0 + b * (y1 - y0), fill=THUMB, outline="")
        foot = self.foot and self.big is not None
        y = h - (44 if foot else 14)
        for label, _c in reversed(self.actions):
            y -= 26
            self.create_text(34, y + 13, text=label, anchor="w", fill=HOLO if self.hot == ("act", label) else DIM, font=L.font(9),
                             tags=("act", "act:" + label))
        if foot:
            self.create_line(14, h - 38, w - 14, h - 38, fill=LINE)
            self.create_image(20, h - 19, image=L.ball(9, _LIGHT.get(self.stat_kind, FAINT)))
            f = L.font(9)
            self.create_text(32, h - 20, text=fit(self.stat, f, w - 42), anchor="w", fill="#b4c8dc", font=f)

    draw = _bw_draw

    def _at(self, e):
        y0, y1 = self._room()
        if y0 - 2 <= e.y <= y1 and 6 <= e.x <= self.wd - 6:
            i = int((e.y - y0 + self.top) // self.step)
            if 0 <= i < len(self.items) and (e.y - y0 + self.top) - i * self.step <= self.item_h:
                return i
        for t in self.gettags("current"):
            if t.startswith("act:"):
                return ("act", t[4:])
        return None

    def _move(self, e):
        i = self._at(e)
        if i != self.hot:
            self.hot = i
            self.configure(cursor="hand2" if i is not None and (isinstance(i, tuple) or self.items[i][2]) else "")
            self._bw_draw()
            if isinstance(i, int) and self.look.font(11, semi=True).measure(self.items[i][1]) > self.wd - 58:
                self.tip.show(self.items[i][1])
            else:
                self.tip.hide()

    def _leave(self, _e):
        self.hot = None
        self.tip.hide()
        self._bw_draw()

    def _click(self, e):
        i = self._at(e)
        if isinstance(i, tuple):
            for label, cmd in self.actions:
                if label == i[1]:
                    cmd()
                    return
        elif i is not None and self.items[i][2]:
            self.select(self.items[i][0])
            if self.on_select:
                self.on_select(self.items[i][0])

    def _wheel(self, e):
        self.top -= int(e.delta / 120 * 48)
        self._bw_draw()


class TabSidebar(Sidebar):
    """the side bar of an old tool: its tab book's tabs are the pages"""

    def __init__(self, parent, nb, subtitle, width=198):
        n = len(nb.tabs())
        super().__init__(parent, "Blackwing", subtitle, width=width, item_h=38 if n <= 10 else 32, on_select=self._go)
        self.nb = nb
        nb._bw_side = self
        nb.configure(style="BWPages.TNotebook")
        nb.bind("<<NotebookTabChanged>>", lambda e: e.widget is nb and self.follow(), add="+")
        self.tabs_changed()

    def tabs_changed(self):
        if getattr(self, "_job", None) is None:
            self._job = self.after_idle(self._refill)

    def _refill(self):
        self._job = None
        try:
            items = []
            for t in self.nb.tabs():
                st = str(_o["nb_tab"](self.nb, t, "state"))
                if st != "hidden":
                    items.append((t, str(_o["nb_tab"](self.nb, t, "text")).strip(), st != "disabled"))
            self.set_items(items)
            self.follow()
        except tk.TclError:
            pass

    def follow(self):
        try:
            self.select(self.nb.select())
        except tk.TclError:
            pass

    def _go(self, key):
        try:
            self.nb.select(key)
        except tk.TclError:
            pass


class TabRow(tk.Canvas):
    """the tabs of a tab book as one or more rows of full words (ttk cuts them off when there are many). Pack it above the book"""

    def __init__(self, parent, nb):
        super().__init__(parent, height=30, bg=BG, highlightthickness=0, bd=0)
        self.look, self.nb, self.hot, self.at = look_of(self), nb, None, []
        nb.configure(style="BWPages.TNotebook")
        nb.bind("<<NotebookTabChanged>>", lambda e: self._bw_draw(), add="+")
        self.bind("<Configure>", lambda e: self._bw_draw())
        self.bind("<Motion>", lambda e: self._over(self._find(e)))
        self.bind("<Leave>", lambda e: self._over(None))
        self.bind("<Button-1>", lambda e: self._find(e) and self.nb.select(self._find(e)))

    def _find(self, e):
        return next((t for t, x, y, w in self.at if x <= e.x < x + w and y <= e.y < y + 30), None)

    def _over(self, t):
        if t != self.hot:
            self.hot = t
            self.configure(cursor="hand2" if t else "")
            self._bw_draw()

    def _bw_draw(self):
        W, f, x, y = self.winfo_width(), self.look.font(10, semi=True), 0, 0
        if W < 50:
            return
        self.delete("all")
        self.at, now = [], self.nb.select()
        for t in self.nb.tabs():
            if str(_o["nb_tab"](self.nb, t, "state")) == "hidden":
                continue
            s = str(_o["nb_tab"](self.nb, t, "text")).strip()
            w = f.measure(s) + 26
            if x and x + w > W:
                x, y = 0, y + 32
            on = t == now
            if on:
                self.create_image(x, y + 1, image=self.look.box(w - 4, 27, 6, "#0e2740", "#2f7fb8"), anchor="nw")
            self.create_text(x + (w - 4) // 2, y + 14, text=s, fill=GOLD if on else FG if t == self.hot else DIM, font=f)
            self.at.append((t, x, y, w))
            x += w
        if int(self.cget("height")) != y + 32:
            self.configure(height=y + 32)


class MenuStrip(tk.Frame):
    """the tool's menu bar (File, View ...) in the new look"""

    def __init__(self, parent, menu=None, bg=SIDE, on_change=None):
        super().__init__(parent, bg=bg)
        self.menu, self._job, self.on_change = None, None, on_change
        self.count = 0
        self.use(menu)

    def use(self, menu):
        if self.menu is not None:
            self.menu._bw_menu_strip = None
        self.menu = menu
        if menu is not None:
            menu._bw_menu_strip = self
        self.fill()

    def changed(self):
        if self._job is None:
            self._job = self.after_idle(self.fill)

    def fill(self):
        self._job = None
        try:
            for w in self.winfo_children():
                if not isinstance(w, tk.Menu):
                    w.destroy()
            self.count = 0
            end = self.menu.index("end") if self.menu is not None else None
            for i in range(0 if end is None else end + 1):
                if self.menu.type(i) in ("separator", "tearoff"):
                    continue
                b = Button(self, text=self.menu.entrycget(i, "label"), kind="ghost", padx=11, pady=4, state=self.menu.entrycget(i, "state"))
                b.configure(command=functools.partial(self._open, i, b))
                b.pack(side="left", padx=(2, 0), pady=2)
                self.count += 1
            if self.on_change:
                self.on_change(self)
        except tk.TclError:
            pass

    def _open(self, i, b):
        m = self.menu
        if m.type(i) != "cascade":
            m.invoke(i)
            return
        sub = m.nametowidget(m.entrycget(i, "menu"))
        try:
            sub.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
        finally:
            sub.grab_release()


class Header(tk.Canvas):
    """slim top bar for tools without pages: badge, name, menus, the BO7 light, a line of light below"""

    def __init__(self, parent, subtitle, height=64):
        height = 1 if in_page(parent) else height
        super().__init__(parent, height=height, bg=SIDE, highlightthickness=0, bd=0)
        self.look, self.sub_text, self.stat, self.stat_kind, self.hh = look_of(self), subtitle, "", "dim", height
        self.strip = None
        self.bind("<Configure>", lambda e: self._bw_draw())

    def status(self, text, kind="dim"):
        if (text, kind) != (self.stat, self.stat_kind):
            self.stat, self.stat_kind = text, kind
            self._bw_draw()

    def _bw_draw(self):
        L, w, h = self.look, self.winfo_width(), self.hh
        self.delete("all")
        if w < 10:
            return
        if in_page(self):                              # only the menus are left of it
            if self.strip is not None and self.strip.count:
                self.hh = 34
                self.create_window(8, 17, window=self.strip, anchor="w")
            if int(self.cget("height")) != self.hh:
                self.configure(height=self.hh)
            return
        sky(self, -260, -40)
        self.create_image(-10, h - 6, image=L.blade(w + 40, None, False, False, core=2.0, dim=.9), anchor="w")
        self.create_image(12, 6, image=logo(L, 48), anchor="nw")
        f, g = L.font(13, semi=True), L.font(9)
        self.create_text(72, 21, text=spaced("Blackwing"), anchor="w", fill=GOLD, font=f)
        self.create_text(72, 42, text=self.sub_text, anchor="w", fill="#b4c8dc", font=g)
        x = 72 + max(f.measure(spaced("Blackwing")), g.measure(self.sub_text)) + 28
        sw = g.measure(self.stat) + 30 if self.stat else 0
        if self.stat:
            self.create_image(w - sw + 4, 28, image=L.ball(9, _LIGHT.get(self.stat_kind, FAINT)))
            self.create_text(w - sw + 14, 27, text=self.stat, anchor="w", fill="#b4c8dc", font=g)
        if self.strip is not None and self.strip.count:
            self.create_window(x, 28, window=self.strip, anchor="w")

    draw = _bw_draw


# ---------------------------------------------------------------- old tools get the side bar / header -------------------
NO_FRAME = set()      # tool names that draw their own frame


def _ready(root):
    if root is None or getattr(root, "_bw_look", None) is None or getattr(root, "_bw_framed", False):
        return
    root._bw_framed = True
    try:
        frame(root)
    except Exception as e:  # noqa: BLE001
        _complain(e)
    if getattr(root, "_bw_menu", None) is not None and getattr(root, "_bw_strip", None) is None:
        root._bw_native_menu = True              # no place for our own strip: Windows shows the menu bar after all
        try:
            _o["configure"](root, menu=root._bw_menu)
        except tk.TclError as e:
            _complain(e)


def _biggest_book(root):
    """the tab book that fills the window (not one inside a side panel)"""
    root.update_idletasks()
    rw = max(root.winfo_width(), root.winfo_reqwidth() if root.winfo_width() < 50 else 0)
    rh = max(root.winfo_height(), root.winfo_reqheight() if root.winfo_height() < 50 else 0)
    q, best = list(root.winfo_children()), None
    while q:
        w = q.pop(0)
        if isinstance(w, tk.Toplevel):
            continue
        if isinstance(w, ttk.Notebook):
            ww = w.winfo_width() if w.winfo_width() > 50 else w.winfo_reqwidth()
            hh = w.winfo_height() if w.winfo_height() > 50 else w.winfo_reqheight()
            if ww >= rw * .62 and hh >= rh * .45 and len(w.tabs()) > 1:
                best = w
            break
        q.extend(w.winfo_children())
    return best


def _in_the_game(root):
    """a tool that puts things in the game gets the menu for it (undo)"""
    put = sys.modules.get("bw_put_in_game")
    if put is None:
        return
    try:
        m = getattr(root, "_bw_menu", None)
        if m is not None:
            put.menu(root, m)
        else:
            root.configure(menu=put.menu(root))
    except Exception as e:  # noqa: BLE001 - the tool also works without it
        _complain(e)


def frame(root):
    """give a finished old window its side bar (or header). Called once, right before the tool's main loop starts."""
    name = tool_name(root)
    if getattr(root, "_bw_shell", None) is not None or name in NO_FRAME:
        return
    kids = [w for w in root.winfo_children() if not isinstance(w, (tk.Toplevel, tk.Menu)) and w.winfo_manager() in ("pack", "grid")]
    if not kids:
        return
    _in_the_game(root)
    menu = getattr(root, "_bw_menu", None)
    book = _biggest_book(root)
    grid = any(w.winfo_manager() == "grid" for w in kids)
    zoomed = str(root.state()) == "zoomed"
    w0, h0 = root.winfo_width(), root.winfo_height()
    strip = None
    if book is not None:
        bar = TabSidebar(root, book, name)
        dx, dy = bar.wd, 0
        if menu is not None:
            strip = MenuStrip(root, menu)
            root.update_idletasks()
            dy = strip.winfo_reqheight()
    else:
        bar = Header(root, name)
        dx, dy = 0, bar.hh
        strip = bar.strip = MenuStrip(bar, menu, on_change=lambda s: bar._bw_draw())
    if grid:
        cols, rows = root.grid_size()
        slaves = [(w, w.grid_info()) for w in root.grid_slaves()]
        ccfg = [root.grid_columnconfigure(c) for c in range(cols)]
        rcfg = [root.grid_rowconfigure(r) for r in range(rows)]
        sx, sy = int(dx > 0), int(dy > 0)
        for w, i in slaves:
            w.grid_configure(column=int(i["column"]) + sx, row=int(i["row"]) + sy)
        if sx:
            for c in range(cols):
                root.grid_columnconfigure(c + 1, weight=ccfg[c]["weight"], minsize=ccfg[c]["minsize"], pad=ccfg[c]["pad"])
            root.grid_columnconfigure(0, weight=0, minsize=0, pad=0)
        if sy:
            for r in range(rows):
                root.grid_rowconfigure(r + 1, weight=rcfg[r]["weight"], minsize=rcfg[r]["minsize"], pad=rcfg[r]["pad"])
            root.grid_rowconfigure(0, weight=0, minsize=0, pad=0)
        if sx:
            bar.grid(row=0, column=0, rowspan=max(1, rows + sy), sticky="nsw")
            if sy:
                strip.grid(row=0, column=1, columnspan=max(1, cols), sticky="new")
        else:
            bar.grid(row=0, column=0, columnspan=max(1, cols), sticky="new")
    else:
        first = root.pack_slaves()[0]
        bar.pack(side="left" if dx else "top", fill="y" if dx else "x", before=first)
        if dx and strip is not None:
            strip.pack(side="top", fill="x", before=first)
    root._bw_bar = bar
    root._bw_strip = strip
    if not zoomed and w0 > 50:
        mw, mh = root.minsize()
        W, H = min(w0 + dx, root.winfo_screenwidth() - 16), min(h0 + dy, root.winfo_screenheight() - 90)
        root.geometry("%dx%d" % (max(W, w0), max(H, h0)))
        if mw > 1 or mh > 1:
            root.minsize(min(mw + dx, root.winfo_screenwidth() - 16), min(mh + dy, root.winfo_screenheight() - 90))
        root.after(500, make_room, root)
    root.after(350, _tab_rows, root)
    watch_bo7(root, bar)


def _tab_rows(root):
    """a smaller tab book whose tabs do not fit gets them as rows of full words (ttk squeezes them until nobody can read them)"""
    q = list(root.winfo_children())
    while q:
        w = q.pop()
        if isinstance(w, tk.Toplevel):
            continue
        q.extend(w.winfo_children())
        if isinstance(w, ttk.Notebook) and w.winfo_manager() == "pack" and "BWPages" not in str(w.cget("style")):
            w.bind("<Configure>", lambda e, nb=w: _tabs_fit(nb), add="+")          # also the ones on pages that were never open yet
            _tabs_fit(w)


def _tabs_fit(nb):
    try:
        if nb.winfo_width() < 60 or "BWPages" in str(nb.cget("style")):
            return
        f = look_of(nb).font(10)
        need = sum(f.measure(str(_o["nb_tab"](nb, t, "text"))) + 30 for t in nb.tabs() if str(_o["nb_tab"](nb, t, "state")) != "hidden")
        if need > nb.winfo_width():
            TabRow(nb.master, nb).pack(side="top", fill="x", before=nb)
    except Exception as e:  # noqa: BLE001
        _complain(e)


def on_screen(root):
    """a window that opened partly past the edge of the screen moves back into it"""
    x, y, w, h = root.winfo_rootx(), root.winfo_y(), root.winfo_width(), root.winfo_height()
    if str(root.state()) != "normal" or x < 0 or y < 0 or x > root.winfo_screenwidth():      # another screen: leave it there
        return
    nx, ny = max(0, min(x, root.winfo_screenwidth() - w - 8)), max(0, min(y, root.winfo_screenheight() - h - 88))
    if (nx, ny) != (x, y):
        root.geometry("+%d+%d" % (nx, ny))


def cut_off(root):
    """(pixels, pixels) missing: buttons and tick boxes that are cut off at the right or at the bottom of the window as it is now"""
    dx = dy = 0
    edge = (root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())
    q = [(w, edge) for w in root.winfo_children()]
    while q:
        w, (right, low) = q.pop()
        if isinstance(w, (tk.Toplevel, tk.Menu, tk.Canvas, tk.Text)) or w.winfo_manager() not in ("pack", "grid", "notebook", "panedwindow", "add"):
            continue
        up = w.master
        if isinstance(w, (ttk.Button, tk.Checkbutton, ttk.Checkbutton, ttk.Radiobutton, tk.Radiobutton)):
            if not up.winfo_ismapped():
                continue
            if not w.winfo_ismapped():                              # Tk hides a part it has no room for at all
                if w.winfo_manager() == "pack":
                    side = str(w.pack_info().get("side"))
                    if side in ("left", "right"):
                        dx = max(dx, w.winfo_reqwidth() + 6)
                    else:
                        dy = max(dy, w.winfo_reqheight() + 6)
                continue
            dx = max(dx, w.winfo_reqwidth() - w.winfo_width(), w.winfo_rootx() + w.winfo_reqwidth() - right)
            dy = max(dy, w.winfo_reqheight() - w.winfo_height(), w.winfo_rooty() + w.winfo_reqheight() - low)
            continue
        edge = (min(right, w.winfo_rootx() + w.winfo_width()), min(low, w.winfo_rooty() + w.winfo_height()))      # what its own panel shows of it
        q.extend((k, edge) for k in w.winfo_children())
    return (dx if dx > 3 else 0), (dy if dy > 3 else 0)


def make_room(root, tries=6, size=None):
    """let a window grow a little when its buttons are cut off (never past the screen, never after the user changed its size)"""
    try:
        now = (root.winfo_width(), root.winfo_height())
        if tries <= 0 or str(root.state()) != "normal" or (size and size != now):
            return
        on_screen(root)
        dx, dy = cut_off(root)
        new = (min(now[0] + dx, max(now[0], root.winfo_screenwidth() - 16)), min(now[1] + dy, max(now[1], root.winfo_screenheight() - 90)))
        if new == now:
            return
        root.geometry("%dx%d" % new)
        root.update_idletasks()
        root.after(120, make_room, root, tries - 1, new)
    except tk.TclError:
        pass


def in_page(widget):
    """is this window a page of another window (Map Studio)?"""
    return getattr(widget._root(), "_bw_page", False)


def page_of(root, holder):
    """this window lives inside another program's window. Twice a second: is that window still there, does it ask us to close?

    BW_EMBED_KEY = name of three Windows events: <key>_ready is set here when the tool has drawn itself, <key>_close by the window
    around us: the tool then does what its own X does (it may ask to save), and <key>_stay says that it stays open. Windows on a page have no title bar and no size of their own."""
    root._bw_page = True
    key = os.environ.pop("BW_EMBED_KEY", "")
    try:
        import ctypes
        k, u = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
        k.OpenEventW.restype = ctypes.c_void_p
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k.SetEvent.argtypes = [ctypes.c_void_p]
        u.IsWindow.argtypes = [ctypes.c_void_p]
        ask, stay, ready = (k.OpenEventW(0x100002, False, key + n) if key else None for n in ("_close", "_stay", "_ready"))
    except Exception as e:  # noqa: BLE001
        return _complain(e)

    def first():
        if ready:
            k.SetEvent(ready)
        look()

    def look():
        try:
            if not u.IsWindow(holder):
                root.destroy()                          # the window around us is gone (it ended without asking)
                return
            if ask and k.WaitForSingleObject(ask, 0) == 0:
                cmd = str(root.tk.call("wm", "protocol", root._w, "WM_DELETE_WINDOW"))
                if cmd:
                    root.tk.eval(cmd)
                else:
                    root.destroy()
                if root.winfo_exists() and stay:
                    k.SetEvent(stay)
            root.after(500, look)
        except tk.TclError:
            pass                                        # closed
    root.after(300, first)


def watch_bo7(root, bar):
    """'BO7 is closed' / 'BO7 is running' next to the light, looked up every few seconds"""
    def look():
        try:
            if not bar.winfo_exists():
                return
            if getattr(bar, "_own_status", None):
                bar.status(*bar._own_status)
            elif bo7_running():
                bar.status("BO7 is running", "warn")
            else:
                bar.status("BO7 is closed", "good")
            root.after(4000, look)
        except tk.TclError:
            pass
    look()


def status(root, text=None, kind="info"):
    """show your own line next to the light ('Building the pack...'); None = back to the BO7 line"""
    bar = getattr(root, "_bw_bar", None)
    if bar is None:
        return
    if hasattr(bar, "say"):
        bar.say(text or "", kind)
        return
    bar._own_status = (text, kind) if text else None
    if text:
        bar.status(text, kind)
    else:
        run = bo7_running()
        bar.status("BO7 is running" if run else "BO7 is closed", "warn" if run else "good")


class Console(tk.Canvas):
    """the strip at the bottom of a new window: the BO7 light, what the tool is doing, and a light blade that grows with the work"""

    def __init__(self, parent, height=36):
        super().__init__(parent, height=height, bg=SIDE, highlightthickness=0, bd=0)
        self.look, self.hh = look_of(self), height
        self.stat, self.stat_kind, self.text, self.kind, self.part = "", "dim", "", "dim", None
        self._busy = None
        self.bind("<Configure>", lambda e: self._bw_draw())

    def status(self, text, kind="dim"):
        if (text, kind) != (self.stat, self.stat_kind):
            self.stat, self.stat_kind = text, kind
            self._bw_draw()

    def say(self, text, kind="dim"):
        self.text, self.kind = text or "", kind
        self._bw_draw()

    def progress(self, part):
        """0 .. 1 = how much is done, -1 = busy (the blade moves), None = nothing running"""
        if part == self.part:
            return
        self.part = part
        if part is not None and part < 0:
            if self._busy is None:
                self._busy = 0
                self._tickle()
        else:
            self._busy = None
            self._bw_draw()

    def _tickle(self):
        if self._busy is None or not self.winfo_exists():
            return
        self._busy = (self._busy + 5) % 200
        self._bw_draw()
        self.after(60, self._tickle)

    def _bw_draw(self):
        L, w, h = self.look, self.winfo_width(), self.hh
        self.delete("all")
        if w < 20:
            return
        sky(self, -120, -300)
        self.create_line(0, 0, w, 0, fill=LINE)
        f, y, page = L.font(9), h // 2, in_page(self)
        if not page:
            self.create_image(20, y + 1, image=L.ball(9, _LIGHT.get(self.stat_kind, FAINT)))
            self.create_text(32, y, text=self.stat, anchor="w", fill="#b4c8dc", font=f)
        x = 18 if page else 32 + f.measure(self.stat) + 22
        right = w - 16
        if self.part is not None:
            n = 230
            right -= n
            if self._busy is not None:
                k = abs(self._busy - 100) / 100.0
                saber(self, right, y, int(66 + (n - 70) * (1 - k)))
            else:
                saber(self, right, y, int(82 + (n - 82) * max(0.0, min(1.0, self.part))))
            right -= 16
        if self.text:
            if not page:
                self.create_line(x - 10, 9, x - 10, h - 9, fill=LINE)
            col = {"good": GOOD, "warn": WARN, "bad": "#ff8f88", "info": "#9fdcff"}.get(self.kind, DIM)
            self.create_text(x, y, text=fit(self.text, f, right - x), anchor="w", fill=col, font=f)


class Shell(tk.Frame):
    """a new window: side bar + pages + console. pages = [(key, label, builder(parent) -> widget)], built when first opened"""

    def __init__(self, root, subtitle, pages, start=None, title="Blackwing", width=208):
        super().__init__(root, bg=BG)
        root._bw_shell = self
        root._bw_framed = True
        self.root, self.pages, self.built, self.key = root, {k: b for k, _l, b in pages}, {}, None
        self.labels = {k: l for k, l, _b in pages}
        self.console = Console(self)
        self.console.pack(side="bottom", fill="x")
        self.bar = Sidebar(self, title, subtitle, width=width, on_select=self.show, foot=False)
        self.bar.pack(side="left", fill="y")
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(side="left", fill="both", expand=True)
        self.strip = root._bw_strip = MenuStrip(self.body, getattr(root, "_bw_menu", None), on_change=self._strip)
        self._strip(self.strip)
        self.on_show = None
        self.bar.set_items([(k, l) for k, l, _b in pages])
        root._bw_bar = self.console
        self.pack(fill="both", expand=True)
        if pages:
            self.show(start or pages[0][0])
        watch_bo7(root, self.console)

    def _strip(self, s):
        if s.count and not s.winfo_manager():
            kids = self.body.pack_slaves()
            s.pack(side="top", fill="x", **({"before": kids[0]} if kids else {}))
        elif not s.count and s.winfo_manager():
            s.pack_forget()

    def page(self, key):
        if key not in self.built:
            f = tk.Frame(self.body, bg=BG)
            self.built[key] = f
            w = self.pages[key](f)
            if w is not None and not w.winfo_manager():
                w.pack(fill="both", expand=True)
        return self.built[key]

    def show(self, key):
        if key not in self.pages:
            return
        f = self.page(key)
        if self.key and self.key != key:
            self.built[self.key].pack_forget()
        self.key = key
        f.pack(fill="both", expand=True)
        self.bar.select(key)
        if self.on_show:
            self.on_show(key)


class PageHead(tk.Canvas):
    """gold title, a light blade under it, one line of help; right = builds a place for a search box or buttons"""

    def __init__(self, parent, title, sub, height=100, right=None):
        super().__init__(parent, height=height, bg=BG, highlightthickness=0, bd=0)
        self.look, self.t, self.s, self.hh = look_of(self), title, sub, height
        self.right_w = right(self) if right else None
        self.bind("<Configure>", lambda e: self._bw_draw())

    def set(self, title=None, sub=None):
        self.t = title if title is not None else self.t
        self.s = sub if sub is not None else self.s
        self._bw_draw()

    def _bw_draw(self):
        w = self.winfo_width()
        self.delete("all")
        if w < 20:
            return
        sky(self)
        L = self.look
        if self.right_w is not None:
            self.create_window(w - 26, 32, window=self.right_w, anchor="e")
        f = L.font(19, semi=True)
        t = spaced(self.t)
        self.create_text(28, 28, text=t, anchor="w", fill=GOLD, font=f)
        saber(self, 28, 55, max(260, min(f.measure(t) + 170, w - 80)))
        self.create_text(29, 80, text=self.s, anchor="w", fill="#b4c8dc", font=L.font(10), width=w - 56)

    draw = _bw_draw


class Panel(tk.Canvas):
    """a cut-corner panel that holds normal parts: put them in .inside"""

    def __init__(self, parent, title=None, pad=18, fill=CARD, line=CARD_LINE, stretch=False):
        super().__init__(parent, bg=_under(type("P", (), {"master": parent, "_root": parent._root})()), highlightthickness=0, bd=0)
        self.look, self.pad, self.fillc, self.linec, self.title, self.stretch = look_of(self), pad, fill, line, title, stretch
        self.inside = tk.Frame(self, bg=fill)
        self.top = pad + (26 if title else 0)
        self.win = self.create_window(pad, self.top, window=self.inside, anchor="nw", tags="inside")
        self.inside.bind("<Configure>", self._grow)
        self.bind("<Configure>", lambda e: self._bw_draw())
        self._grow()

    def _grow(self, _e=None):
        w, h = self.inside.winfo_reqwidth() + 2 * self.pad, self.inside.winfo_reqheight() + self.top + self.pad
        if (w, h) != (int(self.cget("width")), int(self.cget("height"))):
            self.configure(width=w, height=h)

    def _bw_draw(self):
        w, h, c = self.winfo_width(), self.winfo_height(), 14
        if w < 30 or h < 30:
            return
        self.delete("frame")
        self.create_polygon(c, 0, w - 1, 0, w - 1, h - 1 - c, w - 1 - c, h - 1, 0, h - 1, 0, c, fill=self.fillc, outline=self.linec, tags="frame")
        if self.title:
            self.create_text(self.pad, self.pad + 6, text=spaced(self.title), anchor="w", fill=GOLD_SOFT, font=self.look.font(10, semi=True), tags="frame")
        self.tag_lower("frame")
        self.itemconfigure(self.win, width=w - 2 * self.pad, **({"height": h - self.top - self.pad} if self.stretch else {}))


class Search(tk.Frame):
    """a search field with a grey hint; on_change(text) runs while typing"""

    def __init__(self, parent, hint, on_change, width=26):
        super().__init__(parent, bg=BG)
        self.hint, self.on_change, self.empty, self._job = hint, on_change, True, None
        self.e = ttk.Entry(self, width=width)
        self.e.pack(side="left", fill="x", expand=True)
        self.e.insert(0, hint)
        self.e.configure(foreground=FAINT)
        self.e.bind("<FocusIn>", self._in)
        self.e.bind("<FocusOut>", self._out)
        self.e.bind("<KeyRelease>", self._key)
        self.e.bind("<Escape>", lambda e: self.clear())

    def _in(self, _e):
        if self.empty:
            self.e.delete(0, "end")
            self.e.configure(foreground=FG)

    def _out(self, _e):
        if not self.e.get():
            self.empty = True
            self.e.insert(0, self.hint)
            self.e.configure(foreground=FAINT)

    def _key(self, _e):
        self.empty = not self.e.get()
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(160, self._run)

    def _run(self):
        self._job = None
        self.on_change(self.get())

    def get(self):
        return "" if self.empty else self.e.get().strip()

    def clear(self):
        self.e.delete(0, "end")
        self.empty = True
        self.on_change("")


# ---------------------------------------------------------------- lists of things ---------------------------------------
class _Cards(tk.Frame):
    """what Rack and CardList share: page head, scrolling (the stars and the planet stay), buttons drawn on the canvas.

    set_sections([{"title": "BLACK OPS III", "note": "38 of 87 in your game", "cards": [card, ...]}, ...])
    card = {"key", "name", "sub", "image": PhotoImage or None, "pill": (text, kind) or None, "lit": True = in the game,
            "buttons": [{"id", "text", "kind", "on": True, "tip": ""}]}
    on_action(key, button id) is called on a click (button id "" = the card itself)."""

    def __init__(self, parent, title, sub, on_action, right=None, head_h=100):
        super().__init__(parent, bg=BG)
        self.look = look_of(self)
        self.on_action = on_action
        self.sections, self.pos, self.hot, self.hot_card, self.btn, self.empty = [], {}, None, None, {}, "Nothing here yet."
        self.head = PageHead(self, title, sub, head_h, right)
        self.head.pack(fill="x")
        mid = tk.Frame(self, bg=BG)
        mid.pack(fill="both", expand=True)
        self.cv = c = tk.Canvas(mid, bg=BG, highlightthickness=0, bd=0, yscrollincrement=1)
        self.sb = ttk.Scrollbar(mid, orient="vertical", command=self.cv.yview)
        self.sb.pack(side="right", fill="y", padx=(0, 4), pady=4)
        c.pack(side="left", fill="both", expand=True)
        c.configure(yscrollcommand=self._ys)
        c.bind("<Configure>", self._later)
        c.bind("<Motion>", self._motion)
        c.bind("<Leave>", lambda e: self._set_hot(None, None))
        c.bind("<Button-1>", self._click)
        c.bind("<MouseWheel>", self._wheel)
        for seq, n in (("<Down>", 60), ("<Up>", -60), ("<Next>", 400), ("<Prior>", -400)):
            c.bind(seq, lambda e, n=n: self._by(n))
        # without a mouse: Tab comes here, Left / Right go from button to button, Enter or Space presses the lit one
        c.configure(takefocus=1)
        for seq, n in (("<Right>", 1), ("<Left>", -1)):
            c.bind(seq, lambda e, n=n: self._next(n))
        for seq in ("<Return>", "<KP_Enter>", "<space>"):
            c.bind(seq, self._press)
        c.bind("<FocusIn>", lambda e: self.keys and self._next(0))
        c.bind("<FocusOut>", lambda e: self._set_hot(None, None))
        self.keys = True
        self.tip = Tip(self)
        self._job = None

    def _ys(self, a, b):
        self.sb.set(a, b)
        y = self.cv.canvasy(0)
        self.cv.coords("sky", 0, y - self.head.hh)
        self.cv.coords("planet", self.cv.winfo_width(), y + self.cv.winfo_height())

    def _by(self, n):
        a, b = self.cv.yview()
        if a > 0 or b < 1:
            self.cv.yview_scroll(int(n), "units")

    def _wheel(self, e):
        self._by(-e.delta / 120 * 96)
        self._motion(e)

    def _later(self, _e=None):
        if self._job is None:
            self._job = self.after(15, self._bw_draw)

    def set_sections(self, sections, empty=None):
        self.sections = sections
        if empty is not None:
            self.empty = empty
        self._later()

    def card(self, key):
        for s in self.sections:
            for c in s["cards"]:
                if c["key"] == key:
                    return c
        return None

    refresh = _later

    def _bt(self, text, kind, hot, on=True, w=None, h=32):
        """picture + size of one button"""
        L = self.look
        w = w or max(66, L.font(10, semi=True).measure(text) + 32)
        i = 3 if not on else 1 if hot else 0
        a, b = KINDS[kind][i]
        gold = kind == "primary" and on
        return L.box(w, h, 8, a, None if gold else b, b if gold else None), w, KINDS[kind][4 if on else 5]

    def _button(self, key, b, x, y, w=None, h=32):
        """draws one button with its left top corner at x, y; returns its width"""
        c, on = self.cv, b.get("on", True)
        im, w, fg = self._bt(b["text"], b.get("kind", "neutral"), False, on, w, h)
        bt = "b:%s:%s" % (key, b["id"])
        c.create_image(x, y, anchor="nw", image=im, tags=("btn", bt, "bi:" + bt, "k:" + key))
        c.create_text(x + w / 2, y + h // 2, text=b["text"], fill=fg, font=self.look.font(10, semi=True), tags=("btn", bt, "k:" + key))
        self.btn[bt] = (key, b, w, h)
        return w

    def _pill(self, text, kind, x, y, tag, anchor="ne"):
        """a small status plate; returns its width"""
        c, f = self.cv, self.look.font(9)
        w = f.measure(text) + 20
        bg, fg = PILLS[kind]
        x0 = x - w if anchor == "ne" else x
        c.create_image(x0, y, anchor="nw", image=self.look.box(w, 22, 6, bg, mix(bg, fg, .35)), tags=tag)
        c.create_text(x0 + w / 2, y + 11, text=text, fill=fg, font=f, tags=tag)
        return w

    def _bw_draw(self):
        self._job = None
        c, L = self.cv, self.look
        W, H = c.winfo_width(), c.winfo_height()
        if W < 60:
            return
        top = c.canvasy(0) if self.pos else 0
        c.delete("all")
        sky(c, 0, top - self.head.hh)
        planet(c, W, top + H)
        self.pos, self.btn, n, y = {}, {}, 0, 2
        for s in self.sections:
            if not s["cards"]:
                continue
            if s.get("title"):
                f = L.font(11, semi=True)
                t = spaced(s["title"])
                c.create_text(30, y + 13, anchor="w", fill=HOLO, font=f, text=t)
                x = 30 + f.measure(t) + 14
                if s.get("note"):
                    c.create_text(x, y + 14, anchor="w", fill=DIM, font=L.font(9), text=s["note"])
                    x += L.font(9).measure(s["note"]) + 14
                c.create_line(x, y + 14, W - 26, y + 14, fill=CARD_LINE)
                y += 32
            y = self._draw_cards(s["cards"], y, W)
            n += len(s["cards"])
            y += 12
        if not n:
            c.create_text(W // 2, 130, text=self.empty, fill=DIM, font=L.font(12), width=W - 120, justify="center")
        c.configure(scrollregion=(0, 0, W, max(y + 6, H)))
        c.yview_moveto(0)
        if top:
            c.yview_scroll(int(top), "units")
        self._ys(*c.yview())

    def _tags(self):
        bt = key = None
        for t in self.cv.gettags("current"):
            if t.startswith("b:"):
                bt = t
            elif t.startswith("k:"):
                key = t[2:]
        return bt, key

    def _motion(self, _e):
        self._set_hot(*self._tags())

    def _set_hot(self, bt, key):
        if key != self.hot_card:
            for k, on in ((self.hot_card, False), (key, True)):
                if k is not None:
                    self._light(k, on)
            self.hot_card = key
        if bt == self.hot:
            return
        for t, on in ((self.hot, False), (bt, True)):
            if t in self.btn:
                _k, b, w, h = self.btn[t]
                if b.get("on", True):
                    self.cv.itemconfigure("bi:" + t, image=self._bt(b["text"], b.get("kind", "neutral"), on, True, w, h)[0])
        self.hot = bt
        b = self.btn[bt][1] if bt in self.btn else None
        self.cv.configure(cursor="hand2" if b and b.get("on", True) else "")
        self.tip.show(b.get("tip")) if b and b.get("tip") else self.tip.hide()

    def _light(self, key, on):
        """the panel under the mouse gets a brighter edge"""

    def _next(self, n):
        """keyboard: lights the button n places further (0 = the one that was lit last, or the first) and scrolls to it"""
        on = [t for t, v in self.btn.items() if v[1].get("on", True)]
        if not on:
            return
        old = getattr(self, "at", None)
        self.at = on[(on.index(old) + n) % len(on)] if old in on else on[0]
        key = self.btn[self.at][0]
        a, b = self.pos.get(key, (0, 0))
        top, h = self.cv.canvasy(0), self.cv.winfo_height()
        if a < top or b > top + h:
            self._by(a - 10 - top if a < top or b - a > h else b + 10 - top - h)
        self._set_hot(self.at, key)

    def _press(self, _e):
        if self.hot in self.btn and self.btn[self.hot][1].get("on", True):
            self.at = self.hot
            self.tip.hide()
            self.on_action(self.btn[self.hot][0], self.btn[self.hot][1]["id"])
        return "break"

    def _click(self, _e):
        self.keys = False   # a click must not light another button first
        self.cv.focus_set()
        self.after_idle(lambda: setattr(self, "keys", True))
        self.tip.hide()
        bt, key = self._tags()
        if bt in self.btn:
            key, b = self.btn[bt][:2]
            if b.get("on", True):
                self.on_action(key, b["id"])
        elif key is not None:
            self.on_action(key, "")

    def see(self, key):
        if key in self.pos:
            self.cv.yview_moveto(0)
            self.cv.yview_scroll(max(0, int(self.pos[key][0]) - 40), "units")


class Rack(_Cards):
    """a weapon rack: tiles next to each other, each thing stands on a projector. "lit" things are really in the game (gold
    light), the others are holograms (blue light). Pictures: at most Rack.PIC pixels."""
    PIC = (250, 92)

    def __init__(self, parent, title, sub, on_action, right=None, tile=300, tile_h=226, head_h=100):
        self.want, self.tile_h = tile, tile_h
        super().__init__(parent, title, sub, on_action, right, head_h)

    def _draw_cards(self, cards, y, W):
        gap, x0 = 14, 26
        room = W - x0 - 20
        cols = max(1, int((room + gap) // (self.want + gap)))
        self.tile_w = tw = max(200, int((room - gap * (cols - 1)) // cols)) // 4 * 4
        for i, k in enumerate(cards):
            self._draw_tile(k, x0 + (i % cols) * (tw + gap), y + (i // cols) * (self.tile_h + gap), tw)
        return y + -(-len(cards) // cols) * (self.tile_h + gap)

    def _plate(self, hot):
        return self.look.box(self.tile_w, self.tile_h, 16, "#0d1828" if hot else CARD, HOLO if hot else CARD_LINE, alpha=.92)

    def _light(self, key, on):
        self.cv.itemconfigure("bg:" + key, image=self._plate(on))

    def _draw_tile(self, k, x, y, w):
        c, L, h, key = self.cv, self.look, self.tile_h, k["key"]
        tag = ("card", "k:" + key)
        self.pos[key] = (y, y + h)
        c.create_image(x, y, anchor="nw", tags=tag + ("bg:" + key,), image=self._plate(False))
        cx = x + w // 2
        c.create_image(cx, y + 140, anchor="s", image=L.art("PAD_ON" if k.get("lit") else "PAD"), tags=tag)
        if k.get("image") is not None:
            c.create_image(cx, y + 82, image=k["image"], tags=tag)
        if k.get("pill"):
            self._pill(k["pill"][0], k["pill"][1], x + w - 10, y + 10, tag)
        nf, sf = L.font(13, semi=True), L.font(9)
        c.create_text(x + 16, y + 150, anchor="w", text=fit(k["name"], nf, w - 30), fill="#ffffff", font=nf, tags=tag)
        c.create_text(x + 16, y + 169, anchor="w", text=fit(k.get("sub", ""), sf, w - 30), fill=DIM, font=sf, tags=tag)
        bs = k.get("buttons") or []
        if bs:
            bw = (w - 24 - 6 * (len(bs) - 1)) // len(bs)
            for i, b in enumerate(bs):
                self._button(key, b, x + 12 + i * (bw + 6), y + h - 42, bw)


class CardList(_Cards):
    """rows: picture, name, small line, status, buttons"""

    def __init__(self, parent, title, sub, on_action, right=None, card_h=78, pic_w=0, head_h=100):
        self.card_h, self.pic_w = card_h, pic_w
        super().__init__(parent, title, sub, on_action, right, head_h)

    def _plate(self, hot):
        return self.look.box(self.row_w, self.card_h, 14, "#0d1828" if hot else CARD, HOLO if hot else CARD_LINE, alpha=.92)

    def _light(self, key, on):
        self.cv.itemconfigure("bg:" + key, image=self._plate(on))

    def _draw_cards(self, cards, y, W):
        c, L, h = self.cv, self.look, self.card_h
        x0, x1 = 26, W - 22
        self.row_w = x1 - x0
        for k in cards:
            key = k["key"]
            tag = ("card", "k:" + key)
            self.pos[key] = (y, y + h)
            c.create_image(x0, y, anchor="nw", tags=tag + ("bg:" + key,), image=self._plate(False))
            tx = x0 + 20
            if k.get("image") is not None:
                c.create_image(x0 + 16 + self.pic_w // 2, y + h // 2, image=k["image"], tags=tag)
            if self.pic_w:
                tx = x0 + 16 + self.pic_w + 18
            bx = x1 - 14
            for b in reversed(k.get("buttons") or []):
                w = max(66, L.font(10, semi=True).measure(b["text"]) + 32)
                self._button(key, b, bx - w, y + h // 2 - 16, w)
                bx -= w + 8
            if k.get("pill"):
                bx -= self._pill(k["pill"][0], k["pill"][1], bx - 4, y + h // 2 - 11, tag) + 14
            room = max(60, bx - tx - 6)
            nf, sf = L.font(12, semi=True), L.font(9)
            c.create_text(tx, y + h // 2 - 11, anchor="w", text=fit(k["name"], nf, room), fill="#ffffff", font=nf, tags=tag)
            c.create_text(tx, y + h // 2 + 12, anchor="w", text=fit(k.get("sub", ""), sf, room), fill=DIM, font=sf, tags=tag)
            y += h + 8
        return y


# ---------------------------------------------------------------- dialogs ----------------------------------------------
def dialog(parent, title, text, buttons=(("ok", "OK", "primary"),), icon=None, default=None, cancel=None, detail=None, width=460, build=None):
    """a message in the Blackwing look; returns the id of the button that was pressed (cancel when closed).
    build(frame) may add own parts between the text and the buttons."""
    root = parent._root() if parent is not None else tk._default_root
    top = parent.winfo_toplevel() if parent is not None else root
    w = tk.Toplevel(root)
    w.withdraw()
    w.title(title or "Blackwing")
    w.configure(bg=CARD)
    w.resizable(False, False)
    L = look_of(w)
    out = [cancel if cancel is not None else buttons[-1][0]]
    col = {"error": BAD, "warning": WARN, "question": HOLO, "info": HOLO, "good": GOOD}.get(icon, HOLO)
    head = tk.Canvas(w, height=50, bg=SIDE, highlightthickness=0, bd=0)
    head.pack(fill="x")
    f = L.font(13, semi=True)

    def draw_head(_e=None):
        head.delete("all")
        sky(head, -300, -120)
        head.create_image(28, 22, image=L.ball(26, "#0b1a28", col, lw=1.6))
        head.create_text(28, 22, text={"error": "✕", "warning": "!", "question": "?", "good": "✓"}.get(icon, "i"), fill=col, font=L.font(11, semi=True))
        head.create_text(50, 21, text=fit(title or "Blackwing", f, head.winfo_width() - 60), anchor="w", fill=GOLD, font=f)
        head.create_image(-10, 44, image=L.blade(head.winfo_width() + 40, SABERS["red"] if icon == "error" else None, False, False, core=2.0, dim=.9), anchor="w")
    head.bind("<Configure>", draw_head)
    body = tk.Frame(w, bg=CARD)
    body.pack(fill="both", expand=True, padx=24, pady=(16, 8))
    text = str(text)
    if text.count("\n") > 16 or len(text) > 1400:
        t = tk.Text(body, width=72, height=18, wrap="word", bg=FIELD, fg=FG, font=("Segoe UI", 10))
        t.insert("1.0", text)
        t.configure(state="disabled")
        t.pack(fill="both", expand=True)
    else:
        tk.Label(body, text=text, bg=CARD, fg=FG, justify="left", anchor="w", wraplength=width, font=("Segoe UI", 10)).pack(anchor="w")
    if detail:
        tk.Label(body, text=detail, bg=CARD, fg=DIM, justify="left", anchor="w", wraplength=width, font=("Segoe UI", 9)).pack(anchor="w", pady=(8, 0))
    if build:
        build(body)
    row = tk.Frame(w, bg=CARD)
    row.pack(fill="x", padx=24, pady=(6, 18))

    def done(v):
        out[0] = v
        w.destroy()
    first = None
    for bid, label, kind in reversed(buttons):
        b = Button(row, text=label, kind=kind, padx=20, pady=7, font=("Segoe UI", 10), command=lambda v=bid: done(v))
        b.pack(side="right", padx=(8, 0))
        if bid == (default if default is not None else buttons[0][0]):
            first = b
    w.bind("<Escape>", lambda e: done(out[0]))
    w.bind("<Return>", lambda e: done(default if default is not None else buttons[0][0]))
    w.protocol("WM_DELETE_WINDOW", w.destroy)
    w.update_idletasks()
    ww, hh = max(w.winfo_reqwidth(), f.measure(title or "") + 90, 340), w.winfo_reqheight()
    if top.winfo_viewable():
        x = top.winfo_rootx() + (top.winfo_width() - ww) // 2
        y = top.winfo_rooty() + max(30, (top.winfo_height() - hh) // 3)
        w.transient(top)
    else:
        x, y = (w.winfo_screenwidth() - ww) // 2, (w.winfo_screenheight() - hh) // 3
    w.geometry("%dx%d+%d+%d" % (ww, hh, max(0, x), max(0, y)))
    w.deiconify()
    try:
        w.wait_visibility()
        w.grab_set()
        (first or w).focus_set()
    except tk.TclError:
        pass
    w.wait_window()
    return out[0]


_BOXES = {"ok": (("ok", "OK", "primary"),), "okcancel": (("ok", "OK", "primary"), ("cancel", "Cancel", "neutral")),
          "yesno": (("yes", "Yes", "primary"), ("no", "No", "neutral")),
          "yesnocancel": (("yes", "Yes", "primary"), ("no", "No", "neutral"), ("cancel", "Cancel", "neutral")),
          "retrycancel": (("retry", "Try again", "primary"), ("cancel", "Cancel", "neutral")),
          "abortretryignore": (("abort", "Stop", "danger"), ("retry", "Try again", "neutral"), ("ignore", "Ignore", "neutral"))}
_main_thread = threading.main_thread()


def _show(title=None, message=None, _icon=None, _type=None, **options):
    """tkinter.messagebox in the Blackwing look (falls back to Windows' own box when there is no open window)"""
    root = getattr(tk, "_default_root", None)
    try:
        parent = options.get("parent") or root
        kind = str(_type or options.get("type") or "ok")
        if (parent is not None and look_of(parent) is not None and threading.current_thread() is _main_thread
                and parent.winfo_toplevel().winfo_viewable()):
            b = _BOXES[kind]
            return dialog(parent, title, message or "", b, icon=str(_icon or options.get("icon") or "info"),
                          default=options.get("default"), cancel={"yesno": "no", "ok": "ok"}.get(kind, "cancel" if kind != "abortretryignore" else "ignore"),
                          detail=options.get("detail"))
    except Exception as e:  # noqa: BLE001
        _complain(e)
    return _o["show"](title, message, _icon, _type, **options)


# ---------------------------------------------------------------- mission parts (12-22) --------------------------------
# for the porting windows: a hologram picture for a map tile, the steps of one job, one big button.
def holo_plan(w, h, name, colour=HOLO):
    """PNG bytes: a small hologram floor plan (rooms and corridors). The same name always gives the same plan."""
    import random
    w, h = int(w), int(h)
    rnd = random.Random("plan:" + str(name))
    a = [[0.0] * w for _ in range(h)]

    def dot(x, y, v):
        if 0 <= x < w and 0 <= y < h and a[y][x] < v:
            a[y][x] = v

    def box(x0, y0, x1, y1):
        for x in range(x0, x1 + 1):
            dot(x, y0, 1.0)
            dot(x, y1, 1.0)
        for y in range(y0, y1 + 1):
            dot(x0, y, 1.0)
            dot(x1, y, 1.0)
        for y in range(y0 + 1, y1):
            for x in range(x0 + 1, x1):
                dot(x, y, .16 if (x + y) % 4 else .30)

    def way(x0, y0, x1, y1):
        for x in range(min(x0, x1), max(x0, x1) + 1):
            dot(x, y0, .75)
            dot(x, y0 + 3, .75)
        for y in range(min(y0, y1), max(y0, y1) + 1):
            dot(x1, y, .75)
            dot(x1 + 3, y, .75)

    cols = rnd.randint(4, 6)
    cw = (w - 24) // cols
    mids = []
    for i in range(cols):
        for _row in range(rnd.choice((1, 1, 2))):
            rw, rh = rnd.randint(cw * 5 // 10, cw * 9 // 10), rnd.randint(h * 22 // 100, h * 40 // 100)
            x0 = 12 + i * cw + rnd.randint(0, max(0, cw - rw - 2))
            y0 = rnd.randint(8, max(9, h - rh - 10))
            box(x0, y0, x0 + rw, y0 + rh)
            mids.append((x0 + rw // 2, y0 + rh // 2))
    mids.sort()
    for (x0, y0), (x1, y1) in zip(mids, mids[1:]):
        way(x0, y0, x1, y1)
    sx, sy = mids[rnd.randrange(len(mids))]                                 # the start pad
    for dx in range(-3, 4):
        for dy in range(-3, 4):
            if abs(dx) + abs(dy) <= 4:
                dot(sx + dx, sy + dy, 1.6)
    r, g, b = _rgb(colour)
    rows = []
    for y in range(h):
        row = bytearray(w * 4)
        fade = 1.0 if y % 3 else .62                                        # scan lines
        edge = min(1.0, y / 10.0, (h - 1 - y) / 10.0 + .25)
        for x in range(w):
            v = a[y][x]
            if v < 1.0:                                                     # the light around a line
                n = 0.0
                for yy in (y - 1, y + 1):
                    if 0 <= yy < h:
                        n += a[yy][x]
                if x:
                    n += a[y][x - 1]
                if x + 1 < w:
                    n += a[y][x + 1]
                v = max(v, min(.55, n * .16))
            if v <= 0:
                continue
            k = min(1.0, v) * fade * edge
            white = .55 if v > 1.2 else .18 if v >= 1.0 else 0.0
            i = x * 4
            row[i] = int(r + (255 - r) * white)
            row[i + 1] = int(g + (255 - g) * white)
            row[i + 2] = int(b + (255 - b) * white)
            row[i + 3] = int(235 * k)
        rows.append(row)
    return png(w, h, rows)


def map_picture(widget, name, lit=False, size=(236, 86)):
    """the hologram plan of one map as a picture for a Rack tile: gold when the map is in the game, blue when it is not"""
    L = look_of(widget)
    col = GOLD if lit else HOLO
    return L.photo(("plan", str(name), size[0], size[1], col), lambda: holo_plan(size[0], size[1], name, col))


class StepTrack(tk.Canvas):
    """the steps of one job under each other: a light for every step (wait, run, ok, bad) and one short line of what happened.

    steps = [(key, words), ...];  set(key, state, note);  reset();  done() = how many are ok"""
    ROW = 36

    def __init__(self, parent, steps=(), bg=CARD, width=360):
        self.steps = list(steps)
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, width=width, height=max(1, len(self.steps)) * self.ROW + 6)
        self.look, self.state, self._beat_n = look_of(self), {}, 0
        self.bind("<Configure>", lambda e: self._bw_draw())
        self._beat()

    def set_steps(self, steps):
        self.steps, self.state = list(steps), {}
        self.configure(height=max(1, len(self.steps)) * self.ROW + 6)
        self._bw_draw()

    def set(self, key, state, note=""):
        self.state[key] = (state if state in ("wait", "run", "ok", "bad") else "wait", note or "")
        self._bw_draw()

    def reset(self):
        self.state = {}
        self._bw_draw()

    def done(self):
        return sum(1 for s, _n in self.state.values() if s == "ok")

    def _beat(self):
        if not self.winfo_exists():
            return
        if any(s == "run" for s, _n in self.state.values()):
            self._beat_n = (self._beat_n + 1) % 12
            self._bw_draw()
        self.after(110, self._beat)

    def _bw_draw(self):
        L, w, R = self.look, self.winfo_width(), self.ROW
        self.delete("all")
        if w < 40:
            return
        x = 15
        f, fb, fs = L.font(11), L.font(11, semi=True), L.font(9)
        for i, (key, words) in enumerate(self.steps):
            st, note = self.state.get(key, ("wait", ""))
            y = 3 + i * R + R // 2
            if i + 1 < len(self.steps):
                self.create_line(x, y + 9, x, y + R - 9, fill=mix(CARD_LINE, GOOD, .55) if st == "ok" else CARD_LINE, width=2)
            if st == "run":
                k = abs(self._beat_n - 6) / 6.0
                self.create_image(x, y, image=L.ball(24, None, mix(GOLD, CARD, .25 + .6 * k), 1.6))
                self.create_image(x, y, image=L.ball(13, GOLD))
            elif st == "ok":
                self.create_image(x, y, image=L.ball(17, "#0b2c1d", GOOD, 1.4))
                self.create_text(x, y, text="✓", fill=GOOD, font=L.font(9, bold=True))
            elif st == "bad":
                self.create_image(x, y, image=L.ball(17, "#2e0d10", BAD, 1.4))
                self.create_text(x, y - 1, text="✕", fill="#ff8f88", font=L.font(8, bold=True))
            else:
                self.create_image(x, y, image=L.ball(11, None, FAINT, 1.4))
            tx = x + 24
            col = GOLD if st == "run" else "#ffffff" if st == "ok" else "#ff8f88" if st == "bad" else "#9fb6cc"
            if note:
                self.create_text(tx, y - 8, anchor="w", text=fit(words, fb, w - tx - 8), fill=col, font=fb if st != "wait" else f)
                self.create_text(tx, y + 9, anchor="w", text=fit(note, fs, w - tx - 8), fill="#ff8f88" if st == "bad" else DIM, font=fs)
            else:
                self.create_text(tx, y, anchor="w", text=fit(words, fb, w - tx - 8), fill=col, font=fb if st != "wait" else f)


class Hero(tk.Canvas):
    """the one big button of a page: gold when it can be pressed, a second small line under the words.

    set(text=, sub=, on=, kind=): kind is a button kind ("primary", "go", "danger", ...)"""

    def __init__(self, parent, text, sub="", command=None, height=76, bg=BG, kind="primary", on=True):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=height, takefocus=1)
        self.look, self.text, self.sub, self.command, self.kind, self.on, self.hh = look_of(self), text, sub, command, kind, on, height
        self.hot = self.down = False
        self.bind("<Configure>", lambda e: self._bw_draw())
        self.bind("<Enter>", lambda e: self._state(hot=True))
        self.bind("<Leave>", lambda e: self._state(hot=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: (self.focus_set(), self._state(down=True)))
        self.bind("<ButtonRelease-1>", self._release)
        for k in ("<Return>", "<space>"):
            self.bind(k, lambda e: self._go())
        self.bind("<FocusIn>", lambda e: self._bw_draw())
        self.bind("<FocusOut>", lambda e: self._bw_draw())

    def set(self, text=None, sub=None, on=None, kind=None):
        new = (self.text if text is None else text, self.sub if sub is None else sub, self.on if on is None else bool(on), kind or self.kind)
        if new != (self.text, self.sub, self.on, self.kind):
            self.text, self.sub, self.on, self.kind = new
            self._bw_draw()

    def _state(self, hot=None, down=None):
        self.hot = self.hot if hot is None else hot
        self.down = self.down if down is None else down
        self._bw_draw()

    def _release(self, e):
        was = self.down
        self._state(down=False)
        if was and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self._go()

    def _go(self):
        if self.on and self.command:
            self.command()

    def _bw_draw(self):
        L, w, h = self.look, self.winfo_width(), self.hh
        self.delete("all")
        if w < 40:
            return
        i = 3 if not self.on else 2 if self.down else 1 if self.hot else 0
        a, b = KINDS[self.kind][i]
        gold = self.kind == "primary" and self.on
        self.create_image(0, 0, anchor="nw", image=L.box(w, h, 18, a, None if gold else b, b if gold else None, lw=1.6))
        if self.on and self.focus_get() is self:
            self.create_image(0, 0, anchor="nw", image=L.box(w, h, 18, None, "#ffffff" if gold else HOLO, lw=1.0, pad=4))
        fg = KINDS[self.kind][4 if self.on else 5]
        f = L.font(15, semi=True)
        t = spaced(self.text)
        if f.measure(t) > w - 40:
            t = fit(self.text, f, w - 40)
        self.create_text(w // 2, h // 2 - (9 if self.sub else 0), text=t, fill=fg, font=f)
        if self.sub:
            fs = L.font(9)
            self.create_text(w // 2, h // 2 + 16, text=fit(self.sub, fs, w - 40), fill=mix(fg, a or BG, .25) if self.on else fg, font=fs)
        self.configure(cursor="hand2" if self.on else "")
