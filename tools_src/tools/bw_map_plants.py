r"""bw_map_plants.py (Claude 2, 2026-12-26): the see-through plants of a BO3 map as solid leaves, one small model file beside the map.

BO7's linker makes solid surfaces only, so the room builder leaves every leaf, reed and hanging moss out (Shi No Numa: bare trees). As they are they
would be boards. Here each kind of plant is made ONE time: pointed leaves by
chance where its pictures are solid, together as big as what the pictures show, then put on every place of the map. PLAN says how many triangles one plant may have.

    py -3.12 tools\bw_map_plants.py zm_sumpf <out folder>       -> plants.glb, plants.materials.json, pictures\, plants.json (what was made)

Reads the export of the map, writes only into the out folder. No collision: plants are to look at."""
import json
import os
import re
import struct
import sys

import numpy as np
from PIL import Image

from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# part of the material's name -> triangles of one plant, how the leaves lie ('down' hangs, 'up' stands, 'card' lies in its card), length : width
PLAN = {'zm_sumpf': [('tree_willow_leaves_02', 250, 'down', 8), ('tree_willow_leaves', 1300, 'down', 8), ('tree_mangrove_brance', 600, 'card', 2.4), ('tree_mangrove_leaves', 350, 'card', 2.4),
                     ('tree_jungle_moss_02', 250, 'down', 9), ('forest_shrubs', 200, 'card', 2.6), ('shi_foliage_grass_02_sway', 36, 'up', 9), ('p7_foliage_grass_02_sway', 50, 'up', 9),
                     ('grass_tall', 36, 'up', 9), ('palm_coconut_leaf', 420, 'card', 5), ('hedge_set_01', 300, 'card', 2), ('moss_hanging_01', 30, 'down', 6), ('albizia_leaves2', 400, 'card', 2.4),
                     ('fern_01_sway', 70, 'card', 4), ('sakaki', 130, 'card', 2.4)]}
LONGEST = {'tree_mangrove': 26, 'forest_shrubs': 20, 'hedge': 14, 'sakaki': 12, 'fern_01': 26}       # plants a player stands beside: a leaf may not be longer than this, inches


def plant(v, uv, t, mask, most, way, long, rng, longest=1e9):
    """one kind of plant -> (corners (n, 3, 3), picture places (n, 3, 2)). Points are taken by chance where its pictures are solid; on each stands one leaf,
    a pointed triangle. All leaves together have the surface the plant's pictures show, so it is as full as in BO3 with a fraction of the triangles"""
    e1, e2 = v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]
    N = np.cross(e1, e2)
    A = np.linalg.norm(N, axis=1)
    if A.sum() < 1:
        return np.zeros((0, 3, 3)), np.zeros((0, 3, 2)), 0.0
    n = most * 40
    k = rng.choice(len(t), n, p=A / A.sum())
    a, b = rng.random(n), rng.random(n)
    f = a + b > 1
    a[f], b[f] = 1 - a[f], 1 - b[f]
    q = uv[t[k, 0]] * (1 - a - b)[:, None] + uv[t[k, 1]] * a[:, None] + uv[t[k, 2]] * b[:, None]
    h, w = mask.shape
    ok = mask[(np.floor(q[:, 1] * h).astype(int)) % h, (np.floor(q[:, 0] * w).astype(int)) % w]
    if ok.sum() < 3:
        return np.zeros((0, 3, 3)), np.zeros((0, 3, 2)), 0.0
    solid = A.sum() / 2 * ok.mean()
    i = np.flatnonzero(ok)[:most]
    k, q, a, b = k[i], q[i], a[i], b[i]
    P = v[t[k, 0]] + e1[k] * a[:, None] + e2[k] * b[:, None]
    M = N[k] / A[k][:, None]
    one = solid / len(i) * rng.uniform(.6, 1.4, len(i))                       # the surface of this leaf
    side = np.sqrt(2 * one / long)
    size = np.ptp(v, axis=0)
    ln = np.minimum(side * long, min(.5 * size.max(), longest))
    side = np.minimum(2 * one / ln, ln / 1.6)                                  # never broader than a leaf looks
    Z = np.array([0, 0, -1.0 if way == 'down' else 1.0])
    if way == 'card':
        d = rng.normal(size=(len(i), 3))
        d[:, 2] -= .3
    else:
        d = Z + rng.normal(size=(len(i), 3)) * (.06 if way == 'down' else .16)
        M = np.where((np.abs(M[:, 2]) > .8)[:, None], rng.normal(size=(len(i), 3)) * (1, 1, .1), M)
    M = M / (np.linalg.norm(M, axis=1)[:, None] + 1e-9)
    d = d - M * (d * M).sum(1)[:, None]
    d /= np.linalg.norm(d, axis=1)[:, None] + 1e-9
    s = np.cross(M, d)
    if way == 'up':                                                           # a blade grows out of the ground, not out of the middle of its card
        P[:, 2] = v[:, 2].min() + rng.random(len(i)) * .15 * size[2]
        ln = np.minimum(ln, size[2])
        side = np.minimum(2 * one / ln, ln / 3)
        P = P + d * ln[:, None] / 2
    r = rng.uniform(.25, .55, len(i))[:, None] * ln[:, None]                   # a kite cut in half: broad in its lower part, a point at the end
    T = np.stack([P - d * ln[:, None] / 2 - s * side[:, None] / 2 * 1, P - d * ln[:, None] / 2 + s * side[:, None] / 2 + d * r * (way == 'card'), P + d * ln[:, None] / 2], 1)
    j = rng.integers(0, 3, len(i))                                            # the place in the picture: a small piece round its own point, so the colours are the plant's
    c = np.array([[-.5, -.5], [.5, -.5], [0, .5]])[(np.arange(3)[None] + j[:, None]) % 3]
    U = q[:, None] + c * .03
    g = rng.random(len(i)) < .5                                               # BO7 may show one side only: half of the leaves look the other way
    T[g], U[g] = T[g][:, ::-1], U[g][:, ::-1]
    return T, U, float(np.sqrt(one.mean()))


