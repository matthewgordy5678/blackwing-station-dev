"""LEGO figures: the bodies are made again from the game's own files (body_make_lego.py: right bones, hats, capes, painted face prints) and are put on BO7's
bones here, joint on joint: legs and arms longer along the bone, body, head and hands only 1.35 to 1.45 times bigger. Works for every hero in bodies_src/lego."""
import json, re
import numpy as np
import body_tools as T
SRC = T.DATA + '/lego/'
K, ARM, NECK = 1.35, 1.45, 152.8                      # bigger: body and head; arms and hands; where the top of the body stands on BO7 (cm)


def role(name):
    """body part of a bone of the LEGO game: (part, side)"""
    n = name.split('|')[-1].lower(); s = 'le' if n.startswith('left') else 'ri' if n.startswith('right') else ''
    if s:
        if 'ear' in n or 'wing' in n:
            return ('head' if 'ear' in n else 'chest'), ''
        for w, part in (('hand', 'hand'), ('wrist', 'hand'), ('elbow', 'fore'), ('shoulder', 'upper'), ('arm', 'upper'), ('knee', 'knee'), ('ankle', 'foot'), ('foot', 'foot'), ('toe', 'foot'), ('leg', 'leg')):
            if w in n:
                return part, s
    if n in ('uppertorso', 'hips', 'pelvis') or n.startswith('character'):
        return 'hips', ''
    if re.search('head|helmet|goggle|face|neck|visor|hair', n):
        return 'head', ''
    return ('cloak' if 'cloak' in n or 'cape' in n else 'chest' if re.search('chest|shoulders|wing', n) else 'body'), ''


def limb(v, n, a, b, a7, b7, k, turn):
    """a rigid piece along a bone a-b goes onto a7-b7: longer only along the bone, k times bigger across it and beyond its ends"""
    d, e = b - a, b7 - a7; L, M = np.linalg.norm(d), np.linalg.norm(e); u, w = d / L, e / M; R = turn(d, e)
    t = (v - a) @ u; g = np.where(t < 0, t * k, np.where(t > L, M + (t - L) * k, t * M / L))
    return a7 + ((v - a) - t[:, None] * u) @ R.T * k + g[:, None] * w, n @ R.T


def stand(bones, meshes, skel, turn):
    """meshes in the LEGO game's stand -> on BO7's stand, with BO7's bones"""
    at7, i7 = {b['name']: np.array(b['wp'], float) for b in skel}, {b['name']: i for i, b in enumerate(skel)}; ro = [role(b[0]) for b in bones]; J = [np.array(b[2], float) for b in bones]
    ro = [(r[0], 'le' if J[j][1] > 0 else 'ri') if r[1] else r for j, r in enumerate(ro)]                    # IG-88 has a left hand that is called right
    def chain(j):
        while j >= 0 and ro[j][0] in ('hand', 'fore', 'upper'):
            j = bones[j][1]
        return j
    top = max([J[chain(j)][2] for j, r in enumerate(ro) if r[0] == 'upper'] or [0])
    main = [r[0] not in ('hand', 'fore', 'upper') or J[chain(j)][2] > top - 1 for j, r in enumerate(ro)]     # Dexter: only the upper pair of his four arms gets BO7's arm bones
    first = lambda part, s='': next((J[j] for j, r in enumerate(ro) if r == (part, s) and main[j]), None)
    allv = np.concatenate([m['vp'] for m in meshes]); hip, knee, foot = first('leg', 'le'), first('knee', 'le'), first('foot', 'le'); neck = first('head')
    neck = neck[2] if neck is not None else max(J[j][2] for j, r in enumerate(ro) if r[0] == 'chest') + 4
    zs, zd = [0, min(8.0, knee[2] * .55), knee[2], hip[2], neck], [0, 18, 53.4, 90, NECK]; xc = hip[0]
    def body(v):
        z = np.where(v[:, 2] > neck, NECK + (v[:, 2] - neck) * K, np.where(v[:, 2] < 0, v[:, 2], np.interp(v[:, 2], zs, zd)))
        return np.column_stack([(v[:, 0] - xc) * K - 2.6, v[:, 1] * K, z])
    arms = {}
    for s in ('le', 'ri'):
        S, E, W = first('upper', s), first('fore', s), first('hand', s)
        S = next((J[j] for j, r in enumerate(ro) if r == ('upper', s) and main[j] and 'shoulder' in bones[j][0].lower()), S)
        if S is None:
            continue
        if W is None:                                 # droids: the hand is part of the fore arm
            q = np.concatenate([m['vp'][m['main'] == j] for m in meshes for j, r in enumerate(ro) if r == ('fore', s)]); lowest = q[q[:, 2] < q[:, 2].min() + .2 * np.ptp(q[:, 2])].mean(0); W = E + (lowest - E) * .75
        arms[s] = (S, E, W, body(S[None])[0], at7['j_elbow_' + s], at7['j_wrist_' + s])
    out = []
    for m in meshes:
        v, n, wb, wv = m['vp'], m['vn'], m['wb'], m['wv']; P, Q, W7 = np.zeros_like(v), np.zeros_like(v), np.zeros((len(v), len(skel)))
        base = body(v)
        for j in np.unique(wb[wv > 0]):
            w = (wv * (wb == j)).sum(1); part, s = ro[j]
            if part in ('upper', 'fore', 'hand') and main[j]:
                S, E, W, S7, E7, W_ = arms[s]
                if part == 'upper':
                    p, q = limb(v, n, S, E, S7, E7, ARM, turn)
                else:
                    p, q = limb(v, n, E, W, E7, W_, ARM, turn)
                    if first('hand', s) is None:      # the hand end of a droid's fore arm goes to the hand bone
                        t = np.clip(((v - E) @ (W - E) / ((W - E) @ (W - E)) - .85) / .15, 0, 1) * w; W7[:, i7['j_wrist_' + s]] += t; W7[:, i7['j_elbow_' + s]] -= t
                b = {'upper': 'j_shoulder_', 'fore': 'j_elbow_', 'hand': 'j_wrist_'}[part] + s
            else:
                p, q = base, n
                b = {'hips': 'j_mainroot', 'body': 'j_spinelower', 'chest': 'j_spine4', 'cloak': 'j_spine4', 'head': 'j_head', 'leg': 'j_hip_' + s, 'knee': 'j_knee_' + s, 'foot': 'j_ankle_' + s}.get(part, 'j_spine4')
            P += p * w[:, None]; Q += q * w[:, None]; W7[:, i7[b]] += w
        o = np.argsort(-W7, axis=1)[:, :4]; w = np.take_along_axis(W7, o, 1); o = np.where(w > 0, o, o[:, :1])
        out.append(dict(m, vp=P, vn=Q / (np.linalg.norm(Q, axis=1)[:, None] + 1e-9), on_bo7=(o, w / w.sum(1)[:, None])))
    return out


