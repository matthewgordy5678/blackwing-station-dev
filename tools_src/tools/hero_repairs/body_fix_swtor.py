"""Star Wars: The Old Republic heroes. The faults came from the way the BO3 project read the original game files; the originals are still on D: and
body_make_swtor.py made from them what is loaded here (F:/Blackwing_Projects/HeroBodies/swtor):
  eyes drawn nearly black, black skin under open gloves and shirts, bracelets with a black sheet, raised and lying hood worn at once with the hair
  through it, droids with joints of another skeleton (hands in the air), the wookiee's fur drawn with the eye picture,
  hair, head tails and capes hanging on the hip bone."""
import json, os
import numpy as np
from PIL import Image
import body_tools as T
O = T.O
SRC = T.DATA + '/swtor/'
HERO = 'zm_outbreak_hero_'
CREATURE = {347: 'swtor_khem', 354: 'swtor_blizz', 355: 'swtor_treek', 353: 'swtor_broonmark', 350: 'swtor_bowdaar', 348: 'swtor_hk51', 356: 'swtor_hk55', 646: 'swtor_hk47', 647: 'swtor_z0_0m', 351: 'swtor_m14x', 352: 'swtor_t7'}
_J = {}


def _own(material):
    """zm_outbreak_hero_swtor_kira_hair_3 -> swtor_kira_hair_3"""
    return material.lower().replace(HERO, '').replace('zm_outbreak_', '')


def _json(name):
    if name not in _J:
        _J[name] = json.load(open(SRC + name, encoding='utf-8'))
    return _J[name]


def _npz(name):
    if name not in _J:
        with np.load(SRC + name) as z:
            _J[name] = {k: z[k] for k in z.files}
    return _J[name]


def creature(parts, h, book):
    """droids and furry bodies fitted again from the original mesh with its real joints"""
    z = _npz('creature_%s.npz' % CREATURE[h['idx']]); ms, i = [], 0
    while '%d_f' % i in z:
        g = lambda k: z['%d_%s' % (i, k)]
        ms.append(T.mesh(str(g('m')), g('vp'), g('vn'), g('u0'), g('f'), g('wb'), g('wv'))); i += 1
    if h['idx'] == 350:                                                        # the original calls his fur 'mirror', so it was taken for eyes
        for m in ms:
            m['m'] = HERO + 'swtor_bowdaar_wookiee_0'
    if h['idx'] not in (351, 352):
        _soles(ms, parts[0][0])
    return [(parts[0][0], ms, parts[0][2])]


def _soles(ms, bones):
    """feet that are thicker than the player's ankle is high stood in the floor: what is below the ankle is pressed together until the sole is on the floor.
    Thinner feet hung over it: they go down and the shin gets that much longer"""
    at = {b[0]: b[2][2] for b in bones}; top, knee = at['j_ankle_le'], at['j_knee_le']; part = lambda m, names: ((lambda wb, wv: (wv * np.isin(wb, [i for i, b in enumerate(bones) if b[0].startswith(names)])).sum(1))(*T.weights(m)))
    of = [part(m, ('j_ankle', 'j_ball')) for m in ms]; low = min(m['vp'][s > .5, 2].min() for m, s in zip(ms, of) if (s > .5).any())
    for m, s in zip(ms, of):
        z = m['vp'][:, 2]; v = np.array(m['vp'], float)
        if low < 0:
            k = z < top; v[k, 2] += s[k] * (top - z[k]) * (1 - top / (top - low))
        else:
            v[:, 2] -= low * part(m, ('j_knee', 'j_ankle', 'j_ball')) * np.clip((knee - z) / (knee - top), 0, 1)
        m['vp'] = v


def _best(W, even):
    """the four bones that count most. even: what the fifth has goes off all of them, so no bone comes or goes with a jump from one corner to the next (cloth between two legs has five)"""
    o = np.argsort(-W, axis=1, kind='stable')[:, :5]; v = np.take_along_axis(W, o, 1)
    if even and v.shape[1] == 5:
        v = v - v[:, 4:]
    o, v = o[:, :4], v[:, :4]; return o, v / v.sum(1)[:, None]


def _legs(m, r, leg):
    """trouser flaps: a corner that knows one leg alone does not hang on the hip as well"""
    wb, wv = T.weights(m); w = wv * (wb == r); lost, (a, b) = w.sum(1), [(wv * x[wb]).sum(1) for x in leg]; k = (lost > .02) & (np.maximum(a, b) > .3) & (np.minimum(a, b) < .05)
    if k.any():
        T.set_weights(m, wb, np.where(k[:, None], (wv - w) / np.maximum(1 - lost, 1e-6)[:, None], wv)); _soft(m, lost > .02)


def _soft(m, some, rounds=10):
    """a skirt between two walking legs: its weights go over softly from one leg to the other, so no single row of triangles takes the whole step"""
    wb, wv = T.weights(m); n = len(wb); _u, w = np.unique(np.round(m['vp'] / .02).astype(np.int64), axis=0, return_inverse=True); w = w.reshape(-1); c = w.max() + 1
    W = np.zeros((c, wb.max() + 1)); np.add.at(W, (np.repeat(w, wb.shape[1]), wb.reshape(-1)), wv.reshape(-1)); W /= W.sum(1)[:, None]
    free = np.zeros(c, bool); free[w[some]] = True; f = w[m['f']]; e = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0); a, b = np.concatenate([e, e[:, ::-1]]).T
    deg = np.maximum(np.bincount(a, minlength=c), 1)[:, None]
    for _ in range(rounds):
        S = np.zeros_like(W); np.add.at(S, a, W[b]); W[free] = .5 * W[free] + .5 * (S / deg)[free]
    q = np.flatnonzero(free[w]); o, v = _best(W, False); B, V = np.zeros((n, max(4, wb.shape[1])), int), np.zeros((n, max(4, wb.shape[1])))
    B[:, :wb.shape[1]], V[:, :wb.shape[1]] = wb, wv; V[q] = 0; B[q, :4], V[q, :4] = o[w[q]], v[w[q]]; T.set_weights(m, B, V)


