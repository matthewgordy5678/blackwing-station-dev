"""lookalike_shape_colour.py - "look closer" upgrade for the look-alike picker.

The look-alike (BO7 stock props standing in for BO3 originals) is the only
look Kronos v1.42 can load in game, so how well it picks matters. Two things
in the existing picker (prop_match.py / lookalike.py) under-weight what the
player actually sees:

1. SHAPE. prop_match.describe() draws silhouettes on an 8x8 grid and marks
   only the CENTROID cell of each triangle. That score is triangulation-
   sensitive: the same outer shape built from 2 boxes scores IoU 0.690
   against a reference console, built from 8 sub-boxes (same shape, more
   triangles, different centroid positions) it scores 0.395. The shape term
   can move by ~0.3 for an identical object. This module draws a 32x32
   silhouette with REAL per-triangle coverage (every grid cell whose centre
   falls inside the projected triangle, plus the centroid cell so thin
   features are not lost). Same test: 0.974 (2 boxes) vs 0.972 (8 boxes).
   Stable, and it measures actual projected-area overlap.
2. COLOUR / MATERIAL. In prop_match.score_pair the shape term weighs 0.10
   and colour 0.14, while category weighs 0.26 and aspect 0.16 - so a
   flat server rack with the right size and a name-token match can beat a
   stepped console with the right shape and colour. In lookalike.score()
   the room weights are material 0.13 / colour 0.08, against walls 0.28.
   This module re-weights both, and reads the source colour from the real
   source texture (material.json colour slot / PNG) when one is present,
   instead of guessing from the material kind. If no source texture is
   available it says so and falls back to the old score - it never invents
   a colour.

What this module is NOT: it does not load anything into BO7, does not
touch BO7 / Kronos / game memory / fastfiles, and does not make a look-
alike identical to the BO3 original. Only a supported loader loading the
real BO3 models, materials and textures could do that. This makes the
stand-in pick closer: right shape, right colour, right material.

Usage (offline, stdlib only at import; Pillow optional for texture colour):
  lookalike_shape_colour.py demo [--json]
      Synthetic before/after demo: the flat rack the old picker chose vs
      the stepped console the new picker chooses, plus the triangulation
      stability check.
  lookalike_shape_colour.py describe <mesh.json>
      Describe meshes (same format as prop_match.describe input: list of
      {pos, tris, uv, tex, mat, vflip, alpha}) with 32x32 silhouettes.
  lookalike_shape_colour.py colour <png | material.json> [--bundle-dir DIR]
      Average colour (RGB + Lab) of a source texture, or of every colour
      slot in a bw_model material.json. Reports the source of the colour.
  lookalike_shape_colour.py compare <input.json> [--out report.json]
      input: {"theme": "...", "sources": [descriptor, ...],
              "candidates": [descriptor, ...]}. Descriptors are the
      prop_match.describe() shape: size, lo, hi, category, kind, rgb,
      rgb_from, lab, sil (8x8) and/or sil32 (32x32). Reports old pick vs
      new pick per source, with shape / colour / material deltas.
  lookalike_shape_colour.py rescore <room_parts.json>
      Room parts {walls, material, colour, props, entities, floor, roof}
      rescored under the old and new look-score weights.
  lookalike_shape_colour.py real-data [--data-dir DIR]
      Looks for the real Giant/Harvest catalogues (data/prop_match/
      bo3_catalog_*.json, bo7_catalog_*.json) and reports whether they
      are present. They are NOT in the public repo, so this normally
      reports "not present - demo/synthetic only". It never fakes them.

Exit codes: 0 ok, 1 would-fail / bad input, 2 no source colour found.
"""

import argparse
import collections
import json
import math
import os
import sys

SIL_G = 32          # new silhouette grid (was 8)
OLD_G = 8           # old silhouette grid, kept for before/after comparison

# --- weights ----------------------------------------------------------------
# prop_match.W (old, prop level): cat .26 aspect .16 size .08 sil .10
# colour .14 kind .08 theme .12 name .06
W_OLD = dict(cat=0.26, aspect=0.16, size=0.08, sil=0.10, colour=0.14,
             kind=0.08, theme=0.12, name=0.06)
# New prop weights. Shape and colour are what the player sees, so they
# go from 0.10/0.14 to 0.22/0.22; kind (material) from 0.08 to 0.14.
# Category stays a real term (0.16) but no longer out-weighs shape+colour
# combined; aspect/size are fit terms, not look terms (0.12/0.06); theme
# is a gate (bans already exclude off-theme props, and score_pair still
# multiplies by 0.85 when theme == 0), so it drops to 0.06; name tokens
# are a weak tie-breaker (0.02). Sums to 1.00.
W_NEW = dict(cat=0.16, aspect=0.12, size=0.06, sil=0.22, colour=0.22,
             kind=0.14, theme=0.06, name=0.02)
# lookalike.SCORE_W (old, room level): walls .28 material .13 colour .08
# props .17 entities .10 floor .12 roof .12
SCORE_W_OLD = dict(walls=0.28, material=0.13, colour=0.08, props=0.17,
                   entities=0.10, floor=0.12, roof=0.12)
# New room weights: material 0.13 -> 0.20, colour 0.08 -> 0.16 (the two
# terms that say "does this room look like the BO3 room"); walls 0.28 ->
# 0.24 (still the largest single term, but no longer bigger than
# material+colour combined); entities 0.10 -> 0.08, floor 0.12 -> 0.08,
# roof 0.12 -> 0.07; props unchanged at 0.17. Sums to 1.00.
SCORE_W_NEW = dict(walls=0.24, material=0.20, colour=0.16, props=0.17,
                   entities=0.08, floor=0.08, roof=0.07)

