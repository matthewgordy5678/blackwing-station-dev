r"""bo3_view_pose.py (12-04): BO3's own first-person hands holding a BO3 gun, exactly as BO3 shows it, as one still model in front of the eye.

BO3 keeps the hold of each gun in its first-person moves (vm_*_idle, vm_*_reload ...). They come out of the owner's own BO3 (GrayWolf). The hands,
the gun and its magazine are put in the pose of one picture of that move and baked. Place: 0 0 0 = the eye, x = forward, y = left, z = up, in inches.
Used by bo3_weapon_pack.py. Only reads the game.

  py -3.12 tools\bo3_view_pose.py t7_zmb_thundergun vm_thunder_gun_idle out.png [frame]      a picture of the hold"""
import functools
import os, struct, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_character_to_ff as CH
import custom_ff_core as C

HANDS = 'c_zom_der_dempsey_viewhands'
FOV = 65.0                                                                    # BO3's first-person models are drawn with this


def curves(path):
    """a .cast move -> {bone: {'rq'|'tx'|'ty'|'tz': (frames, values)}}, last frame"""
    with open(path, 'rb') as f:
        d = f.read()
    if d[:4] != b'cast':
        raise C.BadInput('not a cast file: ' + path)
    out, last = {}, 0

    def node(p):
        nonlocal last
        nid, size, _h, np_, nk = struct.unpack_from('<4sIQII', d, p)
        q, pr = p + 24, {}
        for _ in range(np_):
            t, nl, c = struct.unpack_from('<2sHI', d, q)
            q += 8
            n = d[q:q + nl].decode()
            q += nl
            if t[:1] == b's':
                z = d.index(b'\0', q)
                pr[n], q = d[q:z].decode(), z + 1
            else:
                k, dt = CH.RT[t]
                a = np.frombuffer(d, dt, c * k, q)
                pr[n], q = (a.reshape(-1, k) if k > 1 else a), q + a.nbytes
        if nid == b'curv':
            out.setdefault(pr['nn'].lower(), {})[pr['kp']] = (pr['kb'].astype(float), pr['kv'].astype(float), pr.get('m', 'absolute'))
            last = max(last, int(pr['kb'].max()))
        for _ in range(nk):
            q = node(q)
        return p + size
    node(16)
    return out, last


def at(c, f):
    """the value of a curve at frame f"""
    k, v = c[0], c[1]
    i = int(np.clip(np.searchsorted(k, f, 'right') - 1, 0, len(k) - 1))
    if i >= len(k) - 1 or f <= k[0]:
        return v[i if f > k[0] else 0]
    t = (f - k[i]) / (k[i + 1] - k[i])
    a, b = v[i], v[i + 1]
    if np.ndim(a):
        b = b if a @ b >= 0 else -b
        r = a + (b - a) * t
        return r / np.linalg.norm(r)
    return a + (b - a) * t


def mat(p, q):
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = CH.rot(q), p
    return M


def posed(bones, move, f, root=None, skip=()):
    """world matrices of a skeleton in the move's frame f"""
    W = []
    for n, par, _w, lp, lr, _m in bones:
        c, p, q = move.get(n, {}) if n not in skip else {}, np.array(lp, float), np.array(lr, float)
        for i, k in enumerate(('tx', 'ty', 'tz')):
            if k in c:
                p[i] = at(c[k], f) + (lp[i] if c[k][2] == 'relative' else 0)
        if 'rq' in c:
            q = at(c['rq'], f)
        M = mat(p, q)
        W.append(W[par] @ M if par >= 0 else (root @ M if root is not None else M))
    return W


def bent(bones, meshes, W):
    """-> [(places, normals, uv, faces, material)] in the pose W"""
    S = np.array([w @ np.linalg.inv(b[5]) for w, b in zip(W, bones)])
    out = []
    for m in meshes:
        p, n = m['vp'].astype(float).reshape(-1, 3), m['vn'].astype(float).reshape(-1, 3)
        if 'wb' in m and len(m['wb']):
            k = len(m['wb']) // len(p)
            b, w = m['wb'].reshape(len(p), k).astype(int), m['wv'].reshape(len(p), k).astype(float)
            w = w / np.maximum(w.sum(1, keepdims=True), 1e-9)
            M = np.einsum('vk,vkij->vij', w, S[b])
        else:
            M = np.repeat(S[:1], len(p), 0)
        p = np.einsum('vij,vj->vi', M[:, :3, :3], p) + M[:, :3, 3]
        n = np.einsum('vij,vj->vi', M[:, :3, :3], n)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        out.append((p, n, m['u0'].reshape(-1, 2), m['f'].copy(), m['m']))
    return out