def _spread(f, P, W, free, rounds):
    """free corners take over the mean weights of their neighbours (corners at one place count as one), so cloth has no steps"""
    _u, w = np.unique(np.round(P / .02).astype(np.int64), axis=0, return_inverse=True); w = w.reshape(-1); c = w.max() + 1; n = np.bincount(w, minlength=c)[:, None]
    U = np.zeros((c, W.shape[1])); np.add.at(U, w, W); U /= n; go = np.zeros(c, bool); go[w[free]] = True; e = np.sort(w[f][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), 1); e = np.unique(e, axis=0); a, b = np.concatenate([e, e[:, ::-1]]).T
    deg = np.maximum(np.bincount(a, minlength=c), 1)[:, None]
    for _ in range(rounds):
        S = np.zeros_like(U); np.add.at(S, a, U[b]); U[go] = .4 * U[go] + .6 * (S / deg)[go]
    return np.where(go[w][:, None], U[w], W)


def _hem(W, t):
    """corners of a shirt or jacket that the game itself hangs on hip and back; t = height, 0 at the hip bone, 1 at the lower rib bone (W: hip, three of the back, ...)"""
    return (W[:, :4].sum(1) > .98) & (W[:, 0] <= np.interp(t, [1., 1.4, 1.9], [.8, .55, .1]))


HAT = ('swtor_pyron', 'swtor_isric')                                           # hair under a cap


# Heta Kol's scarf ends under the hood of her helmet; Thanaton's and Rivix' high collars stand behind the head  (pieces it follows, how far, cm)
FOLLOW = {'swtor_hetakol': (('face',), 2.5), 'swtor_thanaton': (('face', 'head'), 9), 'swtor_rivix': (('head',), 9)}


# a long closed skirt with cloth from belt or shirt over it
ROBE = (174, 185, 199, 205, 206, 318, 326, 336, 337, 338, 340, 342, 343, 344, 345, 359, 360, 361, 363, 364, 540, 543, 551, 552, 553, 564, 649, 650, 651, 654, 655, 656, 657, 661, 675, 677, 679, 681, 682, 685, 687, 694)


# open coats whose back is a long cloth behind the legs (how far from the middle it belongs to one leg alone and see _place, cm), and capes (how much they follow the legs)
COAT = {i: (12, 60) for i in (180, 186, 194, 197, 202, 317, 320, 321, 324, 325, 328, 334, 346, 358, 362, 544, 557, 648, 664, 680, 691, 692)} | {i: (20, 0, .6) for i in (176, 196, 199, 201, 338, 365, 366, 540, 549, 670, 683, 685)}
# their coats ended 5 to 9 cm higher over the soles than in the old packs, see _coat. Longer cloth between the legs needs a wider way from one to the other: 16, not 12.
# 180, 186, 557 have it too, but there longer cloth let a little more thigh out in a deep crouch; 692: more leg through her coat. They stay as they were
LONGER = {i: .17 for i in (194, 197, 202, 317, 320, 324, 325, 328, 334, 346, 358, 362, 544, 648, 664, 680, 691)}; COAT.update({i: (16, 60) for i in LONGER})
FOLD = (.92, 120, .85, 95, 38, 45)                                             # with a front cloth from the belt: see _coat
COAT.update({i: (12, 60, 1., FOLD) for i in (328, 346, 691)})

UNDER = (194, 197, 317, 320, 325, 328, 346, 358, 544, 648, 691)                      # here the hips came through the side of the coat, standing as well


NAPE = (537, 555, 558, 562, 669, 671)                                                # coats with a standing collar: skin came through between its fold and its rim


def _put(m, free, N, P, X, M, at, final=None):
    """the free corners go where the bones N carry their place P of the original body; they keep these bones (or the bones final: then the place takes all
    bones of N as they are, or cloth between five bones gets a dent)"""
    if final is None:
        o, v = _best(N, False); N = np.zeros_like(N); np.put_along_axis(N, o, v, 1)
    M2 = np.einsum('nb,bij->nij', N, X)
    m['vp'] = np.where(free[:, None], np.einsum('ni,nij->nj', P, M2[:, :3]) + M2[:, 3], m['vp'])
    n = np.einsum('nj,nij->ni', np.asarray(m['vn'], float), M[:, :3]); n = np.linalg.solve(M2[:, :3], n[..., None])[..., 0]; n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
    if final is not None:
        o, v = _best(final, True)
    m['vn'] = np.where(free[:, None], n, m['vn']); wb, wv = T.weights(m); k = max(4, wb.shape[1]); B, V = np.zeros((len(P), k), int), np.zeros((len(P), k)); B[:, :wb.shape[1]], V[:, :wb.shape[1]] = wb, wv
    B[free], V[free] = 0, 0; B[free, :4], V[free, :4] = np.array(at)[o][free], v[free]; T.set_weights(m, B, V)