KIND_RGB = {"wood": (118, 88, 58), "metal": (108, 108, 112),
            "stone": (128, 124, 116), "fabric": (150, 130, 100),
            "plant": (150, 138, 80), "organic": (170, 110, 60),
            "glass": (150, 168, 178), "plastic": (140, 140, 140),
            "other": (126, 118, 108)}


# --- colour (Lab, ported from prop_match.py so this module is standalone) ----
def _lin(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lab(rgb):
    r, g, b = (_lin(x) for x in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return (116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z)))


def _lab_inv(lab_v):
    """Lab -> sRGB (for reporting only; clipped to 0..255)."""
    fy = (lab_v[0] + 16) / 116.0
    fx = fy + lab_v[1] / 500.0
    fz = fy - lab_v[2] / 200.0
    def finv(t):
        return t ** 3 if t ** 3 > 0.008856 else (t - 16 / 116) / 7.787
    x, y, z = finv(fx) * 0.95047, finv(fy), finv(fz) * 1.08883
    r = 3.2406 * x - 1.5372 * y - 0.4986 * z
    g = -0.9689 * x + 1.8758 * y + 0.0415 * z
    b = 0.0557 * x - 0.2040 * y + 1.0570 * z
    out = []
    for c in (r, g, b):
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        out.append(int(round(255 * min(1, max(0, c)))))
    return out


def colour_distance(lab_a, lab_b):
    """CIE76 dE between two Lab colours (same metric prop_match uses)."""
    if not lab_a or not lab_b:
        return None
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(lab_a, lab_b)))


def colour_score(dE, rgb_from):
    """Colour term, 0..1, from a dE. Mirrors prop_match.score_pair:
    exp(-dE/30); a colour guessed from the material kind is damped
    (0.25 + 0.5*col) because it is a guess, not a measurement; no colour
    at all falls back to 0.4. Returns (score, confidence) where
    confidence is 'texture' | 'kind' | 'none'."""
    if dE is None:
        return 0.4, "none"
    col = math.exp(-dE / 30.0)
    if rgb_from == "kind":
        return 0.25 + 0.5 * col, "kind"
    return col, "texture"


# --- silhouettes --------------------------------------------------------------
def _area(p, q, r):
    ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
    vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    return 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz), (nx, ny, nz)


def _tri_uv(m, i, t):
    if "tuv" in m:
        a, b, c = m["tuv"][i]
        uv = m["uv"]
    else:
        a, b, c = t
        uv = m["uv"]
    try:
        return ((uv[a][0] + uv[b][0] + uv[c][0]) / 3,
                (uv[a][1] + uv[b][1] + uv[c][1]) / 3)
    except IndexError:
        return (0.5, 0.5)


def _inside(px, py, ax, ay, bx, by, cx, cy):
    """Cell centre (px,py) inside triangle (a,b,c)? Barycentric, edges in."""
    d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(d) < 1e-12:
        return False
    a = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / d
    b = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / d
    return a >= -1e-9 and b >= -1e-9 and (1 - a - b) >= -1e-9


def _raster_triangle(sil, view, p2, lo2, size2, G):
    """Mark every GxG cell whose centre falls inside the projected
    triangle p2 (list of 3 (u,v) points). lo2/size2 are the view bounds."""
    (ax, ay), (bx, by), (cx, cy) = p2
    xs = (ax, bx, cx)
    ys = (ay, by, cy)
    x0 = max(0, int((min(xs) - lo2[0]) / size2[0] * G))
    x1 = min(G - 1, int((max(xs) - lo2[0]) / size2[0] * G))
    y0 = max(0, int((min(ys) - lo2[1]) / size2[1] * G))
    y1 = min(G - 1, int((max(ys) - lo2[1]) / size2[1] * G))
    for gy in range(y0, y1 + 1):
        cy2 = lo2[1] + (gy + 0.5) / G * size2[1]
        for gx in range(x0, x1 + 1):
            cx2 = lo2[0] + (gx + 0.5) / G * size2[0]
            if _inside(cx2, cy2, ax, ay, bx, by, cx, cy):
                sil[view][gy * G + gx] = 1