def picture(src, to):
    """the plant's picture without holes: every see-through point gets the colour of the nearest leaf -> how solid it was"""
    im = np.asarray(Image.open(src).convert('RGBA')).copy()
    a = im[..., 3] / 255.
    if (a > .5).any():
        im = im[tuple(ndimage.distance_transform_edt(a <= .5, return_distances=False, return_indices=True))]
    im[..., 3] = 255
    Image.fromarray(im).save(to)
    return a


def write(path, parts, mats):
    """[(material, corners (n, 3, 3), uv (n, 3, 2))] -> glb in BO3 units, Z up, the way GrayWolf writes them (root cod_to_gltf)"""
    B, J = bytearray(), {'asset': {'version': '2.0', 'generator': 'bw_map_plants'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'name': 'cod_to_gltf', 'children': []}],
                         'meshes': [], 'materials': [], 'accessors': [], 'bufferViews': [], 'buffers': [{}]}

    def new(a, kind):
        while len(B) % 4:
            B.append(0)
        a = np.ascontiguousarray(a)
        J['bufferViews'].append({'buffer': 0, 'byteOffset': len(B), 'byteLength': a.nbytes})
        B.extend(a.tobytes())
        r = {'bufferView': len(J['bufferViews']) - 1, 'componentType': 5126 if a.dtype == np.float32 else 5125, 'count': len(a), 'type': kind}
        if kind == 'VEC3':
            r.update(min=a.min(0).tolist(), max=a.max(0).tolist())
        J['accessors'].append(r)
        return len(J['accessors']) - 1
    for m, P, U in parts:
        N = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        ln = np.linalg.norm(N, axis=1)
        e = np.linalg.norm(P - np.roll(P, 1, 1), axis=2).min(1)
        ok = (ln > .02) & (e > .02)                                            # the linker refuses a piece for one triangle without a surface
        P, U, N = P[ok], U[ok], N[ok] / ln[ok][:, None]
        X = np.concatenate([P, np.repeat(N[:, None], 3, 1), U], 2).reshape(-1, 8).astype('f4')
        _k, i, inv = np.unique(np.round(X * np.array([32] * 3 + [16] * 3 + [4096] * 2)), axis=0, return_index=True, return_inverse=True)
        X = X[i]
        J['meshes'].append({'name': m, 'primitives': [{'attributes': {'POSITION': new(X[:, :3], 'VEC3'), 'NORMAL': new(X[:, 3:6], 'VEC3'), 'TEXCOORD_0': new(X[:, 6:], 'VEC2')},
                                                       'indices': new(inv.ravel().astype(np.uint32), 'SCALAR'), 'material': len(J['materials'])}]})
        J['materials'].append({'name': m, 'pbrMetallicRoughness': {}})
        J['nodes'].append({'name': m, 'mesh': len(J['meshes']) - 1})
        J['nodes'][0]['children'].append(len(J['nodes']) - 1)
    while len(B) % 4:
        B.append(0)
    J['buffers'][0]['byteLength'] = len(B)
    t = json.dumps(J).encode()
    t += b' ' * (-len(t) % 4)
    with open(path + '.part', 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 28 + len(t) + len(B)) + struct.pack('<I4s', len(t), b'JSON') + t + struct.pack('<I4s', len(B), b'BIN\0') + B)
    os.replace(path + '.part', path)
    with open(path[:-4] + '.materials.json', 'w', encoding='utf-8') as f:
        json.dump({'materials': mats}, f)