def _stride(W, P, z, s, c):
    """weights W, but the share s of what hangs on hip and legs goes softly from hip to knee and from the left to the right leg, the same for all cloth at one place"""
    leg = [c[n + e] for n in ('j_hip', 'j_knee') for e in ('_le', '_ri')]; mine = [0, 1] + leg; t = np.clip((P[:, 2] - z[0] + 72) / 35, 0, 1); t = t * t * (3 - 2 * t); y = np.clip(.5 + P[:, 1] / 34, 0, 1); y = y / 2 + y * y * (1.5 - y)
    N = np.zeros_like(W); N[:, leg] = np.column_stack([t * y, t * (1 - y), (1 - t) * y, (1 - t) * (1 - y)]); s = s * np.clip((z[0] - P[:, 2]) / 28, 0, 1); N = W + W[:, mine].sum(1)[:, None] * s[:, None] * N; N[:, mine] -= W[:, mine] * s[:, None]; return N


def _place(W, P, z, s, c, long=75.):
    """where cloth of a long robe lies when standing: skirt, coat and cloths all go by one soft rule of the height, from the hip bone at the belt to the legs further down. So they
    keep their order and their hems as in the original, and no layer gets a ledge at the hips (hip and leg bones set the same cloth down 5 cm apart)"""
    leg = [c[n + e] for n in ('j_hip', 'j_knee') for e in ('_le', '_ri')]; mine = [0, 1] + leg; t = np.clip((P[:, 2] - z[0] + 72) / 35, 0, 1); t = t * t * (3 - 2 * t); y = np.clip(.5 + P[:, 1] / 34, 0, 1); r = np.clip((z[0] - P[:, 2]) / long, 0, 1); r = 1.1 * r * r / (r + .1)
    F = np.zeros_like(W); F[:, [0] + leg] = np.column_stack([1 - r, r * t * y, r * t * (1 - y), r * (1 - t) * y, r * (1 - t) * (1 - y)]); s = (s * np.clip((z[0] + 2 - P[:, 2]) / 12, 0, 1))[:, None]; N = W + W[:, mine].sum(1)[:, None] * s * F; N[:, mine] -= W[:, mine] * s; return N


def _coat(m, W, P, fine, X, z, at, c, over, wide, long, share=1., fold=None, longer=0.):
    """the long back of an open coat (or a cape) hung stiff on the hip bone, so in a step the leg behind came through it. It goes with the legs, each half with its own,
    softly from one to the other over 2 x wide cm. long: standing it also hangs like the trousers next to it (_place), as in the original: straight down to the ankles, not
    slanting backwards to the floor. long = 0: standing it stays as it is. A cloth that hangs only in front, from the belt (328, 346, 691), is no coat: it was
    pulled up 8 to 14 cm, away from its hem. longer: the player's legs are a fifth shorter than
    the original's, his body above only a twelfth. A coat set down by the legs shrank with them; it gets most of that length
    back (.17), softly beginning below the hip.
    fold = (.92, 120, .85, 95, 38, 45): in a crouch the back must stay one smooth cloth. So how much it goes with the legs changes softly over the whole way round the hips
    (.92 in the middle of the back, all at 120 degrees), it begins later in the middle (over 95 cm, at the sides 18), left goes over to right within 38 degrees to each side, and
    there it follows the shins alone: thighs only come in from 38 to 83 degrees. With hip, both thighs and both shins a corner would have five bones, one too many, and the row in
    the middle stood out as a spike. The front cloth goes .85 with the shins, half left, half right: it stays in front of the coat. -> over: its triangles"""
    p = T.pieces(dict(m, vp=P)); f = np.asarray(m['f']); q = P[f][..., 2]; n = p.max() + 1; top, low = np.full(n, -1e9), np.full(n, 1e9); np.maximum.at(top, p, q.max(1)); np.minimum.at(low, p, q.min(1)); body = [i for i, x in enumerate(_npz('frames.npz')['parts']) if str(x).startswith(('j_mainroot', 'j_spine'))]
    B = W[:, body].sum(1); loose = np.zeros(n, bool); loose[p[((q < z[0] - 35) & (B[f] > .5)).any(1)]] = True; front = loose.copy(); loose &= (top > z[0] - 25) & (low < top - 30); back = np.full(n, 1e9); np.minimum.at(back, p, P[f][..., 0].min(1)); loose &= (back < 0) | (long == 0) | ('_chest_' not in m['m']); on = np.zeros(len(P), bool); on[np.unique(f[loose[p]])] = True; hang = np.zeros(len(P), bool)
    if fold:                                                                   # its trim is a piece of its own (346, 691)
        side = np.zeros(n); np.maximum.at(side, p, np.abs(P[f][..., 1]).max(1)); front &= (back >= 0) & (side < 11); hang[np.unique(f[front[p]])] = True; on |= hang
    s = np.clip((z[0] - P[:, 2]) / 18, 0, 1); s = share * s * s * (3 - 2 * s) * (on & fine) * np.clip(B * 2 - .4 + (P[:, 2] < z[0] - 60), 0, 1)
    if not (s > .02).any():
        return
    over.append((m, f[loose[p]]))
    leg = [c[n + e] for n in ('j_hip', 'j_knee') for e in ('_le', '_ri')]; mine = body + leg; t = np.clip((P[:, 2] - z[0] + 72) / 35, 0, 1); t = t * t * (3 - 2 * t); y = np.clip(.5 + P[:, 1] / (2 * wide), 0, 1); y = y * y * (3 - 2 * y)
    if fold:
        a = np.degrees(np.arctan2(P[:, 1], X_HIP - P[:, 0])); g = np.clip(np.abs(a) / fold[1], 0, 1); g = np.where(hang, 0, .5 - .5 * np.cos(np.pi * g)); s0 = s; r = np.clip((z[0] - P[:, 2]) / (fold[3] + (18 - fold[3]) * g), 0, 1); s = share * r * r * (3 - 2 * r) * np.where(hang, fold[2], fold[0] + (1 - fold[0]) * g) * (on & fine) * np.clip(B * 2 - .4 + (P[:, 2] < z[0] - 60), 0, 1); y = np.clip(.5 + a / (2 * fold[4]), 0, 1); y = np.where(hang, .5, y * y * (3 - 2 * y)); r = np.clip((np.abs(a) - fold[4]) / fold[5], 0, 1); t = t * r * r * (3 - 2 * r) * ~hang
    L = np.zeros_like(W); L[:, leg] = np.column_stack([t * y, t * (1 - y), (1 - t) * y, (1 - t) * (1 - y)]); N = W + W[:, mine].sum(1)[:, None] * s[:, None] * L; N[:, mine] -= W[:, mine] * s[:, None]
    if long:
        s0 = s0 if fold else s; _put(m, (s0 > .02) & ~hang, _place(W, P, z, s0, c, long), P, X, np.einsum('nb,bij->nij', W, X), at, N)
        if longer:
            v = np.array(m['vp'], float); d = np.clip(92 - v[:, 2], 0, None); v[:, 2] -= longer * d * d / (d + 15) * np.clip(s0 * 4, 0, 1) * ~hang; m['vp'] = v
        if not hang.any():
            return
        s = s * hang
    o, v = _best(N, True); wb, wv = T.weights(m); k = max(4, wb.shape[1]); B, V = np.zeros((len(P), k), int), np.zeros((len(P), k)); B[:, :wb.shape[1]], V[:, :wb.shape[1]] = wb, wv; g = s > .02; B[g], V[g] = 0, 0; B[g, :4], V[g, :4] = np.array(at)[o][g], v[g]; T.set_weights(m, B, V)


