"""bo3_gun_icons.py - pictures of the original BO3 guns (side view, from the real model and its textures) for BO7's class page.

  py -3.12 bo3_gun_icons.py [--ff E:/zm_bo7_custom_ff] [--out folder] [--only raygun,mp40]

Reads the built gun packs' work folders (_work_bw_guns_*: bw_g_<gun>.cast, materials.json). Writes bw_gi_<gun>.png (512x256, see-through).
"""
import argparse, glob, json, os, sys
import numpy as np
from PIL import Image, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_ff_core as C

W, H = 512, 256


def textures(work):
    with open(os.path.join(work, 'materials.json'), encoding='utf-8') as f:
        j = json.load(f)
    out = {}
    for m in j['materials']:
        im = Image.open(m['albedo']['path']).convert('RGB')
        im.thumbnail((512, 512))
        out[m['name']] = np.asarray(im, np.float32) / 255
    return out


def render(cast, tex, w=W, h=H, big=2):
    """the gun points right, seen from its right side; big = drawn larger, then made smaller (smooth edges)"""
    w, h = w * big, h * big
    ms = C.read_cast(cast)['meshes']
    k = 1 / 2.54 if max(np.ptp(m['vp'], 0).max() for m in ms) > 90 else 1.0
    lo, hi = np.min([m['vp'].min(0) for m in ms], 0), np.max([m['vp'].max(0) for m in ms], 0)
    s = min(w * .94 / (hi[0] - lo[0]), h * .88 / (hi[2] - lo[2]))
    cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
    z = np.full((h, w), -1e9, np.float32)
    rgb = np.zeros((h, w, 3), np.float32)
    sun = np.array([.25, -.75, .6]); sun /= np.linalg.norm(sun)
    for m in ms:
        t = tex.get(m['m'])
        if t is None:
            t = np.full((1, 1, 3), .4, np.float32)
        p = m['vp']
        X, Y, D = (p[:, 0] - cx) * s + w / 2, h / 2 - (p[:, 2] - cz) * s, -p[:, 1]       # looked at from -Y
        nl = np.clip(m['vn'] @ sun, 0, 1) if len(m['vn']) else np.ones(len(p))
        edge = np.clip(1 - np.abs(m['vn'][:, 1]), 0, 1) ** 3
        light = .5 + 1.0 * nl + .35 * edge
        uv = m['u0']
        for a, b, c in m['f']:
            x0, x1 = int(max(0, np.floor(min(X[a], X[b], X[c])))), int(min(w - 1, np.ceil(max(X[a], X[b], X[c]))))
            y0, y1 = int(max(0, np.floor(min(Y[a], Y[b], Y[c])))), int(min(h - 1, np.ceil(max(Y[a], Y[b], Y[c]))))
            if x1 < x0 or y1 < y0:
                continue
            d = (Y[b] - Y[c]) * (X[a] - X[c]) + (X[c] - X[b]) * (Y[a] - Y[c])
            if abs(d) < 1e-9:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + .0, np.arange(y0, y1 + 1) + .0)
            u = ((Y[b] - Y[c]) * (gx - X[c]) + (X[c] - X[b]) * (gy - Y[c])) / d
            v = ((Y[c] - Y[a]) * (gx - X[c]) + (X[a] - X[c]) * (gy - Y[c])) / d
            q = 1 - u - v
            dep = u * D[a] + v * D[b] + q * D[c]
            win = z[y0:y1 + 1, x0:x1 + 1]
            ok = (u >= -1e-4) & (v >= -1e-4) & (q >= -1e-4) & (dep > win)
            if not ok.any():
                continue
            tu = (u * uv[a, 0] + v * uv[b, 0] + q * uv[c, 0])[ok] % 1
            tv = (u * uv[a, 1] + v * uv[b, 1] + q * uv[c, 1])[ok] % 1
            col = t[(tv * (t.shape[0] - 1)).astype(int), (tu * (t.shape[1] - 1)).astype(int)]
            li = (u * light[a] + v * light[b] + q * light[c])[ok]
            win[ok] = dep[ok]
            rgb[y0:y1 + 1, x0:x1 + 1][ok] = col * li[:, None]
    a = z > -1e8
    if a.any():                                                                    # dark guns must be readable on a dark page
        lum = np.percentile(rgb[a].max(1), 92)
        rgb = rgb * min(3.0, .78 / max(lum, .05))
        rgb = np.where(rgb > 0, np.clip(rgb, 0, 1) ** .95, 0)
    out = np.dstack([np.clip(rgb, 0, 1) * 255, a * 255.]).astype(np.uint8)
    return Image.fromarray(out, 'RGBA').resize((w // big, h // big), Image.LANCZOS)


def build(ff, out, only=None, log=print):
    os.makedirs(out, exist_ok=True)
    n = []
    for work in sorted(glob.glob(os.path.join(ff, '_work_bw_guns_*'))):
        tex = None
        for cast in sorted(glob.glob(os.path.join(work, 'bw_g_*.cast'))):
            k = os.path.basename(cast)[5:-5]
            p = os.path.join(out, 'bw_gi_%s.png' % k)
            if only and k not in only:
                continue
            tex = tex or textures(work)
            render(cast, tex).save(p)
            n.append(k)
            log('  %s' % k)
    return n


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ff', default='E:/zm_bo7_custom_ff')
    ap.add_argument('--out', default='E:/zm_bo7_custom_ff/_gun_icons')
    ap.add_argument('--only', default='')
    o = ap.parse_args()
    print('%d pictures in %s' % (len(build(o.ff, o.out, set(o.only.split(',')) if o.only else None)), o.out))
