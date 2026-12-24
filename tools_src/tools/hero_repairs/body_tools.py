"""Shared helpers of the body repairs (body_fix_*.py). A mesh is a dict: vp, vn (n,3 cm), u0 (n,2), f (t,3), m = material name, mi = [k] and
wb, wv = bones and weights, flat (n*k). Bones: the 117 bones of BO3's player, the same list and order for all heroes: bones[i][0] name, [2] place."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = (os.environ.get('BW_HERO_DATA') or 'F:/Blackwing_Projects/HeroBodies').replace(os.sep, '/')     # prepared meshes and pictures
import numpy as np
from PIL import Image
import own_character as O
_S = np.random.default_rng(12).dirichlet([1, 1, 1], 48)


def weights(m):
    n = len(m['vp'])
    return np.asarray(m['wb']).reshape(n, -1).astype(int), np.asarray(m['wv'], float).reshape(n, -1)


def set_weights(m, wb, wv):
    """at most 4 per corner; they are made to add up to 1"""
    wv = np.asarray(wv, float); o = np.argsort(-wv, axis=1)[:, :4]
    wb, wv = np.take_along_axis(np.asarray(wb), o, 1), np.take_along_axis(wv, o, 1)
    m['wb'], m['wv'], m['mi'] = wb.astype(int).reshape(-1), (wv / np.maximum(wv.sum(1), 1e-9)[:, None]).reshape(-1), np.array([wb.shape[1]])


def main_bone(m):
    wb, wv = weights(m)
    return wb[np.arange(len(wb)), wv.argmax(1)]


def mesh(material, vp, vn, uv, faces, wb, wv):
    m = {'m': material, 'vp': np.asarray(vp, float), 'vn': np.asarray(vn, float), 'u0': np.asarray(uv, 'f4'), 'f': np.asarray(faces, np.int64).reshape(-1, 3)}
    set_weights(m, wb, wv)
    return m


def keep(m, faces):
    """the mesh with only these triangles; corners nobody uses go. Changes m"""
    faces = np.asarray(faces, np.int64).reshape(-1, 3); used, inv = np.unique(faces, return_inverse=True); n = len(m['vp'])
    for x, v in list(m.items()):
        if x not in ('f', 'm', 'mi') and isinstance(v, np.ndarray) and len(v) % n == 0 and len(v):
            m[x] = v.reshape((n, -1) if v.ndim == 1 and len(v) != n else v.shape)[used] if len(v) != n else v[used]
            if x in ('wb', 'wv'):
                m[x] = m[x].reshape(-1)
    m['f'] = inv.reshape(-1, 3).astype(np.int64)
    return m


def pieces(m, tol=.02):
    """number of the connected piece of every triangle (corners at the same place count as one)"""
    _u, w = np.unique(np.round(m['vp'] / tol).astype(np.int64), axis=0, return_inverse=True); w = w.reshape(-1); f = w[m['f']]
    p = np.arange(w.max() + 1)
    while True:
        lo = p[f].min(1); q = p.copy()
        for k in range(3):
            np.minimum.at(q, f[:, k], lo)
        q = np.minimum(q, q[q])
        if (q == p).all():
            return np.unique(p[f[:, 0]], return_inverse=True)[1]
        p = q


def alpha(book, material):
    """see-through layer of the material's colour picture, 0..255, or None"""
    p = book.picture((book.j['material'].get(material.lower()) or {}).get('colorMap'))
    return np.asarray(Image.open(p).convert('RGBA'))[..., 3] if p else None


def seen(a, uv, f):
    H, W = a.shape; p = np.einsum('sk,tkj->tsj', _S, uv[f])
    return (a[np.floor(p[..., 1] * H).astype(int) % H, np.floor(p[..., 0] * W).astype(int) % W] >= 128).mean(1)


def _split(m, tri):
    k = len(m['wb']) // len(m['vp'])
    vp, vn, u, wb, wv = [list(np.asarray(m[x]).reshape(len(m['vp']), -1)) for x in ('vp', 'vn', 'u0', 'wb', 'wv')]; mid, out = {}, []
    def half(a, b):
        q = (min(a, b), max(a, b))
        if q not in mid:
            w = {}
            for i in q:
                for bone, v in zip(wb[i], wv[i]):
                    w[int(bone)] = w.get(int(bone), 0) + float(v) / 2
            w = sorted(w.items(), key=lambda x: -x[1])[:k]; s = sum(v for _b, v in w); w += [(w[0][0], 0.)] * (k - len(w)); n = vn[q[0]] + vn[q[1]]
            vp.append((vp[q[0]] + vp[q[1]]) / 2); vn.append(n / (np.linalg.norm(n) + 1e-9)); u.append((u[q[0]] + u[q[1]]) / 2)
            wb.append(np.array([b for b, _v in w])); wv.append(np.array([v / s for _b, v in w])); mid[q] = len(vp) - 1
        return mid[q]
    for a, b, c in tri:
        x, y, z = half(a, b), half(b, c), half(c, a); out += [(a, x, z), (x, b, y), (z, y, c), (x, y, z)]
    for x in set(m) - {'vp', 'vn', 'u0', 'wb', 'wv', 'f', 'm', 'mi'}:                  # other layers have no new corners
        del m[x]
    m.update(vp=np.array(vp), vn=np.array(vn), u0=np.array(u, 'f4'), wb=np.array(wb).reshape(-1), wv=np.array(wv).reshape(-1))
    return np.array(out, np.int64)


def cut(m, a, rounds=2):
    """real holes where the picture is see-through (a = alpha layer): BO7 draws our material solid. -> (triangles before, after)"""
    f = np.asarray(m['f']).reshape(-1, 3); s = seen(a, np.asarray(m['u0'], float), f); good, part, n = f[s > .95], f[(s <= .95) & (s >= .02)], len(f)
    for _ in range(rounds):
        if len(part):
            part = _split(m, part); s = seen(a, np.asarray(m['u0'], float), part); good = np.concatenate([good, part[s > .95]]); part = part[(s <= .95) & (s > .02)]
    if len(part):
        good = np.concatenate([good, part[seen(a, np.asarray(m['u0'], float), part) >= .4]])
    keep(m, good)
    return n, len(good)


def painted(book, pictures):
    """own material function for a part: own_character's, but with these colour pictures {material name: PIL image or path}. Use it as the third thing
    of the part; it also works for material names the BO3 lists do not know. The picture must stay solid (alpha is not drawn)"""
    pics = {k.lower(): v for k, v in pictures.items()}
    def f(name, own, tex):
        row = O.material(book, name, own, tex)
        if name.lower() in pics:
            im = pics[name.lower()]; im = (im if isinstance(im, Image.Image) else Image.open(im)).convert('RGBA')
            size = tuple(O.C._pow2_floor(max(4, round(x * min(1, O.PIC / max(im.size)))), O.PIC) for x in im.size)
            im.resize(size, Image.LANCZOS).save(row[1]['albedo'])
            for key, k in (('normal', 'n'), ('roughness', 'g'), ('occlusion', 'o')):
                p = row[0][key]['path']
                if Image.open(p).size != size:
                    if os.path.basename(p).startswith('bw_flat_'):
                        p = O.flat(tex, k, size); row[0][key]['path'] = p
                        if key in row[1]:
                            row[1][key] = p
                    else:
                        Image.open(p).convert('RGBA').resize(size, Image.LANCZOS).save(p)
            row = (row[0], row[1], None)
        return row
    return f