def _skirt(m, W, P, fine, X, M, z, at, c):
    """a long closed skirt hung partly on the hip, partly on hips and knees, and these three were set down in different places (8 cm at the knee), so it had a ledge in front of the
    knees. It goes where hips and knees go, softly from one to the other: smooth as in the original. It
    also walks like that: front and back wall at one height move the same way and do not cross between the legs. -> its weights"""
    p = T.pieces(dict(m, vp=P)); f = P[m['f']]; low = (np.abs(f[..., 1]) < 2.5) & (f[..., 2] < z[0] - 65) & (f[..., 2] > 12); mid = np.zeros(p.max() + 1, bool); mid[p[low.any(1)]] = True; on = np.zeros(len(P), bool); on[np.unique(m['f'][mid[p]])] = True
    s = (fine & on).astype(float)
    if not s.any():
        return W
    N = _stride(W, P, z, s, c); _put(m, (s > 0) & (P[:, 2] < z[0] + 2), _place(W, P, z, s, c), P, X, M, at, N); return N


def _walk(bones):
    """how the bones stand in a wide step, left and right, as matrices for corners in rest: the poses the cloth is tried in"""
    out = [np.tile(np.eye(4), (len(bones), 1, 1))]
    for a, b in (('_le', '_ri'), ('_ri', '_le')):
        M, turn = [], {'j_hip' + a: -50, 'j_knee' + a: 65, 'j_hip' + b: 25, 'j_knee' + b: 25}
        for n, up, p, *_ in bones:
            L = np.eye(4)
            if n in turn:
                L[:3, :3] = O.axis_turn((0, 1, 0), turn[n]); L[:3, 3] = p - L[:3, :3] @ p
            M.append(M[up] @ L if up >= 0 else L)
        out.append(np.array(M))
    return out


G = np.array([(i, j, 5 - i - j) for i in range(6) for j in range(6 - i)]) / 5.       # points spread over a triangle


def _finer(m, P, W, z, longest=6.):
    """long skirts and the cloth over them get more corners (same shape): big triangles with one leg at each end cut through each other in a step. Every edge that is too
    long is halved wherever it occurs, so no cracks. Triangles keep their numbers (hoods.npz), new ones come at the end. -> P and W with the new corners"""
    for _ in range(3):
        f = np.asarray(m['f']); n = len(P); wb, wv = T.weights(m); a = f.reshape(-1); b = f[:, [1, 2, 0]].reshape(-1); e = np.sort(np.column_stack([a, b]), 1); half = (P[e][..., 2].min(1) < z[0] + 2) & (P[e][..., 2].max(1) < z[0] + 30) & (P[e][..., 2].min(1) > 5)
        half &= np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1) > longest
        if not half.any():
            break
        E, w = np.unique(e[half], axis=0, return_inverse=True); no = np.full(len(e), -1); no[half] = w.reshape(-1) + n; no = no.reshape(-1, 3); k = max(4, wb.shape[1]); D = np.zeros((len(E), wb.max() + 1)); r = np.arange(len(E))[:, None]
        for i in range(2):
            np.add.at(D, (r, wb[E[:, i]]), wv[E[:, i]] / 2)
        o, v = _best(D, True); B, V = np.zeros((n + len(E), k), int), np.zeros((n + len(E), k)); B[:n, :wb.shape[1]], V[:n, :wb.shape[1]] = wb, wv; B[n:, :o.shape[1]], V[n:, :o.shape[1]] = o, v
        mean = lambda x: np.concatenate([x, (np.asarray(x)[E[:, 0]] + np.asarray(x)[E[:, 1]]) / 2]); out, more = f.copy(), []
        for t in np.flatnonzero((no >= 0).any(1)):
            x, h = f[t], no[t]; c = (h >= 0).sum(); q = next(i for i in range(3) if (c == 1 and h[i] >= 0) or (c == 2 and h[i] < 0) or c == 3); x, h = np.roll(x, -q), np.roll(h, -q)
            new = [(x[0], h[0], x[2]), (h[0], x[1], x[2])] if c == 1 else [(x[0], x[1], h[1]), (x[0], h[1], h[2]), (h[2], h[1], x[2])] if c == 2 else [(h[0], h[1], h[2]), (x[0], h[0], h[2]), (h[0], x[1], h[1]), (h[2], h[1], x[2])]
            out[t] = new[0]; more += new[1:]
        m['vp'], m['vn'], m['u0'] = mean(np.asarray(m['vp'], float)), mean(np.asarray(m['vn'], float)), mean(m['u0']).astype('f4'); m['vn'] /= np.linalg.norm(m['vn'], axis=1)[:, None] + 1e-9
        m['f'] = np.concatenate([out, np.array(more, f.dtype).reshape(-1, 3)]); P, W = mean(P), mean(W); T.set_weights(m, B, V)
    return P, W


