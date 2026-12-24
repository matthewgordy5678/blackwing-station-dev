"""How our own characters get onto BO7's body: a better way from BO3's player bones to BO7's (used by own_character.py since 2026-12-22). All 714 heroes stand on the same BO3 player skeleton, which
is nearly BO7's; only the pivots inside the chest lie elsewhere (BO3 j_spine4 124.9 cm, BO7 133.4). The old way moved every part by the distance of its
own pivot: the chest went 8.5 cm up while the head stayed, so collars rose over the head and necks vanished; feet went 3.4 cm into the floor.
Here each part goes where it belongs on the body: chest, neck and head move together by about 1 to 2 cm, arms and legs are stretched along the bone so
they end exactly on BO7's elbow, wrist and knee, soles stay on the floor. Hands and fingers stay as they were (own_character's palm fit).

sound(): what the linker refuses. repair(): faults of single heroes, by game (hero_repairs/body_fix_*.py): sleeves like wings, floating arms, missing hands, black sheets for hair, LEGO faces.
Their prepared data lies in F:/Blackwing_Projects/HeroBodies (BW_HERO_DATA). A hero whose data is missing is refused, never made with the old fault."""
import glob, importlib, json, os, sys
import numpy as np
REPAIRS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hero_repairs')

# source joint -> where this place of the body goes, as a move in cm (x forward, y left, z up)
MOVE = {'j_mainroot': (.4, 0, 2.2), 'j_spinelower': (0, 0, 2.0), 'j_spineupper': (-.4, 0, 1.8), 'j_spine4': (-.8, 0, 1.5), 'j_neck': (-1.3, 0, .8), 'j_head': (-1.6, 0, .3),
        'j_clavicle_le': (-.4, -.4, 1.6), 'j_clavicle_ri': (-.4, .4, 1.6)}
SHOULDER_DOWN, SOLE = np.array([0, 0, -2.2]), {'le': (2.4, .4, 0), 'ri': (2.4, 1.1, 0)}
STAND = {'j_mainroot': (-3.2, 0, 94.6), 'j_spine4': (-1.9, 0, 124.9), 'j_neck': (-.4, 0, 154.9), 'j_head': (.7, 0, 163.9), 'j_wrist_le': (26.9, 46.3, 113.8), 'j_ankle_ri': (-11.1, -12.7, 12.1)}


def fits(bones):
    d = {b[0]: b[2] for b in bones}
    return all(n in d and np.abs(d[n] - np.array(p)).max() < .3 for n, p in STAND.items())


def along(a, b, a7, b7, turn):
    """turn and stretch along the bone: a goes to a7 and b to b7"""
    d, e = b - a, b7 - a7
    R, u = turn(d, e), d / np.linalg.norm(d)
    M = R @ (np.eye(3) + (np.linalg.norm(e) / np.linalg.norm(d) - 1) * np.outer(u, u))
    return M, a7 - M @ a


def retarget(bones, skel, old, turn):
    rt = old(bones, skel)
    if not fits(bones):
        return rt
    p3, p7 = {b[0]: b[2] for b in bones}, {b['name']: np.array(b['wp'], float) for b in skel}
    to = {n: (np.eye(3), np.array(m, float)) for n, m in MOVE.items()}
    for s in ('le', 'ri'):
        S, E, W, H, K, A = (n + s for n in ('j_shoulder_', 'j_elbow_', 'j_wrist_', 'j_hip_', 'j_knee_', 'j_ankle_'))
        foot = np.array(SOLE[s], float)
        to[S] = along(p3[S], p3[E], p7[S] + SHOULDER_DOWN, p7[E], turn)
        to[E] = along(p3[E], p3[W], p7[E], p7[W], turn)
        to[H] = along(p3[H], p3[K], p7[H], p7[K], turn)
        to[K] = along(p3[K], p3[A], p7[K], p3[A] + foot, turn)
        to[A] = to['j_ball_' + s] = (np.eye(3), foot)
        to['j_shouldertwist_' + s], to['j_hiptwist_' + s] = to[S], to[H]
    to['j_helmet'] = to['tag_eye'] = to['j_head']
    name = [b['name'] for b in skel]
    return [(r[0],) + to[name[r[0]]] if name[r[0]] in to else r for r in rt]


_FIX, _RIGHT = {}, {}


