"""Four last single repairs (loaded after all other body_fix files). What the original files had to say was worked out by body_make_zmisc.py and lies in SRC."""
import numpy as np
from PIL import Image
import body_tools as T
SRC = T.DATA + '/zmisc/'


def named(parts, end):
    """(number of the part, mesh) with this end of the material name"""
    return next((i, m) for i, (_b, ms, _f) in enumerate(parts) for m in ms if m['m'].endswith(end))


def with_pictures(parts, i, book, pictures, normal=None):
    """the part's own material function, but other pictures; normal = a relief picture in the same places"""
    old, new = parts[i][2], T.painted(book, pictures); mine = {k.lower() for k in pictures}

    def f(name, own, tex):
        if name.lower() not in mine:
            return old(name, own, tex) if old else T.O.material(book, name, own, tex)
        row = new(name, own, tex)
        if normal:
            p = T.os.path.join(tex, own + '_n.png'); Image.open(normal).convert('RGBA').resize(Image.open(row[1]['albedo']).size, Image.LANCZOS).save(p); row[0]['normal']['path'] = row[1]['normal'] = p
        return row
    parts[i] = (parts[i][0], parts[i][1], f)


def droid(parts, h, book):
    """593: its panel lines, grooves and machinery are only in the relief picture, which nobody had used; the two black slots are antennas on see-through cards"""
    d = np.load(SRC + 'sentry.npz'); m = parts[0][1][0]; assert len(parts[0][1]) == 1 and len(m['vp']) == int(d['n']), 'another body than expected'
    wb, wv = T.weights(m); by, n = d['by'], len(m['vp']); M = np.linalg.lstsq(np.column_stack([d['old'], np.ones(n)]), m['vp'], rcond=None)[0]; assert np.abs(np.column_stack([d['old'], np.ones(n)]) @ M - m['vp']).max() < .1
    new = T.mesh(m['m'], np.vstack([m['vp'], np.column_stack([d['vp'], np.ones(len(by))]) @ M]), np.vstack([m['vn'], m['vn'][by]]), np.vstack([m['u0'], d['uv']]), np.vstack([d['keep'], d['f'] + n]), np.vstack([wb, wb[by]]), np.vstack([wv, wv[by]]))
    parts[0][1][0] = T.keep(new, new['f']); with_pictures(parts, 0, book, {m['m']: SRC + 'sentry_c.png'}, SRC + 'sentry_n.png')
    return parts


def holster(parts, h, book):
    """408: what stuck out at the hip was no boot: the holster under the cape hung half on the hip and half on the thigh and broke. Now it hangs on the belt as one piece; the flaps of the trouser pockets go with the cloth below"""
    m = named(parts, 'gleb_01_body_mat')[1]; names = [b[0] for b in parts[0][0]]; v, f = np.array(m['vp'], float), np.asarray(m['f']); pc = T.pieces(m); wb, wv = T.weights(m); wb, wv = wb.copy(), wv.copy(); done = [0, 0]
    big = np.unique(f[pc == np.bincount(pc).argmax()])
    for c in np.unique(pc):
        i = np.unique(f[pc == c]); lo, hi = v[i].min(0), v[i].max(0)
        if lo[1] > 17 and hi[1] < 37 and lo[2] > 68 and hi[2] < 113 and hi[0] < 12:                          # holster, its strap, buckle and rivets on the left hip
            wb[i], wv[i] = 0, 0; wb[i, 0], wv[i, 0] = names.index('j_mainroot'), .8; wb[i, 1], wv[i, 1] = names.index('j_hip_le'), .2; done[0] += 1
            v[i, 1] += .06 * np.maximum(105 - v[i, 2], 0)                                                       # a little away from the thigh, or the lifted leg comes through
        elif lo[0] > 6 and hi[2] < 93 and lo[2] > 76 and 5 < abs(v[i, 1].mean()) < 27:                       # pocket flaps
            q = i; near = [big[np.argmin(np.linalg.norm(v[big] - v[j], axis=1))] for j in q]; W = np.zeros(len(names)); np.add.at(W, wb[near], wv[near] / len(q)); o = np.argsort(-W)[:wb.shape[1]]      # one weight, or it crumples
            wb[i], wv[i] = o, W[o] / W[o].sum(); done[1] += 1
    assert done[0] >= 3 and done[1] == 2, 'another body than expected %r' % done; m['vp'] = v
    T.set_weights(m, wb, wv)
    return parts


def lashes(parts, h, book):
    """273: the black edges of the lash cards covered the eyes: now hair by hair, in the tone thin lashes have on skin. The eyeballs stay"""
    d = np.load(SRC + 'leia.npz'); i, m = named(parts, 'leiac'); u, f = np.asarray(m['u0']), np.asarray(m['f']); f = f[u[f][..., 1].max(1) < -.84]; head = [b[0] for b in parts[i][0]].index('j_head'); T.keep(m, f)
    n, wb, wv = len(m['vp']), *T.weights(m); k = len(d['vp']); assert n and (T.main_bone(m) == head).mean() > .9
    new = T.mesh(m['m'], np.vstack([m['vp'], d['vp']]), np.vstack([m['vn'], d['vn']]), np.vstack([m['u0'], d['uv']]), np.vstack([m['f'], d['f'] + n]), np.vstack([wb, np.zeros((k, wb.shape[1]), int) + head]), np.vstack([wv, np.eye(wb.shape[1])[np.zeros(k, int)]]))
    parts[i][1][[x is m for x in parts[i][1]].index(True)] = new; with_pictures(parts, i, book, {m['m']: SRC + 'leia_eyes_c.png'})
    return parts


BACK = (-3.3, 0, -.7)


def face(parts, h, book):
    """577: eyeballs, teeth and the lining of the mouth stood 1 to 3 cm in front of the face; under them it has eyelids and a nearly closed mouth. The eyes are dark in the original too"""
    d = np.load(SRC + 'nikto.npz'); m = named(parts, 'heads_nikto_01')[1]; assert len(m['vp']) == int(d['n']), 'another body than expected'; v = np.array(m['vp'], float)
    v += d['move']
    v[d['teeth']] += BACK; m['vp'] = v; T.keep(m, d['keep'])
    return parts


FIX = {593: droid, 408: holster, 273: lashes, 577: face}