def _cover(cloths, skirts, bones, gap=.3, most=1., inside=False):
    """the last touch: standing and in a wide step the points of the cloth are held in front of the skirt; where one is too deep the cloth around it moves out,
    all its layers together. cloths = (mesh, how much each corner may move); most = cm, once for standing and once for the step.
    inside: the other way round, trousers are held behind the coat"""
    from scipy.spatial import cKDTree
    poses = _walk(bones); S = [[] for _ in poses]

    def skin(m):
        wb, wv = T.weights(m); return [np.einsum('nk,nkij->nij', wv, A[wb]) for A in poses]
    moved = lambda M, x: np.einsum('nij,nj->ni', M[:, :3, :3], x) + M[:, :3, 3]
    for m in skirts:
        f = m['f']; v = np.asarray(m['vp'], float); q = v[f]; n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]); n *= np.sign((n * m['vn'][f].sum(1)).sum(1))[:, None]; c = q.mean(1)
        f = f[(c[:, 2] > 25) & (c[:, 2] < 100) & ((n[:, 0] * (c[:, 0] - X_HIP) + n[:, 1] * c[:, 1]) > 0)]                # the outer side
        for k, M in enumerate(skin(m)):
            S[k].append((np.einsum('gc,tcj->tgj', G, moved(M, v)[f]).reshape(-1, 3), np.einsum('gc,tcj->tgj', G, np.einsum('nij,nj->ni', M[:, :3, :3], m['vn'])[f] * (-1 if inside else 1)).reshape(-1, 3)))
    if not S[0]:
        return
    S = [[np.concatenate(x) for x in zip(*s)] for s in S]; trees = [cKDTree(q) for q, _n in S]
    f, o = [], 0
    for m, w in cloths:                                                        # all cloths as one, so none comes through another
        f.append(m['f'][(w[m['f']] > .02).any(1)] + o); o += len(w)
    if not sum(map(len, f)):                                  # 361 has no boots
        return
    f = np.concatenate(f); s = np.clip(np.concatenate([w for _m, w in cloths]) * 2 - .3, 0, 1)[:, None]; v = np.concatenate([np.asarray(m['vp'], float) for m, _w in cloths]); Ms = [np.concatenate(x) for x in zip(*[skin(m) for m, _w in cloths])]
    near = np.flatnonzero(s[:, 0] > 0)
    if not len(near):
        return
    hood = [np.array(j) for j in cKDTree(v[near]).query_ball_point(v[near], 5.)]; g = [1.01 - np.linalg.norm(v[near[j]] - v[i], axis=1) / 5 for i, j in zip(near, hood)]
    for use in ((0,), (0, 1, 2)):
        begin = v.copy()
        for _ in range(5):
            push, way = np.zeros(len(v)), np.zeros((len(v), 3))
            for k in use:
                x = np.einsum('gc,tcj->tgj', G, moved(Ms[k], v)[f]).reshape(-1, 3); d, i = trees[k].query(x, 4); n = S[k][1][i]; n = n / (np.linalg.norm(n, axis=2)[..., None] + 1e-9)
                deep = gap - ((x[:, None] - S[k][0][i]) * n).sum(2).min(1); deep = np.where((d[:, 0] < 6) & (deep > 0), np.minimum(deep, 2), 0)
                if inside:                                                     # only what the coat really lies over: not the front of the legs next to its edge
                    e = x - S[k][0][i[:, 0]]; q = S[k][1][i[:, 0]]; q = q / (np.linalg.norm(q, axis=1)[:, None] + 1e-9); deep *= np.clip(2.5 - np.linalg.norm(e - (e * q).sum(1)[:, None] * q, axis=1), 0, 1)
                deep = deep.reshape(len(f), -1); back = np.einsum('nji,nj->ni', Ms[k][f].mean(1)[:, :3, :3].repeat(len(G), 0), n.mean(1)).reshape(len(f), -1, 3)
                for c in range(3):
                    w = deep * np.minimum(G[:, c] * 2, 1); j = w.argmax(1); w = w[np.arange(len(f)), j]; q = np.argsort(w, kind='stable'); q = q[w[q] > push[f[q, c]]]; push[f[q, c]] = w[q]; way[f[q, c]] = back[q, j[q]]
            if push.max() < .03:
                break
            step = way * push[:, None]; a, b = step[near], push[near]; big = np.array([a[j[(b[j] * w).argmax()]] * (b[j] * w).max() / max(b[j[(b[j] * w).argmax()]], 1e-9) for j, w in zip(hood, g)]); step[near] = [(big[j] * w[:, None]).sum(0) / w.sum() for j, w in zip(hood, g)]
            d = v + step * s - begin; l = np.linalg.norm(d, axis=1); v = begin + d * np.minimum(1, most / np.maximum(l, 1e-9))[:, None]
    o = 0
    for m, w in cloths:
        m['vp'] = v[o:o + len(w)]; o += len(w)