def silhouettes(meshes, G=SIL_G):
    """32x32 (default) silhouettes {top, front, side} as bit lists, from
    real per-triangle coverage. Views: top = (x,y), front = (y,z),
    side = (x,z). The centroid cell of every triangle is also marked,
    so a thin feature (a pole, a wire) is not lost when no cell centre
    falls inside it."""
    lo = [1e30] * 3
    hi = [-1e30] * 3
    for m in meshes:
        pts = m["pos"] if "tuv" not in m else [m["pos"][i] for t in m["tris"] for i in t]
        for p in pts:
            for k in range(3):
                lo[k] = min(lo[k], p[k])
                hi[k] = max(hi[k], p[k])
    if lo[0] > hi[0]:
        return None
    size = [max(hi[k] - lo[k], 0.5) for k in range(3)]
    sil = {"top": [0] * G * G, "front": [0] * G * G, "side": [0] * G * G}
    views = {"top": (0, 1), "front": (1, 2), "side": (0, 2)}
    for m in meshes:
        step = max(1, len(m["tris"]) // 6000)
        for i in range(0, len(m["tris"]), step):
            t = m["tris"][i]
            try:
                p, q, r = (m["pos"][j] for j in t)
            except IndexError:
                continue
            for name, (a, b) in views.items():
                _raster_triangle(sil, name, [(p[a], p[b]), (q[a], q[b]), (r[a], r[b])],
                                 (lo[a], lo[b]), (size[a], size[b]), G)
            c = [(p[k] + q[k] + r[k]) / 3 for k in range(3)]
            g = [min(G - 1, int((c[k] - lo[k]) / size[k] * G)) for k in range(3)]
            sil["top"][g[1] * G + g[0]] = 1
            sil["front"][g[2] * G + g[1]] = 1
            sil["side"][g[2] * G + g[0]] = 1
    return sil


def _downsample(sil32, G=SIL_G, g=OLD_G):
    """OR-downsample a GxG silhouette to gxg, for the old 8x8 field."""
    f = G // g
    out = {"top": [0] * g * g, "front": [0] * g * g, "side": [0] * g * g}
    for name in out:
        for gy in range(g):
            for gx in range(g):
                out[name][gy * g + gx] = 1 if any(
                    sil32[name][(gy * f + dy) * G + gx * f + dx]
                    for dy in range(f) for dx in range(f)) else 0
    return out


def _sil_strings(sil):
    return {k: "".join(map(str, v)) for k, v in sil.items()}


def _texture(path):
    """Pillow image (RGBA, <=128px) or None. Same cache behaviour as
    prop_match._texture, minus the GrayWolf-noise guard (not needed here:
    a source texture is read, not a BO7 export)."""
    try:
        from PIL import Image
        im = Image.open(path)
        im.load()
        im = im.convert("RGBA")
        if max(im.size) > 128:
            im = im.resize((min(128, im.size[0]), min(128, im.size[1])), Image.NEAREST)
        return im
    except Exception:
        return None


def describe32(meshes, name_hint=""):
    """prop_match.describe() with 32x32 silhouettes. Returns the same
    dict shape (size, lo, hi, rgb, rgb_from, lab, kind, mats, sil, area,
    tris) plus sil32 (32x32 strings) and silhouette_grid=32. Colour is
    area-weighted texture sampling at triangle UVs, exactly as describe();
    when most of the surface has no readable colour map it falls back to
    the material-kind colour and rgb_from='kind' (never invented)."""
    lo = [1e30] * 3
    hi = [-1e30] * 3
    for m in meshes:
        pts = m["pos"] if "tuv" not in m else [m["pos"][i] for t in m["tris"] for i in t]
        for p in pts:
            for k in range(3):
                lo[k] = min(lo[k], p[k])
                hi[k] = max(hi[k], p[k])
    if lo[0] > hi[0]:
        return None
    size = [max(hi[k] - lo[k], 0.5) for k in range(3)]
    sil32 = silhouettes(meshes, SIL_G)
    sil8 = _downsample(sil32)
    col = [0.0, 0.0, 0.0]
    wsum = 0.0
    mat_area = collections.Counter()
    tot = 0.0
    for m in meshes:
        im = _texture(m["tex"]) if m.get("tex") else None
        step = max(1, len(m["tris"]) // 6000)
        for i in range(0, len(m["tris"]), step):
            t = m["tris"][i]
            try:
                p, q, r = (m["pos"][j] for j in t)
            except IndexError:
                continue
            ar, _nrm = _area(p, q, r)
            ar *= step
            mat_area[m.get("mat", "")] += ar
            tot += ar
            if im is not None and ar > 0 and m.get("uv"):
                u, vv = _tri_uv(m, i, t)
                u %= 1.0
                vv %= 1.0
                if m.get("vflip"):
                    vv = 1.0 - vv
                px = im.getpixel((min(im.size[0] - 1, int(u * im.size[0])),
                                  min(im.size[1] - 1, int(vv * im.size[1]))))
                if m.get("alpha") != "opaque" and px[3] < 128:
                    continue
                for k in range(3):
                    col[k] += _lin(px[k]) * ar
                wsum += ar
    rgb = None
    if wsum > 0:
        inv = lambda x: 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
        rgb = [int(round(255 * min(1, max(0, inv(col[k] / wsum))))) for k in range(3)]
    mats = [n for n, _ in mat_area.most_common()]
    kind = _material_kind(" ".join(mats) + " " + name_hint)
    rgb_from = "texture"
    if rgb is None or wsum < 0.25 * max(tot, 1e-6):
        rgb, rgb_from = list(KIND_RGB[kind]), "kind"
    return dict(size=[round(s, 2) for s in size],
                lo=[round(x, 2) for x in lo], hi=[round(x, 2) for x in hi],
                rgb=rgb, rgb_from=rgb_from,
                lab=[round(x, 1) for x in lab(rgb)], kind=kind, mats=mats[:6],
                sil=_sil_strings(sil8), sil32=_sil_strings(sil32),
                silhouette_grid=SIL_G, area=round(tot, 1),
                tris=sum(len(m["tris"]) for m in meshes))


_KIND_RULES = [
    ("plant", r"hay|straw|grass|leaf|leaves|foliage|corn|stem|plant|bush|vine|ivy|moss|flower|wheat"),
    ("fabric", r"fabric|cloth|burlap|canvas|leather|rope|sack|tarp|curtain|(?<![a-z])rug|carpet|blanket|wool|linen"),
    ("organic", r"pumpkin|food|meat|bread|fruit|turkey|pie|fish|apple|vegetable|squash|gourd"),
    ("wood", r"wood|plank|timber|bark|log|oak|pine|teak|cedar|lumber|beam|board|crate|barrel|wicker|basket|lath"),
    ("stone", r"stone|rock|brick|concrete|cement|marble|granite|cobble|masonry|plaster|stucco|mud|dirt|clay|ceramic|terracotta"),
    ("metal", r"metal|steel|iron|rust|tin_|alum|copper|brass|chrome|corrugated|sheet|drum|tank|pipe"),
    ("glass", r"glass|window|bottle"), ("plastic", r"plastic|rubber|vinyl|poly")]
_KIND_RULES = [(k, __import__("re").compile(r)) for k, r in _KIND_RULES]


def describe_old8(meshes):
    """The OLD silhouette method, ported from prop_match.describe():
    8x8 grid, only the CENTROID cell of each triangle marked. Used
    only for before/after comparison - it is triangulation-sensitive
    (see triangulation_demo), which is exactly the flaw this upgrade
    fixes. Returns {sil: {top,front,side: strings}, filled: {...}}."""
    lo = [1e30] * 3
    hi = [-1e30] * 3
    for m in meshes:
        pts = m["pos"] if "tuv" not in m else [m["pos"][i] for t in m["tris"] for i in t]
        for p in pts:
            for k in range(3):
                lo[k] = min(lo[k], p[k])
                hi[k] = max(hi[k], p[k])
    if lo[0] > hi[0]:
        return None
    size = [max(hi[k] - lo[k], 0.5) for k in range(3)]
    G = OLD_G
    sil = {"top": [0] * G * G, "front": [0] * G * G, "side": [0] * G * G}
    for m in meshes:
        step = max(1, len(m["tris"]) // 6000)
        for i in range(0, len(m["tris"]), step):
            t = m["tris"][i]
            try:
                p, q, r = (m["pos"][j] for j in t)
            except IndexError:
                continue
            c = [(p[k] + q[k] + r[k]) / 3 for k in range(3)]
            g = [min(G - 1, int((c[k] - lo[k]) / size[k] * G)) for k in range(3)]
            sil["top"][g[1] * G + g[0]] = 1
            sil["front"][g[2] * G + g[1]] = 1
            sil["side"][g[2] * G + g[0]] = 1
    return dict(sil=_sil_strings(sil),
                filled={k: sum(v) for k, v in sil.items()})


def _material_kind(text):
    t = text.lower()
    hits = [k for k, rx in _KIND_RULES if rx.search(t)]
    return hits[0] if hits else "other"


# --- silhouette scoring (any grid size) --------------------------------------
def _sil_grid(sil_dict, swap):
    """Parse a sil dict {top,front,side: '0101...'} into grids. Grid size
    is read from the string length (8 -> 8x8, 32 -> 32x32). Yaw 90 swaps
    x<->y, so top transposes and front/side trade places (as in
    prop_match._sil)."""
    if not sil_dict:
        return None
    g = {}
    for k in ("top", "front", "side"):
        s = sil_dict.get(k)
        if s is None:
            return None
        n = int(len(s) ** 0.5)
        g[k] = [list(map(int, s[i * n:(i + 1) * n])) for i in range(n)]
    n = len(g["top"])
    if swap:
        top = [[g["top"][x][y] for x in range(n)] for y in range(n)]
        return [top, g["side"], g["front"]]
    return [g["top"], g["front"], g["side"]]


def sil_score(a, b, swap=False):
    """IoU per view, mean of top/front/side. a/b are sil dicts; the grid
    is whatever size the strings are (8 or 32). Returns 0.5 when either
    side has no silhouette (same fallback as prop_match.sil_score)."""
    A, B = _sil_grid(a, False), _sil_grid(b, swap)
    if not A or not B:
        return 0.5
    out = []
    for p, q in zip(A, B):
        flat_p = [c for row in p for c in row]
        flat_q = [c for row in q for c in row]
        i = sum(1 for x, y in zip(flat_p, flat_q) if x and y)
        u = sum(1 for x, y in zip(flat_p, flat_q) if x or y)
        out.append(i / u if u else 1.0)
    return sum(out) / len(out)


def sil_source(d):
    """Which silhouette a descriptor carries: '32' (new), '8' (legacy),
    or None."""
    if d.get("sil32"):
        return "32"
    if d.get("sil"):
        return "8"
    return None


def _sil_for(d, grid):
    if grid == "32" and d.get("sil32"):
        return d["sil32"]
    return d.get("sil")


# --- colour from a real source texture / material.json ------------------------
def average_colour_from_png(path):
    """Average sRGB colour of a PNG, area-averaged in linear light.
    Returns dict(rgb, lab, source='texture', png=path) or None when the
    file cannot be read (missing Pillow, missing file, bad PNG)."""
    im = _texture(path)
    if im is None:
        return None
    w, h = im.size
    r = g = b = n = 0
    for y in range(h):
        for x in range(w):
            px = im.getpixel((x, y))
            if len(px) > 3 and px[3] < 128:
                continue
            r += _lin(px[0]); g += _lin(px[1]); b += _lin(px[2]); n += 1
    if not n:
        return None
    inv = lambda v: 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
    rgb = [int(round(255 * min(1, max(0, inv(c / n))))) for c in (r, g, b)]
    return dict(rgb=rgb, lab=[round(v, 1) for v in lab(rgb)],
                source="texture", png=path)


def colour_from_material_json(material_json, bundle_dir=None):
    """Average colour per material row of a bw_model material.json
    (model_convert.py format: rows with textures.colour.png, plus
    source.colour_map). bundle_dir is the bw_models/<model> dir, so
    relative texture paths resolve. Returns {material_name: {...}} with
    source 'texture' when the PNG was read, 'missing' when the PNG is
    named but not found, 'none' when the row has no colour slot at all.
    Never invents a colour: a row with no readable colour has rgb None."""
    if isinstance(material_json, str):
        with open(material_json, encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = material_json
    rows = data if isinstance(data, list) else data.get("materials", data.get("rows", []))
    out = {}
    for row in rows:
        name = row.get("name", "?")
        tex = (row.get("textures") or {}).get("colour") or {}
        png = tex.get("png") or tex.get("path")
        if not png:
            out[name] = dict(rgb=None, lab=None, source="none", png=None,
                             note="no colour slot in material.json")
            continue
        path = png if os.path.isabs(png) else os.path.join(bundle_dir or "", png)
        got = average_colour_from_png(path) if os.path.isfile(path) else None
        if got is None:
            # the PNG may sit in the bundle's textures/ dir even when the
            # recorded path is relative to the model dir
            alt = os.path.join(bundle_dir or "", "textures", os.path.basename(png))
            got = average_colour_from_png(alt) if os.path.isfile(alt) else None
            path = alt if got else path
        out[name] = dict(rgb=got["rgb"] if got else None,
                         lab=got["lab"] if got else None,
                         source="texture" if got else "missing", png=path,
                         note=None if got else "colour PNG named but not found")
    return out


# --- prop scoring (faithful ports of prop_match.score_pair / score1) ----------
# RELATED categories and theme rules are the ones that matter for the
# comparison; the full tables live in prop_match.py. Only the categories
# used by the demo / tests are listed here - score functions take them
# as arguments so the module never silently substitutes its own table
# for the repo's.
RELATED = {
    "barrel": {"bucket", "tank", "vase"}, "bucket": {"barrel", "basket", "vase"},
    "crate": {"woodpile", "shelf", "container", "basket"},
    "table": {"bench", "shelf", "crate"}, "shelf": {"table", "crate", "fence"},
    "machine": {"shelf", "crate", "electronics"},
    "electronics": {"machine", "shelf"},
}


def _fit(d3, d7, swap, smin=0.5, smax=2.0):
    """prop_match.fit(): best scale + aspect/size terms. Ported verbatim."""
    s3 = d3["size"]
    s7 = list(d7["size"])
    if swap:
        s7 = [s7[1], s7[0], s7[2]]
    r = [math.log(max(s3[k], 1) / max(s7[k], 1)) for k in range(3)]
    wts = [max(s3[k], 4) for k in range(3)]
    ls = sum(r[k] * wts[k] for k in range(3)) / sum(wts)
    s = max(smin, min(smax, math.exp(ls)))
    res = sum(abs(r[k] - math.log(s)) * wts[k] for k in range(3)) / sum(wts)
    return s, math.exp(-2.0 * res), math.exp(-1.2 * abs(math.log(s))), res


def _theme_score(prop_themes, theme, rules):
    """prop_match.theme_score(): None when a banned theme is present."""
    s, banned = 0.5, False
    for t in prop_themes:
        w = rules.get(t, 0.0)
        if w is None:
            banned = True
        else:
            s += 0.5 * w
    return None if banned else max(0.0, min(1.0, s))


def _score_parts(d3, tok3, p, theme, weights, sil_grid, theme_rules):
    """Shared core of score_pair / score1 under a given weight set and
    silhouette grid. Returns None when the theme bans the prop."""
    th = _theme_score(p.get("themes", []), theme, theme_rules)
    if th is None:
        return None
    cat3, cat7 = d3.get("category"), p.get("category")
    cat = 1.0 if cat7 == cat3 else 0.6 if cat7 in RELATED.get(cat3, ()) or cat3 in RELATED.get(cat7, ()) else 0.0
    best = None
    for swap in (False, True):
        s, asp, sz, _res = _fit(d3, p, swap)
        sil = sil_score(_sil_for(d3, sil_grid), _sil_for(p, sil_grid), swap)
        if best is None or asp + sil > best[1] + best[3]:
            best = (s, asp, sz, sil, swap)
    s, asp, sz, sil, swap = best
    if d3.get("lab") and p.get("lab"):
        de = colour_distance(d3["lab"], p["lab"])
        col, col_conf = colour_score(de, p.get("rgb_from"))
    else:
        de, col, col_conf = None, 0.4, "none"
    kind = 1.0 if p.get("kind") == d3.get("kind") else 0.5 if "other" in (p.get("kind"), d3.get("kind")) else 0.0
    nm = 1.0 if tok3 & _tokens(p.get("name", "")) else 0.0
    parts = dict(cat=cat, aspect=asp, size=sz, sil=sil, colour=col,
                 kind=kind, theme=th, name=nm)
    total = sum(weights[k] * v for k, v in parts.items())
    if asp < 0.35:
        total *= 0.75 + 0.7 * asp
    if th == 0.0:
        total *= 0.85
    return dict(bo7_model=p["name"], score=round(total, 4), scale=round(s, 3),
                yaw=90 if swap else 0,
                parts={k: round(v, 3) for k, v in parts.items()},
                dE=None if de is None else round(de, 1),
                colour_source=col_conf, silhouette_grid=sil_grid,
                silhouette_source=sil_source(d3) or "none")


def score_pair_old(d3, tok3, p, theme, theme_rules=None):
    """prop_match.score_pair, old weights (W_OLD) + 8x8 silhouettes."""
    return _score_parts(d3, tok3, p, theme, W_OLD, "8", theme_rules or {})


def score_pair_new(d3, tok3, p, theme, theme_rules=None):
    """Same pick, new weights (W_NEW) + 32x32 silhouettes when both sides
    carry them, else the 8x8 field (silhouette_grid in the result says
    which was used)."""
    grid = "32" if d3.get("sil32") and p.get("sil32") else "8"
    return _score_parts(d3, tok3, p, theme, W_NEW, grid, theme_rules or {})


def score1_old(d3, tok3, p, theme, theme_rules=None):
    """lookalike.score1, old weights, scale fixed at 1."""
    r = _score_parts(d3, tok3, p, theme, W_OLD, "8", theme_rules or {})
    if r is None:
        return None
    return dict(bo7_model=r["bo7_model"], score=r["score"], yaw=r["yaw"],
                aspect=r["parts"]["aspect"], parts=r["parts"], dE=r["dE"],
                colour_source=r["colour_source"], silhouette_grid="8")


def score1_new(d3, tok3, p, theme, theme_rules=None):
    """lookalike.score1, new weights + 32x32 silhouettes when available."""
    grid = "32" if d3.get("sil32") and p.get("sil32") else "8"
    r = _score_parts(d3, tok3, p, theme, W_NEW, grid, theme_rules or {})
    if r is None:
        return None
    return dict(bo7_model=r["bo7_model"], score=r["score"], yaw=r["yaw"],
                aspect=r["parts"]["aspect"], parts=r["parts"], dE=r["dE"],
                colour_source=r["colour_source"], silhouette_grid=grid)


def _tokens(name):
    stop = {"zm", "outbreak", "autumn", "harvest", "p7", "sat", "t10", "jup",
            "s4", "me", "uk", "ee", "as", "un", "lm", "mx", "decor", "prop",
            "props", "tm", "cp", "iw8", "iw9"}
    import re as _re
    return {t for t in _re.split(r"[_/#\d]+", name.lower())
            if t and t not in stop and len(t) > 1}


def compare_picks(source, candidates, theme, theme_rules=None, scale1=False):
    """Old pick vs new pick for one BO3 source descriptor.
    Returns {source, old, new, changed, deltas, why} where old/new are
    the winning score dicts (or None) and deltas are new-minus-old for
    shape (sil), colour and material (kind). 'why' names, in plain words,
    which term flipped the pick (or why it did not flip)."""
    tok = _tokens(source.get("name", ""))
    fn_old = score1_old if scale1 else score_pair_old
    fn_new = score1_new if scale1 else score_pair_new
    scored = []
    for p in candidates:
        o = fn_old(source, tok, p, theme, theme_rules)
        n = fn_new(source, tok, p, theme, theme_rules)
        if o is None or n is None:
            continue
        scored.append((p["name"], o, n))
    if not scored:
        return dict(source=source.get("name"), old=None, new=None,
                    changed=False, deltas=None,
                    why="no candidate passed the theme gate")
    old = max(scored, key=lambda t: t[1]["score"])
    new = max(scored, key=lambda t: t[2]["score"])
    deltas = dict(shape=round(new[2]["parts"]["sil"] - old[1]["parts"]["sil"], 3),
                  colour=round(new[2]["parts"]["colour"] - old[1]["parts"]["colour"], 3),
                  material=round(new[2]["parts"]["kind"] - old[1]["parts"]["kind"], 3),
                  score=round(new[2]["score"] - old[1]["score"], 3))
    why = []
    if old[0] != new[0]:
        why.append("pick changed: %s (old %.3f) -> %s (new %.3f)"
                   % (old[0], old[1]["score"], new[0], new[2]["score"]))
        if deltas["shape"] > 0:
            why.append("new pick is closer in shape (sil %.3f vs %.3f)"
                       % (new[2]["parts"]["sil"], old[1]["parts"]["sil"]))
        if deltas["colour"] > 0:
            why.append("new pick is closer in colour (dE %s vs %s)"
                       % (new[2].get("dE"), old[1].get("dE")))
        if deltas["material"] > 0:
            why.append("new pick matches the material kind, the old one did not")
        if not why[1:]:
            why.append("new pick wins on the re-weighted total, not on one term")
    else:
        why.append("pick unchanged (%s): old %.3f -> new %.3f"
                   % (old[0], old[1]["score"], new[2]["score"]))
    return dict(source=source.get("name"), old=old[1], new=new[2],
                changed=old[0] != new[0], deltas=deltas, why="; ".join(why))


def rescore_room(parts):
    """A room's look-score parts under the old and new room weights.
    parts: {walls, material, colour, props, entities, floor, roof} each
    0..1. Returns {old, new, delta, parts_old, parts_new} with the
    per-term contributions, so Claude can see which term moved the room."""
    def _w(weights):
        tw = sum(weights[k] for k in parts if k in weights)
        sc = sum(weights[k] * v for k, v in parts.items() if k in weights) / tw if tw else 0.0
        return round(100 * sc, 1), {k: round(100 * weights[k] * v / tw, 1)
                                    for k, v in parts.items() if k in weights}
    old, po = _w(SCORE_W_OLD)
    new, pn = _w(SCORE_W_NEW)
    return dict(old=old, new=new, delta=round(new - old, 1),
                parts_old=po, parts_new=pn,
                weights_old=SCORE_W_OLD, weights_new=SCORE_W_NEW)


# --- demo data ----------------------------------------------------------------
def _sil32_str(front_filled, top_filled=1.0, side_filled=1.0):
    """Hand-built 32x32 silhouettes for the demo: each view is a filled
    rectangle covering the given fraction of the view (front: bottom
    fraction filled, i.e. a low wide shape vs a tall one is NOT what this
    models - see _stepped_sil below). Only used to build the demo
    descriptors; real descriptors come from describe32()."""
    def view(frac):
        rows = []
        for y in range(SIL_G):
            rows.append("1" * SIL_G if y < int(SIL_G * frac) else "0" * SIL_G)
        return "".join(rows)
    return {"top": view(top_filled), "front": view(front_filled),
            "side": view(side_filled)}


def _stepped_sil():
    """Stepped console silhouette: front/side are full width for the
    bottom 50% (the base) and a centred narrow column for the top 50%
    (the screen); top is a full rectangle (the base covers the footprint).
    The flat rack below is a full rectangle in every view."""
    def stepped():
        rows = []
        for y in range(SIL_G):
            if y < SIL_G // 2:
                rows.append("1" * SIL_G)
            else:
                rows.append("0" * (SIL_G // 4) + "1" * (SIL_G // 2) + "0" * (SIL_G // 4))
        return "".join(rows)
    full = "1" * (SIL_G * SIL_G)
    return {"top": full, "front": stepped(), "side": stepped()}


def _full_sil():
    full = "1" * (SIL_G * SIL_G)
    return {"top": full, "front": full, "side": full}


def _down32_to_8(sil32):
    return _sil_strings(_downsample(
        {k: [int(c) for c in v] for k, v in sil32.items()}))


def make_demo():
    """Synthetic before/after case, computed from the real scoring code
    (not hand-written scores). Source: a BO3 metal console, stepped
    shape, grey-blue metal (Lab from RGB (92, 98, 108)).
    Candidate A, the flat server rack the OLD picker chooses: same
    category/kind, perfect size/aspect fit and a name-token match, but a
    flat solid shape and a far-off colour (warm brown-grey, dE ~25).
    Candidate B, the stepped console the NEW picker chooses: same shape
    as the source, close colour (dE ~6), but squat proportions (worse
    aspect/size fit) and no name-token match. Old weights reward A's
    fit + name; new weights reward B's shape + colour."""
    src_lab = [round(v, 1) for v in lab((92, 98, 108))]
    stepped = _stepped_sil()
    full = _full_sil()
    source = dict(name="p7_console_metal_01", size=[48, 24, 60],
                  lo=[0, 0, 0], hi=[48, 24, 60], category="electronics",
                  kind="metal", rgb=[92, 98, 108], rgb_from="texture",
                  lab=src_lab, sil=_down32_to_8(stepped), sil32=stepped,
                  themes=["scifi"])
    rack_lab = [round(v, 1) for v in lab((150, 120, 85))]
    rack = dict(name="sat_electronics_server_console_resort_01",
                size=[48, 24, 58], lo=[0, 0, 0], hi=[48, 24, 58],
                category="electronics", kind="metal",
                rgb=[150, 120, 85], rgb_from="texture", lab=rack_lab,
                sil=_down32_to_8(full), sil32=full, themes=["scifi"])
    cons_lab = [round(v, 1) for v in lab((96, 102, 112))]
    cons = dict(name="electrical_distribution_box_02",
                size=[30, 28, 40], lo=[0, 0, 0], hi=[30, 28, 40],
                category="electronics", kind="metal",
                rgb=[96, 102, 112], rgb_from="texture", lab=cons_lab,
                sil=_down32_to_8(stepped), sil32=stepped, themes=["scifi"])
    return dict(theme="mustafar", theme_rules={"scifi": 1.0, "farm": -0.5},
                source=source, candidates=[rack, cons])


def triangulation_demo():
    """Same outer shape, built from 2 boxes vs 8 sub-boxes: the old 8x8
    centroid IoU moves 0.690 -> 0.395, the new 32x32 coverage IoU stays
    0.974 -> 0.972. Meshes are built here (boxes only) so the check runs
    anywhere, with no game assets."""
    def boxes(spec):
        pos, tris = [], []
        for lo, hi in spec:
            x0, y0, z0 = lo
            x1, y1, z1 = hi
            v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                 (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
            f = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 4, 5),
                 (0, 5, 1), (2, 6, 7), (2, 7, 3), (0, 3, 7), (0, 7, 4),
                 (1, 5, 6), (1, 6, 2)]
            off = len(pos)
            pos += v
            tris += [(a + off, b + off, c + off) for a, b, c in f]
        return [{"pos": pos, "tris": tris, "uv": [(0, 0)] * len(pos),
                 "tex": None, "mat": "metal", "vflip": False, "alpha": "opaque"}]
    two = boxes([((0, 0, 0), (48, 24, 30)), ((12, 6, 30), (36, 18, 60))])
    eight = boxes([((0, 0, 0), (24, 12, 30)), ((24, 0, 0), (48, 12, 30)),
                   ((0, 12, 0), (24, 24, 30)), ((24, 12, 0), (48, 24, 30)),
                   ((12, 6, 30), (24, 12, 60)), ((24, 6, 30), (36, 12, 60)),
                   ((12, 12, 30), (24, 18, 60)), ((24, 12, 30), (36, 18, 60))])
    ref = boxes([((0, 0, 0), (44, 22, 28)), ((11, 5, 28), (33, 17, 58))])
    d2, d8, dr = describe32(two), describe32(eight), describe32(ref)
    o2, o8 = describe_old8(two), describe_old8(eight)
    orr = describe_old8(ref)
    return dict(old_2box=round(sil_score(o2["sil"], orr["sil"]), 3),
                old_8box=round(sil_score(o8["sil"], orr["sil"]), 3),
                new_2box=round(sil_score(d2["sil32"], dr["sil32"]), 3),
                new_8box=round(sil_score(d8["sil32"], dr["sil32"]), 3),
                note="same outer shape; only the triangle count changed")


# --- report / real data -------------------------------------------------------
def report_compare(data, scale1=False):
    """Run compare_picks over data {theme, theme_rules, sources, candidates}
    (or a single source). Returns the full report dict."""
    theme = data.get("theme", "mustafar")
    rules = data.get("theme_rules", {})
    sources = data.get("sources") or ([data["source"]] if "source" in data else [])
    cands = data.get("candidates", [])
    rows = [compare_picks(s, cands, theme, rules, scale1) for s in sources]
    return dict(theme=theme, weights_old=W_OLD, weights_new=W_NEW,
                score_weights_old=SCORE_W_OLD, score_weights_new=SCORE_W_NEW,
                rows=rows,
                changed=sum(1 for r in rows if r["changed"]),
                total=len(rows))


def real_data_check(data_dir=None):
    """Are the real Giant/Harvest catalogues present? They live in
    data/prop_match/ on the owner's PC (bo3_catalog_*.json,
    bo7_catalog_*.json) and are NOT in the public repo. This reports
    what it finds and never fakes a catalogue."""
    roots = []
    if data_dir:
        roots.append(data_dir)
    roots += [os.path.join(os.getcwd(), "data", "prop_match"),
              os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "data", "prop_match")]
    found = {}
    for root in roots:
        if not os.path.isdir(root):
            continue
        for f in sorted(os.listdir(root)):
            if f.startswith(("bo3_catalog_", "bo7_catalog_")) and f.endswith(".json"):
                found[f] = os.path.join(root, f)
    return dict(present=bool(found), files=found,
                note=("real catalogues found" if found else
                      "real Giant/Harvest catalogues are NOT in the public "
                      "repo (they live in data/prop_match/ on the owner's "
                      "PC) - use demo / synthetic data, or pass --data-dir"))


# --- CLI ----------------------------------------------------------------------
def _fail(msg):
    print("ERROR: " + msg, file=sys.stderr)
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lookalike_shape_colour.py",
                                 description="Look-alike shape + colour upgrade (offline).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("demo", help="synthetic before/after demo")
    p.add_argument("--json", action="store_true")
    p.add_argument("--scale1", action="store_true",
                   help="score at scale 1 (lookalike.score1) instead of free scale")
    p = sub.add_parser("describe", help="describe meshes with 32x32 silhouettes")
    p.add_argument("mesh_json")
    p.add_argument("--name-hint", default="")
    p = sub.add_parser("colour", help="average colour of a PNG or material.json")
    p.add_argument("path")
    p.add_argument("--bundle-dir", default=None)
    p = sub.add_parser("compare", help="old pick vs new pick from an input JSON")
    p.add_argument("input_json")
    p.add_argument("--out", default=None)
    p.add_argument("--scale1", action="store_true")
    p = sub.add_parser("rescore", help="rescore room parts under old/new weights")
    p.add_argument("room_parts_json")
    p = sub.add_parser("real-data", help="check for the real catalogues")
    p.add_argument("--data-dir", default=None)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 2

    if a.cmd == "demo":
        demo = make_demo()
        rep = compare_picks(demo["source"], demo["candidates"], demo["theme"],
                            demo["theme_rules"], a.scale1)
        tri = triangulation_demo()
        out = dict(demo=rep, triangulation=tri,
                   weights_old=W_OLD, weights_new=W_NEW)
        if a.json:
            print(json.dumps(out, indent=1))
        else:
            print("LOOK CLOSER - demo (synthetic, computed from the real scoring code)")
            print("  source: %s (%s, %s)" % (demo["source"]["name"],
                                              demo["source"]["category"],
                                              demo["source"]["kind"]))
            print("  old pick: %s  score %.3f  (sil %.3f, colour %.3f, kind %.3f)"
                  % (rep["old"]["bo7_model"], rep["old"]["score"],
                     rep["old"]["parts"]["sil"], rep["old"]["parts"]["colour"],
                     rep["old"]["parts"]["kind"]))
            print("  new pick: %s  score %.3f  (sil %.3f, colour %.3f, kind %.3f)"
                  % (rep["new"]["bo7_model"], rep["new"]["score"],
                     rep["new"]["parts"]["sil"], rep["new"]["parts"]["colour"],
                     rep["new"]["parts"]["kind"]))
            print("  %s" % rep["why"])
            print("  triangulation: old 8x8 centroid IoU %.3f -> %.3f (same shape, more "
                  "triangles); new 32x32 coverage IoU %.3f -> %.3f"
                  % (tri["old_2box"], tri["old_8box"], tri["new_2box"], tri["new_8box"]))
        return 0

    if a.cmd == "describe":
        try:
            with open(a.mesh_json, encoding="utf-8") as f:
                meshes = json.load(f)
        except (OSError, ValueError) as e:
            return _fail("cannot read %s: %s" % (a.mesh_json, e))
        if isinstance(meshes, dict):
            meshes = meshes.get("meshes", [meshes])
        d = describe32(meshes, a.name_hint)
        if d is None:
            return _fail("no geometry in %s" % a.mesh_json)
        print(json.dumps(d, indent=1))
        return 0

    if a.cmd == "colour":
        if a.path.endswith(".json"):
            try:
                got = colour_from_material_json(a.path, a.bundle_dir)
            except (OSError, ValueError) as e:
                return _fail("cannot read %s: %s" % (a.path, e))
            print(json.dumps(got, indent=1))
            return 0 if any(v.get("rgb") for v in got.values()) else 2
        got = average_colour_from_png(a.path)
        if got is None:
            return _fail("cannot read a colour from %s (missing file or no Pillow)" % a.path)
        print(json.dumps(got, indent=1))
        return 0

    if a.cmd == "compare":
        try:
            with open(a.input_json, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            return _fail("cannot read %s: %s" % (a.input_json, e))
        rep = report_compare(data, a.scale1)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                json.dump(rep, f, indent=1)
            print("wrote %s (%d of %d picks changed)" % (a.out, rep["changed"], rep["total"]))
        else:
            print(json.dumps(rep, indent=1))
        return 0

    if a.cmd == "rescore":
        try:
            with open(a.room_parts_json, encoding="utf-8") as f:
                parts = json.load(f)
        except (OSError, ValueError) as e:
            return _fail("cannot read %s: %s" % (a.room_parts_json, e))
        print(json.dumps(rescore_room(parts), indent=1))
        return 0

    if a.cmd == "real-data":
        print(json.dumps(real_data_check(a.data_dir), indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
