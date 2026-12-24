"""Four Empire at War figures in long robes (490 Prince Xizor, 491 Dark Side Adept, 496 Emperor Palpatine, 497 Obi-Wan). Robe, cloak and front cloth lay in wrong places and hung
on arms and single shins; body_make_zmore.py worked out from the original game models where every corner belongs (SRC). Here the cloth gets soft weights: chest and back
above the belt, seat, thighs and shins below, by one rule for all layers, so they keep their order in a step."""
import numpy as np
import body_tools as T
from body_fix_rest import smooth
from body_fix_swtor import _finer
SRC = T.DATA + '/zmore/'
SPINE, LEGS = ('j_mainroot', 'j_spinelower', 'j_spineupper', 'j_spine4'), ('j_hip_le', 'j_hip_ri', 'j_knee_le', 'j_knee_ri')


def cloth(p, wide):
    """how much of each bone (SPINE + LEGS) a place of trunk or robe follows"""
    y, z = p[:, 1], p[:, 2]; a, b, c = smooth(z, 100, 114), smooth(z, 108, 128), smooth(z, 120, 144); hip, knee, s = smooth(-z, -100, -58), smooth(-z, -66, -24), smooth(y / (wide + 50 * smooth(p[:, 0], 12, 38)), -1, 1); h = 1 - hip
    return np.column_stack([h * (1 - a), h * a * (1 - b), h * a * b * (1 - c), h * a * b * c, hip * (1 - knee) * s, hip * (1 - knee) * (1 - s), hip * knee * s, hip * knee * (1 - s)])


def dress(m, bones, share, wide):
    """share: per corner how much trunk, left and right upper arm (left and right foot); its weights from its place"""
    names = [b[0] for b in bones]; on = share.sum(1) > .99; W = np.zeros((len(share), len(names))); col = lambda n: names.index(n); C = cloth(m['vp'], wide) * share[:, :1]
    for j, n in enumerate(SPINE + LEGS):
        W[:, col(n)] += C[:, j]
    for j, n in enumerate(('j_shoulder_le', 'j_shoulder_ri', 'j_ankle_le', 'j_ankle_ri')[:share.shape[1] - 1], 1):
        W[:, col(n)] += share[:, j]
    wb, wv = T.weights(m); k = max(4, wb.shape[1]); o = np.argsort(-W, axis=1)[:, :k]
    wb, wv = np.pad(wb, ((0, 0), (0, k - wb.shape[1]))), np.pad(wv, ((0, 0), (0, k - wv.shape[1]))); wb[on], wv[on] = o[on], np.take_along_axis(W, o, 1)[on]; T.set_weights(m, wb, wv)


def load(parts, h):
    d, m = np.load(SRC + '%d.npz' % h['idx']), parts[0][1][0]; assert len(m['vp']) == int(d['count']), 'another body than expected'
    m['vp'], m['vn'] = np.array(d['vp'], float), np.array(d['vn'], float); return d, m, parts[0][0]


def robe(parts, h, book):
    """491, 496, 497: robe, cloak, shoulders"""
    d, m, bones = load(parts, h); y, z = m['vp'][:, 1], m['vp'][:, 2]; shoe, a = np.isin(d['piece'], (2, 3)), smooth(z, 9, 20); share = np.column_stack([np.where(shoe, a, d['share'][:, 0]), d['share'][:, 1:], shoe * (1 - a) * (y > 0), shoe * (1 - a) * (y <= 0)])      # the hidden shafts of the shoes go with the robe over them
    dress(m, bones, share, 18); f = np.asarray(m['f']).copy(); k = d['hole']; old = f[k].reshape(-1); n = len(share); wb, wv = T.weights(m)
    f[k] = n + np.arange(len(old)).reshape(-1, 3); m.update(vp=np.vstack([m['vp'], m['vp'][old]]), vn=np.vstack([m['vn'], m['vn'][old]]), u0=np.vstack([m['u0'], d['hole_uv'].reshape(-1, 2)]).astype('f4'), f=f)      # the shirt in the arm holes of the cloak
    T.set_weights(m, np.vstack([wb, wb[old]]), np.vstack([wv, wv[old]])); share = np.vstack([share, share[old]])
    _p, share = _finer(m, m['vp'].copy(), share, [120.], 9.); dress(m, bones, share, 18); T.keep(m, m['f'])
    return parts


def xizor(parts, h, book):
    """490: robe, front cloth, trousers and the sash over his arms"""
    d, m, bones = load(parts, h); body = (d['piece'] == 2) & (d['legs'] | (d['share'][:, 0] > 0)); f = np.asarray(m['f']); z = m['vp'][f][..., 2]; gone = body[f].all(1) & (z.max(1) < 108) & (z.max(1) > 62)
    gone |= (body & d['legs'])[f].any(1) & (z.max(1) > 62); m['f'] = f[~gone]; names = [b[0] for b in bones]; X = np.column_stack([d['share'], d['legs'], d['hang']]).astype(float); dress(m, bones, X[:, :3], 14)
    _p, X = _finer(m, m['vp'].copy(), X, [120.], 9.); dress(m, bones, X[:, :3], 14); p = m['vp']; wb, wv = T.weights(m); s = p[:, 1] > 0
    for on, pairs in ((X[:, 4] > 0, [(('j_elbow_le', 'j_elbow_ri'), 1 - .75 * smooth(X[:, 4], 0, .6)), (('j_mainroot',) * 2, .75 * smooth(X[:, 4], 0, .6))]),      # the sash falls from the fore arm wherever that goes
                      (X[:, 3] > 0, [(('j_hip_le', 'j_hip_ri'), 1 - smooth(-p[:, 2], -66, -24)), (('j_knee_le', 'j_knee_ri'), smooth(-p[:, 2], -66, -24))])):
        wv[on] = 0
        for j, ((a, b), v) in enumerate(pairs):
            wb[on, j], wv[on, j] = np.where(s, names.index(a), names.index(b))[on], v[on]
    T.set_weights(m, wb, wv); T.keep(m, m['f'])
    return parts


FIX = {490: xizor, 491: robe, 496: robe, 497: robe}