def _aprons(hung, belt, at, c):
    """cloths that hang from the belt over a skirt were hung on the hip, the skirt on the legs, so they sank into it: they walk with the piece of skirt they lie on"""
    from scipy.spatial import cKDTree
    skirt, moved = [b for b in belt if b[2] is not None], []
    if not skirt:
        return moved
    P0, W0, W1 = (np.concatenate(x) for x in zip(*[b[:3] for b in skirt])); dense = [np.concatenate(x) for x in zip(*[[np.einsum('gc,tcj->tgj', G, x[b[3]]).reshape(-1, x.shape[1]) for x in b[:3]] for b in skirt])]; tree = cKDTree(dense[0])
    mine = [i for i, n in enumerate(_npz('frames.npz')['parts']) if str(n).startswith(('j_mainroot', 'j_spinelower', 'j_hip', 'j_knee'))]
    for m, W, P, fine, X, z, M in hung:
        x = P[:, 0] - X_HIP; low = (np.abs(P0[:, 1]) < 2.5) & (P0[:, 2] < z[0] - 65); there = [(low & (P0[:, 0] - X_HIP > 5)).sum() > 1, (low & (P0[:, 0] - X_HIP < -5)).sum() > 1]    # only a long skirt has cloth between the shins
        d, k = tree.query(P, 4); g = 1 / (d + .3) ** 2; g /= g.sum(1)[:, None]; S0 = np.clip((30 - d[:, 0]) / 18, 0, 1) * np.where(x > 0, there[0], there[1]) * fine * np.clip(W[:, mine].sum(1) * 4 - 3, 0, 1); s = np.clip((z[0] - P[:, 2]) / 10, 0, 1) * np.clip((30 - d[:, 0]) / 18, 0, 1) * np.where(x > 0, there[0], there[1]) * fine * np.clip(W[:, mine].sum(1) * 4 - 3, 0, 1)
        if (s > .02).any():
            p = T.pieces(dict(m, vp=P)); n = p.max() + 1; f = P[m['f']]; top = np.full(n, -1e9); np.maximum.at(top, p, f[..., 2].max(1)); front = np.full(n, -1e9); np.maximum.at(front, p, np.where(f[..., 2] < z[0] - 20, f[..., 0], -1e9).max(1))
            cape = np.unique(m['f'][((top > z[3]) & (front < X_HIP))[p]]); s[cape], S0[cape] = 0, 0                 # a cape hangs from the shoulders, it does not walk along
        if (s > .02).any():
            moved.append((m, s * np.clip((z[0] - P[:, 2]) / 25, 0, 1))); near = [(x[k] * g[..., None]).sum(1) for x in dense]; one = np.ones(len(P)); same = np.clip(1.5 - 3 * np.abs(_stride(near[1], near[0], z, one, c) - near[1]).sum(1), 0, 1) * np.clip((z[0] - P[:, 2]) / 28, 0, 1)
            b = (1 - s[:, None]) * W + s[:, None] * near[2]; b = (1 - same)[:, None] * b + same[:, None] * _stride(W, P, z, s, c); s = np.where(P[:, 2] > z[0] - 10, np.maximum(s, S0), s); _put(m, (s > .02) & (P[:, 2] < z[0] + 2), _place(W, P, z, s, c), P, X, M, at, b)
    return moved


X_HIP = -4.                                                                     # the hip bone of the original skeletons, cm