def make(name, glb, out, box, plan=None, log=print):
    """-> {'glb', 'box', 'tris', 'kinds'} or None when the map has no plan"""
    import bo3_map_room_to_ff as R
    plan = PLAN.get(name) if plan is None else plan
    if not plan:
        return None
    mp = R.Map(glb)
    par = R.GT.parent_map(mp.j)
    pics = os.path.join(out, 'pictures')
    os.makedirs(pics, exist_ok=True)
    lo, hi = np.array(box[:2], float), np.array(box[2:], float)
    which, kinds, mats, parts, stat = {}, {}, {}, {}, {}
    for ni, nd in enumerate(mp.j['nodes']):
        if 'mesh' not in nd:
            continue
        M = None
        for qi, q in enumerate(mp.j['meshes'][nd['mesh']]['primitives']):
            nm = mp.j['materials'][q['material']]['name']
            if nm not in which:
                m = mp.mats.get(nm) or {}
                which[nm] = next((p for p in plan if p[0] in nm), None) if m.get('alpha') == 'cutout' and 'decal' not in nm and (m.get('albedo') or {}).get('path') else None
            row = which[nm]
            if not row:
                continue
            if M is None:
                M = R.cod_matrix(mp.j, ni, par)
            if (M[:2, 3] < lo).any() or (M[:2, 3] > hi).any():
                continue
            if nm not in mats:
                src = mp.img(mp.mats[nm]['albedo']['path'])
                if not src:
                    which[nm] = None
                    continue
                own = re.sub('(?i)_?cutout', '', nm) + '_cut'
                to = os.path.join(pics, own + '.png')
                a = picture(src, to)
                mats[nm] = (own, a > .5, None,
                            {**{k: v for k, v in mp.mats[nm].items() if k not in ('alpha_map', 'alpha_cutoff', 'normal', 'sources')}, 'name': own, 'alpha': 'opaque', 'albedo': {'path': to}})
            own, S, _x, _m = mats[nm]
            k = nd['mesh'], qi
            if k not in kinds:
                v, _n, uv, t, _x = R.prim(mp, q, 0, np.eye(4), {}, with_extras=True)
                kinds[k] = plant(v.astype(float), uv.astype(float), t, S, row[1], row[2], row[3], np.random.default_rng(k[0] * 7 + qi), next((x for n, x in LONGEST.items() if n in nm), 1e9))
            P, U, s = kinds[k]
            if not len(P):
                continue
            A = M[:3, :3]
            P = P @ A.T + M[:3, 3]
            if np.linalg.det(A) < 0:
                P, U = P[:, ::-1], U[:, ::-1]
            parts.setdefault(own, []).append((P, U))
            r = stat.setdefault(nm, [0, 0, 0.0])
            r[0] += 1
            r[1] += len(P)
            r[2] = max(r[2], round(s, 2))
    L = [(m, np.concatenate([p for p, _u in l]), np.concatenate([u for _p, u in l])) for m, l in sorted(parts.items())]
    if not L:
        return None
    to = os.path.join(out, 'plants.glb')
    write(to, L, [mats[nm][3] for nm in mats if any(m == mats[nm][0] for m, _p, _u in L)])
    A = np.concatenate([p.reshape(-1, 3) for _m, p, _u in L])
    d = {'glb': to, 'box': [int(v) for v in (*np.floor(A.min(0) - 8), *np.ceil(A.max(0) + 8))], 'tris': int(sum(len(p) for _m, p, _u in L)),
         'kinds': {k: {'plants': v[0], 'triangles': v[1], 'leaf_inches': v[2]} for k, v in stat.items()}}
    with open(os.path.join(out, 'plants.json'), 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1)
    log('plants: %d triangles, %d plants of %d kinds' % (d['tris'], sum(v[0] for v in stat.values()), len(stat)))
    return d


if __name__ == '__main__':
    import bo3_own_map as O
    n_, o_ = sys.argv[1:3]
    r_ = json.load(open(sys.argv[3], encoding='utf-8')) if len(sys.argv) > 3 else None
    b_ = r_['floor_box'] if r_ else None
    print(json.dumps(make(n_, O.glb_of(n_), o_, (b_[0] - 1200, b_[1] - 1200, b_[3] + 1200, b_[4] + 1200) if b_ else (-1e9, -1e9, 1e9, 1e9)), indent=1))