def charts(n, f):
    """the number of the picture piece (all that hangs together) of every point"""
    c = np.arange(n)
    while True:
        low = c[f].min(1)
        d = c.copy()
        for k in range(3):
            np.minimum.at(d, f[:, k], low)
        d = d[d]
        if (d == c).all():
            return c
        c = d


def nearest(there, want):
    """for every row of want the number of the nearest row of there. With scipy in a blink and with little memory (12-23: 76 MB at a time was too much on a busy PC)"""
    try:
        from scipy.spatial import cKDTree
        d, i = cKDTree(there).query(want, k=min(8, len(there)))
        d, i = d.reshape(len(want), -1), i.reshape(len(want), -1)
        return np.where(d <= d[:, :1] + 1e-7, i, len(there)).min(1)               # several on one place: the first one, as before
    except ImportError:
        return np.concatenate([((want[a:a + 128, None] - there[None]) ** 2).sum(2).argmin(1) for a in range(0, len(want), 128)])


def fewer(m, keep):
    """a mesh of a cast with only that part of its triangles. Places and bones are old ones. Points on one place count as one point,
    so the body does not tear open where two pieces of the picture meet (that gave holes in the first walking zombie, live 12-04)"""
    try:
        import fast_simplification as FS
    except ImportError:
        return m                                                                # works without it, the guns are only bigger
    p, f = m['vp'].astype(np.float64).reshape(-1, 3), m['f'].reshape(-1, 3).astype(np.int64)
    if keep >= 1 or len(f) < 300:
        return m
    _r, rep, weld = np.unique(np.round(p, 4), axis=0, return_index=True, return_inverse=True)
    weld, w = weld.ravel(), p[rep]
    wf = weld[f]
    ok = (wf[:, 0] != wf[:, 1]) & (wf[:, 1] != wf[:, 2]) & (wf[:, 0] != wf[:, 2])
    wf, f0 = wf[ok], f[ok]
    _p, _f, c = FS.simplify(w, wf, 1 - keep, return_collapses=True)
    q, g, to = FS.replay_simplification(w, wf, c)
    q, g, to = np.asarray(q), np.asarray(g).reshape(-1, 3), np.asarray(to)
    d = np.linalg.norm(w - q[np.clip(to, 0, len(q) - 1)], axis=1)
    o = np.lexsort((d, to))
    o = o[(to[o] >= 0) & (to[o] < len(q))]
    n, i = np.unique(to[o], return_index=True)
    old = np.full(len(q), -1)
    old[n] = o[i]                                                               # new point -> the nearest of the old places that went into it
    g = old[g[(old[g] >= 0).all(1)]]
    g = g[(g[:, 0] != g[:, 1]) & (g[:, 1] != g[:, 2]) & (g[:, 0] != g[:, 2])]
    # the picture piece of a triangle is the one of the nearest old triangle
    ch = charts(len(p), f0)
    mid, want = p[f0].mean(1), w[g].mean(1)
    nrm = lambda a: np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0])
    unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)
    n0, n1, piece = unit(nrm(p[f0])), unit(nrm(w[g])), np.zeros(len(g), np.int64)
    size = np.linalg.norm(p.max(0) - p.min(0))
    turn = size * .01 / 2 ** .5                                                 # for two directions of length 1: 1 - a.b = |a - b|^2 / 2, so this is a nearest place in 6 numbers
    piece[:] = ch[f0[nearest(np.hstack([mid, n0 * turn]), np.hstack([want, n1 * turn])), 0]]
    corner = np.stack([g.ravel(), np.repeat(piece, 3)], 1)
    pair, g = np.unique(corner, axis=0, return_inverse=True)
    src = np.zeros(len(pair), np.int64)                                         # whose picture place and light direction a point takes
    for k in np.unique(pair[:, 1]):
        mine, pts = np.where(pair[:, 1] == k)[0], np.where(ch == k)[0]
        src[mine] = pts[nearest(p[pts], w[pair[mine, 0]])]
    at, out = rep[pair[:, 0]], dict(m)
    for k in ('vp', 'vn', 'u0', 'wb', 'wv'):
        if k in m and len(m[k]):
            out[k] = m[k].reshape(len(p), -1)[src if k in ('vn', 'u0') else at].ravel()
    out['f'] = g.reshape(-1, 3)
    return out