def roots(parts, h, book):
    """braids, head tails, collars, sleeves and the tops of capes hung on the hip bone, because the BO3 project did not know the game's small cloth bones. So they
    were put 11 to 16 cm too low and stayed behind when head or chest moved. frames.npz knows how each bone moved the original body: from that every such corner
    gets its place in the original back (P) and is put on again with the right bones: hair with the head, cloth like the shirt next to it or the back at its height.
    The hem of a shirt is no such corner: the game itself hangs it on the hip (3/4 hip, 1/4 back, _hem), like the belt over it, so it stays where it is"""
    from scipy.spatial import cKDTree
    bones = parts[0][0]; no = {b[0]: i for i, b in enumerate(bones)}; Z = _npz('frames.npz'); names = [str(x) for x in Z['parts']]; at = [no[n] for n in names]; c = {n: i for i, n in enumerate(names)}
    leg = [np.array([n.endswith(s) and n.startswith(('j_hip', 'j_knee', 'j_ankle', 'j_ball')) for n in no]) for s in ('_le', '_ri')]; todo, belt, hung, head = [], [], [], []
    robe, coat, coats = h is not None and h['idx'] in ROBE, h and COAT.get(h['idx']), []; follow = next((FOLLOW[_own(m['m']).rsplit('_', 2)[0]] for _b, ms, _m in parts for m in ms if _own(m['m']).rsplit('_', 2)[0] in FOLLOW), None)
    for _b, ms, _m in parts:
        for m in ms:
            kind, name = _own(m['m']).rsplit('_', 2)[-2], _own(m['m']).rsplit('_', 2)[0]
            if kind not in ('hair', 'head', 'chest', 'bracer', 'waist', 'leg') + (follow[0] if follow else ()) or name not in Z:
                if kind in ('leg', 'boot'):
                    _legs(m, no['j_mainroot'], leg)
                continue
            X, z = Z[name], Z[name + '_z']; wb, wv = T.weights(m); W = np.column_stack([(wv * (wb == i)).sum(1) for i in at]); fine = W.sum(1) > .99; W /= np.maximum(W.sum(1), 1e-9)[:, None]
            M = np.einsum('nb,bij->nij', W, X); P = np.linalg.solve(np.where(fine[:, None, None], M[:, :3], np.eye(3)).transpose(0, 2, 1), (m['vp'] - np.where(fine[:, None], M[:, 3], 0))[..., None])[..., 0]
            if (robe or coat) and kind in ('leg', 'waist', 'chest') and fine.all():
                P, W = _finer(m, P, W, z); fine = np.ones(len(P), bool); M = np.einsum('nb,bij->nij', W, X); wb, wv = T.weights(m)
            if coat and kind in ('leg', 'waist', 'chest'):
                coats.append((m, P, fine, X, z))
            if follow and kind in follow[0]:
                head.append((P[fine], W[fine]))
            if kind == 'face':
                continue
            if kind in ('waist', 'leg'):
                if kind == 'leg':
                    _legs(m, no['j_mainroot'], leg); wb, wv = T.weights(m); N = _skirt(m, W, P, fine, X, M, z, at, c)
                    wb, wv = T.weights(m); belt.append((P[fine], N[fine], np.column_stack([(wv * (wb == i)).sum(1) for i in at])[fine], (np.cumsum(fine) - 1)[m['f'][fine[m['f']].all(1)]]))
                else:
                    belt.append((P[fine], W[fine], None)); hung.append((m, W, P, fine, X, z, M))
                continue
            lost = W[:, 0] * np.clip((P[:, 2] - z[0]) / 8, 0, 1) * fine                 # near the hip the hip bone is right
            if kind == 'chest':
                lost[_hem(W, (P[:, 2] - z[0]) / (z[2] - z[0]))] = 0
                hung.append((m, W, P, fine, X, z, M))
            todo.append((m, kind, W, P, lost, X, z, M))
    known = [(P[lost < .02], W[lost < .02]) for _m, k, W, P, lost, *_ in todo if k == 'chest' and len(P)] + [b[:2] for b in belt]
    tree = cKDTree(np.concatenate([p for p, _w in known])) if known else None; near = np.concatenate([w for _p, w in known]) if known else None
    for m, kind, W, P, lost, X, z, M in todo:
        free = lost > .02
        if not free.any():
            continue
        chain = np.zeros_like(W); p = np.interp(P[:, 2], z[:4], range(4)); lo = np.minimum(p.astype(int), 2); i = np.arange(len(P)); chain[i, lo] = 1 - (p - lo); chain[i, lo + 1] = p - lo
        if kind in ('hair', 'head'):
            s = np.clip(1 - (z[4] - P[:, 2]) / 25, .2, 1)[:, None]; fill = chain * (1 - s); fill[:, c['j_head']] += s[:, 0]
        else:                                                                  # cloth: like the shirt it lies on, further away like the back at its height
            d, k = tree.query(P, 6); g = 1 / (d + .5); s = np.exp(-(d[:, :1] / 8) ** 2); fill = s * (near[k] * (g / g.sum(1)[:, None])[..., None]).sum(1) + (1 - s) * chain
        N = W.copy(); N[:, 0] -= lost; own = N.sum(1) - N[:, 0]; t = np.clip((own - .1) / .3, 0, 1)[:, None]          # a sleeve or strap knows its other bones
        N += lost[:, None] * (t * np.where(np.arange(W.shape[1]) > 0, N, 0) / np.maximum(own, 1e-9)[:, None] + (1 - t) * fill)
        N = _spread(m['f'], P, N, free, 6 if kind in ('chest', 'bracer') else 2)
        _put(m, free, N, P, X, M, at)
    cloths = _aprons(hung, belt, at, c)
    if cloths:
        _cover(cloths, [m for _b, ms, _m in parts for m in ms if _own(m['m']).rsplit('_', 2)[-2] == 'leg'], bones)
    if robe:                                                                   # the shafts of the boots stay inside the skirt in a wide step
        kind = lambda k: [m for _b, ms, _m in parts for m in ms if _own(m['m']).rsplit('_', 2)[-2] == k]
        _cover([(m, np.clip((np.asarray(m['vp'])[:, 2] - 20) / 8, 0, 1)) for m in kind('boot')], kind('leg'), bones, .3, 3., True)
    if follow and head:                                                       # a scarf or high collar keeps its place at the head: no gap at the nape, no head through it
        P1, W1 = (np.concatenate(x) for x in zip(*head)); t = cKDTree(P1)
        for m, _w, P, fine, X, z, _M in hung:
            d, k = t.query(P); s = np.exp(-(d / follow[1]) ** 2) * fine * np.clip((P[:, 2] - z[4] + 5) / 3, 0, 1); wb, wv = T.weights(m); W = np.column_stack([(wv * (wb == i)).sum(1) for i in at])
            if m['m'].rsplit('_', 2)[-2] == 'chest' and (s > .02).any():
                s = s[:, None]; _put(m, s[:, 0] > .02, (1 - s) * W + s * W1[k], P, X, np.einsum('nb,bij->nij', W, X), at)
    if h and h['idx'] in NAPE:                                                # at the back the fold of the collar goes with the neck like the rim above it: closed as in the original
        for m, _w, P, fine, X, z, _M in hung:
            if _own(m['m']).rsplit('_', 2)[-2] == 'chest':
                s = np.clip((P[:, 2] - z[4] + 1) / 4, 0, 1) * np.clip((-4 - P[:, 0]) / 5, 0, 1) * np.clip((11 - np.abs(P[:, 1])) / 4, 0, 1) * fine; wb, wv = T.weights(m); W = np.column_stack([(wv * (wb == i)).sum(1) for i in at]); R = np.zeros(W.shape[1]); R[[c['j_neck'], c['j_spine4'], c['j_head']]] = .5, .3, .2
                s = s[:, None]; _put(m, s[:, 0] > .02, (1 - s) * W + s * R, P, X, np.einsum('nb,bij->nij', W, X), at)
    over = []
    for m, P, fine, X, z in coats:
        wb, wv = T.weights(m); _coat(m, np.column_stack([(wv * (wb == i)).sum(1) for i in at]), P, fine, X, z, at, c, over, *coat, longer=LONGER.get(h['idx'], 0))
    if over and h['idx'] in UNDER:                                                       # the trousers (194: also the hilt at the belt) stay under the coat, as in the original: the BO3 project had made only the legs wider
        under = []
        for m, P, _fine, _X, z in coats:
            if _own(m['m']).rsplit('_', 2)[-2] in (('leg', 'waist') if h['idx'] == 194 else ('leg',)):
                w = np.clip((z[0] + (8 if 'waist' in m['m'] else 2) - P[:, 2]) / 6, 0, 1) * (('waist' not in m['m']) | (P[:, 0] < -6) | (P[:, 1] < -9)) * np.clip((P[:, 2] - z[0] + 55) / 15, 0, 1)
                if h['idx'] == 328:                                            # her belt flaps are painted on the front of the trousers: there nothing moves, only the sides go under the coat
                    w *= np.clip((1.5 - np.asarray(m['vp'], float)[:, 0]) / 5, 0, 1)
                for n, f in over:
                    if n is m:
                        w[np.unique(f)] = 0
                under.append((m, w))
        _cover(under, [dict(m, f=f) for m, f in over], bones, .2, 3.5, True)
    if h and h['idx'] == 361:                                                 # she has no feet that carry her: with the hem 9 cm over the floor she floated. All her cloth gets longer from the hip down, evenly
        for _b, ms, _m in parts:
            for m in ms:
                v = np.array(m['vp'], float); v[:, 2] -= 6.4 * np.clip((92 - v[:, 2]) / 83.4, 0, None); m['vp'] = v
    return parts


