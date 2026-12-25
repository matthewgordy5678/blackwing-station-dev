"""Universal top-down BO7 Tactical & Star Wars Holo minimap renderer for all own maps (tools/own_map_mini_topdown.py).

Renders real BO3 floor/deck triangles directly from each map's GLB (via bo3_own_map.glb_of + bo3_map_light),
uses the EXACT live PACKS transform (px, x0, y1, s) from blackwing_own_minimap_post.lua so the player arrow aligns
to the pixel, and composites crisp Toontown-style circular icon badges (P, ?, $, Power, Perks) + door bars with prices.

Keeps zm_ttcc_ttc (Toontown Central) untouched.

Usage:
  py -3.12 tools/own_map_mini_topdown.py zm_prototype zm_factory zm_theater zm_battlefront_mustafar zm_harvest_feast zm_yule_market
  py -3.12 tools/own_map_mini_topdown.py --all --install
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bo3_map_light as M  # noqa: E402
import bo3_own_map as O  # noqa: E402
import bw_paths  # noqa: E402

LIVE = os.path.join(bw_paths.kronos_mods(), "blackwing_own_maps")
LIVE_LUA = os.path.join(LIVE, "lua", "blackwing_own_minimap_post.lua")
LIVE_IMG = os.path.join(LIVE, "images")
LIVE_GSC = os.path.join(LIVE, "scripts", "zm_blackwing_own_maps.gsc")
DEFAULT_OUT = os.path.join(REPO, "staged", "minimap_upgrade_all_1225")
BACKUP_DIR = os.path.join(bw_paths.backups(), "minimap_upgrade_all_1225")

ALL_TARGETS = [
    "zm_prototype",
    "zm_factory",
    "zm_theater",
    "zm_battlefront_mustafar",
    "zm_harvest_feast",
    "zm_yule_market",
]

# Per-map ceiling z-slice & theme palette
MAP_CFG = {
    "zm_battlefront_outbreak": {"theme": "starwars", "z_lo": -120.0, "z_hi": 165.0},
    "zm_battlefront_mustafar": {"theme": "mustafar", "z_lo": -350.0, "z_hi": 650.0},
    "zm_prototype":            {"theme": "bo7",      "z_lo": -80.0,  "z_hi": 280.0},
    "zm_factory":              {"theme": "bo7",      "z_lo": -160.0, "z_hi": 340.0},
    "zm_theater":              {"theme": "bo7",      "z_lo": -220.0, "z_hi": 360.0},
    "zm_harvest_feast":        {"theme": "bo7",      "z_lo": -260.0, "z_hi": 450.0},
    "zm_yule_market":          {"theme": "bo7",      "z_lo": -260.0, "z_hi": 450.0},
}

PALETTES = {
    "bo7": {
        "bg": (10, 14, 22),
        "grid_maj": (38, 52, 72, 58),
        "grid_min": (24, 34, 48, 30),
        "rim": (255, 118, 42, 255),
        "floor_lo": (44, 52, 64),
        "floor_hi": (122, 134, 152),
    },
    "starwars": {
        "bg": (6, 18, 32),
        "grid_maj": (20, 88, 124, 58),
        "grid_min": (14, 56, 82, 30),
        "rim": (24, 216, 255, 255),
        "floor_lo": (34, 58, 84),
        "floor_hi": (96, 150, 194),
    },
    "mustafar": {
        "bg": (22, 10, 8),
        "grid_maj": (126, 48, 22, 58),
        "grid_min": (78, 28, 14, 30),
        "rim": (255, 132, 36, 255),
        "floor_lo": (58, 36, 32),
        "floor_hi": (152, 92, 68),
    },
}


def font(n):
    for p in ("C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if os.path.isfile(p):
            return ImageFont.truetype(p, n)
    return ImageFont.load_default()


def read_live_packs():
    txt = open(LIVE_LUA, encoding="utf-8").read()
    out = {}
    rx = re.compile(
        r'\["([^"]+)"\]\s*=\s*\{\s*title\s*=\s*"([^"]+)",\s*sheets\s*=\s*\{\s*\{\s*img\s*=\s*"([^"]+)",\s*px\s*=\s*(\d+),\s*x0\s*=\s*([-\d.]+),\s*y1\s*=\s*([-\d.]+),\s*s\s*=\s*([-\d.]+)'
    )
    for m in rx.finditer(txt):
        out[m.group(1)] = {
            "title": m.group(2),
            "img": m.group(3),
            "px": int(m.group(4)),
            "x0": float(m.group(5)),
            "y1": float(m.group(6)),
            "s": float(m.group(7)),
        }
    return out


def make_bg(px, pal):
    y, x = np.mgrid[0:px, 0:px] / float(px)
    d = np.sqrt((x - 0.5) ** 2 + (y - 0.5) ** 2)
    vig = np.clip(1.0 - 0.52 * d, 0.48, 1.0)
    br, bg, bb = pal["bg"]
    arr = np.stack([
        (br * vig).astype(np.uint8),
        (bg * vig).astype(np.uint8),
        (bb * vig).astype(np.uint8),
        np.full((px, px), 255, np.uint8),
    ], 2)
    im = Image.fromarray(arr, "RGBA")
    dr = ImageDraw.Draw(im)
    step = 64 if px >= 2048 else 32
    maj = step * 4
    for i in range(0, px, step):
        col = pal["grid_maj"] if (i % maj == 0) else pal["grid_min"]
        w = 2 if (i % maj == 0) else 1
        dr.line((i, 0, i, px), fill=col, width=w)
        dr.line((0, i, px, i), fill=col, width=w)
    return im


def badge(kind, n=32):
    k = 4 * n
    im = Image.new("RGBA", (k, k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def disc(fill, ring=(8, 14, 22, 255)):
        d.ellipse((4, 4, k - 5, k - 5), fill=ring)
        d.ellipse((14, 14, k - 15, k - 15), fill=fill)

    def txt(t, col, f=0.62):
        q = font(round(k * f))
        b = d.textbbox((0, 0), t, font=q)
        d.text(((k - b[2] - b[0]) / 2, (k - b[3] - b[1]) / 2), t, fill=col, font=q)

    if kind == "box":
        disc((218, 52, 118, 255))
        txt("?", (255, 236, 120, 255), 0.72)
    elif kind == "pap":
        disc((132, 68, 224, 255))
        txt("P", (255, 255, 255, 255), 0.65)
    elif kind == "power":
        disc((40, 178, 92, 255))
        d.polygon([(x * k, y * k) for x, y in ((0.56, 0.16), (0.28, 0.55), (0.47, 0.55), (0.41, 0.85), (0.72, 0.42), (0.52, 0.42))],
                  fill=(255, 244, 120, 255))
    elif kind == "perk":
        disc((20, 188, 232, 255))
        txt("+", (255, 255, 255, 255), 0.74)
    elif kind == "gun":
        disc((236, 144, 38, 255))
        txt("$", (255, 255, 255, 255), 0.62)
    return im.resize((n, n), Image.LANCZOS)


def parse_gsc_num(s):
    s = s.strip().replace("level.bw_kia_z", "0")
    if re.fullmatch(r"0\s*-\s*[0-9.]+", s):
        return -float(s.split("-")[1].strip())
    return float(s)


def extract_markers(map_id):
    """Read real doors & machines from recipe.json if present, else parse from zm_blackwing_own_maps.gsc."""
    rp = f"E:/zm_bo7_custom_ff/_own/{map_id}/recipe.json"
    doors, items = [], []
    if os.path.isfile(rp):
        r = json.load(open(rp, encoding="utf-8"))
        for q in r.get("doors") or ():
            o = (q.get("openings") or [None])[0]
            pos = o["pos"] if o else q["at"][0]
            plane = 1 if (o or {}).get("along", "x") == "x" else 0
            w = float((o or {}).get("width") or 160)
            cost = int(q.get("cost") or 0)
            if 0 < cost < 50000:
                doors.append((float(pos[0]), float(pos[1]), plane, w, cost))
        for q in r.get("props") or ():
            k = q.get("kind")
            if k in ("pap", "perk", "box", "wallbuy"):
                mapped = "gun" if k == "wallbuy" else k
                items.append((mapped, float(q["pos"][0]), float(q["pos"][1])))
        if r.get("power") and r["power"].get("pos"):
            items.append(("power", float(r["power"]["pos"][0]), float(r["power"]["pos"][1])))
        return doors, items

    # Fallback: parse map's ONE-CLICK block in zm_blackwing_own_maps.gsc
    txt = open(LIVE_GSC, encoding="utf-8", errors="replace").read()
    bm = re.search(rf"// ONE-CLICK BEGIN {re.escape(map_id)}\b(.*?)// ONE-CLICK END {re.escape(map_id)}\b", txt, re.S)
    if not bm:
        return doors, items
    blk = bm.group(1)
    cm = re.search(r"level\.bw_m_c\s*=\s*\(([^,]+),\s*([^,]+),", blk)
    cx, cy = (parse_gsc_num(cm.group(1)), parse_gsc_num(cm.group(2))) if cm else (0.0, 0.0)
    for l in blk.splitlines():
        m = re.search(r'bw_kib_door\("[^"]+",\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*([^,]+),', l)
        if m:
            cost = int(parse_gsc_num(m.group(1)))
            plane = int(parse_gsc_num(m.group(2)))
            x, y = parse_gsc_num(m.group(3)) + cx, parse_gsc_num(m.group(4)) + cy
            w = parse_gsc_num(m.group(6))
            if 0 < cost < 50000:
                doors.append((x, y, plane, w, cost))
        m = re.search(r'bw_kib_mach2\("[^"]+",\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*[^,]+,\s*"([^"]+)"', l)
        if m:
            x, y = parse_gsc_num(m.group(1)) + cx, parse_gsc_num(m.group(2)) + cy
            k = m.group(4)
            mapped = "pap" if k == "pap" else ("power" if k == "npower" else ("box" if k == "box" else "perk"))
            items.append((mapped, x, y))
        m = re.search(r'bw_kib_wallgun\([^,]+,\s*([^,]+),\s*([^,]+),', l)
        if m:
            try:
                items.append(("gun", parse_gsc_num(m.group(1)) + cx, parse_gsc_num(m.group(2)) + cy))
            except ValueError:
                pass
    return doors, items


def render_one(map_id, sheet, out_dir, theme=None):
    if map_id == "zm_ttcc_ttc":
        print("SKIP zm_ttcc_ttc (Toontown minimap preserved untouched)")
        return None
    glb = O.glb_of(map_id)
    if not glb or not os.path.isfile(glb):
        raise RuntimeError(f"GLB not found for {map_id}")
    cfg = MAP_CFG.get(map_id, {"theme": "bo7", "z_lo": -200.0, "z_hi": 350.0})
    pal = PALETTES[theme or cfg["theme"]]
    px, x0, y1, s = sheet["px"], sheet["x0"], sheet["y1"], sheet["s"]

    t0 = time.time()
    mp = M.R.Map(glb)
    lo = np.array([x0, y1 - px / s, cfg["z_lo"] - 40.0])
    hi = np.array([x0 + px / s, y1, cfg["z_hi"] + 40.0])
    tris, _ = M.triangles(mp, lo, hi, 4, lambda *a: 0)
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    nrm = np.cross(v1 - v0, v2 - v0)
    nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-6)
    z_mid = (v0[:, 2] + v1[:, 2] + v2[:, 2]) / 3.0
    keep = (nrm[:, 2] > 0.35) & (z_mid >= cfg["z_lo"]) & (z_mid <= cfg["z_hi"])
    ft, fz, fn = tris[keep], z_mid[keep], nrm[keep]
    order = np.argsort(fz)
    ft, fz, fn = ft[order], fz[order], fn[order]

    floor_im = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    dr = ImageDraw.Draw(floor_im)
    zmin, zmax = float(np.percentile(fz, 2)), float(np.percentile(fz, 98))
    zspan = max(zmax - zmin, 1.0)
    shade = np.clip(fn @ np.array([0.35, -0.35, 0.87]), 0.38, 1.0)
    fl, fh = pal["floor_lo"], pal["floor_hi"]
    pxs = (ft[:, :, 0] - x0) * s
    pys = (y1 - ft[:, :, 1]) * s
    for i in range(len(ft)):
        hf = min(1.0, max(0.0, (fz[i] - zmin) / zspan))
        sh = float(shade[i])
        r = int(np.clip((fl[0] + (fh[0] - fl[0]) * hf) * sh, 16, 220))
        g = int(np.clip((fl[1] + (fh[1] - fl[1]) * hf) * sh, 16, 220))
        b = int(np.clip((fl[2] + (fh[2] - fl[2]) * hf) * sh, 16, 230))
        dr.polygon([(float(pxs[i, 0]), float(pys[i, 0])), (float(pxs[i, 1]), float(pys[i, 1])), (float(pxs[i, 2]), float(pys[i, 2]))],
                   fill=(r, g, b, 255))

    alpha = floor_im.getchannel("A")
    solid_a = alpha.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    rim = solid_a.filter(ImageFilter.MaxFilter(7 if px >= 2048 else 5))
    sh_im = ImageChops.offset(rim, 5, 7).filter(ImageFilter.GaussianBlur(7))

    im = make_bg(px, pal)
    im.paste((0, 0, 0, 255), (0, 0), sh_im.point(lambda v: int(v * 0.68)))
    im.paste(pal["rim"], (0, 0), rim)
    im.paste(floor_im, (0, 0), alpha)

    P = lambda x, y: ((x - x0) * s, (y1 - y) * s)
    doors, items = extract_markers(map_id)
    dr = ImageDraw.Draw(im)
    sc = 1.0 if px >= 2048 else 0.78
    f_price = font(max(11, round(15 * sc)))

    for x, y, plane, w, cost in doors:
        px_, py_ = P(x, y)
        hw = max(6, min(26, w * s * 0.5))
        p0, p1 = ((px_ - hw, py_), (px_ + hw, py_)) if plane == 1 else ((px_, py_ - hw), (px_, py_ + hw))
        dr.line((p0, p1), fill=(8, 12, 18, 255), width=max(6, round(8 * sc)))
        dr.line((p0, p1), fill=(255, 108, 38, 255), width=max(3, round(5 * sc)))
        t = str(cost)
        tw = dr.textlength(t, font=f_price)
        dr.text((px_ - tw / 2, py_ + 5), t, fill=(255, 236, 180, 255), font=f_price, stroke_width=2, stroke_fill=(8, 12, 18, 255))

    ord_k = {"gun": 0, "perk": 1, "box": 2, "power": 3, "pap": 4}
    items.sort(key=lambda it: ord_k.get(it[0], 0))
    cache = {k: badge(k, max(14, round((18 if k == "gun" else 28 if k == "perk" else 36) * sc))) for k in ("gun", "perk", "box", "power", "pap")}
    for kind, x, y in items:
        b = cache[kind]
        n = b.size[0]
        px_, py_ = P(x, y)
        ix, iy = min(px - n, max(0, round(px_ - n / 2))), min(px - n, max(0, round(py_ - n / 2)))
        im.paste((0, 0, 0, 255), (ix + 2, iy + 2), b.getchannel("A").point(lambda v: v // 2))
        im.alpha_composite(b, (ix, iy))

    os.makedirs(out_dir, exist_ok=True)
    out_png = os.path.join(out_dir, f"{sheet['img']}.png")
    im.convert("RGB").save(out_png)
    print(f"OK {map_id:25s} ({theme or cfg['theme']:8s}, {px}px) tris={len(ft):6d} doors={len(doors):2d} items={len(items):3d} ({time.time() - t0:.1f}s) -> {out_png}", flush=True)
    return out_png


def game_open():
    t = subprocess.run(["tasklist"], capture_output=True).stdout.lower()
    return b"cod25" in t or b"kronoslauncher" in t


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("maps", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--install", action="store_true", help="Copy rendered PNGs to live blackwing_own_maps/images (only if BO7 closed, with backup)")
    ap.add_argument("--theme", choices=["auto", *PALETTES], default="auto", help="colours of the picture; auto = the ones of the map")
    args = ap.parse_args()

    if not os.path.isfile(LIVE_LUA):
        print("The own maps are not in this Kronos:", LIVE_LUA)
        return 1
    packs, bad = read_live_packs(), 0
    want = ALL_TARGETS if args.all or not args.maps else args.maps
    built = []
    for m in want:
        if m not in packs:
            print(f"SKIP {m}: not in live PACKS")
            bad = 1
            continue
        try:                                                    # a map from somebody else can hold anything: it must not stop the others
            p = render_one(m, packs[m], args.out, None if args.theme == "auto" else args.theme)
        except Exception as e:  # noqa: BLE001
            print(f"SKIP {m}: its files can not be read ({type(e).__name__}: {e})")
            bad = 1
            continue
        if p:
            built.append((m, p))

    if args.install and built:
        if game_open():
            print("INSTALL SKIPPED: BO7 or KronosLauncher is open. Files remain staged in", args.out)
            return bad
        os.makedirs(BACKUP_DIR, exist_ok=True)
        for m, src in built:
            dst = os.path.join(LIVE_IMG, os.path.basename(src))
            bk = os.path.join(BACKUP_DIR, os.path.basename(src))
            if os.path.isfile(dst) and not os.path.isfile(bk):
                shutil.copyfile(dst, bk)
            shutil.copyfile(src, dst)
            h = hashlib.sha256(open(dst, "rb").read()).hexdigest()[:8]
            print(f"INSTALLED {os.path.basename(dst)} ({h}) -> {dst}", flush=True)
    return bad


if __name__ == "__main__":
    sys.exit(main())
