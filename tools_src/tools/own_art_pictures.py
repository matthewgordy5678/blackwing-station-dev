r"""own_art_pictures.py - pictures of one of our BO3 models from all sides (offline), for the world-picture test in BO7.

    py -3.12 tools\own_art_pictures.py <model.xmodel_export> --name mus_antenna --views 8 [--size 512] [--out folder]

BO7 cannot load our models. It CAN pin a picture to a place in the world (head icon at a spot). With 8 pictures, one per
side, the picture can follow where the player stands. That is a flat picture that turns, NOT the real model: no collision,
no shadow. tools\ownart_switch.py puts the pictures into the mod for one test and takes them out again.
"""
import argparse
import glob
import math
import os
import re
import sys

import numpy as np
from PIL import Image


def read_xmodel_export(path):
    """(positions (n,3), [(material name, 3 vertex ids, 3 uvs)], {material: picture file name})"""
    pos, tris, mats, cur, uv, v = [], [], {}, None, [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            p = ln.split()
            if not p:
                continue
            k = p[0]
            if k == "OFFSET" and cur == "v":
                pos.append([float(x.strip(",")) for x in p[1:4]])
                cur = None
            elif k == "VERT" and not tris and len(p) == 2 and cur != "t":
                cur = "v"
            elif k in ("TRI", "TRI16"):
                cur, uv, v = "t", [], []
                tris.append([int(p[2]), v, uv])
            elif cur == "t" and k in ("VERT", "VERT32"):
                v.append(int(p[1]))
            elif cur == "t" and k == "UV":
                uv.append([float(p[2]), float(p[3])])
            elif k == "MATERIAL":
                q = re.findall(r'"([^"]*)"', ln)
                mats[int(p[1])] = (q[0], q[2] if len(q) > 2 else "")
                cur = "m"
    return np.array(pos), [t for t in tris if len(t[1]) == 3 and len(t[2]) == 3], mats


def find_textures(mats, roots):
    want = {os.path.basename(t).lower(): None for _n, t in mats.values() if t}
    for r in roots:
        for dp, _d, fs in os.walk(r):
            for f in fs:
                if want.get(f.lower(), 1) is None:
                    want[f.lower()] = os.path.join(dp, f)
    out = {}
    for i, (_n, t) in mats.items():
        f = want.get(os.path.basename(t).lower()) if t else None
        out[i] = np.asarray(Image.open(f).convert("RGB"), dtype=np.float32) if f else None
    return out


def render(pos, tris, tex, yaw, size=512, pitch=8.0):
    """one transparent picture seen from yaw (degrees), z-buffer, textured, orthographic: the size stays the same on every side"""
    c = (pos.max(0) + pos.min(0)) / 2
    r = max(np.linalg.norm((pos - c)[:, :2], axis=1).max(), (pos[:, 2].max() - pos[:, 2].min()) / 2) * 1.03
    y, p = math.radians(yaw), math.radians(pitch)
    f = -np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])          # looks at the model
    rt = np.array([f[1], -f[0], 0.0]) / math.hypot(f[0], f[1])
    up = np.cross(rt, f)
    q = pos - c
    sx, sy, sz = (q @ rt / r * 0.5 + 0.5) * size, (0.5 - q @ up / r * 0.5) * size, q @ f
    img, zb = np.zeros((size, size, 4), np.uint8), np.full((size, size), 1e18)
    light = np.array([-0.4, 0.3, 0.86])
    for m, v, uv in tris:
        x, yy, z = sx[v], sy[v], sz[v]
        x0, x1, y0, y1 = int(max(x.min(), 0)), int(min(x.max() + 1, size - 1)), int(max(yy.min(), 0)), int(min(yy.max() + 1, size - 1))
        d = (yy[1] - yy[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (yy[0] - yy[2])
        if x1 < x0 or y1 < y0 or abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        a = ((yy[1] - yy[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - yy[2])) / d
        b = ((yy[2] - yy[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - yy[2])) / d
        g = 1 - a - b
        zz = a * z[0] + b * z[1] + g * z[2]
        sl = (slice(y0, y1 + 1), slice(x0, x1 + 1))
        ok = (a >= -1e-6) & (b >= -1e-6) & (g >= -1e-6) & (zz < zb[sl])
        if not ok.any():
            continue
        n = np.cross(pos[v[1]] - pos[v[0]], pos[v[2]] - pos[v[0]])
        sh = 0.45 + 0.55 * abs(float(n @ light) / (np.linalg.norm(n) + 1e-9))
        t = tex.get(m)
        if t is None:
            col = np.full(a.shape + (3,), 150.0)
        else:
            u = (a * uv[0][0] + b * uv[1][0] + g * uv[2][0]) % 1.0
            w = (a * uv[0][1] + b * uv[1][1] + g * uv[2][1]) % 1.0
            col = t[np.minimum((w * t.shape[0]).astype(int), t.shape[0] - 1), np.minimum((u * t.shape[1]).astype(int), t.shape[1] - 1)]
        out = np.concatenate([np.clip(col * sh, 0, 255), np.full(a.shape + (1,), 255.0)], 2).astype(np.uint8)
        img[sl][ok] = out[ok]
        zb[sl][ok] = zz[ok]
    return Image.fromarray(img, "RGBA")


def make(model, name, out, views=8, size=512, roots=()):
    pos, tris, mats = read_xmodel_export(model)
    if not len(pos) or not tris:
        raise ValueError("no mesh in %s" % model)
    roots = list(roots) or [os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(model))))]
    tex = find_textures(mats, roots)
    os.makedirs(out, exist_ok=True)
    for f in glob.glob(os.path.join(out, name + "_*.png")):
        os.remove(f)
    files = []
    for i in range(views):
        f = os.path.join(out, "%s_%d.png" % (name, i + 1))
        render(pos, tris, tex, 360.0 * i / views, size * 2).resize((size, size), Image.LANCZOS).save(f)
        files.append(f)
    return {"files": files, "triangles": len(tris), "textures": sum(t is not None for t in tex.values()), "materials": len(mats),
            "size_inches": [round(float(x), 1) for x in pos.max(0) - pos.min(0)]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="pictures of a BO3 model from all sides")
    ap.add_argument("model")
    ap.add_argument("--name", required=True)
    ap.add_argument("--views", type=int, default=8)
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--textures", action="append", default=[])
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "ownart"))
    a = ap.parse_args(argv)
    r = make(a.model, a.name, a.out, a.views, a.size, a.textures)
    print("%(triangles)d triangles, %(textures)d of %(materials)d textures found, model size %(size_inches)s inches" % r)
    print("\n".join(r["files"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