RIGID = (476, 696, 697, 698, 699)                    # R2 droids, Gonk, PK droid: no human body, they stay small and in one piece on the hips


def small(ms, skel):
    i = next(i for i, b in enumerate(skel) if b['name'] == 'j_mainroot'); out = []
    for m in ms:
        w = np.zeros((len(m['vp']), 4)); w[:, 0] = 1; out.append(dict(m, vp=m['vp'] * 1.065, on_bo7=(np.full(w.shape, i), w)))
    return out


def load(i):
    z = np.load(SRC + '%d.npz' % i); info = json.loads(str(z['info'])); ms = []
    for j, t in enumerate(info['meshes']):
        m = {x: z['%s_%d' % (x, j)] for x in ('vp', 'vn', 'u0', 'f', 'wb', 'wv')}; m = {x: a.astype(float if a.dtype.kind == 'f' else np.int64) for x, a in m.items()}
        m['main'] = m['wb'][np.arange(len(m['wb'])), m['wv'].argmax(1)]; m['t'] = t; ms.append(m)
    return info, ms


def fix(parts, h, book):
    info, ms = load(h['idx']); pics = {'lego_%d_%s' % (h['idx'], t): SRC + p for t, p in info['pictures'].items()}; out = []
    sk = T.O.skeleton()
    for m in small(ms, sk) if h['idx'] in RIGID else stand(info['bones'], ms, sk, T.O.X.turn):
        n = len(m['vp']); name = 'lego_%d_%s' % (h['idx'], m['t']); wb, wv = m['on_bo7']
        r = {'m': name, 'vp': m['vp'], 'vn': m['vn'], 'u0': m['u0'].astype('f4'), 'f': m['f'], 'wb': wb.reshape(-1), 'wv': wv.reshape(-1), 'mi': np.array([4])}
        if m['t'][0] == 'f':
            a = np.asarray(T.Image.open(pics[name]).convert('RGBA'))[..., 3]
            if (a < 128).any():
                T.cut(r, a, 3)
        n = len(r['vp']); r['on_bo7'] = (r['wb'].reshape(n, 4).astype(int), r['wv'].reshape(n, 4)); r['wb'], r['wv'], r['mi'] = np.zeros(n, int), np.ones(n), np.array([1])   # on_bo7 counts; bone 0 keeps own_character.brick away
        if len(r['f']):
            out.append(r)
    return [(parts[0][0], out, T.painted(book, pics))]


IDS = [222, *range(417, 477), *range(596, 646), *range(696, 735)]              # all of them, also when the data is missing: then the hero ends in an error, not in the old broken body
FIX = {i: fix for i in IDS}