def pictures(parts, h, book):
    """eyes and skin as the original game draws them"""
    p, out = _json('pictures.json'), []
    for bones, ms, mat in parts:
        mine = {m['m'].lower(): SRC + 'pictures/%s.png' % _own(m['m']) for m in ms if m['m'].lower() in p}
        out.append((bones, ms, T.painted(book, mine) if mine else mat))
    return out


def straps(parts, h, book):
    """bracelets: only the painted band is there in the game, the rest of the sleeve is see-through"""
    for _b, ms, _m in parts:
        for m in ms:
            f = SRC + 'solid/%s.png' % _own(m['m'])
            if os.path.isfile(f):
                T.cut(m, np.asarray(Image.open(f)), 3)
    return parts


def _tuck(m, k, cap, head):
    """hair cut off under a cap ended below its rim with a bare band between. The next row of triangles stays too, with its upper corners pulled in under the cap.
    k: triangles that go, cap: triangles of the cap -> the triangles that go now"""
    v = np.asarray(m['vp'], float).copy(); f = np.asarray(m['f']); _u, w = np.unique(np.round(v / .02).astype(np.int64), axis=0, return_inverse=True); w = w.reshape(-1); away = np.isin(np.arange(len(f)), k); low = np.zeros(w.max() + 1, bool); low[w[f[~away]]] = True
    row = away & low[w[f]].any(1); c = (head.min(0) + head.max(0)) / 2; c[2] = np.percentile(head[:, 2], 60); a, e, g = cap[:, 0], cap[:, 1] - cap[:, 0], cap[:, 2] - cap[:, 0]; good = low[w].copy()
    for i in np.unique(f[row]):
        if good[i]:
            continue
        d = v[i] - c; l = np.linalg.norm(d); x = np.cross(d, g); det = (e * x).sum(1); det = np.where(np.abs(det) < 1e-9, 1e-9, det); s = c - a; p = (s * x).sum(1) / det; q = np.cross(s, e); r = (q @ d) / det; t = (g * q).sum(1) / det
        t = t[(p >= -.01) & (r >= -.01) & (p + r <= 1.01) & (t > .3) & (t < 1.1)]
        if len(t):
            v[i] = c + d * min(1, t.min() - .4 / l); good[i] = True
    row &= good[f].all(1); own = np.zeros(len(v), bool); own[np.unique(f[row])] = True; own &= ~low[w]; m['vp'] = np.where(own[:, None], v, m['vp']); return np.flatnonzero(away & ~row)


def hoods(parts, h, book):
    """one hood instead of two, and no hair under a raised hood"""
    z = _npz('hoods.npz')
    for _b, ms, _m in parts:
        for m in ms:
            k = z.get(_own(m['m']))
            if k is not None:
                name = _own(m['m']).rsplit('_', 2)[0]
                if name in HAT and '_hair_' in m['m']:
                    cap, head = (np.concatenate([np.asarray(x['vp'], float)[x['f']] for _b2, y, _m2 in parts for x in y if n in x['m']]) for n in ('_face_', '_head_')); k = _tuck(m, k, cap, head.reshape(-1, 3))
                T.keep(m, m['f'][~np.isin(np.arange(len(m['f'])), k)])
        ms[:] = [m for m in ms if len(m['f'])]
    return parts


def fix(parts, h, book):
    if h['idx'] in CREATURE:
        parts = creature(parts, h, book)
    roots(parts, h, book)
    return pictures(straps(hoods(parts, h, book), h, book), h, book)


FIX = {i: fix for i in [*range(174, 208), *range(317, 367), *range(537, 567), *range(646, 696)]}