def repairs():
    """{hero number: [functions]}, in the order of the file names (cut before rest)"""
    if not _FIX:
        if REPAIRS not in sys.path:
            sys.path.append(REPAIRS)
        found = sorted(glob.glob(os.path.join(REPAIRS, 'body_fix_*.py')))
        if len(found) < 11:                                                     # a program file (EXE) without them would make the old faults again
            raise ValueError('The repairs of the characters are missing: %s' % REPAIRS)
        for p in found:
            for i, f in importlib.import_module(os.path.basename(p)[:-3]).FIX.items():
                _FIX.setdefault(i, []).append(f)
    return _FIX


def repair(parts, h, book):
    for f in repairs().get(h['idx'], ()):
        parts = f(parts, h, book)
    for bones, meshes, _mat in parts:
        soles(bones, meshes)
    return parts


def soles(bones, meshes):
    """every foot onto the floor: 250 of 715 heroes stood 1 to 5 cm over it or 1 to 14 cm in it. The foot keeps its form, the shin gets that much longer or
    shorter. Left and right on their own. Droids without feet and LEGO figures (own bones) are left alone"""
    if not fits(bones):
        return
    at = {b[0]: b[2][2] for b in bones}; todo = [m for m in meshes if 'on_bo7' not in m]
    for s in ('_le', '_ri'):
        top, knee = at['j_ankle' + s], at['j_knee' + s]; of = lambda *n: [i for i, b in enumerate(bones) if b[0].startswith(n) and b[0].endswith(s)]
        foot, shin, part = of('j_ankle', 'j_ball'), of('j_knee', 'j_ankle', 'j_ball'), []
        for m in todo:
            n = len(m['vp']); wb, wv = np.asarray(m['wb']).reshape(n, -1), np.asarray(m['wv'], float).reshape(n, -1)
            part.append(((wv * np.isin(wb, foot)).sum(1), (wv * np.isin(wb, shin)).sum(1)))
        low = min((float(np.asarray(m['vp'])[a > .5, 2].min()) for m, (a, _b) in zip(todo, part) if (a > .5).any()), default=0)
        if .3 < abs(low) < 16:
            for m, (_a, b) in zip(todo, part):
                v = np.array(m['vp'], float); v[:, 2] -= low * b * np.clip((knee - v[:, 2]) / (knee - top), 0, 1); m['vp'] = v


def sound(p, n, u, f):
    """what the linker refuses, out of the original files: faces without area, normals of length zero ([BO7_NORMAL_INVALID], twelve heroes), picture
    places that are no numbers (Bossk) or far from 0. -> (normals, picture places, faces)"""
    p, n, u, f = p.astype(float), n.astype(float).copy(), np.asarray(u, float).copy(), np.asarray(f)
    c = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]); keep = np.linalg.norm(c, axis=1) > 1e-9; f, c = f[keep], c[keep]
    bad = ~(np.linalg.norm(n, axis=1) > .5)                                    # also catches "not a number"
    if bad.any():
        s = np.zeros_like(n)
        for k in range(3):
            np.add.at(s, f[:, k], c)
        n[bad] = s[bad]; still = ~(np.linalg.norm(n, axis=1) > 1e-9); n[still] = (0, 0, 1)
        n[bad] /= np.linalg.norm(n[bad], axis=1)[:, None]
    u[~(np.abs(u) < 1000).all(1)] = 0
    if len(f) and np.abs(u).max() > 4:                                         # far away from 0 the picture gets coarse: whole pieces go back by whole pictures
        w = np.arange(len(p))
        while True:
            lo = w[f].min(1); q = w.copy()
            for k in range(3):
                np.minimum.at(q, f[:, k], lo)
            q = np.minimum(q, q[q])
            if (q == w).all():
                break
            w = q
        low, high = np.full_like(u, 1e9), np.full_like(u, -1e9); np.minimum.at(low, w, u); np.maximum.at(high, w, u)
        u -= np.floor((low + high) / 2)[w]
    return n.astype('f4'), u.astype('f4'), f


def colours(rows):
    """flat colours of six heroes were linear light and far too dark: the right ones, where the picture is still that dark one"""
    from PIL import Image
    if not _RIGHT:
        with open(os.path.join(REPAIRS, 'colours.json'), encoding='utf-8') as f:
            _RIGHT.update({r['material']: r for r in json.load(f)})
    for r in rows:
        x = _RIGHT.get(r['name'])
        if x:
            with Image.open(r['albedo']['path']) as im:
                a, size = np.asarray(im.convert('RGB')).reshape(-1, 3), im.size
            if np.abs(a - np.array(x['was'], int)).max() <= 2:
                Image.new('RGBA', size, tuple(x['right']) + (255,)).save(r['albedo']['path'])