@functools.lru_cache(maxsize=12)
def lighter(folder, keep):
    """a model with only that part of its triangles, worked out once: the hands are the same for every gun, a gun is the same in all its poses (12-23: 17 times the same work before)"""
    from bo3_weapon_pack import cast_of
    b, m = CH.read(cast_of(folder))
    return b, [fewer(x, keep) for x in m]


def hold(hands, gun, move, f=0, mag=None, keep=(1, 1)):
    """hands, gun, mag = folders of models, move = (curves, last) -> ([(places in inches, normals, uv, faces, material, folder)], {bone: matrix})"""
    mv, out, where = move[0], [], {}
    hb, hm = lighter(hands, keep[0])
    W = posed(hb, mv, f)
    where.update({b[0]: w for b, w in zip(hb, W)})
    out += [x + (hands,) for x in bent(hb, hm, W)]
    gb, gm = lighter(gun, keep[1])
    G = posed(gb, mv, f, where['tag_weapon_right'], skip=(gb[0][0],) if gb[0][0] in ('tag_weapon', 'tag_weapon_right') else ())
    where.update({b[0]: w for b, w in zip(gb, G) if b[0] not in where})
    out += [x + (gun,) for x in bent(gb, gm, G)]
    if mag:
        for k in ('tag_clip', 'tag_mag', 'tag_clip_animate', 'tag_mag_animate', 'tag_fastmag'):
            if k in where:
                mb, mm = lighter(mag, keep[1])
                out += [x + (mag,) for x in bent(mb, mm, posed(mb, {}, 0, where[k]))]
                break
    return [(p / 2.54, n, u, fa, m, d) for p, n, u, fa, m, d in out], where


def picture(parts, path, w=1280, h=720, fov=FOV, colour=None):
    """a simple drawing of what the player sees (no game light)"""
    from PIL import Image, ImageDraw
    k = (w / 2) / np.tan(np.radians(fov * .5) * 1) * .75 * (16 / 9) / (w / h)        # Call of Duty's fov is for 4:3
    T = []
    for i, (p, n, u, f, m, _d) in enumerate(parts):
        q = p[f]
        ok = (q[..., 0] > .5).all(1)
        q, nn = q[ok], n[f[ok]].mean(1)
        c = colour(m, u[f[ok]].mean(1), _d) if colour else np.full((len(q), 3), [(200, 170, 140), (120, 130, 150)][m.find('hand') < 0])
        s = .35 + .65 * np.clip(nn @ np.array([-.45, .35, .82]), 0, 1)
        x, y = w / 2 - q[..., 1] / q[..., 0] * k, h / 2 - q[..., 2] / q[..., 0] * k
        T += list(zip(-q[..., 0].mean(1), np.stack([x, y], -1).reshape(-1, 6).tolist(), np.clip(c * s[:, None], 0, 255).astype(int).tolist()))
    T.sort(key=lambda t: t[0])
    im = Image.new('RGB', (w, h), (58, 66, 78))
    d = ImageDraw.Draw(im)
    for _z, p, c in T:
        d.polygon(p, fill=tuple(c))
    im.save(path)


if __name__ == '__main__':
    import bo3_fetch as F
    s = F.Source()
    try:
        g, mv = sys.argv[1:3]
        move = curves(s.move(mv))
        parts, _w = hold(s.model(HANDS), s.model('wpn_%s_view' % g), move, float(sys.argv[4]) if len(sys.argv) > 4 else 0)
        picture(parts, sys.argv[3])
        print('frames', move[1])
    finally:
        s.close()
